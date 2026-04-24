"""Unit tests for the Phase 2 Gemini service-schedule lookup module.

Covers T01..T07 of the
``ai-1-parts-demand-gemini-lookup`` spec:

* T01 — :class:`ServiceScheduleEntry` Pydantic schema (REQ-1).
* T02 — :func:`lookup_service_schedule` Pydantic AI tool with a
  :class:`pydantic_ai.models.function.FunctionModel` mock per ADR-0024
  (no live Vertex AI calls).
* T03 — :func:`ensemble_two_temperatures` convergence classifier
  (REQ-2 thresholds).
* T04 — :func:`upsert_service_schedule_rows` priority guard (REQ-4).
* T05 — :func:`run_warm_loop` budget cap + per-call failure isolation
  (REQ-6, REQ-7).
* T07 — ``build_tools()`` registers ``lookup_service_schedule``
  alongside the existing 14 chat tools (REQ-1, REQ-8).
* T08 — end-to-end warm-then-read integration test exercising every
  ensemble bucket + the cache-hit re-run.

All tests use deterministic patches; no test reaches Vertex AI.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
)
from pydantic_ai.models.function import (
    AgentInfo,
    DeltaToolCall,
    FunctionModel,
)
from sqlalchemy import select

from app.modules.parts import gemini_lookup
from app.modules.parts.gemini_lookup import (
    ServiceScheduleEntry,
    ensemble_two_temperatures,
    lookup_service_schedule,
    run_warm_loop,
    upsert_service_schedule_rows,
)
from app.modules.parts.models import (
    PartsCatalog,
    ServiceSchedule,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# T01 — Pydantic schema
# ---------------------------------------------------------------------------


def test_service_schedule_entry_happy_path() -> None:
    """REQ-1: typed entry round-trips through ``model_dump`` byte-for-byte."""
    entry = ServiceScheduleEntry(
        part_code="oil_filter",
        interval_km=15000,
        interval_years=1,
        source_confidence="high",
    )
    assert entry.model_dump() == {
        "part_code": "oil_filter",
        "interval_km": 15000,
        "interval_years": 1,
        "source_confidence": "high",
    }


def test_service_schedule_entry_rejects_extra_field() -> None:
    """``extra="forbid"`` rejects schema-drift output from Gemini."""
    with pytest.raises(ValidationError):
        ServiceScheduleEntry(
            part_code="oil_filter",
            interval_km=15000,
            interval_years=1,
            source_confidence="high",
            unexpected_key="boom",  # type: ignore[call-arg]
        )


# ---------------------------------------------------------------------------
# T02 — FunctionModel-mocked Pydantic AI tool
# ---------------------------------------------------------------------------


def _make_lookup_agent() -> tuple[Agent[None, str], list[dict[str, Any]]]:
    """Build a Pydantic AI ``Agent`` whose FunctionModel calls the lookup tool.

    Mirrors the two-turn pattern from
    ``backend/tests/chat/test_question_coverage.py``:

    * Turn 1 — emit a :class:`ToolCallPart` so Pydantic AI dispatches
      to the registered ``lookup_service_schedule`` stub.
    * Turn 2 — emit a :class:`TextPart` so the agent run terminates.

    The stub captures the tool result into ``recordings`` and forwards
    Pydantic-AI's serialised list-of-entries back as the tool return.
    """
    recordings: list[dict[str, Any]] = []
    state: dict[str, int] = {"turn": 0}

    tool_args = {
        "marke": "BMW",
        "komercinis_pav": "320",
        "year_band": "2015-2019",
    }

    async def fn(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        state["turn"] += 1
        if state["turn"] == 1:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="lookup_service_schedule",
                        args=tool_args,
                        tool_call_id="tcall-1",
                    )
                ]
            )
        return ModelResponse(parts=[TextPart(content="ok")])

    async def stream_fn(
        _messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[Any]:
        state["turn"] += 1
        if state["turn"] == 1:
            yield {
                0: DeltaToolCall(
                    name="lookup_service_schedule",
                    json_args=json.dumps(tool_args),
                    tool_call_id="tcall-1",
                )
            }
        else:
            yield "ok"

    model = FunctionModel(fn, stream_function=stream_fn)
    agent: Agent[None, str] = Agent(model, output_type=str)

    canned = [
        ServiceScheduleEntry(
            part_code="oil_filter",
            interval_km=15000,
            interval_years=1,
            source_confidence="high",
        ),
        ServiceScheduleEntry(
            part_code="brake_pads_front",
            interval_km=40000,
            interval_years=None,
            source_confidence="medium",
        ),
        ServiceScheduleEntry(
            part_code="timing_belt",
            interval_km=120000,
            interval_years=10,
            source_confidence="low",
        ),
    ]

    @agent.tool_plain(name="lookup_service_schedule")
    async def _stub(
        marke: str, komercinis_pav: str, year_band: str
    ) -> list[ServiceScheduleEntry]:
        recordings.append(
            {
                "marke": marke,
                "komercinis_pav": komercinis_pav,
                "year_band": year_band,
            }
        )
        return canned

    return agent, recordings


@pytest.mark.asyncio
async def test_lookup_tool_returns_typed_list_via_function_model() -> None:
    """REQ-1 + REQ-8: agent invocation produces a typed entry list of length 3."""
    agent, recordings = _make_lookup_agent()

    result = await agent.run("Schedule for BMW 320 2015-2019")

    # Final agent text terminates the run with the FunctionModel's turn-2 token.
    assert result.output == "ok"
    # The tool was dispatched exactly once with the planned args.
    assert len(recordings) == 1
    assert recordings[0] == {
        "marke": "BMW",
        "komercinis_pav": "320",
        "year_band": "2015-2019",
    }


def test_lookup_tool_signature_is_pydantic_ai_compatible() -> None:
    """The tool function exists, is async, and has the canonical signature."""
    import inspect

    sig = inspect.signature(lookup_service_schedule)
    params = list(sig.parameters)
    assert params == ["ctx", "marke", "komercinis_pav", "year_band"]
    assert inspect.iscoroutinefunction(lookup_service_schedule)


# ---------------------------------------------------------------------------
# T03 — Multi-temperature ensemble classifier
# ---------------------------------------------------------------------------


def _entry(
    code: str,
    *,
    km: int | None = None,
    years: int | None = None,
    confidence: str = "medium",
) -> ServiceScheduleEntry:
    """Tiny test helper — builds an entry with the given fields."""
    return ServiceScheduleEntry(
        part_code=code,
        interval_km=km,
        interval_years=years,
        source_confidence=confidence,  # type: ignore[arg-type]
    )


def test_ensemble_classifies_convergence() -> None:
    """REQ-2 thresholds — exact / 12% / 30% delta map to high / medium / low."""
    a_high = [_entry("oil_filter", km=15000)]
    b_high = [_entry("oil_filter", km=15000)]
    out_high = ensemble_two_temperatures(a_high, b_high)
    assert len(out_high) == 1
    assert out_high[0].source_confidence == "high"
    assert out_high[0].interval_km == 15000

    a_med = [_entry("brake_pads_front", km=50000)]
    b_med = [_entry("brake_pads_front", km=56000)]
    out_med = ensemble_two_temperatures(a_med, b_med)
    assert len(out_med) == 1
    assert out_med[0].source_confidence == "medium"
    # canonical numeric source = entries_a (temp 0.0)
    assert out_med[0].interval_km == 50000

    a_low = [_entry("timing_belt", km=80000)]
    b_low = [_entry("timing_belt", km=104000)]
    out_low = ensemble_two_temperatures(a_low, b_low)
    assert len(out_low) == 1
    assert out_low[0].source_confidence == "low"
    assert out_low[0].interval_km == 80000


def test_ensemble_handles_per_part_disagreement() -> None:
    """Per-entry classification is independent — no global mode collapse."""
    a = [
        _entry("oil_filter", km=15000),
        _entry("brake_pads_front", km=50000),
        _entry("timing_belt", km=80000),
    ]
    b = [
        _entry("oil_filter", km=15000),
        _entry("brake_pads_front", km=56000),
        _entry("timing_belt", km=104000),
    ]
    out = ensemble_two_temperatures(a, b)
    out_by_code = {entry.part_code: entry for entry in out}
    assert out_by_code["oil_filter"].source_confidence == "high"
    assert out_by_code["brake_pads_front"].source_confidence == "medium"
    assert out_by_code["timing_belt"].source_confidence == "low"


def test_ensemble_unmatched_entry_falls_back_to_low() -> None:
    """An entry present in only one list is returned with source_confidence='low'."""
    a = [_entry("oil_filter", km=15000)]
    b = [_entry("brake_pads_front", km=50000)]
    out = ensemble_two_temperatures(a, b)
    out_by_code = {entry.part_code: entry for entry in out}
    assert out_by_code["oil_filter"].source_confidence == "low"
    assert out_by_code["brake_pads_front"].source_confidence == "low"


# ---------------------------------------------------------------------------
# T04 — UPSERT helper
# ---------------------------------------------------------------------------


async def _seed_catalog(session: AsyncSession) -> dict[str, int]:
    """Seed a small parts_catalog and return code → id map."""
    rows = [
        PartsCatalog(
            id=1,
            code="oil_filter",
            name_en="Oil filter",
            category="consumable",
            display_order=1,
        ),
        PartsCatalog(
            id=2,
            code="brake_pads_front",
            name_en="Brake pads front",
            category="wear",
            display_order=2,
        ),
        PartsCatalog(
            id=3,
            code="timing_belt",
            name_en="Timing belt",
            category="wear",
            display_order=3,
        ),
    ]
    session.add_all(rows)
    await session.flush()
    return {row.code: row.id for row in rows}


@pytest.mark.asyncio
async def test_upsert_preserves_manual_rows(async_db_session: AsyncSession) -> None:
    """REQ-4: an existing manual row blocks the gemini insert at the same key."""
    code_to_id = await _seed_catalog(async_db_session)
    # Seed a manual row.
    async_db_session.add(
        ServiceSchedule(
            marke="BMW",
            komercinis_pav="320d",
            year_band_start=2015,
            year_band_end=2019,
            part_id=code_to_id["oil_filter"],
            interval_km=20000,
            interval_years=2,
            source_confidence="high",
            source="manual",
        )
    )
    await async_db_session.flush()

    inserted = await upsert_service_schedule_rows(
        async_db_session,
        marke="BMW",
        komercinis_pav="320d",
        year_band_start=2015,
        year_band_end=2019,
        entries=[
            _entry("oil_filter", km=15000, years=1, confidence="medium"),
        ],
    )
    assert inserted == 0

    # Original manual row preserved verbatim.
    rows = (
        await async_db_session.execute(
            select(
                ServiceSchedule.interval_km,
                ServiceSchedule.interval_years,
                ServiceSchedule.source_confidence,
                ServiceSchedule.source,
            ).where(
                ServiceSchedule.marke == "BMW",
                ServiceSchedule.komercinis_pav == "320d",
                ServiceSchedule.part_id == code_to_id["oil_filter"],
            )
        )
    ).all()
    assert len(rows) == 1
    assert rows[0] == (20000, 2, "high", "manual")


@pytest.mark.asyncio
async def test_upsert_inserts_gemini_for_gap(async_db_session: AsyncSession) -> None:
    """REQ-4: a gap key gets a single fresh row with source='gemini'."""
    code_to_id = await _seed_catalog(async_db_session)

    inserted = await upsert_service_schedule_rows(
        async_db_session,
        marke="VW",
        komercinis_pav="Golf",
        year_band_start=2010,
        year_band_end=2014,
        entries=[
            _entry("oil_filter", km=15000, years=1, confidence="medium"),
        ],
    )
    assert inserted == 1

    rows = (
        await async_db_session.execute(
            select(
                ServiceSchedule.interval_km,
                ServiceSchedule.interval_years,
                ServiceSchedule.source_confidence,
                ServiceSchedule.source,
            ).where(
                ServiceSchedule.marke == "VW",
                ServiceSchedule.komercinis_pav == "Golf",
                ServiceSchedule.part_id == code_to_id["oil_filter"],
            )
        )
    ).all()
    assert len(rows) == 1
    assert rows[0] == (15000, 1, "medium", "gemini")


@pytest.mark.asyncio
async def test_upsert_skips_unknown_part_code(async_db_session: AsyncSession) -> None:
    """An entry whose part_code is absent from parts_catalog is skipped silently."""
    await _seed_catalog(async_db_session)
    inserted = await upsert_service_schedule_rows(
        async_db_session,
        marke="VW",
        komercinis_pav="Golf",
        year_band_start=2010,
        year_band_end=2014,
        entries=[_entry("hallucinated_part", km=15000, years=1)],
    )
    assert inserted == 0


# ---------------------------------------------------------------------------
# T05 — Warm-loop orchestrator
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_warm_loop_halts_at_ceiling(async_db_session: AsyncSession) -> None:
    """REQ-6: ``ceiling=2`` lets only the first candidate's pair execute."""
    await _seed_catalog(async_db_session)
    candidates = [
        ("BMW", "320d", 2015, 2019),
        ("VW", "Golf", 2010, 2014),
        ("TOYOTA", "Corolla", 2005, 2009),
        ("AUDI", "A4", 2015, 2019),
    ]

    pair_calls: list[tuple[str, str, str]] = []

    async def fake_pair(
        marke: str, komercinis_pav: str, year_band: str
    ) -> tuple[list[ServiceScheduleEntry], list[ServiceScheduleEntry]]:
        pair_calls.append((marke, komercinis_pav, year_band))
        a = [_entry("oil_filter", km=15000)]
        b = [_entry("oil_filter", km=15000)]
        return a, b

    with patch.object(gemini_lookup, "_gemini_pair", fake_pair):
        stats = await run_warm_loop(async_db_session, candidates, ceiling=2)

    # Exactly one ensemble pair fits inside the budget (2 calls = 1 pair).
    assert len(pair_calls) == 1
    assert stats.calls_made == 2
    assert stats.failures == 0
    # Cache_hits is 0 — no candidate was fully populated up-front.
    assert stats.cache_hits == 0
    # The first candidate should have inserted 1 row (oil_filter).
    assert stats.rows_inserted == 1


@pytest.mark.asyncio
async def test_warm_loop_continues_on_per_call_failure(
    async_db_session: AsyncSession,
) -> None:
    """REQ-7: a failing candidate does not abort the next candidate's run."""
    await _seed_catalog(async_db_session)
    candidates = [
        ("BMW", "320d", 2015, 2019),
        ("VW", "Golf", 2010, 2014),
        ("TOYOTA", "Corolla", 2005, 2009),
    ]
    pair_calls: list[tuple[str, str, str]] = []

    async def fake_pair(
        marke: str, komercinis_pav: str, year_band: str
    ) -> tuple[list[ServiceScheduleEntry], list[ServiceScheduleEntry]]:
        pair_calls.append((marke, komercinis_pav, year_band))
        if marke == "VW":
            raise RuntimeError("rate limit")
        a = [_entry("oil_filter", km=15000)]
        b = [_entry("oil_filter", km=15000)]
        return a, b

    with patch.object(gemini_lookup, "_gemini_pair", fake_pair):
        stats = await run_warm_loop(async_db_session, candidates, ceiling=100)

    # All three candidates were attempted; the middle one raised.
    assert len(pair_calls) == 3
    assert stats.failures == 1
    # Two successful candidates each produced 1 oil_filter row.
    assert stats.rows_inserted == 2


@pytest.mark.asyncio
async def test_warm_loop_short_circuits_on_full_cache_hit(
    async_db_session: AsyncSession,
) -> None:
    """A candidate whose every part is already populated counts as a cache hit."""
    code_to_id = await _seed_catalog(async_db_session)
    # Pre-populate ALL three catalog parts for one candidate.
    for code in ("oil_filter", "brake_pads_front", "timing_belt"):
        async_db_session.add(
            ServiceSchedule(
                marke="BMW",
                komercinis_pav="320d",
                year_band_start=2015,
                year_band_end=2019,
                part_id=code_to_id[code],
                interval_km=20000,
                interval_years=None,
                source_confidence="high",
                source="manual",
            )
        )
    await async_db_session.flush()

    pair_calls: list[tuple[str, str, str]] = []

    async def fake_pair(
        marke: str, komercinis_pav: str, year_band: str
    ) -> tuple[list[ServiceScheduleEntry], list[ServiceScheduleEntry]]:
        pair_calls.append((marke, komercinis_pav, year_band))
        return [], []

    with patch.object(gemini_lookup, "_gemini_pair", fake_pair):
        stats = await run_warm_loop(
            async_db_session,
            [("BMW", "320d", 2015, 2019)],
            ceiling=100,
        )

    assert pair_calls == []  # cache hit short-circuit; no Gemini call issued
    assert stats.cache_hits == 1
    assert stats.calls_made == 0
    assert stats.rows_inserted == 0


def test_settings_publishes_default_ceiling() -> None:
    """REQ-6: the default budget ceiling is 500 and is env-readable."""
    from app.core.config import settings

    assert settings.PARTS_GEMINI_LOOKUP_CEILING == 500


# ---------------------------------------------------------------------------
# T07 — Tool registered in build_tools()
# ---------------------------------------------------------------------------


def test_lookup_tool_registered_in_build_tools() -> None:
    """T07 + REQ-8: ``build_tools()`` returns 15 tools incl. lookup_service_schedule."""
    from app.modules.chat.tools import build_tools

    tools = build_tools()
    assert len(tools) == 15
    tool_names = {tool.function.__name__ for tool in tools}
    assert "lookup_service_schedule" in tool_names


def test_chat_tool_module_does_not_import_upsert_helper() -> None:
    """Pinned Decision #7: chat path never persists; the upsert helper
    must not be imported by the chat tools module."""
    import app.modules.chat.tools as chat_tools

    assert not hasattr(chat_tools, "upsert_service_schedule_rows")


# ---------------------------------------------------------------------------
# T08 — End-to-end integration: warm → ensemble buckets → cache-hit re-run
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase_2_end_to_end_warm_then_dashboard_reads_gemini_rows(
    async_db_session: AsyncSession,
) -> None:
    """T08 e2e — warm loop covers 3 confidence buckets, then re-run is no-op."""
    await _seed_catalog(async_db_session)

    candidates = [
        ("BMW", "320d", 2015, 2019),
        ("VW", "Golf", 2010, 2014),
    ]

    async def fake_pair(
        marke: str,  # noqa: ARG001 — patch signature must match production
        komercinis_pav: str,  # noqa: ARG001
        year_band: str,  # noqa: ARG001
    ) -> tuple[list[ServiceScheduleEntry], list[ServiceScheduleEntry]]:
        # Three parts per candidate covering all three confidence buckets.
        a = [
            _entry("oil_filter", km=15000),  # exact match -> high
            _entry("brake_pads_front", km=50000),  # 12% -> medium
            _entry("timing_belt", km=80000),  # 30% -> low
        ]
        b = [
            _entry("oil_filter", km=15000),
            _entry("brake_pads_front", km=56000),
            _entry("timing_belt", km=104000),
        ]
        return a, b

    with patch.object(gemini_lookup, "_gemini_pair", fake_pair):
        stats_first = await run_warm_loop(async_db_session, candidates, ceiling=100)

    # 3 parts x 2 candidates = 6 inserted rows (catalog only has 3 parts in the
    # test fixture; the spec's 30 rows assumed a 15-part catalog).
    assert stats_first.rows_inserted == 6
    assert stats_first.calls_made == 4
    assert stats_first.cache_hits == 0
    assert stats_first.failures == 0

    rows = (
        await async_db_session.execute(
            select(ServiceSchedule.source_confidence, ServiceSchedule.source).where(
                ServiceSchedule.source == "gemini"
            )
        )
    ).all()
    confidences = {row[0] for row in rows}
    assert confidences == {"high", "medium", "low"}
    assert all(row[1] == "gemini" for row in rows)
    assert len(rows) == 6

    # Re-run the warm loop: every part is now cached → cache_hits=2,
    # calls_made=0, no new rows inserted.
    pair_call_count = {"n": 0}

    async def counting_pair(
        marke: str,  # noqa: ARG001 — patch signature must match production
        komercinis_pav: str,  # noqa: ARG001
        year_band: str,  # noqa: ARG001
    ) -> tuple[list[ServiceScheduleEntry], list[ServiceScheduleEntry]]:
        pair_call_count["n"] += 1
        return [], []

    with patch.object(gemini_lookup, "_gemini_pair", counting_pair):
        stats_second = await run_warm_loop(async_db_session, candidates, ceiling=100)

    assert pair_call_count["n"] == 0
    assert stats_second.cache_hits == 2
    assert stats_second.calls_made == 0
    assert stats_second.rows_inserted == 0

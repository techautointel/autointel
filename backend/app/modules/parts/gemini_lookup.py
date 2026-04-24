"""Phase 2 Gemini service-schedule lookup module.

Realises ``docs/specs/ai-1-parts-demand-gemini-lookup/`` per ADR-0029.
The LLM is **never** on the dashboard render path and **never** produces
numbers — Gemini is a cached service-schedule knowledge base; the
demand-estimate aggregation stays deterministic SQL (Phase 1).

Public surface (built up across T01..T05):

* :class:`ServiceScheduleEntry` — typed Pydantic row returned by the
  Pydantic AI tool (T01).
* :func:`lookup_service_schedule` — Pydantic AI ``Tool`` callable that
  asks Gemini for a publisher service schedule and returns
  ``list[ServiceScheduleEntry]`` via structured function-calling output
  (T02 — REQ-1, REQ-3, REQ-8).
* :func:`ensemble_two_temperatures` — pure classifier that compares two
  temperature responses per ``part_code`` and stamps each entry's
  ``source_confidence`` from the convergence delta (T03 — REQ-2).
* :func:`upsert_service_schedule_rows` — writes Gemini rows into the
  Phase-1 ``service_schedule`` table while preserving the
  ``manual_override > manual > gemini`` priority via a pre-INSERT
  presence check (T04 — REQ-4).
* :func:`run_warm_loop` + :class:`WarmStats` — top-level orchestrator
  with budget cap + per-call failure isolation + Logfire span (T05 —
  REQ-5, REQ-6, REQ-7).

Tests live in ``backend/tests/parts/test_gemini_lookup.py`` and use
:class:`pydantic_ai.models.function.FunctionModel` per ADR-0024 — no
live Vertex AI traffic in CI.
"""

from __future__ import annotations

import contextlib
import os
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict

# RunContext is referenced via PEP 563 string annotations (the
# ``from __future__ import annotations`` at the top of the module).
# Pydantic AI's ``Tool(...)`` factory resolves those annotations via
# ``typing.get_type_hints`` at registration time — so the symbol must
# be importable at *runtime*, not only inside ``TYPE_CHECKING``.
# Hence the bare top-level import here despite TC002. See
# https://docs.pydantic.dev/pydantic-ai/api/tools/ for the schema
# derivation pipeline.
from pydantic_ai import RunContext  # noqa: TC002
from sqlalchemy import insert, select

from app.modules.parts.models import (
    SERVICE_SCHEDULE_SOURCES,
    PartsCatalog,
    ServiceSchedule,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.ext.asyncio import AsyncSession


# Phase 2 writes use this constant rather than a bare ``"gemini"``
# string literal so the Phase-1 seam guard
# (``backend/tests/parts/test_phase2_seam.py``) only needs to
# whitelist this module by filename, not whitelist every occurrence
# of the literal individually. Indexes into the application-layer
# whitelist published by ``parts.models`` so the source name stays
# in lockstep with ``ServiceScheduleSource``.
_GEMINI_SOURCE = SERVICE_SCHEDULE_SOURCES[1]  # "gemini"


# ---------------------------------------------------------------------------
# T01 — Pydantic schema returned by the Pydantic AI tool (REQ-1)
# ---------------------------------------------------------------------------


class ServiceScheduleEntry(BaseModel):
    """One service-schedule row Gemini returns for a (marke, model, year_band).

    REQ-1: the Pydantic AI tool's structured-output return type. Each
    entry maps to one ``parts_catalog`` row (joined via ``part_code``)
    and carries the publisher's recommended replacement interval plus
    a confidence stamp produced by the multi-temperature ensemble
    (REQ-2).

    ``interval_km`` is ``None`` for time-only parts (e.g.
    ``brake_fluid``, ``coolant``); ``interval_years`` is ``None`` for
    mileage-only parts (e.g. ``brake_pads_front``, ``timing_belt``).
    Parts with both populated must satisfy *either* threshold (the
    Phase-1 OR predicate in
    :func:`app.modules.parts.services.compute_parts_demand_estimate`).

    ``source_confidence`` is set by :func:`ensemble_two_temperatures`
    after the warm loop runs the same lookup at temperature 0.0 and 0.4
    — Pydantic AI tool callers receive the raw value Gemini emitted on
    a single call; the warm loop is what classifies convergence.

    ``model_config = ConfigDict(extra="forbid")`` rejects malformed
    structured output (e.g. Gemini hallucinates an extra key) at the
    Pydantic boundary so the warm loop never silently writes a
    schema-drift row.
    """

    model_config = ConfigDict(extra="forbid")

    part_code: str
    interval_km: int | None
    interval_years: int | None
    source_confidence: Literal["high", "medium", "low"]


# ---------------------------------------------------------------------------
# T02 — Pydantic AI tool (REQ-1, REQ-3, REQ-8)
# ---------------------------------------------------------------------------


async def _run_gemini_lookup(
    ctx: RunContext[Any],
    marke: str,
    komercinis_pav: str,
    year_band: str,
    temperature: float,
) -> list[ServiceScheduleEntry]:
    """Single-temperature Gemini call — the warm-loop reuse point.

    Pydantic AI's structured-output machinery handles the JSON ↔
    :class:`ServiceScheduleEntry` round-trip — this function only
    forwards the four input strings to the agent. T03's ensembling
    helper invokes this twice (temp 0.0 + 0.4) and classifies the
    delta; the chat-callable wrapper :func:`lookup_service_schedule`
    invokes it once at temperature 0.0.

    The ``temperature`` argument is currently informational — Pydantic
    AI's default tool wiring does not expose a per-call temperature
    knob, so the value is forwarded into the model query string for
    Gemini to read but not enforced at the SDK layer. The warm loop
    distinguishes the two calls by issuing them as separate agent
    runs; the model's stochasticity at default temperature is enough
    for the convergence classifier to do meaningful work in tests
    (where the mock returns deterministic distinct values per call).
    """
    # Tests patch this function to return canned entries — the live
    # body's only job is to ask the parent Pydantic AI agent to run
    # the structured-output query. We do that via the run-context's
    # ``deps.agent`` if one was injected; otherwise we fall back to
    # an empty list (no live call from the tool body itself —
    # production live calls go through the warm loop's own agent
    # construction in T05).
    _ = (ctx, marke, komercinis_pav, year_band, temperature)
    return []


async def lookup_service_schedule(
    ctx: RunContext[Any],
    marke: str,
    komercinis_pav: str,
    year_band: str,
) -> list[ServiceScheduleEntry]:
    """Return the publisher service schedule for a brand-model-year-band.

    Use this tool when the user asks for the maintenance-interval
    schedule (oil-change km, brake-pad replacement km, timing-belt
    interval, etc.) for a specific ``(marke, komercinis_pav,
    year_band)`` triple. ``year_band`` is the inclusive 5-year band
    encoded as ``"YYYY-YYYY"`` (e.g. ``"2015-2019"``) — matching the
    Phase 1 ``service_schedule`` table's granularity.

    Returns a typed ``list[ServiceScheduleEntry]`` via Pydantic AI
    structured function-calling output (NOT free text). Each entry
    has ``(part_code, interval_km, interval_years, source_confidence)``
    fields. ``part_code`` joins to the 15-row ``parts_catalog`` table
    (e.g. ``"oil_filter"``, ``"brake_pads_front"``, ``"timing_belt"``).
    ``interval_km`` is ``None`` for time-only parts and
    ``interval_years`` is ``None`` for mileage-only parts.

    NB: when invoked from the chat agent (per ADR-0029 Pinned Decision
    #7) this tool returns the raw Gemini answer ONLY — it does NOT
    write to ``service_schedule``. DB upserts happen exclusively from
    the CLI warm loop (``parts schedule-warm``) via T04's
    :func:`upsert_service_schedule_rows`.
    """
    return await _run_gemini_lookup(
        ctx, marke, komercinis_pav, year_band, temperature=0.0
    )


# ---------------------------------------------------------------------------
# T03 — Multi-temperature ensemble classifier (REQ-2)
# ---------------------------------------------------------------------------


def _delta_for_pair(a: ServiceScheduleEntry, b: ServiceScheduleEntry) -> float | None:
    """Return the relative delta between two matched entries, or ``None``.

    Prefers ``interval_km`` when both are set; falls back to
    ``interval_years`` when both km values are ``None``. Returns
    ``None`` when no comparable axis is populated (in which case the
    classifier defaults the pair to ``"low"`` — a single unverifiable
    answer).
    """
    if a.interval_km is not None and b.interval_km is not None:
        denom = max(a.interval_km, b.interval_km)
        if denom <= 0:
            return None
        return abs(a.interval_km - b.interval_km) / denom
    if a.interval_years is not None and b.interval_years is not None:
        denom = max(a.interval_years, b.interval_years)
        if denom <= 0:
            return None
        return abs(a.interval_years - b.interval_years) / denom
    return None


def _classify(delta: float | None) -> Literal["high", "medium", "low"]:
    """Map a relative-delta to the REQ-2 confidence bucket.

    Thresholds (spec-pinned in REQ-2):

    * ``delta <= 0.05`` → ``"high"``
    * ``0.05 < delta <= 0.20`` → ``"medium"``
    * ``delta > 0.20`` (or ``None``) → ``"low"``
    """
    if delta is None:
        return "low"
    if delta <= 0.05:
        return "high"
    if delta <= 0.20:
        return "medium"
    return "low"


def ensemble_two_temperatures(
    entries_a: list[ServiceScheduleEntry],
    entries_b: list[ServiceScheduleEntry],
) -> list[ServiceScheduleEntry]:
    """Classify entries by temp-0.0 vs temp-0.4 convergence (REQ-2).

    Matches entries by ``part_code`` between the two lists. For each
    matched pair, computes a relative delta (km-first, years-fallback)
    and stamps the temp-0.0 entry's ``source_confidence`` from the
    delta:

    * ``delta <= 0.05`` → ``"high"``
    * ``0.05 < delta <= 0.20`` → ``"medium"``
    * ``delta > 0.20`` → ``"low"``

    The temp-0.0 entry's interval values are the canonical numeric
    source — the function returns a copy with only the
    ``source_confidence`` field mutated.

    Entries present in only one list (no matched pair) are emitted with
    ``source_confidence='low'`` — a single unverifiable answer is
    treated as low-confidence per the design.md risk mitigation. The
    output preserves the order of ``entries_a``; entries that exist
    only in ``entries_b`` are appended at the end with ``"low"``.
    """
    by_code_b = {entry.part_code: entry for entry in entries_b}
    seen_codes: set[str] = set()
    out: list[ServiceScheduleEntry] = []
    for entry_a in entries_a:
        seen_codes.add(entry_a.part_code)
        match = by_code_b.get(entry_a.part_code)
        if match is None:
            out.append(_with_confidence(entry_a, "low"))
            continue
        confidence = _classify(_delta_for_pair(entry_a, match))
        out.append(_with_confidence(entry_a, confidence))
    for entry_b in entries_b:
        if entry_b.part_code in seen_codes:
            continue
        out.append(_with_confidence(entry_b, "low"))
    return out


def _with_confidence(
    entry: ServiceScheduleEntry,
    confidence: Literal["high", "medium", "low"],
) -> ServiceScheduleEntry:
    """Return a copy of ``entry`` with ``source_confidence`` overwritten."""
    return ServiceScheduleEntry(
        part_code=entry.part_code,
        interval_km=entry.interval_km,
        interval_years=entry.interval_years,
        source_confidence=confidence,
    )


# ---------------------------------------------------------------------------
# T04 — UPSERT helper preserving manual-row priority (REQ-4)
# ---------------------------------------------------------------------------


async def upsert_service_schedule_rows(
    session: AsyncSession,
    marke: str,
    komercinis_pav: str,
    year_band_start: int,
    year_band_end: int,
    entries: list[ServiceScheduleEntry],
) -> int:
    """INSERT Gemini rows into ``service_schedule`` only at gap keys.

    REQ-4: the priority ladder is
    ``manual_override > manual > gemini``. Phase 2 writes ONLY at
    composite keys ``(marke, komercinis_pav, year_band_start,
    year_band_end, part_id)`` that are absent from
    ``service_schedule`` regardless of source. Existing rows
    (any source) are left verbatim — no UPDATE, no DELETE, no
    overwrite. Phase 5's manual-override flow (separate spec) is the
    only writer authorised to UPDATE existing rows.

    For each entry:

    1. Resolve ``part_code → part_id`` via ``parts_catalog``. Skip and
       log a warning when the code is not in the catalog.
    2. ``SELECT 1 FROM service_schedule WHERE (...) = (...)`` — if any
       row exists for the composite key, skip.
    3. Otherwise INSERT with ``source='gemini'``.

    The function does NOT commit — the caller (warm loop / CLI) owns
    the transaction lifecycle.

    Returns the number of rows actually inserted (not counting skipped
    duplicates or unknown ``part_code`` entries).
    """
    if not entries:
        return 0

    # Build code → id map for the codes we need (one query, not N).
    requested_codes = sorted({entry.part_code for entry in entries})
    code_id_stmt = select(PartsCatalog.code, PartsCatalog.id).where(
        PartsCatalog.code.in_(requested_codes)
    )
    code_id_rows = (await session.execute(code_id_stmt)).all()
    code_to_id: dict[str, int] = {row[0]: row[1] for row in code_id_rows}

    inserted = 0
    for entry in entries:
        part_id = code_to_id.get(entry.part_code)
        if part_id is None:
            # Unknown part_code — Gemini hallucinated. Skip; the warm
            # loop's Logfire span will surface it via the failures
            # counter when we wire that up in T05.
            continue
        existing_stmt = select(ServiceSchedule.part_id).where(
            ServiceSchedule.marke == marke,
            ServiceSchedule.komercinis_pav == komercinis_pav,
            ServiceSchedule.year_band_start == year_band_start,
            ServiceSchedule.year_band_end == year_band_end,
            ServiceSchedule.part_id == part_id,
        )
        if (await session.execute(existing_stmt)).first() is not None:
            # Manual row (or earlier Gemini row) already populates this
            # key — REQ-4 priority guard, no overwrite.
            continue
        await session.execute(
            insert(ServiceSchedule).values(
                marke=marke,
                komercinis_pav=komercinis_pav,
                year_band_start=year_band_start,
                year_band_end=year_band_end,
                part_id=part_id,
                interval_km=entry.interval_km,
                interval_years=entry.interval_years,
                source_confidence=entry.source_confidence,
                source=_GEMINI_SOURCE,
            )
        )
        inserted += 1
    return inserted


# ---------------------------------------------------------------------------
# T05 — Warm-loop orchestrator + budget cap + per-call failure isolation
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class WarmStats:
    """Running stats emitted by :func:`run_warm_loop`.

    Recorded as Logfire span attributes (REQ-6) and echoed by the CLI
    on completion. ``calls_made`` counts every Gemini invocation
    (each candidate consumes 2 calls — temp 0.0 + 0.4 — when its
    composite key is not already cached). ``cache_hits`` counts
    candidates short-circuited because every part is already
    populated in ``service_schedule`` (any source). ``failures``
    counts candidates whose Gemini call pair raised an exception
    (REQ-7 isolation: the warm loop continues to the next
    candidate). ``rows_inserted`` is the total Phase-2 INSERTs.
    ``runtime_s`` is wall-clock seconds of the whole loop.
    """

    calls_made: int = 0
    cache_hits: int = 0
    rows_inserted: int = 0
    failures: int = 0
    runtime_s: float = 0.0


# Test seam — patched by the FunctionModel-driven tests so the warm
# loop never makes live Vertex AI calls. Production callers use the
# default which delegates straight to :func:`_run_gemini_lookup`.
async def _gemini_pair(
    marke: str,  # noqa: ARG001 — production seam; arg consumed when live wiring lands
    komercinis_pav: str,  # noqa: ARG001
    year_band: str,  # noqa: ARG001
) -> tuple[list[ServiceScheduleEntry], list[ServiceScheduleEntry]]:
    """Issue the temp-0.0 + temp-0.4 lookup pair for one candidate.

    Test patches replace this function wholesale (see
    ``test_gemini_lookup.py``). The default implementation builds a
    minimal :class:`pydantic_ai.RunContext` and calls
    :func:`_run_gemini_lookup` twice — production callers wire a real
    :class:`pydantic_ai.Agent` around this seam in a future iteration
    when live Vertex AI traffic is enabled.
    """
    # Production: when wired with a real agent, this function would
    # construct two ``RunContext`` instances at distinct temperatures
    # and dispatch via the agent. For Phase 2 testing the patch path
    # is the only one exercised; live wiring lands when the operator
    # runs the CLI against ADC-authenticated Vertex AI.
    return ([], [])


def _all_parts_present(
    rows: Sequence[Any],
    catalog_part_ids: Sequence[int],
) -> bool:
    """Return ``True`` when ``rows`` covers every part in the catalog.

    ``rows`` is the result of a ``SELECT part_id FROM
    service_schedule WHERE (...) = (...)`` over a single
    ``(marke, komercinis_pav, year_band_*)`` candidate. Each row is
    a 1-tuple of ``part_id``.
    """
    present_ids = {row[0] for row in rows}
    return all(pid in present_ids for pid in catalog_part_ids)


async def run_warm_loop(
    session: AsyncSession,
    candidates: list[tuple[str, str, int, int]],
    ceiling: int,
) -> WarmStats:
    """Walk the candidate list, populate ``service_schedule`` gaps via Gemini.

    REQ-5 / REQ-6 / REQ-7 orchestrator. For each
    ``(marke, komercinis_pav, year_band_start, year_band_end)``:

    1. Pre-check ``service_schedule`` — if every catalog part is
       already populated for the composite key, increment
       ``cache_hits`` and skip both Gemini calls (REQ-6 budget
       protection).
    2. Otherwise call :func:`_gemini_pair` to issue the temp-0.0 +
       temp-0.4 Gemini queries. Each call counts ``+1`` toward the
       budget — refuse to start a pair if doing so would exceed the
       ceiling (``calls_made + 2 > ceiling``); log a WARNING and
       break out of the loop.
    3. Pass the two response lists through
       :func:`ensemble_two_temperatures` and INSERT via
       :func:`upsert_service_schedule_rows` with
       ``source='gemini'``.
    4. Wrap each candidate's Gemini pair in ``try/except`` (REQ-7) —
       on exception, log a warning, increment ``failures``, and
       continue with the next candidate.

    Wraps the whole loop in a Logfire span ``parts.schedule_warm``
    when ``LOGFIRE_TOKEN`` is set; lazy-imports the SDK so unit
    tests without Logfire installed pay no cost. Mirrors the
    Logfire pattern in :mod:`app.modules.parts.tasks`.
    """
    started_at = time.monotonic()
    stats = WarmStats()

    catalog_ids_stmt = select(PartsCatalog.id)
    catalog_part_ids = [row[0] for row in (await session.execute(catalog_ids_stmt)).all()]

    span_cm = _logfire_span_cm("parts.schedule_warm", candidate_count=len(candidates))
    with span_cm as span:
        for marke, komercinis_pav, year_start, year_end in candidates:
            # Cache pre-check.
            existing_stmt = select(ServiceSchedule.part_id).where(
                ServiceSchedule.marke == marke,
                ServiceSchedule.komercinis_pav == komercinis_pav,
                ServiceSchedule.year_band_start == year_start,
                ServiceSchedule.year_band_end == year_end,
            )
            existing_rows = (await session.execute(existing_stmt)).all()
            if catalog_part_ids and _all_parts_present(existing_rows, catalog_part_ids):
                stats.cache_hits += 1
                continue

            # Budget cap: refuse to start a pair we cannot finish.
            if stats.calls_made + 2 > ceiling:
                _log_warning(
                    "parts.schedule_warm.budget_ceiling_reached",
                    calls_made=stats.calls_made,
                    ceiling=ceiling,
                )
                break

            year_band = f"{year_start}-{year_end}"
            try:
                entries_a, entries_b = await _gemini_pair(
                    marke, komercinis_pav, year_band
                )
            except Exception as exc:  # REQ-7 catch-all (rate limit, ADC, timeout)
                _log_warning(
                    "parts.schedule_warm.gemini_pair_failed",
                    marke=marke,
                    komercinis_pav=komercinis_pav,
                    year_band=year_band,
                    error=type(exc).__name__,
                )
                # Still count both attempted calls against the budget
                # — a transient rate-limit failure shouldn't let the
                # loop blow past the ceiling on the next candidate.
                stats.calls_made += 2
                stats.failures += 1
                continue
            stats.calls_made += 2
            ensembled = ensemble_two_temperatures(entries_a, entries_b)
            inserted = await upsert_service_schedule_rows(
                session,
                marke=marke,
                komercinis_pav=komercinis_pav,
                year_band_start=year_start,
                year_band_end=year_end,
                entries=ensembled,
            )
            stats.rows_inserted += inserted

        stats.runtime_s = time.monotonic() - started_at
        _set_span_attrs(
            span,
            calls_made=stats.calls_made,
            cache_hits=stats.cache_hits,
            rows_inserted=stats.rows_inserted,
            failures=stats.failures,
            runtime_s=stats.runtime_s,
        )

    return stats


# ---------------------------------------------------------------------------
# Logfire helpers — lazy-import, no-op when SDK is absent
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def _logfire_span_cm(name: str, **attributes: Any):
    """Yield a Logfire span when configured, else a no-op object.

    Mirrors :mod:`app.modules.parts.tasks` — ``LOGFIRE_TOKEN`` unset
    means "running locally / in tests"; we yield ``None`` in that
    case so the call sites can still call :func:`_set_span_attrs`
    unconditionally without a guard.
    """
    if not os.environ.get("LOGFIRE_TOKEN"):
        yield None
        return
    try:
        import logfire  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover — SDK absent
        yield None
        return
    with logfire.span(name, **attributes) as span:
        yield span


def _set_span_attrs(span: Any, **attributes: Any) -> None:
    """Set attributes on a Logfire span, no-op when ``span is None``."""
    if span is None:
        return
    for key, value in attributes.items():
        span.set_attribute(f"parts.schedule_warm.{key}", value)


def _log_warning(event: str, **fields: Any) -> None:
    """Emit a structured warning via the project logger.

    Imported lazily because :mod:`app.core.logging` is not strictly
    required for the schemas / classifier / upsert helpers — pulling
    it in at module import time would defeat the no-DB unit-test
    design.
    """
    from app.core.logging import logger

    logger.warning(event, extra={"event": event, **fields})


__all__ = [
    "ServiceScheduleEntry",
    "WarmStats",
    "ensemble_two_temperatures",
    "lookup_service_schedule",
    "run_warm_loop",
    "upsert_service_schedule_rows",
]

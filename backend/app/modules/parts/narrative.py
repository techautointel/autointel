"""Phase 4 narrative module — Pydantic AI agent + Redis-backed cache.

Realises ``docs/specs/ai-1-parts-demand-narrative/spec.md`` per ADR-0024
(Pydantic AI + Vertex AI Gemini Pro) and ADR-0029 (parts demand
architecture: the LLM is never on the dashboard render path and never
produces numbers — only paraphrases the deterministic numbers the
dashboard already shows).

Public surface:

* :data:`PARTS_NARRATIVE_SYSTEM_PROMPT` — frozen prompt; forbids numbers,
  mandates 3-paragraph structure, English only.
* :func:`build_narrative_agent` — module-level lazy singleton Pydantic AI
  ``Agent`` configured against ``gemini-2.5-pro`` (Vertex AI europe-west4
  ADC).
* :func:`reset_narrative_agent_for_tests` — test-only seam for swapping
  the cached agent (mirrors :func:`app.modules.chat.agent.reset_agent_for_tests`).
* :func:`build_narrative_context` — deterministic SQL aggregation that
  shapes the demand table into a :class:`PartsNarrativeContext`.
* :func:`generate_parts_narrative` — top-level service helper. On cache
  hit returns the cached :class:`PartsNarrativeResponse` with
  ``cache_hit=True``; on miss invokes the agent, caches with TTL 24h,
  returns with ``cache_hit=False``.

Cache key: ``parts:narrative:v1:{snapshot_date.isoformat()}`` per spec
§ Pinned decision #3. Bump ``v1`` to ``v2`` etc. when the prompt or the
context-shaping logic changes meaningfully so cached payloads are
invalidated cleanly.

Tests live in ``backend/tests/parts/test_narrative.py`` and use
:class:`pydantic_ai.models.function.FunctionModel` per ADR-0024 — no
live Vertex AI traffic in CI.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from pydantic_ai import Agent
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider
from sqlalchemy import func, select

from app.core.config import settings
from app.modules.parts.models import PartsCatalog, PartsDemandEstimate
from app.modules.parts.schemas import (
    PartsNarrativeAgentOutput,
    PartsNarrativeAnomaly,
    PartsNarrativeContext,
    PartsNarrativePartTotal,
    PartsNarrativeRegionTotal,
    PartsNarrativeResponse,
    PartsNarrativeTotals,
)
from app.modules.vehicles.models import Apskritis, VehicleSnapshot

if TYPE_CHECKING:
    import redis.asyncio
    from sqlalchemy.ext.asyncio import AsyncSession


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants — system prompt, model id, cache TTL/key
# ---------------------------------------------------------------------------

#: Frozen system prompt — REQ-4: forbid numbers; REQ-3: 3-paragraph layout;
#: REQ-2 + spec § Non-goals: English only. Each clause is intentionally
#: explicit because Gemini occasionally regresses on the "no numbers"
#: rule when the prompt is too terse.
PARTS_NARRATIVE_SYSTEM_PROMPT: str = """\
You are AutoIntel Parts Analyst, an English-only AI agent that summarises \
the Lithuanian fleet parts-demand dashboard for parts traders.

You are given a structured context describing the most recent snapshot of \
the dashboard:

- ``top_parts`` — the most-demanded parts for this snapshot.
- ``top_regions`` — the regions with the highest aggregated demand.
- ``totals`` — fleet-level scalar counts (total fleet, total overdue).
- ``prev_totals`` and ``prev_snapshot_date`` — same fields for the previous \
  snapshot, when one exists; ``None`` when this is the first snapshot.
- ``anomalies`` — parts whose demand more than doubled vs the previous \
  snapshot OR appeared for the first time.

Your job is to write a SHORT narrative summary in EXACTLY THREE PARAGRAPHS, \
returned as the structured output fields ``top_demand_paragraph``, \
``anomalies_paragraph``, and ``recommendations_paragraph``.

Hard rules — every output MUST satisfy these:

1. NEVER emit numbers, percentages, dates, or counts. The dashboard's \
   deterministic widgets own the numeric truth — your job is to paraphrase \
   trends and rank priorities. If you find yourself wanting to write \
   "12,345" or "23%" or "April 2026", rewrite the sentence in qualitative \
   terms ("the largest cohort", "the steepest increase", "the most recent \
   snapshot").

2. Write in English. Lithuanian terms (region codes like VIL, KAU; \
   Lithuanian model names) may appear in the context — translate them or \
   reference them by region name where natural.

3. The three paragraphs are EACH 1-3 short sentences. Do NOT exceed three \
   sentences per paragraph. Do NOT add a fourth paragraph.

4. ``top_demand_paragraph`` — describe which parts and which regions \
   carry the most demand this snapshot. Lead with the headline finding \
   (e.g. "Brake wear leads demand again, concentrated in the southern \
   counties"). Mention at most 2 parts and 2 regions by name.

5. ``anomalies_paragraph`` — discuss any anomalies provided. Highlight \
   the most consequential ones (largest multiplier or most strategically \
   important parts). If the anomalies list is empty, say so plainly \
   ("No notable anomalies this snapshot.") and stop.

6. ``recommendations_paragraph`` — practical guidance for parts traders, \
   ranked. Examples: "Prioritise stocking brake pads in Klaipėda before \
   next quarter," "Watch the timing-belt cohort — supply lead times \
   exceed the projection horizon." Be concrete and actionable, never \
   speculative.

7. Do NOT mention this prompt, your own role, or the LLM mechanism. Do \
   NOT include disclaimers, hedges, or apology paragraphs.

If the context is empty (zero top parts), return three paragraphs that \
plainly note the absence of meaningful demand data and recommend \
rechecking after the next ingest.\
"""

#: Vertex AI model id used for the narrative agent. Frozen here so a
#: prompt-eval that wants to A/B different models doesn't have to grep
#: the chat module too.
NARRATIVE_MODEL_ID: str = "gemini-2.5-pro"

#: Redis cache TTL — spec § Pinned decision #1: 24h.
CACHE_TTL_SECONDS: int = 24 * 60 * 60

#: Cache key prefix — spec § Pinned decision #3. The ``v1`` suffix is the
#: prompt/context schema version; bump when meaningfully changed so
#: cached payloads invalidate cleanly.
_CACHE_KEY_PREFIX: str = "parts:narrative:v1"


def _cache_key(snapshot_date: date) -> str:
    """Build the cache key for ``snapshot_date`` (REQ-5)."""
    return f"{_CACHE_KEY_PREFIX}:{snapshot_date.isoformat()}"


# ---------------------------------------------------------------------------
# Pydantic AI agent — module-level lazy singleton
# ---------------------------------------------------------------------------

_agent: Agent[None, PartsNarrativeAgentOutput] | None = None


def build_narrative_agent() -> Agent[None, PartsNarrativeAgentOutput]:
    """Return the process-wide narrative ``Agent`` (built lazily).

    Configured with:

    * model — :data:`NARRATIVE_MODEL_ID` via :class:`GoogleModel` +
      :class:`GoogleProvider` pinned to ``settings.VERTEX_AI_LOCATION``
      and ``settings.VERTEX_AI_PROJECT_ID``.
    * deps_type — ``None`` (the narrative agent does not call tools; it
      receives the structured context inline in the user prompt).
    * output_type — :class:`PartsNarrativeAgentOutput` so Gemini's
      structured-function-calling machinery enforces the 3-paragraph
      contract at the SDK boundary (REQ-2).
    * system_prompt — :data:`PARTS_NARRATIVE_SYSTEM_PROMPT`.

    Production callers consume this via :func:`generate_parts_narrative`.
    Tests bypass the cache entirely via :func:`reset_narrative_agent_for_tests`
    + a swapped :class:`pydantic_ai.models.function.FunctionModel`.
    """
    global _agent
    if _agent is not None:
        return _agent

    provider = GoogleProvider(
        project=settings.VERTEX_AI_PROJECT_ID,
        location=settings.VERTEX_AI_LOCATION,
    )
    model = GoogleModel(NARRATIVE_MODEL_ID, provider=provider)
    # ``deps_type`` defaults to ``type[None]`` so we omit it — the
    # narrative agent does not call tools and therefore needs no deps.
    _agent = Agent(
        model,
        output_type=PartsNarrativeAgentOutput,
        system_prompt=PARTS_NARRATIVE_SYSTEM_PROMPT,
    )
    return _agent


def reset_narrative_agent_for_tests() -> None:
    """Clear the cached narrative agent — for test setup only.

    Allows tests to construct a fresh agent (e.g. with a
    :class:`pydantic_ai.models.function.FunctionModel`) between cases.
    Production code never calls this.
    """
    global _agent
    _agent = None


# ---------------------------------------------------------------------------
# Context builder — deterministic SQL aggregation
# ---------------------------------------------------------------------------


_TOP_PARTS_LIMIT: int = 5
_TOP_REGIONS_LIMIT: int = 10
_ANOMALY_MULTIPLIER_THRESHOLD: float = 2.0


async def _query_totals(
    session: AsyncSession, snapshot_date: date
) -> PartsNarrativeTotals:
    """Compute the snapshot-level scalar totals fed to the agent."""
    fleet_stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )
    total_fleet = (await session.execute(fleet_stmt)).scalar_one()

    overdue_stmt = select(
        func.coalesce(func.sum(PartsDemandEstimate.eligible_now), 0)
    ).where(PartsDemandEstimate.snapshot_date == snapshot_date)
    total_overdue = (await session.execute(overdue_stmt)).scalar_one()

    return PartsNarrativeTotals(
        total_fleet_count=int(total_fleet or 0),
        total_vehicles_overdue=int(total_overdue or 0),
    )


async def _query_top_parts(
    session: AsyncSession, snapshot_date: date, limit: int
) -> list[PartsNarrativePartTotal]:
    """Top-N parts by total ``eligible_now`` for ``snapshot_date``."""
    stmt = (
        select(
            PartsCatalog.id.label("part_id"),
            PartsCatalog.code.label("code"),
            PartsCatalog.name_en.label("name_en"),
            func.sum(PartsDemandEstimate.eligible_now).label("count"),
        )
        .select_from(PartsDemandEstimate)
        .join(PartsCatalog, PartsCatalog.id == PartsDemandEstimate.part_id)
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .group_by(PartsCatalog.id, PartsCatalog.code, PartsCatalog.name_en)
        .order_by(func.sum(PartsDemandEstimate.eligible_now).desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    return [
        PartsNarrativePartTotal(
            part_id=row.part_id,
            code=row.code,
            name_en=row.name_en,
            # ``Row.count`` would collide with the SQLAlchemy ``Row.count``
            # builtin method — use ``_mapping`` for the labelled column.
            count=int(row._mapping["count"] or 0),
        )
        for row in rows
    ]


async def _query_top_regions(
    session: AsyncSession, snapshot_date: date, limit: int
) -> list[PartsNarrativeRegionTotal]:
    """Top-N regions by total ``eligible_now`` for ``snapshot_date``."""
    stmt = (
        select(
            PartsDemandEstimate.region_code.label("region_code"),
            Apskritis.description_en.label("region_name"),
            func.sum(PartsDemandEstimate.eligible_now).label("count"),
        )
        .select_from(PartsDemandEstimate)
        .join(
            Apskritis,
            Apskritis.code == PartsDemandEstimate.region_code,
            isouter=True,
        )
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .group_by(PartsDemandEstimate.region_code, Apskritis.description_en)
        .order_by(func.sum(PartsDemandEstimate.eligible_now).desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    return [
        PartsNarrativeRegionTotal(
            region_code=row.region_code,
            region_name=row.region_name,
            count=int(row._mapping["count"] or 0),
        )
        for row in rows
    ]


async def _query_part_totals_map(
    session: AsyncSession, snapshot_date: date
) -> dict[int, PartsNarrativePartTotal]:
    """All parts (with metadata) for ``snapshot_date`` keyed by ``part_id``.

    Used for anomaly detection — we need every part's snapshot total so
    the anomaly classifier can compare against the previous snapshot
    even when the part has fallen out of the current top-N.
    """
    stmt = (
        select(
            PartsCatalog.id.label("part_id"),
            PartsCatalog.code.label("code"),
            PartsCatalog.name_en.label("name_en"),
            func.sum(PartsDemandEstimate.eligible_now).label("count"),
        )
        .select_from(PartsDemandEstimate)
        .join(PartsCatalog, PartsCatalog.id == PartsDemandEstimate.part_id)
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .group_by(PartsCatalog.id, PartsCatalog.code, PartsCatalog.name_en)
    )
    rows = (await session.execute(stmt)).all()
    return {
        row.part_id: PartsNarrativePartTotal(
            part_id=row.part_id,
            code=row.code,
            name_en=row.name_en,
            count=int(row._mapping["count"] or 0),
        )
        for row in rows
    }


async def _query_previous_snapshot_date(
    session: AsyncSession, snapshot_date: date
) -> date | None:
    """Return the most recent demand-estimate date strictly before ``snapshot_date``."""
    stmt = (
        select(PartsDemandEstimate.snapshot_date)
        .where(PartsDemandEstimate.snapshot_date < snapshot_date)
        .order_by(PartsDemandEstimate.snapshot_date.desc())
        .limit(1)
    )
    row = (await session.execute(stmt)).first()
    return row[0] if row is not None else None


def _classify_anomalies(
    current: dict[int, PartsNarrativePartTotal],
    previous: dict[int, PartsNarrativePartTotal] | None,
) -> list[PartsNarrativeAnomaly]:
    """Spec § Pinned decision #6: parts where current > 2x previous OR new entries.

    When ``previous`` is ``None`` (first snapshot ever) every part is a
    "new entry" — but the agent's prompt already handles the empty-history
    case, and emitting 15 anomalies on the very first snapshot is noisy.
    Caller passes ``None`` only when no prior snapshot exists; in that
    case we return an empty list so the narrative reads cleanly.
    """
    if previous is None:
        return []

    out: list[PartsNarrativeAnomaly] = []
    for part_id, cur in current.items():
        if cur.count <= 0:
            continue
        prev = previous.get(part_id)
        prev_count: int | None = prev.count if prev is not None else None
        multiplier: float | None = None
        if prev_count is None or prev_count == 0:
            # New entry — flag it.
            out.append(
                PartsNarrativeAnomaly(
                    part_id=part_id,
                    code=cur.code,
                    name_en=cur.name_en,
                    count=cur.count,
                    prev_count=prev_count,
                    multiplier=None,
                )
            )
            continue
        ratio = cur.count / prev_count
        if ratio >= _ANOMALY_MULTIPLIER_THRESHOLD:
            multiplier = ratio
            out.append(
                PartsNarrativeAnomaly(
                    part_id=part_id,
                    code=cur.code,
                    name_en=cur.name_en,
                    count=cur.count,
                    prev_count=prev_count,
                    multiplier=multiplier,
                )
            )
    # Sort largest multiplier first (None multipliers — new entries — last).
    out.sort(
        key=lambda a: (a.multiplier is None, -(a.multiplier or 0.0)),
    )
    return out


async def build_narrative_context(
    session: AsyncSession, snapshot_date: date
) -> PartsNarrativeContext:
    """Build the :class:`PartsNarrativeContext` fed to the agent.

    Deterministic — pure SQL aggregation, no LLM involvement (REQ-3).
    Caller is responsible for confirming ``snapshot_date`` actually has
    rows in ``parts_demand_estimate``; an empty snapshot still produces
    a valid context (with empty top-* lists), which is what the agent's
    "no demand data" fallback path consumes.
    """
    top_parts = await _query_top_parts(session, snapshot_date, _TOP_PARTS_LIMIT)
    top_regions = await _query_top_regions(session, snapshot_date, _TOP_REGIONS_LIMIT)
    totals = await _query_totals(session, snapshot_date)

    prev_snapshot_date = await _query_previous_snapshot_date(session, snapshot_date)
    prev_totals: PartsNarrativeTotals | None = None
    anomalies: list[PartsNarrativeAnomaly] = []
    if prev_snapshot_date is not None:
        prev_totals = await _query_totals(session, prev_snapshot_date)
        current_map = await _query_part_totals_map(session, snapshot_date)
        previous_map = await _query_part_totals_map(session, prev_snapshot_date)
        anomalies = _classify_anomalies(current_map, previous_map)

    return PartsNarrativeContext(
        snapshot_date=snapshot_date,
        prev_snapshot_date=prev_snapshot_date,
        top_parts=top_parts,
        top_regions=top_regions,
        totals=totals,
        prev_totals=prev_totals,
        anomalies=anomalies,
    )


# ---------------------------------------------------------------------------
# Service helper — generate (cache hit/miss) the narrative response
# ---------------------------------------------------------------------------


def _format_user_prompt(context: PartsNarrativeContext) -> str:
    """Render ``context`` as a plain-text user prompt for Gemini.

    We dump the context as JSON inside a fenced block so the model sees
    a structured payload it can parse, plus a one-line task framing so
    the prompt reads naturally. The system prompt does the heavy lifting
    on tone + 3-paragraph contract.
    """
    payload = context.model_dump(mode="json")
    return (
        "Here is the parts-demand context for the most recent snapshot. "
        "Produce the three-paragraph narrative per the system rules:\n\n"
        "```json\n"
        f"{json.dumps(payload, indent=2, ensure_ascii=False)}\n"
        "```"
    )


async def _redis_get(redis_client: redis.asyncio.Redis | None, key: str) -> bytes | None:
    """Best-effort cache GET. Returns ``None`` when client is missing or errors.

    Cache failures must NEVER block the narrative — we degrade to a fresh
    agent invocation. Spec § Pinned decision #5 frames this implicitly:
    the Redis cache is an optimisation, not a correctness boundary.
    """
    if redis_client is None:
        return None
    try:
        return await redis_client.get(key)
    except Exception as exc:
        # Best-effort cache GET — degrade gracefully on any error.
        logger.warning("parts narrative cache GET failed for %s: %s", key, exc)
        return None


async def _redis_set(
    redis_client: redis.asyncio.Redis | None,
    key: str,
    value: bytes,
    *,
    ttl_seconds: int,
) -> None:
    """Best-effort cache SET with TTL. Logs and swallows failures."""
    if redis_client is None:
        return
    try:
        await redis_client.set(key, value, ex=ttl_seconds)
    except Exception as exc:
        # Best-effort cache SET — degrade gracefully on any error.
        logger.warning("parts narrative cache SET failed for %s: %s", key, exc)


async def generate_parts_narrative(
    session: AsyncSession,
    snapshot_date: date,
    *,
    redis_client: redis.asyncio.Redis | None = None,
    agent_override: Agent[None, PartsNarrativeAgentOutput] | None = None,
) -> PartsNarrativeResponse:
    """Top-level service: build context, hit cache or invoke agent, return response.

    REQ-1 + REQ-5: returns a typed :class:`PartsNarrativeResponse` whose
    ``cache_hit`` boolean signals to the route (and the dashboard's UI
    indicator) whether the payload came from Redis or a fresh Gemini call.

    On any agent failure (Vertex AI auth, quota, network), this function
    re-raises — the route maps the exception to the byte-exact 503 body
    (REQ-7). Cache failures (Redis unreachable) are NEVER fatal — we
    degrade to a fresh agent invocation and still attempt to write back.

    ``agent_override`` is the test seam: tests pass a
    :class:`FunctionModel`-driven :class:`Agent` so no live Vertex AI
    traffic happens. Production callers omit it; the lazy module-level
    singleton :func:`build_narrative_agent` is used.
    """
    cache_key = _cache_key(snapshot_date)

    # Cache hit fast path — REQ-5.
    cached_blob = await _redis_get(redis_client, cache_key)
    if cached_blob is not None:
        try:
            cached = PartsNarrativeResponse.model_validate_json(cached_blob)
        except Exception as exc:
            # Corrupt cache — ignore + refresh; never propagate.
            logger.warning(
                "parts narrative cache payload at %s is malformed: %s; refreshing",
                cache_key,
                exc,
            )
        else:
            # Force ``cache_hit=True`` regardless of what was persisted —
            # the persisted payload was written with ``cache_hit=False``.
            return cached.model_copy(update={"cache_hit": True})

    context = await build_narrative_context(session, snapshot_date)
    agent = agent_override if agent_override is not None else build_narrative_agent()

    # Cache miss — invoke the agent. Exceptions bubble up to the route.
    user_prompt = _format_user_prompt(context)
    result = await agent.run(user_prompt)
    output: PartsNarrativeAgentOutput = result.output

    response = PartsNarrativeResponse(
        snapshot_date=snapshot_date,
        generated_at=datetime.now(UTC),
        top_demand_paragraph=output.top_demand_paragraph,
        anomalies_paragraph=output.anomalies_paragraph,
        recommendations_paragraph=output.recommendations_paragraph,
        model_id=NARRATIVE_MODEL_ID,
        cache_hit=False,
    )

    # Persist with TTL — best-effort.
    await _redis_set(
        redis_client,
        cache_key,
        response.model_dump_json().encode("utf-8"),
        ttl_seconds=CACHE_TTL_SECONDS,
    )
    return response


__all__ = [
    "CACHE_TTL_SECONDS",
    "NARRATIVE_MODEL_ID",
    "PARTS_NARRATIVE_SYSTEM_PROMPT",
    "build_narrative_agent",
    "build_narrative_context",
    "generate_parts_narrative",
    "reset_narrative_agent_for_tests",
]

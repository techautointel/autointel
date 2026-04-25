"""Pydantic v2 response schemas for the ``/api/v1/parts/*`` endpoints (T02).

Five endpoints + 11 schema classes per REQ-7..REQ-11. Wire format is
snake_case verbatim — same convention as ``vehicles.schemas`` and
``lib/regional.ts`` so the frontend snake_case wire types map
byte-identically.

Closed-set fields use ``Literal[...]`` typing matching the
application-layer whitelists declared in :mod:`app.modules.parts.models`.

Phase 4 (``ai-1-parts-demand-narrative``) extends this module with
``PartsNarrativeContext`` (the structured input the LLM receives — top
parts, top regions, totals, anomalies) and ``PartsNarrativeResponse``
(the 3-paragraph wire payload returned by ``GET /parts/narrative``).
The agent's structured-output type — :class:`PartsNarrativeAgentOutput`
— is the strict 3-paragraph subset; the route wraps the agent output
with metadata (``snapshot_date``, ``generated_at``, ``model_id``,
``cache_hit``) before returning it to the client.
"""

from __future__ import annotations

from datetime import (
    date,  # noqa: TC003 — runtime-resolved by Pydantic for date-string coercion
    datetime,  # noqa: TC003 — runtime-resolved for Pydantic ISO-8601 coercion
)
from typing import Literal

from pydantic import BaseModel, ConfigDict

# ---------------------------------------------------------------------------
# REQ-7: GET /api/v1/parts/catalog
# ---------------------------------------------------------------------------


class PartItem(BaseModel):
    """One row in the parts catalog (REQ-7).

    Returned by ``/api/v1/parts/catalog`` ordered by ``display_order`` ASC.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name_en: str
    category: Literal["consumable", "wear"]
    display_order: int


class PartsCatalogResponse(BaseModel):
    """Envelope for ``GET /api/v1/parts/catalog`` (REQ-7).

    Independent of any snapshot — the catalog is identical regardless
    of ``parts_demand_estimate`` state.
    """

    model_config = ConfigDict(from_attributes=True)

    items: list[PartItem]


# ---------------------------------------------------------------------------
# REQ-8: GET /api/v1/parts/demand
# ---------------------------------------------------------------------------


class DemandRow(BaseModel):
    """One row in the demand response (REQ-8).

    Carries every ``parts_demand_estimate`` column plus the joined
    ``parts_catalog.code`` + ``parts_catalog.name_en`` for the
    convenience of the frontend (avoids a second roundtrip when
    rendering demand items by part name).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    marke: str
    komercinis_pav: str
    region_code: str
    part_id: int
    code: str
    name_en: str
    eligible_now: int
    projected_3mo: int
    projected_6mo: int
    projected_12mo: int
    mean_age_years: float | None
    mean_mileage_km: float | None
    confidence_lower: int
    confidence_upper: int
    # Phase 3 (REQ-4): per-window 80% confidence intervals from cohort
    # p10 / p90 annual km. NULL for Phase 1 / Phase 2 historical rows.
    projected_3mo_lower: int | None = None
    projected_3mo_upper: int | None = None
    projected_6mo_lower: int | None = None
    projected_6mo_upper: int | None = None
    projected_12mo_lower: int | None = None
    projected_12mo_upper: int | None = None


class DemandResponse(BaseModel):
    """Envelope for ``GET /api/v1/parts/demand`` (REQ-8)."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[DemandRow]


# ---------------------------------------------------------------------------
# REQ-9: GET /api/v1/parts/demand/top-by-region
# ---------------------------------------------------------------------------


class TopByRegionItem(BaseModel):
    """One region in the top-by-region response (REQ-9)."""

    model_config = ConfigDict(from_attributes=True)

    region_code: str
    region_name: str | None
    eligible_now: int
    projected_3mo: int
    projected_6mo: int
    projected_12mo: int
    confidence_lower: int
    confidence_upper: int


class TopByRegionResponse(BaseModel):
    """Envelope for ``GET /api/v1/parts/demand/top-by-region`` (REQ-9)."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    part_id: int
    items: list[TopByRegionItem]


# ---------------------------------------------------------------------------
# REQ-10: GET /api/v1/parts/demand/top-by-brand
# ---------------------------------------------------------------------------


class TopByBrandItem(BaseModel):
    """One brand+model row in the top-by-brand response (REQ-10)."""

    model_config = ConfigDict(from_attributes=True)

    marke: str
    komercinis_pav: str
    eligible_now: int
    projected_3mo: int
    projected_6mo: int
    projected_12mo: int
    confidence_lower: int
    confidence_upper: int


class TopByBrandResponse(BaseModel):
    """Envelope for ``GET /api/v1/parts/demand/top-by-brand`` (REQ-10)."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    part_id: int
    region: str | None
    items: list[TopByBrandItem]


# ---------------------------------------------------------------------------
# REQ-11: GET /api/v1/parts/demand/summary
# ---------------------------------------------------------------------------


class KpiTopPart(BaseModel):
    """Top-demand part KPI tile (REQ-11)."""

    model_config = ConfigDict(from_attributes=True)

    part_id: int
    code: str
    name_en: str
    count: int


class KpiTopRegion(BaseModel):
    """Top-demand region KPI tile (REQ-11)."""

    model_config = ConfigDict(from_attributes=True)

    region_code: str
    region_name: str | None
    count: int


class DemandSummaryResponse(BaseModel):
    """Envelope for ``GET /api/v1/parts/demand/summary`` (REQ-11).

    Flat shape (no items array) — drives the 4-tile KPI row of the
    ``/parts-forecast`` dashboard.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    total_fleet_count: int
    total_vehicles_overdue: int
    top_part: KpiTopPart | None
    top_region: KpiTopRegion | None


# ---------------------------------------------------------------------------
# Phase 4 (ai-1-parts-demand-narrative): GET /api/v1/parts/narrative
# ---------------------------------------------------------------------------


class PartsNarrativePartTotal(BaseModel):
    """One ``(part_id, code, name_en, count)`` tuple in the narrative context.

    Phase 4 (REQ-3): the agent receives a SUMMARY of the demand table —
    NOT raw rows — so the prompt stays small and the LLM cannot peek at
    individual ``(marke, komercinis_pav, region)`` granularity.
    """

    model_config = ConfigDict(extra="forbid")

    part_id: int
    code: str
    name_en: str
    count: int


class PartsNarrativeRegionTotal(BaseModel):
    """One ``(region_code, region_name, count)`` row for the narrative."""

    model_config = ConfigDict(extra="forbid")

    region_code: str
    region_name: str | None
    count: int


class PartsNarrativeAnomaly(BaseModel):
    """One anomalous part — Phase 4 § Pinned decision #6.

    A part qualifies as an anomaly if EITHER:

    - its ``count`` exceeds 2x ``prev_count``; OR
    - it appears for the first time (``prev_count`` is ``None``).

    ``multiplier`` is ``count / prev_count`` for the 2x case; ``None``
    for new-entry rows. The agent uses this field to decide which
    anomalies are most newsworthy.
    """

    model_config = ConfigDict(extra="forbid")

    part_id: int
    code: str
    name_en: str
    count: int
    prev_count: int | None
    multiplier: float | None


class PartsNarrativeTotals(BaseModel):
    """Snapshot-level scalar totals fed to the narrative agent."""

    model_config = ConfigDict(extra="forbid")

    total_fleet_count: int
    total_vehicles_overdue: int


class PartsNarrativeContext(BaseModel):
    """Structured input the narrative agent receives.

    Phase 4 (REQ-3): a deterministic SUMMARY of the demand table built by
    :func:`app.modules.parts.narrative.build_narrative_context`. The agent
    is instructed (via the system prompt) to PARAPHRASE this context — it
    must NOT emit numbers; the dashboard's deterministic widgets own the
    numeric truth (ADR-0029).
    """

    model_config = ConfigDict(extra="forbid")

    snapshot_date: date
    prev_snapshot_date: date | None
    top_parts: list[PartsNarrativePartTotal]
    top_regions: list[PartsNarrativeRegionTotal]
    totals: PartsNarrativeTotals
    prev_totals: PartsNarrativeTotals | None
    anomalies: list[PartsNarrativeAnomaly]


class PartsNarrativeAgentOutput(BaseModel):
    """Strict 3-paragraph structured output type for the narrative agent.

    Phase 4 (REQ-2): the Pydantic AI agent's ``output_type`` so Gemini's
    structured-output machinery enforces the 3-paragraph contract at the
    SDK boundary. The route then wraps this with metadata
    (``snapshot_date``, ``generated_at``, ``model_id``, ``cache_hit``) to
    build the wire :class:`PartsNarrativeResponse`.
    """

    model_config = ConfigDict(extra="forbid")

    top_demand_paragraph: str
    anomalies_paragraph: str
    recommendations_paragraph: str


class PartsNarrativeResponse(BaseModel):
    """Wire payload returned by ``GET /api/v1/parts/narrative`` (Phase 4).

    REQ-1: ``snapshot_date`` + ``generated_at`` + 3 paragraph strings +
    ``model_id`` + ``cache_hit`` boolean. Mirrors the dashboard's
    deterministic empty-state contract — the route returns 404 byte-exact
    when no snapshot is available, 503 byte-exact when Gemini fails.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    generated_at: datetime
    top_demand_paragraph: str
    anomalies_paragraph: str
    recommendations_paragraph: str
    model_id: str
    cache_hit: bool


class LowConfidenceScheduleItem(BaseModel):
    """One service_schedule row flagged for admin review (Phase 5)."""

    model_config = ConfigDict(from_attributes=True)

    marke: str
    komercinis_pav: str
    year_band_start: int
    year_band_end: int
    part_code: str
    part_name_en: str
    interval_km: int | None
    interval_years: int | None
    source: Literal["manual", "gemini", "manual_override"]
    source_confidence: Literal["high", "medium", "low"]


class LowConfidenceScheduleResponse(BaseModel):
    """Wire payload for ``GET /api/v1/parts/admin/low-confidence-schedules``."""

    model_config = ConfigDict(from_attributes=True)

    total: int
    items: list[LowConfidenceScheduleItem]


__all__ = [
    "DemandResponse",
    "DemandRow",
    "DemandSummaryResponse",
    "KpiTopPart",
    "KpiTopRegion",
    "LowConfidenceScheduleItem",
    "LowConfidenceScheduleResponse",
    "PartItem",
    "PartsCatalogResponse",
    "PartsNarrativeAgentOutput",
    "PartsNarrativeAnomaly",
    "PartsNarrativeContext",
    "PartsNarrativePartTotal",
    "PartsNarrativeRegionTotal",
    "PartsNarrativeResponse",
    "PartsNarrativeTotals",
    "TopByBrandItem",
    "TopByBrandResponse",
    "TopByRegionItem",
    "TopByRegionResponse",
]

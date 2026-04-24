"""Pydantic v2 response schemas for the ``/api/v1/parts/*`` endpoints (T02).

Five endpoints + 11 schema classes per REQ-7..REQ-11. Wire format is
snake_case verbatim — same convention as ``vehicles.schemas`` and
``lib/regional.ts`` so the frontend snake_case wire types map
byte-identically.

Closed-set fields use ``Literal[...]`` typing matching the
application-layer whitelists declared in :mod:`app.modules.parts.models`.
"""

from __future__ import annotations

from datetime import (
    date,  # noqa: TC003 — runtime-resolved by Pydantic for date-string coercion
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


__all__ = [
    "DemandResponse",
    "DemandRow",
    "DemandSummaryResponse",
    "KpiTopPart",
    "KpiTopRegion",
    "PartItem",
    "PartsCatalogResponse",
    "TopByBrandItem",
    "TopByBrandResponse",
    "TopByRegionItem",
    "TopByRegionResponse",
]

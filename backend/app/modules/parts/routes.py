"""Parts bounded-context router (T07).

Five endpoints under prefix ``/parts`` tag ``parts``:

- ``GET /catalog`` — REQ-7: 15-row parts catalog.
- ``GET /demand`` — REQ-8: ``parts_demand_estimate`` rows (filterable).
- ``GET /demand/top-by-region`` — REQ-9: top regions for a part.
- ``GET /demand/top-by-brand`` — REQ-10: top brand+models for a part.
- ``GET /demand/summary`` — REQ-11: KPI tile data.

Snapshot defaulting follows the canonical
:func:`app.modules.vehicles.services.resolve_snapshot_date` helper
(data-ingestion-tp REQ-11). Empty-state 404 returns the byte-exact
body ``{"detail": "no snapshots ingested yet"}`` per REQ-8 — but per
REQ-8 acceptance the empty-check is keyed on ``parts_demand_estimate``
row presence, NOT ``import_log`` emptiness. The ``services.list_demand``
/ ``top_by_region`` / ``top_by_brand`` / ``demand_summary`` helpers
return ``None`` when no rows exist for the resolved snapshot, and the
routes here translate that to 404.

The catalog endpoint is the lone exception — it's independent of any
snapshot, so 200 with the 15-row payload is the only contract.

Auth: every route depends on ``current_active_user`` — same pattern
the ``vehicles`` routes use.
"""

from __future__ import annotations

from datetime import (
    date,  # noqa: TC003 — runtime-resolved by FastAPI for query coercion
)
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.db import get_db
from app.modules.auth.deps import current_active_user
from app.modules.parts import services as parts_services
from app.modules.parts.schemas import (
    DemandResponse,
    DemandSummaryResponse,
    PartsCatalogResponse,
    TopByBrandResponse,
    TopByRegionResponse,
)
from app.modules.vehicles import services as vehicles_services

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.auth.models import User


router = APIRouter(prefix="/parts", tags=["parts"])


_EMPTY_404_DETAIL = "no snapshots ingested yet"


@router.get("/catalog", response_model=PartsCatalogResponse)
async def get_catalog(
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> PartsCatalogResponse:
    """REQ-7: parts catalog ordered by ``display_order`` ASC.

    Independent of any snapshot — always returns the 15-row seeded
    catalog (or whatever rows the migration has applied).
    """
    return await parts_services.list_catalog(session)


@router.get("/demand", response_model=DemandResponse)
async def get_demand(
    snapshot_date: date | None = None,
    part_id: int | None = None,
    region: str | None = None,
    brand: str | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> DemandResponse:
    """REQ-8: ``parts_demand_estimate`` rows for the resolved snapshot.

    Filter params combine as AND. Empty / unrefreshed → 404 byte-exact
    ``{"detail": "no snapshots ingested yet"}``.
    """
    resolved = await vehicles_services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )

    payload = await parts_services.list_demand(
        session, resolved, part_id=part_id, region=region, brand=brand
    )
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )
    return DemandResponse(snapshot_date=payload["snapshot_date"], items=payload["items"])


@router.get(
    "/demand/top-by-region",
    response_model=TopByRegionResponse,
)
async def get_top_by_region(
    part_id: int = Query(...),
    snapshot_date: date | None = None,
    limit: int = Query(10, ge=1, le=100),
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> TopByRegionResponse:
    """REQ-9: top-N regions for ``part_id`` by total demand desc."""
    resolved = await vehicles_services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )

    payload = await parts_services.top_by_region(
        session, resolved, part_id=part_id, limit=limit
    )
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )
    return TopByRegionResponse(
        snapshot_date=payload["snapshot_date"],
        part_id=payload["part_id"],
        items=payload["items"],
    )


@router.get(
    "/demand/top-by-brand",
    response_model=TopByBrandResponse,
)
async def get_top_by_brand(
    part_id: int = Query(...),
    snapshot_date: date | None = None,
    region: str | None = None,
    limit: int = Query(10, ge=1, le=100),
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> TopByBrandResponse:
    """REQ-10: top-N (marke, komercinis_pav) pairs for ``part_id``."""
    resolved = await vehicles_services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )

    payload = await parts_services.top_by_brand(
        session, resolved, part_id=part_id, region=region, limit=limit
    )
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )
    return TopByBrandResponse(
        snapshot_date=payload["snapshot_date"],
        part_id=payload["part_id"],
        region=payload["region"],
        items=payload["items"],
    )


@router.get("/demand/summary", response_model=DemandSummaryResponse)
async def get_demand_summary(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> DemandSummaryResponse:
    """REQ-11: KPI summary for the dashboard."""
    resolved = await vehicles_services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )

    summary = await parts_services.demand_summary(session, resolved)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )
    return summary

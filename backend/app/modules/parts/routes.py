"""Parts bounded-context router (T07 + Phase 4 narrative).

Six endpoints under prefix ``/parts`` tag ``parts``:

- ``GET /catalog`` — REQ-7: 15-row parts catalog.
- ``GET /demand`` — REQ-8: ``parts_demand_estimate`` rows (filterable).
- ``GET /demand/top-by-region`` — REQ-9: top regions for a part.
- ``GET /demand/top-by-brand`` — REQ-10: top brand+models for a part.
- ``GET /demand/summary`` — REQ-11: KPI tile data.
- ``GET /narrative`` — Phase 4: AI-generated 3-paragraph narrative.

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

Phase 4 narrative endpoint adds two NEW byte-exact contracts:

- 404 on empty / unknown snapshot: ``{"detail": "no snapshots ingested yet"}``.
- 503 on Gemini failure (auth, quota, deadline, internal): the response
  body matches the constant :data:`_NARRATIVE_503_DETAIL` byte-for-byte.

Auth: every route depends on ``current_active_user`` — same pattern
the ``vehicles`` routes use.
"""

from __future__ import annotations

import logging
from datetime import (
    date,  # noqa: TC003 — runtime-resolved by FastAPI for query coercion
)
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Query, status
from google.api_core import exceptions as google_exceptions
from pydantic_ai.exceptions import (
    ModelHTTPError,
    UnexpectedModelBehavior,
    UserError,
)

from app.core.db import get_db
from app.core.redis import get_redis_cache
from app.modules.auth.deps import current_active_user
from app.modules.parts import narrative as parts_narrative
from app.modules.parts import services as parts_services
from app.modules.parts.schemas import (
    DemandResponse,
    DemandSummaryResponse,
    LowConfidenceScheduleResponse,
    PartsCatalogResponse,
    PartsNarrativeResponse,
    TopByBrandResponse,
    TopByRegionResponse,
)
from app.modules.vehicles import services as vehicles_services

if TYPE_CHECKING:
    import redis.asyncio
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.auth.models import User


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/parts", tags=["parts"])


_EMPTY_404_DETAIL = "no snapshots ingested yet"
_NARRATIVE_503_DETAIL = (
    "AI narrative temporarily unavailable, dashboard data is still accurate"
)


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


# ---------------------------------------------------------------------------
# Phase 4: GET /api/v1/parts/narrative
# ---------------------------------------------------------------------------


@router.get("/narrative", response_model=PartsNarrativeResponse)
async def get_narrative(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
    redis_client: redis.asyncio.Redis = Depends(get_redis_cache),
) -> PartsNarrativeResponse:
    """Phase 4 (REQ-1, REQ-6, REQ-7): Gemini-generated 3-paragraph dashboard narrative.

    Snapshot resolution is the same canonical helper the other
    endpoints use; on empty-state we return the byte-exact 404
    ``{"detail": "no snapshots ingested yet"}``.

    On any Gemini failure (Vertex AI auth, quota, deadline,
    UnexpectedModelBehavior, or any unexpected exception during
    ``agent.run``) we return a byte-exact 503 whose ``detail`` is the
    module-level :data:`_NARRATIVE_503_DETAIL` constant. The dashboard's
    deterministic widgets are unaffected — the frontend renders a
    "narrative unavailable" card next to them.

    The endpoint is cached per snapshot_date for 24h via Redis (REQ-5);
    cache failures degrade gracefully to a fresh agent invocation.
    """
    resolved = await vehicles_services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )

    # Belt-and-braces: even if a snapshot exists in ``import_log``, the
    # narrative is meaningless without ``parts_demand_estimate`` rows.
    # ``demand_summary`` returns ``None`` in that case.
    summary = await parts_services.demand_summary(session, resolved)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_EMPTY_404_DETAIL
        )

    try:
        return await parts_narrative.generate_parts_narrative(
            session,
            resolved,
            redis_client=redis_client,
        )
    except (
        google_exceptions.GoogleAPIError,
        ModelHTTPError,
        UnexpectedModelBehavior,
        UserError,
    ) as exc:
        logger.warning("parts narrative gemini failure (%s): %s", type(exc).__name__, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_NARRATIVE_503_DETAIL,
        ) from exc
    except Exception as exc:
        logger.exception("parts narrative unexpected failure")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_NARRATIVE_503_DETAIL,
        ) from exc


# ---------------------------------------------------------------------------
# Phase 5: GET /api/v1/parts/admin/low-confidence-schedules
# ---------------------------------------------------------------------------


@router.get(
    "/admin/low-confidence-schedules",
    response_model=LowConfidenceScheduleResponse,
)
async def get_low_confidence_schedules(
    limit: int = Query(200, ge=1, le=500),
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> LowConfidenceScheduleResponse:
    """Phase 5 admin review: list ``service_schedule`` rows whose
    ``source_confidence='low'`` so admins can manually curate them.

    Returns 200 with an empty list when no flagged rows exist (admin
    tooling should always render, even on a clean install). Auth-gated
    via the standard ``current_active_user`` dependency.
    """
    return await parts_services.list_low_confidence_schedules(session, limit=limit)

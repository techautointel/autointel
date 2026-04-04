"""Vehicles bounded-context router (T09 — REQ-8).

Exposes ``GET /api/v1/vehicles/snapshots`` (the ``/api/v1`` prefix is
applied at the app level by ``app.main`` via ``settings.API_V1_STR``;
this router only owns the ``/vehicles`` segment + ``vehicles`` tag).

Routes shipped in this module:

* T09 — ``GET /vehicles/snapshots`` — REQ-8: paginated list of
  per-snapshot summaries (``snapshot_date``, ``row_count``,
  ``imported_at``, ``status``). Sort whitelist:
  ``{snapshot_date, row_count}``; filter whitelist: empty.
* T10 — ``GET /vehicles/snapshots/latest`` — REQ-11: pointer to the
  most-recent successfully-ingested snapshot
  (``{snapshot_date, row_count, imported_at}``). 404 with body
  ``{"detail": "no snapshots ingested yet"}`` when none exist.

T11 lands ``GET /vehicles/lookups/{table}`` (REQ-9). The router is
shipped here so subsequent tasks only add operations (no further wiring
into ``app.api.main`` is required).

Auth: every route depends on ``current_active_user`` so calls without a
session cookie are rejected with 401 (mirrors the ``/api/v1/settings/me``
contract — fastapi-users emits the 401 itself).

Import discipline: no DB / network side effects at import time. The
router is a module-level constant so ``app.api.main`` can include it
directly.
"""

from __future__ import annotations

from datetime import (
    date,  # noqa: TC003 — runtime-resolved by FastAPI for query-param coercion
)
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.db import get_db
from app.core.pagination import Page, TableQuery, table_query
from app.modules.auth.deps import current_active_user
from app.modules.vehicles import services, stats
from app.modules.vehicles.schemas import (
    AgeStatItem,
    CategoryStatItem,
    CountyStatItem,
    FuelStatItem,
    LatestSnapshotPointer,
    LookupRow,
    OwnerTypeStatItem,
    SnapshotSummary,
    StatsByAge,
    StatsByCategory,
    StatsByCounty,
    StatsByFuel,
    StatsByOwnerType,
    StatsTotal,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.auth.models import User


router = APIRouter(prefix="/vehicles", tags=["vehicles"])


_snapshots_query = table_query(
    allowed_sort_columns={"snapshot_date", "row_count"},
    allowed_filter_columns=set(),
)


@router.get("/snapshots", response_model=Page[SnapshotSummary])
async def list_snapshots(
    query: TableQuery = Depends(_snapshots_query),
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> Page[SnapshotSummary]:
    """REQ-8: paginated snapshot summaries.

    Each item carries ``snapshot_date``, ``row_count`` (live count of
    rows in ``vehicle_snapshots`` for that snapshot), ``imported_at``
    (the latest ``import_log.finished_at``), and ``status``. Default
    ordering is newest-first; explicit ``?sort=snapshot_date`` flips
    to oldest-first. ``?page_size=200`` is rejected with 422 (the
    ``TableQuery`` validator caps page size at 100).
    """
    return await services.list_snapshots(session, query)


# ``/snapshots/latest`` is declared AFTER ``/snapshots`` so FastAPI's path
# routing resolves the more-specific path first (FastAPI / Starlette match
# routes in declaration order — both happen to be unambiguous here, but
# keeping the more-specific path next to its sibling reads naturally).
@router.get("/snapshots/latest", response_model=LatestSnapshotPointer)
async def get_latest_snapshot(
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> LatestSnapshotPointer:
    """REQ-11: pointer to the most-recent successfully-ingested snapshot.

    Returns ``{snapshot_date, row_count, imported_at}`` for the snapshot
    with the maximum ``snapshot_date`` whose ``import_log.status =
    'succeeded'``. Failed / running imports are deliberately skipped — a
    partially-loaded snapshot must not shadow the legitimate latest one.

    Returns 404 with body ``{"detail": "no snapshots ingested yet"}``
    when no successful import exists yet (matches the spec's verbatim
    REQ-11 error body — used by dashboards to render an empty-state).
    """

    pointer = await services.get_latest_snapshot(session)
    if pointer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    return LatestSnapshotPointer.model_validate(pointer)


# T11 — REQ-9: lookup-table read API. Sort whitelist is ``{code, sort_order}``
# per the spec; filter whitelist is empty. The path-parameter whitelist that
# drives 404-on-unknown-table lives in ``services.LOOKUP_TABLE_MAP`` so the
# security boundary is enforced in one place.
_lookups_query = table_query(
    allowed_sort_columns={"code", "sort_order"},
    allowed_filter_columns=set(),
)


@router.get("/lookups/{table}", response_model=Page[LookupRow])
async def list_lookup(
    table: str,
    query: TableQuery = Depends(_lookups_query),
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> Page[LookupRow]:
    """REQ-9: paginated contents of a named lookup table.

    Path parameter ``table`` MUST be one of the 13 whitelisted lookup-table
    names declared in :data:`services.LOOKUP_TABLE_MAP` (e.g. ``degalai``,
    ``apskritis``, ``kategorija_klase``). Unknown names — including
    SQL-injection-shaped inputs like ``degalai;DROP TABLE users;`` —
    return 404 BEFORE any SQL runs (the whitelist is the security
    boundary; we do NOT interpolate the path param into a query).

    Default sort is alphabetical by ``code``. Sort whitelist is
    ``{code, sort_order}``; ``?sort=description_en`` (or any other column)
    surfaces 422 from the ``table_query`` dependency.

    Per risk-register #2 (``notes.md``), the response schema
    :class:`LookupRow` deliberately OMITS ``id`` — lookup-row IDs are
    non-deterministic across runs and consumers MUST identify rows by
    ``code``.
    """

    page = await services.list_lookup(session, table, query)
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"unknown lookup table: {table!r}",
        )
    return page


# ---------------------------------------------------------------------------
# Fleet Overview Dashboard — aggregate-stats endpoints (REQ-1 .. REQ-7).
# ---------------------------------------------------------------------------
#
# T01 ships ``GET /vehicles/stats/total`` (REQ-1). T02 / T03 layer the
# remaining 5 stats endpoints onto this same router using the same auth +
# snapshot-defaulting + empty-DB-404 pattern established here.
#
# Snapshot-defaulting + empty-DB-404 pattern (mirrors ``/snapshots/latest``):
#
# 1. ``snapshot_date`` query param is optional. When omitted, the route
#    delegates to ``services.resolve_snapshot_date(session, None)`` (the
#    canonical default-to-latest helper from ``data-ingestion-tp`` REQ-11)
#    which returns the maximum ``import_log.snapshot_date`` whose
#    ``status='succeeded'``, or ``None`` when no successful imports exist.
# 2. When ``resolve_snapshot_date`` returned ``None`` AND the caller did
#    NOT supply an explicit ``snapshot_date``, raise
#    ``HTTPException(404, "no snapshots ingested yet")`` — byte-exact
#    match to ``/snapshots/latest`` so the dashboard's ``/snapshots/latest``
#    404-detection path can treat both endpoints uniformly.
# 3. When ``snapshot_date`` IS explicitly pinned but the snapshot has 0
#    rows (e.g. typo'd date), the helper returns zero counts and the
#    route returns 200. The explicit pin shifts the burden of
#    existence-checking to the caller — 404 is reserved for the empty-DB
#    signal the dashboard treats as the "show empty state" trigger.


@router.get("/stats/total", response_model=StatsTotal)
async def get_stats_total(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsTotal:
    """REQ-1: active / deregistered / total counts for the resolved snapshot.

    Returns ``{snapshot_date, total_active, total_deregistered, total}``
    where ``total_active`` counts rows whose ``dae_statusas.code == "T"``
    and ``total_deregistered`` counts rows whose ``dae_statusas.code == "N"``.
    ``total`` is the unconditional ``COUNT(*)`` for the snapshot — rows
    with NULL or other status codes still contribute, so
    ``total >= total_active + total_deregistered``.

    Returns 404 with body ``{"detail": "no snapshots ingested yet"}``
    when no successful import exists yet AND no explicit ``snapshot_date``
    was supplied (matches ``/snapshots/latest`` per REQ-7). An explicit
    pin to a non-existent date returns 200 with all-zero counts — the
    explicit pin shifts the burden of existence-checking to the caller.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        # Empty DB AND no explicit pin → propagate the empty-state 404.
        # The body string MUST be byte-exact-equal to ``/snapshots/latest``
        # so the frontend's 404-detection path can treat both uniformly.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    counts = await stats.stats_total(session, resolved)
    return StatsTotal(
        snapshot_date=resolved,
        total_active=counts["total_active"],
        total_deregistered=counts["total_deregistered"],
        total=counts["total"],
    )


# ---------------------------------------------------------------------------
# T02 — by-category / by-fuel / by-owner-type aggregate-stats endpoints
# (fleet-overview-dashboard REQ-2 / REQ-3 / REQ-4).
# ---------------------------------------------------------------------------
#
# All three routes follow the same shape:
#
#   * Optional ``?snapshot_date=YYYY-MM-DD`` query param (date | None).
#   * ``current_active_user`` auth guard.
#   * Empty-DB-404 contract (REQ-7) with byte-exact body
#     ``{"detail": "no snapshots ingested yet"}`` — fires only when no
#     ``snapshot_date`` was pinned AND ``resolve_snapshot_date`` returned
#     ``None``.
#   * Explicit pin to a non-existent date → 200 with ``items: []``.
#
# The handlers delegate the SQL to :mod:`stats` and the response shape
# to :mod:`schemas`. Each handler is ~10 LOC; the only branching is the
# empty-DB-404 check which is identical to ``/stats/total``.


@router.get("/stats/by-category", response_model=StatsByCategory)
async def get_stats_by_category(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByCategory:
    """REQ-2: per-``KATEGORIJA_KLASE`` counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{kategorija_klase_code,
    kategorija_klase_description_en, count}, ...]}`` sorted by ``count``
    desc. Rows with NULL ``kategorija_klase_id`` collapse into a single
    ``"Unknown"`` bucket (only included when its count > 0).

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7). An explicit
    pin to a non-existent date returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_category(session, resolved)
    return StatsByCategory(
        snapshot_date=resolved,
        items=[CategoryStatItem(**row) for row in rows],
    )


@router.get("/stats/by-fuel", response_model=StatsByFuel)
async def get_stats_by_fuel(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByFuel:
    """REQ-3: per-fuel counts for the resolved snapshot.

    fuel-category-derivation REQ-5 reshape: this endpoint groups by the
    derived ``fuel_category`` 8-bucket column (populated by
    :func:`app.modules.vehicles.services.compute_fuel_category` and
    backfilled by alembic ``f4f825345ec7``) instead of the raw
    ``degalai_id`` lookup-FK. Items are always 8 entries in fixed order
    including zero-count buckets — see :class:`StatsByFuel`. Original
    fleet-overview-dashboard REQ-3 contract preserved at the route
    boundary (auth + empty-DB-404); response shape changed in lockstep
    with the schema reshape per fuel-category-derivation REQ-5.

    Same envelope shape and empty-DB-404 contract as
    :func:`get_stats_by_category` — see its docstring for the contract
    details.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_fuel(session, resolved)
    return StatsByFuel(
        snapshot_date=resolved,
        items=[FuelStatItem(**row) for row in rows],
    )


@router.get("/stats/by-owner-type", response_model=StatsByOwnerType)
async def get_stats_by_owner_type(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByOwnerType:
    """REQ-4: per-``VALD_TIPAS`` counts for the resolved snapshot.

    Per REQ-4 acceptance the response items OMIT ``description_en`` —
    only ``vald_tipas_code`` + ``count``. Same empty-DB-404 contract as
    :func:`get_stats_by_category`.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_owner_type(session, resolved)
    return StatsByOwnerType(
        snapshot_date=resolved,
        items=[OwnerTypeStatItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# T03 — by-county / by-age aggregate-stats endpoints
# (fleet-overview-dashboard REQ-5 / REQ-6).
# ---------------------------------------------------------------------------
#
# Both routes follow the empty-DB-404 pattern established in T01 + T02:
# ``resolve_snapshot_date(session, None) is None`` (no successful imports
# yet) AND no explicit pin → 404 with the byte-exact ``"no snapshots
# ingested yet"`` body. Explicit pin → 200 with empty / zero results.
#
# ``by-county`` mirrors T02's lookup-keyed envelope (joins through
# ``apskritis``; NULL-FK rows collapse into a single ``"Unknown"`` bucket).
#
# ``by-age`` is the lone outlier — its items list is ALWAYS 7 entries
# long in the spec's FIXED order, INCLUDING zero-count buckets. The
# helper handles the bucket-padding internally; the route layer simply
# wraps the helper's output in the envelope schema.


@router.get("/stats/by-county", response_model=StatsByCounty)
async def get_stats_by_county(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByCounty:
    """REQ-5: per-``APSKRITIS`` counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{apskritis_code,
    apskritis_description_en, count}, ...]}`` sorted by ``count`` desc.
    Rows with NULL ``apskritis_id`` collapse into a single ``"Unknown"``
    bucket (only included when its count > 0). Counties absent from the
    snapshot are OMITTED from the response.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7). An explicit
    pin to a non-existent date returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_county(session, resolved)
    return StatsByCounty(
        snapshot_date=resolved,
        items=[CountyStatItem(**row) for row in rows],
    )


@router.get("/stats/by-age", response_model=StatsByAge)
async def get_stats_by_age(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByAge:
    """REQ-6: age-bucket counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{age_bucket, count}, ...]}`` where
    items is ALWAYS a 7-element list in the FIXED order
    ``["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]``,
    INCLUDING zero-count buckets — the client renders a stable 7-bar
    chart without padding the response on the frontend.

    Bucket boundaries (per REQ-6 acceptance, computed from
    ``vehicle_age_years``):

    * ``"<3 yrs"`` — ``vehicle_age_years < 3``
    * ``"3-5"``   — ``3..5`` inclusive
    * ``"6-10"``  — ``6..10`` inclusive
    * ``"11-15"`` — ``11..15`` inclusive
    * ``"16-20"`` — ``16..20`` inclusive
    * ``">20"``   — ``vehicle_age_years > 20``
    * ``"unknown"`` — ``vehicle_age_years IS NULL``

    Empty-DB-404 contract: same as :func:`get_stats_by_county` — 404
    only when no explicit pin AND no successful imports exist; explicit
    pin to a non-existent date returns 200 with all 7 zero-count
    buckets.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_age(session, resolved)
    return StatsByAge(
        snapshot_date=resolved,
        items=[AgeStatItem(**row) for row in rows],
    )


__all__ = ["router"]

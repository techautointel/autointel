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

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.db import get_db
from app.core.pagination import Page, TableQuery, table_query
from app.modules.auth.deps import current_active_user
from app.modules.vehicles import services
from app.modules.vehicles.schemas import (
    LatestSnapshotPointer,
    LookupRow,
    SnapshotSummary,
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


__all__ = ["router"]

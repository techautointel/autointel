"""Vehicles bounded-context router (T09 — REQ-8).

Exposes ``GET /api/v1/vehicles/snapshots`` (the ``/api/v1`` prefix is
applied at the app level by ``app.main`` via ``settings.API_V1_STR``;
this router only owns the ``/vehicles`` segment + ``vehicles`` tag).

Routes shipped in this module:

* T09 — ``GET /vehicles/snapshots`` — REQ-8: paginated list of
  per-snapshot summaries (``snapshot_date``, ``row_count``,
  ``imported_at``, ``status``). Sort whitelist:
  ``{snapshot_date, row_count}``; filter whitelist: empty.

T10 lands ``GET /vehicles/snapshots/latest`` (REQ-11) and T11 lands
``GET /vehicles/lookups/{table}`` (REQ-9). The router is shipped here
so subsequent tasks only add operations (no further wiring into
``app.api.main`` is required).

Auth: every route depends on ``current_active_user`` so calls without a
session cookie are rejected with 401 (mirrors the ``/api/v1/settings/me``
contract — fastapi-users emits the 401 itself).

Import discipline: no DB / network side effects at import time. The
router is a module-level constant so ``app.api.main`` can include it
directly.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends

from app.core.db import get_db
from app.core.pagination import Page, TableQuery, table_query
from app.modules.auth.deps import current_active_user
from app.modules.vehicles import services
from app.modules.vehicles.schemas import SnapshotSummary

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


__all__ = ["router"]

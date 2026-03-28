"""Vehicles bounded-context aggregate-stats helpers (fleet-overview-dashboard).

Module-internal stats service helpers behind the
``GET /api/v1/vehicles/stats/*`` HTTP surface (fleet-overview-dashboard
REQ-1 .. REQ-7). Lives next to :mod:`services` to keep that file from
ballooning past 1300 lines, but is imported by :mod:`routes` — same
internal-import shape the module already uses for :mod:`models` /
:mod:`schemas`.

T01 ships :func:`stats_total` (REQ-1). Subsequent tasks layer the
remaining helpers onto this module:

* T02 — ``stats_by_category`` / ``stats_by_fuel`` / ``stats_by_owner_type``
* T03 — ``stats_by_county`` / ``stats_by_age``

All helpers accept a SQLAlchemy ``AsyncSession`` and a ``snapshot_date``
(already resolved by the caller via :func:`services.resolve_snapshot_date`,
which the route layer invokes BEFORE delegating here so the empty-DB-404
contract lives at the route boundary). Each helper executes a SINGLE
``SELECT ... GROUP BY``-shaped query against ``vehicle_snapshots`` —
NOT multiple round-trips. Keeping the round-trip count at 1 per helper
preserves the spec's <1s p95 target at 2.4M rows (REQ Constraints §
"Performance").

Import discipline: this module MAY import :mod:`models` and stdlib /
SQLAlchemy types, but MUST NOT import :mod:`routes` or :mod:`services`
(circular). The route layer composes the two halves: it resolves the
date via :func:`services.resolve_snapshot_date` and then calls the
matching :mod:`stats` helper.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import case, func, select

from app.modules.vehicles.models import DaeStatusas, VehicleSnapshot

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy.ext.asyncio import AsyncSession


async def stats_total(
    session: AsyncSession,
    snapshot_date: date,
) -> dict[str, int]:
    """Return active / deregistered / total counts for ``snapshot_date`` (REQ-1).

    Behaviour:

    * Counts rows in ``vehicle_snapshots`` for the given ``snapshot_date``
      whose joined ``dae_statusas.code`` equals ``"T"`` (active) and
      ``"N"`` (deregistered).
    * The total row count is the unconditional ``COUNT(*)`` for the
      snapshot — rows with NULL ``dae_statusas_id`` or other status codes
      still contribute, so ``total >= total_active + total_deregistered``.
    * Executes a SINGLE ``SELECT`` with ``CASE``-counting expressions and
      a ``LEFT JOIN`` to ``dae_statusas``. NOT three separate queries —
      keeping this query-count at 1 is part of the per-endpoint <1s p95
      target at 2.4M rows.

    Returns a dict with three keys (``total_active``, ``total_deregistered``,
    ``total``) — all ``int``. The route layer wraps it in a
    :class:`app.modules.vehicles.schemas.StatsTotal` response model.

    Returns zeros (NOT raises) when no rows exist for ``snapshot_date``
    — the route layer's empty-DB-404 lives at the route boundary and
    fires only when the caller did NOT pin ``snapshot_date``. An
    explicit pin to a non-existent date returns 200 with all zeros
    (per the design's pre-resolved decision).
    """

    # LEFT OUTER JOIN so rows with NULL ``dae_statusas_id`` still appear in
    # the unconditional COUNT(*) for ``total``. The CASE expressions skip
    # those rows for the active/deregistered counters (NULL code never
    # matches the literal ``"T"`` / ``"N"``).
    #
    # ``func.count(literal)`` without an argument increments unconditionally
    # for every row in the join. ``func.count(case((...,1)))`` increments
    # ONLY when the CASE projects a non-NULL value — which is the standard
    # idiom for conditional counting. ``else_=None`` is implicit (when no
    # WHEN matches, CASE returns NULL → not counted).
    stmt = (
        select(
            func.count(case((DaeStatusas.code == "T", 1))).label("total_active"),
            func.count(case((DaeStatusas.code == "N", 1))).label("total_deregistered"),
            func.count().label("total"),
        )
        .select_from(VehicleSnapshot)
        .outerjoin(DaeStatusas, VehicleSnapshot.dae_statusas_id == DaeStatusas.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )

    row = (await session.execute(stmt)).one()
    return {
        "total_active": int(row.total_active or 0),
        "total_deregistered": int(row.total_deregistered or 0),
        "total": int(row.total or 0),
    }


__all__ = ["stats_total"]

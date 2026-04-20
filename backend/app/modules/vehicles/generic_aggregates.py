"""Generic SQL aggregate helpers for the AI chat ``ai-chat-generic-tools``
feature (extends the 10 narrow helpers from :mod:`stats` / :mod:`regional`).

The four generic chat tools — ``get_count`` (T03), ``get_top_by_metric``
(T04), ``get_time_series`` (T05), ``get_distribution`` (T06) — share a
single SQL-helper module here so the per-tool bodies in
:mod:`app.modules.chat.tools` stay focused on *normalisation +
ChartSpec assembly* rather than SQL emission. T03 ships
:func:`count_vehicles`; T04-T06 layer the remaining 4 helpers
(``top_by_metric``, ``time_series``, ``distribution``,
``import_rate_denominator``).

Module-discipline: this module mirrors :mod:`regional` — no route
imports, no circular pulls, pure SQL emission against
:class:`VehicleSnapshot`. Predicates come from
:func:`app.modules.chat.tools._build_generic_filters`; helpers here
just AND-combine + GROUP BY + COUNT(*) / AVG(...) / etc.

Round-trip count: 1 query per helper.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa

from app.modules.vehicles.models import VehicleSnapshot

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql.elements import ColumnElement


async def count_vehicles(
    session: AsyncSession,
    snapshot_date: date,
    *,
    predicates: list[ColumnElement[bool]],
) -> int:
    """Return the count of ``vehicle_snapshots`` rows matching ``predicates``
    on ``snapshot_date`` (``ai-chat-generic-tools`` REQ-1).

    Realises the SQL half of the ``get_count`` chat tool. The caller
    (the tool body) is responsible for building the predicate list via
    :func:`app.modules.chat.tools._build_generic_filters`; this helper
    simply emits the snapshot-scoped ``SELECT COUNT(*)`` query with the
    predicates AND-combined.

    The snapshot-date predicate is added implicitly (so callers can
    reuse the same predicate list across helpers without each one
    re-emitting the snapshot scope).

    Returns ``0`` for snapshots with no matching rows — never ``None``.
    """

    stmt = sa.select(sa.func.count()).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        sa.and_(*predicates) if predicates else sa.true(),
    )
    result = (await session.execute(stmt)).scalar_one()
    # ``COUNT(*)`` returns int in Postgres; coerce defensively for type
    # checkers (and to keep the contract crisp).
    return int(result)


__all__ = [
    "count_vehicles",
]

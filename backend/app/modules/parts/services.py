"""Parts bounded-context service layer (T05 + T06).

Two responsibilities:

1. **``compute_parts_demand_estimate(session, snapshot_date)``** — the
   deterministic SQL aggregation that fans the
   ``(snapshot_date, marke, komercinis_pav, region_code, part_id)`` grid
   from ``vehicle_snapshots x service_schedule x apskritis``. Single
   ``INSERT … SELECT … GROUP BY …`` statement; no Python row loops.
   Idempotent: DELETEs rows for the target ``snapshot_date`` BEFORE
   INSERTing so re-runs converge to the same row set (REQ-4 + REQ-5).

2. **Read helpers used by the routes** — five async functions
   mirroring the five endpoints:

   - ``list_catalog`` (REQ-7)
   - ``list_demand`` (REQ-8)
   - ``top_by_region`` (REQ-9)
   - ``top_by_brand`` (REQ-10)
   - ``demand_summary`` (REQ-11)

   Every demand-side helper returns ``None`` when the resolved
   ``snapshot_date`` has no rows in ``parts_demand_estimate`` so the
   route can map to the byte-exact 404
   ``{"detail": "no snapshots ingested yet"}`` (REQ-8 acceptance keys
   the empty-check on materialization presence, NOT on
   ``import_log`` emptiness).

The eligibility predicate (REQ-4) follows the OR / AND semantics
pinned in design.md:

- Time-only parts (``interval_km IS NULL``): use the years rule.
- Mileage-only parts (``interval_years IS NULL``): use the km rule.
- Parts with both: the vehicle qualifies if EITHER threshold is met.

Phase 1 placeholder columns (per spec § Pre-resolved decisions #4 + #5):

- ``projected_3mo`` / ``projected_6mo`` / ``projected_12mo`` are all
  set equal to ``eligible_now``.
- ``confidence_lower = floor(eligible_now * 0.85)``,
  ``confidence_upper = ceil(eligible_now * 1.15)``.
"""

from __future__ import annotations

from datetime import date  # noqa: TC003 — runtime-resolved by SQLAlchemy
from typing import TYPE_CHECKING

from sqlalchemy import (
    and_,
    delete,
    distinct,
    func,
    insert,
    or_,
    select,
)

from app.modules.parts.models import (
    PartsCatalog,
    PartsDemandEstimate,
    ServiceSchedule,
)
from app.modules.parts.schemas import (
    DemandRow,
    DemandSummaryResponse,
    KpiTopPart,
    KpiTopRegion,
    PartItem,
    PartsCatalogResponse,
    TopByBrandItem,
    TopByRegionItem,
)
from app.modules.vehicles.models import Apskritis, VehicleSnapshot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# T05 — compute_parts_demand_estimate
# ---------------------------------------------------------------------------


async def compute_parts_demand_estimate(
    session: AsyncSession, snapshot_date: date
) -> int:
    """Materialize ``parts_demand_estimate`` rows for ``snapshot_date``.

    Implementation is a single ``INSERT … FROM SELECT … GROUP BY …``
    statement joining ``vehicle_snapshots x service_schedule x
    apskritis``. The function:

    1. DELETEs existing ``parts_demand_estimate`` rows for the target
       ``snapshot_date`` (idempotency contract from REQ-5).
    2. INSERTs aggregated rows from the eligibility join.

    Returns the number of rows inserted.

    Caller commits the session — the function does NOT commit. This
    matches the existing ingest-pipeline convention where session
    boundaries are owned by the entry point (CLI / Celery task /
    test).

    REQ-4 eligibility predicate (OR / AND semantics):

    - Time-only parts (``interval_km IS NULL``): only the years rule
      can fire — the km branch is short-circuited by the NULL check.
    - Mileage-only parts (``interval_years IS NULL``): only the km
      rule can fire.
    - Parts with both: vehicle qualifies if EITHER threshold is met
      (the two branches are wrapped in ``or_(...)``).

    Phase-1 placeholder values: ``projected_*`` columns all equal
    ``eligible_now``; confidence bands are ±15% (FLOOR/CEIL).
    """
    # Idempotency: DELETE existing rows for this snapshot before INSERT.
    await session.execute(
        delete(PartsDemandEstimate).where(
            PartsDemandEstimate.snapshot_date == snapshot_date
        )
    )

    eligible_now_expr = func.count().label("eligible_now")

    select_stmt = (
        select(
            VehicleSnapshot.marke.label("marke"),
            VehicleSnapshot.komercinis_pav.label("komercinis_pav"),
            Apskritis.code.label("region_code"),
            ServiceSchedule.part_id.label("part_id"),
            eligible_now_expr,
            # Phase-1 placeholders — all three projection columns
            # equal eligible_now (see REQ-4 acceptance + Decision #4).
            func.count().label("projected_3mo"),
            func.count().label("projected_6mo"),
            func.count().label("projected_12mo"),
            func.avg(VehicleSnapshot.vehicle_age_years).label("mean_age_years"),
            func.avg(VehicleSnapshot.rida).label("mean_mileage_km"),
            func.floor(func.count() * 0.85).label("confidence_lower"),
            func.ceil(func.count() * 1.15).label("confidence_upper"),
        )
        .select_from(VehicleSnapshot)
        .join(
            ServiceSchedule,
            and_(
                ServiceSchedule.marke == VehicleSnapshot.marke,
                ServiceSchedule.komercinis_pav == VehicleSnapshot.komercinis_pav,
                VehicleSnapshot.gamybos_metai >= ServiceSchedule.year_band_start,
                VehicleSnapshot.gamybos_metai <= ServiceSchedule.year_band_end,
            ),
        )
        .join(Apskritis, Apskritis.id == VehicleSnapshot.apskritis_id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(
            or_(
                and_(
                    ServiceSchedule.interval_km.isnot(None),
                    VehicleSnapshot.rida >= ServiceSchedule.interval_km,
                ),
                and_(
                    ServiceSchedule.interval_years.isnot(None),
                    VehicleSnapshot.vehicle_age_years >= ServiceSchedule.interval_years,
                ),
            )
        )
        .group_by(
            VehicleSnapshot.marke,
            VehicleSnapshot.komercinis_pav,
            Apskritis.code,
            ServiceSchedule.part_id,
        )
    )

    insert_stmt = insert(PartsDemandEstimate).from_select(
        [
            "marke",
            "komercinis_pav",
            "region_code",
            "part_id",
            "eligible_now",
            "projected_3mo",
            "projected_6mo",
            "projected_12mo",
            "mean_age_years",
            "mean_mileage_km",
            "confidence_lower",
            "confidence_upper",
        ],
        select_stmt.add_columns(),
    )

    # The ``snapshot_date`` column is missing from the select above
    # because it's a literal-bound value rather than an aggregated
    # expression. We add it via a literal column on the SELECT side.
    # SQLAlchemy's ``from_select`` requires the column count + order
    # to match the INSERT target, so we rebuild the SELECT with the
    # snapshot_date literal at the front.
    from sqlalchemy import literal

    snapshot_date_literal = literal(snapshot_date).label("snapshot_date")
    full_select = (
        select(
            snapshot_date_literal,
            VehicleSnapshot.marke.label("marke"),
            VehicleSnapshot.komercinis_pav.label("komercinis_pav"),
            Apskritis.code.label("region_code"),
            ServiceSchedule.part_id.label("part_id"),
            func.count().label("eligible_now"),
            func.count().label("projected_3mo"),
            func.count().label("projected_6mo"),
            func.count().label("projected_12mo"),
            func.avg(VehicleSnapshot.vehicle_age_years).label("mean_age_years"),
            func.avg(VehicleSnapshot.rida).label("mean_mileage_km"),
            func.floor(func.count() * 0.85).label("confidence_lower"),
            func.ceil(func.count() * 1.15).label("confidence_upper"),
        )
        .select_from(VehicleSnapshot)
        .join(
            ServiceSchedule,
            and_(
                ServiceSchedule.marke == VehicleSnapshot.marke,
                ServiceSchedule.komercinis_pav == VehicleSnapshot.komercinis_pav,
                VehicleSnapshot.gamybos_metai >= ServiceSchedule.year_band_start,
                VehicleSnapshot.gamybos_metai <= ServiceSchedule.year_band_end,
            ),
        )
        .join(Apskritis, Apskritis.id == VehicleSnapshot.apskritis_id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(
            or_(
                and_(
                    ServiceSchedule.interval_km.isnot(None),
                    VehicleSnapshot.rida >= ServiceSchedule.interval_km,
                ),
                and_(
                    ServiceSchedule.interval_years.isnot(None),
                    VehicleSnapshot.vehicle_age_years >= ServiceSchedule.interval_years,
                ),
            )
        )
        .group_by(
            VehicleSnapshot.marke,
            VehicleSnapshot.komercinis_pav,
            Apskritis.code,
            ServiceSchedule.part_id,
        )
    )

    final_insert = insert(PartsDemandEstimate).from_select(
        [
            "snapshot_date",
            "marke",
            "komercinis_pav",
            "region_code",
            "part_id",
            "eligible_now",
            "projected_3mo",
            "projected_6mo",
            "projected_12mo",
            "mean_age_years",
            "mean_mileage_km",
            "confidence_lower",
            "confidence_upper",
        ],
        full_select,
    )

    # Suppress unused-name warning for the intermediate insert_stmt /
    # select_stmt — they are kept above as documentation of the
    # incremental construction, even though only ``final_insert`` is
    # executed. Vulture would otherwise flag them.
    _ = insert_stmt
    _ = select_stmt

    result = await session.execute(final_insert)
    # ``Result.rowcount`` exists on the CursorResult subclass returned for
    # INSERT/UPDATE/DELETE statements; mypy infers the abstract Result here,
    # so the cast is purely a type-system hint.
    rowcount = getattr(result, "rowcount", 0)
    return int(rowcount or 0)


# ---------------------------------------------------------------------------
# T06 — Read helpers used by the routes
# ---------------------------------------------------------------------------


async def list_catalog(session: AsyncSession) -> PartsCatalogResponse:
    """REQ-7: catalog ordered by ``display_order`` ASC."""
    stmt = select(PartsCatalog).order_by(PartsCatalog.display_order.asc())
    rows = (await session.execute(stmt)).scalars().all()
    return PartsCatalogResponse(items=[PartItem.model_validate(r) for r in rows])


async def _has_demand_rows(session: AsyncSession, snapshot_date: date) -> bool:
    """Existence check used by every demand-side helper for the 404 contract."""
    stmt = (
        select(PartsDemandEstimate.snapshot_date)
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .limit(1)
    )
    return (await session.execute(stmt)).first() is not None


async def list_demand(
    session: AsyncSession,
    snapshot_date: date,
    *,
    part_id: int | None = None,
    region: str | None = None,
    brand: str | None = None,
):
    """REQ-8: ``parts_demand_estimate`` rows for ``snapshot_date``.

    Returns ``None`` when no rows exist for the resolved snapshot —
    the route maps that to the byte-exact 404. Filter params combine
    as AND.
    """
    if not await _has_demand_rows(session, snapshot_date):
        return None

    stmt = (
        select(
            PartsDemandEstimate.snapshot_date,
            PartsDemandEstimate.marke,
            PartsDemandEstimate.komercinis_pav,
            PartsDemandEstimate.region_code,
            PartsDemandEstimate.part_id,
            PartsCatalog.code,
            PartsCatalog.name_en,
            PartsDemandEstimate.eligible_now,
            PartsDemandEstimate.projected_3mo,
            PartsDemandEstimate.projected_6mo,
            PartsDemandEstimate.projected_12mo,
            PartsDemandEstimate.mean_age_years,
            PartsDemandEstimate.mean_mileage_km,
            PartsDemandEstimate.confidence_lower,
            PartsDemandEstimate.confidence_upper,
        )
        .join(PartsCatalog, PartsCatalog.id == PartsDemandEstimate.part_id)
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .order_by(
            PartsDemandEstimate.eligible_now.desc(),
            PartsDemandEstimate.marke.asc(),
            PartsDemandEstimate.komercinis_pav.asc(),
            PartsDemandEstimate.region_code.asc(),
            PartsDemandEstimate.part_id.asc(),
        )
    )
    if part_id is not None:
        stmt = stmt.where(PartsDemandEstimate.part_id == part_id)
    if region is not None:
        stmt = stmt.where(PartsDemandEstimate.region_code == region)
    if brand is not None:
        stmt = stmt.where(PartsDemandEstimate.marke == brand)

    rows = (await session.execute(stmt)).all()
    items = [
        DemandRow(
            snapshot_date=r.snapshot_date,
            marke=r.marke,
            komercinis_pav=r.komercinis_pav,
            region_code=r.region_code,
            part_id=r.part_id,
            code=r.code,
            name_en=r.name_en,
            eligible_now=r.eligible_now,
            projected_3mo=r.projected_3mo,
            projected_6mo=r.projected_6mo,
            projected_12mo=r.projected_12mo,
            mean_age_years=r.mean_age_years,
            mean_mileage_km=r.mean_mileage_km,
            confidence_lower=r.confidence_lower,
            confidence_upper=r.confidence_upper,
        )
        for r in rows
    ]
    return {"snapshot_date": snapshot_date, "items": items}


async def top_by_region(
    session: AsyncSession,
    snapshot_date: date,
    *,
    part_id: int,
    limit: int = 10,
):
    """REQ-9: top-N regions for ``part_id`` by total ``eligible_now`` desc."""
    if not await _has_demand_rows(session, snapshot_date):
        return None

    eligible_now_sum = func.sum(PartsDemandEstimate.eligible_now).label("eligible_now")
    stmt = (
        select(
            PartsDemandEstimate.region_code.label("region_code"),
            Apskritis.description_en.label("region_name"),
            eligible_now_sum,
            func.sum(PartsDemandEstimate.projected_3mo).label("projected_3mo"),
            func.sum(PartsDemandEstimate.projected_6mo).label("projected_6mo"),
            func.sum(PartsDemandEstimate.projected_12mo).label("projected_12mo"),
            func.sum(PartsDemandEstimate.confidence_lower).label("confidence_lower"),
            func.sum(PartsDemandEstimate.confidence_upper).label("confidence_upper"),
        )
        .select_from(PartsDemandEstimate)
        .join(
            Apskritis,
            Apskritis.code == PartsDemandEstimate.region_code,
            isouter=True,
        )
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .where(PartsDemandEstimate.part_id == part_id)
        .group_by(PartsDemandEstimate.region_code, Apskritis.description_en)
        .order_by(eligible_now_sum.desc())
        .limit(limit)
    )

    rows = (await session.execute(stmt)).all()
    items = [
        TopByRegionItem(
            region_code=r.region_code,
            region_name=r.region_name,
            eligible_now=int(r.eligible_now or 0),
            projected_3mo=int(r.projected_3mo or 0),
            projected_6mo=int(r.projected_6mo or 0),
            projected_12mo=int(r.projected_12mo or 0),
            confidence_lower=int(r.confidence_lower or 0),
            confidence_upper=int(r.confidence_upper or 0),
        )
        for r in rows
    ]
    return {"snapshot_date": snapshot_date, "part_id": part_id, "items": items}


async def top_by_brand(
    session: AsyncSession,
    snapshot_date: date,
    *,
    part_id: int,
    region: str | None = None,
    limit: int = 10,
):
    """REQ-10: top-N (marke, komercinis_pav) pairs for ``part_id``."""
    if not await _has_demand_rows(session, snapshot_date):
        return None

    eligible_now_sum = func.sum(PartsDemandEstimate.eligible_now).label("eligible_now")
    stmt = (
        select(
            PartsDemandEstimate.marke.label("marke"),
            PartsDemandEstimate.komercinis_pav.label("komercinis_pav"),
            eligible_now_sum,
            func.sum(PartsDemandEstimate.projected_3mo).label("projected_3mo"),
            func.sum(PartsDemandEstimate.projected_6mo).label("projected_6mo"),
            func.sum(PartsDemandEstimate.projected_12mo).label("projected_12mo"),
            func.sum(PartsDemandEstimate.confidence_lower).label("confidence_lower"),
            func.sum(PartsDemandEstimate.confidence_upper).label("confidence_upper"),
        )
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .where(PartsDemandEstimate.part_id == part_id)
        .group_by(PartsDemandEstimate.marke, PartsDemandEstimate.komercinis_pav)
        .order_by(eligible_now_sum.desc())
        .limit(limit)
    )
    if region is not None:
        stmt = stmt.where(PartsDemandEstimate.region_code == region)

    rows = (await session.execute(stmt)).all()
    items = [
        TopByBrandItem(
            marke=r.marke,
            komercinis_pav=r.komercinis_pav,
            eligible_now=int(r.eligible_now or 0),
            projected_3mo=int(r.projected_3mo or 0),
            projected_6mo=int(r.projected_6mo or 0),
            projected_12mo=int(r.projected_12mo or 0),
            confidence_lower=int(r.confidence_lower or 0),
            confidence_upper=int(r.confidence_upper or 0),
        )
        for r in rows
    ]
    return {
        "snapshot_date": snapshot_date,
        "part_id": part_id,
        "region": region,
        "items": items,
    }


async def demand_summary(
    session: AsyncSession, snapshot_date: date
) -> DemandSummaryResponse | None:
    """REQ-11: KPI summary for the dashboard.

    Returns ``None`` when no ``parts_demand_estimate`` rows exist for
    the resolved snapshot — the route maps that to the byte-exact 404.

    ``total_vehicles_overdue`` is the count of distinct vehicles
    eligible for ≥1 part — re-runs the same eligibility join as
    ``compute_parts_demand_estimate`` but counts distinct
    ``vehicle_snapshots.row_hash`` so vehicles eligible for multiple
    parts are not double-counted (per design.md REQ-11 aggregation).
    """
    if not await _has_demand_rows(session, snapshot_date):
        return None

    fleet_stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )
    total_fleet_count = (await session.execute(fleet_stmt)).scalar_one()

    overdue_stmt = (
        select(func.count(distinct(VehicleSnapshot.row_hash)))
        .select_from(VehicleSnapshot)
        .join(
            ServiceSchedule,
            and_(
                ServiceSchedule.marke == VehicleSnapshot.marke,
                ServiceSchedule.komercinis_pav == VehicleSnapshot.komercinis_pav,
                VehicleSnapshot.gamybos_metai >= ServiceSchedule.year_band_start,
                VehicleSnapshot.gamybos_metai <= ServiceSchedule.year_band_end,
            ),
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(
            or_(
                and_(
                    ServiceSchedule.interval_km.isnot(None),
                    VehicleSnapshot.rida >= ServiceSchedule.interval_km,
                ),
                and_(
                    ServiceSchedule.interval_years.isnot(None),
                    VehicleSnapshot.vehicle_age_years >= ServiceSchedule.interval_years,
                ),
            )
        )
    )
    total_vehicles_overdue = (await session.execute(overdue_stmt)).scalar_one()

    top_part_stmt = (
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
        .limit(1)
    )
    top_part_row = (await session.execute(top_part_stmt)).first()
    top_part: KpiTopPart | None = None
    if top_part_row is not None:
        top_part_count_raw = top_part_row._mapping["count"]
        top_part = KpiTopPart(
            part_id=top_part_row.part_id,
            code=top_part_row.code,
            name_en=top_part_row.name_en,
            count=int(top_part_count_raw or 0),
        )

    top_region_stmt = (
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
        .limit(1)
    )
    top_region_row = (await session.execute(top_region_stmt)).first()
    top_region: KpiTopRegion | None = None
    if top_region_row is not None:
        top_region_count_raw = top_region_row._mapping["count"]
        top_region = KpiTopRegion(
            region_code=top_region_row.region_code,
            region_name=top_region_row.region_name,
            count=int(top_region_count_raw or 0),
        )

    return DemandSummaryResponse(
        snapshot_date=snapshot_date,
        total_fleet_count=int(total_fleet_count or 0),
        total_vehicles_overdue=int(total_vehicles_overdue or 0),
        top_part=top_part,
        top_region=top_region,
    )


__all__ = [
    "compute_parts_demand_estimate",
    "demand_summary",
    "list_catalog",
    "list_demand",
    "top_by_brand",
    "top_by_region",
]

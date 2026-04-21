"""Generic SQL aggregate helpers for the AI chat ``ai-chat-generic-tools``
feature (extends the 10 narrow helpers from :mod:`stats` / :mod:`regional`).

The four generic chat tools — ``get_count`` (T03), ``get_top_by_metric``
(T04), ``get_time_series`` (T05), ``get_distribution`` (T06) — share a
single SQL-helper module here so the per-tool bodies in
:mod:`app.modules.chat.tools` stay focused on *normalisation +
ChartSpec assembly* rather than SQL emission. T03 ships
:func:`count_vehicles`; T04 ships :func:`top_by_metric` +
:func:`import_rate_denominator`; T05/T06 layer the remaining helpers
(``time_series``, ``distribution``).

Module-discipline: this module mirrors :mod:`regional` — no route
imports, no circular pulls, pure SQL emission against
:class:`VehicleSnapshot`. Predicates come from
:func:`app.modules.chat.tools._build_generic_filters`; helpers here
just AND-combine + GROUP BY + COUNT(*) / AVG(...) / etc.

Round-trip count: 1 query per helper (``import_rate_denominator`` is a
separate query — the chat tool body issues both numerator + denominator
sequentially).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

import sqlalchemy as sa
from sqlalchemy import case, desc, func
from sqlalchemy.orm import aliased

from app.modules.vehicles.models import (
    Apskritis,
    DaeStatusas,
    Degalai,
    VehicleSnapshot,
)

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql import Select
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


# ---------------------------------------------------------------------------
# top_by_metric — T04 (ai-chat-generic-tools REQ-2)
# ---------------------------------------------------------------------------
#
# 7 group_by axes x 7 metrics = 49 distinct SQL shapes. We dispatch via
# two helpers:
#
# * ``_group_by_column(snapshot_date, group_by)`` — returns
#   ``(label_expr, label_alias_str)`` for the GROUP BY column. Ten of the
#   axes use a direct column on ``vehicle_snapshots``; ``region``
#   joins ``apskritis`` on ``apskritis_id``; ``fuel`` joins ``degalai``
#   on ``degalai_id``; ``year`` is :attr:`VehicleSnapshot.gamybos_metai`.
#
# * ``_metric_expression(snapshot_date, metric, *, older_than, include_zero_mileage)``
#   — returns ``(value_expr, optional_extra_predicates)`` for the
#   aggregate. Ratio metrics (``pct_older_than_N``, ``pct_active``)
#   use ``func.count(case((...))) * 100.0 / NULLIF(count(*), 0)``;
#   ``import_rate`` is computed in the chat-tool body (numerator =
#   per-group counts here; denominator = a separate query).
#
# A few axes need a JOIN to a lookup table:
#   - ``region`` (county) → ``apskritis``  (we use Apskritis.code)
#   - ``fuel`` → ``degalai`` (we use Degalai.code)
# Aliases are used so an inadvertent self-join (e.g. when the predicate
# list also references the same lookup table for filtering) doesn't
# trigger SQLAlchemy auto-correlation collisions.
# ---------------------------------------------------------------------------


_REGION_GRANULARITY = Literal["county", "municipality"]


def _group_by_column(
    group_by: str,
    *,
    region_granularity: _REGION_GRANULARITY = "county",
) -> tuple[Any, str, list[Any]]:
    """Return ``(label_expr, label_alias, extra_join_specs)`` for the
    GROUP BY axis.

    ``extra_join_specs`` is a list of ``(target, on_clause)`` tuples the
    caller appends via ``stmt.outerjoin(target, on_clause)`` — ``None``
    for axes that group by a direct column on ``vehicle_snapshots``.

    The label alias becomes the dict key in the returned rows
    (``"marke"`` / ``"modelis"`` / ``"region"`` / ``"fuel"`` /
    ``"body_type"`` / ``"year"`` / ``"origin_country"``).
    """

    if group_by == "marke":
        return VehicleSnapshot.marke, "marke", []
    if group_by == "modelis":
        return VehicleSnapshot.komercinis_pav, "modelis", []
    if group_by == "year":
        return VehicleSnapshot.gamybos_metai, "year", []
    if group_by == "body_type":
        return VehicleSnapshot.keb_pavadinimas, "body_type", []
    if group_by == "origin_country":
        return VehicleSnapshot.kilmes_salis, "origin_country", []
    if group_by == "fuel":
        # Aliased so the filter helper's own ``Degalai`` EXISTS subquery
        # doesn't accidentally collide with this LEFT JOIN.
        fuel_alias = aliased(Degalai)
        return (
            fuel_alias.code,
            "fuel",
            [(fuel_alias, fuel_alias.id == VehicleSnapshot.degalai_id)],
        )
    if group_by == "region":
        if region_granularity == "municipality":
            return VehicleSnapshot.savivaldybe, "region", []
        # County granularity → join apskritis to surface the 3-letter code.
        county_alias = aliased(Apskritis)
        return (
            county_alias.code,
            "region",
            [(county_alias, county_alias.id == VehicleSnapshot.apskritis_id)],
        )
    msg = f"unsupported group_by axis: {group_by!r}"
    raise ValueError(msg)


def _metric_value_expression(
    metric: str,
    snapshot_year: int,
    *,
    older_than: int = 15,
) -> Any:
    """Return the ``value`` aggregate SQL expression for ``metric``.

    ``count`` ⇒ ``COUNT(*)``; ``avg_mileage`` ⇒ ``AVG(rida)`` etc. The
    caller is responsible for AND-ing in the ``rida > 0`` guard for
    mileage metrics (REQ-7) — we keep this expression-only helper
    stateless so the metric matrix stays readable.

    For the ratio metrics, this returns the per-group ratio expression
    directly; a follow-up multiply by ``100.0`` is intentionally NOT
    applied here so chart-side rendering can format as raw float (per
    REQ-2 ``import_rate`` resolution carried over).
    """

    if metric == "count":
        return func.count().label("value")
    if metric == "avg_mileage":
        # NULL ``rida`` rows are auto-skipped by ``func.avg`` (Postgres
        # semantics), but the rida>0 guard further excludes 0-mileage
        # rows. The guard belongs to the per-tool predicate list; this
        # expression simply averages whatever survives the predicates.
        return func.avg(VehicleSnapshot.rida).label("value")
    if metric == "avg_age":
        # snapshot_year - gamybos_metai → cast to float to ensure the
        # average is a float, not an int division floor.
        age_float_expr = sa.cast(snapshot_year - VehicleSnapshot.gamybos_metai, sa.Float)
        return func.avg(age_float_expr).label("value")
    if metric == "avg_mileage_per_year":
        # rida * 1.0 / NULLIF(snapshot_year - gamybos_metai, 0). Guard
        # against div-zero for current-year vehicles.
        raw_age_expr = snapshot_year - VehicleSnapshot.gamybos_metai
        per_year_expr = VehicleSnapshot.rida * 1.0 / func.nullif(raw_age_expr, 0)
        return func.avg(per_year_expr).label("value")
    if metric == "pct_older_than_N":
        # 100.0 * COUNT(*) FILTER (WHERE snapshot_year - gamybos_metai > N)
        #     / NULLIF(COUNT(*), 0)
        # Implemented via case expression; sa.func.count(case((cond, 1)))
        # is the standard idiom (see stats.py:1406).
        older_than_expr = snapshot_year - VehicleSnapshot.gamybos_metai
        is_older = older_than_expr > older_than
        # Use a float multiplier so int-int division doesn't floor.
        return (
            100.0 * func.count(case((is_older, 1))) / func.nullif(func.count(), 0)
        ).label("value")
    if metric == "pct_active":
        # 100.0 * COUNT(*) FILTER (dae_statusas.code='T') / NULLIF(COUNT(*), 0)
        # Requires a LEFT JOIN to dae_statusas — the chat tool body
        # adds this join when the metric is ``pct_active``. The caller
        # supplies the FK alias as a column expression via the
        # ``_metric_join_for_pct_active`` helper below.
        # We can't reference an aliased DaeStatusas from a free-standing
        # function, so instead we emit the predicate against the
        # canonical DaeStatusas — auto-correlation rules will pick the
        # outermost SELECT-FROM target (the LEFT JOIN added by the
        # caller).
        is_active = DaeStatusas.code == "T"
        return (
            100.0 * func.count(case((is_active, 1))) / func.nullif(func.count(), 0)
        ).label("value")
    if metric == "import_rate":
        # Numerator is just COUNT(*) for the per-group window (the
        # caller AND-combines the reg_date_* predicates upstream); the
        # denominator is a separate query (``import_rate_denominator``)
        # the chat tool issues, then computes the ratio in Python.
        return func.count().label("value")
    msg = f"unsupported metric: {metric!r}"
    raise ValueError(msg)


def _build_top_by_metric_stmt(
    *,
    snapshot_date: date,
    group_by: str,
    metric: str,
    n: int,
    predicates: list[ColumnElement[bool]],
    older_than: int,
    region_granularity: _REGION_GRANULARITY,
    include_zero_mileage: bool,
) -> Select:
    """Build the SELECT statement for ``top_by_metric`` (load-bearing for
    both the SQL run and the dedicated compile-text tests).
    """

    label_expr, label_alias, joins = _group_by_column(
        group_by, region_granularity=region_granularity
    )
    snapshot_year = snapshot_date.year
    value_expr = _metric_value_expression(metric, snapshot_year, older_than=older_than)

    extra_predicates: list[ColumnElement[bool]] = []

    # Mileage-aware metrics enforce ``rida > 0`` unless include_zero_mileage.
    if metric in {"avg_mileage", "avg_mileage_per_year"} and not include_zero_mileage:
        extra_predicates.append(VehicleSnapshot.rida > 0)

    # ``pct_active`` and ``pct_older_than_N`` benefit from filtering out
    # NULL gamybos_metai rows (otherwise the older-than calculation is NULL
    # and the case-when never increments — which IS the correct behavior,
    # but excluding upstream keeps the denominator clean).
    if metric == "pct_older_than_N":
        extra_predicates.append(VehicleSnapshot.gamybos_metai.is_not(None))

    # Snapshot scope predicate (helpers append it implicitly per the T03
    # convention so callers don't double-emit).
    snapshot_pred = VehicleSnapshot.snapshot_date == snapshot_date

    stmt: Select = (
        sa.select(
            label_expr.label(label_alias),
            value_expr,
        )
        # Anchor the FROM at vehicle_snapshots so subsequent .outerjoin(...)
        # calls have an unambiguous left-hand side. Aliased lookup tables
        # would otherwise raise InvalidRequestError when SQLAlchemy
        # cannot disambiguate the left side.
        .select_from(VehicleSnapshot)
    )

    # Add JOINs for axes that need them.
    for target, on_clause in joins:
        stmt = stmt.outerjoin(target, on_clause)

    # ``pct_active`` needs a LEFT JOIN to ``dae_statusas`` so the
    # case((DaeStatusas.code=='T', 1)) expression references the joined
    # row. Use the canonical DaeStatusas (NOT an alias) so the
    # case-expression in ``_metric_value_expression`` resolves to the
    # joined column.
    if metric == "pct_active":
        stmt = stmt.outerjoin(
            DaeStatusas, DaeStatusas.id == VehicleSnapshot.dae_statusas_id
        )

    combined = (
        sa.and_(*predicates, *extra_predicates)
        if (predicates or extra_predicates)
        else sa.true()
    )
    stmt = stmt.where(snapshot_pred, combined)
    stmt = stmt.group_by(label_expr).order_by(desc(value_expr)).limit(n)
    return stmt


async def top_by_metric(
    session: AsyncSession,
    snapshot_date: date,
    *,
    group_by: str,
    metric: str,
    n: int,
    predicates: list[ColumnElement[bool]],
    older_than: int = 15,
    region_granularity: _REGION_GRANULARITY = "county",
    include_zero_mileage: bool = False,
) -> list[dict[str, Any]]:
    """Return the top-``n`` ``(group, value)`` rows for ``snapshot_date``
    (``ai-chat-generic-tools`` REQ-2).

    Returns a list of dicts ``{<group_key>: str | int | None, "value": int | float}``
    sorted by ``value`` desc, capped at ``n``.

    The 7 metrics:
      * ``count`` — ``COUNT(*)``.
      * ``avg_mileage`` — ``AVG(rida)`` with ``rida > 0`` guard (REQ-7).
      * ``avg_age`` — ``AVG(snapshot_year - gamybos_metai)``.
      * ``avg_mileage_per_year`` — ``AVG(rida / NULLIF(age, 0))`` with
        ``rida > 0`` guard (REQ-7).
      * ``pct_older_than_N`` — ``100 * COUNT(WHERE age > N) / COUNT(*)``.
      * ``pct_active`` — ``100 * COUNT(WHERE dae_statusas.code='T') /
        COUNT(*)``. The chat tool body relaxes ``status`` to ``"all"``
        BEFORE building predicates so the denominator includes
        deregistered rows.
      * ``import_rate`` — numerator (per-group counts on the reg-date
        window). The denominator is a separate query
        (:func:`import_rate_denominator`) the chat tool issues and
        joins in Python.

    NULL group keys collapse into a single bucket (Postgres groups
    NULLs together); the chat tool body re-labels these as
    ``"Unknown"`` if material to the question.
    """

    stmt = _build_top_by_metric_stmt(
        snapshot_date=snapshot_date,
        group_by=group_by,
        metric=metric,
        n=n,
        predicates=predicates,
        older_than=older_than,
        region_granularity=region_granularity,
        include_zero_mileage=include_zero_mileage,
    )
    result = await session.execute(stmt)
    label_alias = stmt.selected_columns.keys()[0]
    rows: list[dict[str, Any]] = []
    for row in result.all():
        label = row[0]
        value = row[1]
        # Coerce numeric types so the chart payload contract stays clean
        # (Pydantic ChartSpec accepts ``str | int | float`` per cell).
        if value is None:
            # AVG / division can return NULL when no rows match.
            normalized: int | float = 0
        elif isinstance(value, (int, float)):
            normalized = float(value) if isinstance(value, float) else value
        else:
            # Decimal / similar — coerce to float.
            normalized = float(value)
        rows.append({label_alias: label, "value": normalized})
    return rows


# ---------------------------------------------------------------------------
# import_rate_denominator — T04 (REQ-2 / Q10)
# ---------------------------------------------------------------------------


def _build_import_rate_denominator_stmt(
    *,
    snapshot_date: date,
    group_by: str,
    predicates_no_dates: list[ColumnElement[bool]],
    region_granularity: _REGION_GRANULARITY = "county",
) -> Select:
    """Build the denominator SELECT for ``metric="import_rate"``.

    The denominator is the per-group fleet count on ``snapshot_date``
    using all non-date filter predicates. The CALLER is responsible for
    stripping ``reg_date_from`` / ``reg_date_to`` predicates BEFORE
    invoking this helper; the test suite pins the SQL output does NOT
    contain ``pirm_reg_data_lt`` regardless.
    """

    label_expr, label_alias, joins = _group_by_column(
        group_by, region_granularity=region_granularity
    )
    snapshot_pred = VehicleSnapshot.snapshot_date == snapshot_date

    stmt: Select = sa.select(
        label_expr.label(label_alias),
        func.count().label("denom"),
    ).select_from(VehicleSnapshot)
    for target, on_clause in joins:
        stmt = stmt.outerjoin(target, on_clause)
    stmt = stmt.where(
        snapshot_pred,
        sa.and_(*predicates_no_dates) if predicates_no_dates else sa.true(),
    ).group_by(label_expr)
    return stmt


async def import_rate_denominator(
    session: AsyncSession,
    snapshot_date: date,
    *,
    group_by: str,
    predicates_no_dates: list[ColumnElement[bool]],
    region_granularity: _REGION_GRANULARITY = "county",
) -> dict[str, int]:
    """Return ``{group_label: count}`` for the ``import_rate`` denominator
    (``ai-chat-generic-tools`` REQ-2 / Q10).

    The ``predicates_no_dates`` argument MUST exclude any
    ``pirm_reg_data_lt`` predicate — the chat tool body strips the
    ``reg_date_*`` filter axes before calling this helper. The
    accompanying compile-text test pins this invariant.
    """

    stmt = _build_import_rate_denominator_stmt(
        snapshot_date=snapshot_date,
        group_by=group_by,
        predicates_no_dates=predicates_no_dates,
        region_granularity=region_granularity,
    )
    result = await session.execute(stmt)
    out: dict[str, int] = {}
    for row in result.all():
        # NULL labels collapse into a single bucket; key as the empty
        # string so the chat-tool body knows to surface them as
        # "Unknown" (or skip).
        label = row[0]
        key = "" if label is None else str(label)
        out[key] = int(row[1] or 0)
    return out


__all__ = [
    "_build_import_rate_denominator_stmt",
    "_build_top_by_metric_stmt",
    "count_vehicles",
    "import_rate_denominator",
    "top_by_metric",
]

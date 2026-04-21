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


# ---------------------------------------------------------------------------
# time_series — T05 (ai-chat-generic-tools REQ-3)
# ---------------------------------------------------------------------------
#
# Single-series mode (``group_by=None``):
#     SELECT date_trunc(<gran>, pirm_reg_data_lt) AS bucket, <agg>
#     FROM   vehicle_snapshots
#     WHERE  snapshot_date = :snap AND <predicates>
#     GROUP  BY bucket
#     ORDER  BY bucket;
#
# Multi-series mode (``group_by`` set; cap pinned to top-N + Other in the
# chat-tool body):
#     SELECT date_trunc(<gran>, pirm_reg_data_lt) AS bucket,
#            COUNT(*) FILTER (WHERE <series_key>) AS <series_label_1>,
#            COUNT(*) FILTER (WHERE <series_key>) AS <series_label_2>,
#            …
#     FROM   vehicle_snapshots
#     WHERE  snapshot_date = :snap AND <predicates> AND
#            <series_label> IN (:s1, :s2, …)
#     GROUP  BY bucket
#     ORDER  BY bucket;
#
# Bucket label format is applied in the helper so the caller's
# ChartSpec is byte-identical with what the LLM-visible docstring
# advertises:
#   * ``month`` ⇒ ``"YYYY-MM"``
#   * ``quarter`` ⇒ ``"YYYY-QN"``
#   * ``year`` ⇒ ``"YYYY"``
# ---------------------------------------------------------------------------


_TIME_SERIES_GROUP_BY = Literal["fuel", "body_type", "marke", "region", "owner_type"]


def _format_bucket_label(bucket: Any, granularity: str) -> str:
    """Format the ``date_trunc(...)``-derived bucket as the LLM-visible
    label (REQ-3 design.md ChartSpec mapping).

    ``bucket`` is a ``datetime`` / ``date`` (Postgres returns the truncated
    timestamp); ``granularity`` is one of ``month`` / ``quarter`` / ``year``.
    """

    if bucket is None:
        return "Unknown"
    # Postgres date_trunc returns a timestamp (or date for date inputs).
    # Either way, year + month attributes are available.
    year = bucket.year
    if granularity == "year":
        return f"{year}"
    if granularity == "quarter":
        # Postgres ``date_trunc('quarter', ...)`` always pegs the month to
        # 1, 4, 7, or 10 — convert to Q1..Q4.
        quarter = ((bucket.month - 1) // 3) + 1
        return f"{year}-Q{quarter}"
    # month
    return f"{year}-{bucket.month:02d}"


def _time_series_value_expression(metric: str, snapshot_year: int) -> Any:
    """Return the per-bucket aggregate SQL expression for ``time_series``.

    Subset of ``_metric_value_expression`` — only ``count``, ``avg_mileage``,
    ``avg_age`` are valid for time series (REQ-3 acceptance).
    """

    if metric == "count":
        return func.count().label("value")
    if metric == "avg_mileage":
        return func.avg(VehicleSnapshot.rida).label("value")
    if metric == "avg_age":
        age_float_expr = sa.cast(snapshot_year - VehicleSnapshot.gamybos_metai, sa.Float)
        return func.avg(age_float_expr).label("value")
    msg = f"unsupported metric for time_series: {metric!r}"
    raise ValueError(msg)


def _series_column_expression(
    group_by: str,
    *,
    region_granularity: _REGION_GRANULARITY = "county",
) -> tuple[Any, list[Any]]:
    """Return ``(series_column_expr, extra_join_specs)`` for the
    ``group_by`` axis used to split a multi-series time series. Mirrors
    :func:`_group_by_column` but always returns a column expression
    suitable for the per-bucket per-series ``CASE WHEN``.
    """

    if group_by == "marke":
        return VehicleSnapshot.marke, []
    if group_by == "body_type":
        return VehicleSnapshot.keb_pavadinimas, []
    if group_by == "owner_type":
        # We expose owner_type as the FK alias; the chat tool body maps
        # the resulting ID back to a label via the lookup. For tests +
        # multi-series we surface the underlying FK code by joining
        # vald_tipas — but that's a v1.1 refinement. v1: surface the FK
        # numeric ID as-is (the chart series labels become "1", "2", …).
        return VehicleSnapshot.vald_tipas_id, []
    if group_by == "fuel":
        fuel_alias = aliased(Degalai)
        return (
            fuel_alias.code,
            [(fuel_alias, fuel_alias.id == VehicleSnapshot.degalai_id)],
        )
    if group_by == "region":
        if region_granularity == "municipality":
            return VehicleSnapshot.savivaldybe, []
        county_alias = aliased(Apskritis)
        return (
            county_alias.code,
            [(county_alias, county_alias.id == VehicleSnapshot.apskritis_id)],
        )
    msg = f"unsupported time_series group_by axis: {group_by!r}"
    raise ValueError(msg)


async def time_series(
    session: AsyncSession,
    snapshot_date: date,
    *,
    metric: str,
    granularity: str,
    group_by: str | None,
    predicates: list[ColumnElement[bool]],
    region_granularity: _REGION_GRANULARITY = "county",
    series_keys: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Return a list of per-bucket dicts for the time-series chart
    (``ai-chat-generic-tools`` REQ-3).

    Single-series mode (``group_by is None``): each row is
    ``{"bucket": "<label>", "value": int | float}``.

    Multi-series mode (``group_by`` set + ``series_keys`` provided): each
    row is ``{"bucket": "<label>", "<series_a>": <count>,
    "<series_b>": <count>, …}``. The caller (the chat tool body)
    pre-computes the top-N series via a separate "totals over the window"
    query, then asks for those exact series here. Keeping the cap-at-top-N
    selection at the tool-body layer means the helper's SQL stays
    deterministic + load-bearing for cache-key purposes.

    ``granularity`` ∈ ``month / quarter / year`` — drives both
    ``date_trunc(...)`` and the bucket label format.

    ``metric`` ∈ ``count / avg_mileage / avg_age``.

    Helpers append the snapshot-scope predicate implicitly; callers
    pass only their own filter predicates.
    """

    snapshot_year = snapshot_date.year
    bucket_expr = func.date_trunc(granularity, VehicleSnapshot.pirm_reg_data_lt)
    snapshot_pred = VehicleSnapshot.snapshot_date == snapshot_date
    not_null_pred = VehicleSnapshot.pirm_reg_data_lt.is_not(None)

    if group_by is None or not series_keys:
        # ----- Single series ----------------------------------------------
        value_expr = _time_series_value_expression(metric, snapshot_year)
        stmt: Select = (
            sa.select(bucket_expr.label("bucket"), value_expr)
            .select_from(VehicleSnapshot)
            .where(
                snapshot_pred,
                not_null_pred,
                sa.and_(*predicates) if predicates else sa.true(),
            )
            .group_by(bucket_expr)
            .order_by(bucket_expr)
        )
        result = await session.execute(stmt)
        rows: list[dict[str, Any]] = []
        for row in result.all():
            label = _format_bucket_label(row[0], granularity)
            value = row[1]
            if value is None:
                normalized: int | float = 0
            elif isinstance(value, (int, float)):
                normalized = float(value) if isinstance(value, float) else value
            else:
                normalized = float(value)
            rows.append({"bucket": label, "value": normalized})
        return rows

    # ----- Multi-series mode ----------------------------------------------
    # We project one COUNT(*) FILTER (WHERE series_col = key) column per
    # requested series. ``avg_mileage`` / ``avg_age`` in multi-series
    # mode emit the AVG of the matching rows per series.
    series_col, joins = _series_column_expression(
        group_by, region_granularity=region_granularity
    )

    stmt = sa.select(bucket_expr.label("bucket")).select_from(VehicleSnapshot)
    for target, on_clause in joins:
        stmt = stmt.outerjoin(target, on_clause)

    # Add one aggregate column per series_key.
    series_cols: list[Any] = []
    for series_key in series_keys:
        if metric == "count":
            agg_col = func.count(case((series_col == series_key, 1))).label(series_key)
        elif metric == "avg_mileage":
            agg_col = func.avg(
                case((series_col == series_key, VehicleSnapshot.rida))
            ).label(series_key)
        elif metric == "avg_age":
            age_float_expr = sa.cast(
                snapshot_year - VehicleSnapshot.gamybos_metai, sa.Float
            )
            agg_col = func.avg(case((series_col == series_key, age_float_expr))).label(
                series_key
            )
        else:
            msg = f"unsupported metric for time_series: {metric!r}"
            raise ValueError(msg)
        series_cols.append(agg_col)
        stmt = stmt.add_columns(agg_col)

    stmt = (
        stmt.where(
            snapshot_pred,
            not_null_pred,
            sa.and_(*predicates) if predicates else sa.true(),
        )
        .group_by(bucket_expr)
        .order_by(bucket_expr)
    )

    result = await session.execute(stmt)
    rows = []
    for row in result.all():
        out: dict[str, Any] = {"bucket": _format_bucket_label(row[0], granularity)}
        for idx, series_key in enumerate(series_keys, start=1):
            value = row[idx]
            if value is None:
                out[series_key] = 0
            elif isinstance(value, (int, float)):
                out[series_key] = float(value) if isinstance(value, float) else value
            else:
                out[series_key] = float(value)
        rows.append(out)
    return rows


__all__ = [
    "_build_import_rate_denominator_stmt",
    "_build_top_by_metric_stmt",
    "_format_bucket_label",
    "count_vehicles",
    "import_rate_denominator",
    "time_series",
    "top_by_metric",
]

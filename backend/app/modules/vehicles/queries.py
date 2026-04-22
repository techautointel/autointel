"""Named-aggregations registry + ``query_vehicles`` orchestrator (fleet-database T03).

Realizes spec REQ-3 (paginated row + aggregations response shape) and
REQ-4 (named-aggregations registry: ``total``, ``by_marke_top_20``,
``by_fuel_category``, ``by_apskritis``).

Module shape:

* :data:`AGGREGATION_REGISTRY` — name → async callable mapping. Each
  callable has the uniform signature
  ``(session, where_clause, snapshot_date) -> list[dict] | int``.
  ``total`` returns a scalar ``int`` (the orchestrator unpacks it
  alongside the row-count subquery); the other three return ``list[dict]``
  matching the per-aggregation row schemas in
  :mod:`app.modules.vehicles.schemas`
  (:class:`MarkeAggregateRow` / :class:`FuelAggregateRow` /
  :class:`ApskritisAggregateRow`).
* :func:`query_vehicles` — the orchestrator that resolves the snapshot
  date (via :func:`app.modules.vehicles.services.resolve_snapshot_date`),
  builds the WHERE clause once via
  :func:`app.modules.vehicles.filters.build_where_clause`, runs only the
  requested aggregations, fetches the row page, and returns the dict
  matching :class:`VehiclesQueryResponse`.

Each aggregation runs ONE ``SELECT`` against ``vehicle_snapshots``,
filtered by ``snapshot_date = :sd`` AND the shared WHERE clause. The
WHERE clause is composable (FK-keyed dimensions emit ``EXISTS`` scalar
subqueries per T02's design — see ``docs/specs/fleet-database/notes.md``
§ "T02 notes"). ``by_apskritis`` adds a LEFT JOIN to the ``apskritis``
lookup table to project ``apskritis_code`` + ``apskritis_description_en``
in the GROUP BY result; this is orthogonal to the filter predicate (the
``EXISTS`` subquery references the lookup independently).

The orchestrator NEVER computes an unrequested aggregation — the
registry lookup is gated by the request's ``aggregations`` list. An
unknown aggregation name raises :class:`ValueError` so the route layer
(T04) can translate it to HTTP 422 with the offending name in the body.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Protocol

from sqlalchemy import desc, func, select

from app.modules.vehicles.filters import build_where_clause
from app.modules.vehicles.models import (
    Apskritis,
    DaeStatusas,
    KategorijaKlase,
    VehicleSnapshot,
)
from app.modules.vehicles.services import (
    _FUEL_CATEGORY_DESCRIPTIONS,
    resolve_snapshot_date,
)
from app.modules.vehicles.stats import _FUEL_CATEGORY_BUCKETS_ORDER

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql.elements import ColumnElement

    from app.modules.vehicles.filters import FilterSpec


# ---------------------------------------------------------------------------
# Aggregation callables
# ---------------------------------------------------------------------------
#
# All four aggregation functions share the contract::
#
#     async def aggregation(
#         session: AsyncSession,
#         where_clause: ColumnElement[bool],
#         snapshot_date: date,
#     ) -> list[dict[str, Any]] | int
#
# ``total`` returns a scalar ``int``; the other three return ``list[dict]``.
# The orchestrator's response-assembly step inspects the value's type so
# the wire shape stays consistent with :class:`FleetAggregates`.


class _AggregationFn(Protocol):
    """Uniform signature shared by every entry in :data:`AGGREGATION_REGISTRY`."""

    async def __call__(
        self,
        session: AsyncSession,
        where_clause: ColumnElement[bool],
        snapshot_date: date,
    ) -> list[dict[str, Any]] | int: ...


async def _total_aggregation(
    session: AsyncSession,
    where_clause: ColumnElement[bool],
    snapshot_date: date,
) -> int:
    """Return ``COUNT(*)`` for the filtered snapshot universe.

    Single round-trip ``SELECT count(*) FROM vehicle_snapshots WHERE
    snapshot_date = :sd AND <where>``. The route layer's
    :class:`FleetAggregates.total` field is ``int | None``; we always
    return a non-null int here (zero is the empty-fixture answer).
    """

    stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(where_clause)
    )
    result = await session.execute(stmt)
    return int(result.scalar_one() or 0)


async def _by_marke_top_20(
    session: AsyncSession,
    where_clause: ColumnElement[bool],
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Top-20 makes by row count for the filtered snapshot universe.

    SQL shape:

    .. code-block:: sql

        SELECT marke, COUNT(*)
          FROM vehicle_snapshots
         WHERE snapshot_date = :sd AND <where>
         GROUP BY marke
         ORDER BY COUNT(*) DESC
         LIMIT 20

    Returns ``list[dict[{"marke": str, "count": int}]]`` per
    :class:`MarkeAggregateRow`. Rows with NULL ``marke`` (theoretical
    edge — the publisher emits a literal in every row) collapse to a
    single bucket but are NOT renamed to ``"Unknown"``: ``marke`` stays
    NULL in the dict so the frontend can render the publisher's exact
    semantics. (The column is ``str | None`` on
    :class:`VehicleSnapshot`.)
    """

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            VehicleSnapshot.marke.label("marke"),
            row_count_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(where_clause)
        .group_by(VehicleSnapshot.marke)
        .order_by(desc(row_count_col))
        .limit(20)
    )
    result = await session.execute(stmt)
    return [
        {"marke": row.marke, "count": int(row.row_count or 0)} for row in result.all()
    ]


async def _by_fuel_category(
    session: AsyncSession,
    where_clause: ColumnElement[bool],
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``fuel_category`` counts in canonical 8-bucket display order.

    Mirrors :func:`app.modules.vehicles.stats.stats_by_fuel`: the SQL
    side does a single ``GROUP BY fuel_category`` over the filtered
    snapshot universe; the Python side post-pads the result to a stable
    8-element list in :data:`_FUEL_CATEGORY_BUCKETS_ORDER` order with
    zero-count buckets included. The English description column is
    looked up from the frozen :data:`_FUEL_CATEGORY_DESCRIPTIONS`
    dict — NOT from a runtime lookup-table join.

    Returns ``list[dict]`` per :class:`FuelAggregateRow`
    (``fuel_category`` + ``fuel_category_description_en`` + ``count``);
    always 8 entries, regardless of the snapshot's distribution.

    Defensive: any NULL ``fuel_category`` value (theoretically
    impossible after the fuel-category-derivation T04 backfill since
    ``"unknown"`` is itself a bucket) collapses into the ``"unknown"``
    bucket so the response stays well-formed.
    """

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            VehicleSnapshot.fuel_category.label("fuel_category"),
            row_count_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(where_clause)
        .group_by(VehicleSnapshot.fuel_category)
    )
    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(_FUEL_CATEGORY_BUCKETS_ORDER, 0)
    for row in result.all():
        bucket = row.fuel_category if row.fuel_category is not None else "unknown"
        if bucket in counts:
            counts[bucket] += int(row.row_count or 0)

    return [
        {
            "fuel_category": label,
            "fuel_category_description_en": _FUEL_CATEGORY_DESCRIPTIONS[label],
            "count": counts[label],
        }
        for label in _FUEL_CATEGORY_BUCKETS_ORDER
    ]


async def _by_apskritis(
    session: AsyncSession,
    where_clause: ColumnElement[bool],
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``APSKRITIS`` counts (top-10 counties by row count).

    SQL shape:

    .. code-block:: sql

        SELECT apskritis.code, apskritis.description_en, COUNT(*)
          FROM vehicle_snapshots
          LEFT JOIN apskritis ON apskritis.id = vehicle_snapshots.apskritis_id
         WHERE vehicle_snapshots.snapshot_date = :sd AND <where>
         GROUP BY apskritis.code, apskritis.description_en
         ORDER BY COUNT(*) DESC
         LIMIT 10

    Returns ``list[dict]`` per :class:`ApskritisAggregateRow`. Rows
    whose ``apskritis_id`` is NULL aggregate into a single
    ``{"apskritis_code": "Unknown", "apskritis_description_en": None,
    "count": N}`` entry — included in the response when N > 0 (matches
    :func:`app.modules.vehicles.stats.stats_by_county` exactly).

    LEFT JOIN (not INNER) so NULL-FK rows that match the filter
    predicate still show up in the count; the WHERE clause's
    ``EXISTS`` subquery for the ``apskritis_code`` filter (T02) is
    composable with this join because Postgres' planner treats them
    independently.
    """

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            Apskritis.code.label("code"),
            Apskritis.description_en.label("description_en"),
            row_count_col,
        )
        .select_from(VehicleSnapshot)
        .outerjoin(Apskritis, VehicleSnapshot.apskritis_id == Apskritis.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(where_clause)
        .group_by(Apskritis.code, Apskritis.description_en)
        .order_by(desc(row_count_col))
        .limit(10)
    )
    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        bucket_count = int(row.row_count or 0)
        if row.code is None:
            items.append(
                {
                    "apskritis_code": "Unknown",
                    "apskritis_description_en": None,
                    "count": bucket_count,
                }
            )
        else:
            items.append(
                {
                    "apskritis_code": row.code,
                    "apskritis_description_en": row.description_en,
                    "count": bucket_count,
                }
            )
    return items


# ---------------------------------------------------------------------------
# Aggregation registry
# ---------------------------------------------------------------------------
#
# v1's closed 4-aggregation set per spec § Constraints. v2 adds new
# aggregations by appending entries here (and adding fields to
# :class:`FleetAggregates`) — additive change, does NOT break existing
# clients (per the spec's "registry is extensible" decision).

AGGREGATION_REGISTRY: dict[str, _AggregationFn] = {
    "total": _total_aggregation,
    "by_marke_top_20": _by_marke_top_20,
    "by_fuel_category": _by_fuel_category,
    "by_apskritis": _by_apskritis,
}


# ---------------------------------------------------------------------------
# Row-page query (for the ``items`` field of the response)
# ---------------------------------------------------------------------------


def _build_row_page_query(
    where_clause: ColumnElement[bool],
    snapshot_date: date,
    sort: str,
    page: int,
    page_size: int,
) -> Any:
    """Build the paginated row SELECT for ``VehiclesQueryResponse.items``.

    Projects the 12 columns of :class:`VehicleRow` via LEFT JOINs to the
    ``apskritis`` / ``dae_statusas`` / ``kategorija_klase`` lookup tables
    so the row carries both the lookup ``code`` (for filtering /
    interaction) and ``description_en`` (for display) without an extra
    round-trip per row.

    Sort spec: a leading ``"-"`` flips to descending. The default v1
    sort is ``"-gamybos_metai"`` — the route layer's request envelope
    locks the default at the schema layer.
    """

    descending = sort.startswith("-")
    # v1 supports a single sort axis (``gamybos_metai`` is the only
    # default the spec calls out). Other axes can be added in a later
    # task; for now the column is fixed regardless of which name the
    # caller supplied so the v1 wire shape stays predictable. The
    # route layer (T04) can layer an explicit whitelist on top of this.
    sort_column = VehicleSnapshot.gamybos_metai

    primary_order = desc(sort_column) if descending else sort_column
    # Tiebreaker on ``row_hash`` so paginated slices are a strict
    # partition of the sorted result — without a stable secondary key,
    # Postgres may return tied rows in any order between page requests
    # and a row can appear on two pages. ``row_hash`` is part of the
    # composite PK ``(snapshot_date, row_hash)`` so it's already
    # indexed and uniquely determines a row within the snapshot.
    order_by = (primary_order, VehicleSnapshot.row_hash)

    return (
        select(
            VehicleSnapshot.marke.label("marke"),
            VehicleSnapshot.komercinis_pav.label("komercinis_pav"),
            VehicleSnapshot.gamybos_metai.label("gamybos_metai"),
            KategorijaKlase.code.label("kategorija_klase_code"),
            KategorijaKlase.description_en.label("kategorija_klase_description_en"),
            VehicleSnapshot.fuel_category.label("fuel_category"),
            VehicleSnapshot.rida.label("rida"),
            VehicleSnapshot.galia.label("galia"),
            Apskritis.code.label("apskritis_code"),
            Apskritis.description_en.label("apskritis_description_en"),
            DaeStatusas.code.label("dae_statusas_code"),
            # ADR-0028 — derived production-year inputs. The route layer
            # (``vehicles_query`` in ``routes.py``) computes
            # ``production_year_derived = snapshot_year -
            # vehicle_age_years`` inline from this column and surfaces
            # ``vehicle_age_years_source`` as a passthrough so the
            # frontend can render a "Source: derived from PIRM_REG_DATA"
            # tooltip on the production-year cell.
            VehicleSnapshot.vehicle_age_years.label("vehicle_age_years"),
            VehicleSnapshot.vehicle_age_years_source.label("vehicle_age_years_source"),
            # polish-fleet-database REQ-4: 3 additional direct columns
            # for the rebuilt 8-column row table (Origin / Body / Age).
            # ``vehicle_age_years`` is already projected above as the
            # input for the derived production-year computation; the
            # frontend cell consumes it directly without a separate
            # column.
            VehicleSnapshot.kilmes_salis.label("kilmes_salis"),
            VehicleSnapshot.keb_pavadinimas.label("keb_pavadinimas"),
        )
        .select_from(VehicleSnapshot)
        .outerjoin(Apskritis, VehicleSnapshot.apskritis_id == Apskritis.id)
        .outerjoin(DaeStatusas, VehicleSnapshot.dae_statusas_id == DaeStatusas.id)
        .outerjoin(
            KategorijaKlase,
            VehicleSnapshot.kategorija_klase_id == KategorijaKlase.id,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(where_clause)
        .order_by(*order_by)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


async def query_vehicles(
    session: AsyncSession,
    *,
    spec: FilterSpec,
    aggregations: Sequence[str],
    page: int,
    page_size: int,
    sort: str,
    snapshot_date: date | None,
) -> dict[str, Any]:
    """Run the filter + aggregations + paginated row query in one shot.

    Behaviour:

    1. Resolves the snapshot date via
       :func:`app.modules.vehicles.services.resolve_snapshot_date`. If
       ``snapshot_date`` is ``None`` and there are no successfully-imported
       snapshots, the function still returns a well-formed dict with
       ``total=0`` / ``items=[]`` — the route layer (T04) is responsible
       for translating the unpinned-empty-DB case to HTTP 404 (the
       byte-exact contract from ``/stats/*``).
    2. Builds the WHERE clause ONCE via
       :func:`app.modules.vehicles.filters.build_where_clause`. Every
       aggregation + the paginated row SELECT reuse the same predicate.
    3. Runs each aggregation listed in ``aggregations``, looking up the
       callable in :data:`AGGREGATION_REGISTRY`. Unknown names raise
       :class:`ValueError` so the route layer can translate to HTTP 422
       with the offending name in the body.
    4. Runs the row-page SELECT.
    5. Computes ``total_pages = ceil(total / page_size)`` (zero when
       ``total == 0``) and returns the response dict matching
       :class:`VehiclesQueryResponse`.

    Page-size cap (≤ 100) lives in the request envelope's Pydantic
    bound (T01) — the orchestrator trusts the caller; defensive
    re-validation here would duplicate the schema layer's contract.
    """

    resolved_snapshot = await resolve_snapshot_date(session, snapshot_date)
    if resolved_snapshot is None:
        # Route layer translates this to 404 ONLY when ``snapshot_date``
        # was unpinned (REQ-3). When pinned to a non-existent date, the
        # route returns 200 with empty data — this branch handles BOTH
        # cases by returning empty data; the route discriminates.
        return {
            "snapshot_date": None,
            "applied_filters": spec,
            "total": 0,
            "aggregations": {},
            "items": [],
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
        }

    where_clause = build_where_clause(spec)

    # --- Run the requested aggregations.
    aggregations_result: dict[str, Any] = {}
    for name in aggregations:
        try:
            fn = AGGREGATION_REGISTRY[name]
        except KeyError as exc:  # pragma: no cover — exercised at the route
            #                                          layer in T04
            msg = f"unknown aggregation: {name}"
            raise ValueError(msg) from exc
        aggregations_result[name] = await fn(session, where_clause, resolved_snapshot)

    # --- Total row count (always computed — backs both the top-level
    # ``total`` field and the ``total_pages`` math). When the caller
    # also requested ``total`` as an aggregation, this is a tiny
    # duplicate query — we keep it because the top-level ``total``
    # field is REQ-3-mandated and must be present even when ``total``
    # was NOT in the aggregations list.
    total_stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == resolved_snapshot)
        .where(where_clause)
    )
    total = int((await session.execute(total_stmt)).scalar_one() or 0)

    # --- Row page.
    rows_stmt = _build_row_page_query(
        where_clause, resolved_snapshot, sort, page, page_size
    )
    rows_result = await session.execute(rows_stmt)
    items = list(rows_result.all())

    total_pages = math.ceil(total / page_size) if total > 0 else 0

    return {
        "snapshot_date": resolved_snapshot,
        "applied_filters": spec,
        "total": total,
        "aggregations": aggregations_result,
        "items": items,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


__all__ = [
    "AGGREGATION_REGISTRY",
    "query_vehicles",
]

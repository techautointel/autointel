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

from typing import TYPE_CHECKING, Any

from sqlalchemy import case, desc, func, select

from app.modules.vehicles.models import (
    Apskritis,
    DaeStatusas,
    KategorijaKlase,
    ValdTipas,
    VehicleSnapshot,
    _LookupBase,
)

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.vehicles.services import FuelCategory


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


# ---------------------------------------------------------------------------
# T02 — by-category / by-fuel / by-owner-type helpers (REQ-2 / REQ-3 / REQ-4).
# ---------------------------------------------------------------------------
#
# All three follow the same SELECT ... GROUP BY shape:
#
#   SELECT lookup.code, lookup.description_en, COUNT(*)
#     FROM vehicle_snapshots
#     LEFT JOIN <lookup> ON vehicle_snapshots.<fk> = <lookup>.id
#    WHERE vehicle_snapshots.snapshot_date = :snapshot_date
#    GROUP BY lookup.code, lookup.description_en
#    ORDER BY COUNT(*) DESC
#
# The LEFT JOIN preserves rows whose FK is NULL (so the helper can
# collapse them into the ``"Unknown"`` bucket per REQ-2 / REQ-3 / REQ-4
# acceptance). Each helper post-processes the result rows in Python:
#
#   * Rows with a non-NULL ``code`` pass through verbatim.
#   * Rows with NULL ``code`` (i.e. NULL FK on ``vehicle_snapshots``)
#     aggregate into a single ``"Unknown"`` entry — only emitted when
#     ``count > 0`` (always true for a NULL row, since GROUP BY never
#     produces zero-count buckets).
#
# Round-trip count: 1 query per helper. The ``ORDER BY count DESC`` runs
# in Postgres so the round-trip returns rows in final order; tie-breakers
# between equal counts are unspecified by the spec — DB-engine-dependent.
#
# ``by-owner-type`` is the lone outlier: per REQ-4 acceptance the response
# items OMIT ``description_en``. The helper still SELECTs the raw rows
# from the join (cheap; same shape) but the route layer assembles the
# items from ``vald_tipas_code`` + ``count`` only.


async def stats_by_category(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``KATEGORIJA_KLASE`` counts for ``snapshot_date`` (REQ-2).

    Returns a list of dicts ``{"kategorija_klase_code": str,
    "kategorija_klase_description_en": str | None, "count": int}`` sorted
    by ``count`` desc. Rows with NULL ``kategorija_klase_id`` aggregate
    into a single ``{"kategorija_klase_code": "Unknown",
    "kategorija_klase_description_en": None, "count": N}`` entry — only
    included when N > 0 (the LEFT JOIN preserves NULL-FK rows so they
    bucket together under a single NULL ``code``).
    """

    return await _grouped_stats_with_lookup(
        session,
        snapshot_date,
        lookup_model=KategorijaKlase,
        fk_column=VehicleSnapshot.kategorija_klase_id,
        code_key="kategorija_klase_code",
        description_key="kategorija_klase_description_en",
    )


# fuel-category-derivation REQ-5 fixed bucket order — load-bearing: the
# response items list MUST be returned in this exact order with all 8
# items present, even when some buckets have zero rows in the snapshot.
# Mirrors the precedence ladder in
# :func:`app.modules.vehicles.services.compute_fuel_category` (T01) and
# the SQL CASE-WHEN ladder in alembic revision ``f4f825345ec7`` (T03)
# — chosen for visual stability of the chart (bars don't reshuffle
# between snapshots as bucket counts cross each other). The 8-string
# closed set is also enforced upstream by
# :data:`app.modules.vehicles.services.FuelCategory` (mypy ``Literal``).
_FUEL_CATEGORY_BUCKETS_ORDER: tuple[FuelCategory, ...] = (
    "no_engine",
    "electric",
    "hybrid",
    "diesel",
    "petrol",
    "petrol_gas",
    "ice_unspecified",
    "unknown",
)


async def stats_by_fuel(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``fuel_category`` counts for ``snapshot_date``
    (fuel-category-derivation REQ-5).

    Reshaped at fuel-category-derivation T06: the endpoint now groups by
    the 8-bucket derived ``fuel_category`` column populated by
    :func:`app.modules.vehicles.services.compute_fuel_category` (REQ-1)
    and backfilled in-place by the T03 migration (REQ-3) — NOT by the
    raw ``degalai_id`` lookup-FK. The lookup table itself is untouched
    (still queryable via direct SQL by analysts) but the dashboard hot
    path now reads the derived column directly — no JOIN to ``degalai``
    on this endpoint.

    Bucket order is FIXED — the items list is ALWAYS 8 entries long in
    the ``_FUEL_CATEGORY_BUCKETS_ORDER`` order, including zero-count
    buckets. This mirrors the stable-bucket pattern from
    :func:`stats_by_age` so the chart can render 8 stable slots
    regardless of the snapshot's distribution. Choosing fixed order
    over count-desc keeps visual stability across snapshots (the
    chart's bar positions don't reshuffle as buckets cross over each
    other in count).

    Single round-trip: one ``SELECT fuel_category, COUNT(*) ... GROUP
    BY fuel_category`` query against ``vehicle_snapshots``. No JOINs —
    the bucketing is purely over the materialized ``fuel_category``
    column. Each result row is mapped to a dict keyed by
    ``fuel_category`` / ``fuel_category_description_en`` (looked up
    from the frozen ``_FUEL_CATEGORY_DESCRIPTIONS`` map) / ``count``;
    missing buckets are post-padded with ``count=0``.

    Defensive: any NULL ``fuel_category`` value (theoretically
    impossible after T04's backfill since ``'unknown'`` is itself a
    bucket, not NULL) collapses into the ``'unknown'`` bucket so the
    response stays well-formed even if a future ingest skips writing
    the column.
    """

    # Avoid a hot-path circular import (services depends on stats's
    # neighbour module ``models``; importing _FUEL_CATEGORY_DESCRIPTIONS
    # at module top-level would risk pulling services into the import
    # graph). Local import keeps stats.py importable in any context.
    from app.modules.vehicles.services import _FUEL_CATEGORY_DESCRIPTIONS

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            VehicleSnapshot.fuel_category.label("fuel_category"),
            row_count_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(VehicleSnapshot.fuel_category)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(_FUEL_CATEGORY_BUCKETS_ORDER, 0)
    for row in result.all():
        # Defensive NULL collapse: a NULL ``fuel_category`` (post-T04
        # this should never happen — the ``'unknown'`` bucket is the
        # explicit catch-all) folds into ``'unknown'`` so the response
        # stays well-formed.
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


async def stats_by_owner_type(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``VALD_TIPAS`` counts for ``snapshot_date`` (REQ-4).

    Per REQ-4 acceptance, the response items OMIT ``description_en`` —
    only ``vald_tipas_code`` + ``count``. The helper itself returns dicts
    with ONLY those two keys (the route layer wraps them in
    :class:`app.modules.vehicles.schemas.OwnerTypeStatItem`, which also
    declares no ``description_en`` field).

    Same NULL-FK ``"Unknown"`` collapse rule as :func:`stats_by_category`.
    """

    rows = await _grouped_stats_with_lookup(
        session,
        snapshot_date,
        lookup_model=ValdTipas,
        fk_column=VehicleSnapshot.vald_tipas_id,
        code_key="vald_tipas_code",
        description_key="vald_tipas_description_en",
    )
    # Strip description_en from each item per REQ-4. Keeping the helper's
    # internal projection consistent (always selects description_en) is
    # cheaper than carving out a separate non-description SELECT path —
    # ``description_en`` is a single nullable VARCHAR column on a tiny
    # lookup table (~2 rows) that's already in the join.
    return [
        {"vald_tipas_code": row["vald_tipas_code"], "count": row["count"]} for row in rows
    ]


async def _grouped_stats_with_lookup(
    session: AsyncSession,
    snapshot_date: date,
    *,
    lookup_model: type[_LookupBase],
    fk_column: object,
    code_key: str,
    description_key: str,
) -> list[dict[str, Any]]:
    """Shared LEFT-JOIN ``GROUP BY`` for the three lookup-keyed dimensions.

    Used by :func:`stats_by_category` / :func:`stats_by_fuel` /
    :func:`stats_by_owner_type`. Returns a list of dicts keyed by
    ``code_key`` / ``description_key`` / ``"count"``, with NULL-FK rows
    collapsed into a single ``"Unknown"`` entry.

    The function is intentionally module-private (leading underscore):
    it's a thin generic over the three public helpers and is NOT part
    of the module's public API. Tests cover it transitively via the
    three public callers.
    """

    # Label as ``row_count`` (NOT ``count``) so the named-tuple attribute
    # access doesn't collide with the row's built-in ``.count()`` method —
    # mypy correctly flags ``row.count`` as the method, not the column.
    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            lookup_model.code.label("code"),
            lookup_model.description_en.label("description_en"),
            row_count_col,
        )
        .select_from(VehicleSnapshot)
        .outerjoin(lookup_model, fk_column == lookup_model.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(lookup_model.code, lookup_model.description_en)
        .order_by(desc(row_count_col))
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        # NULL ``code`` (i.e. the LEFT-JOIN-preserved NULL-FK rows) →
        # collapse into the ``"Unknown"`` bucket. The GROUP BY produces
        # at most one such row (NULL groups together in SQL), so we can
        # rewrite it in place without further aggregation.
        bucket_count = int(row.row_count or 0)
        if row.code is None:
            items.append(
                {
                    code_key: "Unknown",
                    description_key: None,
                    "count": bucket_count,
                }
            )
        else:
            items.append(
                {
                    code_key: row.code,
                    description_key: row.description_en,
                    "count": bucket_count,
                }
            )
    return items


# ---------------------------------------------------------------------------
# T03 — by-county / by-age helpers (REQ-5 / REQ-6).
# ---------------------------------------------------------------------------
#
# ``stats_by_county`` is a thin delegate over the shared
# ``_grouped_stats_with_lookup`` generic — same shape as T02's three
# lookup-keyed dimensions (LEFT JOIN through ``apskritis``, NULL-FK
# collapse into a single ``"Unknown"`` bucket, ORDER BY count desc).
#
# ``stats_by_age`` is the lone outlier in the stats module — there is no
# lookup table for age buckets; the bucket label is computed in SQL via
# a ``CASE WHEN`` over the materialized ``vehicle_age_years`` column. The
# helper:
#
#   1. Projects each row to its bucket label via ``case((cond, "<3 yrs"),
#      ...)`` with the spec's REQ-6 boundaries (inclusive ranges).
#   2. GROUP BYs the projected label and counts rows per bucket.
#   3. Re-shapes the result into a STABLE 7-element list in the spec's
#      fixed order — INCLUDING zero-count buckets per REQ-6 acceptance.
#
# Round-trip count: 1 query each (matches the per-endpoint <1s p95 target
# at 2.4M rows).


# REQ-6 fixed bucket order — load-bearing: the response items list MUST
# be returned in this exact order with all 7 items present, even when
# some buckets have zero rows in the snapshot.
_AGE_BUCKETS_ORDER: tuple[str, ...] = (
    "<3 yrs",
    "3-5",
    "6-10",
    "11-15",
    "16-20",
    ">20",
    "unknown",
)


async def stats_by_county(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``APSKRITIS`` counts for ``snapshot_date`` (REQ-5).

    Returns a list of dicts ``{"apskritis_code": str,
    "apskritis_description_en": str | None, "count": int}`` sorted by
    ``count`` desc. Rows with NULL ``apskritis_id`` aggregate into a
    single ``{"apskritis_code": "Unknown", "apskritis_description_en":
    None, "count": N}`` entry — only included when N > 0.

    Counties present in the ``apskritis`` lookup table but with zero
    rows in this snapshot are OMITTED from the response (the LEFT JOIN
    is rooted at ``vehicle_snapshots``, so empty counties never produce
    a row in the GROUP BY result).
    """

    return await _grouped_stats_with_lookup(
        session,
        snapshot_date,
        lookup_model=Apskritis,
        fk_column=VehicleSnapshot.apskritis_id,
        code_key="apskritis_code",
        description_key="apskritis_description_en",
    )


async def stats_by_age(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-age-bucket counts for ``snapshot_date`` (REQ-6).

    Bucket boundaries (per REQ-6 acceptance):

    * ``"<3 yrs"`` — ``vehicle_age_years < 3``
    * ``"3-5"``   — ``3 <= vehicle_age_years <= 5``
    * ``"6-10"``  — ``6 <= vehicle_age_years <= 10``
    * ``"11-15"`` — ``11 <= vehicle_age_years <= 15``
    * ``"16-20"`` — ``16 <= vehicle_age_years <= 20``
    * ``">20"``   — ``vehicle_age_years > 20``
    * ``"unknown"`` — ``vehicle_age_years IS NULL``

    Returns a list of dicts ``{"age_bucket": str, "count": int}`` in the
    FIXED order ``_AGE_BUCKETS_ORDER`` — ALWAYS 7 entries, INCLUDING
    zero-count buckets (the client renders a stable 7-bar chart). The
    SQL ``GROUP BY`` only emits rows for buckets that actually contain
    data; the helper post-fills the missing buckets with ``count=0``.

    Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
    bucket_label`` query against ``vehicle_snapshots``.
    """

    # Project each row to its bucket label via a single CASE expression.
    # NULL ``vehicle_age_years`` falls into the ``else_="unknown"`` arm
    # because no WHEN matches NULL (SQL three-valued logic: NULL < 3 is
    # NULL, never True).
    bucket_expr = case(
        (VehicleSnapshot.vehicle_age_years < 3, "<3 yrs"),
        (VehicleSnapshot.vehicle_age_years <= 5, "3-5"),
        (VehicleSnapshot.vehicle_age_years <= 10, "6-10"),
        (VehicleSnapshot.vehicle_age_years <= 15, "11-15"),
        (VehicleSnapshot.vehicle_age_years <= 20, "16-20"),
        (VehicleSnapshot.vehicle_age_years > 20, ">20"),
        else_="unknown",
    ).label("age_bucket")

    row_count_col = func.count().label("row_count")
    stmt = (
        select(bucket_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(_AGE_BUCKETS_ORDER, 0)
    for row in result.all():
        # Defensive: only populate keys that match the spec's fixed labels.
        # If the CASE expression ever drifts out of sync with
        # ``_AGE_BUCKETS_ORDER`` we'd silently lose rows; surface that as
        # a KeyError-style mismatch by ignoring (NOT discarding) the
        # unknown label here.
        if row.age_bucket in counts:
            counts[row.age_bucket] = int(row.row_count or 0)

    # Re-shape into the stable list-of-dicts in the FIXED order. Zero-count
    # buckets are INCLUDED per REQ-6 acceptance.
    return [{"age_bucket": label, "count": counts[label]} for label in _AGE_BUCKETS_ORDER]


__all__ = [
    "stats_by_age",
    "stats_by_category",
    "stats_by_county",
    "stats_by_fuel",
    "stats_by_owner_type",
    "stats_total",
]

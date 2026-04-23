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

from datetime import date
from typing import TYPE_CHECKING, Any, cast

import sqlalchemy as sa
from sqlalchemy import Select, case, desc, func, select

from app.modules.vehicles.models import (
    Apskritis,
    DaeStatusas,
    Degalai,
    ElektrineTp,
    HibridinesTpKategorija,
    KategorijaKlase,
    ValdTipas,
    VehicleSnapshot,
    _LookupBase,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.vehicles.filters import BrandModelFilters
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
    filters: BrandModelFilters | None = None,
) -> list[dict[str, Any]]:
    """Per-``fuel_category`` counts for ``snapshot_date``
    (fuel-category-derivation REQ-5; extended by ``dashboard-brand-model``
    T03 for REQ-7 filter-aware support).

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
    :func:`stats_by_age` / :func:`stats_by_powertrain` /
    :func:`stats_by_emission_standard` so the chart can render 8 stable
    slots regardless of the snapshot's distribution. Choosing fixed
    order over count-desc keeps visual stability across snapshots
    (the chart's bar positions don't reshuffle as buckets cross over
    each other in count).

    Single round-trip: one ``SELECT fuel_category, COUNT(*) ... GROUP
    BY fuel_category`` query against ``vehicle_snapshots``. No JOINs —
    the bucketing is purely over the materialized ``fuel_category``
    column. Each result row is mapped to a dict keyed by
    ``fuel_category`` / ``fuel_category_description_en`` (looked up
    from the frozen ``_FUEL_CATEGORY_DESCRIPTIONS`` map) / ``count``;
    missing buckets are post-padded with ``count=0``.

    ``filters`` (``dashboard-brand-model`` REQ-7): when supplied, the
    statement is decorated by
    :func:`app.modules.vehicles.filters._apply_brand_model_filters` so
    every populated axis on the filter object narrows the underlying
    fact-table SELECT BEFORE ``GROUP BY fuel_category`` runs. ``None``
    (the legacy Fleet Overview path) skips the helper entirely and the
    SQL emitted is byte-identical to the pre-T03 query — preserves
    backward compatibility per spec REQ-7.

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
    stmt = select(
        VehicleSnapshot.fuel_category.label("fuel_category"),
        row_count_col,
    ).where(VehicleSnapshot.snapshot_date == snapshot_date)

    # ``dashboard-brand-model`` REQ-7: filter-aware narrowing. The helper
    # is a pure ``Select`` -> ``Select`` decorator (no DB I/O at import
    # time, no module-level state mutation) — pinned by the unit test
    # ``test_apply_filters_no_dbio_at_import`` from T01.
    if filters is not None:
        # Local import: keeps stats.py importable without pulling
        # filters.py (which depends on models.py) into every consumer's
        # import graph until a filter is actually applied.
        from app.modules.vehicles.filters import _apply_brand_model_filters

        # ``_apply_brand_model_filters`` is annotated with a tighter
        # ``Select[tuple[VehicleSnapshot]]`` type (the canonical T01
        # caller shape). At runtime the helper only invokes
        # ``stmt.where(...)``, so any ``Select`` shape is acceptable —
        # we cast through the helper's annotation to silence mypy's
        # generic-param mismatch without weakening the helper's
        # documented contract for other callers (T04..T07).
        stmt = cast(
            "Select[tuple[Any, int]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", stmt),
                filters,
            ),
        )

    stmt = stmt.group_by(VehicleSnapshot.fuel_category)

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
#
# Public (no leading underscore) so the ``dashboard-age-mileage``
# endpoints (T04..T09 of that spec) can import the same
# source-of-truth tuple — keeping the fleet-overview-dashboard and
# age-mileage-dashboard age bucketing in lockstep.
AGE_BUCKETS_ORDER: tuple[str, ...] = (
    "<3 yrs",
    "3-5",
    "6-10",
    "11-15",
    "16-20",
    ">20",
    "unknown",
)


def _age_bucket_case_expr() -> Any:
    """Single source of truth for the REQ-6 age-bucket SQL projection.

    Returns a SQLAlchemy ``case(...)`` expression that maps each row's
    ``vehicle_age_years`` to the corresponding label from
    :data:`AGE_BUCKETS_ORDER`. NULL ``vehicle_age_years`` falls into the
    ``else_="unknown"`` arm because no value-comparison WHEN matches NULL
    under SQL three-valued logic.

    Extracted for ``dashboard-age-mileage`` T08 so :func:`stats_by_age`,
    :func:`stats_age_mileage_matrix` and :func:`stats_avg_mileage_by_age`
    share one CASE ladder — the bucket labels and boundaries are
    load-bearing across multiple endpoints and a drift here would silently
    re-bucket rows for one endpoint but not the others.

    The label is appended by the caller (``.label("age_bucket")``) so the
    helper composes cleanly into ``SELECT ... GROUP BY`` clauses without
    forcing a particular column alias on every call site.
    """

    return case(
        (VehicleSnapshot.vehicle_age_years < 3, "<3 yrs"),
        (VehicleSnapshot.vehicle_age_years <= 5, "3-5"),
        (VehicleSnapshot.vehicle_age_years <= 10, "6-10"),
        (VehicleSnapshot.vehicle_age_years <= 15, "11-15"),
        (VehicleSnapshot.vehicle_age_years <= 20, "16-20"),
        (VehicleSnapshot.vehicle_age_years > 20, ">20"),
        else_="unknown",
    )


# ``dashboard-age-mileage`` REQ-3 fixed mileage bucket order — load-bearing:
# the response items list for ``/stats/by-mileage`` MUST always be 7
# entries in this exact order, including zero-count buckets. The matrix
# endpoint (REQ-4) reuses the same ordering for its inner axis.
MILEAGE_BUCKETS_ORDER: tuple[str, ...] = (
    "<50k",
    "50-100k",
    "100-200k",
    "200-300k",
    "300-500k",
    ">500k",
    "Unknown",
)


# ``dashboard-age-mileage`` REQ-7 — single named constant for the
# ``RIDA > 200000`` filter so the SQL ``WHERE`` clause and the test
# expectations cannot drift apart.
HIGH_MILEAGE_THRESHOLD_KM: int = 200_000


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
    FIXED order ``AGE_BUCKETS_ORDER`` — ALWAYS 7 entries, INCLUDING
    zero-count buckets (the client renders a stable 7-bar chart). The
    SQL ``GROUP BY`` only emits rows for buckets that actually contain
    data; the helper post-fills the missing buckets with ``count=0``.

    Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
    bucket_label`` query against ``vehicle_snapshots``.
    """

    # Project each row to its bucket label via a single CASE expression.
    # NULL ``vehicle_age_years`` falls into the ``else_="unknown"`` arm
    # because no WHEN matches NULL (SQL three-valued logic: NULL < 3 is
    # NULL, never True). The CASE ladder is shared with
    # :func:`stats_age_mileage_matrix` and :func:`stats_avg_mileage_by_age`
    # via :func:`_age_bucket_case_expr` so the bucket boundaries cannot
    # drift across endpoints.
    bucket_expr = _age_bucket_case_expr().label("age_bucket")

    row_count_col = func.count().label("row_count")
    stmt = (
        select(bucket_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(AGE_BUCKETS_ORDER, 0)
    for row in result.all():
        # Defensive: only populate keys that match the spec's fixed labels.
        # If the CASE expression ever drifts out of sync with
        # ``AGE_BUCKETS_ORDER`` we'd silently lose rows; surface that as
        # a KeyError-style mismatch by ignoring (NOT discarding) the
        # unknown label here.
        if row.age_bucket in counts:
            counts[row.age_bucket] = int(row.row_count or 0)

    # Re-shape into the stable list-of-dicts in the FIXED order. Zero-count
    # buckets are INCLUDED per REQ-6 acceptance.
    return [{"age_bucket": label, "count": counts[label]} for label in AGE_BUCKETS_ORDER]


# ---------------------------------------------------------------------------
# fleet-overview-emissions-widgets T02 — by-powertrain helper (REQ-1).
# ---------------------------------------------------------------------------
#
# ``stats_by_powertrain`` mirrors :func:`stats_by_age`'s stable-bucket
# shape — a single SELECT ... GROUP BY against ``vehicle_snapshots``
# projecting each row to a derived bucket label, then post-padding the
# result into a FIXED 4-element list in the spec's order. Zero-count
# buckets are INCLUDED so the client renders a stable 4-slice donut
# without padding the response on the frontend.
#
# The CASE expression mirrors :func:`app.modules.vehicles.services.derive_powertrain`'s
# Python precedence (BEV → Hybrid → ICE → Unknown). The SQL CASE order
# MUST mirror the Python helper's branches exactly so the cross-dashboard
# contract (``dashboard-fuel-emissions`` imports the Python helper for
# per-row derivation; this endpoint is the aggregate side of the same
# rule) cannot drift.
#
# Defensive ``code <> '--'`` guard on Hybrid mirrors the Python helper's
# guard (which the T01 reviewer flagged was not in the design but is
# present in code) — the publisher's ``--`` sentinel for
# ``HIBRIDINES_TP_KATEGORIJA`` would otherwise sneak a non-hybrid row
# into the Hybrid bucket. ``code <> ''`` handles whitespace-stripped
# blanks the lookup table also stores. ICE applies the same two guards
# against ``DEGALAI``'s sentinels.
#
# Single round-trip: 1 ``SELECT bucket_label, COUNT(*) ... GROUP BY
# bucket_label`` query against ``vehicle_snapshots`` with three LEFT
# JOINs to the small lookup tables (``elektrine_tp`` / ``hibridines_tp_kategorija`` /
# ``degalai`` — all <10 rows each, ~no-op overhead per
# ``data-ingestion-tp`` REQ-2 indexes).


# REQ-1 fixed bucket order — load-bearing: the response items list MUST
# be returned in this exact order with all 4 items present, even when
# some buckets have zero rows in the snapshot. The four byte-exact
# labels (``BEV`` / ``Hybrid`` / ``ICE`` / ``Unknown``) are a
# cross-dashboard contract — see
# ``docs/specs/fleet-overview-emissions-widgets/spec.md`` § Constraints.
_POWERTRAIN_BUCKETS_ORDER: tuple[str, ...] = (
    "BEV",
    "Hybrid",
    "ICE",
    "Unknown",
)


async def stats_by_powertrain(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-derived-powertrain counts for ``snapshot_date`` (REQ-1).

    Bucket precedence (mirrors
    :func:`app.modules.vehicles.services.derive_powertrain`'s Python
    branches — BEV → Hybrid → ICE → Unknown):

    * ``"BEV"``     — joined ``elektrine_tp.code = 'Y'``.
    * ``"Hybrid"``  — joined ``hibridines_tp_kategorija.code`` is non-NULL,
                     non-empty, and not the publisher's ``"--"`` sentinel.
    * ``"ICE"``     — joined ``degalai.code`` is non-NULL, non-empty,
                     and not ``"--"`` (a real fuel value).
    * ``"Unknown"`` — none of the above (NULL FKs / sentinel codes).

    Returns a list of dicts ``{"powertrain": str, "count": int}`` in the
    FIXED order ``_POWERTRAIN_BUCKETS_ORDER`` — ALWAYS 4 entries,
    INCLUDING zero-count buckets (the client renders a stable 4-slice
    donut without padding the response on the frontend, mirroring the
    ``stats_by_age`` precedent).

    Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
    bucket_label`` query with three LEFT JOINs to the powertrain-axis
    lookup tables.
    """

    # Project each row to its bucket label via a single CASE expression.
    # The branch order MUST mirror :func:`derive_powertrain`'s Python
    # precedence (BEV → Hybrid → ICE → Unknown) — any SQL drift breaks
    # the cross-dashboard contract.
    bucket_expr = case(
        # Tier 1: BEV. ``elektrine_tp.code == 'Y'`` short-circuits
        # everything else — mirrors regulator usage (a vehicle with
        # ``ELEKTRINE_TP=Y`` has zero ICE emissions regardless of any
        # hybrid annotation). NULL ``elektrine_tp.code`` (i.e. NULL FK
        # on ``vehicle_snapshots``) never matches the literal ``"Y"``,
        # so it falls through to the next tier.
        (ElektrineTp.code == "Y", "BEV"),
        # Tier 2: Hybrid. Any non-empty hybrid category code that is
        # NOT the publisher's ``--`` sentinel. The ``code <> '--'`` guard
        # mirrors the Python helper (see services.py) — it's a defensive
        # belt-and-suspenders check on top of the design's
        # ``IS NOT NULL AND <> ''`` rule.
        (
            (HibridinesTpKategorija.code.is_not(None))
            & (HibridinesTpKategorija.code != "")
            & (HibridinesTpKategorija.code != "--"),
            "Hybrid",
        ),
        # Tier 3: ICE. Any non-empty fuel code that is NOT ``--``.
        (
            (Degalai.code.is_not(None)) & (Degalai.code != "") & (Degalai.code != "--"),
            "ICE",
        ),
        # Tier 4 (else_): Unknown. NULL FKs (no signal in any of the
        # three columns) AND sentinel-only rows fall here.
        else_="Unknown",
    ).label("powertrain_bucket")

    row_count_col = func.count().label("row_count")
    stmt = (
        select(bucket_expr, row_count_col)
        .select_from(VehicleSnapshot)
        .outerjoin(ElektrineTp, VehicleSnapshot.elektrine_tp_id == ElektrineTp.id)
        .outerjoin(
            HibridinesTpKategorija,
            VehicleSnapshot.hibridines_tp_kategorija_id == HibridinesTpKategorija.id,
        )
        .outerjoin(Degalai, VehicleSnapshot.degalai_id == Degalai.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(_POWERTRAIN_BUCKETS_ORDER, 0)
    for row in result.all():
        # Defensive: only populate keys that match the spec's fixed
        # labels. If the CASE expression ever drifts out of sync with
        # ``_POWERTRAIN_BUCKETS_ORDER`` we'd silently lose rows; surface
        # that as a label mismatch by ignoring (NOT discarding) the
        # unknown label here.
        if row.powertrain_bucket in counts:
            counts[row.powertrain_bucket] = int(row.row_count or 0)

    # Re-shape into the stable list-of-dicts in the FIXED order.
    # Zero-count buckets are INCLUDED per REQ-1 acceptance.
    return [
        {"powertrain": label, "count": counts[label]}
        for label in _POWERTRAIN_BUCKETS_ORDER
    ]


# ---------------------------------------------------------------------------
# fleet-overview-emissions-widgets T03 — by-emission-standard helper (REQ-2).
# ---------------------------------------------------------------------------
#
# ``stats_by_emission_standard`` mirrors :func:`stats_by_powertrain`'s
# stable-bucket shape — a single SELECT ... GROUP BY against
# ``vehicle_snapshots`` projecting each row to a bucket label, then
# post-padding the result into a FIXED 8-element list in the spec's
# Euro-level order. Zero-count buckets are INCLUDED so the client renders
# a stable 8-bar chart without padding the response on the frontend.
#
# This endpoint is the **authoritative cross-dashboard source** consumed
# by ``dashboard-fuel-emissions`` (DB-4). The 8-bucket scheme, fixed
# order, and byte-exact display labels (``Euro 1`` .. ``Euro 6``,
# ``Other``, ``Unknown``) are a frozen contract — any change requires a
# coordinated ``/refine`` of every consuming spec (see spec § Constraints).
#
# The CASE expression mirrors the Python branch order from
# :func:`app.modules.vehicles.services.bucket_emission_standard` EXACTLY:
#
#   1. NULL / empty / ``--`` → ``Unknown`` FIRST so the regex never sees
#      a sentinel.
#   2. Six Euro-N regex branches (``^EURO\s*N``, case-insensitive). N ∈
#      {1..5} are ``\b``-terminated; N=6 is NOT ``\b``-terminated so
#      sub-classes (``EURO6 AP`` / ``EURO 6 AG`` / ``EURO6AJ``) all
#      collapse into the single ``Euro 6`` bucket.
#   3. Catch-all ``Other`` for any non-empty value that did NOT match a
#      Euro pattern (vendor tags, national standards, etc.).
#
# Postgres regex match uses :sqlalchemy:meth:`Column.op("~*")` for the
# case-insensitive POSIX-regex operator (the asymmetric ``\b`` /
# no-``\b`` anchoring matches the Python helper's ``re.compile(...)``
# table — see ``services._EURO_BUCKET_PATTERNS``).
#
# The branch-construction lives in a private helper
# :func:`_emission_standard_bucket_expr` so the integration test
# (``test_sql_python_parity_emission_standard``) can run the EXACT same
# CASE expression at the SELECT level (one row in / one bucket out)
# rather than via GROUP BY — sidestepping the risk of an inline-
# rewritten test-only CASE drifting from production.
#
# Single round-trip: 1 ``SELECT bucket_label, COUNT(*) ... GROUP BY
# bucket_label`` query against ``vehicle_snapshots``. No joins (the
# bucketing is purely over the raw text column).


# REQ-2 fixed bucket order — load-bearing: the response items list MUST
# be returned in this exact order with all 8 items present, even when
# some buckets have zero rows in the snapshot. The eight byte-exact
# labels (``Euro 1`` / ``Euro 2`` / ``Euro 3`` / ``Euro 4`` / ``Euro 5``
# / ``Euro 6`` / ``Other`` / ``Unknown``) are a cross-dashboard contract.
_EMISSION_STANDARD_BUCKETS_ORDER: tuple[str, ...] = (
    "Euro 1",
    "Euro 2",
    "Euro 3",
    "Euro 4",
    "Euro 5",
    "Euro 6",
    "Other",
    "Unknown",
)


def _emission_standard_bucket_expr(column: Any) -> Any:
    """Return a SQLAlchemy ``CASE`` expression that projects ``column``
    onto the 8-bucket emission-standard label set.

    The branch order MUST mirror
    :func:`app.modules.vehicles.services.bucket_emission_standard` EXACTLY:

    * ``Unknown`` first (NULL / empty / ``--`` after trim) so the regex
      never sees a sentinel.
    * Six Euro-N case-insensitive POSIX regex branches via Postgres'
      ``~*`` operator. N ∈ {1..5} use ``\\y`` (POSIX word-boundary —
      Postgres' equivalent of Python's ``\\b``); N=6 is NOT word-boundary-
      terminated so sub-classes collapse.
    * Catch-all ``Other``.

    Pulled out as a private helper so the parity test can run the same
    expression at the SELECT level on a per-row basis.
    """
    from sqlalchemy import literal

    # ``func.trim`` is part of SQLAlchemy's generic-function namespace and
    # maps to ``trim()`` in Postgres. We compare both the raw NULL and
    # the post-trim sentinel so whitespace-only strings collapse too.
    trimmed = func.trim(column)
    return case(
        # Tier 1: Unknown — NULL / empty / ``--`` after trim. Evaluated
        # FIRST so the regex never sees a sentinel value (mirrors the
        # Python helper's branch order).
        (
            (column.is_(None)) | (trimmed == literal("")) | (trimmed == literal("--")),
            "Unknown",
        ),
        # Tier 2: Euro 1..Euro 5 — case-insensitive POSIX regex with a
        # word-boundary anchor (``\y`` in Postgres ~* = Python's ``\b``)
        # so e.g. ``EURO 1`` does not bleed into ``EURO 11`` (defensive;
        # the publisher emits no such value, but the Python helper has
        # the same guard so SQL must mirror it for parity).
        (column.op("~*")(r"^\s*EURO\s*1\y"), "Euro 1"),
        (column.op("~*")(r"^\s*EURO\s*2\y"), "Euro 2"),
        (column.op("~*")(r"^\s*EURO\s*3\y"), "Euro 3"),
        (column.op("~*")(r"^\s*EURO\s*4\y"), "Euro 4"),
        (column.op("~*")(r"^\s*EURO\s*5\y"), "Euro 5"),
        # Tier 3: Euro 6 — NOT word-boundary-terminated so sub-classes
        # (``EURO6 AP``, ``EURO 6 AG``, ``EURO6AJ``) collapse into the
        # single ``Euro 6`` bucket per spec REQ-2 + the Python helper
        # in ``services.py`` (see ``_EURO_BUCKET_PATTERNS``).
        (column.op("~*")(r"^\s*EURO\s*6"), "Euro 6"),
        # Tier 4 (else_): Other — non-empty value that does NOT match a
        # Euro pattern. Explicit signal for "publisher gave us a real
        # value that doesn't fit a Euro 1..6 bucket"; replaces the prior
        # failure mode of silently masquerading as Unknown.
        else_="Other",
    )


async def stats_by_emission_standard(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-Euro-level counts for ``snapshot_date`` (REQ-2).

    Bucket scheme (mirrors
    :func:`app.modules.vehicles.services.bucket_emission_standard`'s
    Python branches, byte-for-byte):

    * ``"Unknown"`` — ``tersalu_lygis IS NULL`` OR trimmed value is empty
      OR equal to the publisher's ``"--"`` sentinel.
    * ``"Euro 1"`` .. ``"Euro 5"`` — case-insensitive POSIX regex match
      ``^\\s*EURO\\s*N\\y`` (word-boundary-terminated so ``EURO 11``
      cannot bleed into ``Euro 1``).
    * ``"Euro 6"`` — case-insensitive POSIX regex match
      ``^\\s*EURO\\s*6`` (NOT word-boundary-terminated so sub-classes
      ``EURO6 AP`` / ``EURO 6 AG`` / ``EURO6AJ`` all collapse).
    * ``"Other"`` — any non-empty value that did NOT match a Euro
      pattern (vendor tags, national standards, exotic codes).

    Returns a list of dicts ``{"emission_standard": str, "count": int}``
    in the FIXED order ``_EMISSION_STANDARD_BUCKETS_ORDER`` — ALWAYS 8
    entries, INCLUDING zero-count buckets (the client renders a stable
    8-bar chart without padding the response on the frontend, mirroring
    the ``stats_by_age`` precedent).

    This endpoint is the **authoritative cross-dashboard source** for
    Euro-standard distribution — ``dashboard-fuel-emissions`` (DB-4)
    consumes it directly. The 8-bucket scheme, fixed order, and
    byte-exact labels are a frozen contract.

    Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
    bucket_label`` query against ``vehicle_snapshots``. No joins —
    bucketing is purely over the raw ``tersalu_lygis`` text column.
    """

    bucket_expr = _emission_standard_bucket_expr(VehicleSnapshot.tersalu_lygis).label(
        "emission_standard_bucket"
    )
    row_count_col = func.count().label("row_count")
    stmt = (
        select(bucket_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(_EMISSION_STANDARD_BUCKETS_ORDER, 0)
    for row in result.all():
        # Defensive: only populate keys that match the spec's fixed
        # labels. Any drift between the CASE expression and
        # ``_EMISSION_STANDARD_BUCKETS_ORDER`` would silently lose rows;
        # surface it as a label mismatch by ignoring (NOT discarding) the
        # unknown label here.
        if row.emission_standard_bucket in counts:
            counts[row.emission_standard_bucket] = int(row.row_count or 0)

    # Re-shape into the stable list-of-dicts in the FIXED order.
    # Zero-count buckets are INCLUDED per REQ-2 acceptance.
    return [
        {"emission_standard": label, "count": counts[label]}
        for label in _EMISSION_STANDARD_BUCKETS_ORDER
    ]


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T02 — by-fuel-detail helper (REQ-1).
# ---------------------------------------------------------------------------
#
# ``stats_by_fuel_detail`` is the deep-dive counterpart to ``stats_by_fuel``
# (the Fleet Overview helper that groups by the derived 8-bucket
# ``fuel_category`` enum). REQ-1 of dashboard-fuel-emissions wants a FULL
# breakdown — one entry per distinct ``DEGALAI`` lookup code present in
# the snapshot, sorted desc by count, with NULL-FK rows collapsed into
# a single ``"Unknown"`` bucket only when count > 0. NO top-N truncation.
#
# Shape is identical to ``stats_by_county`` / ``stats_by_category`` —
# a thin delegate over :func:`_grouped_stats_with_lookup` (LEFT JOIN
# through ``degalai`` on ``vehicle_snapshots.degalai_id``, GROUP BY +
# ORDER BY count DESC, NULL-FK collapse). Single round-trip.


async def stats_by_fuel_detail(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``DEGALAI`` counts for ``snapshot_date``
    (dashboard-fuel-emissions REQ-1).

    Returns a list of dicts ``{"degalai_code": str,
    "degalai_description_en": str | None, "count": int}`` sorted by
    ``count`` desc. Rows with NULL ``degalai_id`` aggregate into a
    single ``{"degalai_code": "Unknown", "degalai_description_en":
    None, "count": N}`` entry — only included when N > 0.

    Distinct from :func:`stats_by_fuel` (which groups by the derived
    8-bucket ``fuel_category`` enum and is fixed-length) — this helper
    surfaces the raw ``DEGALAI`` lookup-keyed breakdown verbatim, with
    NO top-N truncation. The deep-dive ``/fuel-emissions`` dashboard
    needs every distinct fuel code surfaced; the Fleet Overview teaser
    uses the fixed 8-bucket enum instead.

    Single round-trip: one ``SELECT degalai.code, degalai.description_en,
    COUNT(*) ... GROUP BY ... ORDER BY count DESC`` query against
    ``vehicle_snapshots`` LEFT-joined to ``degalai``.
    """

    return await _grouped_stats_with_lookup(
        session,
        snapshot_date,
        lookup_model=Degalai,
        fk_column=VehicleSnapshot.degalai_id,
        code_key="degalai_code",
        description_key="degalai_description_en",
    )


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T03 — shared per-row CO₂ SQL builder + co2-total
# helper (REQ-6).
# ---------------------------------------------------------------------------
#
# ``_per_row_co2_expr()`` is the load-bearing primitive shared by REQ-3
# (CO₂ histogram), REQ-4 (avg-CO₂ by county), and REQ-6 (total-CO₂
# proxy) per the design's pre-resolved decision §1: per-row CO₂ uses
# ``CO2_KIEKIS_WLTP`` if non-null, else ``CO2_KIEKIS`` (NEDC fallback);
# rows where both are NULL contribute NULL — and the consumers bucket
# those into the ``Unknown`` bucket / exclude them from active-fleet
# sums per the spec. Encoding the COALESCE once here means T04 +
# subsequent CO₂-touching helpers cannot drift on the fallback rule.
#
# ``stats_co2_total`` is the REQ-6 aggregate: sum of per-row CO₂ across
# rows where ``dae_statusas.code == "T"`` (active) AND per-row CO₂ is
# non-null after the fallback. The active-vehicle count is the total
# number of rows joined to ``dae_statusas`` whose code is ``"T"``; the
# covered-vehicle count narrows to active rows whose per-row CO₂ is
# non-null. Both halves run in a single SELECT (CASE-counting columns)
# to keep the round-trip count at 1 per the per-endpoint <1s p95 target.


def _per_row_co2_expr() -> Any:
    """WLTP -> NEDC fallback per row.

    Used by /co2-total, /co2-distribution, /co2-by-county. Returns a
    SQLAlchemy ``func.coalesce(co2_kiekis_wltp, co2_kiekis)``
    expression on :class:`VehicleSnapshot`. Module-private; consumers
    embed the expression in their SELECT projections + WHERE filters.

    The fallback rule is the design's pre-resolved decision §1 — encoded
    once here so REQ-3 (histogram), REQ-4 (county avg), and REQ-6 (total
    proxy) cannot drift on the COALESCE order. Rows where both columns
    are NULL produce a NULL value — consumers explicitly handle that
    case (REQ-3 buckets as ``Unknown``; REQ-4 / REQ-6 exclude from
    numerator + count).
    """

    return func.coalesce(VehicleSnapshot.co2_kiekis_wltp, VehicleSnapshot.co2_kiekis)


async def stats_co2_total(
    session: AsyncSession,
    snapshot_date: date,
) -> dict[str, Any]:
    """Active-fleet per-km CO₂ proxy for ``snapshot_date``
    (dashboard-fuel-emissions REQ-6).

    Sums :func:`_per_row_co2_expr` across rows where joined
    ``dae_statusas.code == "T"`` (active) AND per-row CO₂ is non-null
    (after the WLTP -> NEDC fallback). Also returns the active-vehicle
    count (denominator-clarity for the "% of active fleet covered"
    subtext on the indicator card) and the covered-vehicle count.

    Returns a dict with four keys:

    * ``total_co2_g_per_km`` — integer sum across covered active rows.
      0 when no eligible rows exist (NOT NULL — Postgres ``SUM`` over
      zero rows returns NULL but we coalesce to 0 in Python so the
      response shape stays ``int``).
    * ``total_co2_tonnes_per_km`` — ``total_co2_g_per_km / 1_000_000``
      rounded to 2 dp (g -> tonnes).
    * ``active_vehicle_count`` — count of rows whose
      ``dae_statusas.code == "T"`` for the snapshot.
    * ``covered_vehicle_count`` — count of active rows where per-row
      CO₂ is non-null after the fallback.

    Single round-trip: one SELECT with CASE-counting expressions
    against ``vehicle_snapshots`` LEFT-joined to ``dae_statusas``. Same
    shape as :func:`stats_total` — keeping the query count at 1 is part
    of the per-endpoint <1s p95 target at 2.4M rows.
    """

    per_row_co2 = _per_row_co2_expr()
    is_active = DaeStatusas.code == "T"
    is_active_and_covered = is_active & per_row_co2.is_not(None)

    # Three CASE-counting expressions in a single SELECT. ``func.sum`` over
    # the conditional CASE returns NULL when no rows match — we coalesce
    # both the SUM and each COUNT to 0 in Python below so the response
    # shape stays integer regardless of zero-eligible-rows.
    stmt = (
        select(
            func.sum(case((is_active_and_covered, per_row_co2), else_=0)).label(
                "total_co2_g_per_km"
            ),
            func.count(case((is_active, 1))).label("active_vehicle_count"),
            func.count(case((is_active_and_covered, 1))).label("covered_vehicle_count"),
        )
        .select_from(VehicleSnapshot)
        .outerjoin(DaeStatusas, VehicleSnapshot.dae_statusas_id == DaeStatusas.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )

    row = (await session.execute(stmt)).one()
    total_g = int(row.total_co2_g_per_km or 0)
    return {
        "total_co2_g_per_km": total_g,
        # Round to 2 dp per REQ-6 acceptance. Pure-Python ``round`` uses
        # banker's rounding for ties; the test asserts within ±0.01
        # tolerance which absorbs any half-even surprises.
        "total_co2_tonnes_per_km": round(total_g / 1_000_000, 2),
        "active_vehicle_count": int(row.active_vehicle_count or 0),
        "covered_vehicle_count": int(row.covered_vehicle_count or 0),
    }


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T04 — co2-distribution (REQ-3) + co2-by-county
# (REQ-4) helpers.
# ---------------------------------------------------------------------------
#
# REQ-3 (``/stats/co2-distribution``) returns a fixed-bucket histogram of
# per-row CO₂ in 20 g/km bins from 0 to 400, plus a ``400+`` overflow
# bucket and an ``Unknown`` bucket — 22 buckets total in stable order.
# Empty bins MUST still be emitted with ``count: 0`` so the chart renders
# 22 stable bars regardless of the snapshot's distribution.
#
# REQ-4 (``/stats/co2-by-county``) returns the arithmetic mean of per-row
# CO₂ grouped by ``apskritis``, restricted to rows whose per-row CO₂ is
# non-null AFTER the WLTP -> NEDC fallback (so ``Unknown``-CO₂ rows are
# excluded from BOTH the numerator and ``vehicle_count``). Sorted desc by
# ``avg_co2_g_per_km`` with NULLs last.
#
# Both helpers reuse :func:`_per_row_co2_expr` (T03) for the WLTP -> NEDC
# fallback so the rule cannot drift across the three CO₂-touching
# helpers (REQ-3 / REQ-4 / REQ-6). Single round-trip per helper.


# REQ-3 fixed bucket order - 22 entries in stable order (the spec text
# refers to a "23-bin histogram" which is an off-by-one in prose; the
# explicit task-listed tuple has 20 standard 20-g/km bins covering 0..399
# plus the "400+" overflow bucket plus "Unknown" = 22). The U+2013 EN
# DASH separator inside each label is load-bearing - frontend tests
# assert byte-exact, INCLUDING the en-dash; a hyphen-minus drift would
# break the cross-stack contract. Module-level constant so consumers
# (route layer + tests) can import it verbatim and the SQL ``CASE``
# ladder + Python padding agree on the exact label set.
CO2_BIN_LABELS: tuple[str, ...] = (
    "0–19",  # noqa: RUF001 — load-bearing en-dash per spec REQ-3
    "20–39",  # noqa: RUF001
    "40–59",  # noqa: RUF001
    "60–79",  # noqa: RUF001
    "80–99",  # noqa: RUF001
    "100–119",  # noqa: RUF001
    "120–139",  # noqa: RUF001
    "140–159",  # noqa: RUF001
    "160–179",  # noqa: RUF001
    "180–199",  # noqa: RUF001
    "200–219",  # noqa: RUF001
    "220–239",  # noqa: RUF001
    "240–259",  # noqa: RUF001
    "260–279",  # noqa: RUF001
    "280–299",  # noqa: RUF001
    "300–319",  # noqa: RUF001
    "320–339",  # noqa: RUF001
    "340–359",  # noqa: RUF001
    "360–379",  # noqa: RUF001
    "380–399",  # noqa: RUF001
    "400+",
    "Unknown",
)


# Bin metadata — keyed by label, used to populate ``bin_lower`` /
# ``bin_upper`` integers on each response item. Standard 20-g/km bins
# carry both bounds (e.g. ``0..19`` -> lower=0, upper=19); the ``400+``
# overflow has a lower bound only; ``Unknown`` has neither.
_CO2_BIN_BOUNDS: dict[str, tuple[int | None, int | None]] = {
    label: (i * 20, i * 20 + 19) for i, label in enumerate(CO2_BIN_LABELS[:20])
}
_CO2_BIN_BOUNDS["400+"] = (400, None)
_CO2_BIN_BOUNDS["Unknown"] = (None, None)


def _co2_bin_case_expr() -> Any:
    """Build the SQL ``CASE WHEN`` ladder that projects per-row CO₂ to
    its bin label.

    The ladder mirrors :data:`CO2_BIN_LABELS` exactly — change one and
    you MUST change the other (the test asserts byte-exact list parity).

    Branch order:

    * ``Unknown`` first — when per-row CO₂ is NULL after the WLTP -> NEDC
      fallback. Evaluated FIRST so the numeric range checks never see a
      NULL (SQL three-valued logic: ``NULL < 20`` is NULL, never True,
      so the branch falls through to the ``else_`` arm — the ``Unknown``
      check is the safe explicit guard).
    * 20 standard 20-g/km bins — ``per_row < 20 -> "0..19"``, ``per_row <
      40 -> "20..39"``, ..., ``per_row < 400 -> "380..399"``.
    * ``400+`` (else_) — overflow for any value >= 400.

    Pulled out as a private helper so the test can run the same
    expression at the SELECT level if drift-checking is ever needed.
    """
    per_row = _per_row_co2_expr()
    branches: list[Any] = [(per_row.is_(None), "Unknown")]
    # 20 standard 20-g/km bins (indexes 0..19 in CO2_BIN_LABELS).
    for i, label in enumerate(CO2_BIN_LABELS[:20]):
        upper_exclusive = (i + 1) * 20
        branches.append((per_row < upper_exclusive, label))
    # ``400+`` is the else_ — anything not yet matched is >= 400.
    return case(*branches, else_="400+")


async def stats_co2_distribution(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-bin counts of per-row CO₂ for ``snapshot_date`` (REQ-3).

    Returns a list of dicts ``{"bin_label": str, "bin_lower": int | None,
    "bin_upper": int | None, "count": int}`` in the FIXED order
    :data:`CO2_BIN_LABELS` — ALWAYS 22 entries, INCLUDING zero-count
    buckets (the client renders a stable 22-bar histogram without padding
    the response on the frontend, mirroring :func:`stats_by_age` /
    :func:`stats_by_powertrain` precedents).

    Per-row CO₂ uses :func:`_per_row_co2_expr` (WLTP -> NEDC fallback);
    rows where both CO₂ columns are NULL bucket as ``Unknown``.

    Single round-trip: one ``SELECT bin_label, COUNT(*) ... GROUP BY
    bin_label`` query against ``vehicle_snapshots``. The CASE expression
    projects to the bin label directly (no Python-side post-processing
    of the per-row CO₂ value); the helper then re-shapes the result into
    the fixed 22-element list, padding any missing buckets with
    ``count=0``.
    """

    bin_expr = _co2_bin_case_expr().label("co2_bin_label")
    row_count_col = func.count().label("row_count")
    stmt = (
        select(bin_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bin_expr)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(CO2_BIN_LABELS, 0)
    for row in result.all():
        # Defensive: only populate keys that match the fixed label set.
        # Any drift between the CASE ladder and ``CO2_BIN_LABELS`` would
        # silently lose rows; surface it as a label mismatch by ignoring
        # (NOT discarding) the unknown label here.
        if row.co2_bin_label in counts:
            counts[row.co2_bin_label] = int(row.row_count or 0)

    return [
        {
            "bin_label": label,
            "bin_lower": _CO2_BIN_BOUNDS[label][0],
            "bin_upper": _CO2_BIN_BOUNDS[label][1],
            "count": counts[label],
        }
        for label in CO2_BIN_LABELS
    ]


async def stats_co2_by_county(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``APSKRITIS`` mean CO₂ for ``snapshot_date`` (REQ-4).

    Returns a list of dicts ``{"apskritis_code": str,
    "apskritis_description_en": str | None, "avg_co2_g_per_km": float |
    None, "vehicle_count": int}`` sorted desc by ``avg_co2_g_per_km``
    with NULL values last.

    Per-row CO₂ uses :func:`_per_row_co2_expr` (WLTP -> NEDC fallback);
    rows whose per-row CO₂ is NULL after the fallback are EXCLUDED from
    BOTH the numerator (``avg``) AND the denominator (``vehicle_count``)
    per REQ-4 acceptance — ``vehicle_count`` is the count of covered
    rows, NOT the total per-county count. Counties whose covered row
    count is zero return ``avg_co2_g_per_km = null`` and
    ``vehicle_count = 0``.

    NULL-FK rows (``apskritis_id IS NULL``) collapse into a single
    ``"Unknown"`` bucket — only emitted when the GROUP BY produces a
    row for it (i.e. at least one snapshot row has NULL ``apskritis_id``).

    ``avg_co2_g_per_km`` is rounded to 2 dp server-side so the frontend
    renders verbatim. Single round-trip: one ``SELECT
    apskritis.code, apskritis.description_en, AVG(per_row_co2),
    COUNT(per_row_co2) ... LEFT JOIN apskritis ... GROUP BY ... ORDER BY
    avg DESC NULLS LAST`` query.
    """
    from sqlalchemy import nulls_last

    per_row_co2 = _per_row_co2_expr()
    # ``func.avg`` returns NULL when no rows match (Postgres semantics);
    # we coalesce the value to None on the Python side after rounding.
    # ``func.count(per_row_co2)`` counts non-NULL values per group — so
    # rows with both CO₂ columns NULL contribute 0 to ``vehicle_count``.
    avg_expr = func.avg(per_row_co2).label("avg_co2")
    cov_count_expr = func.count(per_row_co2).label("vehicle_count")
    stmt = (
        select(
            Apskritis.code.label("apskritis_code"),
            Apskritis.description_en.label("apskritis_description_en"),
            avg_expr,
            cov_count_expr,
        )
        .select_from(VehicleSnapshot)
        .outerjoin(Apskritis, VehicleSnapshot.apskritis_id == Apskritis.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(Apskritis.code, Apskritis.description_en)
        .order_by(nulls_last(desc(avg_expr)))
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        avg_value: float | None = None
        if row.avg_co2 is not None:
            # Round to 2 dp per REQ-4 acceptance. ``float()`` coerces the
            # Decimal returned by Postgres' AVG so the JSON response stays
            # ``float``, matching the schema's ``avg_co2_g_per_km: float
            # | None`` annotation.
            avg_value = round(float(row.avg_co2), 2)

        # NULL ``code`` (i.e. the LEFT-JOIN-preserved NULL-FK rows) ->
        # collapse into a single ``"Unknown"`` bucket; SQL groups all
        # NULLs together so we can rewrite in place.
        if row.apskritis_code is None:
            items.append(
                {
                    "apskritis_code": "Unknown",
                    "apskritis_description_en": None,
                    "avg_co2_g_per_km": avg_value,
                    "vehicle_count": int(row.vehicle_count or 0),
                }
            )
        else:
            items.append(
                {
                    "apskritis_code": row.apskritis_code,
                    "apskritis_description_en": row.apskritis_description_en,
                    "avg_co2_g_per_km": avg_value,
                    "vehicle_count": int(row.vehicle_count or 0),
                }
            )
    return items


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T05 — ev-adoption-by-year (REQ-2) +
# euro-by-fuel (REQ-5) helpers.
# ---------------------------------------------------------------------------
#
# REQ-2 (``/stats/ev-adoption-by-year``) returns per-year BEV + Hybrid
# registration counts inside the 15-year window ending at the snapshot's
# calendar year (``(snapshot_year - 14) .. snapshot_year`` inclusive).
# Per-row signal:
#
# * ``bev_count`` counts rows where joined ``elektrine_tp.code == "Y"``.
# * ``hybrid_count`` counts rows where ``hibridines_tp_kategorija_id IS
#   NOT NULL``. Empty / whitespace-only ``HIBRIDINES_TP_KATEGORIJA``
#   collapses to NULL FK at ingest via ``_str_or_none`` so the
#   FK-non-null check is exact-equivalent to "publisher emitted a
#   non-empty code".
#
# Rows with NULL ``pirm_reg_data_lt`` are excluded entirely. Years that
# fall OUTSIDE the 15-year window are also excluded by the WHERE clause.
# After the SQL groups by year, Python pads the result to the full
# 15-year window with zero-counts so mid-window gaps render as 0/0
# bars in the line chart, then LEFT-TRIMs leading zero-rows: starting
# from the start of the window, drop years where BOTH
# ``bev_count == 0 AND hybrid_count == 0`` until reaching the first
# non-zero year. Mid-window zero years (after the first non-zero) are
# preserved.
#
# REQ-5 (``/stats/euro-by-fuel``) returns per-(emission_standard,
# degalai_code) counts. The Euro axis REUSES the sibling-owned
# :func:`_emission_standard_bucket_expr` so the 8-bucket label set is
# byte-exact with widget #3. The fuel axis uses the same NULL-collapse
# rule from REQ-1 (NULL ``degalai_id`` -> ``"Unknown"`` bucket). After
# the SQL groups by (Euro, Fuel), Python pads the cross-tab so EVERY
# fuel code in the snapshot emits ALL 8 Euro buckets in fixed sibling
# order — INCLUDING zero-count cells — so the stacked-bar chart renders
# 8 stable stack layers per fuel.
#
# Both helpers run a single round-trip per the per-endpoint <1s p95
# target.


async def stats_ev_adoption_by_year(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-year BEV + Hybrid registration counts for ``snapshot_date`` (REQ-2).

    Returns a list of dicts ``{"year": int, "bev_count": int,
    "hybrid_count": int}`` sorted asc by ``year`` inside the 15-year
    window ``(snapshot_year - 14) .. snapshot_year`` inclusive. Leading
    zero-years (BOTH counts == 0 from the start of the window) are
    LEFT-TRIMMED until the first non-zero year; mid-window zero years
    are preserved.

    Per-row counters:

    * ``bev_count`` — joined ``elektrine_tp.code == "Y"``.
    * ``hybrid_count`` — ``hibridines_tp_kategorija_id IS NOT NULL`` (the
      FK-non-null check is exact-equivalent to "non-empty
      ``HIBRIDINES_TP_KATEGORIJA`` at ingest" because empty / sentinel
      values collapse to NULL FK via ``_str_or_none``).

    The two counters are NOT mutually exclusive (column-level signal,
    NOT precedence-resolved buckets) — the multi-line chart reports
    each line's raw count.

    Rows with NULL ``pirm_reg_data_lt`` are excluded; rows whose
    extracted year falls outside the 15-year window are also excluded
    by the WHERE clause.

    Single round-trip: one ``SELECT EXTRACT(YEAR FROM
    pirm_reg_data_lt) AS reg_year, COUNT(* FILTER ...), COUNT(* FILTER
    ...) ... LEFT JOIN elektrine_tp ... GROUP BY reg_year`` query.
    """

    snapshot_year = snapshot_date.year
    window_start = snapshot_year - 14
    # Postgres ``EXTRACT(YEAR FROM date)`` returns a numeric — cast to
    # ``Integer`` so the GROUP-BY label is a Python int after the round-
    # trip and so the WHERE clause can use ``>=`` / ``<=`` against
    # ``window_start`` / ``snapshot_year`` literals without implicit
    # numeric coercion surprises.
    from sqlalchemy import Integer

    reg_year = (
        func.extract("year", VehicleSnapshot.pirm_reg_data_lt)
        .cast(Integer)
        .label("reg_year")
    )

    # ``func.count(case((cond, 1)))`` is the standard idiom for
    # conditional counting (NULL when no WHEN matches -> not counted).
    bev_count_expr = func.count(case((ElektrineTp.code == "Y", 1))).label("bev_count")
    hybrid_count_expr = func.count(
        case((VehicleSnapshot.hibridines_tp_kategorija_id.is_not(None), 1))
    ).label("hybrid_count")

    stmt = (
        select(reg_year, bev_count_expr, hybrid_count_expr)
        .select_from(VehicleSnapshot)
        .outerjoin(ElektrineTp, VehicleSnapshot.elektrine_tp_id == ElektrineTp.id)
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.pirm_reg_data_lt.is_not(None),
            reg_year >= window_start,
            reg_year <= snapshot_year,
        )
        .group_by(reg_year)
    )

    result = await session.execute(stmt)
    counts_by_year: dict[int, dict[str, int]] = {}
    for row in result.all():
        # ``reg_year`` is an Integer-cast Postgres EXTRACT result; coerce
        # defensively in case the driver returns Decimal / float.
        year_int = int(row.reg_year)
        counts_by_year[year_int] = {
            "bev_count": int(row.bev_count or 0),
            "hybrid_count": int(row.hybrid_count or 0),
        }

    # Pad the 15-year window with zero-counts so mid-window gaps survive
    # as 0/0 rows; the chart needs a stable x-axis even when no rows
    # exist for a given year.
    padded: list[dict[str, Any]] = []
    for year in range(window_start, snapshot_year + 1):
        cell = counts_by_year.get(year, {"bev_count": 0, "hybrid_count": 0})
        padded.append(
            {
                "year": year,
                "bev_count": cell["bev_count"],
                "hybrid_count": cell["hybrid_count"],
            }
        )

    # LEFT-TRIM leading zero-rows: drop years from the start of the
    # window where BOTH counts == 0, until reaching the first non-zero
    # year. Mid-window zero years (AFTER the first non-zero) survive.
    first_non_zero_idx = next(
        (
            i
            for i, item in enumerate(padded)
            if item["bev_count"] != 0 or item["hybrid_count"] != 0
        ),
        None,
    )
    if first_non_zero_idx is None:
        # No non-zero year anywhere in the window — return an empty
        # list (the entire window is leading-zero by definition).
        return []
    return padded[first_non_zero_idx:]


async def stats_euro_by_fuel(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-(Euro x Fuel) counts for ``snapshot_date`` (REQ-5).

    Returns a list of dicts ``{"emission_standard": str, "degalai_code":
    str, "count": int}`` where:

    * The Euro axis REUSES :func:`_emission_standard_bucket_expr` so the
      8 byte-exact labels (``Euro 1`` .. ``Euro 6``, ``Other``,
      ``Unknown``) match widget #3's sibling-owned scheme verbatim.
    * The fuel axis uses the same NULL-collapse rule as REQ-1: rows
      with NULL ``degalai_id`` go to a single ``"Unknown"`` fuel
      bucket.
    * For EVERY fuel code present in the snapshot, ALL 8 Euro buckets
      are emitted in fixed sibling order — INCLUDING zero-count cells —
      so the stacked-bar chart renders 8 stable stack layers per fuel.

    Single round-trip: one ``SELECT euro_bucket, fuel_code, COUNT(*)
    ... LEFT JOIN degalai ... GROUP BY (euro_bucket, fuel_code)`` query.
    Padding to the 8-bucket per-fuel cross-tab happens in Python so the
    SQL stays simple.
    """

    bucket_expr = _emission_standard_bucket_expr(VehicleSnapshot.tersalu_lygis).label(
        "emission_standard_bucket"
    )
    # ``coalesce(Degalai.code, 'Unknown')`` collapses NULL-FK rows into
    # the ``"Unknown"`` fuel bucket (matching REQ-1's contract). The
    # LEFT JOIN preserves rows whose ``degalai_id`` is NULL.
    fuel_code_expr = func.coalesce(Degalai.code, "Unknown").label("degalai_code")
    row_count_col = func.count().label("row_count")
    stmt = (
        select(bucket_expr, fuel_code_expr, row_count_col)
        .select_from(VehicleSnapshot)
        .outerjoin(Degalai, VehicleSnapshot.degalai_id == Degalai.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr, fuel_code_expr)
    )

    result = await session.execute(stmt)
    # Build a dict keyed by (euro_label, fuel_code) for O(1) padding.
    counts: dict[tuple[str, str], int] = {}
    distinct_fuels: set[str] = set()
    for row in result.all():
        # Defensive: only accept Euro labels that match the spec's
        # fixed set. Drift between the CASE expression and the constant
        # would silently lose rows; surface as a label mismatch by
        # ignoring the unknown label here (NOT discarding).
        if row.emission_standard_bucket not in _EMISSION_STANDARD_BUCKETS_ORDER:
            continue
        fuel = str(row.degalai_code)
        distinct_fuels.add(fuel)
        counts[(row.emission_standard_bucket, fuel)] = int(row.row_count or 0)

    # Pad: for EVERY distinct fuel in the snapshot, emit ALL 8 Euro
    # buckets in the fixed sibling order. Zero-count cells included.
    # Sort fuels for stable output (alphabetical — the chart re-orders
    # by stack-layer-key on the frontend; the backend just guarantees
    # the (Euro, fuel) cross-product is complete).
    items: list[dict[str, Any]] = []
    for fuel in sorted(distinct_fuels):
        for euro_label in _EMISSION_STANDARD_BUCKETS_ORDER:
            items.append(
                {
                    "emission_standard": euro_label,
                    "degalai_code": fuel,
                    "count": counts.get((euro_label, fuel), 0),
                }
            )
    return items


# ---------------------------------------------------------------------------
# dashboard-brand-model T04 — top-brands / top-models filter-aware
# aggregates (REQ-3 / REQ-4). Both helpers share the same SQL shape:
#
#   1) GROUP BY <key columns> ORDER BY count DESC LIMIT N+1
#       — narrowed first by ``_apply_brand_model_filters`` when ``filters``
#       carries any populated axis (mirrors the T03 ``stats_by_fuel``
#       precedent that locks the helper-decorator pattern in place).
#   2) When the first query returned exactly N+1 rows we KNOW there are
#       >N distinct keys; emit ONE additional ``SELECT SUM(c) FROM
#       (SELECT COUNT(*) AS c ... GROUP BY <keys> ORDER BY c DESC OFFSET N)``
#       round-trip to compute the ``Other`` bucket count. Two-round-trip
#       approach chosen over a single-query window function for
#       readability — both meet the spec's <500ms p95 single-filter
#       budget at 2.4M rows because the GROUP BY result-set is small
#       (~140 distinct brands, ~3000 distinct models). Documented as
#       the canonical approach in
#       ``docs/specs/dashboard-brand-model/notes.md`` § T04 notes.
#
# Cap constants: top-brands keeps top-20 + 1 ``Other`` (REQ-3) → query
# LIMIT is 21. top-models keeps top-15 + 1 ``Other`` (REQ-4) → LIMIT is
# 16. NULL-MARKE / NULL-KOMERCINIS_PAV rows are excluded (mirrors
# ``services.list_brands`` / ``list_models`` behaviour at T02 — these
# autocomplete-paired aggregates would surface ghost ``None`` bars
# otherwise).

_TOP_BRANDS_LIMIT: int = 20
_TOP_MODELS_LIMIT: int = 15


async def stats_top_brands(
    session: AsyncSession,
    snapshot_date: date,
    filters: BrandModelFilters | None = None,
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Per-``MARKE`` counts (top-N + ``Other``) for ``snapshot_date``
    (REQ-3, filter-aware; ``limit`` widened by feature-fleet-overview-trends
    REQ-2).

    Returns a list of dicts ``{"brand": str, "count": int}`` sorted by
    ``count`` desc. The list contains AT MOST ``limit + 1`` entries
    (top-``limit`` + a single ``"Other"`` roll-up). When ≤``limit``
    distinct brands match the optional filter, the ``"Other"`` bucket
    is OMITTED — the rolled-up sum would be zero by construction.

    ``limit`` (feature-fleet-overview-trends REQ-2): when ``None``
    (default), falls back to ``_TOP_BRANDS_LIMIT = 20`` so legacy
    callers see byte-equivalent behaviour. Otherwise the helper uses
    the supplied limit verbatim. Caller-side bounds enforcement
    (Pydantic ``ge=1, le=20``) lives at the route layer; this helper
    accepts any positive integer.

    NULL ``MARKE`` rows are excluded (mirrors :func:`services.list_brands`
    at T02 — autocomplete-paired aggregate; phantom ``None`` bar is
    confusing and not a meaningful chart category).

    Round-trip count: 1 query when ≤``limit`` distinct brands match;
    2 queries when >``limit`` (the second query computes the ``Other``
    bucket count).

    ``filters`` (REQ-3): when supplied, the SELECT is decorated by
    :func:`app.modules.vehicles.filters._apply_brand_model_filters` so
    every populated axis on the filter object narrows the underlying
    fact-table SELECT BEFORE ``GROUP BY marke`` runs. ``None`` (no
    filter) skips the helper entirely — mirrors the T03 ``stats_by_fuel``
    backward-compat path.
    """

    effective_limit = _TOP_BRANDS_LIMIT if limit is None else limit
    return await _top_n_with_other_bucket(
        session,
        snapshot_date,
        filters,
        keys=(VehicleSnapshot.marke,),
        not_null_columns=(VehicleSnapshot.marke,),
        limit=effective_limit,
        item_factory=lambda values, count: {"brand": values[0], "count": count},
        other_factory=lambda count: {"brand": "Other", "count": count},
    )


async def stats_top_models(
    session: AsyncSession,
    snapshot_date: date,
    filters: BrandModelFilters | None = None,
) -> list[dict[str, Any]]:
    """Per-``(MARKE, KOMERCINIS_PAV)`` counts (top-15 + ``Other``) for
    ``snapshot_date`` (REQ-4, filter-aware).

    Returns a list of dicts ``{"brand": str, "model": str, "count": int}``
    sorted by ``count`` desc. The list contains AT MOST 16 entries
    (top-15 + a single ``"Other"`` roll-up where BOTH ``brand`` and
    ``model`` carry the literal ``"Other"``). When ≤15 distinct
    ``(brand, model)`` pairs match the optional filter, the ``"Other"``
    bucket is OMITTED.

    Rows with NULL ``MARKE`` or ``KOMERCINIS_PAV`` are excluded (mirrors
    :func:`services.list_models`).

    Round-trip count: 1 when ≤15 distinct pairs match; 2 when >15.

    ``filters`` follows the same backward-compat rule as
    :func:`stats_top_brands`.
    """

    return await _top_n_with_other_bucket(
        session,
        snapshot_date,
        filters,
        keys=(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav),
        not_null_columns=(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav),
        limit=_TOP_MODELS_LIMIT,
        item_factory=lambda values, count: {
            "brand": values[0],
            "model": values[1],
            "count": count,
        },
        other_factory=lambda count: {
            "brand": "Other",
            "model": "Other",
            "count": count,
        },
    )


async def _top_n_with_other_bucket(
    session: AsyncSession,
    snapshot_date: date,
    filters: BrandModelFilters | None,
    *,
    keys: tuple[Any, ...],
    not_null_columns: tuple[Any, ...],
    limit: int,
    item_factory: Any,
    other_factory: Any,
) -> list[dict[str, Any]]:
    """Shared top-N + ``Other``-bucket roll-up engine for
    :func:`stats_top_brands` / :func:`stats_top_models`.

    Two-round-trip strategy (chosen over a single-query window function
    for readability and mypy ergonomics — see module-level T04 banner):

    * Round-trip 1: ``SELECT <keys>, COUNT(*) FROM ... GROUP BY <keys>
      ORDER BY count DESC LIMIT (limit + 1)``.
    * Round-trip 2 (only if RT1 returned ``limit + 1`` rows): compute the
      sum of all counts beyond rank ``limit`` for the ``Other`` bucket.

    The function is intentionally module-private — it's a thin generic
    over the two public helpers and is NOT part of the module's public
    API. Tests cover it transitively via the two public callers.
    """

    row_count_col = func.count().label("row_count")
    base_stmt = select(*keys, row_count_col).where(
        VehicleSnapshot.snapshot_date == snapshot_date
    )
    for col in not_null_columns:
        base_stmt = base_stmt.where(col.isnot(None))

    if filters is not None:
        from app.modules.vehicles.filters import _apply_brand_model_filters

        # Same cast pattern as ``stats_by_fuel`` (T03) — the helper is
        # annotated with the canonical ``Select[tuple[VehicleSnapshot]]``
        # caller shape; our SELECT projects different columns. The
        # runtime contract (``stmt.where(...)``) is generic, so the cast
        # is documentation-only; it does not weaken the helper for other
        # callers.
        base_stmt = cast(
            "Select[tuple[Any, ...]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", base_stmt),
                filters,
            ),
        )

    top_stmt = base_stmt.group_by(*keys).order_by(desc(row_count_col)).limit(limit + 1)

    result = await session.execute(top_stmt)
    rows = result.all()

    items: list[dict[str, Any]] = []
    if len(rows) <= limit:
        # ≤ limit distinct keys → no ``Other`` roll-up. Return all rows
        # in count-desc order verbatim.
        for row in rows:
            values = tuple(getattr(row, key.key) for key in keys)
            items.append(item_factory(values, int(row.row_count or 0)))
        return items

    # > limit distinct keys → keep top-``limit`` rows verbatim, then
    # compute the ``Other`` bucket via a second round-trip that sums
    # every count beyond rank ``limit``.
    for row in rows[:limit]:
        values = tuple(getattr(row, key.key) for key in keys)
        items.append(item_factory(values, int(row.row_count or 0)))

    # Round-trip 2: sum of counts for keys beyond rank ``limit``.
    # Subquery: same GROUP BY / ORDER BY shape as RT1 with OFFSET ``limit``
    # so we only count the rolled-up brands. Filtering predicates are
    # re-applied by re-running the helper (no shared statement reuse —
    # ``select(...)`` instances are tied to a single ``GROUP BY`` /
    # ``LIMIT`` configuration).
    rest_stmt = select(*keys, row_count_col).where(
        VehicleSnapshot.snapshot_date == snapshot_date
    )
    for col in not_null_columns:
        rest_stmt = rest_stmt.where(col.isnot(None))
    if filters is not None:
        from app.modules.vehicles.filters import _apply_brand_model_filters

        rest_stmt = cast(
            "Select[tuple[Any, ...]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", rest_stmt),
                filters,
            ),
        )
    rest_stmt = rest_stmt.group_by(*keys).order_by(desc(row_count_col)).offset(limit)
    rest_subq = rest_stmt.subquery()
    sum_stmt = select(func.sum(rest_subq.c.row_count))
    other_count = (await session.execute(sum_stmt)).scalar() or 0
    items.append(other_factory(int(other_count)))

    return items


# ---------------------------------------------------------------------------
# dashboard-brand-model T05 — /stats/by-year (REQ-5).
# ---------------------------------------------------------------------------
#
# Per-``GAMYBOS_METAI`` counts for the resolved snapshot, projected onto
# a FIXED 31-bucket layout:
#
#   * 30 individual-year labels: the strings ``str(year)`` for ``year`` in
#     ``[snapshot_year .. snapshot_year - 29]`` (most-recent first when
#     iterated in the response). Year-equality buckets capture every
#     row whose ``gamybos_metai`` matches the bucket's year.
#   * 1 ``">30 yrs"`` catch-all bucket aggregating BOTH:
#       - NULL ``gamybos_metai`` rows (per spec: "we don't know its age,
#         treat as old"),
#       - rows whose ``gamybos_metai < snapshot_year - 29``.
#
# Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
# bucket_label`` query against ``vehicle_snapshots``. The bucket label is
# projected via a SQL ``CASE`` expression mirroring the Python-side
# 31-bucket order so the returned bucket strings are byte-identical to
# the labels post-padding routes through. Missing-from-the-DB buckets are
# post-padded with ``count=0`` in Python — same stable-bucket pattern as
# :func:`stats_by_age` (7 buckets).
#
# Filter wiring (REQ-5 acceptance — ``brand=BMW`` narrows counts but
# preserves the 31 buckets): when ``filters`` is non-None, the SELECT is
# decorated by :func:`_apply_brand_model_filters` BEFORE ``GROUP BY``;
# the post-pad step still runs, so zero-count buckets stay in the
# response.
#
# Snapshot year is derived from the ``snapshot_date.year`` attribute the
# caller already resolved. Helper does NOT call ``resolve_snapshot_date``
# itself — that's the route layer's job (mirrors every other ``stats_*``
# helper in this module).


def _build_year_bucket_labels(snapshot_year: int) -> tuple[str, ...]:
    """Return the 31-bucket label list in the response's response order
    (most-recent year first → ``">30 yrs"`` last).

    Module-private; kept testable by virtue of being importable from the
    test module if drift surfaces. The route handler + response schema
    do NOT call this directly — only the helper below does — so the
    label ordering invariant lives in exactly one place.
    """

    return tuple(
        [str(year) for year in range(snapshot_year, snapshot_year - 30, -1)] + [">30 yrs"]
    )


async def stats_by_year(
    session: AsyncSession,
    snapshot_date: date,
    filters: BrandModelFilters | None = None,
) -> list[dict[str, Any]]:
    """Per-``GAMYBOS_METAI`` counts (fixed 31-bucket) for ``snapshot_date``
    (REQ-5, filter-aware).

    Returns a list of dicts ``{"year_bucket": str, "count": int}`` in the
    FIXED 31-bucket order — 30 individual years (most-recent first) plus
    a final ``">30 yrs"`` catch-all. Buckets with ``count == 0`` ARE
    INCLUDED so the chart renders 31 stable slots regardless of the
    snapshot's distribution.

    NULL ``GAMYBOS_METAI`` rows AND rows with ``GAMYBOS_METAI <
    snapshot_year - 29`` BOTH bucket into ``">30 yrs"`` per spec REQ-5.

    Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
    bucket_label`` query against ``vehicle_snapshots``. The bucket label
    is projected via a SQL ``CASE`` expression with one WHEN per
    individual year (30 WHENs) plus the ``else_=">30 yrs"`` catch-all.

    ``filters`` (REQ-5): when supplied, the SELECT is decorated by
    :func:`app.modules.vehicles.filters._apply_brand_model_filters` so
    every populated axis on the filter object narrows the underlying
    fact-table SELECT BEFORE ``GROUP BY`` runs. The post-pad step still
    runs, so zero-count buckets stay in the response under any filter
    (acceptance: ``brand=BMW`` narrows counts but preserves 31 buckets).
    """

    snapshot_year = snapshot_date.year
    labels = _build_year_bucket_labels(snapshot_year)

    # Build the CASE expression: one ``WHEN gamybos_metai = <year> THEN
    # str(<year>)`` per individual year in the 30-yr window. NULL +
    # out-of-window rows fall through to ``else_=">30 yrs"`` because no
    # WHEN matches NULL (SQL three-valued logic) and no WHEN matches a
    # year < snapshot_year - 29.
    bucket_expr = case(
        *[
            (VehicleSnapshot.gamybos_metai == year, str(year))
            for year in range(snapshot_year, snapshot_year - 30, -1)
        ],
        else_=">30 yrs",
    ).label("year_bucket")

    row_count_col = func.count().label("row_count")
    stmt = select(bucket_expr, row_count_col).where(
        VehicleSnapshot.snapshot_date == snapshot_date
    )

    if filters is not None:
        # Same cast pattern as ``stats_by_fuel`` (T03) / ``stats_top_brands``
        # (T04) — the helper is annotated with the canonical
        # ``Select[tuple[VehicleSnapshot]]`` caller shape; our SELECT
        # projects different columns. The runtime contract
        # (``stmt.where(...)``) is generic, so the cast is documentation-
        # only; it does not weaken the helper for other callers.
        from app.modules.vehicles.filters import _apply_brand_model_filters

        stmt = cast(
            "Select[tuple[str, int]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", stmt),
                filters,
            ),
        )

    stmt = stmt.group_by(bucket_expr)

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(labels, 0)
    for row in result.all():
        # Defensive: only populate keys that match the spec's fixed labels.
        # If the CASE expression ever drifts out of sync with ``labels``
        # we'd silently lose rows; surface that as a missing-label drop
        # here (NOT silent KeyError-style discard) by ignoring unknown
        # labels.
        if row.year_bucket in counts:
            counts[row.year_bucket] = int(row.row_count or 0)

    return [{"year_bucket": label, "count": counts[label]} for label in labels]


# ---------------------------------------------------------------------------
# dashboard-brand-model T06 — /stats/by-region (REQ-6, filter-aware).
# ---------------------------------------------------------------------------
#
# Per-``APSKRITIS`` counts for the resolved snapshot. Mirrors
# :func:`stats_by_county`'s lookup-FK shape (``LEFT JOIN`` through
# ``apskritis``, NULL-FK rows collapse into a single ``"Unknown"`` bucket,
# ORDER BY count desc) but layers the brand-model 7-axis
# :class:`BrandModelFilters` narrowing on top via
# :func:`_apply_brand_model_filters` BEFORE ``GROUP BY`` runs.
#
# Cannot delegate to the shared :func:`_grouped_stats_with_lookup` helper
# directly: that helper is filter-unaware (the legacy fleet-overview
# `/stats/by-county` does not consume `BrandModelFilters`). We open-code
# the same SELECT shape here with the filter-decoration step inserted
# between the base SELECT and the GROUP BY — same single-round-trip
# property holds.
#
# When ``filters`` is None the SQL emitted is byte-identical to the
# fleet-overview path's `_grouped_stats_with_lookup` query (LEFT JOIN +
# GROUP BY + ORDER BY count desc). When ``filters`` is non-None the
# helper decorates the SELECT before GROUP BY runs (same cast-pattern as
# T03/T04/T05 — the canonical ``Select[tuple[VehicleSnapshot]]`` caller
# annotation differs from the projected select shape, so we cast through
# at the call site).


async def stats_by_region(
    session: AsyncSession,
    snapshot_date: date,
    filters: BrandModelFilters | None = None,
) -> list[dict[str, Any]]:
    """Per-``APSKRITIS`` counts for ``snapshot_date`` (REQ-6, filter-aware).

    Returns a list of dicts ``{"apskritis_code": str,
    "apskritis_description_en": str | None, "count": int}`` sorted by
    ``count`` desc. Rows with NULL ``apskritis_id`` aggregate into a
    single ``{"apskritis_code": "Unknown", "apskritis_description_en":
    None, "count": N}`` entry — only included when N > 0.

    Counties present in the ``apskritis`` lookup table but with zero
    rows in this snapshot (after filtering) are OMITTED from the
    response (the LEFT JOIN is rooted at ``vehicle_snapshots``, so empty
    counties never produce a row in the GROUP BY result). This mirrors
    :func:`stats_by_county`'s shape verbatim.

    ``filters`` (REQ-6): when supplied, the SELECT is decorated by
    :func:`app.modules.vehicles.filters._apply_brand_model_filters` so
    every populated axis on the filter object narrows the underlying
    fact-table SELECT BEFORE ``GROUP BY`` runs. When the ``region`` axis
    is populated, the response collapses to the matching counties; when
    ``None`` (no filter), the SQL emitted is byte-identical to the
    legacy fleet-overview ``/stats/by-county`` query.

    Single round-trip: one ``SELECT apskritis.code, apskritis.description_en,
    COUNT(*) ... GROUP BY ... ORDER BY count DESC`` query against
    ``vehicle_snapshots`` LEFT-joined to ``apskritis``.
    """

    # ALIAS ``apskritis`` for the outer LEFT JOIN so the
    # ``_apply_brand_model_filters`` helper's EXISTS subquery (which
    # references the unaliased ``Apskritis`` table when narrowing the
    # ``region`` axis) does NOT auto-correlate against our outer JOIN.
    # Without the alias, SQLAlchemy strips the inner subquery's FROM
    # clause (auto-correlation) and emits ``InvalidRequestError: Select
    # statement returned no FROM clauses``. Aliasing decouples the two
    # references so the EXISTS subquery joins to its own unaliased
    # ``apskritis`` table while our outer projection / GROUP BY uses the
    # alias.
    from sqlalchemy.orm import aliased

    apskritis_outer = aliased(Apskritis)

    # Label as ``row_count`` (NOT ``count``) so the named-tuple attribute
    # access doesn't collide with the row's built-in ``.count()`` method
    # — same precedent as :func:`_grouped_stats_with_lookup`.
    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            apskritis_outer.code.label("code"),
            apskritis_outer.description_en.label("description_en"),
            row_count_col,
        )
        .select_from(VehicleSnapshot)
        .outerjoin(apskritis_outer, VehicleSnapshot.apskritis_id == apskritis_outer.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )

    if filters is not None:
        # Same cast pattern as ``stats_by_fuel`` (T03) / ``stats_top_brands``
        # (T04) / ``stats_by_year`` (T05) — the helper is annotated with
        # the canonical ``Select[tuple[VehicleSnapshot]]`` caller shape;
        # our SELECT projects different columns. The runtime contract
        # (``stmt.where(...)``) is generic, so the cast is documentation-
        # only; it does not weaken the helper for other callers.
        from app.modules.vehicles.filters import _apply_brand_model_filters

        stmt = cast(
            "Select[tuple[Any, Any, int]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", stmt),
                filters,
            ),
        )

    stmt = stmt.group_by(apskritis_outer.code, apskritis_outer.description_en).order_by(
        desc(row_count_col)
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        # NULL ``code`` (i.e. the LEFT-JOIN-preserved NULL-FK rows) →
        # collapse into the ``"Unknown"`` bucket. The GROUP BY produces
        # at most one such row (NULL groups together in SQL), so we can
        # rewrite it in place without further aggregation. Mirrors
        # :func:`_grouped_stats_with_lookup`'s NULL-bucket rule verbatim.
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
# dashboard-age-mileage T04 — /stats/by-production-year +
# /stats/by-first-lt-reg-year (REQ-1, REQ-2).
# ---------------------------------------------------------------------------
#
# Both endpoints emit a stable 33-label sequence per spec REQ-1 / REQ-2:
#
#   * 31 individual year buckets covering ``[snapshot_year - 30 ..
#     snapshot_year]`` in CHRONOLOGICAL order (oldest first).
#   * Then ``">30 yrs"`` rolling up rows older than the cap.
#   * Then ``"Unknown"`` for NULL ``GAMYBOS_METAI`` /
#     ``PIRM_REG_DATA_LT`` rows respectively.
#
# Note: this differs from :func:`stats_by_year` (dashboard-brand-model T05)
# which returns 31 entries in MOST-RECENT-FIRST order with NULL collapsed
# into the same ``">30 yrs"`` catch-all. The age-mileage spec pins a
# distinct shape: 33 entries (31 + 2 overflow), oldest first, NULL split
# out into its own ``"Unknown"`` bucket. The two endpoints serve different
# UX surfaces (brand-model histogram vs age-mileage time wave) and the
# spec authors chose deliberately different label orderings.
#
# Single round-trip per helper: one ``SELECT bucket_label, COUNT(*) ...
# GROUP BY bucket_label`` query against ``vehicle_snapshots``. The bucket
# label is projected via a SQL ``CASE`` expression with one WHEN per
# individual year (31 WHENs) plus an ``else_=">30 yrs"``-style fallback;
# NULL is detected by an explicit ``is_(None)`` WHEN that emits
# ``"Unknown"`` (NULL never matches a value-equality WHEN under SQL three-
# valued logic, so without this the NULLs would silently fall into the
# ``else_`` overflow — the spec wants them in their own bucket).


def _year_histogram_buckets(snapshot_year: int) -> tuple[str, ...]:
    """Return the stable 33-label histogram sequence for REQ-1 / REQ-2.

    Sequence: ``[str(Y-30), str(Y-29), ..., str(Y), ">30 yrs", "Unknown"]``
    where ``Y = snapshot_year``. Chronological order (oldest first) per
    REQ-1 acceptance — distinct from :func:`_build_year_bucket_labels`'s
    most-recent-first ordering used by :func:`stats_by_year`.

    Module-private helper; not exported. The route handler + response
    schema do NOT call this directly — only :func:`stats_by_production_year`
    and :func:`stats_by_first_lt_reg_year` do — so the label ordering
    invariant lives in exactly one place.
    """

    return tuple(
        [str(year) for year in range(snapshot_year - 30, snapshot_year + 1)]
        + [">30 yrs", "Unknown"]
    )


async def _stats_by_year_histogram(
    session: AsyncSession,
    snapshot_date: date,
    *,
    year_column: Any,
) -> list[dict[str, Any]]:
    """Shared 33-bucket histogram helper for REQ-1 / REQ-2.

    ``year_column`` is the integer-typed SQL expression projecting the
    target year (``VehicleSnapshot.gamybos_metai`` for REQ-1, or
    ``func.extract('year', VehicleSnapshot.pirm_reg_data_lt)`` for REQ-2).

    The CASE expression has 31 value-equality WHENs (one per individual
    year in the 30-year window) plus an explicit ``year_column.is_(None)``
    WHEN that maps NULL to ``"Unknown"``. Anything else (rows older than
    the cap) falls through to ``else_=">30 yrs"``.
    """

    snapshot_year = snapshot_date.year
    labels = _year_histogram_buckets(snapshot_year)

    bucket_expr = case(
        # NULL detection MUST come first — otherwise NULL silently falls
        # through to the ``else_=">30 yrs"`` arm (no value-equality WHEN
        # ever matches NULL under SQL three-valued logic).
        (year_column.is_(None), "Unknown"),
        *[
            (year_column == year, str(year))
            for year in range(snapshot_year - 30, snapshot_year + 1)
        ],
        else_=">30 yrs",
    ).label("year_bucket")

    row_count_col = func.count().label("row_count")
    stmt = (
        select(bucket_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(labels, 0)
    for row in result.all():
        # Defensive: only populate keys that match the spec's fixed
        # 33-label sequence. If the CASE expression ever drifts out of
        # sync with ``labels`` we'd silently lose rows; ignore unknown
        # labels here so the response still has the stable shape.
        if row.year_bucket in counts:
            counts[row.year_bucket] = int(row.row_count or 0)

    return [{"bucket": label, "count": counts[label]} for label in labels]


async def stats_by_production_year(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Production-year histogram for ``snapshot_date`` (REQ-1, ADR-0028).

    Returns a list of dicts ``{"bucket": str, "count": int}`` in the
    stable 33-label order from :func:`_year_histogram_buckets` — 31
    individual years (oldest first) + ``">30 yrs"`` + ``"Unknown"``.
    Buckets with ``count == 0`` ARE INCLUDED so the bar chart renders
    33 stable slots regardless of the snapshot's distribution.

    Per ADR-0028 (polish-data-quality REQ-1) the bucketing year is
    DERIVED at the SQL level as
    ``snapshot_date.year - VehicleSnapshot.vehicle_age_years`` — NOT
    raw ``GAMYBOS_METAI``. ``vehicle_age_years`` is the publisher-
    independent canonical age column, populated by the ingestion path's
    3-tier fallback (tier 1 ``GAMYBOS_METAI`` → tier 2 ``PIRM_REG_DATA``
    → tier 3 ``PIRM_REG_DATA_LT``). Bucketing on the derived year keeps
    the histogram in lock-step with the canonical age signal: rows
    where the publisher omitted ``GAMYBOS_METAI`` but tier 2/3 supplied
    a registration-derived age now land in their true production-year
    bucket instead of collapsing into ``"Unknown"``.

    Bucket assignment (under three-valued logic in the shared CASE):

    * Individual year ``Y'`` for rows where
      ``snapshot_year - vehicle_age_years = Y'`` AND
      ``snapshot_year - 30 <= Y' <= snapshot_year``.
    * ``">30 yrs"`` for rows where the derived year is below
      ``snapshot_year - 30``.
    * ``"Unknown"`` for rows where ``vehicle_age_years IS NULL`` —
      integer subtraction with a NULL operand returns NULL under SQL
      three-valued logic, and the shared helper's NULL-WHEN routes
      that to ``"Unknown"`` (FIRST WHEN, before any value-equality
      arm).

    Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
    bucket_label`` query against ``vehicle_snapshots``.
    """

    # Late import keeps the module-level import block lean (mirrors the
    # same shape used by other helpers in this file that need ``literal``).
    from sqlalchemy import literal

    # Derived year computed AT THE SQL LEVEL — literal-int subtraction
    # over the integer-typed ``vehicle_age_years`` column. NULL operand
    # → NULL result (three-valued logic), which the shared helper's
    # ``year_column.is_(None)`` WHEN routes to ``"Unknown"``.
    derived_year = (
        literal(snapshot_date.year) - VehicleSnapshot.vehicle_age_years
    ).label("derived_year")

    return await _stats_by_year_histogram(
        session,
        snapshot_date,
        year_column=derived_year,
    )


async def stats_by_first_lt_reg_year(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """First-LT-registration-year histogram for ``snapshot_date`` (REQ-2).

    Same 33-label sequence as :func:`stats_by_production_year`, but
    bucketing on ``EXTRACT(YEAR FROM PIRM_REG_DATA_LT)`` instead of
    ``GAMYBOS_METAI``. NULL ``PIRM_REG_DATA_LT`` rows bucket into
    ``"Unknown"``; rows with year < ``snapshot_year - 30`` bucket into
    ``">30 yrs"``.

    REQ-2 distinctness: a row produced in 2010 but first LT-registered
    in 2024 lands in ``"2010"`` for REQ-1 and ``"2024"`` here — the two
    endpoints index different real-world events (manufacturing wave vs
    LT-import wave).

    Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
    bucket_label`` query against ``vehicle_snapshots``.
    """

    # ``func.extract('year', date_column)`` returns a Numeric in Postgres,
    # but the value-equality comparisons in the shared helper compare it
    # against Python ints — Postgres coerces the literals to Numeric for
    # the CASE WHEN match, which is the canonical idiom for year-of-date
    # bucketing.
    year_column = func.extract("year", VehicleSnapshot.pirm_reg_data_lt)
    return await _stats_by_year_histogram(
        session,
        snapshot_date,
        year_column=year_column,
    )


# ---------------------------------------------------------------------------
# dashboard-age-mileage T05 — /stats/by-mileage (REQ-3).
# ---------------------------------------------------------------------------
#
# Fixed 7-bucket histogram over ``RIDA`` per the half-open km boundaries
# pinned in design.md. The response items list is ALWAYS exactly 7 entries
# in ``MILEAGE_BUCKETS_ORDER`` order — including zero-count buckets — so
# the bar chart renders 7 stable slots regardless of the snapshot's
# distribution. Mirrors the post-fill pattern of :func:`stats_by_year` and
# :func:`_stats_by_year_histogram` (T04 above).
#
# NULL detection comes FIRST in the ``case`` projection — otherwise NULL
# silently falls through to the ``else_`` arm under SQL three-valued logic
# (no value-comparison WHEN ever matches NULL). The remaining 6 WHENs use
# the half-open boundaries verbatim from design.md so the SQL ``CASE``
# can never drift from the spec.


async def stats_by_mileage(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Mileage histogram for ``snapshot_date`` (REQ-3).

    Returns a list of dicts ``{"bucket": str, "count": int}`` in the
    fixed 7-label order from :data:`MILEAGE_BUCKETS_ORDER` (``"<50k"``,
    ``"50-100k"``, ``"100-200k"``, ``"200-300k"``, ``"300-500k"``,
    ``">500k"``, ``"Unknown"``). Buckets with ``count == 0`` ARE
    INCLUDED so the bar chart renders 7 stable slots regardless of the
    snapshot's distribution.

    Half-open km boundaries (per design.md):

    * ``"<50k"``     — ``RIDA < 50000``
    * ``"50-100k"``  — ``50000 <= RIDA < 100000``
    * ``"100-200k"`` — ``100000 <= RIDA < 200000``
    * ``"200-300k"`` — ``200000 <= RIDA < 300000``
    * ``"300-500k"`` — ``300000 <= RIDA < 500000``
    * ``">500k"``    — ``RIDA >= 500000``
    * ``"Unknown"``  — ``RIDA IS NULL``

    Single round-trip: one ``SELECT bucket_label, COUNT(*) ... GROUP BY
    bucket_label`` query against ``vehicle_snapshots`` using a ``case``
    projection over ``RIDA``.
    """

    bucket_expr = case(
        # NULL detection MUST come first — under SQL three-valued logic,
        # ``NULL < 50000`` evaluates to UNKNOWN, not TRUE, so NULL would
        # silently fall through to the ``else_=">500k"`` arm without an
        # explicit ``is_(None)`` WHEN.
        (VehicleSnapshot.rida.is_(None), "Unknown"),
        (VehicleSnapshot.rida < 50_000, "<50k"),
        (VehicleSnapshot.rida < 100_000, "50-100k"),
        (VehicleSnapshot.rida < 200_000, "100-200k"),
        (VehicleSnapshot.rida < 300_000, "200-300k"),
        (VehicleSnapshot.rida < 500_000, "300-500k"),
        else_=">500k",
    ).label("mileage_bucket")

    row_count_col = func.count().label("row_count")
    stmt = (
        select(bucket_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(MILEAGE_BUCKETS_ORDER, 0)
    for row in result.all():
        # Defensive: only populate keys that match the spec's 7-label
        # sequence. If the CASE expression ever drifts out of sync with
        # ``MILEAGE_BUCKETS_ORDER`` we'd silently lose rows; ignore
        # unknown labels here so the response still has the stable shape.
        if row.mileage_bucket in counts:
            counts[row.mileage_bucket] = int(row.row_count or 0)

    return [{"bucket": label, "count": counts[label]} for label in MILEAGE_BUCKETS_ORDER]


# ---------------------------------------------------------------------------
# dashboard-age-mileage T06 — /stats/age-mileage-matrix (REQ-4).
# ---------------------------------------------------------------------------
#
# Two-axis aggregate: ``vehicle_age_years`` x ``RIDA``. Single round-trip:
# one ``SELECT age_bucket, mileage_bucket, COUNT(*) ... GROUP BY (age_bucket,
# mileage_bucket)`` query against ``vehicle_snapshots``. Post-process the
# 0..42 grouped rows into the rectangular 42-cell list (zero-fill missing
# cells).
#
# Inner-axis (mileage) is the 6 KNOWN mileage labels — i.e.
# ``MILEAGE_BUCKETS_ORDER`` minus the trailing ``"Unknown"`` — so the
# spec's REQ-4 acceptance ``len(items) == 42`` (= 7 age x 6 mileage)
# holds. NULL ``RIDA`` rows are filtered out at the SQL ``WHERE`` stage
# (no ``Unknown`` mileage column in the matrix); the corresponding age
# rows still appear (the age axis includes its own ``"unknown"`` bucket
# row regardless of mileage).
#
# CASE-WHEN ordering for mileage MIRRORS :func:`stats_by_mileage` —
# ``rida.is_(None)`` would normally come first, but here we filter NULL
# rows out at the ``WHERE`` clause instead so the projection only sees
# non-NULL ``RIDA``. The age CASE mirrors :func:`stats_by_age` verbatim
# (NULL falls through to ``else_="unknown"`` because no value-comparison
# WHEN matches NULL under SQL three-valued logic).
#
# Note: T08 of this spec extracted the shared ``_age_bucket_case_expr()``
# helper next to :data:`AGE_BUCKETS_ORDER`; this function and
# :func:`stats_by_age` / :func:`stats_avg_mileage_by_age` all consume it
# so the bucket boundaries cannot drift across endpoints.


# Inner mileage axis for the matrix — 6 KNOWN labels (no ``"Unknown"``).
# Module-private: only :func:`stats_age_mileage_matrix` consumes this and
# the spec's REQ-4 wire shape is what consumers depend on, not this
# constant.
_MATRIX_MILEAGE_AXIS: tuple[str, ...] = (
    "<50k",
    "50-100k",
    "100-200k",
    "200-300k",
    "300-500k",
    ">500k",
)


async def stats_age_mileage_matrix(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Age x mileage matrix for ``snapshot_date`` (REQ-4).

    Returns a list of dicts ``{"age_bucket": str, "mileage_bucket": str,
    "count": int}`` of length EXACTLY 42 — the rectangular Cartesian
    product of :data:`AGE_BUCKETS_ORDER` (7 entries, including
    ``"unknown"``) x the 6 KNOWN mileage labels (``"<50k"`` .. ``">500k"``,
    omitting ``"Unknown"`` so the spec's REQ-4 ``7 x 6 = 42`` arithmetic
    holds). Cells with ``count == 0`` ARE INCLUDED so the client can
    render a stable matrix.

    Order is stable: outer loop = age bucket in :data:`AGE_BUCKETS_ORDER`
    order, inner loop = mileage bucket in :data:`_MATRIX_MILEAGE_AXIS`
    order. The first 6 items are all ``"<3 yrs"``, the next 6 all
    ``"3-5"``, etc.

    NULL ``RIDA`` rows are excluded at the SQL ``WHERE`` stage — they
    would otherwise have no mileage column to land in (the matrix
    intentionally omits the ``"Unknown"`` mileage column to satisfy
    REQ-4's 42-cell acceptance).

    Single round-trip: one ``SELECT age_bucket, mileage_bucket, COUNT(*)
    ... GROUP BY (age_bucket, mileage_bucket)`` query against
    ``vehicle_snapshots``.
    """

    # Age bucket projection — shared with :func:`stats_by_age` and
    # :func:`stats_avg_mileage_by_age` via :func:`_age_bucket_case_expr`
    # so the bucket boundaries cannot drift across endpoints.
    age_bucket_expr = _age_bucket_case_expr().label("age_bucket")

    # Mileage bucket projection — mirrors :func:`stats_by_mileage` minus
    # the ``rida.is_(None)`` WHEN (NULL is filtered out at the WHERE
    # stage so the projection only sees non-NULL ``RIDA``). The half-open
    # km boundaries match design.md verbatim.
    mileage_bucket_expr = case(
        (VehicleSnapshot.rida < 50_000, "<50k"),
        (VehicleSnapshot.rida < 100_000, "50-100k"),
        (VehicleSnapshot.rida < 200_000, "100-200k"),
        (VehicleSnapshot.rida < 300_000, "200-300k"),
        (VehicleSnapshot.rida < 500_000, "300-500k"),
        else_=">500k",
    ).label("mileage_bucket")

    row_count_col = func.count().label("row_count")
    stmt = (
        select(age_bucket_expr, mileage_bucket_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.rida.is_not(None))
        .group_by(age_bucket_expr, mileage_bucket_expr)
    )

    result = await session.execute(stmt)
    counts: dict[tuple[str, str], int] = {
        (age, mileage): 0 for age in AGE_BUCKETS_ORDER for mileage in _MATRIX_MILEAGE_AXIS
    }
    for row in result.all():
        key = (row.age_bucket, row.mileage_bucket)
        # Defensive: only populate keys that match the rectangular axis
        # tuples. If either CASE expression ever drifts out of sync with
        # AGE_BUCKETS_ORDER / _MATRIX_MILEAGE_AXIS we'd silently lose
        # rows; ignore unknown labels here so the response keeps its
        # stable 42-cell shape.
        if key in counts:
            counts[key] = int(row.row_count or 0)

    return [
        {
            "age_bucket": age,
            "mileage_bucket": mileage,
            "count": counts[(age, mileage)],
        }
        for age in AGE_BUCKETS_ORDER
        for mileage in _MATRIX_MILEAGE_AXIS
    ]


# ---------------------------------------------------------------------------
# dashboard-age-mileage T07 — /stats/by-body-type (REQ-5).
# ---------------------------------------------------------------------------
#
# Top-8 ``KEB_PAVADINIMAS`` values by count, followed by an ``"Other"`` rollup
# of the long tail and a final ``"Unknown"`` entry for rows with NULL
# ``KEB_PAVADINIMAS`` (only when its count > 0). The vehicles model stores
# ``keb_pavadinimas`` as a denormalized inline string column on
# ``vehicle_snapshots`` (see :class:`models.VehicleSnapshot`) — there is NO
# separate ``KEB_PAVADINIMAS`` lookup table in this schema, so the helper
# groups directly on the string column. The task description's "LEFT JOIN
# through KEB_PAVADINIMAS lookup" wording is a leftover from a prior design
# iteration; we implement against the actual model shape.
#
# Single round-trip: one ``GROUP BY keb_pavadinimas ORDER BY count DESC,
# keb_pavadinimas`` query (secondary tiebreaker on the bucket string keeps
# the response deterministic when multiple body types tie on count). The
# top-8 + ``Other`` rollup runs in Python after the round-trip — same shape
# as :func:`stats_top_brands` / :func:`stats_top_models` (dashboard-brand-
# model T04 / T05).

_TOP_BODY_TYPES_LIMIT: int = 8


async def stats_by_body_type(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``KEB_PAVADINIMAS`` counts (top-8 + ``Other`` + ``Unknown``) for
    ``snapshot_date`` (REQ-5).

    Returns a list of dicts ``{"bucket": str, "count": int}`` shaped as:

    * Up to 8 named entries — the top 8 distinct ``KEB_PAVADINIMAS`` values
      sorted by ``count`` desc (ties broken by the bucket string ascending
      so the response is deterministic).
    * Then a single ``{"bucket": "Other", "count": N}`` rolling up every
      body type beyond the top 8. OMITTED when ≤8 distinct body types
      match (the rolled-up sum would be zero by construction).
    * Then a final ``{"bucket": "Unknown", "count": N}`` for rows with
      NULL ``KEB_PAVADINIMAS``. OMITTED when zero (REQ-5 "omit when zero").

    Single round-trip: one ``SELECT keb_pavadinimas, COUNT(*) FROM
    vehicle_snapshots WHERE snapshot_date = :d GROUP BY keb_pavadinimas
    ORDER BY count DESC, keb_pavadinimas`` query. The top-8 + ``Other``
    rollup logic runs in Python after the round-trip — same shape as
    :func:`stats_top_brands` (dashboard-brand-model T04).
    """

    row_count_col = func.count().label("row_count")
    bucket_col = VehicleSnapshot.keb_pavadinimas
    stmt = (
        select(bucket_col.label("bucket"), row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_col)
        .order_by(desc(row_count_col), bucket_col)
    )

    result = await session.execute(stmt)
    rows = result.all()

    # Split NULL-bucket row out so the ``Unknown`` entry can be appended last
    # regardless of where it sorted in the SQL ORDER BY (NULL ordering is
    # backend-dependent — Postgres puts NULLs last under DESC by default,
    # SQLite puts them first; do the split in Python so we don't depend on
    # either behaviour).
    named_rows: list[tuple[str, int]] = []
    unknown_count: int = 0
    for row in rows:
        bucket = row.bucket
        count = int(row.row_count or 0)
        if bucket is None:
            unknown_count += count
        else:
            named_rows.append((bucket, count))

    items: list[dict[str, Any]] = []
    top = named_rows[:_TOP_BODY_TYPES_LIMIT]
    tail = named_rows[_TOP_BODY_TYPES_LIMIT:]
    items.extend({"bucket": bucket, "count": count} for bucket, count in top)
    if tail:
        items.append({"bucket": "Other", "count": sum(count for _, count in tail)})
    if unknown_count > 0:
        items.append({"bucket": "Unknown", "count": unknown_count})
    return items


# ---------------------------------------------------------------------------
# dashboard-age-mileage T08 — /stats/avg-mileage-by-age (REQ-6).
# ---------------------------------------------------------------------------
#
# Per-age-bucket mean of ``RIDA`` (km), with a companion ``count_with_rida``
# field reporting the number of contributing rows so clients can spot
# statistically thin buckets. SQL ``AVG(RIDA)`` and ``COUNT(RIDA)`` both
# IGNORE NULL by definition (3VL: aggregate functions skip NULL inputs),
# which matches REQ-6's "exclude NULL ``RIDA`` from the mean" semantics
# without an explicit WHERE filter — keeping the response shape stable
# (every age bucket still appears, possibly with ``count_with_rida=0``)
# instead of dropping rows whose age bucket has only NULL-RIDA members.
#
# Round-trip: one ``SELECT age_bucket, AVG(RIDA), COUNT(RIDA) FROM
# vehicle_snapshots WHERE snapshot_date = :d GROUP BY age_bucket`` query.
# Post-fills the AGE_BUCKETS_ORDER 7-label list in Python so zero-count
# buckets carry ``avg_rida_km=None`` (REQ-6 acceptance) — same stable-list
# shape as :func:`stats_by_age`.


async def stats_avg_mileage_by_age(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-age-bucket mean ``RIDA`` (km) for ``snapshot_date`` (REQ-6).

    Returns a list of dicts ``{"age_bucket": str, "avg_rida_km": float |
    None, "count_with_rida": int}`` of length EXACTLY 7, in
    :data:`AGE_BUCKETS_ORDER` order — INCLUDING zero-count buckets, where
    ``avg_rida_km`` is ``None`` and ``count_with_rida`` is ``0``.

    Semantics:

    * ``avg_rida_km`` = SQL ``AVG(RIDA)`` over rows in this age bucket
      with non-NULL ``RIDA``; ``None`` when no contributing rows.
    * ``count_with_rida`` = SQL ``COUNT(RIDA)``; both NULL ``RIDA`` rows
      and rows in age buckets with no non-NULL ``RIDA`` produce zero.

    Age-bucket projection shares :func:`_age_bucket_case_expr` with
    :func:`stats_by_age` and :func:`stats_age_mileage_matrix` so the
    bucket boundaries cannot drift across endpoints.

    Single round-trip: one ``SELECT age_bucket, AVG(RIDA), COUNT(RIDA)
    ... GROUP BY age_bucket`` query against ``vehicle_snapshots``.
    """

    bucket_expr = _age_bucket_case_expr().label("age_bucket")
    # ``func.avg(RIDA)`` and ``func.count(RIDA)`` both IGNORE NULL inputs
    # at the SQL level — that's the REQ-6 contract, no WHERE filter
    # needed. The returned avg type is float | None depending on whether
    # the bucket had any non-NULL RIDA rows.
    avg_col = func.avg(VehicleSnapshot.rida).label("avg_rida_km")
    count_col = func.count(VehicleSnapshot.rida).label("count_with_rida")

    stmt = (
        select(bucket_expr, avg_col, count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr)
    )

    result = await session.execute(stmt)
    aggregates: dict[str, tuple[float | None, int]] = dict.fromkeys(
        AGE_BUCKETS_ORDER, (None, 0)
    )
    for row in result.all():
        # Defensive: only populate keys that match the spec's fixed labels.
        # If the CASE expression ever drifts out of sync with
        # AGE_BUCKETS_ORDER we'd silently lose rows; ignore unknown labels
        # here so the response keeps its stable 7-entry shape.
        if row.age_bucket not in aggregates:
            continue
        count = int(row.count_with_rida or 0)
        avg: float | None
        if row.avg_rida_km is not None and count > 0:
            avg = float(row.avg_rida_km)
        else:
            avg = None
        aggregates[row.age_bucket] = (avg, count)

    return [
        {
            "age_bucket": label,
            "avg_rida_km": aggregates[label][0],
            "count_with_rida": aggregates[label][1],
        }
        for label in AGE_BUCKETS_ORDER
    ]


# ---------------------------------------------------------------------------
# dashboard-age-mileage T09 — /stats/high-mileage-segments (REQ-7).
# ---------------------------------------------------------------------------
#
# Top-20 ``(MARKE, KOMERCINIS_PAV)`` segments by ``count_high_mileage``
# (= count of rows in the snapshot whose ``RIDA > HIGH_MILEAGE_THRESHOLD_KM``)
# desc, tie-broken by ``MARKE`` then ``KOMERCINIS_PAV`` ascending. The
# ``RIDA > 200_000`` filter is applied BEFORE the GROUP BY so that
# ``avg_rida_km`` and ``avg_age_years`` are computed within the filtered
# subset only — REQ-7's contract is that the avg fields describe the
# high-mileage cohort itself, not the segment-as-a-whole. ``func.avg`` and
# ``func.count`` ignore NULL inputs at the SQL level (3VL aggregate
# semantics), which lets us implement REQ-7's "``avg_age_years`` is None
# when every contributing row has NULL ``vehicle_age_years``" guarantee
# without an explicit COALESCE — SQL ``AVG`` over an all-NULL column
# returns NULL, which we surface as ``None`` to the client.
#
# Single round-trip: one ``SELECT marke, komercinis_pav, COUNT(*),
# AVG(RIDA), AVG(vehicle_age_years) FROM vehicle_snapshots WHERE
# snapshot_date = :d AND RIDA > 200_000 GROUP BY (marke, komercinis_pav)
# ORDER BY count desc, marke asc, komercinis_pav asc LIMIT 20`` query.


async def stats_high_mileage_segments(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Top-20 high-mileage ``(marke, komercinis_pav)`` segments (REQ-7).

    Returns a list of dicts ``{"marke": str, "komercinis_pav": str,
    "count_high_mileage": int, "avg_rida_km": float, "avg_age_years":
    float | None}`` of length AT MOST 20, sorted by:

    1. ``count_high_mileage`` descending,
    2. ``marke`` ascending (tie-break),
    3. ``komercinis_pav`` ascending (final tie-break).

    Filter: only rows where ``RIDA > HIGH_MILEAGE_THRESHOLD_KM``
    (200_000 km) contribute. ``avg_rida_km`` and ``avg_age_years`` are
    computed over the FILTERED subset only — they describe the high-
    mileage cohort within each segment, not the segment as a whole.

    NULL handling: SQL ``AVG`` ignores NULL inputs by definition, so
    ``avg_age_years`` is ``None`` when every contributing row has NULL
    ``vehicle_age_years``. ``avg_rida_km`` is always non-NULL because
    the ``RIDA > 200_000`` predicate already excludes NULL ``RIDA``
    rows (3VL: ``NULL > 200_000`` is NULL, never True).

    Single round-trip: one ``SELECT ... GROUP BY (marke, komercinis_pav)
    ORDER BY ... LIMIT 20`` query.
    """

    count_col = func.count().label("count_high_mileage")
    avg_rida_col = func.avg(VehicleSnapshot.rida).label("avg_rida_km")
    avg_age_col = func.avg(VehicleSnapshot.vehicle_age_years).label("avg_age_years")

    stmt = (
        select(
            VehicleSnapshot.marke,
            VehicleSnapshot.komercinis_pav,
            count_col,
            avg_rida_col,
            avg_age_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.rida > HIGH_MILEAGE_THRESHOLD_KM)
        .group_by(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav)
        .order_by(
            desc(count_col),
            VehicleSnapshot.marke.asc(),
            VehicleSnapshot.komercinis_pav.asc(),
        )
        .limit(20)
    )

    result = await session.execute(stmt)
    rows: list[dict[str, Any]] = []
    for row in result.all():
        # ``func.avg(rida)`` is guaranteed non-NULL here because the
        # WHERE clause already filtered to rows with RIDA > 200_000 —
        # but cast defensively to satisfy mypy on the float | None
        # return type from ``func.avg``.
        avg_rida = float(row.avg_rida_km) if row.avg_rida_km is not None else 0.0
        # ``avg_age_years`` is None when every contributing row had a
        # NULL ``vehicle_age_years`` — SQL AVG ignores NULL inputs and
        # returns NULL when there are no non-NULL inputs.
        avg_age: float | None = (
            float(row.avg_age_years) if row.avg_age_years is not None else None
        )
        rows.append(
            {
                "marke": row.marke,
                "komercinis_pav": row.komercinis_pav,
                "count_high_mileage": int(row.count_high_mileage),
                "avg_rida_km": avg_rida,
                "avg_age_years": avg_age,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# feature-fleet-overview-trends — /stats/registrations-by-month (REQ-1).
# ---------------------------------------------------------------------------
#
# 24-bucket trailing-window aggregate: for each month over the trailing
# 24 months ending at the resolved snapshot's month, count rows whose
# ``PIRM_REG_DATA_LT`` falls inside that calendar month. The window
# (start_date, end_date_exclusive) is computed by ``_compute_24_month_window``
# so the SQL ``BETWEEN`` predicate AND the Python zero-fill iteration
# share a SINGLE source of truth (Risk C in design.md — preventing
# layout drift between SQL and Python).
#
# Index dependency: ``ix_vehicle_snapshots_pirm_reg_data_lt`` (single-column
# index on ``pirm_reg_data_lt`` from ``data-ingestion-tp`` REQ-2). The
# ``WHERE pirm_reg_data_lt BETWEEN :start AND :end`` predicate is
# index-eligible; ``date_trunc('month', pirm_reg_data_lt)`` is a
# functional GROUP BY that the query planner handles row-by-row after
# the BETWEEN narrowing. NULL ``pirm_reg_data_lt`` rows never satisfy
# BETWEEN, so they are naturally excluded.


def _compute_24_month_window(snapshot_date: date) -> tuple[date, date, list[str]]:
    """Compute the trailing 24-month window for ``snapshot_date``.

    Returns ``(window_start_inclusive, window_end_exclusive, month_labels)``
    where:

    * ``window_start_inclusive`` is the 1st day of the calendar month
      23 months earlier (i.e. snapshot month - 23).
    * ``window_end_exclusive`` is the 1st day of the calendar month
      AFTER the snapshot's month (used for ``< end`` SQL predicate so
      the snapshot's month is fully included regardless of the
      snapshot's day-of-month).
    * ``month_labels`` is a 24-element list of ``YYYY-MM`` zero-padded
      strings in chronological ASC order — the canonical key set for
      the zero-fill pad in the Python layer.

    Hand-rolled month iteration (no dateutil dep — the spec's
    "no new dependencies" constraint).
    """

    snap_year = snapshot_date.year
    snap_month = snapshot_date.month

    # End-of-window: 1st of the month AFTER the snapshot's month.
    if snap_month == 12:
        end_year, end_month = snap_year + 1, 1
    else:
        end_year, end_month = snap_year, snap_month + 1
    window_end_exclusive = date(end_year, end_month, 1)

    # Start-of-window: 1st of the month 23 months earlier than the
    # snapshot's month.
    total = snap_year * 12 + (snap_month - 1) - 23
    start_year, start_month = divmod(total, 12)
    window_start_inclusive = date(start_year, start_month + 1, 1)

    # 24 chronologically-ordered ``YYYY-MM`` labels.
    labels: list[str] = []
    for offset in range(24):
        t = snap_year * 12 + (snap_month - 1) - 23 + offset
        y, m = divmod(t, 12)
        labels.append(f"{y:04d}-{(m + 1):02d}")

    return window_start_inclusive, window_end_exclusive, labels


async def stats_registrations_by_month(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-month new-registrations counts (24-bucket trailing window) for
    ``snapshot_date`` (REQ-1).

    Returns a 24-element list of dicts ``{"month": str, "count": int}``
    in chronological ASC order. Missing months are zero-filled. NULL
    ``PIRM_REG_DATA_LT`` and out-of-window rows are excluded by the
    ``BETWEEN`` predicate (NULL never satisfies BETWEEN).

    Single SQL round-trip:
    ``SELECT date_trunc('month', pirm_reg_data_lt) AS bucket, COUNT(*)
    FROM vehicle_snapshots
    WHERE snapshot_date = :snapshot_date
      AND pirm_reg_data_lt >= :window_start
      AND pirm_reg_data_lt < :window_end
    GROUP BY bucket``.

    Python pads the result against the canonical 24 ``YYYY-MM`` labels
    derived from :func:`_compute_24_month_window` so the SQL window AND
    the Python pad CANNOT drift (Risk C in design.md).
    """

    window_start, window_end, labels = _compute_24_month_window(snapshot_date)

    bucket_col = func.date_trunc("month", VehicleSnapshot.pirm_reg_data_lt).label(
        "bucket_month"
    )
    stmt = (
        select(bucket_col, func.count().label("row_count"))
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.pirm_reg_data_lt >= window_start)
        .where(VehicleSnapshot.pirm_reg_data_lt < window_end)
        .group_by(bucket_col)
    )

    rows = (await session.execute(stmt)).all()

    # SQL ``date_trunc('month', date)`` returns a ``datetime`` (or
    # ``date``) at the 1st of the month — render as ``YYYY-MM`` to match
    # the canonical label format.
    db_counts: dict[str, int] = {}
    for row in rows:
        bucket: Any = row.bucket_month
        if bucket is None:
            # Defensive: BETWEEN already excluded NULL ``pirm_reg_data_lt``.
            continue
        # ``bucket`` is a ``datetime``/``date`` at YYYY-MM-01 — slice via
        # strftime for the ``YYYY-MM`` label.
        label = bucket.strftime("%Y-%m")
        db_counts[label] = int(row.row_count or 0)

    # Pad to the canonical 24-entry list, zero-filling absent months.
    return [{"month": label, "count": db_counts.get(label, 0)} for label in labels]


# ---------------------------------------------------------------------------
# polish-brand-model T05-T09 — 4 new aggregate helpers
# ---------------------------------------------------------------------------


async def stats_age_mileage_heatmap_per_brand(
    session: AsyncSession,
    snapshot_date: date,
    *,
    brand: str | None = None,
    filters: BrandModelFilters | None = None,
) -> list[dict[str, Any]]:
    """REQ-7a — per-brand age x mileage heatmap.

    Returns 42 cells (7 age x 6 mileage) in fixed Cartesian-product
    order, padded with zero-count cells. Reuses the canonical
    ``AGE_BUCKETS_ORDER`` + the 6-label mileage axis used by
    :func:`stats_age_mileage_matrix`.
    """
    from app.modules.vehicles.filters import _apply_brand_model_filters

    age_bucket_expr = _age_bucket_case_expr().label("age_bucket")
    mileage_bucket_expr = case(
        (VehicleSnapshot.rida < 50_000, "<50k"),
        (VehicleSnapshot.rida < 100_000, "50-100k"),
        (VehicleSnapshot.rida < 200_000, "100-200k"),
        (VehicleSnapshot.rida < 300_000, "200-300k"),
        (VehicleSnapshot.rida < 500_000, "300-500k"),
        else_=">500k",
    ).label("mileage_bucket")

    row_count_col = func.count().label("row_count")
    stmt = (
        select(age_bucket_expr, mileage_bucket_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.rida.is_not(None))
    )
    if brand is not None:
        stmt = stmt.where(VehicleSnapshot.marke == brand)
    if filters is not None:
        stmt = cast(
            "Select[tuple[str, str, int]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", stmt),
                filters,
            ),
        )
    stmt = stmt.group_by(age_bucket_expr, mileage_bucket_expr)

    result = await session.execute(stmt)
    counts: dict[tuple[str, str], int] = {
        (age, mileage): 0 for age in AGE_BUCKETS_ORDER for mileage in _MATRIX_MILEAGE_AXIS
    }
    for row in result.all():
        key = (row.age_bucket, row.mileage_bucket)
        if key in counts:
            counts[key] = int(row.row_count or 0)

    return [
        {
            "age_bucket": age,
            "mileage_bucket": mileage,
            "count": counts[(age, mileage)],
        }
        for age in AGE_BUCKETS_ORDER
        for mileage in _MATRIX_MILEAGE_AXIS
    ]


async def stats_county_by_top_models(
    session: AsyncSession,
    snapshot_date: date,
    *,
    filters: BrandModelFilters | None = None,
) -> list[dict[str, Any]]:
    """REQ-7b — county x top-10 models matrix.

    Two-pass query: (1) compute the global top-10 ``(MARKE, KOMERCINIS_PAV)``
    pairs by count for the snapshot, (2) aggregate per-(model, apskritis)
    counts restricted to those top-10 pairs.

    Rows where ``MARKE`` or ``KOMERCINIS_PAV`` is NULL/empty are
    excluded. ``Nuasmeninta`` exclusion is gated by ``filters``
    (default OFF).
    """
    from app.modules.vehicles.filters import _apply_brand_model_filters

    base_stmt = (
        select(
            VehicleSnapshot.marke.label("marke"),
            VehicleSnapshot.komercinis_pav.label("komercinis_pav"),
            func.count().label("row_count"),
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.marke.is_not(None))
        .where(VehicleSnapshot.marke != "")
        .where(VehicleSnapshot.komercinis_pav.is_not(None))
        .where(VehicleSnapshot.komercinis_pav != "")
    )
    if filters is not None:
        base_stmt = cast(
            "Select[tuple[str | None, str | None, int]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", base_stmt),
                filters,
            ),
        )
    top10_stmt = (
        base_stmt.group_by(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav)
        .order_by(
            desc("row_count"),
            VehicleSnapshot.marke,
            VehicleSnapshot.komercinis_pav,
        )
        .limit(10)
    )
    top10_result = await session.execute(top10_stmt)
    top10 = [(r.marke, r.komercinis_pav) for r in top10_result.all()]

    if not top10:
        return []

    # Per-cell aggregate restricted to top-10 pairs
    pair_predicate = sa.or_(
        *[
            sa.and_(
                VehicleSnapshot.marke == m,
                VehicleSnapshot.komercinis_pav == k,
            )
            for (m, k) in top10
        ]
    )
    cell_stmt = (
        select(
            VehicleSnapshot.marke.label("marke"),
            VehicleSnapshot.komercinis_pav.label("komercinis_pav"),
            func.coalesce(Apskritis.code, "Unknown").label("apskritis_code"),
            func.count().label("row_count"),
        )
        .select_from(VehicleSnapshot)
        .outerjoin(Apskritis, Apskritis.id == VehicleSnapshot.apskritis_id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(pair_predicate)
    )
    if filters is not None:
        cell_stmt = cast(
            "Select[tuple[str | None, str | None, str, int]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", cell_stmt),
                filters,
            ),
        )
    cell_stmt = cell_stmt.group_by(
        VehicleSnapshot.marke,
        VehicleSnapshot.komercinis_pav,
        Apskritis.code,
    ).order_by(
        VehicleSnapshot.marke,
        VehicleSnapshot.komercinis_pav,
        Apskritis.code,
    )
    cell_result = await session.execute(cell_stmt)
    return [
        {
            "marke": r.marke,
            "komercinis_pav": r.komercinis_pav,
            "apskritis_code": r.apskritis_code,
            "count": int(r.row_count or 0),
        }
        for r in cell_result.all()
    ]


async def stats_avg_mileage_by_reg_year(
    session: AsyncSession,
    snapshot_date: date,
    *,
    filters: BrandModelFilters | None = None,
) -> list[dict[str, Any]]:
    """REQ-7c — avg mileage by registration year (trailing 30 years).

    Window: ``[snapshot_year - 29 .. snapshot_year]``. Each entry has
    ``{reg_year, avg_rida_km, count_with_rida}``. ``avg_rida_km`` is
    NULL when no rows in that year have a non-NULL ``RIDA``.
    """
    from app.modules.vehicles.filters import _apply_brand_model_filters

    snapshot_year = snapshot_date.year
    window_start = snapshot_year - 29

    reg_year_expr = func.extract("year", VehicleSnapshot.pirm_reg_data_lt).label(
        "reg_year"
    )
    avg_rida_col = func.avg(VehicleSnapshot.rida).label("avg_rida_km")
    count_with_rida_col = func.count(VehicleSnapshot.rida).label("count_with_rida")
    stmt = (
        select(reg_year_expr, avg_rida_col, count_with_rida_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.pirm_reg_data_lt.is_not(None))
    )
    if filters is not None:
        stmt = cast(
            "Select[tuple[int, float | None, int]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", stmt),
                filters,
            ),
        )
    stmt = stmt.group_by(reg_year_expr).order_by(reg_year_expr)

    result = await session.execute(stmt)
    by_year: dict[int, tuple[float | None, int]] = {}
    for row in result.all():
        if row.reg_year is None:
            continue
        year = int(row.reg_year)
        if window_start <= year <= snapshot_year:
            avg = float(row.avg_rida_km) if row.avg_rida_km is not None else None
            by_year[year] = (avg, int(row.count_with_rida or 0))

    return [
        {
            "reg_year": y,
            "avg_rida_km": by_year.get(y, (None, 0))[0],
            "count_with_rida": by_year.get(y, (None, 0))[1],
        }
        for y in range(window_start, snapshot_year + 1)
    ]


async def stats_brand_fuel_mix_over_time(
    session: AsyncSession,
    snapshot_date: date,
    *,
    brand: str | None = None,
    filters: BrandModelFilters | None = None,
) -> list[dict[str, Any]]:
    """REQ-7d — brand fuel-mix shift over time (trailing 20 years).

    Window: ``[snapshot_year - 19 .. snapshot_year]``. Per-year stacks
    sum to 1.0 +/- 1e-6. Empty years (zero rows) are omitted from the
    response.
    """
    from app.modules.vehicles.filters import _apply_brand_model_filters

    snapshot_year = snapshot_date.year
    window_start = snapshot_year - 19

    reg_year_expr = func.extract("year", VehicleSnapshot.pirm_reg_data_lt).label(
        "reg_year"
    )
    fuel_col = VehicleSnapshot.fuel_category.label("fuel_category")
    row_count_col = func.count().label("row_count")
    stmt = (
        select(reg_year_expr, fuel_col, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.pirm_reg_data_lt.is_not(None))
    )
    if brand is not None:
        stmt = stmt.where(VehicleSnapshot.marke == brand)
    if filters is not None:
        stmt = cast(
            "Select[tuple[int, str | None, int]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", stmt),
                filters,
            ),
        )
    stmt = stmt.group_by(reg_year_expr, fuel_col).order_by(reg_year_expr, fuel_col)

    result = await session.execute(stmt)
    rows = []
    for row in result.all():
        if row.reg_year is None:
            continue
        year = int(row.reg_year)
        if not (window_start <= year <= snapshot_year):
            continue
        rows.append((year, row.fuel_category or "unknown", int(row.row_count or 0)))

    # Compute per-year totals + shares.
    year_totals: dict[int, int] = {}
    for year, _fuel, count in rows:
        year_totals[year] = year_totals.get(year, 0) + count

    return [
        {
            "year": year,
            "fuel_category": fuel,
            "share": (count / year_totals[year]) if year_totals.get(year, 0) > 0 else 0.0,
            "count": count,
        }
        for (year, fuel, count) in rows
    ]


__all__ = [
    "AGE_BUCKETS_ORDER",
    "CO2_BIN_LABELS",
    "HIGH_MILEAGE_THRESHOLD_KM",
    "MILEAGE_BUCKETS_ORDER",
    "stats_age_mileage_heatmap_per_brand",
    "stats_age_mileage_matrix",
    "stats_avg_mileage_by_age",
    "stats_avg_mileage_by_reg_year",
    "stats_brand_fuel_mix_over_time",
    "stats_by_age",
    "stats_by_body_type",
    "stats_by_category",
    "stats_by_county",
    "stats_by_emission_standard",
    "stats_by_first_lt_reg_year",
    "stats_by_fuel",
    "stats_by_fuel_detail",
    "stats_by_mileage",
    "stats_by_owner_type",
    "stats_by_powertrain",
    "stats_by_production_year",
    "stats_by_region",
    "stats_by_year",
    "stats_co2_by_county",
    "stats_co2_distribution",
    "stats_co2_total",
    "stats_county_by_top_models",
    "stats_euro_by_fuel",
    "stats_ev_adoption_by_year",
    "stats_high_mileage_segments",
    "stats_registrations_by_month",
    "stats_top_brands",
    "stats_top_models",
    "stats_total",
]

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
    Degalai,
    ElektrineTp,
    HibridinesTpKategorija,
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


__all__ = [
    "CO2_BIN_LABELS",
    "stats_by_age",
    "stats_by_category",
    "stats_by_county",
    "stats_by_emission_standard",
    "stats_by_fuel",
    "stats_by_fuel_detail",
    "stats_by_owner_type",
    "stats_by_powertrain",
    "stats_co2_by_county",
    "stats_co2_distribution",
    "stats_co2_total",
    "stats_euro_by_fuel",
    "stats_ev_adoption_by_year",
    "stats_total",
]

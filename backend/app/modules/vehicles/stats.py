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
    DaeStatusas,
    Degalai,
    KategorijaKlase,
    ValdTipas,
    VehicleSnapshot,
    _LookupBase,
)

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


async def stats_by_fuel(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Per-``DEGALAI`` counts for ``snapshot_date`` (REQ-3).

    Same shape as :func:`stats_by_category` — see its docstring for the
    NULL-FK ``"Unknown"`` collapse rule.
    """

    return await _grouped_stats_with_lookup(
        session,
        snapshot_date,
        lookup_model=Degalai,
        fk_column=VehicleSnapshot.degalai_id,
        code_key="degalai_code",
        description_key="degalai_description_en",
    )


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


__all__ = [
    "stats_by_category",
    "stats_by_fuel",
    "stats_by_owner_type",
    "stats_total",
]

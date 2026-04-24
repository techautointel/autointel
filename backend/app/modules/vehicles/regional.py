"""Regional Distribution dashboard SQL helpers (``dashboard-regional``).

Module-internal stats helpers behind the
``GET /api/v1/vehicles/stats/regional/*`` and
``GET /api/v1/vehicles/stats/region/{region_code}/*`` HTTP surfaces
(``dashboard-regional`` REQ-1 .. REQ-5).

Lives next to :mod:`stats` rather than absorbing into it because the
fleet-overview / brand-model dashboards already crowd ``stats.py`` past
2000 lines, and the Regional surface introduces its own
granularity-discriminated shape (``region_code`` /
``region_description_en`` keyed by either ``apskritis`` or
``savivaldybe``) that is distinct from the legacy
``apskritis_code``-only envelope. Keeping the new helpers in their own
module preserves the single-responsibility shape of ``stats.py``.

T01 ships :func:`stats_by_region` (REQ-1 — county granularity). T04
adds municipality dispatch + the existing function will branch on the
``granularity`` argument; T05-T07 layer the remaining 3 helpers.

All helpers accept a SQLAlchemy ``AsyncSession`` and a
``snapshot_date`` already resolved by the caller via
``services.resolve_snapshot_date``. The route layer owns the empty-DB
404 contract; helpers return empty lists / zero counts for missing
snapshots without raising.

Round-trip count: 1 query per helper — single ``SELECT ... GROUP BY``
against ``vehicle_snapshots`` joined to its lookup table. Mirrors the
performance shape established by :mod:`stats` (single round-trip per
endpoint preserves the spec's <1s p95 target at 2.4M rows).

Import discipline: this module MAY import :mod:`models` and stdlib /
SQLAlchemy types, but MUST NOT import :mod:`routes` or :mod:`services`
(circular). The route layer composes the two halves: it resolves the
date via :func:`services.resolve_snapshot_date` and then calls the
matching :mod:`regional` helper.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import Integer, case, desc, exists, func, select

from app.modules.vehicles.models import (
    Apskritis,
    ElektrineTp,
    ValdTipas,
    VehicleSnapshot,
)
from app.modules.vehicles.services import (
    URBAN_MUNICIPALITIES,
    _classify_origin_bloc,
)

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy.ext.asyncio import AsyncSession


async def stats_by_region(
    session: AsyncSession,
    snapshot_date: date,
    *,
    granularity: str = "county",
) -> list[dict[str, Any]]:
    """Per-region counts for ``snapshot_date`` (REQ-1 / REQ-2).

    Returns a list of dicts ``{"region_code": str,
    "region_description_en": str | None, "count": int}`` sorted by
    ``count`` desc. Rows with NULL region FK aggregate into a single
    ``{"region_code": "Unknown", "region_description_en": None, "count":
    N}`` entry — only included when N > 0.

    Regions present in the lookup table but with zero rows in this
    snapshot are OMITTED from the response (the LEFT JOIN is rooted at
    ``vehicle_snapshots``, so empty regions never produce a row in the
    GROUP BY result). Mirrors :func:`stats.stats_by_county`'s NULL-bucket
    rule verbatim.

    Granularity dispatch:

    * ``"county"`` → LEFT JOIN through :class:`Apskritis` (10 buckets,
      ``apskritis.code`` + ``apskritis.description_en``).
    * ``"municipality"`` → GROUP BY :attr:`VehicleSnapshot.savivaldybe`
      directly (60 buckets in production data; the source CSV stores
      municipality as a free-text string, NOT a lookup-FK like
      ``apskritis_id``, so there is no table to join against and
      ``region_description_en`` is always ``None`` on this path).
    """

    if granularity == "county":
        return await _stats_by_region_county(session, snapshot_date)
    if granularity == "municipality":
        return await _stats_by_region_municipality(session, snapshot_date)
    # Defensive: route layer's ``Literal["county", "municipality"]``
    # annotation already 422s any other value before reaching the helper,
    # but failing loudly here protects internal callers (T05+).
    raise ValueError(
        f"unsupported granularity {granularity!r} (must be 'county' or 'municipality')"
    )


async def _stats_by_region_county(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """County (``apskritis``) granularity — LEFT JOIN against the lookup table."""

    # Label as ``row_count`` (NOT ``count``) so the named-tuple attribute
    # access doesn't collide with the row's built-in ``.count()`` method
    # — same precedent as :func:`stats._grouped_stats_with_lookup`.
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
        .group_by(Apskritis.code, Apskritis.description_en)
        .order_by(desc(row_count_col))
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        # NULL ``code`` (i.e. the LEFT-JOIN-preserved NULL-FK rows) →
        # collapse into the ``"Unknown"`` bucket. The GROUP BY produces
        # at most one such row (NULL groups together in SQL), so we can
        # rewrite it in place without further aggregation. Mirrors
        # :func:`stats._grouped_stats_with_lookup`'s NULL-bucket rule
        # verbatim.
        bucket_count = int(row.row_count or 0)
        if row.code is None:
            items.append(
                {
                    "region_code": "Unknown",
                    "region_description_en": None,
                    "count": bucket_count,
                }
            )
        else:
            items.append(
                {
                    "region_code": row.code,
                    "region_description_en": row.description_en,
                    "count": bucket_count,
                }
            )
    return items


async def _stats_by_region_municipality(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Municipality (``savivaldybe``) granularity — GROUP BY string column.

    Unlike :func:`_stats_by_region_county`, ``savivaldybe`` is stored on
    :class:`VehicleSnapshot` as a free-text ``String`` column rather than
    a lookup-FK, so there is no table to join against and the per-bucket
    ``region_description_en`` field is always ``None``. NULL rows
    aggregate into a single ``"Unknown"`` bucket only when present.
    """

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            VehicleSnapshot.savivaldybe.label("code"),
            row_count_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(VehicleSnapshot.savivaldybe)
        .order_by(desc(row_count_col))
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        bucket_count = int(row.row_count or 0)
        if row.code is None:
            items.append(
                {
                    "region_code": "Unknown",
                    "region_description_en": None,
                    "count": bucket_count,
                }
            )
        else:
            items.append(
                {
                    "region_code": row.code,
                    "region_description_en": None,
                    "count": bucket_count,
                }
            )
    return items


async def stats_by_region_composition(
    session: AsyncSession,
    snapshot_date: date,
    *,
    granularity: str = "county",
) -> list[dict[str, Any]]:
    """Per-region composition aggregates for ``snapshot_date`` (REQ-5).

    Returns a list of dicts ``{"region_code": str, "region_description_en":
    str | None, "total": int, "juridinis": int, "juridinis_pct": float,
    "avg_vehicle_age_years": float | None}`` in ``region_code`` ascending
    order. Single ``GROUP BY region_code`` with conditional aggregates —
    no N+1 fan-out — feeds the two regional ranking widgets
    (corporate-concentration + avg-age) in one round-trip.

    Aggregate semantics:

    * ``total`` = ``COUNT(*)`` over the bucket (always ≥ 1; the GROUP BY
      never emits a zero-row bucket).
    * ``juridinis`` = count of rows whose ``vald_tipas.code`` is the
      string literal ``"Juridinis"`` (LEFT JOIN against
      :class:`ValdTipas`; rows with NULL ``vald_tipas_id`` contribute 0).
    * ``juridinis_pct`` = ``round(juridinis / total, 4)``; ``0.0`` when
      ``total == 0`` (defensive — see above).
    * ``avg_vehicle_age_years`` = ``AVG(vehicle_age_years)`` over rows
      with non-NULL ``vehicle_age_years``; ``None`` when no such rows
      exist in the bucket.

    NULL-region buckets (rows with NULL ``apskritis_id`` /
    ``savivaldybe``) collapse into a single ``"Unknown"`` entry — only
    emitted when the bucket has ≥ 1 row. ``region_description_en`` is
    ``None`` for the ``"Unknown"`` bucket and for the entire
    municipality dispatch path (no lookup table behind ``savivaldybe``).
    """

    if granularity == "county":
        return await _stats_by_region_composition_county(session, snapshot_date)
    if granularity == "municipality":
        return await _stats_by_region_composition_municipality(session, snapshot_date)
    raise ValueError(
        f"unsupported granularity {granularity!r} (must be 'county' or 'municipality')"
    )


def _juridinis_pct(juridinis: int, total: int) -> float:
    """Server-side display rounding for the corporate-concentration ratio.

    Returns ``round(juridinis / total, 4)`` (0.0..1.0). Returns ``0.0``
    when ``total == 0`` (REQ-5 acceptance edge case — cannot happen for
    buckets emitted by the GROUP BY since they always carry ≥ 1 row,
    but the contract is explicit).
    """
    if total == 0:
        return 0.0
    return round(juridinis / total, 4)


async def _stats_by_region_composition_county(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """County granularity — LEFT JOIN ``apskritis`` + ``vald_tipas``."""

    total_col = func.count().label("total")
    # Conditional sum: only count rows where the joined ``vald_tipas.code``
    # is the literal string ``"Juridinis"``. NULL ``vald_tipas`` rows
    # (no FK match) fall through the ELSE branch and contribute 0.
    juridinis_col = func.sum(case((ValdTipas.code == "Juridinis", 1), else_=0)).label(
        "juridinis"
    )
    avg_age_col = func.avg(VehicleSnapshot.vehicle_age_years).label("avg_age")

    stmt = (
        select(
            Apskritis.code.label("code"),
            Apskritis.description_en.label("description_en"),
            total_col,
            juridinis_col,
            avg_age_col,
        )
        .select_from(VehicleSnapshot)
        .outerjoin(Apskritis, VehicleSnapshot.apskritis_id == Apskritis.id)
        .outerjoin(ValdTipas, VehicleSnapshot.vald_tipas_id == ValdTipas.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(Apskritis.code, Apskritis.description_en)
        .order_by(Apskritis.code.asc())
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        total = int(row.total or 0)
        juridinis = int(row.juridinis or 0)
        avg_age = float(row.avg_age) if row.avg_age is not None else None
        if row.code is None:
            items.append(
                {
                    "region_code": "Unknown",
                    "region_description_en": None,
                    "total": total,
                    "juridinis": juridinis,
                    "juridinis_pct": _juridinis_pct(juridinis, total),
                    "avg_vehicle_age_years": avg_age,
                }
            )
        else:
            items.append(
                {
                    "region_code": row.code,
                    "region_description_en": row.description_en,
                    "total": total,
                    "juridinis": juridinis,
                    "juridinis_pct": _juridinis_pct(juridinis, total),
                    "avg_vehicle_age_years": avg_age,
                }
            )
    return items


async def _stats_by_region_composition_municipality(
    session: AsyncSession,
    snapshot_date: date,
) -> list[dict[str, Any]]:
    """Municipality granularity — GROUP BY string column + LEFT JOIN ``vald_tipas``.

    ``savivaldybe`` is stored as a free-text ``String`` column on
    :class:`VehicleSnapshot`, so ``region_description_en`` is always
    ``None`` on this dispatch path (no lookup table to source
    descriptions from). NULL ``savivaldybe`` rows collapse into the
    ``"Unknown"`` bucket only when present.
    """

    total_col = func.count().label("total")
    juridinis_col = func.sum(case((ValdTipas.code == "Juridinis", 1), else_=0)).label(
        "juridinis"
    )
    avg_age_col = func.avg(VehicleSnapshot.vehicle_age_years).label("avg_age")

    stmt = (
        select(
            VehicleSnapshot.savivaldybe.label("code"),
            total_col,
            juridinis_col,
            avg_age_col,
        )
        .outerjoin(ValdTipas, VehicleSnapshot.vald_tipas_id == ValdTipas.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(VehicleSnapshot.savivaldybe)
        .order_by(VehicleSnapshot.savivaldybe.asc())
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        total = int(row.total or 0)
        juridinis = int(row.juridinis or 0)
        avg_age = float(row.avg_age) if row.avg_age is not None else None
        if row.code is None:
            items.append(
                {
                    "region_code": "Unknown",
                    "region_description_en": None,
                    "total": total,
                    "juridinis": juridinis,
                    "juridinis_pct": _juridinis_pct(juridinis, total),
                    "avg_vehicle_age_years": avg_age,
                }
            )
        else:
            items.append(
                {
                    "region_code": row.code,
                    "region_description_en": None,
                    "total": total,
                    "juridinis": juridinis,
                    "juridinis_pct": _juridinis_pct(juridinis, total),
                    "avg_vehicle_age_years": avg_age,
                }
            )
    return items


class UnknownRegionError(LookupError):
    """Raised by :func:`stats_region_brands` when ``region_code`` is unknown.

    The route layer maps this to ``404 {"detail": "region not found"}``
    per ``dashboard-regional`` REQ-3 / REQ-4 acceptance. It is a
    :class:`LookupError` subclass so internal callers can ``except
    LookupError`` if they need a coarser handle, but the route layer
    catches the precise type to avoid swallowing unrelated lookup
    failures inside the helper.
    """


async def stats_region_brands(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], list[dict[str, Any]]]:
    """Top-10 ``MARKE`` counts within ``region_code`` (REQ-3).

    Returns a ``(granularity, items)`` tuple where ``granularity`` is
    the inferred region kind (``"county"`` or ``"municipality"``) and
    ``items`` is a list of dicts ``{"marke": str, "count": int}`` sorted
    by ``count`` desc, ≤10 entries. ``Nuasmeninta`` rows are
    pass-through — they appear as a ``"Nuasmeninta"`` brand bucket if
    they fall in the top 10, mirroring the brand-model dashboard's
    handling. Rows with NULL ``MARKE`` are excluded from the top-brands
    aggregate (the GROUP BY collapses them to a single bucket; we drop
    that bucket because the chart shows brand names, not "Unknown").

    Granularity inference (per REQ-3 + design.md): ``region_code`` is
    looked up first in ``apskritis.code``; if found, ``"county"``
    granularity wins (also wins ambiguous ties — documented). Otherwise
    we check whether any row in the snapshot's
    ``vehicle_snapshots.savivaldybe`` column equals ``region_code``;
    if so, ``"municipality"``. If neither matches, raise
    :class:`UnknownRegionError` — the route layer maps that to a 404
    ``{"detail": "region not found"}``.

    Note: ``savivaldybe`` is stored as a free-text ``String`` column on
    :class:`VehicleSnapshot` (no lookup table — see T04 notes), so the
    "exists in lookup" check is a small ``SELECT 1 FROM vehicle_snapshots
    WHERE snapshot_date=:d AND savivaldybe=:code LIMIT 1`` rather than
    a join against a Savivaldybe table.
    """

    # Step 1: lookup-then-dispatch. County wins on ambiguous ties.
    county_stmt = select(Apskritis.id).where(Apskritis.code == region_code).limit(1)
    apskritis_id = (await session.execute(county_stmt)).scalar_one_or_none()
    if apskritis_id is not None:
        items = await _stats_region_brands_county(
            session, snapshot_date, apskritis_id=apskritis_id
        )
        return "county", items

    # Municipality probe — does any row in this snapshot carry that
    # ``savivaldybe`` value? Single ``LIMIT 1`` round-trip; cheap.
    # ``VehicleSnapshot`` carries a composite PK ``(snapshot_date,
    # row_hash)`` so we cannot ``select(VehicleSnapshot.id)``; an
    # ``EXISTS`` subquery against the savivaldybe filter is the
    # idiomatic SQLAlchemy 2.x form.
    municipality_stmt = select(
        exists().where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.savivaldybe == region_code,
        )
    )
    municipality_hit = bool((await session.execute(municipality_stmt)).scalar())
    if municipality_hit:
        items = await _stats_region_brands_municipality(
            session, snapshot_date, savivaldybe=region_code
        )
        return "municipality", items

    raise UnknownRegionError(region_code)


async def _stats_region_brands_county(
    session: AsyncSession,
    snapshot_date: date,
    *,
    apskritis_id: int,
) -> list[dict[str, Any]]:
    """County branch — filter rows by ``apskritis_id``, GROUP BY ``marke``."""

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            VehicleSnapshot.marke.label("marke"),
            row_count_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.apskritis_id == apskritis_id)
        .where(VehicleSnapshot.marke.is_not(None))
        .group_by(VehicleSnapshot.marke)
        .order_by(desc(row_count_col))
        .limit(10)
    )

    result = await session.execute(stmt)
    return [
        {"marke": row.marke, "count": int(row.row_count or 0)} for row in result.all()
    ]


async def _stats_region_brands_municipality(
    session: AsyncSession,
    snapshot_date: date,
    *,
    savivaldybe: str,
) -> list[dict[str, Any]]:
    """Municipality branch — filter rows by free-text ``savivaldybe``."""

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            VehicleSnapshot.marke.label("marke"),
            row_count_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.savivaldybe == savivaldybe)
        .where(VehicleSnapshot.marke.is_not(None))
        .group_by(VehicleSnapshot.marke)
        .order_by(desc(row_count_col))
        .limit(10)
    )

    result = await session.execute(stmt)
    return [
        {"marke": row.marke, "count": int(row.row_count or 0)} for row in result.all()
    ]


async def stats_region_composition(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], dict[str, Any]]:
    """Per-region composition aggregates for ``region_code`` (REQ-4).

    Returns a ``(granularity, composition)`` tuple where ``granularity``
    is the inferred region kind (``"county"`` or ``"municipality"``) and
    ``composition`` is a dict carrying:

    * ``urban_rural``: ``{"urban": int, "rural": int}`` — urban = rows
      whose ``savivaldybe`` is a member of :data:`URBAN_MUNICIPALITIES`;
      rural = everything else.
    * ``owner_type``: ``{"fizinis": int, "juridinis": int, "unknown": int}``
      — counts by ``vald_tipas.code``; ``unknown`` counts rows with NULL
      ``vald_tipas_id``.
    * ``avg_vehicle_age_years``: ``float | None`` — ``AVG(vehicle_age_years)``
      over rows with non-NULL ``vehicle_age_years``; ``None`` when no
      such rows exist in the region.

    Granularity inference (mirrors :func:`stats_region_brands`): looks
    up ``region_code`` in :class:`Apskritis.code` first; if found, the
    county branch sums urban/rural across the snapshot rows in that
    county by classifying each row's ``savivaldybe`` against
    :data:`URBAN_MUNICIPALITIES`. Otherwise we probe whether any row in
    the snapshot has ``savivaldybe == region_code``; if so, the
    municipality branch classifies the WHOLE region as urban (when the
    code is in :data:`URBAN_MUNICIPALITIES`) or rural. Neither lookup
    matches → :class:`UnknownRegionError` (route layer maps to 404).

    County wins on ambiguous ties — same contract as
    :func:`stats_region_brands`.

    Single round-trip per branch: one ``SELECT`` aggregating all four
    facets (urban-count, juridinis-count, fizinis-count, unknown-count,
    avg_age) via conditional sums + ``AVG``.
    """

    # Step 1: lookup-then-dispatch. County wins on ambiguous ties (same
    # rule as :func:`stats_region_brands`).
    county_stmt = select(Apskritis.id).where(Apskritis.code == region_code).limit(1)
    apskritis_id = (await session.execute(county_stmt)).scalar_one_or_none()
    if apskritis_id is not None:
        composition = await _stats_region_composition_county(
            session, snapshot_date, apskritis_id=apskritis_id
        )
        return "county", composition

    municipality_stmt = select(
        exists().where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.savivaldybe == region_code,
        )
    )
    municipality_hit = bool((await session.execute(municipality_stmt)).scalar())
    if municipality_hit:
        composition = await _stats_region_composition_municipality(
            session, snapshot_date, savivaldybe=region_code
        )
        return "municipality", composition

    raise UnknownRegionError(region_code)


async def _stats_region_composition_county(
    session: AsyncSession,
    snapshot_date: date,
    *,
    apskritis_id: int,
) -> dict[str, Any]:
    """County branch — sum urban/rural across the county's rows.

    Single ``SELECT`` over rows filtered by ``apskritis_id``; uses
    conditional sums for each axis (urban, fizinis, juridinis, unknown)
    and ``AVG`` for the age. Postgres handles the
    ``savivaldybe IN (URBAN_MUNICIPALITIES)`` membership test inline —
    no Python-side per-row classification needed.
    """

    urban_col = func.sum(
        case((VehicleSnapshot.savivaldybe.in_(URBAN_MUNICIPALITIES), 1), else_=0)
    ).label("urban")
    rural_col = func.sum(
        # rural = rows with non-NULL savivaldybe NOT in the urban set
        # PLUS rows with NULL savivaldybe (no holder municipality known
        # → cannot be urban). The two-arm CASE WHEN matches the spec
        # "rural = everything else" rule verbatim.
        case(
            (VehicleSnapshot.savivaldybe.in_(URBAN_MUNICIPALITIES), 0),
            else_=1,
        )
    ).label("rural")
    fizinis_col = func.sum(case((ValdTipas.code == "Fizinis", 1), else_=0)).label(
        "fizinis"
    )
    juridinis_col = func.sum(case((ValdTipas.code == "Juridinis", 1), else_=0)).label(
        "juridinis"
    )
    # ``unknown`` counts rows with NULL vald_tipas_id — i.e. the LEFT
    # JOIN returned NULL on ValdTipas.code (no FK match). Use an IS NULL
    # test on the *FK column* (not the joined code) to avoid catching
    # rows where the FK exists but the lookup row's code is unexpectedly
    # NULL.
    unknown_col = func.sum(
        case((VehicleSnapshot.vald_tipas_id.is_(None), 1), else_=0)
    ).label("unknown")
    avg_age_col = func.avg(VehicleSnapshot.vehicle_age_years).label("avg_age")

    stmt = (
        select(
            urban_col,
            rural_col,
            fizinis_col,
            juridinis_col,
            unknown_col,
            avg_age_col,
        )
        .select_from(VehicleSnapshot)
        .outerjoin(ValdTipas, VehicleSnapshot.vald_tipas_id == ValdTipas.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.apskritis_id == apskritis_id)
    )

    row = (await session.execute(stmt)).one()
    return _materialise_composition_row(row)


async def _stats_region_composition_municipality(
    session: AsyncSession,
    snapshot_date: date,
    *,
    savivaldybe: str,
) -> dict[str, Any]:
    """Municipality branch — classify the whole region as urban or rural.

    A municipality is either fully in :data:`URBAN_MUNICIPALITIES`
    (urban) or fully out of it (rural); there is no per-row variation.
    We evaluate the membership once in Python and pass it to a single
    aggregate ``SELECT`` over rows filtered by ``savivaldybe`` —
    cheaper than running a SQL membership test per row.
    """

    is_urban = savivaldybe in URBAN_MUNICIPALITIES
    total_col = func.count().label("total")
    fizinis_col = func.sum(case((ValdTipas.code == "Fizinis", 1), else_=0)).label(
        "fizinis"
    )
    juridinis_col = func.sum(case((ValdTipas.code == "Juridinis", 1), else_=0)).label(
        "juridinis"
    )
    unknown_col = func.sum(
        case((VehicleSnapshot.vald_tipas_id.is_(None), 1), else_=0)
    ).label("unknown")
    avg_age_col = func.avg(VehicleSnapshot.vehicle_age_years).label("avg_age")

    stmt = (
        select(
            total_col,
            fizinis_col,
            juridinis_col,
            unknown_col,
            avg_age_col,
        )
        .select_from(VehicleSnapshot)
        .outerjoin(ValdTipas, VehicleSnapshot.vald_tipas_id == ValdTipas.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.savivaldybe == savivaldybe)
    )

    row = (await session.execute(stmt)).one()
    total = int(row.total or 0)
    fizinis = int(row.fizinis or 0)
    juridinis = int(row.juridinis or 0)
    unknown = int(row.unknown or 0)
    avg_age = float(row.avg_age) if row.avg_age is not None else None

    return {
        "urban_rural": {
            "urban": total if is_urban else 0,
            "rural": 0 if is_urban else total,
        },
        "owner_type": {
            "fizinis": fizinis,
            "juridinis": juridinis,
            "unknown": unknown,
        },
        "avg_vehicle_age_years": avg_age,
    }


def _materialise_composition_row(row: Any) -> dict[str, Any]:
    """Shape a single aggregate result-row into the response dict.

    Shared by the county branch — the municipality branch builds the
    ``urban_rural`` field directly because the urban/rural distinction
    is whole-region (the membership test is evaluated once in Python).
    """

    urban = int(row.urban or 0)
    rural = int(row.rural or 0)
    fizinis = int(row.fizinis or 0)
    juridinis = int(row.juridinis or 0)
    unknown = int(row.unknown or 0)
    avg_age = float(row.avg_age) if row.avg_age is not None else None
    return {
        "urban_rural": {"urban": urban, "rural": rural},
        "owner_type": {
            "fizinis": fizinis,
            "juridinis": juridinis,
            "unknown": unknown,
        },
        "avg_vehicle_age_years": avg_age,
    }


# ===========================================================================
# feature-regional-drilldown — 6 region-scoped drill-down helpers (REQ-1..6).
# ===========================================================================
#
# Shared region-resolution helper extracted so the 6 new helpers don't
# duplicate the county-then-municipality lookup-then-dispatch prologue.
# Returns a 4-tuple ``(granularity, apskritis_id, savivaldybe, region_name)``
# carrying enough context for every per-aspect helper (avg-age needs
# region_name; the other 5 only need granularity + the scope filter).
# Raises :class:`UnknownRegionError` when ``region_code`` matches neither
# lookup. County wins on ambiguous ties — same contract as
# :func:`stats_region_brands`.

# Age and mileage bucket SQL projection builders — kept as module-private
# constants so the SQL ``CASE`` ladders match the canonical
# ``dashboard-age-mileage`` definitions byte-for-byte. The mileage axis
# carries an ``"Unknown"`` overflow row for NULL ``RIDA`` (REQ-1
# acceptance — distinct from the global age-mileage matrix which excludes
# NULL ``RIDA`` rows).


def _region_age_bucket_expr() -> Any:
    """Mirror of :func:`stats._age_bucket_case_expr`.

    Local copy keeps ``regional.py`` decoupled from ``stats.py`` (would
    introduce a circular-import risk) while preserving the byte-exact
    label ladder. Drift is guarded by the per-task tests.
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


def _region_mileage_bucket_expr() -> Any:
    """Mileage bucket projection, including the ``"Unknown"`` NULL bucket.

    Distinct from the canonical age-mileage matrix expression in
    ``stats.py`` which filters NULL ``RIDA`` rows at the WHERE stage; the
    region-scoped helper keeps NULL rows so the spec REQ-1 ``Unknown``
    overflow row shows up in the response.
    """
    return case(
        (VehicleSnapshot.rida.is_(None), "Unknown"),
        (VehicleSnapshot.rida < 50_000, "<50k"),
        (VehicleSnapshot.rida < 100_000, "50-100k"),
        (VehicleSnapshot.rida < 200_000, "100-200k"),
        (VehicleSnapshot.rida < 300_000, "200-300k"),
        (VehicleSnapshot.rida < 500_000, "300-500k"),
        else_=">500k",
    )


_BLOC_ORDER: tuple[str, ...] = ("Domestic", "EU", "Non-EU", "Unknown")


async def _resolve_region(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], int | None, str | None, str | None]:
    """Resolve ``region_code`` to a granularity + scope filter + display name.

    Returns ``(granularity, apskritis_id, savivaldybe, region_name)``:

    * ``granularity`` — ``"county"`` or ``"municipality"``.
    * ``apskritis_id`` — set on the county branch, ``None`` on the
      municipality branch.
    * ``savivaldybe`` — the raw municipality string on the municipality
      branch, ``None`` on the county branch.
    * ``region_name`` — ``apskritis.description_en`` on the county
      branch, the raw municipality string on the municipality branch.
      Used by REQ-5's avg-age envelope.

    Raises :class:`UnknownRegionError` when ``region_code`` matches
    neither ``apskritis.code`` nor any value in the snapshot's
    ``vehicle_snapshots.savivaldybe`` column. County wins on ambiguous
    ties.
    """
    county_stmt = select(Apskritis.id, Apskritis.description_en).where(
        Apskritis.code == region_code
    )
    county_row = (await session.execute(county_stmt)).first()
    if county_row is not None:
        return "county", county_row.id, None, county_row.description_en

    municipality_stmt = select(
        exists().where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.savivaldybe == region_code,
        )
    )
    municipality_hit = bool((await session.execute(municipality_stmt)).scalar())
    if municipality_hit:
        return "municipality", None, region_code, region_code

    raise UnknownRegionError(region_code)


def _scope_clauses(
    apskritis_id: int | None,
    savivaldybe: str | None,
) -> list[Any]:
    """Build the per-region ``WHERE`` predicates for one resolved region."""
    if apskritis_id is not None:
        return [VehicleSnapshot.apskritis_id == apskritis_id]
    if savivaldybe is not None:
        return [VehicleSnapshot.savivaldybe == savivaldybe]
    # _resolve_region always sets one of the two scope axes; defensive.
    raise ValueError("_scope_clauses requires apskritis_id or savivaldybe")


async def stats_region_age_mileage(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], list[dict[str, Any]]]:
    """REQ-1: 7x6 age-by-mileage matrix scoped to ``region_code``.

    Returns ``(granularity, items)`` where ``items`` is a list of
    ``{age_bucket, mileage_bucket, count}`` dicts. Cells with zero rows
    are OMITTED — the frontend zero-fills the matrix at render time.
    NULL ``RIDA`` rows surface as a ``mileage_bucket="Unknown"`` overflow
    row.
    """
    granularity, apskritis_id, savivaldybe, _name = await _resolve_region(
        session, snapshot_date, region_code
    )

    age_expr = _region_age_bucket_expr().label("age_bucket")
    mileage_expr = _region_mileage_bucket_expr().label("mileage_bucket")
    row_count_col = func.count().label("row_count")

    stmt = (
        select(age_expr, mileage_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(*_scope_clauses(apskritis_id, savivaldybe))
        .group_by(age_expr, mileage_expr)
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        items.append(
            {
                "age_bucket": row.age_bucket,
                "mileage_bucket": row.mileage_bucket,
                "count": int(row.row_count or 0),
            }
        )
    return granularity, items


async def stats_region_fuel_mix(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], list[dict[str, Any]]]:
    """REQ-2: per-fuel-category counts scoped to ``region_code``."""
    granularity, apskritis_id, savivaldybe, _name = await _resolve_region(
        session, snapshot_date, region_code
    )

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            VehicleSnapshot.fuel_category.label("fuel_category"),
            row_count_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(*_scope_clauses(apskritis_id, savivaldybe))
        .group_by(VehicleSnapshot.fuel_category)
        .order_by(desc(row_count_col))
    )

    result = await session.execute(stmt)
    items: list[dict[str, Any]] = []
    for row in result.all():
        category = row.fuel_category if row.fuel_category is not None else "unknown"
        items.append(
            {
                "fuel_category": category,
                "count": int(row.row_count or 0),
            }
        )
    return granularity, items


async def stats_region_ev_adoption(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], list[dict[str, Any]]]:
    """REQ-3: EV adoption % per registration year, last 10 years inclusive.

    Returns ``(granularity, items)`` where ``items`` is exactly 10 rows
    in ascending year order from ``snapshot_year - 9`` to
    ``snapshot_year`` inclusive. ``ev_pct`` is ``ev_count / total``
    rounded to 4 dp, or ``0.0`` when ``total == 0``. EV predicate
    matches the global helper: ``elektrine_tp.code == 'T'``.
    """
    granularity, apskritis_id, savivaldybe, _name = await _resolve_region(
        session, snapshot_date, region_code
    )

    snapshot_year = snapshot_date.year
    window_start = snapshot_year - 9

    reg_year = (
        func.extract("year", VehicleSnapshot.pirm_reg_data_lt)
        .cast(Integer)
        .label("reg_year")
    )
    total_col = func.count().label("total")
    ev_count_col = func.count(case((ElektrineTp.code == "T", 1))).label("ev_count")

    stmt = (
        select(reg_year, total_col, ev_count_col)
        .select_from(VehicleSnapshot)
        .outerjoin(ElektrineTp, VehicleSnapshot.elektrine_tp_id == ElektrineTp.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.pirm_reg_data_lt.is_not(None))
        .where(reg_year >= window_start)
        .where(reg_year <= snapshot_year)
        .where(*_scope_clauses(apskritis_id, savivaldybe))
        .group_by(reg_year)
    )

    result = await session.execute(stmt)
    by_year: dict[int, dict[str, int]] = {}
    for row in result.all():
        year_int = int(row.reg_year)
        by_year[year_int] = {
            "ev_count": int(row.ev_count or 0),
            "total": int(row.total or 0),
        }

    items: list[dict[str, Any]] = []
    for year in range(window_start, snapshot_year + 1):
        cell = by_year.get(year, {"ev_count": 0, "total": 0})
        ev_count = cell["ev_count"]
        total = cell["total"]
        ev_pct = round(ev_count / total, 4) if total > 0 else 0.0
        items.append(
            {
                "year": year,
                "ev_pct": ev_pct,
                "ev_count": ev_count,
                "total": total,
            }
        )
    return granularity, items


async def stats_region_top_models(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], list[dict[str, Any]]]:
    """REQ-4: top-10 ``(MARKE, KOMERCINIS_PAV)`` pairs scoped to region."""
    granularity, apskritis_id, savivaldybe, _name = await _resolve_region(
        session, snapshot_date, region_code
    )

    row_count_col = func.count().label("row_count")
    stmt = (
        select(
            VehicleSnapshot.marke.label("marke"),
            VehicleSnapshot.komercinis_pav.label("komercinis_pav"),
            row_count_col,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.marke.is_not(None))
        .where(VehicleSnapshot.komercinis_pav.is_not(None))
        .where(*_scope_clauses(apskritis_id, savivaldybe))
        .group_by(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav)
        .order_by(desc(row_count_col))
        .limit(10)
    )

    result = await session.execute(stmt)
    items = [
        {
            "marke": row.marke,
            "komercinis_pav": row.komercinis_pav,
            "count": int(row.row_count or 0),
        }
        for row in result.all()
    ]
    return granularity, items


async def stats_region_avg_age(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], dict[str, Any]]:
    """REQ-5: single-figure average vehicle age scoped to region.

    Returns ``(granularity, payload)`` where ``payload`` is
    ``{region_name, avg_age_years, count}``. ``avg_age_years`` is rounded
    to 1 dp; ``None`` when no rows in the region carry a non-NULL
    ``vehicle_age_years``. ``count`` is the total row count regardless
    of NULL-ness.
    """
    granularity, apskritis_id, savivaldybe, region_name = await _resolve_region(
        session, snapshot_date, region_code
    )

    avg_age_col = func.avg(VehicleSnapshot.vehicle_age_years).label("avg_age")
    count_col = func.count().label("total")

    stmt = (
        select(avg_age_col, count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(*_scope_clauses(apskritis_id, savivaldybe))
    )
    row = (await session.execute(stmt)).one()
    avg_age = round(float(row.avg_age), 1) if row.avg_age is not None else None
    count = int(row.total or 0)
    return granularity, {
        "region_name": region_name,
        "avg_age_years": avg_age,
        "count": count,
    }


async def stats_region_origin_mix(
    session: AsyncSession,
    snapshot_date: date,
    region_code: str,
) -> tuple[Literal["county", "municipality"], list[dict[str, Any]]]:
    """REQ-6: 4-bucket Domestic/EU/Non-EU/Unknown breakdown scoped to region.

    Reuses the Wave 1 ``services._classify_origin_bloc()`` SQL helper —
    no local CASE WHEN duplication. Always returns 4 items in fixed
    order regardless of zero-counts (the donut renders all 4 slices).
    """
    granularity, apskritis_id, savivaldybe, _name = await _resolve_region(
        session, snapshot_date, region_code
    )

    bucket_expr = _classify_origin_bloc()
    row_count_col = func.count().label("row_count")
    stmt = (
        select(bucket_expr, row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(*_scope_clauses(apskritis_id, savivaldybe))
        .group_by(bucket_expr)
    )

    result = await session.execute(stmt)
    counts: dict[str, int] = dict.fromkeys(_BLOC_ORDER, 0)
    for row in result.all():
        bucket = str(row.bucket)
        if bucket in counts:
            counts[bucket] += int(row.row_count or 0)

    items = [{"bucket": bucket, "count": counts[bucket]} for bucket in _BLOC_ORDER]
    return granularity, items


__all__ = [
    "UnknownRegionError",
    "stats_by_region",
    "stats_by_region_composition",
    "stats_region_age_mileage",
    "stats_region_avg_age",
    "stats_region_brands",
    "stats_region_composition",
    "stats_region_ev_adoption",
    "stats_region_fuel_mix",
    "stats_region_origin_mix",
    "stats_region_top_models",
]

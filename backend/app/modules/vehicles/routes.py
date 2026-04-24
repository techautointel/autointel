"""Vehicles bounded-context router (T09 — REQ-8).

Exposes ``GET /api/v1/vehicles/snapshots`` (the ``/api/v1`` prefix is
applied at the app level by ``app.main`` via ``settings.API_V1_STR``;
this router only owns the ``/vehicles`` segment + ``vehicles`` tag).

Routes shipped in this module:

* T09 — ``GET /vehicles/snapshots`` — REQ-8: paginated list of
  per-snapshot summaries (``snapshot_date``, ``row_count``,
  ``imported_at``, ``status``). Sort whitelist:
  ``{snapshot_date, row_count}``; filter whitelist: empty.
* T10 — ``GET /vehicles/snapshots/latest`` — REQ-11: pointer to the
  most-recent successfully-ingested snapshot
  (``{snapshot_date, row_count, imported_at}``). 404 with body
  ``{"detail": "no snapshots ingested yet"}`` when none exist.

T11 lands ``GET /vehicles/lookups/{table}`` (REQ-9). The router is
shipped here so subsequent tasks only add operations (no further wiring
into ``app.api.main`` is required).

Auth: every route depends on ``current_active_user`` so calls without a
session cookie are rejected with 401 (mirrors the ``/api/v1/settings/me``
contract — fastapi-users emits the 401 itself).

Import discipline: no DB / network side effects at import time. The
router is a module-level constant so ``app.api.main`` can include it
directly.
"""

from __future__ import annotations

from datetime import (
    date,  # noqa: TC003 — runtime-resolved by FastAPI for query-param coercion
)
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError as PydanticValidationError

from app.core.db import get_db
from app.core.pagination import Page, TableQuery, table_query
from app.modules.auth.deps import current_active_user
from app.modules.vehicles import services, stats
from app.modules.vehicles.filters import (
    BrandModelFilters,
)
from app.modules.vehicles.schemas import (
    AgeStatItem,
    CategoryStatItem,
    Co2BinItem,
    Co2ByCountyItem,
    CountyStatItem,
    EmissionStandardStatItem,
    EuroByFuelItem,
    EvAdoptionItem,
    FuelDetailStatItem,
    FuelStatItem,
    LatestSnapshotPointer,
    LookupRow,
    OwnerTypeStatItem,
    PowertrainStatItem,
    SnapshotSummary,
    StatsByAge,
    StatsByCategory,
    StatsByCounty,
    StatsByEmissionStandard,
    StatsByFuel,
    StatsByFuelDetail,
    StatsByOwnerType,
    StatsByPowertrain,
    StatsCo2ByCounty,
    StatsCo2Distribution,
    StatsCo2Total,
    StatsEuroByFuel,
    StatsEvAdoptionByYear,
    StatsTotal,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.auth.models import User


router = APIRouter(prefix="/vehicles", tags=["vehicles"])


_snapshots_query = table_query(
    allowed_sort_columns={"snapshot_date", "row_count"},
    allowed_filter_columns=set(),
)


@router.get("/snapshots", response_model=Page[SnapshotSummary])
async def list_snapshots(
    query: TableQuery = Depends(_snapshots_query),
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> Page[SnapshotSummary]:
    """REQ-8: paginated snapshot summaries.

    Each item carries ``snapshot_date``, ``row_count`` (live count of
    rows in ``vehicle_snapshots`` for that snapshot), ``imported_at``
    (the latest ``import_log.finished_at``), and ``status``. Default
    ordering is newest-first; explicit ``?sort=snapshot_date`` flips
    to oldest-first. ``?page_size=200`` is rejected with 422 (the
    ``TableQuery`` validator caps page size at 100).
    """
    return await services.list_snapshots(session, query)


# ``/snapshots/latest`` is declared AFTER ``/snapshots`` so FastAPI's path
# routing resolves the more-specific path first (FastAPI / Starlette match
# routes in declaration order — both happen to be unambiguous here, but
# keeping the more-specific path next to its sibling reads naturally).
@router.get("/snapshots/latest", response_model=LatestSnapshotPointer)
async def get_latest_snapshot(
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> LatestSnapshotPointer:
    """REQ-11: pointer to the most-recent successfully-ingested snapshot.

    Returns ``{snapshot_date, row_count, imported_at}`` for the snapshot
    with the maximum ``snapshot_date`` whose ``import_log.status =
    'succeeded'``. Failed / running imports are deliberately skipped — a
    partially-loaded snapshot must not shadow the legitimate latest one.

    Returns 404 with body ``{"detail": "no snapshots ingested yet"}``
    when no successful import exists yet (matches the spec's verbatim
    REQ-11 error body — used by dashboards to render an empty-state).
    """

    pointer = await services.get_latest_snapshot(session)
    if pointer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    return LatestSnapshotPointer.model_validate(pointer)


# T11 — REQ-9: lookup-table read API. Sort whitelist is ``{code, sort_order}``
# per the spec; filter whitelist is empty. The path-parameter whitelist that
# drives 404-on-unknown-table lives in ``services.LOOKUP_TABLE_MAP`` so the
# security boundary is enforced in one place.
_lookups_query = table_query(
    allowed_sort_columns={"code", "sort_order"},
    allowed_filter_columns=set(),
)


@router.get("/lookups/{table}", response_model=Page[LookupRow])
async def list_lookup(
    table: str,
    query: TableQuery = Depends(_lookups_query),
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> Page[LookupRow]:
    """REQ-9: paginated contents of a named lookup table.

    Path parameter ``table`` MUST be one of the 13 whitelisted lookup-table
    names declared in :data:`services.LOOKUP_TABLE_MAP` (e.g. ``degalai``,
    ``apskritis``, ``kategorija_klase``). Unknown names — including
    SQL-injection-shaped inputs like ``degalai;DROP TABLE users;`` —
    return 404 BEFORE any SQL runs (the whitelist is the security
    boundary; we do NOT interpolate the path param into a query).

    Default sort is alphabetical by ``code``. Sort whitelist is
    ``{code, sort_order}``; ``?sort=description_en`` (or any other column)
    surfaces 422 from the ``table_query`` dependency.

    Per risk-register #2 (``notes.md``), the response schema
    :class:`LookupRow` deliberately OMITS ``id`` — lookup-row IDs are
    non-deterministic across runs and consumers MUST identify rows by
    ``code``.
    """

    page = await services.list_lookup(session, table, query)
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"unknown lookup table: {table!r}",
        )
    return page


# ---------------------------------------------------------------------------
# Fleet Overview Dashboard — aggregate-stats endpoints (REQ-1 .. REQ-7).
# ---------------------------------------------------------------------------
#
# T01 ships ``GET /vehicles/stats/total`` (REQ-1). T02 / T03 layer the
# remaining 5 stats endpoints onto this same router using the same auth +
# snapshot-defaulting + empty-DB-404 pattern established here.
#
# Snapshot-defaulting + empty-DB-404 pattern (mirrors ``/snapshots/latest``):
#
# 1. ``snapshot_date`` query param is optional. When omitted, the route
#    delegates to ``services.resolve_snapshot_date(session, None)`` (the
#    canonical default-to-latest helper from ``data-ingestion-tp`` REQ-11)
#    which returns the maximum ``import_log.snapshot_date`` whose
#    ``status='succeeded'``, or ``None`` when no successful imports exist.
# 2. When ``resolve_snapshot_date`` returned ``None`` AND the caller did
#    NOT supply an explicit ``snapshot_date``, raise
#    ``HTTPException(404, "no snapshots ingested yet")`` — byte-exact
#    match to ``/snapshots/latest`` so the dashboard's ``/snapshots/latest``
#    404-detection path can treat both endpoints uniformly.
# 3. When ``snapshot_date`` IS explicitly pinned but the snapshot has 0
#    rows (e.g. typo'd date), the helper returns zero counts and the
#    route returns 200. The explicit pin shifts the burden of
#    existence-checking to the caller — 404 is reserved for the empty-DB
#    signal the dashboard treats as the "show empty state" trigger.


@router.get("/stats/total", response_model=StatsTotal)
async def get_stats_total(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsTotal:
    """REQ-1: active / deregistered / total counts for the resolved snapshot.

    Returns ``{snapshot_date, total_active, total_deregistered, total}``
    where ``total_active`` counts rows whose ``dae_statusas.code == "T"``
    and ``total_deregistered`` counts rows whose ``dae_statusas.code == "N"``.
    ``total`` is the unconditional ``COUNT(*)`` for the snapshot — rows
    with NULL or other status codes still contribute, so
    ``total >= total_active + total_deregistered``.

    Returns 404 with body ``{"detail": "no snapshots ingested yet"}``
    when no successful import exists yet AND no explicit ``snapshot_date``
    was supplied (matches ``/snapshots/latest`` per REQ-7). An explicit
    pin to a non-existent date returns 200 with all-zero counts — the
    explicit pin shifts the burden of existence-checking to the caller.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        # Empty DB AND no explicit pin → propagate the empty-state 404.
        # The body string MUST be byte-exact-equal to ``/snapshots/latest``
        # so the frontend's 404-detection path can treat both uniformly.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    counts = await stats.stats_total(session, resolved)
    return StatsTotal(
        snapshot_date=resolved,
        total_active=counts["total_active"],
        total_deregistered=counts["total_deregistered"],
        total=counts["total"],
    )


# ---------------------------------------------------------------------------
# T02 — by-category / by-fuel / by-owner-type aggregate-stats endpoints
# (fleet-overview-dashboard REQ-2 / REQ-3 / REQ-4).
# ---------------------------------------------------------------------------
#
# All three routes follow the same shape:
#
#   * Optional ``?snapshot_date=YYYY-MM-DD`` query param (date | None).
#   * ``current_active_user`` auth guard.
#   * Empty-DB-404 contract (REQ-7) with byte-exact body
#     ``{"detail": "no snapshots ingested yet"}`` — fires only when no
#     ``snapshot_date`` was pinned AND ``resolve_snapshot_date`` returned
#     ``None``.
#   * Explicit pin to a non-existent date → 200 with ``items: []``.
#
# The handlers delegate the SQL to :mod:`stats` and the response shape
# to :mod:`schemas`. Each handler is ~10 LOC; the only branching is the
# empty-DB-404 check which is identical to ``/stats/total``.


@router.get("/stats/by-category", response_model=StatsByCategory)
async def get_stats_by_category(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByCategory:
    """REQ-2: per-``KATEGORIJA_KLASE`` counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{kategorija_klase_code,
    kategorija_klase_description_en, count}, ...]}`` sorted by ``count``
    desc. Rows with NULL ``kategorija_klase_id`` collapse into a single
    ``"Unknown"`` bucket (only included when its count > 0).

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7). An explicit
    pin to a non-existent date returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_category(session, resolved)
    return StatsByCategory(
        snapshot_date=resolved,
        items=[CategoryStatItem(**row) for row in rows],
    )


@router.get(
    "/stats/by-fuel",
    response_model=StatsByFuel,
    response_model_exclude_defaults=True,
)
async def get_stats_by_fuel(
    filters: Annotated[BrandModelFilters, Query()],
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByFuel:
    """REQ-3 (fleet-overview-dashboard) + REQ-7 (dashboard-brand-model):
    per-fuel counts for the resolved snapshot, optionally narrowed by the
    7-axis :class:`BrandModelFilters` envelope.

    fuel-category-derivation REQ-5 reshape: this endpoint groups by the
    derived ``fuel_category`` 8-bucket column (populated by
    :func:`app.modules.vehicles.services.compute_fuel_category` and
    backfilled by alembic ``f4f825345ec7``) instead of the raw
    ``degalai_id`` lookup-FK. Items are always 8 entries in fixed order
    including zero-count buckets — see :class:`StatsByFuel`.

    ``dashboard-brand-model`` T03: a FastAPI ``Depends(BrandModelFilters)``
    pulls the 7-axis filter envelope off the query string. When ANY axis
    is populated the helper :func:`stats.stats_by_fuel` decorates the
    underlying SELECT via
    :func:`app.modules.vehicles.filters._apply_brand_model_filters` so
    the GROUP BY runs over the narrowed row set. The ``applied_filters``
    response key echoes ``filters.model_dump(exclude_none=True)`` plus
    the resolved ``snapshot_date`` — the frontend uses this to render
    filter chips without a second round-trip.

    Backward compatibility (REQ-7): the ``response_model_exclude_defaults
    =True`` decorator argument OMITS the ``applied_filters`` key from the
    JSON envelope when it equals its default factory output (``{}``) —
    i.e. when the caller supplies no filters. This preserves the
    pre-T03 ``set(body.keys()) == {"snapshot_date", "items"}`` invariant
    asserted by the Fleet Overview test suite. The 422 cases on the
    filter envelope (year inversion / list >200 / bad status) are
    enforced by ``BrandModelFilters`` validators BEFORE this handler
    runs, so the SQL never executes for an invalid request.

    Same empty-DB-404 contract as every other ``/vehicles/*`` endpoint:
    404 with body ``{"detail": "no snapshots ingested yet"}`` only when
    no successful import exists yet AND no explicit ``snapshot_date``
    was supplied. An explicit pin to a non-existent date returns 200
    with all 8 buckets at ``count=0``.
    """

    # Snapshot date resolution: explicit ``snapshot_date=...`` from the
    # filter object takes precedence; ``None`` falls back to the latest
    # successfully-ingested snapshot via ``services.resolve_snapshot_date``.
    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    # Detect "any filter axis populated" — when none are set we run the
    # legacy no-filter SQL path and OMIT the ``applied_filters`` echo so
    # the response is byte-equivalent to the pre-T03 envelope (REQ-7
    # backward-compat). polish-brand-model REQ-6: the helper is now
    # ALWAYS passed the filter object (not None) because the default
    # ``include_unknown=False`` adds the ``MARKE != 'Nuasmeninta'``
    # predicate; the user-visible ``applied_filters`` echo still
    # uses ``has_user_filter`` so the pre-T03 byte-shape holds.
    has_filters = filters.has_user_filter()

    rows = await stats.stats_by_fuel(
        session,
        resolved,
        filters=filters,
    )

    # ``applied_filters`` echo — populated only when at least one axis
    # was supplied. ``model_dump(exclude_none=True, exclude_defaults=True)``
    # drops the ``snapshot_date`` axis when the caller didn't pin one
    # (default ``None``) and skips empty-list axes that were never
    # populated (defaults). The resolved ``snapshot_date`` is then
    # written explicitly so the frontend always gets the date echoed
    # back regardless of pin source.
    applied: dict[str, Any] = {}
    if has_filters:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()

    return StatsByFuel(
        snapshot_date=resolved,
        items=[FuelStatItem(**row) for row in rows],
        applied_filters=applied,
    )


@router.get("/stats/by-owner-type", response_model=StatsByOwnerType)
async def get_stats_by_owner_type(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByOwnerType:
    """REQ-4: per-``VALD_TIPAS`` counts for the resolved snapshot.

    Per REQ-4 acceptance the response items OMIT ``description_en`` —
    only ``vald_tipas_code`` + ``count``. Same empty-DB-404 contract as
    :func:`get_stats_by_category`.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_owner_type(session, resolved)
    return StatsByOwnerType(
        snapshot_date=resolved,
        items=[OwnerTypeStatItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# T03 — by-county / by-age aggregate-stats endpoints
# (fleet-overview-dashboard REQ-5 / REQ-6).
# ---------------------------------------------------------------------------
#
# Both routes follow the empty-DB-404 pattern established in T01 + T02:
# ``resolve_snapshot_date(session, None) is None`` (no successful imports
# yet) AND no explicit pin → 404 with the byte-exact ``"no snapshots
# ingested yet"`` body. Explicit pin → 200 with empty / zero results.
#
# ``by-county`` mirrors T02's lookup-keyed envelope (joins through
# ``apskritis``; NULL-FK rows collapse into a single ``"Unknown"`` bucket).
#
# ``by-age`` is the lone outlier — its items list is ALWAYS 7 entries
# long in the spec's FIXED order, INCLUDING zero-count buckets. The
# helper handles the bucket-padding internally; the route layer simply
# wraps the helper's output in the envelope schema.


@router.get("/stats/by-county", response_model=StatsByCounty)
async def get_stats_by_county(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByCounty:
    """REQ-5: per-``APSKRITIS`` counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{apskritis_code,
    apskritis_description_en, count}, ...]}`` sorted by ``count`` desc.
    Rows with NULL ``apskritis_id`` collapse into a single ``"Unknown"``
    bucket (only included when its count > 0). Counties absent from the
    snapshot are OMITTED from the response.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7). An explicit
    pin to a non-existent date returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_county(session, resolved)
    return StatsByCounty(
        snapshot_date=resolved,
        items=[CountyStatItem(**row) for row in rows],
    )


@router.get("/stats/by-age", response_model=StatsByAge)
async def get_stats_by_age(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByAge:
    """REQ-6: age-bucket counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{age_bucket, count}, ...]}`` where
    items is ALWAYS a 7-element list in the FIXED order
    ``["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]``,
    INCLUDING zero-count buckets — the client renders a stable 7-bar
    chart without padding the response on the frontend.

    Bucket boundaries (per REQ-6 acceptance, computed from
    ``vehicle_age_years``):

    * ``"<3 yrs"`` — ``vehicle_age_years < 3``
    * ``"3-5"``   — ``3..5`` inclusive
    * ``"6-10"``  — ``6..10`` inclusive
    * ``"11-15"`` — ``11..15`` inclusive
    * ``"16-20"`` — ``16..20`` inclusive
    * ``">20"``   — ``vehicle_age_years > 20``
    * ``"unknown"`` — ``vehicle_age_years IS NULL``

    Empty-DB-404 contract: same as :func:`get_stats_by_county` — 404
    only when no explicit pin AND no successful imports exist; explicit
    pin to a non-existent date returns 200 with all 7 zero-count
    buckets.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_age(session, resolved)
    return StatsByAge(
        snapshot_date=resolved,
        items=[AgeStatItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# fleet-overview-emissions-widgets T02 — by-powertrain endpoint (REQ-1).
# ---------------------------------------------------------------------------
#
# Mirrors :func:`get_stats_by_age`'s shape — the items list is ALWAYS a
# fixed-length list in the spec's FIXED order, INCLUDING zero-count
# buckets. The helper handles the bucket-padding internally; the route
# layer simply wraps the helper's output in the envelope schema.
#
# Empty-DB-404 contract is identical to the 6 existing stats endpoints
# (mirrors fleet-overview-dashboard REQ-7) — fires only when no
# successful import exists yet AND no explicit ``snapshot_date`` was
# supplied. The ``derive_powertrain`` Python helper in ``services.py``
# is the canonical per-row implementation imported by
# ``dashboard-fuel-emissions``; this endpoint is the SQL aggregate side
# of the same precedence rule (BEV → Hybrid → ICE → Unknown).


@router.get("/stats/by-powertrain", response_model=StatsByPowertrain)
async def get_stats_by_powertrain(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByPowertrain:
    """REQ-1: per-derived-powertrain counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{powertrain, count}, ...]}`` where
    items is ALWAYS a 4-element list in the FIXED order
    ``["BEV", "Hybrid", "ICE", "Unknown"]``, INCLUDING zero-count
    buckets — the client renders a stable 4-slice donut without padding
    the response on the frontend (mirrors the ``stats_by_age`` precedent
    from ``fleet-overview-dashboard``).

    Bucket precedence (mirrors
    :func:`app.modules.vehicles.services.derive_powertrain` — the
    canonical Python helper imported by ``dashboard-fuel-emissions``):

    * ``"BEV"``     — joined ``elektrine_tp.code == 'Y'``.
    * ``"Hybrid"``  — joined ``hibridines_tp_kategorija.code`` is
                     non-NULL, non-empty, and not the publisher's
                     ``"--"`` sentinel.
    * ``"ICE"``     — joined ``degalai.code`` is non-NULL, non-empty,
                     and not ``"--"`` (a real fuel value).
    * ``"Unknown"`` — none of the above (NULL FKs / sentinel codes).

    The four byte-exact bucket labels (``BEV`` / ``Hybrid`` / ``ICE`` /
    ``Unknown``) are a cross-dashboard contract — see spec § Constraints.

    Empty-DB-404 contract: same as :func:`get_stats_by_age` — 404 with
    body ``{"detail": "no snapshots ingested yet"}`` only when no
    explicit ``snapshot_date`` was supplied AND no successful imports
    exist; an explicit pin to a non-existent date returns 200 with all
    4 zero-count buckets.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_powertrain(session, resolved)
    return StatsByPowertrain(
        snapshot_date=resolved,
        items=[PowertrainStatItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# fleet-overview-emissions-widgets T03 — by-emission-standard endpoint (REQ-2).
# ---------------------------------------------------------------------------
#
# This endpoint is the **authoritative cross-dashboard source** for
# Euro-standard distribution. ``dashboard-fuel-emissions`` (DB-4)
# consumes it directly rather than defining a duplicate endpoint. The
# 8-bucket scheme, fixed order, and byte-exact display labels (``Euro
# 1`` .. ``Euro 6`` / ``Other`` / ``Unknown``) are a frozen contract —
# any change requires a coordinated ``/refine`` of every consuming spec
# (see spec § Constraints + design.md § "Authoritative endpoint +
# helper").
#
# Mirrors :func:`get_stats_by_age` / :func:`get_stats_by_powertrain` —
# the items list is ALWAYS a fixed-length list in the spec's FIXED
# order, INCLUDING zero-count buckets. The helper handles the bucket-
# padding internally; the route layer simply wraps the helper's output
# in the envelope schema. Empty-DB-404 contract is identical to the 7
# existing stats endpoints (mirrors fleet-overview-dashboard REQ-7).


@router.get("/stats/by-emission-standard", response_model=StatsByEmissionStandard)
async def get_stats_by_emission_standard(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByEmissionStandard:
    """REQ-2: per-Euro-level counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{emission_standard, count}, ...]}``
    where items is ALWAYS an **8-element** list in the FIXED order
    ``["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5", "Euro 6",
    "Other", "Unknown"]``, INCLUDING zero-count buckets — the client
    renders a stable 8-bar chart without padding the response on the
    frontend (mirrors the ``stats_by_age`` precedent from
    ``fleet-overview-dashboard``).

    Bucket scheme (mirrors
    :func:`app.modules.vehicles.services.bucket_emission_standard` —
    the canonical Python helper imported by ``dashboard-fuel-emissions``):

    * ``"Unknown"`` — NULL / empty / ``--`` (after trim).
    * ``"Euro 1"`` .. ``"Euro 5"`` — case-insensitive POSIX regex
      ``^\\s*EURO\\s*N\\y`` (word-boundary-terminated).
    * ``"Euro 6"`` — case-insensitive ``^\\s*EURO\\s*6`` (NOT
      word-boundary-terminated so sub-classes ``EURO6 AP`` /
      ``EURO 6 AG`` / ``EURO6AJ`` all collapse).
    * ``"Other"`` — any non-empty value that did NOT match a Euro
      pattern (vendor tags, national standards, exotic codes).

    The eight byte-exact bucket labels are a **cross-dashboard
    contract** — see spec § Constraints. The
    ``test_sql_python_parity_emission_standard`` integration test
    asserts the SQL CASE expression and the Python helper agree on
    every fixture row, guarding against drift.

    Empty-DB-404 contract: same as :func:`get_stats_by_age` — 404 with
    body ``{"detail": "no snapshots ingested yet"}`` only when no
    explicit ``snapshot_date`` was supplied AND no successful imports
    exist; an explicit pin to a non-existent date returns 200 with all
    8 zero-count buckets.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_emission_standard(session, resolved)
    return StatsByEmissionStandard(
        snapshot_date=resolved,
        items=[EmissionStandardStatItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T02 — by-fuel-detail endpoint (REQ-1).
# ---------------------------------------------------------------------------
#
# Deep-dive counterpart to ``/stats/by-fuel`` — full ``DEGALAI`` breakdown
# (one entry per distinct fuel code, sorted desc by count, NULL-FK rows
# collapsed into ``"Unknown"`` only when count > 0). NO top-N truncation:
# the ``/fuel-emissions`` dashboard surfaces every fuel.
#
# Mirrors ``/stats/by-category`` / ``/stats/by-county`` shape exactly —
# auth + snapshot-defaulting + empty-DB-404 contract identical to the
# 8 existing stats endpoints (REQ-7 of dashboard-fuel-emissions).


@router.get("/stats/by-fuel-detail", response_model=StatsByFuelDetail)
async def get_stats_by_fuel_detail(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByFuelDetail:
    """REQ-1 (dashboard-fuel-emissions): per-``DEGALAI`` counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{degalai_code,
    degalai_description_en, count}, ...]}`` sorted by ``count`` desc.
    Rows with NULL ``degalai_id`` collapse into a single ``"Unknown"``
    bucket (only included when its count > 0). NO top-N truncation.

    Distinct from :func:`get_stats_by_fuel` (which groups by the derived
    8-bucket ``fuel_category`` enum on the Fleet Overview surface) — this
    endpoint feeds the deep-dive ``/fuel-emissions`` dashboard's widget #1
    with the raw lookup-keyed breakdown.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7 of
    dashboard-fuel-emissions). An explicit pin to a non-existent date
    returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_fuel_detail(session, resolved)
    return StatsByFuelDetail(
        snapshot_date=resolved,
        items=[FuelDetailStatItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T03 — co2-total endpoint (REQ-6).
# ---------------------------------------------------------------------------
#
# Headline indicator for the ``/fuel-emissions`` page: per-km CO₂ proxy
# summed over active vehicles where per-row CO₂ is non-null after the
# WLTP -> NEDC fallback. Carries denominator-clarity counts
# (``active_vehicle_count`` / ``covered_vehicle_count``) so the frontend
# can render a "Based on X of Y active vehicles" subtext without a
# second roundtrip.
#
# Mirrors :func:`get_stats_total`'s shape — auth + snapshot-defaulting +
# byte-exact empty-DB-404 contract identical to the 9 existing stats
# endpoints. The disclaimer string ("Per-km proxy only ...") lives in
# the frontend (TotalCo2Card.tsx in T08), NOT in this response — the
# API is the authoritative source of the four numeric values.


@router.get("/stats/co2-total", response_model=StatsCo2Total)
async def get_stats_co2_total(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsCo2Total:
    """REQ-6 (dashboard-fuel-emissions): active-fleet per-km CO₂ proxy
    for the resolved snapshot.

    Returns ``{snapshot_date, total_co2_g_per_km,
    total_co2_tonnes_per_km, active_vehicle_count,
    covered_vehicle_count}`` where:

    * ``total_co2_g_per_km`` sums ``COALESCE(co2_kiekis_wltp,
      co2_kiekis)`` across rows where ``dae_statusas.code == "T"`` AND
      per-row CO₂ is non-null after the fallback. 0 when no eligible
      rows exist.
    * ``total_co2_tonnes_per_km`` = ``total_co2_g_per_km / 1_000_000``
      rounded to 2 dp (server-side conversion so the frontend renders
      verbatim).
    * ``active_vehicle_count`` is the count of all active rows.
    * ``covered_vehicle_count`` is the count of active rows whose
      per-row CO₂ is non-null after the fallback (numerator-side
      companion to ``active_vehicle_count``).

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7 of
    dashboard-fuel-emissions). An explicit pin to a non-existent date
    returns 200 with all-zero numeric fields.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    metrics = await stats.stats_co2_total(session, resolved)
    return StatsCo2Total(
        snapshot_date=resolved,
        total_co2_g_per_km=metrics["total_co2_g_per_km"],
        total_co2_tonnes_per_km=metrics["total_co2_tonnes_per_km"],
        active_vehicle_count=metrics["active_vehicle_count"],
        covered_vehicle_count=metrics["covered_vehicle_count"],
    )


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T04 — co2-distribution endpoint (REQ-3) +
# co2-by-county endpoint (REQ-4).
# ---------------------------------------------------------------------------
#
# Both endpoints reuse :func:`_per_row_co2_expr` (T03) for the WLTP ->
# NEDC fallback. ``/co2-distribution`` returns a 22-bucket fixed-order
# histogram (zero-count buckets included for visual stability); the
# bin-label set is :data:`stats.CO2_BIN_LABELS` and is a cross-stack
# contract (frontend asserts byte-exact incl. the en-dash).
# ``/co2-by-county`` returns mean per-row CO₂ per ``APSKRITIS`` sorted
# desc with NULLs last and ``vehicle_count`` covering only
# non-null-CO₂ rows per REQ-4 acceptance.
#
# Both mirror :func:`get_stats_total`'s shape — auth +
# snapshot-defaulting + byte-exact empty-DB-404 contract identical to
# the 10 existing stats endpoints.


@router.get("/stats/co2-distribution", response_model=StatsCo2Distribution)
async def get_stats_co2_distribution(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsCo2Distribution:
    """REQ-3 (dashboard-fuel-emissions): per-row CO₂ histogram for the
    resolved snapshot.

    Returns ``{snapshot_date, items: [{bin_label, bin_lower, bin_upper,
    count}, ...]}`` where items is ALWAYS a 22-element list in the
    FIXED order :data:`stats.CO2_BIN_LABELS` — 20 standard 20-g/km bins
    covering 0..399 plus the ``"400+"`` overflow bucket plus an
    ``"Unknown"`` bucket — INCLUDING zero-count buckets so the client
    renders a stable 22-bar histogram without padding the response on
    the frontend (mirrors the :func:`get_stats_by_age` precedent).

    Per-row CO₂ uses the WLTP -> NEDC fallback
    (``COALESCE(co2_kiekis_wltp, co2_kiekis)``); rows where both CO₂
    columns are NULL bucket as ``"Unknown"``. The ``"400+"`` overflow
    has no fixed upper bound (``bin_upper`` is ``null``); ``"Unknown"``
    has neither bound.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7 of
    dashboard-fuel-emissions). An explicit pin to a non-existent date
    returns 200 with all 22 zero-count buckets.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_co2_distribution(session, resolved)
    return StatsCo2Distribution(
        snapshot_date=resolved,
        items=[Co2BinItem(**row) for row in rows],
    )


@router.get("/stats/co2-by-county", response_model=StatsCo2ByCounty)
async def get_stats_co2_by_county(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsCo2ByCounty:
    """REQ-4 (dashboard-fuel-emissions): per-``APSKRITIS`` mean CO₂ for
    the resolved snapshot.

    Returns ``{snapshot_date, items: [{apskritis_code,
    apskritis_description_en, avg_co2_g_per_km, vehicle_count}, ...]}``
    sorted desc by ``avg_co2_g_per_km`` with NULL values last (counties
    whose covered row count is zero return ``avg_co2_g_per_km = null``
    and ``vehicle_count = 0``). Rows with NULL ``apskritis_id`` collapse
    into a single ``"Unknown"`` bucket (only emitted when at least one
    such row exists in the snapshot).

    Per-row CO₂ uses the WLTP -> NEDC fallback
    (``COALESCE(co2_kiekis_wltp, co2_kiekis)``); rows where both CO₂
    columns are NULL are EXCLUDED from BOTH the numerator (``avg``) and
    the denominator (``vehicle_count``) per REQ-4 acceptance —
    ``vehicle_count`` is the count of covered rows for the county, NOT
    the total per-county row count. ``avg_co2_g_per_km`` is rounded to
    2 dp server-side.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7 of
    dashboard-fuel-emissions). An explicit pin to a non-existent date
    returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_co2_by_county(session, resolved)
    return StatsCo2ByCounty(
        snapshot_date=resolved,
        items=[Co2ByCountyItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T05 — ev-adoption-by-year endpoint (REQ-2) +
# euro-by-fuel endpoint (REQ-5).
# ---------------------------------------------------------------------------
#
# REQ-2 (``/stats/ev-adoption-by-year``) is the time-series feeder for
# widget #2 of the ``/fuel-emissions`` dashboard — a 2-line chart of BEV
# vs. Hybrid registrations across the 15-year window ending at the
# snapshot's calendar year. Helper does the SQL group-by + Python
# padding + leading-zero left-trim per REQ-2 acceptance.
#
# REQ-5 (``/stats/euro-by-fuel``) is the cross-tab feeder for widget #6
# (stacked bar chart). Reuses the sibling-owned
# ``_emission_standard_bucket_expr`` so the 8-bucket labels are
# byte-exact with widget #3's chart. Pads in Python so every fuel code
# emits all 8 Euro buckets in fixed order.
#
# Both mirror :func:`get_stats_total`'s shape — auth +
# snapshot-defaulting + byte-exact empty-DB-404 contract identical to
# the 12 existing stats endpoints.


@router.get("/stats/ev-adoption-by-year", response_model=StatsEvAdoptionByYear)
async def get_stats_ev_adoption_by_year(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsEvAdoptionByYear:
    """REQ-2 (dashboard-fuel-emissions): per-year BEV + Hybrid
    registration counts inside the 15-year window for the resolved
    snapshot.

    Returns ``{snapshot_date, items: [{year, bev_count, hybrid_count},
    ...]}`` sorted asc by ``year``. Window:
    ``(snapshot_year - 14) .. snapshot_year`` inclusive (15 years).
    Leading zero-years (BOTH counts == 0 from the start of the window)
    are LEFT-TRIMMED until the first non-zero year; mid-window zero
    years (after the first non-zero) are PRESERVED.

    * ``bev_count`` counts rows where joined ``elektrine_tp.code == "Y"``.
    * ``hybrid_count`` counts rows where
      ``hibridines_tp_kategorija_id IS NOT NULL``.

    The two counters are NOT mutually exclusive — column-level signal,
    NOT precedence-resolved buckets. Rows with NULL ``pirm_reg_data_lt``
    are EXCLUDED entirely.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7 of
    dashboard-fuel-emissions). An explicit pin to a non-existent date
    returns 200 with ``items: []`` (no rows in the window -> entire
    window is leading-zero -> empty list after trim).
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_ev_adoption_by_year(session, resolved)
    return StatsEvAdoptionByYear(
        snapshot_date=resolved,
        items=[EvAdoptionItem(**row) for row in rows],
    )


@router.get("/stats/euro-by-fuel", response_model=StatsEuroByFuel)
async def get_stats_euro_by_fuel(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsEuroByFuel:
    """REQ-5 (dashboard-fuel-emissions): per-(Euro x Fuel) counts for
    the resolved snapshot.

    Returns ``{snapshot_date, items: [{emission_standard, degalai_code,
    count}, ...]}`` where:

    * The Euro axis uses the sibling-owned 8-bucket scheme byte-exact
      (``Euro 1`` .. ``Euro 6``, ``Other``, ``Unknown`` — ASCII space).
      The same regex normalisation rule from
      :func:`stats_by_emission_standard` applies (case-insensitive
      ``^EURO\\s*([1-6])`` match; sub-classes collapse into ``Euro 6``;
      non-matching non-null codes -> ``Other``; NULL -> ``Unknown``).
    * The fuel axis uses the same NULL-collapse rule as REQ-1 (rows
      with NULL ``degalai_id`` -> ``"Unknown"`` bucket).
    * For EVERY fuel code present in the snapshot, ALL 8 Euro buckets
      are emitted in fixed sibling order — INCLUDING zero-count cells
      — so the stacked-bar chart renders 8 stable stack layers per
      fuel.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (REQ-7 of
    dashboard-fuel-emissions). An explicit pin to a non-existent date
    returns 200 with ``items: []`` (no fuel codes in the snapshot ->
    nothing to pad).
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_euro_by_fuel(session, resolved)
    return StatsEuroByFuel(
        snapshot_date=resolved,
        items=[EuroByFuelItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# fleet-database T04 — POST /api/v1/vehicles/query (REQ-3).
# ---------------------------------------------------------------------------
#
# Single endpoint that fans out filters + named aggregations + a paginated
# row page in one round-trip. Composes:
#
# * :class:`VehiclesQueryRequest` (Pydantic) carrying ``snapshot_date?``,
#   ``filters`` (:class:`FilterSpec`), ``aggregations`` (list of v1
#   registry tokens), ``page``, ``page_size``, ``sort``.
# * :func:`app.modules.vehicles.queries.query_vehicles` orchestrator that
#   resolves the snapshot date, builds the WHERE clause once via
#   :func:`app.modules.vehicles.filters.build_where_clause`, runs only
#   the requested aggregations, and returns the dict matching
#   :class:`VehiclesQueryResponse`.
#
# 422 boundaries (REQ-1 + REQ-3 + REQ-4 acceptance):
#
# * Unknown filter key → Pydantic :class:`FilterSpec`'s
#   ``model_config = ConfigDict(extra="forbid")`` (T01) raises
#   ValidationError; FastAPI surfaces 422 with the offending key in
#   ``detail.loc``.
# * Unsupported operator on a known key (e.g. ``contains`` on
#   ``gamybos_metai``) → typed-union sub-model rejection (T01).
# * Out-of-bound ``gamybos_metai`` → ``GamybosMetaiRangeFilter`` field
#   validator (1900 ≤ v ≤ 2100, T01).
# * ``page_size > 100`` → :class:`VehiclesQueryRequest`'s ``Field(le=100)``
#   bound (T01).
# * Unknown aggregation token → orchestrator raises :class:`ValueError`
#   on the registry KeyError (T03); this handler translates to 422 with
#   the offending name in the response body. The route validates the
#   aggregations list pre-flight (cheaper than letting the orchestrator
#   run ``total`` first only to fail on the second name) so callers get
#   a deterministic error before any DB roundtrip.
#
# Empty-DB-404 contract (REQ-3 + the existing ``/stats/*`` precedent):
#
# * When ``snapshot_date`` is unpinned AND no successful imports exist,
#   the route raises 404 with body ``{"detail": "no snapshots ingested
#   yet"}`` — byte-exact match to ``/snapshots/latest`` and every
#   ``/stats/*`` endpoint so the frontend's empty-state detection
#   treats every endpoint uniformly.
# * When ``snapshot_date`` is explicitly pinned, the orchestrator
#   returns 200 with empty data even for a non-existent date (the
#   explicit pin shifts existence-checking to the caller).
#
# Parallel-session diff hygiene (risk #1): this route is APPENDED at
# the END of the file. The parallel ``fleet-overview-emissions-widgets``
# session has un-staged hunks earlier in the file (imports + routes
# 464-955); my edits never touch those lines. Schema imports for the
# request / response envelope live in a colocated ``# noqa: E402``
# block immediately below this banner so I never edit the parallel
# session's top-of-file import group. T01 followed the same pattern
# in ``schemas.py`` — append-at-end + ``# noqa: E402``.


# Deferred imports (placed AFTER all existing routes but BEFORE the
# T04 route's decorator so ``response_model=VehiclesQueryResponse`` and
# the type hints on ``vehicles_query`` resolve at decorator-application
# time).
from app.modules.vehicles.queries import (  # noqa: E402
    AGGREGATION_REGISTRY,
    query_vehicles,
)
from app.modules.vehicles.schemas import (  # noqa: E402
    VehiclesQueryRequest,
    VehiclesQueryResponse,
)
from app.modules.vehicles.services import (  # noqa: E402
    _FUEL_CATEGORY_DESCRIPTIONS,
)


@router.post(
    "/query",
    response_model=VehiclesQueryResponse,
    # ``response_model_exclude_unset=True`` drops fields that were never
    # explicitly set on the Pydantic model (vs. ``exclude_none`` which
    # drops every NULL-valued field — including legitimately-NULL row
    # columns like ``kilmes_salis``). Unrequested ``FleetAggregates``
    # entries (the orchestrator skips them in
    # :data:`AGGREGATION_REGISTRY` when not in the caller's
    # ``aggregations`` list) stay absent from the wire JSON because
    # ``FleetAggregates`` validates them as their declared default
    # (``None``) — never set, never serialised. Row keys
    # (``VehicleRow``) ARE explicitly set per row via the dict
    # construction below, so every key — including legitimately-NULL
    # ones like ``kilmes_salis`` — survives the cut. Polish-fleet-
    # database REQ-4 acceptance: missing keys are not permitted on the
    # row projection.
    response_model_exclude_unset=True,
)
async def vehicles_query(
    request: VehiclesQueryRequest,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> VehiclesQueryResponse:
    """REQ-3: paginated row + named-aggregation query for the resolved snapshot.

    Returns ``{snapshot_date, applied_filters, total, aggregations,
    items, page, page_size, total_pages}`` per :class:`VehiclesQueryResponse`.
    Aggregations not listed in ``request.aggregations`` are absent from
    the response JSON (the route response uses
    ``response_model_exclude_none=True`` so unset
    :class:`FleetAggregates` fields drop out).

    Auth: requires ``current_active_user`` (mirrors every other
    ``/vehicles/*`` route).

    422 paths: unknown filter key / unsupported operator / out-of-bound
    ``gamybos_metai`` / ``page_size > 100`` are caught by Pydantic at
    request-body parsing (FastAPI surfaces them as 422 with the
    offending location in ``detail.loc``). Unknown aggregation tokens
    are validated pre-flight against the v1 registry; 422 with the
    offending name in the body is the route's contract.

    Empty-DB-404 contract: when ``snapshot_date`` is unpinned AND no
    successful imports exist, returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` — byte-exact match to ``/snapshots/latest``
    + every ``/stats/*`` endpoint. An explicit pin to a non-existent
    date returns 200 with empty data.
    """

    # Pre-flight aggregation-token validation. Cheaper than letting the
    # orchestrator's ``ValueError`` surface mid-flight after one or more
    # registry callables have already executed; also produces a
    # deterministic 422 body listing the FIRST unknown token. Mirrors
    # the spec's REQ-4 acceptance ("Unknown aggregation name returns
    # HTTP 422").
    for name in request.aggregations:
        if name not in AGGREGATION_REGISTRY:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"unknown aggregation: {name!r}",
            )

    # Empty-DB-404 short-circuit. The orchestrator would otherwise return
    # a well-formed empty dict for the unpinned-empty-DB case — we
    # discriminate at the route layer so the frontend's empty-state
    # detection path treats every ``/vehicles/*`` endpoint uniformly.
    if request.snapshot_date is None:
        resolved = await services.resolve_snapshot_date(session, None)
        if resolved is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="no snapshots ingested yet",
            )

    result = await query_vehicles(
        session,
        spec=request.filters,
        aggregations=request.aggregations,
        page=request.page,
        page_size=request.page_size,
        sort=request.sort,
        snapshot_date=request.snapshot_date,
    )

    # Project ``fuel_category_description_en`` onto each row from the
    # frozen :data:`_FUEL_CATEGORY_DESCRIPTIONS` map. The orchestrator's
    # row-page query (T03) projects 11 columns directly off
    # ``vehicle_snapshots`` + the 3 lookup-table joins; the description
    # for the derived ``fuel_category`` enum is a static lookup that the
    # route layer applies so :class:`VehicleRow` validates cleanly.
    # Defensive: a row whose ``fuel_category`` is NULL or absent from
    # the canonical 8-bucket map gets an empty-string description (the
    # frontend renders a blank cell — never a hard error).
    #
    # ADR-0028 (polish-data-quality T08) — the row-page query also
    # surfaces ``vehicle_age_years`` + ``vehicle_age_years_source`` so
    # the route layer can compute ``production_year_derived =
    # snapshot_year - vehicle_age_years`` inline. The raw
    # ``gamybos_metai`` column STAYS in the dict per Decision 3 (AI/ML
    # downstream may want the publisher's raw value); the derived
    # field is additive.
    resolved_snapshot = result["snapshot_date"]
    items = [
        {
            "marke": row.marke,
            "komercinis_pav": row.komercinis_pav,
            "gamybos_metai": row.gamybos_metai,
            "kategorija_klase_code": row.kategorija_klase_code,
            "kategorija_klase_description_en": row.kategorija_klase_description_en,
            "fuel_category": row.fuel_category,
            "fuel_category_description_en": _FUEL_CATEGORY_DESCRIPTIONS.get(
                row.fuel_category, ""
            )
            if row.fuel_category is not None
            else None,
            "rida": row.rida,
            "galia": row.galia,
            "apskritis_code": row.apskritis_code,
            "apskritis_description_en": row.apskritis_description_en,
            "dae_statusas_code": row.dae_statusas_code,
            "production_year_derived": (
                (resolved_snapshot.year - row.vehicle_age_years)
                if row.vehicle_age_years is not None and resolved_snapshot is not None
                else None
            ),
            "vehicle_age_years_source": row.vehicle_age_years_source,
            # polish-fleet-database REQ-4 — 3 additional row fields the
            # rebuilt 8-column table consumes (Origin / Body / Age).
            "kilmes_salis": row.kilmes_salis,
            "keb_pavadinimas": row.keb_pavadinimas,
            "vehicle_age_years": row.vehicle_age_years,
        }
        for row in result["items"]
    ]
    result = {**result, "items": items}

    return VehiclesQueryResponse.model_validate(result)


# ---------------------------------------------------------------------------
# dashboard-brand-model T02 — /brands + /models lookup endpoints
# (REQ-1 / REQ-2). Two append-only routes mounted at the END of this
# module so prior specs' route ordering and import groups stay stable.
#
# Both routes follow the standard ``/vehicles/*`` pattern established by
# T01..T03 of fleet-overview-dashboard:
#
# * ``current_active_user`` auth guard (401 without session cookie).
# * Optional ``snapshot_date`` query param defaulting via
#   ``services.resolve_snapshot_date``.
# * Empty-DB-404 with byte-exact body
#   ``{"detail": "no snapshots ingested yet"}`` only when no successful
#   imports exist AND no explicit ``snapshot_date`` was supplied.
# * Explicit pin to a non-existent date returns 200 with ``items: []``
#   (the explicit pin shifts the burden of existence-checking to the
#   caller — same rule as every other ``/stats/*`` endpoint).
#
# 422 boundaries (REQ-9 acceptance #4 / #5):
#
# * ``prefix`` >40 chars on either route → 422 (FastAPI's
#   ``Query(..., max_length=40)`` validator).
# * ``limit`` >500 on ``/brands`` → 422 (``Query(..., le=500)``).
# * ``limit`` >1000 on ``/models`` → 422 (``Query(..., le=1000)``).
# * ``brand`` query param missing on ``/models`` → 422
#   (``Query(...)`` with no default makes it required).
#
# Lookup endpoints DO NOT consume :class:`BrandModelFilters` — they
# accept only ``prefix`` / ``limit`` / ``snapshot_date`` plus (for
# ``/models``) the repeatable ``brand`` param. The 7-axis filter shape
# is reserved for the 5 filter-aware aggregates + ``/search`` (T03..T07).
#
# Append-only diff hygiene (mirrors the T01 banner above): both routes
# are declared at the END of the file so prior specs' route ordering +
# import groups stay stable. The schema imports for the response models
# live in a colocated ``# noqa: E402`` block immediately below this
# banner so the top-of-file import group is untouched.


from app.modules.vehicles.schemas import (  # noqa: E402
    BrandLookupResponse,
    BrandLookupRow,
    ModelLookupResponse,
    ModelLookupRow,
)


@router.get("/brands", response_model=BrandLookupResponse)
async def get_brands(
    prefix: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=500),
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> BrandLookupResponse:
    """REQ-1: distinct ``MARKE`` values + counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{brand, count}, ...]}`` sorted ASC
    by ``brand`` (case-insensitive ``LOWER(marke)``). NULL ``MARKE``
    rows are excluded.

    Query params:

    * ``prefix`` — optional, 0..40 chars. ``ILIKE prefix || '%'``
      case-insensitive match. >40 chars → 422.
    * ``limit`` — default 50, max 500. >500 → 422.
    * ``snapshot_date`` — optional ISO date. When omitted, defaults to
      the latest successfully-ingested snapshot via
      :func:`services.resolve_snapshot_date`.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists yet
    AND no explicit ``snapshot_date`` was supplied (mirrors every other
    ``/vehicles/*`` endpoint). An explicit pin to a non-existent date
    returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await services.list_brands(
        session,
        resolved,
        prefix=prefix,
        limit=limit,
    )
    return BrandLookupResponse(
        snapshot_date=resolved,
        items=[BrandLookupRow(**row) for row in rows],
    )


@router.get("/models", response_model=ModelLookupResponse)
async def get_models(
    brand: list[str] = Query(...),
    prefix: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=1000),
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> ModelLookupResponse:
    """REQ-2: distinct ``(MARKE, KOMERCINIS_PAV)`` pairs + counts for the
    given brand(s).

    Returns ``{snapshot_date, items: [{brand, model, count}, ...]}``
    sorted ASC by ``(brand, model)`` (case-insensitive). NULL ``MARKE``
    or ``KOMERCINIS_PAV`` rows are excluded.

    Query params:

    * ``brand`` — REQUIRED, repeatable (``?brand=BMW&brand=AUDI``);
      missing → 422.
    * ``prefix`` — optional, 0..40 chars; matched against
      ``KOMERCINIS_PAV`` case-insensitively. >40 chars → 422.
    * ``limit`` — default 50, max 1000 (per-brand autocomplete is
      well-bounded; publisher emits ~30 models per brand). >1000 → 422.
    * ``snapshot_date`` — optional; defaults to latest via
      :func:`services.resolve_snapshot_date`.

    Empty-DB-404 contract: same as :func:`get_brands` — 404 with body
    ``{"detail": "no snapshots ingested yet"}`` only when no successful
    import exists yet AND no explicit ``snapshot_date`` was supplied.
    An explicit pin to a non-existent date returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await services.list_models(
        session,
        resolved,
        brands=brand,
        prefix=prefix,
        limit=limit,
    )
    return ModelLookupResponse(
        snapshot_date=resolved,
        items=[ModelLookupRow(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-brand-model T04 — /stats/top-brands + /stats/top-models routes
# (REQ-3 / REQ-4). Both routes follow the T03 ``/stats/by-fuel`` envelope
# exactly:
#
# * ``Annotated[BrandModelFilters, Query()]`` (NOT ``Depends(...)``) —
#   the ``Annotated[..., Query()]`` form is the FastAPI 0.115 idiom for
#   using a Pydantic v2 BaseModel as a query-param dependency; the bare
#   ``Depends(BrandModelFilters)`` form crashes at request time because
#   default-factory fields ship the ``_HAS_DEFAULT_FACTORY_CLASS``
#   sentinel into validators (load-bearing learning from T03 — pinned
#   in notes.md).
# * ``response_model_exclude_defaults=True`` — drops the empty-default
#   ``applied_filters: {}`` from the JSON envelope when no filters are
#   supplied so ``set(body.keys()) == {"snapshot_date", "items"}``
#   stays byte-stable for the no-filter path.
# * Empty-DB-404 with byte-exact body ``{"detail": "no snapshots
#   ingested yet"}`` — same pattern as every other ``/vehicles/*``
#   endpoint.
# * ``has_filters`` predicate gates BOTH whether the helper receives the
#   filter object (so the no-filter SQL stays byte-identical to the
#   pre-T03 plan) AND whether the ``applied_filters`` echo is built.

from app.modules.vehicles.schemas import (  # noqa: E402
    StatsTopBrands,
    StatsTopModels,
    TopBrandItem,
    TopModelItem,
)


# ---------------------------------------------------------------------------
# feature-fleet-overview-trends T04 — ``BrandModelFilters`` Depends factory.
# ---------------------------------------------------------------------------
#
# Workaround for a known FastAPI 0.115+ quirk: when a handler has BOTH a
# ``Annotated[PydanticModel, Query()]`` envelope param AND a sibling
# scalar ``Query()`` param (e.g. ``limit``), FastAPI stops expanding the
# Pydantic model into individual query params and instead treats it as
# a single complex query param — which then 422s with
# ``loc=["query", "filters"]: Field required`` on every request.
#
# The standard ``Depends(BrandModelFilters)`` form crashes at request
# time on default-factory list fields (``Input should be a valid list,
# input_value=<factory>``) — see the load-bearing comment around the
# ``/stats/top-brands`` block where that constraint was first pinned.
#
# This factory unrolls the 8 ``BrandModelFilters`` axes into explicit
# query-param signatures so FastAPI's standard ``list[str]`` /
# ``int | None`` / ``Literal[...]`` query-param resolution applies. The
# factory then constructs the full Pydantic model so the
# ``model_validator`` (year-inversion 422) still fires at the same
# boundary the existing 5 ``Annotated[..., Query()]``-only endpoints
# enforce.
def _brand_model_filters_query(
    snapshot_date: date | None = None,
    brand: Annotated[list[str] | None, Query()] = None,
    model: Annotated[list[str] | None, Query()] = None,
    year_from: int | None = None,
    year_to: int | None = None,
    region: Annotated[list[str] | None, Query()] = None,
    fuel: Annotated[list[str] | None, Query()] = None,
    fuel_category: Annotated[list[str] | None, Query()] = None,
    owner_type: Annotated[list[str] | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    # polish-brand-model REQ-2 widening (additive, optional defaults).
    include_unknown: bool = False,
    kategorija_klase_code: Annotated[list[str] | None, Query()] = None,
    kilmes_salis: Annotated[list[str] | None, Query()] = None,
    gamybos_metai_gte: int | None = None,
    gamybos_metai_lte: int | None = None,
    rida_gte: int | None = None,
    rida_lte: int | None = None,
) -> BrandModelFilters:
    """Construct :class:`BrandModelFilters` from individual query-param
    signatures so FastAPI doesn't collapse the envelope into a single
    complex param when sibling scalar Query params are present
    (feature-fleet-overview-trends T04). ``status`` is typed as
    ``str | None`` here because the Pydantic ``Literal["T", "N"]``
    validator on the model itself is the canonical 422 boundary.

    Pydantic ``ValidationError`` raised by the model's validators (e.g.
    year-range inversion, list-too-long) is caught and re-raised as a
    FastAPI :class:`RequestValidationError` so the HTTP boundary surfaces
    a standard 422 response — matching the contract every other
    ``Annotated[BrandModelFilters, Query()]`` endpoint already enforces.
    """

    try:
        return BrandModelFilters(
            snapshot_date=snapshot_date,
            brand=brand or [],
            model=model or [],
            year_from=year_from,
            year_to=year_to,
            region=region or [],
            fuel=fuel or [],
            fuel_category=fuel_category or [],
            owner_type=owner_type or [],
            status=status,  # type: ignore[arg-type]
            include_unknown=include_unknown,
            kategorija_klase_code=kategorija_klase_code or [],
            kilmes_salis=kilmes_salis or [],
            gamybos_metai_gte=gamybos_metai_gte,
            gamybos_metai_lte=gamybos_metai_lte,
            rida_gte=rida_gte,
            rida_lte=rida_lte,
        )
    except PydanticValidationError as exc:
        raise RequestValidationError(errors=exc.errors()) from exc


@router.get(
    "/stats/top-brands",
    response_model=StatsTopBrands,
    response_model_exclude_defaults=True,
)
async def get_stats_top_brands(
    filters: Annotated[BrandModelFilters, Depends(_brand_model_filters_query)],
    limit: Annotated[int | None, Query(ge=1, le=20)] = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsTopBrands:
    """REQ-3: top-brands aggregate (top-N + ``Other``), filter-aware.

    Per-``MARKE`` counts for the resolved snapshot, optionally narrowed
    by the 7-axis :class:`BrandModelFilters` envelope. Items are sorted
    by ``count`` desc; the response contains AT MOST ``limit + 1`` entries
    (top-``limit`` + a single ``"Other"`` roll-up). When ≤``limit``
    distinct brands match, ``"Other"`` is OMITTED.

    ``limit`` (feature-fleet-overview-trends REQ-2): OPTIONAL,
    bounded ``[1, 20]`` (Pydantic 422 outside the range). When omitted,
    the helper falls back to the legacy default of 20 so existing
    callers see byte-equivalent behaviour.

    ``applied_filters`` echo + 422 boundaries (year inversion / list
    >200 / bad status) follow the T03 ``/stats/by-fuel`` precedent
    verbatim. Empty-DB-404 contract mirrors every other
    ``/vehicles/*`` endpoint: 404 only when no successful import exists
    AND no explicit ``snapshot_date`` was supplied. An explicit pin to
    a non-existent date returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    has_filters = filters.has_user_filter()

    rows = await stats.stats_top_brands(
        session,
        resolved,
        filters=filters,
        limit=limit,
    )

    applied: dict[str, Any] = {}
    if has_filters:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()

    return StatsTopBrands(
        snapshot_date=resolved,
        items=[TopBrandItem(**row) for row in rows],
        applied_filters=applied,
    )


@router.get(
    "/stats/top-models",
    response_model=StatsTopModels,
    response_model_exclude_defaults=True,
)
async def get_stats_top_models(
    filters: Annotated[BrandModelFilters, Query()],
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsTopModels:
    """REQ-4: top-models aggregate (top-15 + ``Other``), filter-aware.

    Per-``(MARKE, KOMERCINIS_PAV)`` counts for the resolved snapshot,
    optionally narrowed by the 7-axis :class:`BrandModelFilters`
    envelope. Items are sorted by ``count`` desc; the response contains
    AT MOST 16 entries (top-15 + a single ``"Other"`` roll-up where
    BOTH ``brand`` and ``model`` carry the literal ``"Other"``). When
    ≤15 distinct ``(brand, model)`` pairs match, ``"Other"`` is
    OMITTED.

    Same envelope contract as :func:`get_stats_top_brands` — see that
    handler's docstring for the ``applied_filters`` echo + 422 boundary
    + empty-DB-404 rules.
    """

    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    has_filters = filters.has_user_filter()

    rows = await stats.stats_top_models(
        session,
        resolved,
        filters=filters,
    )

    applied: dict[str, Any] = {}
    if has_filters:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()

    return StatsTopModels(
        snapshot_date=resolved,
        items=[TopModelItem(**row) for row in rows],
        applied_filters=applied,
    )


# ---------------------------------------------------------------------------
# dashboard-brand-model T05 — /stats/by-year route (REQ-5).
#
# Mounts the fixed-31-bucket year-distribution aggregate on the same
# envelope contract established by T03/T04:
#
# * ``Annotated[BrandModelFilters, Query()]`` (NOT ``Depends(...)``) —
#   the FastAPI 0.115 idiom for using a Pydantic v2 BaseModel as a
#   query-param dependency (load-bearing learning from T03 — bare
#   ``Depends(BrandModelFilters)`` form crashes at request time because
#   default-factory fields ship the ``_HAS_DEFAULT_FACTORY_CLASS``
#   sentinel into validators).
# * ``response_model_exclude_defaults=True`` — drops the empty-default
#   ``applied_filters: {}`` from the JSON envelope when no filters are
#   supplied so ``set(body.keys()) == {"snapshot_date", "items"}`` stays
#   byte-stable for the no-filter path (mirrors T03/T04).
# * Empty-DB-404 with byte-exact body ``{"detail": "no snapshots
#   ingested yet"}`` — same pattern as every other ``/vehicles/*``
#   endpoint.
# * ``has_filters`` predicate gates BOTH whether the helper receives the
#   filter object (so the no-filter SQL stays byte-identical to the
#   plain CASE-only path) AND whether the ``applied_filters`` echo is
#   built.

from app.modules.vehicles.schemas import (  # noqa: E402
    StatsByYear,
    YearBucketItem,
)


@router.get(
    "/stats/by-year",
    response_model=StatsByYear,
    response_model_exclude_defaults=True,
)
async def get_stats_by_year(
    filters: Annotated[BrandModelFilters, Query()],
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByYear:
    """REQ-5: per-``GAMYBOS_METAI`` counts in a fixed 31-bucket layout,
    filter-aware.

    Items list is ALWAYS exactly 31 entries in fixed order: 30 individual
    years from ``[snapshot_year - 29 .. snapshot_year]`` (most-recent
    first) plus a final ``">30 yrs"`` catch-all bucket aggregating both
    NULL ``GAMYBOS_METAI`` rows AND rows with year < ``snapshot_year -
    29``. Zero-count buckets ARE INCLUDED so the chart renders all 31
    slots regardless of the snapshot's distribution.

    ``applied_filters`` echo + 422 boundaries (year inversion / list
    >200 / bad status) follow the T03/T04 envelope verbatim. Empty-DB-404
    contract mirrors every other ``/vehicles/*`` endpoint: 404 only when
    no successful import exists AND no explicit ``snapshot_date`` was
    supplied. An explicit pin to a non-existent date returns 200 with
    every bucket carrying ``count=0``.
    """

    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    has_filters = filters.has_user_filter()

    rows = await stats.stats_by_year(
        session,
        resolved,
        filters=filters,
    )

    applied: dict[str, Any] = {}
    if has_filters:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()

    return StatsByYear(
        snapshot_date=resolved,
        items=[YearBucketItem(**row) for row in rows],
        applied_filters=applied,
    )


# ---------------------------------------------------------------------------
# dashboard-brand-model T06 — /stats/by-region route (REQ-6, filter-aware).
#
# Mounts the lookup-FK aggregate on the same envelope contract established
# by T03/T04/T05:
#
# * ``Annotated[BrandModelFilters, Query()]`` (NOT ``Depends(...)``) —
#   FastAPI 0.115 idiom for using a Pydantic v2 BaseModel as a
#   query-param dependency (load-bearing learning from T03 — bare
#   ``Depends(BrandModelFilters)`` form crashes at request time because
#   default-factory fields ship the ``_HAS_DEFAULT_FACTORY_CLASS``
#   sentinel into validators).
# * ``response_model_exclude_defaults=True`` — drops the empty-default
#   ``applied_filters: {}`` from the JSON envelope when no filters are
#   supplied so ``set(body.keys()) == {"snapshot_date", "items"}`` stays
#   byte-stable for the no-filter path (mirrors T03/T04/T05).
# * Empty-DB-404 with byte-exact body ``{"detail": "no snapshots
#   ingested yet"}`` — same pattern as every other ``/vehicles/*``
#   endpoint.
# * ``has_filters`` predicate gates BOTH whether the helper receives the
#   filter object (so the no-filter SQL stays byte-identical to the
#   legacy ``/stats/by-county`` path) AND whether the
#   ``applied_filters`` echo is built.
#
# Distinct from the legacy ``/stats/by-county`` (fleet-overview REQ-5):
#   * ``/stats/by-county`` is filter-unaware (no ``BrandModelFilters``).
#   * ``/stats/by-region`` IS the brand-model dashboard's filter-aware
#     view of the same dimension. Both endpoints survive side by side —
#     fleet-overview's existing tests + frontend continue to call
#     ``/stats/by-county``; brand-model calls ``/stats/by-region``.

from app.modules.vehicles.schemas import (  # noqa: E402
    RegionStatItem,
    StatsByRegion,
)


@router.get(
    "/stats/by-region",
    response_model=StatsByRegion,
    response_model_exclude_defaults=True,
)
async def get_stats_by_region(
    filters: Annotated[BrandModelFilters, Query()],
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByRegion:
    """REQ-6: per-``APSKRITIS`` counts for the resolved snapshot, filter-aware.

    Returns ``{snapshot_date, items: [{apskritis_code,
    apskritis_description_en, count}, ...]}`` sorted by ``count`` desc.
    Rows with NULL ``apskritis_id`` collapse into a single ``"Unknown"``
    bucket (only included when its count > 0). Counties absent from the
    snapshot (after filtering) are OMITTED from the response.

    Filter-aware: the 7-axis :class:`BrandModelFilters` envelope narrows
    the underlying fact-table SELECT BEFORE ``GROUP BY`` runs. The
    ``region`` axis collapses the response to the matching counties;
    other axes (``brand`` / ``fuel`` / ``year_from`` / ``year_to`` /
    ``owner_type`` / ``status``) AND-combine over the same SELECT.

    ``applied_filters`` echo + 422 boundaries (year inversion / list
    >200 / bad status) follow the T03/T04/T05 envelope verbatim.
    Empty-DB-404 contract mirrors every other ``/vehicles/*`` endpoint:
    404 only when no successful import exists AND no explicit
    ``snapshot_date`` was supplied.
    """

    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    has_filters = filters.has_user_filter()

    rows = await stats.stats_by_region(
        session,
        resolved,
        filters=filters,
    )

    applied: dict[str, Any] = {}
    if has_filters:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()

    return StatsByRegion(
        snapshot_date=resolved,
        items=[RegionStatItem(**row) for row in rows],
        applied_filters=applied,
    )


# ---------------------------------------------------------------------------
# dashboard-brand-model T07 — /search route (REQ-8).
#
# Cursor-paginated (offset-keyed via the existing Page[T] envelope) row
# search over vehicle_snapshots, filtered by the 7-axis BrandModelFilters
# envelope.
#
# Implementer choice (per tasks.md T07 description): subclass
# :class:`TableQuery` with a tighter ``page_size`` cap of 50 (vs the
# default 100) so ``app/core/pagination.py`` shape stays stable for
# every other adopter (snapshots, lookups). The subclass lives below
# alongside the route to keep the cap localised to the brand-model
# search surface.
#
# Filter whitelist on TableQuery is intentionally EMPTY — filter inputs
# are explicit query params owned by BrandModelFilters, NOT the generic
# ``filter[<col>]=<v>`` mechanism. The two filter shapes share the URL
# query string but never overlap at the parser level.
#
# Sort whitelist (per spec REQ-8): ``{marke, komercinis_pav,
# gamybos_metai, rida}``. Default sort (when ``query.sort`` is unset) is
# ``marke ASC, komercinis_pav ASC`` — applied in services.search_vehicles
# BEFORE delegating to ``paginate_query``.
#
# Empty-DB-404 contract mirrors every other ``/vehicles/*`` endpoint:
# 404 only when no successful import exists AND no explicit
# ``snapshot_date`` was supplied. A populated snapshot whose filter
# excludes every row returns 200 with ``items: []`` and ``total: 0`` —
# distinct from the empty-DB state.

from pydantic import Field as _Field  # noqa: E402

from app.modules.vehicles.schemas import VehicleSearchRow  # noqa: E402


class BrandModelSearchQuery(TableQuery):
    """Brand-model ``/search`` page-size cap subclass.

    Tightens :class:`TableQuery.page_size` from the default ``le=100``
    bound to ``le=50`` per spec REQ-8 — without altering the shared
    :mod:`app.core.pagination` schema (the cap matters only on this
    surface; the table-foundation default keeps shipping at 100). The
    ``Field(default=25, le=50)`` redeclaration overrides the parent
    field's bounds while preserving every other validator (the
    single-column-sort invariant on ``sort``, etc.).
    """

    page_size: int = _Field(default=25, ge=1, le=50)


_search_query = table_query(
    allowed_sort_columns={"marke", "komercinis_pav", "gamybos_metai", "rida"},
    allowed_filter_columns=set(),
)


def _build_brand_model_search_query(
    base: TableQuery = Depends(_search_query),
) -> BrandModelSearchQuery:
    """Re-validate the parsed :class:`TableQuery` against the tighter
    ``page_size`` cap of 50 (REQ-8).

    The :func:`table_query` factory ships a parser that emits a base
    :class:`TableQuery` with the default ``le=100`` cap. We re-wrap the
    parsed shape in :class:`BrandModelSearchQuery` so its
    ``page_size`` validator runs against the tighter ``le=50`` bound.
    Pydantic's ``ValidationError`` propagates through FastAPI as 422.
    """

    return BrandModelSearchQuery(
        page=base.page,
        page_size=base.page_size,
        sort=base.sort,
        search=base.search,
        filters=base.filters,
    )


@router.get("/search", response_model=Page[VehicleSearchRow])
async def search_vehicles(
    filters: Annotated[BrandModelFilters, Query()],
    query: BrandModelSearchQuery = Depends(_build_brand_model_search_query),
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> Page[VehicleSearchRow]:
    """REQ-8: cursor-paginated search over ``vehicle_snapshots``,
    filtered by the 7-axis :class:`BrandModelFilters` envelope.

    Returns ``Page[VehicleSearchRow]`` — items, total, page, page_size.
    The 7 result-table columns specified in the spec
    (``MARKE``, ``KOMERCINIS_PAV``, ``GAMYBOS_METAI``, ``DEGALAI``,
    ``APSKRITIS``, ``RIDA``, ``DAE_STATUSAS``) are projected on each row
    plus the resolved ``snapshot_date``.

    Sort whitelist: ``{marke, komercinis_pav, gamybos_metai, rida}`` —
    ``?sort=description_en`` (or any other column) surfaces 422 from the
    ``table_query`` dependency BEFORE SQL runs. Default sort is
    ``marke ASC, komercinis_pav ASC``.

    Page size: default 25, **max 50** (tighter than the
    :class:`app.core.pagination.TableQuery` default of 100, per spec
    REQ-8 — search rows render in a ``<DataTable>`` with rich columns
    and 50 keeps row height tractable). The cap is enforced by the
    :class:`BrandModelSearchQuery` subclass declared above.

    Filter whitelist on the ``TableQuery`` shape is intentionally empty:
    filter inputs are owned by :class:`BrandModelFilters` (multi-value
    repeating query params), NOT by the generic ``filter[<col>]=<v>``
    mechanism. Unknown filter keys on the URL are IGNORED (FastAPI
    default), preserving forward-compatibility with the frontend's
    typed search-schema serialiser.

    Empty-DB-404 contract: 404 only when no successful import exists
    AND no explicit ``snapshot_date`` was supplied — same byte-exact
    body ``{"detail": "no snapshots ingested yet"}`` as every other
    ``/vehicles/*`` endpoint. A populated snapshot whose filter
    excludes every row returns 200 with ``items: []`` and ``total: 0``.
    """

    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    has_filters = filters.has_user_filter()
    # has_filters is computed but search_vehicles always receives the
    # full filter object so default `include_unknown=False` adds the
    # Nuasmeninta-exclusion predicate (polish-brand-model REQ-6).
    _ = has_filters

    return await services.search_vehicles(
        session,
        resolved,
        filters,
        query,
    )


# ---------------------------------------------------------------------------
# dashboard-regional T01 — /stats/regional/by-region (REQ-1).
#
# Distinct from the existing ``/stats/by-region`` (dashboard-brand-model
# T06, filter-aware, county-only, ``apskritis_code`` keyed) and
# ``/stats/by-county`` (fleet-overview REQ-5, county-only) routes —
# this endpoint is GRANULARITY-AWARE: a ``Literal["county",
# "municipality"]`` query param dispatches to either an ``apskritis``
# or ``savivaldybe`` LEFT-JOIN ``GROUP BY``. The new URL prefix
# ``/stats/regional/`` segregates the Regional Distribution dashboard's
# routes from both prior families and avoids the path collision that
# would otherwise occur when Starlette's first-match rule routes
# every ``/stats/by-region`` request to the brand-model handler
# regardless of query string.
#
# Class names (`StatsRegionalByRegion`, `RegionalCountItem`,
# `Granularity`) carry the ``Regional`` prefix to avoid collision with
# the existing brand-model ``StatsByRegion`` / ``RegionStatItem``
# classes already exported from :mod:`schemas`.
#
# T01 ships only the happy-path ``granularity=county`` route; T04 will
# layer the ``municipality`` dispatch path + the invalid-granularity
# 422 + the empty-DB-404 test onto the same handler. The route already
# accepts the ``granularity`` query param + dispatches to the helper so
# T04 only needs to widen :func:`regional.stats_by_region` to the
# municipality branch.

from app.modules.vehicles import regional  # noqa: E402
from app.modules.vehicles.schemas import (  # noqa: E402
    Granularity,
    RegionalCountItem,
    StatsRegionalByRegion,
)


@router.get(
    "/stats/regional/by-region",
    response_model=StatsRegionalByRegion,
)
async def get_stats_regional_by_region(
    granularity: Granularity = "county",
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionalByRegion:
    """REQ-1 / REQ-2: per-region counts for the resolved snapshot.

    Returns ``{snapshot_date, granularity, items: [{region_code,
    region_description_en, count}, ...]}`` sorted by ``count`` desc.
    Rows with NULL region FK collapse into a single ``"Unknown"``
    bucket (only included when its count > 0). Regions absent from the
    snapshot are OMITTED from the response.

    Granularity discriminator: ``"county"`` (default) joins
    ``apskritis`` (10 buckets); ``"municipality"`` joins
    ``savivaldybe`` (60 buckets). Invalid values surface 422 from
    FastAPI / pydantic literal validation BEFORE the handler runs.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists
    yet AND no explicit ``snapshot_date`` was supplied. An explicit
    pin to a non-existent date returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await regional.stats_by_region(
        session,
        resolved,
        granularity=granularity,
    )
    return StatsRegionalByRegion(
        snapshot_date=resolved,
        granularity=granularity,
        items=[RegionalCountItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-regional T05 — /stats/regional/composition (REQ-5).
#
# Single ``GROUP BY region_code`` with conditional aggregates feeds both
# regional ranking widgets (corporate-concentration + avg-age) in one
# round-trip. Mounted as a sibling of ``/stats/regional/by-region`` —
# same ``Granularity`` Literal, same snapshot-default + empty-DB-404
# contract. Per-region composition for a SINGLE region (REQ-4) is a
# separate endpoint shipped by T07 at ``/stats/region/{region_code}/composition``.

from app.modules.vehicles.schemas import (  # noqa: E402
    RegionalCompositionItem,
    StatsRegionalComposition,
)


@router.get(
    "/stats/regional/composition",
    response_model=StatsRegionalComposition,
)
async def get_stats_regional_composition(
    granularity: Granularity = "county",
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionalComposition:
    """REQ-5: per-region composition aggregates (one query, two ranking widgets).

    Returns ``{snapshot_date, granularity, items: [{region_code,
    region_description_en, total, juridinis, juridinis_pct,
    avg_vehicle_age_years}, ...]}`` in ``region_code`` ascending order.
    The client sorts client-side per ranking display (corporate
    concentration desc; avg-age desc with NULL skip). ``juridinis_pct``
    is rounded server-side to 4 decimals; ``avg_vehicle_age_years`` is
    null when no rows in the bucket carry a non-NULL
    ``vehicle_age_years``.

    Granularity discriminator: ``"county"`` (default) joins
    ``apskritis`` (10 buckets); ``"municipality"`` GROUPs by the
    free-text ``savivaldybe`` column (60 buckets in production data).
    Invalid values surface 422 from FastAPI / pydantic literal
    validation BEFORE the handler runs.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists
    yet AND no explicit ``snapshot_date`` was supplied. An explicit
    pin to a non-existent date returns 200 with ``items: []``.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await regional.stats_by_region_composition(
        session,
        resolved,
        granularity=granularity,
    )
    return StatsRegionalComposition(
        snapshot_date=resolved,
        granularity=granularity,
        items=[RegionalCompositionItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-regional T06 — /stats/region/{region_code}/brands (REQ-3).
#
# Drill-down endpoint: top-10 ``MARKE`` counts within a single region
# (county OR municipality). Granularity is INFERRED from the path
# parameter — the helper looks up ``region_code`` in ``apskritis.code``
# first (county wins on ambiguous ties per the docstring), then falls
# back to the snapshot's free-text ``vehicle_snapshots.savivaldybe``
# column. Unknown ``region_code`` (matches neither) raises
# :class:`regional.UnknownRegionError`, which the route maps to 404
# with body ``{"detail": "region not found"}``.
#
# URL prefix is ``/stats/region/`` (singular), distinct from the
# multi-region ``/stats/regional/`` family — the singular path is the
# drill-down "give me one region's data" surface, while
# ``/stats/regional/`` aggregates across all regions.

from app.modules.vehicles.schemas import (  # noqa: E402
    RegionBrandItem,
    StatsRegionBrands,
)


@router.get(
    "/stats/region/{region_code}/brands",
    response_model=StatsRegionBrands,
)
async def get_stats_region_brands(
    region_code: str,
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionBrands:
    """REQ-3: top-10 ``MARKE`` counts within a single region.

    Returns ``{snapshot_date, region_code, granularity, items:
    [{marke, count}, ...]}`` sorted by ``count`` desc, ≤10 items.
    ``granularity`` is inferred from ``region_code``: county-coded
    regions (matching ``apskritis.code``, e.g. ``"VIL"``, ``"KAU"``)
    return ``"county"``; municipality-coded regions (matching the
    snapshot's free-text ``vehicle_snapshots.savivaldybe`` column,
    e.g. ``"Vilniaus m. sav."``) return ``"municipality"``. Ambiguous
    codes that match BOTH lookups prefer county per REQ-3 docstring.

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists
    yet AND no explicit ``snapshot_date`` was supplied. Unknown
    ``region_code`` (matches neither lookup, but a snapshot DOES
    exist) returns 404 with byte-exact body ``{"detail": "region not
    found"}``.

    ``Nuasmeninta`` ``MARKE`` rows are pass-through and appear as a
    ``"Nuasmeninta"`` brand bucket if they fall in the top 10 (matches
    fleet-overview's GDPR-pseudonymisation pass-through rule).
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    try:
        granularity, rows = await regional.stats_region_brands(
            session,
            resolved,
            region_code,
        )
    except regional.UnknownRegionError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="region not found",
        ) from exc

    return StatsRegionBrands(
        snapshot_date=resolved,
        region_code=region_code,
        granularity=granularity,
        items=[RegionBrandItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-regional T07 — /stats/region/{region_code}/composition (REQ-4).
#
# Drill-down endpoint: urban/rural classification + owner-type split +
# avg vehicle age for a single region. Granularity is INFERRED from the
# path parameter exactly like T06's /brands route — county wins on
# ambiguous ties. Urban classification compares each row's
# ``savivaldybe`` against the canonical 5-entry ``URBAN_MUNICIPALITIES``
# frozenset (T02). Unknown ``region_code`` (matches neither lookup but
# a snapshot DOES exist) raises ``regional.UnknownRegionError`` →
# 404 byte-exact ``{"detail": "region not found"}``. Empty-DB →
# 404 byte-exact ``{"detail": "no snapshots ingested yet"}`` (precedes
# the unknown-region check).
#
# ``response_model_exclude_defaults=True`` so the ``OwnerTypeSplit``
# fields default to 0 and are omitted from the wire format when their
# bucket is empty — implementing the spec's "appears only when rows
# with NULL ``vald_tipas_id`` exist" contract for the ``unknown``
# bucket (and incidentally for ``fizinis`` / ``juridinis`` when those
# axes are empty too — harmless because the client treats absent-or-
# zero identically).

from app.modules.vehicles.schemas import (  # noqa: E402
    StatsRegionComposition,
)


@router.get(
    "/stats/region/{region_code}/composition",
    response_model=StatsRegionComposition,
    response_model_exclude_defaults=True,
)
async def get_stats_region_composition(
    region_code: str,
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionComposition:
    """REQ-4: per-region urban/rural + owner-type + avg vehicle age.

    Returns ``{snapshot_date, region_code, granularity, urban_rural:
    {urban, rural}, owner_type: {fizinis, juridinis, unknown?},
    avg_vehicle_age_years}``. ``granularity`` is inferred from
    ``region_code`` (county wins on ambiguous ties). The ``unknown``
    key inside ``owner_type`` is omitted from the JSON response when
    no rows in the region have NULL ``vald_tipas_id`` (per
    ``response_model_exclude_defaults=True``).

    Empty-DB-404 contract: returns 404 with body ``{"detail": "no
    snapshots ingested yet"}`` only when no successful import exists
    yet AND no explicit ``snapshot_date`` was supplied. Unknown
    ``region_code`` (matches neither ``apskritis.code`` nor any value
    in the snapshot's ``vehicle_snapshots.savivaldybe`` column, but a
    snapshot DOES exist) returns 404 with byte-exact body
    ``{"detail": "region not found"}``.

    Urban classification: a row is urban iff its ``savivaldybe`` is a
    member of the canonical 5-entry ``URBAN_MUNICIPALITIES`` frozenset
    (``Vilniaus m. sav.``, ``Kauno m. sav.``, ``Klaipėdos m. sav.``,
    ``Šiaulių m. sav.``, ``Panevėžio m. sav.``). For a county region,
    urban = sum across the urban municipalities falling inside it; for
    a municipality region, the whole region is either urban or rural.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    try:
        granularity, composition = await regional.stats_region_composition(
            session,
            resolved,
            region_code,
        )
    except regional.UnknownRegionError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="region not found",
        ) from exc

    return StatsRegionComposition(
        snapshot_date=resolved,
        region_code=region_code,
        granularity=granularity,
        urban_rural=composition["urban_rural"],
        owner_type=composition["owner_type"],
        avg_vehicle_age_years=composition["avg_vehicle_age_years"],
    )


# ---------------------------------------------------------------------------
# feature-regional-drilldown — 6 region-scoped drill-down endpoints (REQ-1..6).
# ---------------------------------------------------------------------------
#
# All 6 share the same shape: empty-DB-404 precedes UnknownRegionError-404.
# Empty-DB body is byte-exact ``{"detail": "no snapshots ingested yet"}``;
# unknown-region body is byte-exact ``{"detail": "unknown region"}``
# (deliberately distinct from the existing ``…/brands`` and
# ``…/composition`` ``"region not found"`` per spec decision 6 — see
# design.md "404-string note").

from app.modules.vehicles.schemas import (  # noqa: E402
    RegionAgeMileageCell,
    RegionEvAdoptionItem,
    RegionFuelMixItem,
    RegionOriginMixItem,
    RegionTopModelItem,
    StatsRegionAgeMileage,
    StatsRegionAvgAge,
    StatsRegionEvAdoption,
    StatsRegionFuelMix,
    StatsRegionOriginMix,
    StatsRegionTopModels,
)


@router.get(
    "/stats/region/{region_code}/age-mileage",
    response_model=StatsRegionAgeMileage,
)
async def get_stats_region_age_mileage(
    region_code: str,
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionAgeMileage:
    """REQ-1: 7x6 age-by-mileage matrix scoped to a single region."""
    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    try:
        granularity, rows = await regional.stats_region_age_mileage(
            session, resolved, region_code
        )
    except regional.UnknownRegionError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="unknown region",
        ) from exc
    return StatsRegionAgeMileage(
        snapshot_date=resolved,
        region_code=region_code,
        granularity=granularity,
        items=[RegionAgeMileageCell(**row) for row in rows],
    )


@router.get(
    "/stats/region/{region_code}/fuel-mix",
    response_model=StatsRegionFuelMix,
)
async def get_stats_region_fuel_mix(
    region_code: str,
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionFuelMix:
    """REQ-2: per-fuel-category counts scoped to a single region."""
    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    try:
        granularity, rows = await regional.stats_region_fuel_mix(
            session, resolved, region_code
        )
    except regional.UnknownRegionError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="unknown region",
        ) from exc
    return StatsRegionFuelMix(
        snapshot_date=resolved,
        region_code=region_code,
        granularity=granularity,
        items=[RegionFuelMixItem(**row) for row in rows],
    )


@router.get(
    "/stats/region/{region_code}/ev-adoption",
    response_model=StatsRegionEvAdoption,
)
async def get_stats_region_ev_adoption(
    region_code: str,
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionEvAdoption:
    """REQ-3: EV-adoption % per registration year, last 10 years inclusive."""
    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    try:
        granularity, rows = await regional.stats_region_ev_adoption(
            session, resolved, region_code
        )
    except regional.UnknownRegionError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="unknown region",
        ) from exc
    return StatsRegionEvAdoption(
        snapshot_date=resolved,
        region_code=region_code,
        granularity=granularity,
        items=[RegionEvAdoptionItem(**row) for row in rows],
    )


@router.get(
    "/stats/region/{region_code}/top-models",
    response_model=StatsRegionTopModels,
)
async def get_stats_region_top_models(
    region_code: str,
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionTopModels:
    """REQ-4: top-10 ``(MARKE, KOMERCINIS_PAV)`` pairs scoped to a region."""
    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    try:
        granularity, rows = await regional.stats_region_top_models(
            session, resolved, region_code
        )
    except regional.UnknownRegionError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="unknown region",
        ) from exc
    return StatsRegionTopModels(
        snapshot_date=resolved,
        region_code=region_code,
        granularity=granularity,
        items=[RegionTopModelItem(**row) for row in rows],
    )


@router.get(
    "/stats/region/{region_code}/avg-age",
    response_model=StatsRegionAvgAge,
)
async def get_stats_region_avg_age(
    region_code: str,
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionAvgAge:
    """REQ-5: single-figure average vehicle age scoped to a single region."""
    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    try:
        granularity, payload = await regional.stats_region_avg_age(
            session, resolved, region_code
        )
    except regional.UnknownRegionError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="unknown region",
        ) from exc
    return StatsRegionAvgAge(
        snapshot_date=resolved,
        region_code=region_code,
        region_name=payload["region_name"],
        granularity=granularity,
        avg_age_years=payload["avg_age_years"],
        count=payload["count"],
    )


@router.get(
    "/stats/region/{region_code}/origin-mix",
    response_model=StatsRegionOriginMix,
)
async def get_stats_region_origin_mix(
    region_code: str,
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegionOriginMix:
    """REQ-6: 4-bucket Domestic/EU/Non-EU/Unknown breakdown scoped to region.

    Reuses the Wave 1 ``services._classify_origin_bloc()`` SQL helper
    (single source of truth for the ADR-0025 4-bucket rule).
    """
    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    try:
        granularity, rows = await regional.stats_region_origin_mix(
            session, resolved, region_code
        )
    except regional.UnknownRegionError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="unknown region",
        ) from exc
    return StatsRegionOriginMix(
        snapshot_date=resolved,
        region_code=region_code,
        granularity=granularity,
        items=[RegionOriginMixItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-age-mileage T04 — /stats/by-production-year +
# /stats/by-first-lt-reg-year (REQ-1, REQ-2).
# ---------------------------------------------------------------------------
#
# Both endpoints return a stable 33-label sequence (31 individual years in
# chronological order + ``">30 yrs"`` + ``"Unknown"``). Empty-DB-404
# contract is identical to :func:`get_stats_by_age` — fires only when no
# successful import exists yet AND no explicit ``snapshot_date`` was
# supplied. An explicit pin to a non-existent date returns 200 with all 33
# zero-count buckets.
#
# Late import of the per-endpoint schemas to keep the file's import-block
# scoped to feature deltas (mirrors the brand-model T04..T07 precedent on
# this same module).

from app.modules.vehicles.schemas import (  # noqa: E402
    AgeMileageMatrixCell,
    AvgMileageByAgeItem,
    BucketCountItem,
    HighMileageSegmentItem,
    StatsAgeMileageMatrix,
    StatsAvgMileageByAge,
    StatsByBodyType,
    StatsByFirstLtRegYear,
    StatsByMileage,
    StatsByProductionYear,
    StatsHighMileageSegments,
)


@router.get("/stats/by-production-year", response_model=StatsByProductionYear)
async def get_stats_by_production_year(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByProductionYear:
    """REQ-1: production-year histogram for the resolved snapshot.

    Returns ``{snapshot_date, items: [{bucket, count}, ...]}`` where
    items is ALWAYS a 33-element list in chronological order: 31
    individual year buckets ``[snapshot_year - 30 .. snapshot_year]``
    (oldest first), then ``">30 yrs"``, then ``"Unknown"``. Buckets
    with ``count == 0`` ARE INCLUDED so the client renders a stable bar
    chart without padding the response on the frontend.

    Bucketing rules (per REQ-1 acceptance):

    * Individual year ``Y'`` for rows with ``GAMYBOS_METAI = Y'`` where
      ``snapshot_year - 30 <= Y' <= snapshot_year``.
    * ``">30 yrs"`` for rows with ``GAMYBOS_METAI < snapshot_year - 30``.
    * ``"Unknown"`` for rows with NULL ``GAMYBOS_METAI``.

    Empty-DB-404 contract: same as :func:`get_stats_by_age` — 404 with
    body ``{"detail": "no snapshots ingested yet"}`` only when no
    explicit ``snapshot_date`` was supplied AND no successful imports
    exist; an explicit pin to a non-existent date returns 200 with all
    33 zero-count buckets.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_production_year(session, resolved)
    return StatsByProductionYear(
        snapshot_date=resolved,
        items=[BucketCountItem(**row) for row in rows],
    )


@router.get("/stats/by-first-lt-reg-year", response_model=StatsByFirstLtRegYear)
async def get_stats_by_first_lt_reg_year(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByFirstLtRegYear:
    """REQ-2: first-LT-registration-year histogram for the resolved snapshot.

    Same 33-element list shape as :func:`get_stats_by_production_year`,
    but bucketing on ``EXTRACT(YEAR FROM PIRM_REG_DATA_LT)`` instead of
    ``GAMYBOS_METAI``. The two endpoints index different real-world
    events: REQ-1 captures manufacturing waves; REQ-2 captures LT-import
    waves.

    REQ-2 distinctness: a row with ``GAMYBOS_METAI = 2010`` and
    ``PIRM_REG_DATA_LT = '2024-03-15'`` lands in ``"2010"`` for REQ-1
    and in ``"2024"`` here.

    Empty-DB-404 contract: identical to
    :func:`get_stats_by_production_year`.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_first_lt_reg_year(session, resolved)
    return StatsByFirstLtRegYear(
        snapshot_date=resolved,
        items=[BucketCountItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-age-mileage T05 — /stats/by-mileage (REQ-3).
# ---------------------------------------------------------------------------
#
# Fixed 7-bucket histogram over ``RIDA``. Empty-DB-404 contract is
# identical to :func:`get_stats_by_production_year` — fires only when no
# successful import exists yet AND no explicit ``snapshot_date`` was
# supplied. Items list is ALWAYS exactly 7 entries in
# ``MILEAGE_BUCKETS_ORDER`` order, including zero-count buckets.


@router.get("/stats/by-mileage", response_model=StatsByMileage)
async def get_stats_by_mileage(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByMileage:
    """REQ-3: mileage histogram for the resolved snapshot.

    Returns ``{snapshot_date, items: [{bucket, count}, ...]}`` where
    items is ALWAYS a 7-element list in ``MILEAGE_BUCKETS_ORDER`` order
    (``"<50k"``, ``"50-100k"``, ``"100-200k"``, ``"200-300k"``,
    ``"300-500k"``, ``">500k"``, ``"Unknown"``). Buckets with ``count
    == 0`` ARE INCLUDED so the client renders a stable bar chart without
    padding the response on the frontend.

    Bucketing rules (half-open km boundaries, per REQ-3 acceptance):

    * ``"<50k"``     — ``RIDA < 50000``
    * ``"50-100k"``  — ``50000 <= RIDA < 100000``
    * ``"100-200k"`` — ``100000 <= RIDA < 200000``
    * ``"200-300k"`` — ``200000 <= RIDA < 300000``
    * ``"300-500k"`` — ``300000 <= RIDA < 500000``
    * ``">500k"``    — ``RIDA >= 500000``
    * ``"Unknown"``  — ``RIDA IS NULL``

    Empty-DB-404 contract: same as :func:`get_stats_by_production_year`
    — 404 with body ``{"detail": "no snapshots ingested yet"}`` only
    when no explicit ``snapshot_date`` was supplied AND no successful
    imports exist; an explicit pin to a non-existent date returns 200
    with all 7 zero-count buckets.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_mileage(session, resolved)
    return StatsByMileage(
        snapshot_date=resolved,
        items=[BucketCountItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-age-mileage T06 — /stats/age-mileage-matrix (REQ-4).
# ---------------------------------------------------------------------------
#
# Two-axis aggregate (age x mileage). Items list is ALWAYS exactly 42
# entries — 7 age (incl. ``"unknown"``) x 6 known mileage labels. The
# ``"Unknown"`` mileage column is omitted so the spec's REQ-4
# ``7 x 6 = 42`` arithmetic holds. Empty-DB-404 contract is identical
# to :func:`get_stats_by_mileage`.


@router.get("/stats/age-mileage-matrix", response_model=StatsAgeMileageMatrix)
async def get_stats_age_mileage_matrix(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsAgeMileageMatrix:
    """REQ-4: age x mileage matrix for the resolved snapshot.

    Returns ``{snapshot_date, items: [{age_bucket, mileage_bucket, count},
    ...]}`` where items is ALWAYS a 42-element list — outer loop = age
    bucket in ``AGE_BUCKETS_ORDER`` order (7 entries incl. ``"unknown"``),
    inner loop = the 6 known mileage labels in their fixed order
    (``"<50k"``, ``"50-100k"``, ``"100-200k"``, ``"200-300k"``,
    ``"300-500k"``, ``">500k"``). Cells with ``count == 0`` ARE INCLUDED
    so the client renders a stable matrix.

    The ``"Unknown"`` mileage column from
    :data:`app.modules.vehicles.stats.MILEAGE_BUCKETS_ORDER` is
    intentionally omitted: REQ-4 acceptance pins ``len(items) == 42`` (=
    7 age x 6 mileage) and the spec's "INCLUDING the Unknown mileage
    column" line is internally inconsistent with the 42-cell arithmetic.
    NULL ``RIDA`` rows are filtered out at the SQL ``WHERE`` stage.

    Empty-DB-404 contract: same as :func:`get_stats_by_mileage` — 404
    with body ``{"detail": "no snapshots ingested yet"}`` only when no
    explicit ``snapshot_date`` was supplied AND no successful imports
    exist; an explicit pin to a non-existent date returns 200 with all
    42 zero-count cells.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_age_mileage_matrix(session, resolved)
    return StatsAgeMileageMatrix(
        snapshot_date=resolved,
        items=[AgeMileageMatrixCell(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-age-mileage T07 — /stats/by-body-type (REQ-5).
# ---------------------------------------------------------------------------
#
# Top-8 ``KEB_PAVADINIMAS`` values + a single ``"Other"`` rollup of the long
# tail + a final ``"Unknown"`` entry for rows with NULL ``KEB_PAVADINIMAS``
# (only when its count > 0). Empty-DB-404 contract is identical to
# :func:`get_stats_age_mileage_matrix`.


@router.get("/stats/by-body-type", response_model=StatsByBodyType)
async def get_stats_by_body_type(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByBodyType:
    """REQ-5: per-``KEB_PAVADINIMAS`` counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{bucket, count}, ...]}`` where items
    is up to 10 entries: up to 8 named buckets (top-8 ``KEB_PAVADINIMAS``
    values sorted by ``count`` desc, ties broken by bucket string), an
    optional ``"Other"`` rollup of the long tail (omitted when ≤8 distinct
    body types match), and an optional final ``"Unknown"`` entry for rows
    with NULL ``KEB_PAVADINIMAS`` (omitted when zero).

    Empty-DB-404 contract: identical to
    :func:`get_stats_age_mileage_matrix` — 404 with body
    ``{"detail": "no snapshots ingested yet"}`` only when no explicit
    ``snapshot_date`` was supplied AND no successful imports exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_by_body_type(session, resolved)
    return StatsByBodyType(
        snapshot_date=resolved,
        items=[BucketCountItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-age-mileage T08 — /stats/avg-mileage-by-age (REQ-6).
# ---------------------------------------------------------------------------
#
# Per-age-bucket mean ``RIDA`` for the resolved snapshot. Items list is
# ALWAYS 7 entries in :data:`stats.AGE_BUCKETS_ORDER` order — same stable
# shape as ``/stats/by-age``, with ``avg_rida_km=None`` for buckets that
# have no contributing rows (zero non-NULL ``RIDA``). Empty-DB-404
# contract is identical to :func:`get_stats_age_mileage_matrix`.


@router.get("/stats/avg-mileage-by-age", response_model=StatsAvgMileageByAge)
async def get_stats_avg_mileage_by_age(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsAvgMileageByAge:
    """REQ-6: per-age-bucket mean ``RIDA`` (km) for the resolved snapshot.

    Returns ``{snapshot_date, items: [{age_bucket, avg_rida_km,
    count_with_rida}, ...]}`` where items is ALWAYS 7 entries in
    :data:`stats.AGE_BUCKETS_ORDER` order, including zero-count buckets
    (``avg_rida_km=None``, ``count_with_rida=0``). The mean excludes NULL
    ``RIDA`` rows (SQL ``AVG``/``COUNT`` ignore NULL by definition);
    ``count_with_rida`` reports the contributing-row count so clients can
    spot statistically thin buckets.

    Empty-DB-404 contract: identical to :func:`get_stats_by_age` — 404
    with body ``{"detail": "no snapshots ingested yet"}`` only when no
    explicit ``snapshot_date`` was supplied AND no successful imports
    exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_avg_mileage_by_age(session, resolved)
    return StatsAvgMileageByAge(
        snapshot_date=resolved,
        items=[AvgMileageByAgeItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-age-mileage T09 — /stats/high-mileage-segments (REQ-7).
# ---------------------------------------------------------------------------
#
# Top-20 ``(MARKE, KOMERCINIS_PAV)`` segments where ``RIDA > 200_000``,
# sorted by ``count_high_mileage`` desc, tie-broken by ``marke`` then
# ``komercinis_pav`` asc. Empty-DB-404 contract is identical to
# :func:`get_stats_age_mileage_matrix` — the response items list is
# allowed to be empty (e.g. when no row in the resolved snapshot has
# ``RIDA > 200_000``) but a missing snapshot still 404s.


@router.get("/stats/high-mileage-segments", response_model=StatsHighMileageSegments)
async def get_stats_high_mileage_segments(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsHighMileageSegments:
    """REQ-7: top-20 high-mileage ``(marke, komercinis_pav)`` segments.

    Returns ``{snapshot_date, items: [{marke, komercinis_pav,
    count_high_mileage, avg_rida_km, avg_age_years}, ...]}`` where items
    is at most 20 entries. Filter: only rows where ``RIDA >
    HIGH_MILEAGE_THRESHOLD_KM`` (200_000 km) contribute. Sort:
    ``count_high_mileage`` desc, tie-break ``marke`` asc, then
    ``komercinis_pav`` asc. ``avg_rida_km`` and ``avg_age_years`` are
    computed within the filtered subset only; ``avg_age_years`` is
    ``None`` when every contributing row has NULL ``vehicle_age_years``.

    Empty-DB-404 contract: identical to :func:`get_stats_by_age` — 404
    with body ``{"detail": "no snapshots ingested yet"}`` only when no
    explicit ``snapshot_date`` was supplied AND no successful imports
    exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_high_mileage_segments(session, resolved)
    return StatsHighMileageSegments(
        snapshot_date=resolved,
        items=[HighMileageSegmentItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# dashboard-import-origins T03 — /stats/by-origin (REQ-1).
# ---------------------------------------------------------------------------
#
# Top-15 ``KILMES_SALIS`` named codes by count desc + an ``"Other"`` rollup
# of the long tail + a final ``"Unknown"`` entry for rows with NULL/empty
# ``KILMES_SALIS`` (only when each rollup count > 0). Empty-DB-404 contract
# is identical to :func:`get_stats_by_body_type` — 404 with body
# ``{"detail": "no snapshots ingested yet"}`` only when no explicit
# ``snapshot_date`` was supplied AND no successful imports exist; an
# explicit non-existent ``snapshot_date`` returns 200 with empty items.

from app.modules.vehicles.schemas import StatsByOrigin  # noqa: E402


@router.get("/stats/by-origin", response_model=StatsByOrigin)
async def get_stats_by_origin(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsByOrigin:
    """REQ-1: per-``KILMES_SALIS`` counts for the resolved snapshot.

    Returns ``{snapshot_date, items: [{kilmes_salis_code, count}, ...]}``
    where items is up to 17 entries: up to 15 named ISO-3 codes (top-15
    sorted by ``count`` desc, ties broken by code ascending), an
    optional ``"Other"`` rollup of named codes beyond the top-15
    (omitted when ≤15 distinct named codes match), and an optional
    final ``"Unknown"`` entry for rows with NULL/empty ``KILMES_SALIS``
    (omitted when zero).

    Empty-DB-404 contract: identical to :func:`get_stats_by_body_type`
    — 404 with body ``{"detail": "no snapshots ingested yet"}`` only
    when no explicit ``snapshot_date`` was supplied AND no successful
    imports exist. An explicit ``snapshot_date`` is passed through
    verbatim by :func:`services.resolve_snapshot_date`; non-existent
    dates yield 200 with an empty ``items`` list (the GROUP BY simply
    matches no rows).
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    return await services.stats_by_origin(session, resolved)


# ---------------------------------------------------------------------------
# dashboard-import-origins T04 — /stats/origin-by-year (REQ-2).
# ---------------------------------------------------------------------------
#
# Stacked-area-friendly per-year breakdown of the top-5 ``KILMES_SALIS``
# codes over the inclusive 20-year window
# ``[snapshot_year - 20, snapshot_year]`` (21 entries). Origins outside
# the top-5 — including NULL/empty ``KILMES_SALIS`` — roll into ``Other``
# per year. Rows with NULL ``PIRM_REG_DATA_LT`` are excluded entirely.
# Empty-DB-404 contract identical to :func:`get_stats_by_origin`.

from app.modules.vehicles.schemas import StatsOriginByYear  # noqa: E402


@router.get("/stats/origin-by-year", response_model=StatsOriginByYear)
async def get_stats_origin_by_year(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsOriginByYear:
    """REQ-2: per-year top-5 ``KILMES_SALIS`` counts + ``Other`` rollup.

    Returns ``{snapshot_date, top_origins: [code, ...], items: [{year,
    counts: {code: int, ..., Other: int}}, ...]}``. ``items`` always
    contains exactly 21 entries — one per year in the inclusive window
    ``[snapshot_year - 20, snapshot_year]`` — so the stacked-area chart
    renders a stable x-axis even when a year has zero rows. Each year's
    ``counts`` mapping has the SAME key set: the 5 globally top origin
    codes (by total count over the window, ties broken by code asc) plus
    the literal key ``"Other"``.

    Empty-DB-404 contract: identical to :func:`get_stats_by_origin` —
    404 with body ``{"detail": "no snapshots ingested yet"}`` only when
    no explicit ``snapshot_date`` was supplied AND no successful imports
    exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    return await services.stats_origin_by_year(session, resolved)


# ---------------------------------------------------------------------------
# dashboard-import-origins T05 — /stats/origin-by-county (REQ-3).
# ---------------------------------------------------------------------------
#
# Heatmap-friendly top-10 ``KILMES_SALIS`` x ``APSKRITIS`` matrix. Origins
# outside the top-10 — including NULL/empty ``KILMES_SALIS`` — are
# dropped entirely from the response (no ``Other`` column in the
# heatmap, unlike REQ-1 / REQ-2). Cells with ``count == 0`` MAY be
# omitted; the frontend treats absence as zero.
# Empty-DB-404 contract identical to :func:`get_stats_by_origin`.

from app.modules.vehicles.schemas import StatsOriginByCounty  # noqa: E402


@router.get("/stats/origin-by-county", response_model=StatsOriginByCounty)
async def get_stats_origin_by_county(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsOriginByCounty:
    """REQ-3: top-10 ``KILMES_SALIS`` x ``APSKRITIS`` heatmap.

    Returns ``{snapshot_date, top_origins: [code, ...], counties:
    [{apskritis_code, apskritis_description_en}, ...], items:
    [{apskritis_code, kilmes_salis_code, count}, ...]}``. ``top_origins``
    holds the 10 globally top codes by total count (ties broken by code
    asc). ``counties`` enumerates every ``APSKRITIS`` code present in
    the snapshot (≤ 10 buckets). ``items`` holds one entry per non-zero
    (county, top-origin) cell — origins outside the top-10 are excluded
    entirely (no ``Other`` column).

    Empty-DB-404 contract: identical to :func:`get_stats_by_origin` —
    404 with body ``{"detail": "no snapshots ingested yet"}`` only when
    no explicit ``snapshot_date`` was supplied AND no successful imports
    exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    return await services.stats_origin_by_county(session, resolved)


# ---------------------------------------------------------------------------
# dashboard-import-origins T06 — /stats/brand-by-origin (REQ-4).
# ---------------------------------------------------------------------------
#
# Per-brand origin breakdown for top-10 brands x top-5 origins +
# ``Other`` per brand. ``Other`` aggregates everything outside the top-5
# INCLUDING NULL/empty ``KILMES_SALIS``. Per-brand sums equal ``total``.
# Empty-DB-404 contract identical to :func:`get_stats_by_origin`.

from app.modules.vehicles.schemas import StatsBrandByOrigin  # noqa: E402


@router.get("/stats/brand-by-origin", response_model=StatsBrandByOrigin)
async def get_stats_brand_by_origin(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsBrandByOrigin:
    """REQ-4: top-10 brand x top-5 origin breakdown + ``Other``.

    Returns ``{snapshot_date, top_origins: [code, ...], items: [{marke_code,
    total, counts: {code: int, ..., Other: int}}, ...]}``. The ≤10 items
    are sorted by ``total`` desc; ``top_origins`` has up to 5 codes
    (globally top across the snapshot, ties broken by code asc). Each
    item's ``counts`` mapping has the SAME stable key set: the 5 top
    origin codes plus the literal key ``"Other"`` (which aggregates
    everything else, including NULL/empty ``KILMES_SALIS``). Values sum
    to ``total``.

    ``Nuasmeninta`` brands are pass-through (consistent with
    fleet-overview-dashboard decision 3) — they may legitimately appear
    in the top-10.

    Empty-DB-404 contract: identical to :func:`get_stats_by_origin` —
    404 with body ``{"detail": "no snapshots ingested yet"}`` only when
    no explicit ``snapshot_date`` was supplied AND no successful imports
    exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    return await services.stats_brand_by_origin(session, resolved)


# ---------------------------------------------------------------------------
# dashboard-import-origins T07 — /stats/avg-age-by-origin (REQ-5).
# ---------------------------------------------------------------------------
#
# Mean ``vehicle_age_years`` for the top-10 ``KILMES_SALIS`` codes by row
# count. NULL/empty ``KILMES_SALIS`` excluded entirely (Unknown is
# meaningless for an age-by-origin chart). Origins where every row has
# NULL ``vehicle_age_years`` return ``avg_age_years=null``. Empty-DB-404
# contract identical to :func:`get_stats_by_origin`.

from app.modules.vehicles.schemas import StatsAvgAgeByOrigin  # noqa: E402


@router.get("/stats/avg-age-by-origin", response_model=StatsAvgAgeByOrigin)
async def get_stats_avg_age_by_origin(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsAvgAgeByOrigin:
    """REQ-5: top-10 origins by count with mean ``vehicle_age_years``.

    Returns ``{snapshot_date, items: [{kilmes_salis_code, count,
    avg_age_years}, ...]}`` where items contains up to 10 entries (the
    top-10 origins by row count, ties broken by code asc), sorted by
    ``count`` desc. NULL/empty ``KILMES_SALIS`` is excluded entirely
    from this endpoint (Unknown is meaningless for an age-by-origin
    chart).

    ``avg_age_years`` is ``AVG(vehicle_age_years)`` rounded to 1 decimal
    place; rows where ``vehicle_age_years`` is NULL are excluded from
    the mean but counted in ``count``. Origins where every row has NULL
    ``vehicle_age_years`` return ``avg_age_years=null``.

    Empty-DB-404 contract: identical to :func:`get_stats_by_origin` —
    404 with body ``{"detail": "no snapshots ingested yet"}`` only when
    no explicit ``snapshot_date`` was supplied AND no successful imports
    exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    return await services.stats_avg_age_by_origin(session, resolved)


# ---------------------------------------------------------------------------
# dashboard-import-origins T08 — /stats/origin-bloc-breakdown (REQ-6).
# ---------------------------------------------------------------------------
#
# 4-bucket geopolitical-bloc rollup of ``KILMES_SALIS`` for the donut chart.
# Bucket assignment: NULL/empty -> Unknown; LTU -> Domestic; one of the 26
# ``EU_MEMBER_ISO3`` codes -> EU; everything else -> Non-EU. Items always
# carry exactly 4 entries in the fixed order Domestic / EU / Non-EU /
# Unknown, even when a bucket has zero rows. Empty-DB-404 contract
# identical to :func:`get_stats_by_origin`.

from app.modules.vehicles.schemas import StatsOriginBlocBreakdown  # noqa: E402


@router.get("/stats/origin-bloc-breakdown", response_model=StatsOriginBlocBreakdown)
async def get_stats_origin_bloc_breakdown(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsOriginBlocBreakdown:
    """REQ-6: 4-bucket geopolitical-bloc rollup of ``KILMES_SALIS``.

    Returns ``{snapshot_date, items: [{bloc, count}, ...]}`` where items
    ALWAYS carries exactly 4 entries in the fixed order ``Domestic`` →
    ``EU`` → ``Non-EU`` → ``Unknown``, even when a bucket has zero rows.

    Bucket assignment (decision tree):
    NULL/empty ``KILMES_SALIS`` → ``Unknown``; ``LTU`` → ``Domestic``;
    one of the 26 ``EU_MEMBER_ISO3`` codes → ``EU``; else → ``Non-EU``.

    Empty-DB-404 contract: identical to :func:`get_stats_by_origin` —
    404 with body ``{"detail": "no snapshots ingested yet"}`` only when
    no explicit ``snapshot_date`` was supplied AND no successful imports
    exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    return await services.stats_origin_bloc_breakdown(session, resolved)


# ---------------------------------------------------------------------------
# feature-fleet-overview-trends T02 — /stats/registrations-by-month (REQ-1).
# ---------------------------------------------------------------------------
#
# 24-bucket trailing-window line-chart aggregate. Mirrors
# :func:`get_stats_by_age`'s shape verbatim: snapshot defaulting via
# ``services.resolve_snapshot_date``, byte-exact 404 contract, single
# helper round-trip. The helper handles the bucket layout AND the
# zero-fill internally so the route layer simply wraps the helper's
# output in the envelope schema.

from app.modules.vehicles.schemas import (  # noqa: E402
    MonthlyRegistrationItem,
    StatsRegistrationsByMonth,
)


@router.get(
    "/stats/registrations-by-month",
    response_model=StatsRegistrationsByMonth,
)
async def get_stats_registrations_by_month(
    snapshot_date: date | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsRegistrationsByMonth:
    """REQ-1: 24-bucket trailing-window monthly new-registrations counts.

    Returns ``{snapshot_date, items: [{month, count}, ...]}`` where
    items is ALWAYS a 24-element list in chronological ASC order, ending
    at the resolved snapshot's month and starting 23 months earlier.
    Months without registrations are zero-filled. Rows whose
    ``PIRM_REG_DATA_LT`` is NULL or falls outside the trailing 24-month
    window are excluded.

    Empty-DB-404 contract: same as every other ``/vehicles/stats/*``
    endpoint — 404 with byte-exact body
    ``{"detail": "no snapshots ingested yet"}`` only when no explicit
    ``snapshot_date`` was supplied AND no successful imports exist.
    """

    resolved = await services.resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )

    rows = await stats.stats_registrations_by_month(session, resolved)
    return StatsRegistrationsByMonth(
        snapshot_date=resolved,
        items=[MonthlyRegistrationItem(**row) for row in rows],
    )


# ---------------------------------------------------------------------------
# polish-brand-model T05-T09 — 4 new endpoints
# ---------------------------------------------------------------------------

from app.modules.vehicles.schemas import (  # noqa: E402
    AvgMileageByRegYearItem,
    BrandFuelMixOverTimeItem,
    CountyByTopModelItem,
    HeatmapCellItem,
    StatsAgeMileageHeatmapPerBrand,
    StatsAvgMileageByRegYear,
    StatsBrandFuelMixOverTime,
    StatsCountyByTopModels,
)


@router.get(
    "/stats/age-mileage-heatmap",
    response_model=StatsAgeMileageHeatmapPerBrand,
    response_model_exclude_defaults=True,
)
async def get_stats_age_mileage_heatmap(
    filters: Annotated[BrandModelFilters, Depends(_brand_model_filters_query)],
    brand: str | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsAgeMileageHeatmapPerBrand:
    """REQ-7a: per-brand age x mileage heatmap (42 cells)."""
    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    has_filters = filters.has_user_filter()
    rows = await stats.stats_age_mileage_heatmap_per_brand(
        session,
        resolved,
        brand=brand,
        filters=filters,
    )
    applied: dict[str, Any] = {}
    if has_filters or brand is not None:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()
        if brand is not None:
            applied["brand_pin"] = brand
    return StatsAgeMileageHeatmapPerBrand(
        snapshot_date=resolved,
        brand=brand,
        items=[HeatmapCellItem(**row) for row in rows],
        applied_filters=applied,
    )


@router.get(
    "/stats/county-by-top-models",
    response_model=StatsCountyByTopModels,
    response_model_exclude_defaults=True,
)
async def get_stats_county_by_top_models(
    filters: Annotated[BrandModelFilters, Depends(_brand_model_filters_query)],
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsCountyByTopModels:
    """REQ-7b: county x top-10 models matrix."""
    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    has_filters = filters.has_user_filter()
    rows = await stats.stats_county_by_top_models(session, resolved, filters=filters)
    applied: dict[str, Any] = {}
    if has_filters:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()
    return StatsCountyByTopModels(
        snapshot_date=resolved,
        items=[CountyByTopModelItem(**row) for row in rows],
        applied_filters=applied,
    )


@router.get(
    "/stats/avg-mileage-by-reg-year",
    response_model=StatsAvgMileageByRegYear,
    response_model_exclude_defaults=True,
)
async def get_stats_avg_mileage_by_reg_year(
    filters: Annotated[BrandModelFilters, Depends(_brand_model_filters_query)],
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsAvgMileageByRegYear:
    """REQ-7c: avg mileage by registration year (trailing 30 years)."""
    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    has_filters = filters.has_user_filter()
    rows = await stats.stats_avg_mileage_by_reg_year(session, resolved, filters=filters)
    applied: dict[str, Any] = {}
    if has_filters:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()
    return StatsAvgMileageByRegYear(
        snapshot_date=resolved,
        items=[AvgMileageByRegYearItem(**row) for row in rows],
        applied_filters=applied,
    )


@router.get(
    "/stats/brand-fuel-mix-over-time",
    response_model=StatsBrandFuelMixOverTime,
    response_model_exclude_defaults=True,
)
async def get_stats_brand_fuel_mix_over_time(
    filters: Annotated[BrandModelFilters, Depends(_brand_model_filters_query)],
    brand: str | None = None,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
) -> StatsBrandFuelMixOverTime:
    """REQ-7d: brand fuel-mix shift over registration year (trailing 20 years)."""
    resolved = await services.resolve_snapshot_date(session, filters.snapshot_date)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no snapshots ingested yet",
        )
    has_filters = filters.has_user_filter()
    rows = await stats.stats_brand_fuel_mix_over_time(
        session,
        resolved,
        brand=brand,
        filters=filters,
    )
    applied: dict[str, Any] = {}
    if has_filters or brand is not None:
        applied = filters.model_dump(exclude_none=True, exclude_defaults=True)
        applied["snapshot_date"] = resolved.isoformat()
        if brand is not None:
            applied["brand_pin"] = brand
    return StatsBrandFuelMixOverTime(
        snapshot_date=resolved,
        brand=brand,
        items=[BrandFuelMixOverTimeItem(**row) for row in rows],
        applied_filters=applied,
    )


__all__ = ["router"]

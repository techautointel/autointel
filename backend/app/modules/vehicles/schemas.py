"""Vehicles bounded-context Pydantic schemas (T09 — REQ-8 / REQ-11 / REQ-9).

Public read models for the vehicles HTTP surface:

- :class:`SnapshotSummary` — element of ``Page[SnapshotSummary]`` returned
  by ``GET /api/v1/vehicles/snapshots`` (REQ-8). One row per
  ``snapshot_date`` ingested into ``vehicle_snapshots``, joined with the
  most recent ``import_log`` entry to surface ``imported_at`` and
  ``status``. ``row_count`` is the number of rows in
  ``vehicle_snapshots`` belonging to that snapshot — distinct from the
  ``import_log.row_count_loaded`` counter (which excludes
  ON-CONFLICT-skipped rows).
- :class:`LatestSnapshotPointer` — body shape of
  ``GET /api/v1/vehicles/snapshots/latest`` (REQ-11). T10 lands the
  route; the schema lives here so T09's OpenAPI surface can reference
  it consistently with downstream tasks.
- :class:`LookupRow` — element of ``Page[LookupRow]`` returned by
  ``GET /api/v1/vehicles/lookups/{table}`` (REQ-9). T11 lands the
  route; schema lives here for the same reason.
- :class:`StatsTotal` — body shape of
  ``GET /api/v1/vehicles/stats/total`` (fleet-overview-dashboard REQ-1).
  Active / deregistered / total counts for the resolved snapshot. T01
  of fleet-overview-dashboard lands the route + helper. T02 / T03 add
  the remaining 5 dimension-specific stats schemas alongside this one.

Import discipline: this module MUST NOT import ``app.core.db`` or touch
DB / network — it stays pure-Pydantic so it remains importable in any
context (e.g. OpenAPI generation, type-only callers). Mirrors the
discipline applied in ``app.modules.settings.schemas``.
"""

from __future__ import annotations

from datetime import (
    date,  # noqa: TC003 — runtime-resolved via pydantic field annotation
    datetime,  # noqa: TC003 — runtime-resolved via pydantic field annotation
)
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SnapshotSummary(BaseModel):
    """One row in ``Page[SnapshotSummary]`` for ``GET /vehicles/snapshots`` (REQ-8).

    Fields:

    * ``snapshot_date`` — the snapshot's date key (``vehicle_snapshots.snapshot_date``).
    * ``row_count`` — number of rows actually present in
      ``vehicle_snapshots`` for that snapshot (``COUNT(*)`` over the
      grouping). NOT identical to ``import_log.row_count_loaded`` because
      idempotent re-runs do not re-insert.
    * ``imported_at`` — ``import_log.finished_at`` of the most recent
      run for this snapshot. Nullable for snapshots whose run is still
      ``running`` (no ``finished_at`` yet) — REQ-8 does not require
      excluding in-flight runs from the listing.
    * ``status`` — ``import_log.status`` of the most recent run
      (``running`` / ``succeeded`` / ``failed``).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    row_count: int
    imported_at: datetime | None
    status: Literal["running", "succeeded", "failed"]


class LatestSnapshotPointer(BaseModel):
    """Response body of ``GET /vehicles/snapshots/latest`` (REQ-11; T10 lands the route).

    Schema lives here so the contract is captured at T09 and T10 only
    has to add the route + the ``get_latest_snapshot`` service helper.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    row_count: int
    imported_at: datetime


class LookupRow(BaseModel):
    """One row in ``Page[LookupRow]`` for ``GET /vehicles/lookups/{table}`` (REQ-9).

    T11 lands the route; the schema lives here so the contract is
    captured at T09 and T11 only has to add the route + the
    ``list_lookup`` service helper.

    Note (per the risk register #2 in ``notes.md``): tests assert ONLY
    on ``code``, NEVER on the underlying ``id`` — lookup-row IDs are
    non-deterministic across test runs. ``id`` is intentionally omitted
    from the public schema for the same reason.
    """

    model_config = ConfigDict(from_attributes=True)

    code: str
    description_en: str | None
    description_lt: str | None
    sort_order: int | None


class StatsTotal(BaseModel):
    """Response body of ``GET /vehicles/stats/total`` (fleet-overview-dashboard REQ-1).

    Fields:

    * ``snapshot_date`` — the resolved snapshot's date key. Either the
      explicit ``?snapshot_date=YYYY-MM-DD`` query param (pass-through),
      or the latest successfully-ingested snapshot via
      :func:`app.modules.vehicles.services.resolve_snapshot_date`.
    * ``total_active`` — count of rows whose ``dae_statusas.code == "T"``.
    * ``total_deregistered`` — count of rows whose ``dae_statusas.code == "N"``.
    * ``total`` — total row count for the resolved snapshot (independent
      of ``dae_statusas``; rows with NULL or other status codes still
      contribute, so ``total >= total_active + total_deregistered``).

    Returned with HTTP 200 even when ``snapshot_date`` was explicitly
    pinned to a non-existent date (in that case all three counts are 0).
    HTTP 404 with body ``{"detail": "no snapshots ingested yet"}`` is
    reserved for the empty-DB case where no ``snapshot_date`` was
    supplied AND no successful import exists yet — matches
    ``/snapshots/latest`` (REQ-11).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    total_active: int
    total_deregistered: int
    total: int


# ---------------------------------------------------------------------------
# T02 — by-category / by-fuel / by-owner-type aggregate-stats schemas
# (fleet-overview-dashboard REQ-2 / REQ-3 / REQ-4).
# ---------------------------------------------------------------------------
#
# All three endpoints share the same envelope shape:
#
#   {"snapshot_date": "YYYY-MM-DD",
#    "items": [{"<dim>_code": str, "<dim>_description_en": str | null,
#               "count": int}, ...]}
#
# sorted by ``count`` desc. ``StatsByOwnerType`` is the lone outlier — per
# REQ-4 acceptance the items OMIT ``description_en`` (only
# ``vald_tipas_code`` + ``count``). Rows whose lookup-FK column is NULL
# collapse into a single ``{"<dim>_code": "Unknown", "<dim>_description_en":
# null, "count": N}`` entry — only included when N > 0.
#
# Each ``*StatItem`` schema declares the exact field set so Pydantic's
# response-model serialisation enforces the contract (e.g. the
# owner-type row schema literally has no ``description_en`` field, so
# the JSON envelope cannot accidentally leak one).


class CategoryStatItem(BaseModel):
    """One row in ``StatsByCategory.items`` (REQ-2)."""

    model_config = ConfigDict(from_attributes=True)

    kategorija_klase_code: str
    kategorija_klase_description_en: str | None
    count: int


class StatsByCategory(BaseModel):
    """Response body of ``GET /vehicles/stats/by-category`` (REQ-2).

    Per-``KATEGORIJA_KLASE`` counts for the resolved snapshot, sorted desc
    by ``count``. Empty fixtures return ``items: []``; rows with NULL
    ``kategorija_klase_id`` collapse into a single ``"Unknown"`` bucket
    (only included when its count > 0).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[CategoryStatItem]


class FuelStatItem(BaseModel):
    """One row in ``StatsByFuel.items`` (fuel-category-derivation REQ-5).

    Reshaped from the original ``DEGALAI``-keyed envelope (``degalai_code`` /
    ``degalai_description_en``) to the derived 8-bucket
    ``fuel_category`` enum from
    :func:`app.modules.vehicles.services.compute_fuel_category`. The 8
    bucket strings are a closed set: ``no_engine``, ``electric``,
    ``hybrid``, ``diesel``, ``petrol``, ``petrol_gas``,
    ``ice_unspecified``, ``unknown``.

    ``fuel_category_description_en`` is NON-nullable: every bucket has a
    canonical English-prose description sourced verbatim from
    ``services._FUEL_CATEGORY_DESCRIPTIONS``. This drops the prior
    ``str | None`` shape of :class:`CategoryStatItem` because the lookup
    table doesn't apply here — the description is a frozen string keyed
    on the bucket name.
    """

    model_config = ConfigDict(from_attributes=True)

    fuel_category: str
    fuel_category_description_en: str
    count: int


class StatsByFuel(BaseModel):
    """Response body of ``GET /vehicles/stats/by-fuel``
    (fuel-category-derivation REQ-5; extended by ``dashboard-brand-model``
    T03 for REQ-7 filter-aware support).

    Per-``fuel_category`` counts for the resolved snapshot. The items
    list is ALWAYS 8 entries long in the FIXED bucket order
    ``["no_engine", "electric", "hybrid", "diesel", "petrol",
    "petrol_gas", "ice_unspecified", "unknown"]`` — zero-count buckets
    ARE INCLUDED so the client renders a stable 8-slot chart without
    padding the response on the frontend (mirrors the ``StatsByAge`` /
    ``StatsByPowertrain`` / ``StatsByEmissionStandard`` precedents).

    ``applied_filters`` (``dashboard-brand-model`` REQ-7): an OPTIONAL
    echo of the resolved 7-axis ``BrandModelFilters`` envelope plus the
    resolved ``snapshot_date``. Defaults to ``{}`` so the no-filter
    Fleet Overview path remains backward-compatible — the route handler
    ships ``response_model_exclude_defaults=True`` so the empty default
    is OMITTED from the JSON envelope (preserves the ``set(body.keys())
    == {"snapshot_date", "items"}`` invariant the Fleet Overview test
    asserts byte-exact). When filters are populated, the route writes
    the populated ``filters.model_dump(exclude_none=True)`` plus the
    resolved ``snapshot_date`` into this field so the frontend can
    render filter chips without a second round-trip.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[FuelStatItem]
    applied_filters: dict[str, Any] = Field(default_factory=dict)


class OwnerTypeStatItem(BaseModel):
    """One row in ``StatsByOwnerType.items`` (REQ-4).

    Note: per REQ-4 acceptance, this row OMITS ``description_en`` — only
    ``vald_tipas_code`` + ``count``. The omission is intentional and
    enforced by Pydantic at serialisation time (no ``description_en``
    field is declared, so the response envelope cannot leak one even if
    the SQL helper accidentally fetches it).
    """

    model_config = ConfigDict(from_attributes=True)

    vald_tipas_code: str
    count: int


class StatsByOwnerType(BaseModel):
    """Response body of ``GET /vehicles/stats/by-owner-type`` (REQ-4).

    Per-``VALD_TIPAS`` counts for the resolved snapshot, sorted desc by
    ``count``. Returns at most 2 items in normal data (``Fizinis``,
    ``Juridinis``) plus an ``Unknown`` bucket only when present.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[OwnerTypeStatItem]


# ---------------------------------------------------------------------------
# T03 — by-county / by-age aggregate-stats schemas
# (fleet-overview-dashboard REQ-5 / REQ-6).
# ---------------------------------------------------------------------------
#
# ``StatsByCounty`` mirrors T02's lookup-keyed envelope (``apskritis_code`` +
# ``apskritis_description_en`` + ``count``, sorted by ``count`` desc, NULL
# FK rows collapsed into a single ``Unknown`` bucket only when N > 0).
#
# ``StatsByAge`` is its own pattern — there is no lookup table for age
# buckets; the bucket label is computed in SQL via a ``CASE WHEN`` over the
# materialized ``vehicle_age_years`` column. Per REQ-6 acceptance, the
# items list is ALWAYS 7 items long, in the FIXED order
# ``["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]`` —
# zero-count buckets ARE INCLUDED so the client can render a stable
# 7-bar chart. Items omit ``description_en`` (the bucket label IS the
# semantic identifier; there's no separate "code" / "label" axis).


class CountyStatItem(BaseModel):
    """One row in ``StatsByCounty.items`` (REQ-5)."""

    model_config = ConfigDict(from_attributes=True)

    apskritis_code: str
    apskritis_description_en: str | None
    count: int


class StatsByCounty(BaseModel):
    """Response body of ``GET /vehicles/stats/by-county`` (REQ-5).

    Per-``APSKRITIS`` counts for the resolved snapshot, sorted desc by
    ``count``. Returns up to 10 items (one per LT county actually present
    in the snapshot) plus an ``Unknown`` bucket only when rows have NULL
    ``apskritis_id``. Counties present in the lookup table but with zero
    rows in this snapshot are OMITTED (no zero-count entries).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[CountyStatItem]


class AgeStatItem(BaseModel):
    """One row in ``StatsByAge.items`` (REQ-6).

    Note: this row OMITS ``description_en`` — the ``age_bucket`` label
    (e.g. ``"<3 yrs"``) IS the semantic identifier. There is no separate
    code/label axis the way the lookup-keyed dimensions have.
    """

    model_config = ConfigDict(from_attributes=True)

    age_bucket: str
    count: int


class StatsByAge(BaseModel):
    """Response body of ``GET /vehicles/stats/by-age`` (REQ-6).

    Age-bucket counts for the resolved snapshot computed from
    ``vehicle_age_years`` via a SQL ``CASE WHEN`` expression.

    Per REQ-6 acceptance the items list is ALWAYS 7 items long in the
    FIXED order
    ``["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]`` —
    zero-count buckets ARE INCLUDED (unlike the lookup-keyed dimensions
    where zero-count entries are omitted). This stability lets the client
    render a deterministic 7-bar chart without padding the response
    on the frontend.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[AgeStatItem]


# ---------------------------------------------------------------------------
# fleet-overview-emissions-widgets — by-powertrain / by-emission-standard
# (REQ-1 / REQ-2). Two new aggregate-stats endpoints introduced as a v1.x
# add-on to Fleet Overview. Both follow the ``StatsByAge`` shape (no
# lookup-table-keyed code/description axis — the bucket label IS the
# semantic identifier) so the items list is ALWAYS the fixed length in
# the fixed order, including zero-count buckets (mirrors REQ-6's stable-
# bucket rule for visual stability of the chart).
#
# Cross-dashboard contract: ``dashboard-fuel-emissions`` (DB-4) consumes
# ``StatsByEmissionStandard`` directly (same byte-exact 8-bucket scheme).
# Any change to the powertrain enum (``BEV``, ``Hybrid``, ``ICE``,
# ``Unknown``), the 8-bucket emission-standard scheme, or the byte-exact
# display labels requires a coordinated ``/refine`` of the consuming
# spec — see fleet-overview-emissions-widgets/spec.md § Constraints.
# ---------------------------------------------------------------------------


class PowertrainStatItem(BaseModel):
    """One row in :class:`StatsByPowertrain.items` (REQ-1).

    Note: this row OMITS ``description_en`` — the ``powertrain`` label
    (one of ``"BEV"``, ``"Hybrid"``, ``"ICE"``, ``"Unknown"``) IS the
    semantic identifier. There is no lookup table for the derived
    powertrain enum the way the lookup-keyed dimensions have.
    """

    model_config = ConfigDict(from_attributes=True)

    powertrain: str
    count: int


class StatsByPowertrain(BaseModel):
    """Response body of ``GET /vehicles/stats/by-powertrain`` (REQ-1).

    Per-derived-powertrain counts for the resolved snapshot, computed
    by the SQL ``CASE WHEN`` mirror of
    :func:`app.modules.vehicles.services.derive_powertrain`.

    Per REQ-1 acceptance the items list is ALWAYS 4 items long in the
    FIXED order ``["BEV", "Hybrid", "ICE", "Unknown"]`` — zero-count
    buckets ARE INCLUDED so the client can render a stable 4-slice
    donut without padding the response on the frontend (mirrors the
    ``StatsByAge`` precedent from ``fleet-overview-dashboard``).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[PowertrainStatItem]


class EmissionStandardStatItem(BaseModel):
    """One row in :class:`StatsByEmissionStandard.items` (REQ-2).

    Note: this row OMITS ``description_en`` — the ``emission_standard``
    label (one of ``"Euro 1"``, ``"Euro 2"``, ``"Euro 3"``, ``"Euro 4"``,
    ``"Euro 5"``, ``"Euro 6"``, ``"Other"``, ``"Unknown"``) IS the
    semantic identifier. The byte-exact label set is a cross-dashboard
    contract (see :func:`app.modules.vehicles.services.bucket_emission_standard`).
    """

    model_config = ConfigDict(from_attributes=True)

    emission_standard: str
    count: int


class StatsByEmissionStandard(BaseModel):
    """Response body of ``GET /vehicles/stats/by-emission-standard`` (REQ-2).

    Per-Euro-level counts for the resolved snapshot, computed by the
    SQL ``CASE WHEN`` mirror of
    :func:`app.modules.vehicles.services.bucket_emission_standard` over
    ``vehicle_snapshots.tersalu_lygis``.

    Per REQ-2 acceptance the items list is ALWAYS **8 items** long in
    the FIXED order ``["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5",
    "Euro 6", "Other", "Unknown"]`` — zero-count buckets ARE INCLUDED
    so the client can render a stable 8-bar chart without padding the
    response on the frontend (mirrors the ``StatsByAge`` precedent).
    Euro 6 sub-classes (``EURO6 AP``, ``EURO 6 AG``, ``EURO6AJ``) ALL
    collapse into the single ``"Euro 6"`` bucket; non-empty non-Euro
    values (vendor tags like ``STAGE V``, ``EEV``) collapse into
    ``"Other"``; NULL / empty / ``--`` collapse into ``"Unknown"``.

    Cross-dashboard contract: ``dashboard-fuel-emissions`` consumes this
    response directly. Any change to the bucket scheme requires a
    coordinated ``/refine`` of that spec.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[EmissionStandardStatItem]


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T02 — by-fuel-detail (REQ-1). Full ``DEGALAI``
# breakdown — distinct from the sibling ``StatsByFuel`` envelope (which
# groups by the derived 8-bucket ``fuel_category`` enum). REQ-1 of the
# fuel-emissions dashboard exposes the raw lookup-keyed counts (one entry
# per distinct ``DEGALAI`` code, sorted desc by count, with NULL-FK rows
# collapsed into a single ``"Unknown"`` bucket only when count > 0). NO
# top-N truncation — the deep-dive dashboard surfaces every fuel.
#
# Cross-dashboard contract: the payload is consumed exclusively by the
# fuel-emissions dashboard's widget #1 (``FuelDetailChart``) and is NOT
# the same shape as the Fleet Overview's ``StatsByFuel`` (which uses the
# fixed 8-bucket ``fuel_category`` enum). Both endpoints are kept side-
# by-side in this module for cross-dashboard parity at the schema level.
# ---------------------------------------------------------------------------


class FuelDetailStatItem(BaseModel):
    """One row in :class:`StatsByFuelDetail.items`
    (dashboard-fuel-emissions REQ-1).

    Mirrors the lookup-keyed envelope of :class:`CategoryStatItem` /
    :class:`CountyStatItem` — ``<dim>_code`` + ``<dim>_description_en``
    (nullable) + ``count``. Rows whose ``degalai_id`` was NULL (after the
    ingest's ``_str_or_none`` collapse) bucket into a single
    ``{"degalai_code": "Unknown", "degalai_description_en": null,
    "count": N}`` entry — only emitted when N > 0.
    """

    model_config = ConfigDict(from_attributes=True)

    degalai_code: str
    degalai_description_en: str | None
    count: int


class StatsByFuelDetail(BaseModel):
    """Response body of ``GET /vehicles/stats/by-fuel-detail``
    (dashboard-fuel-emissions REQ-1).

    Per-``DEGALAI`` counts for the resolved snapshot, sorted desc by
    ``count``. Returns one item per distinct fuel code present in the
    snapshot — NO top-N truncation (the deep-dive ``/fuel-emissions``
    dashboard surfaces every fuel). Rows with NULL ``degalai_id``
    collapse into a single ``"Unknown"`` bucket only when its count > 0.

    NOTE: distinct from :class:`StatsByFuel`, which groups by the
    derived 8-bucket ``fuel_category`` enum on the Fleet Overview
    surface. Both schemas live side-by-side in this module so the
    cross-dashboard contract is visible in one place.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[FuelDetailStatItem]


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T03 — co2-total (REQ-6). Active-fleet per-km CO₂
# proxy headline indicator. Distinct from the lookup-keyed envelope shape
# above — the response is a flat object with the four scalar metrics
# (no ``items`` list, no per-row breakdown). Carries denominator-clarity
# fields (``active_vehicle_count`` / ``covered_vehicle_count``) so the
# frontend can render a "Based on X of Y active vehicles" subtext on the
# indicator card without a second roundtrip.
#
# Cross-dashboard contract: the disclaimer string lives in the frontend
# (see ``TotalCo2Card.tsx`` in T08); the API is the authoritative source
# of the four numeric values. The tonnes conversion is server-side
# (rounded to 2 dp) so the frontend renders the value verbatim — no
# client-side recomputation.
# ---------------------------------------------------------------------------


class StatsCo2Total(BaseModel):
    """Response body of ``GET /vehicles/stats/co2-total``
    (dashboard-fuel-emissions REQ-6).

    Fields:

    * ``snapshot_date`` — the resolved snapshot's date key (same as
      :class:`StatsTotal`).
    * ``total_co2_g_per_km`` — integer sum of per-row CO₂
      (``COALESCE(co2_kiekis_wltp, co2_kiekis)``) across rows where
      ``dae_statusas.code == "T"`` (active) AND per-row CO₂ is non-null
      after the fallback. 0 when no eligible rows exist.
    * ``total_co2_tonnes_per_km`` — ``total_co2_g_per_km / 1_000_000``
      rounded to 2 dp (g -> tonnes conversion is server-side so the
      frontend renders the value verbatim).
    * ``active_vehicle_count`` — count of all active rows for the
      snapshot (``dae_statusas.code == "T"``). Used as the denominator
      of the "% of active fleet covered" subtext on the indicator card.
    * ``covered_vehicle_count`` — count of active rows whose per-row
      CO₂ is non-null after the fallback. The numerator-side companion
      to ``active_vehicle_count``.

    The frontend's :file:`TotalCo2Card.tsx` (T08) hoists the disclaimer
    string ("Per-km proxy only ...") as a module-level const — this
    schema deliberately does NOT carry the disclaimer. The API is the
    authoritative source of the four numeric values; the prose is a
    frontend-side responsibility.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    total_co2_g_per_km: int
    total_co2_tonnes_per_km: float
    active_vehicle_count: int
    covered_vehicle_count: int


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T04 — co2-distribution (REQ-3) + co2-by-county
# (REQ-4) schemas. Both endpoints surface per-row CO₂ aggregates with the
# WLTP -> NEDC fallback applied server-side; the histogram is a fixed-22-
# bucket envelope (zero-count buckets included) and the county breakdown
# is sorted desc by mean CO₂ with NULLs last.
#
# Cross-dashboard contract: the 22-element ``CO2_BIN_LABELS`` tuple in
# :mod:`app.modules.vehicles.stats` is the source of truth for the bin
# label set. Frontend tests assert byte-exact list parity (incl. the
# U+2013 EN DASH separator inside each label); a hyphen-minus drift
# would break the cross-stack contract.
# ---------------------------------------------------------------------------


class Co2BinItem(BaseModel):
    """One row in :class:`StatsCo2Distribution.items` (REQ-3).

    Fields:

    * ``bin_label`` — one of the 22 fixed bucket labels in
      :data:`app.modules.vehicles.stats.CO2_BIN_LABELS` (e.g.
      ``"0..19"``, ``"400+"``, ``"Unknown"`` — labels use a U+2013 EN
      DASH separator, NOT a hyphen-minus).
    * ``bin_lower`` — integer lower bound (inclusive) for the standard
      20-g/km bins; ``400`` for the ``"400+"`` overflow bucket; ``null``
      for ``"Unknown"``.
    * ``bin_upper`` — integer upper bound (inclusive) for the standard
      20-g/km bins; ``null`` for both the ``"400+"`` overflow bucket
      (no fixed upper) and ``"Unknown"``.
    * ``count`` — number of rows whose per-row CO₂ (after the WLTP ->
      NEDC fallback) falls in this bin. Zero-count buckets are STILL
      emitted so the chart renders 22 stable bars.
    """

    model_config = ConfigDict(from_attributes=True)

    bin_label: str
    bin_lower: int | None
    bin_upper: int | None
    count: int


class StatsCo2Distribution(BaseModel):
    """Response body of ``GET /vehicles/stats/co2-distribution`` (REQ-3).

    Fixed-bucket histogram of per-row CO₂ in 20 g/km bins from 0 to 400,
    plus a ``"400+"`` overflow bucket and an ``"Unknown"`` bucket — 22
    buckets total in stable order. Per-row CO₂ uses the WLTP -> NEDC
    fallback (``COALESCE(co2_kiekis_wltp, co2_kiekis)``); rows where both
    CO₂ columns are NULL bucket as ``"Unknown"``.

    Per REQ-3 acceptance the items list is ALWAYS 22 entries long in the
    fixed order :data:`app.modules.vehicles.stats.CO2_BIN_LABELS` —
    zero-count buckets ARE INCLUDED so the client renders a stable
    22-bar histogram without padding the response on the frontend
    (mirrors the :class:`StatsByAge` / :class:`StatsByPowertrain`
    precedents).

    The cross-stack en-dash separator (U+2013, NOT hyphen-minus) is
    asserted byte-exact by the integration test against the frontend's
    bin-label list.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[Co2BinItem]


class Co2ByCountyItem(BaseModel):
    """One row in :class:`StatsCo2ByCounty.items` (REQ-4).

    Fields:

    * ``apskritis_code`` — county code (``"VIL"``, ``"KAU"``, ...) or
      ``"Unknown"`` for rows whose ``apskritis_id`` is NULL.
    * ``apskritis_description_en`` — county English description from
      the ``apskritis`` lookup table; ``null`` for the ``"Unknown"``
      bucket.
    * ``avg_co2_g_per_km`` — arithmetic mean of per-row CO₂ (after the
      WLTP -> NEDC fallback), restricted to rows whose per-row CO₂ is
      non-null. Rounded to 2 dp server-side. ``null`` when no covered
      rows exist for the county (REQ-4 acceptance).
    * ``vehicle_count`` — count of covered rows for the county (i.e.
      rows whose per-row CO₂ is non-null after the fallback). Excludes
      ``"Unknown"``-CO₂ rows from BOTH the numerator and denominator
      per REQ-4 acceptance.
    """

    model_config = ConfigDict(from_attributes=True)

    apskritis_code: str
    apskritis_description_en: str | None
    avg_co2_g_per_km: float | None
    vehicle_count: int


class StatsCo2ByCounty(BaseModel):
    """Response body of ``GET /vehicles/stats/co2-by-county`` (REQ-4).

    Mean per-row CO₂ per ``APSKRITIS`` for the resolved snapshot, sorted
    desc by ``avg_co2_g_per_km`` with NULLs (counties with zero covered
    rows) at the end. Rows with NULL ``apskritis_id`` collapse into a
    single ``"Unknown"`` bucket (only emitted when at least one such
    row exists in the snapshot).

    Per-row CO₂ uses the WLTP -> NEDC fallback
    (``COALESCE(co2_kiekis_wltp, co2_kiekis)``); rows where both CO₂
    columns are NULL are EXCLUDED from BOTH the numerator (``avg``) and
    the denominator (``vehicle_count``) per REQ-4 acceptance —
    ``vehicle_count`` is the count of covered rows, NOT the total
    per-county row count.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[Co2ByCountyItem]


# ---------------------------------------------------------------------------
# dashboard-fuel-emissions T05 — ev-adoption-by-year (REQ-2) +
# euro-by-fuel (REQ-5) schemas. Both endpoints surface time-series /
# cross-tab aggregates with strict ordering rules — ev-adoption is sorted
# asc by year with leading zero-years trimmed; euro-by-fuel emits ALL 8
# Euro buckets per fuel code in fixed sibling-owned order, including
# zero-count cells.
#
# Cross-stack contract — REQ-5: the 8 Euro labels MUST be byte-exact with
# the sibling-owned scheme (``Euro 1`` .. ``Euro 6``, ``Other``,
# ``Unknown``; ASCII space). Frontend tests assert byte-exact across
# both widget #3 (sibling) and widget #6 (this endpoint) so the chart's
# stack-key labels match.
# ---------------------------------------------------------------------------


class EvAdoptionItem(BaseModel):
    """One row in :class:`StatsEvAdoptionByYear.items`
    (dashboard-fuel-emissions REQ-2).

    Fields:

    * ``year`` — calendar year extracted from ``PIRM_REG_DATA_LT``.
    * ``bev_count`` — count of rows with joined ``elektrine_tp.code ==
      "Y"`` for that year. Counts COLUMN-LEVEL signal (NOT the BEV >
      Hybrid > ICE precedence rule from ``derive_powertrain``) so the
      multi-line chart reports each line's raw count.
    * ``hybrid_count`` — count of rows with non-null
      ``hibridines_tp_kategorija_id`` for that year. The empty /
      whitespace-only ``HIBRIDINES_TP_KATEGORIJA`` collapse to NULL FK
      at ingest via ``_str_or_none``, so the FK-non-null check is
      exact-equivalent to "publisher emitted a non-empty code".

    The two counters are NOT mutually exclusive (a row can be counted
    in both). Per REQ-2 acceptance the chart reports column-level
    counts, NOT precedence-resolved buckets.
    """

    model_config = ConfigDict(from_attributes=True)

    year: int
    bev_count: int
    hybrid_count: int


class StatsEvAdoptionByYear(BaseModel):
    """Response body of ``GET /vehicles/stats/ev-adoption-by-year``
    (dashboard-fuel-emissions REQ-2).

    Per-year BEV + Hybrid registration counts inside the 15-year window
    ending at the snapshot's calendar year (``(snapshot_year - 14) ..
    snapshot_year`` inclusive). Items are sorted asc by ``year``.

    Window-trim rule: from the start of the window, drop years where
    BOTH ``bev_count`` AND ``hybrid_count`` == 0, until reaching the
    first year with non-zero counts. Mid-window zero years (after the
    first non-zero year) are PRESERVED with both counts == 0 so the
    line chart keeps a stable x-axis.

    Rows with NULL ``pirm_reg_data_lt`` are EXCLUDED entirely. Rows
    whose extracted year falls OUTSIDE the 15-year window are also
    excluded.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[EvAdoptionItem]


class EuroByFuelItem(BaseModel):
    """One row in :class:`StatsEuroByFuel.items`
    (dashboard-fuel-emissions REQ-5).

    Fields:

    * ``emission_standard`` — one of the 8 byte-exact sibling-owned
      labels: ``Euro 1`` .. ``Euro 6``, ``Other``, ``Unknown`` (ASCII
      space; NOT ``EURO1..EURO6``). The same regex normalisation rule
      from ``stats_by_emission_standard`` applies (case-insensitive
      ``^EURO\\s*([1-6])`` match; sub-classes like ``EURO6 AP`` collapse
      into ``Euro 6``; non-matching non-null codes -> ``Other``;
      NULL ``tersalu_lygis_id`` -> ``Unknown``).
    * ``degalai_code`` — fuel-axis code (``"Benzinas"``, ``"Dyzelinas"``,
      ``"Unknown"`` for NULL ``degalai_id`` rows, etc.) matching the
      bucketing rule from REQ-1.
    * ``count`` — number of rows for the (Euro, fuel) cell. ``count: 0``
      cells are STILL emitted so every fuel code carries all 8 Euro
      buckets in fixed order.
    """

    model_config = ConfigDict(from_attributes=True)

    emission_standard: str
    degalai_code: str
    count: int


class StatsEuroByFuel(BaseModel):
    """Response body of ``GET /vehicles/stats/euro-by-fuel``
    (dashboard-fuel-emissions REQ-5).

    Per-(Euro x Fuel) counts for the resolved snapshot. The Euro axis
    uses the sibling-owned 8-bucket scheme (``_emission_standard_bucket_expr``
    in :mod:`app.modules.vehicles.stats`) verbatim — labels are byte-
    exact with widget #3 of the dashboard. The fuel axis uses the same
    NULL-collapse rule as REQ-1 (``"Unknown"`` for NULL ``degalai_id``).

    For EVERY fuel code present in the snapshot, ALL 8 Euro buckets are
    emitted in fixed sibling order — INCLUDING zero-count cells — so
    the stacked bar chart renders 8 stable stack layers per fuel.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[EuroByFuelItem]


# ---------------------------------------------------------------------------
# fleet-database T01 — query envelope, row, and aggregate-row schemas
# (REQ-3 / REQ-4). These schemas back the single
# ``POST /api/v1/vehicles/query`` endpoint that powers the Fleet Database
# page (filters + paginated rows + on-demand aggregations).
#
# Re-exports :class:`FilterSpec` from the dedicated
# :mod:`app.modules.vehicles.filters` module so route handlers can import
# both the request envelope and the filter shape from this single
# schemas module — the ``filters`` module owns validation; ``schemas``
# owns the response/request envelope.
#
# Aggregations are OPTIONAL on the response: keys NOT requested in the
# ``aggregations`` array are omitted from the response (serialized as
# absent, NOT ``null``) by exposing them as ``Optional[...] = None`` on
# :class:`FleetAggregates` and serializing with ``model_dump(
# exclude_none=True)`` at the route layer.
# ---------------------------------------------------------------------------

from app.modules.vehicles.filters import FilterSpec  # noqa: E402


class MarkeAggregateRow(BaseModel):
    """One row of the ``by_marke_top_20`` aggregation (REQ-4).

    The row is keyed by raw ``marke`` (publisher's free-text value, e.g.
    ``"BMW"`` / ``"AUDI"`` / ``"MERCEDES-BENZ"``) — there is no
    description axis the way the lookup-keyed dimensions have.
    """

    model_config = ConfigDict(from_attributes=True)

    marke: str
    count: int


class FuelAggregateRow(BaseModel):
    """One row of the ``by_fuel_category`` aggregation (REQ-4).

    Mirrors :class:`FuelStatItem` exactly (8-bucket canonical fuel
    enum + non-nullable English description). Aggregation results are
    returned in the canonical fuel-category display order consistent
    with ``fuel-category-derivation``.
    """

    model_config = ConfigDict(from_attributes=True)

    fuel_category: str
    fuel_category_description_en: str
    count: int


class ApskritisAggregateRow(BaseModel):
    """One row of the ``by_apskritis`` aggregation (REQ-4).

    Mirrors :class:`CountyStatItem`'s lookup-keyed envelope
    (``apskritis_code`` + nullable ``apskritis_description_en`` +
    ``count``) — rows whose ``apskritis_id`` is NULL collapse into a
    single ``"Unknown"`` bucket only when count > 0.
    """

    model_config = ConfigDict(from_attributes=True)

    apskritis_code: str
    apskritis_description_en: str | None
    count: int


class FleetAggregates(BaseModel):
    """Envelope of the four named aggregations (REQ-4).

    Each field is ``Optional[...] = None`` so aggregations not requested
    in the ``aggregations`` array of :class:`VehiclesQueryRequest` are
    omitted from the JSON response (the route layer serializes the
    response with ``model_dump(exclude_none=True)``).

    The closed set of 4 aggregations is the v1 registry; v2 adds new
    aggregations by adding fields here + entries in T03's
    ``AGGREGATION_REGISTRY``. Adding an aggregation is additive and
    does NOT break existing clients (unrequested aggregations are
    absent from the response, requested-but-unknown aggregation names
    raise HTTP 422 in the route layer).
    """

    model_config = ConfigDict(from_attributes=True)

    total: int | None = None
    by_marke_top_20: list[MarkeAggregateRow] | None = None
    by_fuel_category: list[FuelAggregateRow] | None = None
    by_apskritis: list[ApskritisAggregateRow] | None = None


class VehicleRow(BaseModel):
    """One row in :attr:`VehiclesQueryResponse.items` (REQ-10).

    Columns are the v1 fixed display set per REQ-10:

    * ``MARKE`` (``marke``) — publisher's raw make string.
    * ``KOMERCINIS_PAV`` (``komercinis_pav``) — publisher's raw model
      string.
    * ``GAMYBOS_METAI`` (``gamybos_metai``) — publisher's raw production
      year column. Kept in the projection per ADR-0028 Decision 3
      (AI/ML downstream may want the publisher's raw value); the
      derived alternative below is additive.
    * ``KATEGORIJA_KLASE`` — surfaced as ``kategorija_klase_code`` plus
      the joined ``kategorija_klase_description_en`` for the table cell.
    * ``fuel_category`` — derived 8-bucket enum (one of the closed set
      from :class:`FuelStatItem`); ``fuel_category_description_en`` is
      surfaced alongside for cell rendering.
    * ``RIDA`` (``rida``) — odometer reading in km.
    * ``GALIA`` (``galia``) — engine power in kW.
    * ``APSKRITIS`` — surfaced as ``apskritis_code`` plus the joined
      ``apskritis_description_en``.
    * ``DAE_STATUSAS`` — surfaced as ``dae_statusas_code`` (``"T"`` =
      Active, ``"N"`` = Deregistered); the frontend renders the
      Active/Deregistered label.
    * ``production_year_derived`` (ADR-0028) — derived production year
      computed by the route layer as ``snapshot_year -
      vehicle_age_years``. NULL when ``vehicle_age_years`` is NULL
      (Unknown source tier). The frontend renders this alongside the
      raw ``gamybos_metai`` cell + a "Source: …" tooltip pulled from
      ``vehicle_age_years_source``.
    * ``vehicle_age_years_source`` (ADR-0028) — string passthrough of
      the 3-tier fallback ladder's chosen source: ``'gamybos_metai'``,
      ``'pirm_reg_data'``, ``'pirm_reg_data_lt'``, or NULL when no
      tier resolved (Unknown).

    The frontend's :file:`fleet.ts` mirrors this shape verbatim
    (snake_case keys); any drift surfaces in the route's integration
    tests and the frontend's vitest assertions.
    """

    model_config = ConfigDict(from_attributes=True)

    marke: str | None
    komercinis_pav: str | None
    gamybos_metai: int | None
    kategorija_klase_code: str | None
    kategorija_klase_description_en: str | None
    fuel_category: str | None
    fuel_category_description_en: str | None
    rida: int | None
    galia: int | None
    apskritis_code: str | None
    apskritis_description_en: str | None
    dae_statusas_code: str | None
    production_year_derived: int | None
    vehicle_age_years_source: str | None
    # polish-fleet-database REQ-4: 3 additional fields the row table
    # surfaces. ``rida`` + ``fuel_category`` are already declared above
    # (v1 row projection); ``production_year_derived`` +
    # ``vehicle_age_years_source`` come from Wave 1 (polish-data-quality
    # ADR-0028). The 3 new keys this spec adds are direct ``VehicleSnapshot``
    # text/integer columns; null values are permitted on every one.
    kilmes_salis: str | None
    keb_pavadinimas: str | None
    vehicle_age_years: int | None


class VehiclesQueryRequest(BaseModel):
    """Request body of ``POST /api/v1/vehicles/query`` (REQ-3).

    Fields:

    * ``snapshot_date`` — optional explicit snapshot pin; defaults to
      the latest successfully-imported snapshot via
      :func:`app.modules.vehicles.services.resolve_snapshot_date`.
    * ``filters`` — :class:`FilterSpec` re-exported from
      :mod:`app.modules.vehicles.filters`. ``extra="forbid"`` rejects
      unknown filter keys with HTTP 422 (per REQ-1 acceptance).
    * ``aggregations`` — list of named aggregation tokens to compute
      and include in the response. Tokens MUST be members of the
      closed v1 set (``"total"``, ``"by_marke_top_20"``,
      ``"by_fuel_category"``, ``"by_apskritis"``); unknown tokens are
      rejected by the route layer with HTTP 422 (REQ-4 acceptance).
    * ``page`` / ``page_size`` — 1-based pagination; ``page_size`` is
      capped at 100 (Pydantic-level bound) per REQ-3 acceptance.
    * ``sort`` — sort spec; defaults to ``"-gamybos_metai"`` (descending
      production year) per REQ-3 acceptance.
    """

    model_config = ConfigDict(extra="forbid")

    snapshot_date: date | None = None
    filters: FilterSpec = Field(default_factory=FilterSpec)
    aggregations: list[str] = Field(default_factory=list)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)
    sort: str = "-gamybos_metai"


class VehiclesQueryResponse(BaseModel):
    """Response body of ``POST /api/v1/vehicles/query`` (REQ-3).

    Fields:

    * ``snapshot_date`` — the resolved snapshot's date key (echoes the
      request's pin, or the latest snapshot if unpinned).
    * ``applied_filters`` — echo of the request's ``filters`` field
      (post-validation).
    * ``total`` — total row count for the filtered universe (NOT the
      page row count); equals ``aggregations.total`` when ``"total"``
      is requested.
    * ``aggregations`` — :class:`FleetAggregates` envelope. Only the
      keys requested in ``VehiclesQueryRequest.aggregations`` are
      populated; the rest are absent from the JSON output.
    * ``items`` — the page's :class:`VehicleRow` rows (length
      ≤ ``page_size``).
    * ``page`` / ``page_size`` — echo of request pagination.
    * ``total_pages`` — ``ceil(total / page_size)`` (or 0 when
      ``total == 0``).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    applied_filters: FilterSpec
    total: int
    aggregations: FleetAggregates
    items: list[VehicleRow]
    page: int
    page_size: int
    total_pages: int


# ---------------------------------------------------------------------------
# dashboard-brand-model T02 — /brands + /models lookup-endpoint schemas
# (REQ-1 / REQ-2). Both endpoints return ``{snapshot_date, items: [...]}``
# envelopes; ``BrandLookupRow`` carries ``(brand, count)`` and
# ``ModelLookupRow`` carries ``(brand, model, count)`` so the autocomplete
# UX can surface "BMW (84,231)" / "BMW · X5 (1,203)" without a second
# round-trip. Distinct from :class:`MarkeAggregateRow` (the fleet-database
# aggregate row) — the lookup endpoints don't share that envelope because
# they don't carry the cross-aggregate ``Optional[...]`` shape.
#
# Cross-dashboard contract (per spec REQ-1 / REQ-2 acceptance):
#
# * ``/brands`` is sorted ASC by ``brand`` (case-insensitive) — the route
#   handler in T02 applies ``ORDER BY LOWER(marke)`` so the JSON ordering
#   matches the autocomplete's display order verbatim.
# * ``/models`` is sorted ASC by ``(brand, model)`` (case-insensitive) so
#   multi-brand autocompletes group by brand.
# * Empty-result lists (``items: []``) are valid; the route never returns
#   404 for "filter narrowed to zero" — 404 is reserved for the empty-DB
#   signal (REQ-9, mirrors the rest of the ``/vehicles/*`` surface).
# ---------------------------------------------------------------------------


class BrandLookupRow(BaseModel):
    """One row in :class:`BrandLookupResponse.items`
    (``dashboard-brand-model`` REQ-1).

    Fields:

    * ``brand`` — ``MARKE`` value (publisher's raw make string,
      case-preserved).
    * ``count`` — number of rows in the resolved snapshot whose ``MARKE``
      equals this brand (used by the autocomplete to surface
      "BMW (84,231)").
    """

    model_config = ConfigDict(from_attributes=True)

    brand: str
    count: int


class BrandLookupResponse(BaseModel):
    """Response body of ``GET /api/v1/vehicles/brands``
    (``dashboard-brand-model`` REQ-1).

    Distinct list of ``MARKE`` values for the resolved snapshot, sorted
    ASC by ``brand`` (case-insensitive). The list is the FULL distinct
    set up to the ``limit`` cap (default 50, max 500 — typical
    publisher emits ~140 brands so a single ``limit=500`` round-trip
    is sufficient for autocomplete prefetch).

    Empty-result lists (``items: []``) are valid; 404 is reserved for
    the empty-DB signal (REQ-9, mirrors the rest of the ``/vehicles/*``
    surface).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[BrandLookupRow]


class ModelLookupRow(BaseModel):
    """One row in :class:`ModelLookupResponse.items`
    (``dashboard-brand-model`` REQ-2).

    Fields:

    * ``brand`` — the ``MARKE`` value the model belongs to (echoed for
      multi-brand autocompletes that need the full ``(brand, model)``
      pair on each row).
    * ``model`` — the ``KOMERCINIS_PAV`` value.
    * ``count`` — number of rows in the resolved snapshot matching this
      ``(brand, model)`` pair.
    """

    model_config = ConfigDict(from_attributes=True)

    brand: str
    model: str
    count: int


class ModelLookupResponse(BaseModel):
    """Response body of ``GET /api/v1/vehicles/models``
    (``dashboard-brand-model`` REQ-2).

    Distinct ``(brand, model)`` pairs for the supplied ``brand`` filter
    (REQUIRED, repeatable), sorted ASC by ``(brand, model)``
    (case-insensitive). ``limit`` defaults to 50, max 1000 (per-brand
    autocomplete is well-bounded — publisher emits ~3000 distinct models
    in total but ~30 per brand).

    Empty-result lists (``items: []``) are valid; 404 is reserved for
    the empty-DB signal.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[ModelLookupRow]


# ---------------------------------------------------------------------------
# dashboard-brand-model T04 — /stats/top-brands + /stats/top-models
# (REQ-3 / REQ-4). Both schemas share the ``StatsByFuel``-style envelope
# (filter-aware ``applied_filters`` echo with default ``{}`` so the
# no-filter path is byte-equivalent to the legacy fleet-overview shape
# under ``response_model_exclude_defaults=True``).
# ---------------------------------------------------------------------------


class TopBrandItem(BaseModel):
    """One row in :class:`StatsTopBrands.items`
    (``dashboard-brand-model`` REQ-3).

    Fields:

    * ``brand`` — the ``MARKE`` value, OR the literal ``"Other"`` for the
      roll-up bucket emitted as the 21st row when ≥21 distinct brands
      match the filter (the bucket aggregates counts of every brand
      beyond rank 20 by ``count`` desc).
    * ``count`` — number of rows in the resolved snapshot whose
      ``MARKE`` equals this brand (or, for the ``"Other"`` row, the sum
      of all rolled-up brand counts).
    """

    model_config = ConfigDict(from_attributes=True)

    brand: str
    count: int


class StatsTopBrands(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/top-brands``
    (``dashboard-brand-model`` REQ-3).

    Top-N brands by row count for the resolved snapshot, optionally
    narrowed by the 7-axis :class:`BrandModelFilters` envelope. Items
    are sorted by ``count`` desc; the list contains AT MOST 21 entries
    (top-20 + a single ``"Other"`` roll-up). When ≤20 distinct brands
    match, ``"Other"`` is OMITTED (no roll-up needed).

    ``applied_filters`` (REQ-3): an OPTIONAL echo of the resolved 7-axis
    :class:`BrandModelFilters` envelope plus the resolved ``snapshot_date``.
    Defaults to ``{}`` so the no-filter path remains backward-compatible
    — the route handler ships ``response_model_exclude_defaults=True`` so
    the empty default is OMITTED from the JSON envelope (preserves the
    ``set(body.keys()) == {"snapshot_date", "items"}`` invariant). When
    filters are populated, the route writes the populated
    ``filters.model_dump(exclude_none=True)`` plus the resolved
    ``snapshot_date`` so the frontend can render filter chips without a
    second round-trip.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[TopBrandItem]
    applied_filters: dict[str, Any] = Field(default_factory=dict)


class TopModelItem(BaseModel):
    """One row in :class:`StatsTopModels.items`
    (``dashboard-brand-model`` REQ-4).

    Fields:

    * ``brand`` — the ``MARKE`` value, OR the literal ``"Other"`` for the
      roll-up bucket emitted as the 16th row when ≥16 distinct
      ``(brand, model)`` pairs match the filter.
    * ``model`` — the ``KOMERCINIS_PAV`` value, OR the literal
      ``"Other"`` paired with ``brand="Other"`` on the roll-up row.
    * ``count`` — number of rows matching the ``(brand, model)`` pair
      (or the sum of rolled-up counts for the ``"Other"`` row).
    """

    model_config = ConfigDict(from_attributes=True)

    brand: str
    model: str
    count: int


class StatsTopModels(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/top-models``
    (``dashboard-brand-model`` REQ-4).

    Top-N ``(brand, model)`` pairs by row count for the resolved snapshot,
    optionally narrowed by the 7-axis :class:`BrandModelFilters`
    envelope. Items are sorted by ``count`` desc; the list contains AT
    MOST 16 entries (top-15 + a single ``"Other"`` roll-up where both
    ``brand`` and ``model`` carry the literal ``"Other"``). When ≤15
    distinct pairs match, ``"Other"`` is OMITTED.

    ``applied_filters`` follows the same backward-compat rule as
    :class:`StatsTopBrands` — default ``{}`` is excluded from the JSON
    envelope by the route's ``response_model_exclude_defaults=True``
    decorator argument.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[TopModelItem]
    applied_filters: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# dashboard-brand-model T05 — /stats/by-year (REQ-5). Fixed 31-bucket
# layout: 30 individual years from ``[snapshot_year - 29 .. snapshot_year]``
# (most-recent first) plus a final ``">30 yrs"`` catch-all that aggregates
# both NULL ``GAMYBOS_METAI`` rows AND rows with year < ``snapshot_year - 29``.
# Mirrors the ``StatsByFuel`` envelope: ``applied_filters`` defaults to
# ``{}`` so the no-filter path stays byte-equivalent under
# ``response_model_exclude_defaults=True``.
# ---------------------------------------------------------------------------


class YearBucketItem(BaseModel):
    """One row in :class:`StatsByYear.items`
    (``dashboard-brand-model`` REQ-5).

    Fields:

    * ``year_bucket`` — the 4-digit ISO year (e.g. ``"2024"``) for one of
      the 30 individual-year buckets, OR the literal ``">30 yrs"`` for
      the catch-all bucket aggregating both NULL ``GAMYBOS_METAI`` rows
      AND rows with ``GAMYBOS_METAI < snapshot_year - 29``.
    * ``count`` — number of rows in the resolved snapshot whose
      ``GAMYBOS_METAI`` falls into this bucket (zero-count buckets ARE
      INCLUDED so the chart renders all 31 slots).
    """

    model_config = ConfigDict(from_attributes=True)

    year_bucket: str
    count: int


class StatsByYear(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/by-year``
    (``dashboard-brand-model`` REQ-5).

    Per-``GAMYBOS_METAI`` counts for the resolved snapshot, grouped into
    a fixed 31-bucket layout. Items list is ALWAYS exactly 31 entries in
    fixed order: 30 individual years from
    ``[snapshot_year - 29 .. snapshot_year]`` (most-recent first — so the
    first item is the snapshot year, the 30th is ``snapshot_year - 29``)
    plus a final ``">30 yrs"`` bucket aggregating BOTH:

    * NULL ``GAMYBOS_METAI`` rows (consistent with "we don't know its
      age, treat as old"),
    * rows with year < ``snapshot_year - 29`` (rows older than 30 years).

    Buckets with ``count == 0`` ARE INCLUDED so the bar chart renders all
    31 slots regardless of the snapshot's distribution. This mirrors the
    stable-bucket pattern from :class:`StatsByAge`'s 7-bucket layout (the
    helper post-pads zero-count buckets in Python).

    ``applied_filters`` follows the same backward-compat rule as
    :class:`StatsByFuel` / :class:`StatsTopBrands` — default ``{}`` is
    excluded from the JSON envelope by the route's
    ``response_model_exclude_defaults=True`` decorator argument.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[YearBucketItem]
    applied_filters: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# dashboard-brand-model T06 — /stats/by-region (REQ-6, filter-aware).
# ---------------------------------------------------------------------------
#
# Mirrors :class:`CountyStatItem` / :class:`StatsByCounty` envelope verbatim
# (lookup-FK shape: ``apskritis_code`` + ``apskritis_description_en`` +
# ``count``) — but adds the ``BrandModelFilters`` ``applied_filters`` echo
# on top so the brand-model dashboard can render filter chips without a
# second round-trip. Default ``{}`` is excluded from the JSON envelope by
# the route's ``response_model_exclude_defaults=True`` decorator argument
# (mirrors :class:`StatsByFuel` / :class:`StatsByYear`).
#
# The cosmetic differences vs :class:`StatsByCounty`:
#   * ``RegionStatItem`` is a separate class so docstrings carry the
#     ``BrandModelFilters`` REQ-6 reference (vs the legacy fleet-overview
#     REQ-5 reference). Field shapes are identical so the row payload is
#     byte-equivalent at the wire level.
#   * ``StatsByRegion`` declares ``applied_filters`` (StatsByCounty does
#     not — the legacy /stats/by-county route is filter-unaware).


class RegionStatItem(BaseModel):
    """One row in :class:`StatsByRegion.items`
    (``dashboard-brand-model`` REQ-6).

    Lookup-FK shape mirrors :class:`CountyStatItem` exactly — same field
    names + types so the payload is byte-equivalent at the wire level.
    The class exists as a separate type so the docstring carries the
    REQ-6 / brand-model dashboard context (vs the legacy fleet-overview
    REQ-5 reference on :class:`CountyStatItem`).
    """

    model_config = ConfigDict(from_attributes=True)

    apskritis_code: str
    apskritis_description_en: str | None
    count: int


class StatsByRegion(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/by-region``
    (``dashboard-brand-model`` REQ-6).

    Per-``APSKRITIS`` counts for the resolved snapshot, sorted desc by
    ``count``. Filter-aware via the 7-axis :class:`BrandModelFilters`
    envelope (``region`` axis narrows to a single county; AND-combines
    with other axes). NULL FK rows collapse into a single ``"Unknown"``
    bucket only when its count > 0.

    ``applied_filters`` follows the same backward-compat rule as
    :class:`StatsByFuel` / :class:`StatsByYear` — default ``{}`` is
    excluded from the JSON envelope by the route's
    ``response_model_exclude_defaults=True`` decorator argument.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[RegionStatItem]
    applied_filters: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# dashboard-brand-model T07 — VehicleSearchRow (REQ-8).
#
# Element of ``Page[VehicleSearchRow]`` returned by
# ``GET /api/v1/vehicles/search``. The 7 result-table columns specified in
# spec REQ-8 (``MARKE``, ``KOMERCINIS_PAV``, ``GAMYBOS_METAI``,
# ``DEGALAI``, ``APSKRITIS``, ``RIDA``, ``DAE_STATUSAS``) are projected
# alongside the resolved ``snapshot_date`` so the frontend's results
# table renders without additional round-trips. Lookup-table FKs are
# joined and projected as ``*_code`` strings (consistent with the Top-N
# aggregates).
# ---------------------------------------------------------------------------


class VehicleSearchRow(BaseModel):
    """One row in ``Page[VehicleSearchRow]`` for ``GET /vehicles/search``
    (``dashboard-brand-model`` REQ-8).

    Fields map 1:1 to the dashboard's 7 result-table columns plus the
    resolved ``snapshot_date`` (constant per request, kept on the row so
    the frontend's table renderer doesn't need to thread it separately):

    * ``snapshot_date`` — the resolved snapshot date.
    * ``marke`` — the row's ``MARKE`` (publisher's brand). Always
      populated (``MARKE`` is never NULL in practice; spec keeps it
      ``str`` not ``str | None``).
    * ``komercinis_pav`` — the row's commercial model name. Nullable
      (publisher allows missing model names).
    * ``gamybos_metai`` — production year (nullable per source schema).
    * ``degalai_code`` — joined ``degalai.code`` for the row's
      ``degalai_id`` FK; ``None`` when the FK is NULL.
    * ``apskritis_code`` — joined ``apskritis.code`` for the row's
      ``apskritis_id`` FK; ``None`` when the FK is NULL.
    * ``rida`` — odometer reading (BIGINT, nullable per source schema).
    * ``dae_statusas_code`` — joined ``dae_statusas.code`` for the row's
      ``dae_statusas_id`` FK; ``None`` when the FK is NULL.

    All fields are read-only — this schema has NO companion write-model.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    marke: str
    komercinis_pav: str | None
    gamybos_metai: int | None
    degalai_code: str | None
    apskritis_code: str | None
    rida: int | None
    dae_statusas_code: str | None


# ---------------------------------------------------------------------------
# dashboard-regional T01 — Regional Distribution by-region envelope (REQ-1).
# ---------------------------------------------------------------------------
#
# Distinct from :class:`StatsByCounty` (fleet-overview REQ-5) and
# :class:`StatsByRegion` (dashboard-brand-model REQ-6) — both of which
# project ``apskritis_code`` + ``apskritis_description_en`` (county-only).
# This dashboard's by-region envelope is GRANULARITY-AWARE: the same
# response shape carries ``region_code`` + ``region_description_en`` for
# either ``apskritis`` (county, 10 buckets) OR ``savivaldybe``
# (municipality, 60 buckets), discriminated by the top-level
# ``granularity`` field. The route layer dispatches on the
# ``granularity`` query param to the appropriate ``GROUP BY`` against the
# matching lookup table.
#
# Class names carry the ``Regional`` prefix so they don't collide with
# the existing ``StatsByRegion`` / ``RegionStatItem`` classes owned by
# the brand-model dashboard. The two families coexist in ``__all__``.

# Granularity discriminator type alias — used by every Regional endpoint
# query param + response body. ``Literal[...]`` so FastAPI / pydantic
# emits 422 for any value outside this set.
Granularity = Literal["county", "municipality"]


class RegionalCountItem(BaseModel):
    """One row in :class:`StatsRegionalByRegion.items`
    (``dashboard-regional`` REQ-1 / REQ-2).

    Lookup-FK shape mirrors :class:`CountyStatItem` exactly but with
    granularity-neutral field names — ``region_code`` /
    ``region_description_en`` carry either the county code+description
    (when ``granularity == "county"``) or the municipality
    name+description (when ``granularity == "municipality"``).
    """

    model_config = ConfigDict(from_attributes=True)

    region_code: str
    region_description_en: str | None
    count: int


class StatsRegionalByRegion(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/regional/by-region``
    (``dashboard-regional`` REQ-1 / REQ-2).

    Per-region counts for the resolved snapshot, sorted desc by ``count``.
    Region dimension is selected by the ``granularity`` query param —
    ``"county"`` (10 ``apskritis`` buckets) or ``"municipality"`` (60
    ``savivaldybe`` buckets). NULL FK rows collapse into a single
    ``"Unknown"`` bucket only when its count > 0.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    granularity: Granularity
    items: list[RegionalCountItem]


# ---------------------------------------------------------------------------
# dashboard-regional T05 — Regional composition envelope (REQ-5).
# ---------------------------------------------------------------------------
#
# Single ``GROUP BY region_code`` with conditional aggregates feeds the
# two ranking widgets (corporate-concentration + avg-age) without N+1
# fan-out. Items are returned in ``region_code`` ascending order; the
# client sorts client-side per ranking display. ``juridinis_pct`` is
# rounded to 4 decimals (0.0..1.0); ``0.0`` when ``total == 0`` (cannot
# happen for buckets emitted by the GROUP BY, but the contract is
# explicit). ``avg_vehicle_age_years`` is ``None`` when no rows in the
# bucket carry a non-NULL ``vehicle_age_years``.


class RegionalCompositionItem(BaseModel):
    """One row in :class:`StatsRegionalComposition.items`
    (``dashboard-regional`` REQ-5).

    Carries ``total`` + ``juridinis`` raw counts so the client can
    rebuild the ratio at higher precision if needed; ``juridinis_pct``
    is the server-rounded display value (4 decimals). ``region_code`` /
    ``region_description_en`` follow the same granularity-neutral shape
    as :class:`RegionalCountItem`.
    """

    model_config = ConfigDict(from_attributes=True)

    region_code: str
    region_description_en: str | None
    total: int
    juridinis: int
    juridinis_pct: float
    avg_vehicle_age_years: float | None


class StatsRegionalComposition(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/regional/composition``
    (``dashboard-regional`` REQ-5).

    Per-region composition aggregates for the resolved snapshot, with
    items in ``region_code`` ascending order. One round-trip feeds the
    two ranking widgets (corporate-concentration + avg-age) — no N+1
    fan-out across regions.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    granularity: Granularity
    items: list[RegionalCompositionItem]


# ---------------------------------------------------------------------------
# dashboard-regional T06 — per-region top-brands envelope (REQ-3).
# ---------------------------------------------------------------------------
#
# Drill-down endpoint: top-10 ``MARKE`` counts within a single region
# (county OR municipality). Granularity is INFERRED from the path
# parameter ``region_code`` and echoed in the response body so the
# client can render the byte-exact ``Top 10 brands in {region_code}``
# title without an additional probe. The route layer raises 404 with
# byte-exact ``"region not found"`` when ``region_code`` matches
# neither ``apskritis.code`` nor any value in the snapshot's
# ``vehicle_snapshots.savivaldybe`` column.


class RegionBrandItem(BaseModel):
    """One row in :class:`StatsRegionBrands.items` (``dashboard-regional`` REQ-3).

    Compact per-brand envelope: just the brand name and its row count
    within the selected region. No ``description_en`` field — ``MARKE``
    is a free-text column on :class:`VehicleSnapshot` and has no
    lookup table to source descriptions from. ``Nuasmeninta`` rows
    are pass-through and appear as a ``"Nuasmeninta"`` bucket if they
    rank in the top 10 (matches fleet-overview's pass-through rule).
    """

    model_config = ConfigDict(from_attributes=True)

    marke: str
    count: int


class StatsRegionBrands(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/region/{region_code}/brands``
    (``dashboard-regional`` REQ-3).

    Top-10 ``MARKE`` counts within the selected region, sorted desc.
    ``granularity`` is inferred from ``region_code`` (county wins on
    ambiguous ties) and echoed back so the client renders the
    drill-down chart title byte-exact without a second round-trip.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionBrandItem]


# ---------------------------------------------------------------------------
# dashboard-regional T07 — per-region composition envelope (REQ-4).
# ---------------------------------------------------------------------------
#
# Drill-down endpoint: urban/rural classification + owner-type split +
# avg vehicle age for a single region. Granularity is INFERRED from the
# path parameter ``region_code`` exactly like T06 (county wins on
# ambiguous ties). The route layer raises 404 with byte-exact
# ``"region not found"`` when ``region_code`` matches neither
# ``apskritis.code`` nor any value in the snapshot's
# ``vehicle_snapshots.savivaldybe`` column.
#
# ``OwnerTypeSplit.unknown`` is always declared on the pydantic model
# but defaults to 0; the route handler uses
# ``response_model_exclude_defaults=True`` to omit the ``unknown`` key
# from the serialised JSON whenever the bucket is empty (i.e. no rows
# with NULL ``vald_tipas_id`` exist for the region) — matching the
# spec's "appears only when rows with NULL vald_tipas_id exist" rule.
# ``UrbanRuralSplit`` and ``StatsRegionComposition`` carry no defaults
# so their fields are always present in the response.


class UrbanRuralSplit(BaseModel):
    """Urban / rural row counts for a single region (``dashboard-regional`` REQ-4).

    Urban = vehicles whose holder municipality is a member of the
    canonical 5-entry :data:`URBAN_MUNICIPALITIES` frozenset
    (``Vilniaus m. sav.``, ``Kauno m. sav.``, ``Klaipėdos m. sav.``,
    ``Šiaulių m. sav.``, ``Panevėžio m. sav.``); rural = everything else.
    For a county region, ``urban`` sums across the urban municipalities
    that fall inside that county.
    """

    model_config = ConfigDict(from_attributes=True)

    urban: int
    rural: int


class OwnerTypeSplit(BaseModel):
    """Owner-type row counts for a single region (``dashboard-regional`` REQ-4).

    ``fizinis`` = rows whose ``vald_tipas.code`` is the literal string
    ``"Fizinis"``; ``juridinis`` = ``"Juridinis"``; ``unknown`` = rows
    with NULL ``vald_tipas_id`` (no FK match against the lookup table).
    The ``unknown`` field defaults to 0 so the route's
    ``response_model_exclude_defaults=True`` hint omits the key from
    the serialised JSON whenever the bucket is empty — matching the
    spec's "appears only when rows with NULL ``vald_tipas_id`` exist"
    contract. ``fizinis`` and ``juridinis`` likewise default to 0; the
    client treats absent-or-zero identically (idiomatic pydantic
    default-omission).
    """

    model_config = ConfigDict(from_attributes=True)

    fizinis: int = 0
    juridinis: int = 0
    unknown: int = 0


class StatsRegionComposition(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/region/{region_code}/composition``
    (``dashboard-regional`` REQ-4).

    Per-region composition envelope: urban/rural counts, owner-type
    split, and average vehicle age. ``granularity`` is inferred from
    ``region_code`` (county wins on ambiguous ties) and echoed back so
    the client can render context-dependent labels without a second
    round-trip. ``avg_vehicle_age_years`` is ``AVG(vehicle_age_years)``
    over rows with non-NULL ``vehicle_age_years``; ``None`` when no
    such rows exist in the region.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    region_code: str
    granularity: Granularity
    urban_rural: UrbanRuralSplit
    owner_type: OwnerTypeSplit
    avg_vehicle_age_years: float | None


# ---------------------------------------------------------------------------
# feature-regional-drilldown — 6 region-scoped drill-down schemas (REQ-1..6).
# ---------------------------------------------------------------------------


class RegionAgeMileageCell(BaseModel):
    """One row in :class:`StatsRegionAgeMileage.items` (REQ-1)."""

    model_config = ConfigDict(from_attributes=True)

    age_bucket: str
    mileage_bucket: str
    count: int


class StatsRegionAgeMileage(BaseModel):
    """Region-scoped age x mileage matrix envelope (REQ-1)."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionAgeMileageCell]


class RegionFuelMixItem(BaseModel):
    """One row in :class:`StatsRegionFuelMix.items` (REQ-2)."""

    model_config = ConfigDict(from_attributes=True)

    fuel_category: str
    count: int


class StatsRegionFuelMix(BaseModel):
    """Region-scoped fuel-category distribution envelope (REQ-2)."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionFuelMixItem]


class RegionEvAdoptionItem(BaseModel):
    """One row in :class:`StatsRegionEvAdoption.items` (REQ-3)."""

    model_config = ConfigDict(from_attributes=True)

    year: int
    ev_pct: float
    ev_count: int
    total: int


class StatsRegionEvAdoption(BaseModel):
    """Region-scoped EV-adoption envelope (REQ-3) — exactly 10 entries."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionEvAdoptionItem]


class RegionTopModelItem(BaseModel):
    """One row in :class:`StatsRegionTopModels.items` (REQ-4)."""

    model_config = ConfigDict(from_attributes=True)

    marke: str
    komercinis_pav: str
    count: int


class StatsRegionTopModels(BaseModel):
    """Region-scoped top-10 models envelope (REQ-4) — <= 10 entries."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionTopModelItem]


class StatsRegionAvgAge(BaseModel):
    """Region-scoped single-figure average vehicle age envelope (REQ-5)."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    region_code: str
    region_name: str | None
    granularity: Granularity
    avg_age_years: float | None
    count: int


class RegionOriginMixItem(BaseModel):
    """One row in :class:`StatsRegionOriginMix.items` (REQ-6).

    Bucket is one of ``Domestic | EU | Non-EU | Unknown`` per the
    ADR-0025 4-bucket rule. All 4 buckets are always present in fixed
    order regardless of zero-count.
    """

    model_config = ConfigDict(from_attributes=True)

    bucket: Literal["Domestic", "EU", "Non-EU", "Unknown"]
    count: int


class StatsRegionOriginMix(BaseModel):
    """Region-scoped 4-bucket origin-mix envelope (REQ-6) — exactly 4 items."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionOriginMixItem]


# ---------------------------------------------------------------------------
# dashboard-age-mileage — 7 stats envelopes + their item rows
# (REQ-1..REQ-7). T02 lands the schemas; T04..T09 land the SQL helpers and
# routes that emit them. All envelopes follow the
# ``{snapshot_date, items: [...]}`` pattern of :class:`StatsByAge`. The
# snake_case field names are wire-locked: any rename requires a
# coordinated ``/refine`` of dashboard-age-mileage and its frontend
# consumer (T11 ``lib/dashboard.ts`` typed factories).
#
# Item-row split:
#
# * :class:`BucketCountItem` — shared 2-field row for the four "single-
#   axis bucketed count" endpoints (REQ-1 production-year, REQ-2 first-LT-
#   reg-year, REQ-3 by-mileage, REQ-5 by-body-type). Single source of
#   truth for the ``{bucket, count}`` shape.
# * :class:`AgeMileageMatrixCell` — REQ-4's 2-axis (age x mileage) cell.
# * :class:`AvgMileageByAgeItem` — REQ-6's row carries a nullable
#   ``avg_rida_km`` (None for zero-count buckets) plus the contributing-
#   row counter ``count_with_rida``.
# * :class:`HighMileageSegmentItem` — REQ-7's row aggregates per
#   ``(marke, komercinis_pav)`` segment within the ``RIDA > 200000``
#   filter; ``avg_age_years`` is nullable when every contributing row has
#   NULL ``vehicle_age_years``.
# ---------------------------------------------------------------------------


class BucketCountItem(BaseModel):
    """One row in the four single-axis bucketed-count envelopes.

    Shared by :class:`StatsByProductionYear` (REQ-1),
    :class:`StatsByFirstLtRegYear` (REQ-2), :class:`StatsByMileage`
    (REQ-3), and :class:`StatsByBodyType` (REQ-5). The ``bucket`` string
    IS the semantic identifier (e.g. ``"2010"``, ``">30 yrs"``,
    ``"100-200k"``, ``"Sedan"``, ``"Other"``, ``"Unknown"``); there is no
    separate code/description axis.
    """

    model_config = ConfigDict(from_attributes=True)

    bucket: str
    count: int


class StatsByProductionYear(BaseModel):
    """Response body of ``GET /vehicles/stats/by-production-year`` (REQ-1).

    Per the spec, the items list contains a stable 33-label sequence:
    31 individual production-year buckets within the 30-year cap window,
    followed by ``">30 yrs"`` (rolling up older vehicles) and
    ``"Unknown"`` (NULL ``GAMYBOS_METAI``). Zero-count buckets ARE
    included so the frontend can render a deterministic bar chart.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[BucketCountItem]


class StatsByFirstLtRegYear(BaseModel):
    """Response body of ``GET /vehicles/stats/by-first-lt-reg-year`` (REQ-2).

    Same 33-label sequence as :class:`StatsByProductionYear`, but
    bucketing on ``PIRM_REG_DATA_LT`` (year of first Lithuanian
    registration) instead of ``GAMYBOS_METAI`` (production year). The
    distinctness assertion in REQ-2 (a row produced in 2010 but first
    LT-registered in 2024 lands in ``"2010"`` for REQ-1 vs ``"2024"``
    here) is enforced by T04's tests.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[BucketCountItem]


class StatsByMileage(BaseModel):
    """Response body of ``GET /vehicles/stats/by-mileage`` (REQ-3).

    Items list is ALWAYS 7 entries in
    :data:`app.modules.vehicles.stats.MILEAGE_BUCKETS_ORDER` order
    (``"<50k", "50-100k", "100-200k", "200-300k", "300-500k", ">500k",
    "Unknown"``), zero-count buckets included.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[BucketCountItem]


class StatsByBodyType(BaseModel):
    """Response body of ``GET /vehicles/stats/by-body-type`` (REQ-5).

    Top-8 body types by count, followed by an ``"Other"`` rollup of the
    remaining body types and an ``"Unknown"`` bucket for rows with NULL
    ``keb_pavadinimas_id`` (only emitted when its count > 0). Up to 10
    items in total.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[BucketCountItem]


class AgeMileageMatrixCell(BaseModel):
    """One cell in :class:`StatsAgeMileageMatrix.items` (REQ-4).

    Two-axis aggregate: ``age_bucket`` is one of the 7
    :data:`app.modules.vehicles.stats.AGE_BUCKETS_ORDER` labels,
    ``mileage_bucket`` is one of the 7
    :data:`app.modules.vehicles.stats.MILEAGE_BUCKETS_ORDER` labels.
    """

    model_config = ConfigDict(from_attributes=True)

    age_bucket: str
    mileage_bucket: str
    count: int


class StatsAgeMileageMatrix(BaseModel):
    """Response body of ``GET /vehicles/stats/age-mileage-matrix`` (REQ-4).

    The ``items`` list is the rectangular Cartesian product of
    ``AGE_BUCKETS_ORDER`` x ``MILEAGE_BUCKETS_ORDER[:-1]`` — the
    mileage axis omits the trailing ``"Unknown"`` label per spec
    REQ-4 visual contract, yielding ``7 x 6 = 42`` cells on the wire.
    T06 enforces the exact shape delivered by the SQL helper.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[AgeMileageMatrixCell]


class AvgMileageByAgeItem(BaseModel):
    """One row in :class:`StatsAvgMileageByAge.items` (REQ-6).

    ``avg_rida_km`` is the SQL ``AVG(RIDA)`` over rows in this age bucket
    with non-NULL ``RIDA`` — ``None`` when ``count_with_rida == 0``.
    ``count_with_rida`` is the count of contributing (non-NULL ``RIDA``)
    rows; clients can use it to spot statistically thin buckets.
    """

    model_config = ConfigDict(from_attributes=True)

    age_bucket: str
    avg_rida_km: float | None
    count_with_rida: int


class StatsAvgMileageByAge(BaseModel):
    """Response body of ``GET /vehicles/stats/avg-mileage-by-age`` (REQ-6).

    Items list is ALWAYS 7 entries in
    :data:`app.modules.vehicles.stats.AGE_BUCKETS_ORDER` order, including
    zero-count buckets (``avg_rida_km=None``) — same stability rule as
    :class:`StatsByAge`.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[AvgMileageByAgeItem]


class HighMileageSegmentItem(BaseModel):
    """One row in :class:`StatsHighMileageSegments.items` (REQ-7).

    Aggregate over rows where ``RIDA > HIGH_MILEAGE_THRESHOLD_KM``
    (200_000), grouped by ``(marke, komercinis_pav)``. Per REQ-7, the
    ``avg_*`` fields are computed within the filtered subset only.
    ``avg_age_years`` is ``None`` when every contributing row has NULL
    ``vehicle_age_years``.
    """

    model_config = ConfigDict(from_attributes=True)

    marke: str
    komercinis_pav: str
    count_high_mileage: int
    avg_rida_km: float
    avg_age_years: float | None


class StatsHighMileageSegments(BaseModel):
    """Response body of ``GET /vehicles/stats/high-mileage-segments`` (REQ-7).

    Top-20 ``(marke, komercinis_pav)`` segments by ``count_high_mileage``
    (descending), tie-broken by ``marke`` then ``komercinis_pav``
    ascending — see T09's tests + the SQL helper for the canonical sort
    contract.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[HighMileageSegmentItem]


# ---------------------------------------------------------------------------
# dashboard-import-origins — REQ-1..REQ-6
# ---------------------------------------------------------------------------


class OriginStatItem(BaseModel):
    """One row in :class:`StatsByOrigin.items` (REQ-1).

    ``kilmes_salis_code`` is normally an ISO-3 code (e.g. ``"DEU"``,
    ``"USA"``); it is the literal string ``"Other"`` for the rolled-up
    16th bucket and ``"Unknown"`` for the trailing NULL/empty
    ``KILMES_SALIS`` bucket. ``count`` is ``COUNT(*)`` over rows in that
    bucket.
    """

    model_config = ConfigDict(from_attributes=True)

    kilmes_salis_code: str
    count: int


class StatsByOrigin(BaseModel):
    """Response body of ``GET /vehicles/stats/by-origin`` (REQ-1).

    The first ≤15 items are real ISO-3 codes sorted by ``count`` desc;
    a 16th ``Other`` item appears when rows beyond the top-15 exist; an
    ``Unknown`` item is appended at the END only when rows with
    NULL/empty ``KILMES_SALIS`` exist.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[OriginStatItem]


class OriginByYearItem(BaseModel):
    """One row in :class:`StatsOriginByYear.items` (REQ-2).

    ``year`` is one of the 21 entries in the inclusive 20-year window
    ``[snapshot_year - 20, snapshot_year]``. ``counts`` has a stable key
    set: the 5 globally top-origin codes plus the literal key
    ``"Other"`` (which aggregates everything outside the top-5,
    including NULL/empty ``KILMES_SALIS``). Years with zero rows still
    appear with an all-zero ``counts`` mapping so the stacked area
    renders stably.
    """

    model_config = ConfigDict(from_attributes=True)

    year: int
    counts: dict[str, int]


class StatsOriginByYear(BaseModel):
    """Response body of ``GET /vehicles/stats/origin-by-year`` (REQ-2).

    ``top_origins`` lists the 5 globally top origin codes by total
    count over the 20-year window — used by the frontend to drive a
    deterministic stacked-area series order. ``items`` contains one
    entry per year in the window (21 entries total).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    top_origins: list[str]
    items: list[OriginByYearItem]


class OriginByCountyCounty(BaseModel):
    """One county descriptor in :class:`StatsOriginByCounty.counties` (REQ-3).

    Joined from the ``apskritis`` lookup. ``apskritis_description_en``
    is nullable (the lookup row may be missing the EN translation).
    """

    model_config = ConfigDict(from_attributes=True)

    apskritis_code: str
    apskritis_description_en: str | None


class OriginByCountyItem(BaseModel):
    """One non-zero (county, top-origin) cell (REQ-3).

    Cells with ``count == 0`` MAY be omitted; the frontend treats
    absence as zero. Origins outside the top-10 are excluded entirely
    (no ``Other`` column in the heatmap).
    """

    model_config = ConfigDict(from_attributes=True)

    apskritis_code: str
    kilmes_salis_code: str
    count: int


class StatsOriginByCounty(BaseModel):
    """Response body of ``GET /vehicles/stats/origin-by-county`` (REQ-3).

    100-cell origin x county matrix shape: ``top_origins`` has up to
    10 codes; ``counties`` has all ``APSKRITIS`` codes present in the
    snapshot (≤10).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    top_origins: list[str]
    counties: list[OriginByCountyCounty]
    items: list[OriginByCountyItem]


class BrandByOriginItem(BaseModel):
    """One row in :class:`StatsBrandByOrigin.items` (REQ-4).

    ``counts`` has a stable key set: the 5 globally top origin codes
    plus the literal key ``"Other"`` (which aggregates everything else,
    including NULL/empty ``KILMES_SALIS``). The values sum to ``total``.
    """

    model_config = ConfigDict(from_attributes=True)

    marke_code: str
    total: int
    counts: dict[str, int]


class StatsBrandByOrigin(BaseModel):
    """Response body of ``GET /vehicles/stats/brand-by-origin`` (REQ-4).

    The ≤10 items are sorted by ``total`` desc; ``top_origins`` has up
    to 5 codes (globally top across the snapshot).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    top_origins: list[str]
    items: list[BrandByOriginItem]


class AvgAgeByOriginItem(BaseModel):
    """One row in :class:`StatsAvgAgeByOrigin.items` (REQ-5).

    ``avg_age_years`` is ``AVG(vehicle_age_years)`` rounded to 1
    decimal place; rows with NULL ``vehicle_age_years`` are excluded
    from the mean (but counted in ``count``). Returns ``None`` when
    every contributing row has NULL ``vehicle_age_years``.
    """

    model_config = ConfigDict(from_attributes=True)

    kilmes_salis_code: str
    count: int
    avg_age_years: float | None


class StatsAvgAgeByOrigin(BaseModel):
    """Response body of ``GET /vehicles/stats/avg-age-by-origin`` (REQ-5).

    The ≤10 items are the top-10 origins by row count (NOT by avg-age
    — to keep the cross-chart narrative consistent), sorted by
    ``count`` desc. NULL/empty ``KILMES_SALIS`` is excluded from this
    endpoint (Unknown is meaningless for an age-by-origin chart).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[AvgAgeByOriginItem]


class BlocBreakdownItem(BaseModel):
    """One row in :class:`StatsOriginBlocBreakdown.items` (REQ-6).

    Bucket assignment: ``LTU`` → Domestic; one of the 26
    ``EU_MEMBER_ISO3`` codes → EU; NULL or empty ``KILMES_SALIS`` →
    Unknown; everything else → Non-EU.
    """

    model_config = ConfigDict(from_attributes=True)

    bloc: Literal["Domestic", "EU", "Non-EU", "Unknown"]
    count: int


class StatsOriginBlocBreakdown(BaseModel):
    """Response body of ``GET /vehicles/stats/origin-bloc-breakdown`` (REQ-6).

    ``items`` ALWAYS contains exactly 4 entries in the fixed order
    ``Domestic`` → ``EU`` → ``Non-EU`` → ``Unknown``, even when a
    bucket has zero rows. Stable shape lets the frontend donut render
    a deterministic 4-slice layout.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[BlocBreakdownItem]


# ---------------------------------------------------------------------------
# feature-fleet-overview-trends — /stats/registrations-by-month (REQ-1).
# 24-bucket trailing-window line-chart aggregate (snapshot month at the
# right edge, snapshot month - 23 at the left edge). Zero-fill applied
# to absent months in the window so the response always carries 24 entries
# in chronological ASC order.
# ---------------------------------------------------------------------------


class MonthlyRegistrationItem(BaseModel):
    """One row in :class:`StatsRegistrationsByMonth.items`
    (``feature-fleet-overview-trends`` REQ-1).

    Fields:

    * ``month`` — ``YYYY-MM`` zero-padded month label
      (e.g. ``"2026-01"``).
    * ``count`` — number of rows in the resolved snapshot whose
      ``PIRM_REG_DATA_LT`` falls inside that calendar month. Zero when
      no rows registered in that month.
    """

    model_config = ConfigDict(from_attributes=True)

    month: str
    count: int


class StatsRegistrationsByMonth(BaseModel):
    """Response body of ``GET /api/v1/vehicles/stats/registrations-by-month``
    (``feature-fleet-overview-trends`` REQ-1).

    24-bucket trailing-window aggregate of new LT-first-registrations
    over the trailing 24 months ending at the resolved snapshot's month.
    ``items`` is ALWAYS exactly 24 entries in chronological ASC order;
    missing months are zero-filled. NULL ``PIRM_REG_DATA_LT`` rows and
    out-of-window rows are excluded.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[MonthlyRegistrationItem]


# ---------------------------------------------------------------------------
# polish-brand-model — 4 new endpoint schemas (T05-T09)
# ---------------------------------------------------------------------------


class HeatmapCellItem(BaseModel):
    """One cell of the per-brand age x mileage heatmap (REQ-7a)."""

    model_config = ConfigDict(from_attributes=True)

    age_bucket: str
    mileage_bucket: str
    count: int


class StatsAgeMileageHeatmapPerBrand(BaseModel):
    """Response for ``GET /vehicles/stats/age-mileage-heatmap`` (REQ-7a).

    Items list is always 42 cells (7 age x 6 mileage buckets) in fixed
    Cartesian-product order. ``brand`` echoes the requested ``?brand=``
    pin; ``None`` for the global aggregate.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    brand: str | None = None
    items: list[HeatmapCellItem]
    applied_filters: dict[str, Any] = {}


class CountyByTopModelItem(BaseModel):
    """One cell of the county x top-model matrix (REQ-7b)."""

    model_config = ConfigDict(from_attributes=True)

    komercinis_pav: str
    marke: str
    apskritis_code: str
    count: int


class StatsCountyByTopModels(BaseModel):
    """Response for ``GET /vehicles/stats/county-by-top-models`` (REQ-7b)."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[CountyByTopModelItem]
    applied_filters: dict[str, Any] = {}


class AvgMileageByRegYearItem(BaseModel):
    """One row of trailing-30-year avg-mileage (REQ-7c)."""

    model_config = ConfigDict(from_attributes=True)

    reg_year: int
    avg_rida_km: float | None
    count_with_rida: int


class StatsAvgMileageByRegYear(BaseModel):
    """Response for ``GET /vehicles/stats/avg-mileage-by-reg-year`` (REQ-7c).

    Items list is always 30 entries asc by ``reg_year`` over the trailing
    30-year window ending at the resolved snapshot's year.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[AvgMileageByRegYearItem]
    applied_filters: dict[str, Any] = {}


class BrandFuelMixOverTimeItem(BaseModel):
    """One row of brand x fuel mix per registration year (REQ-7d)."""

    model_config = ConfigDict(from_attributes=True)

    year: int
    fuel_category: str
    share: float
    count: int


class StatsBrandFuelMixOverTime(BaseModel):
    """Response for ``GET /vehicles/stats/brand-fuel-mix-over-time`` (REQ-7d).

    Per-year stacks (sum of ``share`` across fuel categories) sum to
    1.0 +/- 1e-6 — server-computed shares.
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    brand: str | None = None
    items: list[BrandFuelMixOverTimeItem]
    applied_filters: dict[str, Any] = {}


__all__ = [
    "AgeMileageMatrixCell",
    "AgeStatItem",
    "ApskritisAggregateRow",
    "AvgAgeByOriginItem",
    "AvgMileageByAgeItem",
    "AvgMileageByRegYearItem",
    "BlocBreakdownItem",
    "BrandByOriginItem",
    "BrandFuelMixOverTimeItem",
    "BrandLookupResponse",
    "BrandLookupRow",
    "BucketCountItem",
    "CategoryStatItem",
    "Co2BinItem",
    "Co2ByCountyItem",
    "CountyByTopModelItem",
    "CountyStatItem",
    "EmissionStandardStatItem",
    "EuroByFuelItem",
    "EvAdoptionItem",
    "FilterSpec",
    "FleetAggregates",
    "FuelAggregateRow",
    "FuelDetailStatItem",
    "FuelStatItem",
    "Granularity",
    "HeatmapCellItem",
    "HighMileageSegmentItem",
    "LatestSnapshotPointer",
    "LookupRow",
    "MarkeAggregateRow",
    "ModelLookupResponse",
    "ModelLookupRow",
    "MonthlyRegistrationItem",
    "OriginByCountyCounty",
    "OriginByCountyItem",
    "OriginByYearItem",
    "OriginStatItem",
    "OwnerTypeSplit",
    "OwnerTypeStatItem",
    "PowertrainStatItem",
    "RegionAgeMileageCell",
    "RegionBrandItem",
    "RegionEvAdoptionItem",
    "RegionFuelMixItem",
    "RegionOriginMixItem",
    "RegionStatItem",
    "RegionTopModelItem",
    "RegionalCompositionItem",
    "RegionalCountItem",
    "SnapshotSummary",
    "StatsAgeMileageHeatmapPerBrand",
    "StatsAgeMileageMatrix",
    "StatsAvgAgeByOrigin",
    "StatsAvgMileageByAge",
    "StatsAvgMileageByRegYear",
    "StatsBrandByOrigin",
    "StatsBrandFuelMixOverTime",
    "StatsByAge",
    "StatsByBodyType",
    "StatsByCategory",
    "StatsByCounty",
    "StatsByEmissionStandard",
    "StatsByFirstLtRegYear",
    "StatsByFuel",
    "StatsByFuelDetail",
    "StatsByMileage",
    "StatsByOrigin",
    "StatsByOwnerType",
    "StatsByPowertrain",
    "StatsByProductionYear",
    "StatsByRegion",
    "StatsByYear",
    "StatsCo2ByCounty",
    "StatsCo2Distribution",
    "StatsCo2Total",
    "StatsCountyByTopModels",
    "StatsEuroByFuel",
    "StatsEvAdoptionByYear",
    "StatsHighMileageSegments",
    "StatsOriginBlocBreakdown",
    "StatsOriginByCounty",
    "StatsOriginByYear",
    "StatsRegionAgeMileage",
    "StatsRegionAvgAge",
    "StatsRegionBrands",
    "StatsRegionComposition",
    "StatsRegionEvAdoption",
    "StatsRegionFuelMix",
    "StatsRegionOriginMix",
    "StatsRegionTopModels",
    "StatsRegionalByRegion",
    "StatsRegionalComposition",
    "StatsRegistrationsByMonth",
    "StatsTopBrands",
    "StatsTopModels",
    "StatsTotal",
    "TopBrandItem",
    "TopModelItem",
    "UrbanRuralSplit",
    "VehicleRow",
    "VehicleSearchRow",
    "VehiclesQueryRequest",
    "VehiclesQueryResponse",
    "YearBucketItem",
]

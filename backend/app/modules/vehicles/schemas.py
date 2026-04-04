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
from typing import Literal

from pydantic import BaseModel, ConfigDict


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
    (fuel-category-derivation REQ-5).

    Per-``fuel_category`` counts for the resolved snapshot. The items
    list is ALWAYS 8 entries long in the FIXED bucket order
    ``["no_engine", "electric", "hybrid", "diesel", "petrol",
    "petrol_gas", "ice_unspecified", "unknown"]`` — zero-count buckets
    ARE INCLUDED so the client renders a stable 8-slot chart without
    padding the response on the frontend (mirrors the ``StatsByAge``
    precedent).
    """

    model_config = ConfigDict(from_attributes=True)

    snapshot_date: date
    items: list[FuelStatItem]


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


__all__ = [
    "AgeStatItem",
    "CategoryStatItem",
    "CountyStatItem",
    "FuelStatItem",
    "LatestSnapshotPointer",
    "LookupRow",
    "OwnerTypeStatItem",
    "SnapshotSummary",
    "StatsByAge",
    "StatsByCategory",
    "StatsByCounty",
    "StatsByFuel",
    "StatsByOwnerType",
    "StatsTotal",
]

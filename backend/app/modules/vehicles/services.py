"""Vehicles bounded-context service layer (T03 + T04 helpers).

This module ships the **pure-function** helpers used during CSV ingest:

- ``parse_int`` / ``parse_float`` / ``parse_date`` — forgiving CSV-string
  coercion. Per REQ-6 they NEVER raise on bad input: they return ``None``
  and emit a debug log line on the ``vehicles.parse_failure`` logger so
  data-quality drift remains auditable without crashing the ingest.
- ``compute_derived_columns`` — four derived values
  (``vehicle_age_years``, ``vehicle_age_years_source``,
  ``years_on_lt_roads``, ``imported_as_used``) computed from the snapshot
  date + the row's source dates. The ``vehicle_age_years`` semantic uses
  a three-tier fallback hierarchy per ``vehicle-age-fallback`` REQ-1
  (which partially supersedes ``data-ingestion-tp`` REQ-1's strict
  ``GAMYBOS_METAI`` semantic); see the function docstring for details.
- ``compute_fuel_category`` — two derived values (``fuel_category`` +
  ``fuel_category_source``) computed from a precedence ladder over six
  source signals per ``fuel-category-derivation`` REQ-1 / REQ-2; see the
  function docstring for details.
- ``compute_soft_identity_hash`` — REQ-13's nine-field SHA-256 raw
  digest used for cross-snapshot vehicle identity.
- ``compute_row_hash`` — REQ-3's full-69-column SHA-256 raw digest used
  for the ``(snapshot_date, row_hash)`` PK + idempotent re-ingest
  (``ON CONFLICT DO NOTHING``).

Future tasks layer DB helpers on top of this module:

- T05: ``get_or_create_lookup`` + ``stream_ingest`` +
  ``apply_collision_count_pass`` (stub).
- T06: real ``apply_collision_count_pass`` impl.
- T09-T11: ``list_snapshots`` / ``get_latest_snapshot`` /
  ``resolve_snapshot_date`` / ``list_lookup``.

CQS section markers (ADR-0004): the pure helpers below sit above the
``Queries`` / ``Commands`` markers so they remain visible regardless of
whether they're invoked from a query or command path. DB-touching code
lands below the appropriate marker in T04+.

REQ-6 contract notes:

- ``""`` (empty), the literal ``"--"`` (publisher's missing-value sentinel),
  and the literal ``"Nuasmeninta"`` (anonymization marker) are EXPECTED
  inputs — they coerce to ``None`` silently with NO log line. These three
  sentinels appear in millions of rows and logging each one would drown
  out real parse failures.
- A truly malformed value (e.g. ``"abc"`` for int, ``"foo-bar"`` for date)
  also returns ``None`` but emits a single debug log line on
  ``vehicles.parse_failure`` carrying the column name + raw value so
  operators can grep import-day logs for unexpected drift. This is the
  documented mitigation for risk #3 in ``notes.md`` — "Forgiving type
  coercion masks publisher data errors silently".
"""

from __future__ import annotations

import csv
import hashlib
import logging
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Literal, cast

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    Float,
    Integer,
    LargeBinary,
    String,
    Text,
    case,
    desc,
    func,
    select,
    text,
    update,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.pagination import Page, paginate_query
from app.modules.vehicles.models import (
    Apskritis,
    DaeStatusas,
    Degalai,
    DeguluRezimas,
    ElektrineTp,
    HibridinesTpKategorija,
    ImportLog,
    KategorijaKlase,
    PavaruDezesTipas,
    SpecKodas,
    UzbaigtumoPakopa,
    VairasDesineje,
    ValdGimDatInt,
    ValdTipas,
    VehicleSnapshot,
    _LookupBase,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping
    from pathlib import Path

    import psycopg
    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.core.pagination import TableQuery
    from app.modules.vehicles.filters import BrandModelFilters
    from app.modules.vehicles.schemas import (
        LookupRow,
        SnapshotSummary,
        StatsAvgAgeByOrigin,
        StatsBrandByOrigin,
        StatsByOrigin,
        StatsOriginBlocBreakdown,
        StatsOriginByCounty,
        StatsOriginByYear,
        VehicleSearchRow,
    )

# Sentinels the publisher uses to mean "no value" — these are EXPECTED
# and must NOT trigger parse-failure logging (would otherwise emit
# millions of debug lines per ingest run).
_EMPTY_SENTINELS: frozenset[str] = frozenset({"", "--", "Nuasmeninta"})

# Hardcoded urban classification — the 5 Lithuanian city-municipalities
# treated as "urban" for the regional dashboard's urban/rural split.
#
# Single source of truth (dashboard-regional spec § Pre-resolved decision 4
# + Constraints "Hardcoded urban classification"). The casing is byte-exact
# with the ``savivaldybe.code`` lookup column — the classifier compares
# without normalisation. A unit test asserts ``len() == 5`` AND set-equality
# against this canonical list verbatim, so any drift trips the gate; a
# future change must flow through a spec/refine cycle.
URBAN_MUNICIPALITIES: frozenset[str] = frozenset(
    {
        "Vilniaus m. sav.",
        "Kauno m. sav.",
        "Klaipėdos m. sav.",
        "Šiaulių m. sav.",
        "Panevėžio m. sav.",
    }
)

# Per ``dashboard-import-origins`` REQ-6: the 26 EU member-state ISO-3166
# alpha-3 codes used by the bloc-CASE in ``stats_origin_bloc_breakdown``
# (T08). LTU is intentionally excluded — Domestic is now derived from
# registration-date signals per ADR-0025 (``polish-data-quality`` REQ-4),
# and bare ``LTU`` passthrough routes to ``Non-EU`` per Decision 4. The
# set is spec-frozen; ``test_eu_member_iso3.py`` pins it verbatim so any
# drift trips the gate and forces a spec/refine cycle.
EU_MEMBER_ISO3: frozenset[str] = frozenset(
    {
        "AUT",
        "BEL",
        "BGR",
        "HRV",
        "CYP",
        "CZE",
        "DNK",
        "EST",
        "FIN",
        "FRA",
        "DEU",
        "GRC",
        "HUN",
        "IRL",
        "ITA",
        "LVA",
        "LUX",
        "MLT",
        "NLD",
        "POL",
        "PRT",
        "ROU",
        "SVK",
        "SVN",
        "ESP",
        "SWE",
    }
)

# Per ``dashboard-import-origins`` top-N caps. Each cap is spec-frozen and
# pinned by ``test_eu_member_iso3.py``.
#
# - ``TOP_N_ORIGIN_BAR`` (REQ-1): top-N origins shown on the bar chart;
#   rows beyond the cap roll into ``Other``; NULL/empty origin code
#   becomes the trailing ``Unknown`` bucket.
# - ``TOP_N_ORIGIN_HEATMAP`` (REQ-3): top-N origins shown on the
#   county x origin heatmap; cells outside the top-N are absent (zero).
# - ``TOP_N_ORIGIN_AREA`` (REQ-2 + REQ-4): top-N origins per the stacked
#   area-by-year chart and the brand-by-origin chart's origin axis;
#   origins outside the cap roll into ``Other`` per bucket.
# - ``TOP_N_BRAND`` (REQ-4): top-N brands shown on the brand-by-origin
#   chart's brand axis.
# - ``ORIGIN_BY_YEAR_WINDOW`` (REQ-2): width in years (inclusive) of the
#   sliding window centred on the snapshot year; the chart shows
#   ``window + 1`` year ticks.
TOP_N_ORIGIN_BAR: int = 15
TOP_N_ORIGIN_HEATMAP: int = 10
TOP_N_ORIGIN_AREA: int = 5
TOP_N_BRAND: int = 10
ORIGIN_BY_YEAR_WINDOW: int = 20

# Per REQ-6: forgiving-coercion failures emit a debug log on this logger.
# Tests assert the log line via ``caplog.set_level(DEBUG, logger=...)``.
_PARSE_FAILURE_LOGGER = logging.getLogger("vehicles.parse_failure")


def _is_empty_sentinel(raw: str) -> bool:
    """True iff ``raw`` is one of the publisher's "no value" markers.

    The check is whitespace-tolerant: ``"  --  "`` is treated as the
    missing-value sentinel just like ``"--"``. Whitespace-padded VALID
    values (e.g. ``"  2024-11-18  "``) are handled by the typed parsers
    after they call ``raw.strip()``.
    """

    return raw.strip() in _EMPTY_SENTINELS


# --- Queries ---


def parse_int(raw: str, *, column: str) -> int | None:
    """Coerce a CSV string into an ``int``; return ``None`` on failure (REQ-6).

    Empty / ``"--"`` / ``"Nuasmeninta"`` inputs return ``None`` silently
    (expected sentinels — no log). Any other un-parseable input ALSO
    returns ``None`` but emits a debug log on ``vehicles.parse_failure``
    with the column name + raw value so silent data drift remains
    auditable. NEVER raises.

    The function does NOT range-check: e.g. ``"18000130"`` (the 18 M-kg
    ``MAKS_MASE`` outlier) parses cleanly. Range-checking is a downstream
    concern and would mask real high-precision values.

    A float-shaped string (e.g. ``"12.5"``) is NOT a valid int and is
    treated as a parse failure (logged + ``None``).
    """

    if _is_empty_sentinel(raw):
        return None
    try:
        return int(raw.strip())
    except (ValueError, TypeError):
        _PARSE_FAILURE_LOGGER.debug(
            "parse_int failure: column=%s raw=%r",
            column,
            raw,
        )
        return None


def parse_float(raw: str, *, column: str) -> float | None:
    """Coerce a CSV string into a ``float``; return ``None`` on failure (REQ-6).

    Same sentinel + logging contract as :func:`parse_int`. Accepts integer
    literals (``"1234"`` → ``1234.0``) since Python's ``float()`` does.
    NEVER raises.
    """

    if _is_empty_sentinel(raw):
        return None
    try:
        return float(raw.strip())
    except (ValueError, TypeError):
        _PARSE_FAILURE_LOGGER.debug(
            "parse_float failure: column=%s raw=%r",
            column,
            raw,
        )
        return None


def parse_date(raw: str, *, column: str) -> date | None:
    """Coerce a CSV string into a ``date`` (ISO-8601); return ``None`` on failure.

    Same sentinel + logging contract as :func:`parse_int`. The publisher's
    canonical date format is ISO-8601 ``YYYY-MM-DD``; alternative formats
    (``"11/18/2024"``, ``"2024"``, ``"2024-13-99"`` etc.) are treated as
    parse failures and emit a debug log line. NEVER raises.
    """

    if _is_empty_sentinel(raw):
        return None
    try:
        # ``date.fromisoformat`` rejects invalid month/day combinations
        # (e.g. ``"2024-13-99"``) which is exactly the validation we want.
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        _PARSE_FAILURE_LOGGER.debug(
            "parse_date failure: column=%s raw=%r",
            column,
            raw,
        )
        return None


def compute_derived_columns(
    *,
    snapshot_date: date,
    production_year: int | None,
    first_registration: date | None,
    first_lt_registration: date | None,
) -> tuple[int | None, str | None, int | None, bool | None]:
    """Compute the four derived columns from the row's source values.

    Returns ``(vehicle_age_years, vehicle_age_years_source,
    years_on_lt_roads, imported_as_used)`` where each element is ``None``
    when the inputs needed to compute it are absent.

    .. note::
        This helper's signature was widened from a 3-tuple to a 4-tuple by
        the ``vehicle-age-fallback`` spec (REQ-1). That spec **partially
        supersedes** the ``compute_derived_columns`` portion of
        ``data-ingestion-tp`` REQ-1 / REQ-3 / REQ-13: the ``vehicle_age_years``
        semantic now uses a three-tier fallback, and the new
        ``vehicle_age_years_source`` element records which tier fired.
        ``years_on_lt_roads`` and ``imported_as_used`` keep their original
        ``data-ingestion-tp`` semantics verbatim.

    Semantics:

    - ``vehicle_age_years`` uses the three-tier fallback hierarchy
      (vehicle-age-fallback REQ-1):

      1. ``snapshot_date.year - production_year``
         (source: ``'gamybos_metai'``); else
      2. ``snapshot_date.year - first_registration.year``
         (source: ``'pirm_reg_data'``); else
      3. ``snapshot_date.year - first_lt_registration.year``
         (source: ``'pirm_reg_data_lt'``); else
      4. ``None`` (source also ``None``).

      The if/elif tier order MUST stay byte-identical to the migration's
      backfill ``CASE WHEN`` SQL in
      ``vehicle-age-fallback`` T03 — that equivalence is load-bearing
      (drift would silently produce different ages for backfilled rows
      vs. freshly-ingested rows).

    - ``vehicle_age_years_source`` is one of the closed-set strings
      ``{'gamybos_metai', 'pirm_reg_data', 'pirm_reg_data_lt'}`` or
      ``None``. The whitelist is enforced by this Python implementation;
      the database column is plain ``Text`` (no Postgres ENUM, see
      ``vehicle-age-fallback`` REQ-2).

    - ``years_on_lt_roads`` = integer years between
      ``first_lt_registration`` and ``snapshot_date`` (computed via
      day-difference // 365 for stability — leap-year arithmetic is
      noise at integer-year resolution); else ``None``.

    - ``imported_as_used`` = ``first_registration < first_lt_registration``
      (strict less-than). Both dates must be present; else ``None``. The
      strict less-than means a same-day import (``PIRM_REG_DATA ==
      PIRM_REG_DATA_LT``) is NOT classified as "imported as used".

    Pure function — no DB, no I/O, no logging. Safe to invoke per row in
    the streaming hot loop.
    """

    # Three-tier fallback for vehicle_age_years + companion source label.
    # Tier order MUST mirror the migration's CASE WHEN ladder line-by-line.
    vehicle_age_years: int | None
    vehicle_age_years_source: str | None
    if production_year is not None:
        vehicle_age_years = snapshot_date.year - production_year
        vehicle_age_years_source = "gamybos_metai"
    elif first_registration is not None:
        vehicle_age_years = snapshot_date.year - first_registration.year
        vehicle_age_years_source = "pirm_reg_data"
    elif first_lt_registration is not None:
        vehicle_age_years = snapshot_date.year - first_lt_registration.year
        vehicle_age_years_source = "pirm_reg_data_lt"
    else:
        vehicle_age_years = None
        vehicle_age_years_source = None

    if first_lt_registration is not None:
        # Floor-divide the day-difference by 365 so a vehicle registered
        # exactly one calendar year ago reports 1 year on LT roads.
        delta_days = (snapshot_date - first_lt_registration).days
        years_on_lt_roads: int | None = delta_days // 365
    else:
        years_on_lt_roads = None

    if first_registration is not None and first_lt_registration is not None:
        imported_as_used: bool | None = first_registration < first_lt_registration
    else:
        imported_as_used = None

    return (
        vehicle_age_years,
        vehicle_age_years_source,
        years_on_lt_roads,
        imported_as_used,
    )


# --- fuel-category-derivation REQ-1: compute_fuel_category --------------------
#
# Closed-set Literal aliases — mypy enforces the whitelist at the type
# layer (REQ-2 acceptance: "value whitelist via a Pydantic Literal type
# at the API layer"). The canonical 8-bucket / 6-source closed sets are
# duplicated in:
#   - the SQL CASE-WHEN ladder in T03's migration (load-bearing mirror
#     of the if/elif precedence below — drift would silently produce
#     different categories for backfilled rows vs. freshly-ingested
#     rows; T03's byte-equivalence test enforces parity);
#   - the frontend ``FuelStatItem`` interface in
#     ``frontend/src/lib/dashboard.ts`` (T06).
FuelCategory = Literal[
    "no_engine",
    "electric",
    "hybrid",
    "diesel",
    "petrol",
    "petrol_gas",
    "ice_unspecified",
    "unknown",
]
FuelCategorySource = Literal[
    "kategorija_klase",
    "elektrine_tp",
    "galia_elektr",
    "hibridines_tp_kategorija",
    "degalai",
    "darbinis_turis",
]


# Canonical English-prose description per bucket — surfaced by T06's
# ``/api/v1/vehicles/stats/by-fuel`` endpoint as
# ``fuel_category_description_en`` so the frontend can render a
# human-readable axis label without hard-coding strings. Frozen
# wording — T06's tests reference these strings verbatim.
_FUEL_CATEGORY_DESCRIPTIONS: dict[FuelCategory, str] = {
    "no_engine": "No engine (trailer)",
    "electric": "Pure electric",
    "hybrid": "Hybrid",
    "diesel": "Diesel",
    "petrol": "Petrol",
    "petrol_gas": "Petrol / gas",
    "ice_unspecified": "ICE — fuel unspecified",
    "unknown": "Unknown",
}


# Trailer codes per ``KATEGORIJA_KLASE`` (rows 15 of findings.md). Frozen
# — adding a new trailer code (e.g. ``O5``) is an EU regulator decision
# upstream of this codebase.
_TRAILER_CATEGORIJA_KLASE_CODES: frozenset[str] = frozenset({"O1", "O2", "O3", "O4"})

# ``DEGALAI`` substrings that flag a gas-fuelled (LPG / CNG) variant.
# Substring match (not exact equality) because the publisher emits
# composite labels like ``"Benzinas / Dujos"`` and ``"Benzinas /
# Suskystintos_dujos"`` for bi-fuel vehicles. Order does not matter at
# the Python layer — any one substring match triggers the bucket. The
# SQL mirror in T03 uses ``LIKE '%Dujos%' OR LIKE '%Suskystintos_dujos%'
# OR LIKE '%Gamtinės_dujos%'``.
_PETROL_GAS_DEGALAI_SUBSTRINGS: tuple[str, ...] = (
    "Dujos",
    "Suskystintos_dujos",
    "Gamtinės_dujos",
)


def compute_fuel_category(
    *,
    kategorija_klase_code: str | None,
    elektrine_tp_code: str | None,
    hibridines_tp_kategorija_code: str | None,
    degalai_code: str | None,
    darbinis_turis: int | None,
    galia_elektr: float | None,
) -> tuple[FuelCategory, FuelCategorySource | None]:
    """Compute ``(fuel_category, fuel_category_source)`` per the locked
    8-bucket precedence ladder (fuel-category-derivation REQ-1).

    Categories (closed set):
        ``'no_engine'`` | ``'electric'`` | ``'hybrid'`` | ``'diesel'`` |
        ``'petrol'`` | ``'petrol_gas'`` | ``'ice_unspecified'`` |
        ``'unknown'``.

    Sources (closed set):
        ``'kategorija_klase'`` | ``'elektrine_tp'`` | ``'galia_elektr'``
        | ``'hibridines_tp_kategorija'`` | ``'degalai'`` |
        ``'darbinis_turis'`` | ``None`` (only for the ``'unknown'``
        bucket).

    Precedence (top-to-bottom, **first match wins**):

    1. ``kategorija_klase_code in {'O1','O2','O3','O4'}`` → ``'no_engine'``
       — trailers; checked FIRST so a trailer with stray
       ``ELEKTRINE_TP`` / displacement still classifies as ``'no_engine'``.
    2. ``elektrine_tp_code == 'Y'`` → ``'electric'`` (source
       ``'elektrine_tp'``) — confirmed pure-EV.
    3. ``galia_elektr is not None and galia_elektr > 0`` AND
       (``darbinis_turis`` is ``None`` OR ``darbinis_turis == 0``) →
       ``'electric'`` (source ``'galia_elektr'``) — has electric motor
       power AND no combustion engine.
    4. ``hibridines_tp_kategorija_code is not None`` → ``'hybrid'``
       (source ``'hibridines_tp_kategorija'``) — confirmed hybrid (any
       non-null hybrid category).
    5. ``degalai_code == 'Dyzelinas'`` → ``'diesel'``.
    6. ``degalai_code == 'Benzinas'`` → ``'petrol'``.
    7. ``degalai_code`` is a string AND contains one of
       ``{'Dujos', 'Suskystintos_dujos', 'Gamtinės_dujos'}`` →
       ``'petrol_gas'``.
    8. ``darbinis_turis is not None and darbinis_turis > 0`` →
       ``'ice_unspecified'`` — combustion engine present but
       ``DEGALAI`` not labeled.
    9. else → ``'unknown'`` with source ``None``.

    The if/elif ladder is **load-bearing**: it MUST stay byte-equivalent
    to the SQL ``CASE WHEN`` ladder in T03's migration
    (``UP_BACKFILL_SQL`` constant in
    ``backend/alembic/versions/<rev>_fuel_category_derivation.py``).
    Drift would silently produce different categories for backfilled
    rows vs. freshly-ingested rows — T03's
    ``test_fuel_category_migration.py`` enforces the parity.

    Pure function — no DB, no I/O, no logging. Safe to invoke per row in
    the streaming hot loop.
    """

    # Tier 1: no_engine (trailers). Checked FIRST — a trailer with
    # stray ELEKTRINE_TP / displacement / DEGALAI still classifies here.
    if (
        kategorija_klase_code is not None
        and kategorija_klase_code in _TRAILER_CATEGORIJA_KLASE_CODES
    ):
        return "no_engine", "kategorija_klase"

    # Tier 2: electric via ELEKTRINE_TP=Y flag (confirmed pure-EV).
    if elektrine_tp_code == "Y":
        return "electric", "elektrine_tp"

    # Tier 3: electric via GALIA_ELEKTR > 0 AND no combustion engine.
    # ``darbinis_turis in (None, 0)`` is the explicit guard — a vehicle
    # with both electric motor power AND non-zero displacement is a
    # hybrid (or an ICE with auxiliary motor) and should fall through.
    if (
        galia_elektr is not None
        and galia_elektr > 0
        and (darbinis_turis is None or darbinis_turis == 0)
    ):
        return "electric", "galia_elektr"

    # Tier 4: hybrid (any non-null HIBRIDINES_TP_KATEGORIJA value).
    if hibridines_tp_kategorija_code is not None:
        return "hybrid", "hibridines_tp_kategorija"

    # Tier 5-7: DEGALAI label parses (clean strings).
    if degalai_code == "Dyzelinas":
        return "diesel", "degalai"
    if degalai_code == "Benzinas":
        return "petrol", "degalai"
    if isinstance(degalai_code, str) and any(
        substring in degalai_code for substring in _PETROL_GAS_DEGALAI_SUBSTRINGS
    ):
        return "petrol_gas", "degalai"

    # Tier 8: ice_unspecified — combustion engine present (positive
    # displacement) but no clean DEGALAI label.
    if darbinis_turis is not None and darbinis_turis > 0:
        return "ice_unspecified", "darbinis_turis"

    # Tier 9: unknown — no signal in any of the six fields.
    return "unknown", None


# --- REQ-13 / REQ-3: hash composition (load-bearing) ---
#
# Both ``compute_soft_identity_hash`` and ``compute_row_hash`` use the
# same null-handling + separator scheme so the implementation logic
# lives in a single private helper. Drift between the two would silently
# break cross-snapshot tracking — keep the behaviour unified.

# REQ-13 nine-field soft-identity composition. The order is **load-bearing**:
# every cross-snapshot query and the ``delta-tracker`` follow-up spec depend
# on stable hashes across snapshots, which requires a fixed canonical order
# that does NOT inherit from the input dict's iteration order.
_SOFT_IDENTITY_FIELDS: tuple[str, ...] = (
    "MARKE",
    "KOMERCINIS_PAV",
    "TIPAS",
    "VARIANTAS",
    "VERSIJA",
    "GAMYBOS_METAI",
    "PIRM_REG_DATA",
    "KILMES_SALIS",
    "ES_TIPO_PATVIRTINIMO_NR",
)

# REQ-3 full-row composition: all 69 source columns in the order they appear
# in ``docs/findings.md`` (which matches the publisher's CSV header). The
# order is **load-bearing** — re-runs of the same CSV must produce the same
# ``row_hash`` so the ``ON CONFLICT (snapshot_date, row_hash) DO NOTHING``
# idempotency contract from REQ-4 holds.
#
# vehicle-age-fallback REQ-4: derived columns (``vehicle_age_years``,
# ``vehicle_age_years_source``, ``years_on_lt_roads``, ``imported_as_used``)
# are intentionally NOT part of ``_ROW_HASH_FIELDS``. The hash composes
# only the 69 publisher source columns; adding the source column to the
# row dict in ``_build_row_dict`` does not change the hash, so re-ingesting
# a snapshot that previously landed via ``data-ingestion-tp`` (3 derived
# columns) is still a clean no-op via ON CONFLICT DO NOTHING.
#
# fuel-category-derivation REQ-4: same contract for ``fuel_category`` +
# ``fuel_category_source``. These two derived columns (added by T02 of
# this spec) are also NOT part of ``_ROW_HASH_FIELDS`` — the hash still
# composes only the 69 publisher source columns. Re-ingesting a snapshot
# that previously landed via ``vehicle-age-fallback`` (4 derived columns)
# is still a clean no-op via ON CONFLICT DO NOTHING after the schema
# widens to 6 derived columns.
_ROW_HASH_FIELDS: tuple[str, ...] = (
    "MARKE",
    "KOMERCINIS_PAV",
    "GAMINTOJO_PAV",
    "GAMINTOJO_PAV_BAZ",
    "TIPAS",
    "VARIANTAS",
    "VERSIJA",
    "ES_TIPO_PATVIRTINIMO_NR",
    "NAC_TIPO_PATVIRTINIMO_NR",
    "INDIVIDUAL_PATVIRTINIMO_NR",
    "INTERPOLIACIJA",
    "UZBAIGTUMO_PAKOPA",
    "VAIRAS_DESINEJE",
    "KATEGORIJA_PILNAI",
    "KATEGORIJA_KLASE",
    "KEB_KODAS",
    "KEB_PAVADINIMAS",
    "SPEC_KODAS",
    "SPEC_PAVADINIMAS",
    "KEB_KODAS_ES",
    "NUOSAVA_MASE",
    "NUOSAVA_MASE_BAZ",
    "MAKS_MASE",
    "MAKS_MASE_F2",
    "MAKS_MASE_F5",
    "BANDOMOJI_MASE",
    "DARBINIS_TURIS",
    "GALIA",
    "SUKIU_SK",
    "GALIA_ELEKTR",
    "DEGALAI",
    "DEGALU_REZIMAS",
    "ELEKTRINE_TP",
    "HIBRIDINES_TP_KATEGORIJA",
    "PAVARU_DEZES_TIPAS",
    "CO2_KIEKIS",
    "CO2_KIEKIS_WLTP",
    "EKO_NAUJOVES_KODAS",
    "CO2_SUMAZEJIMAS_NEDC",
    "CO2_SUMAZEJIMAS_WLTP",
    "ELEKTR_ENERG_SANAUD_NEDC",
    "ELEKTR_ENERG_SANAUD_WLTP_E",
    "ELEKTR_ENERG_SANAUD_WLTP_H",
    "ELEKTRINE_RIDA_NEDC",
    "ELEKTRINE_RIDA_WLTP_E",
    "ELEKTRINE_RIDA_WLTP_H",
    "TERSALU_LYGIS",
    "TERSALU_NORM_AKTO_NR",
    "RATU_BAZE",
    "TV_PLOTIS1",
    "TV_PLOTIS2",
    "SPALVA",
    "GALIOS_MASES_SANT",
    "MAKS_GREITIS",
    "SEDIMU_VIETU_SK",
    "STOVIMU_VIETU_SK",
    "GAMYBOS_METAI",
    "MODELIO_METAI",
    "RIDA",
    "PIRM_REG_DATA",
    "PIRM_REG_DATA_LT",
    "GALIOJIMO_LAIK",
    "PASKUTINES_REG_DATA",
    "DAE_STATUSAS",
    "KILMES_SALIS",
    "VALD_TIPAS",
    "VALD_GIM_DAT_INT",
    "SAVIVALDYBE",
    "APSKRITIS",
)

# REQ-13: ``\x01`` byte represents NULL/missing values to disambiguate
# from an actual empty string in the source. ``\x00`` byte separates
# adjacent fields. Keep these as bytes literals so the hash composition
# is byte-exact and obvious to a reviewer.
_NULL_SENTINEL: bytes = b"\x01"
_FIELD_SEPARATOR: bytes = b"\x00"


def _render_field(value: Any) -> bytes:
    """Render a single field value into its canonical byte representation.

    Per REQ-13:

    * ``None`` → the ``\\x01`` NULL sentinel byte.
    * ``date`` → the ISO-8601 ``YYYY-MM-DD`` UTF-8 bytes.
    * ``int`` / ``float`` (and any other non-string scalar) → ``str(value)``
      UTF-8 bytes (decimal-string rendering for ``GAMYBOS_METAI``, but
      this function is general).
    * ``str`` → the UTF-8 bytes of the string AS-IS. Empty string stays
      empty (zero bytes) — distinguishable from ``None`` because
      ``None`` produces the ``\\x01`` sentinel byte instead.

    Pure function — no logging, no I/O. Safe to invoke per row in the
    streaming hot loop.
    """

    if value is None:
        return _NULL_SENTINEL
    if isinstance(value, date):
        # ``date.isoformat()`` returns ``YYYY-MM-DD`` per REQ-13. This
        # branch fires for both ``datetime.date`` and ``datetime.datetime``
        # (datetime is a subclass of date) — for our ingest path only
        # ``date`` is expected, but the broader check is harmless.
        return value.isoformat().encode("utf-8")
    if isinstance(value, str):
        # NOTE: empty strings produce zero bytes, which combined with
        # the ``\x00`` separator means an empty field is still
        # distinguishable from the next field — and from a NULL field
        # (which produces the ``\x01`` sentinel). This is the load-bearing
        # invariant from REQ-13.
        return value.encode("utf-8")
    # Fallback: stringify any other scalar (int, float, bool, etc.).
    # This is what REQ-13 calls for on ``GAMYBOS_METAI`` — the int 2018
    # renders as the decimal string ``"2018"``.
    return str(value).encode("utf-8")


def _compose_hash_payload(
    row: Mapping[str, Any],
    fields: tuple[str, ...],
) -> bytes:
    """Build the canonical byte payload for a hash over ``fields``.

    Iterates ``fields`` in their declared (load-bearing) order — NOT the
    ``row`` dict's iteration order. Missing keys are treated identically
    to explicit ``None`` (both render as the ``\\x01`` sentinel).

    Fields are joined with ``\\x00`` separators so that, e.g., the
    payload ``[A, "", C]`` is distinguishable from ``[A, C]`` — even
    when one of the fields is empty, the separator preserves the
    structural position.
    """

    parts: list[bytes] = [_render_field(row.get(name)) for name in fields]
    return _FIELD_SEPARATOR.join(parts)


def compute_soft_identity_hash(row: Mapping[str, Any]) -> bytes:
    """Compute the REQ-13 soft-identity SHA-256 over the 9 immutable fields.

    Returns 32 raw bytes (NOT hex). The composition is:

    1. ``MARKE``
    2. ``KOMERCINIS_PAV``
    3. ``TIPAS``
    4. ``VARIANTAS``
    5. ``VERSIJA``
    6. ``GAMYBOS_METAI`` (decimal-string rendering of int / passthrough str)
    7. ``PIRM_REG_DATA`` (ISO-8601 ``YYYY-MM-DD`` rendering of date /
       passthrough str)
    8. ``KILMES_SALIS``
    9. ``ES_TIPO_PATVIRTINIMO_NR``

    Joined by single ``\\x00`` separators with ``\\x01`` for NULL/missing
    values (so empty-string and NULL are byte-distinguishable). Field
    order is FIXED in code — does NOT depend on the input mapping's
    iteration order.

    ``is_anonymized`` is NOT computed here. It's a one-liner derived at
    insert time: ``MARKE == "Nuasmeninta"``. Keeping it out of this
    helper keeps the function purely about the SHA-256 composition;
    insertion logic owns the boolean derivation.

    Documented collision property: rows where MARKE is the literal
    ``"Nuasmeninta"`` (and other identification fields collapse to the
    same anonymization marker) WILL share a hash — this is by design.
    Consumers that need precise per-vehicle tracking filter on
    ``is_anonymized = false`` AND ``soft_identity_collision_count = 1``.

    Pure function — no DB, no I/O, no logging.
    """

    payload = _compose_hash_payload(row, _SOFT_IDENTITY_FIELDS)
    return hashlib.sha256(payload).digest()


def compute_row_hash(row: Mapping[str, Any]) -> bytes:
    """Compute the REQ-3 full-row SHA-256 over all 69 source columns.

    Returns 32 raw bytes (NOT hex). Iterates the 69 columns in the order
    declared in ``docs/findings.md`` (which matches the publisher's CSV
    header order — read from the ``_ROW_HASH_FIELDS`` constant).

    Same null-handling + separator scheme as
    :func:`compute_soft_identity_hash`: ``\\x00`` between fields,
    ``\\x01`` for NULL/missing. Empty-string is byte-distinguishable
    from NULL.

    ``snapshot_date`` is NOT part of this hash — it's a separate PK
    column. A vehicle that appears unchanged in two snapshots will
    produce the same ``row_hash`` in both; the rows are differentiated
    by ``snapshot_date``. This is how the ``ON CONFLICT (snapshot_date,
    row_hash) DO NOTHING`` idempotency contract from REQ-4 works.

    Pure function — no DB, no I/O, no logging.
    """

    payload = _compose_hash_payload(row, _ROW_HASH_FIELDS)
    return hashlib.sha256(payload).digest()


# --- Commands ---
#
# T05 ships the streaming-ingest pipeline and its supporting DB helpers.
# The shape mirrors the auth/cli.py + settings/services.py patterns:
# pure helpers above, DB-touching async ops below the marker. The
# ``stream_ingest`` orchestrator is the only function that opens a
# transaction; the per-row helpers operate inside the caller's session.


# Logger for the ingest hot path. Operators tail this in production via
# Logfire to watch progress (start / batch flushes / final counts).
_INGEST_LOGGER = logging.getLogger("vehicles.ingest")

# Dedicated logger for the new ``stream_ingest`` perf-pipeline progress
# markers (REQ-PROGRESS / T10). Kept separate from ``_INGEST_LOGGER`` so
# operators can filter for human-readable phase markers without matching
# the noisier batch / per-row diagnostics on the legacy logger. Format
# locked to ``[snapshot YYYY-MM-DD] phase=<name> rows=N`` (single line,
# no ANSI) per spec § REQ-PROGRESS.
_PERF_LOGGER = logging.getLogger("vehicles.ingest_perf")


# --- Lookup-table mapping ----------------------------------------------------
#
# REQ-3: the 13 lookup-grade columns each have a CSV column name and a
# corresponding ORM model. The mapping below pins the source-CSV column
# name (UPPER_SNAKE_CASE per the publisher) to the ORM class. The
# ingest hot loop iterates this tuple per row to build the lookup-FK
# values; missing/empty source values leave the FK NULL.
LOOKUP_FIELD_MAP: tuple[tuple[str, type[Any], str], ...] = (
    ("APSKRITIS", Apskritis, "apskritis_id"),
    ("DEGALAI", Degalai, "degalai_id"),
    ("DEGALU_REZIMAS", DeguluRezimas, "degalu_rezimas_id"),
    ("KATEGORIJA_KLASE", KategorijaKlase, "kategorija_klase_id"),
    ("VAIRAS_DESINEJE", VairasDesineje, "vairas_desineje_id"),
    ("DAE_STATUSAS", DaeStatusas, "dae_statusas_id"),
    ("VALD_TIPAS", ValdTipas, "vald_tipas_id"),
    ("PAVARU_DEZES_TIPAS", PavaruDezesTipas, "pavaru_dezes_tipas_id"),
    ("UZBAIGTUMO_PAKOPA", UzbaigtumoPakopa, "uzbaigtumo_pakopa_id"),
    ("HIBRIDINES_TP_KATEGORIJA", HibridinesTpKategorija, "hibridines_tp_kategorija_id"),
    ("ELEKTRINE_TP", ElektrineTp, "elektrine_tp_id"),
    ("SPEC_KODAS", SpecKodas, "spec_kodas_id"),
    ("VALD_GIM_DAT_INT", ValdGimDatInt, "vald_gim_dat_int_id"),
)


# Source-column → typed coercion + ORM-column name mapping. The 24
# BigInteger / 6 Float / 4 Date buckets come from
# ``docs/data-analysis/tp-parko-report.md``. Strings (the 22 high-card
# columns) pass through verbatim with empty-string normalised to None.
_INT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("NUOSAVA_MASE", "nuosava_mase"),
    ("NUOSAVA_MASE_BAZ", "nuosava_mase_baz"),
    ("MAKS_MASE", "maks_mase"),
    ("MAKS_MASE_F2", "maks_mase_f2"),
    ("MAKS_MASE_F5", "maks_mase_f5"),
    ("BANDOMOJI_MASE", "bandomoji_mase"),
    ("DARBINIS_TURIS", "darbinis_turis"),
    ("GALIA", "galia"),
    ("SUKIU_SK", "sukiu_sk"),
    ("CO2_KIEKIS", "co2_kiekis"),
    ("CO2_KIEKIS_WLTP", "co2_kiekis_wltp"),
    ("ELEKTR_ENERG_SANAUD_NEDC", "elektr_energ_sanaud_nedc"),
    ("ELEKTR_ENERG_SANAUD_WLTP_H", "elektr_energ_sanaud_wltp_h"),
    ("ELEKTRINE_RIDA_NEDC", "elektrine_rida_nedc"),
    ("ELEKTRINE_RIDA_WLTP_H", "elektrine_rida_wltp_h"),
    ("RATU_BAZE", "ratu_baze"),
    ("TV_PLOTIS1", "tv_plotis1"),
    ("TV_PLOTIS2", "tv_plotis2"),
    ("MAKS_GREITIS", "maks_greitis"),
    ("SEDIMU_VIETU_SK", "sedimu_vietu_sk"),
    ("STOVIMU_VIETU_SK", "stovimu_vietu_sk"),
    ("GAMYBOS_METAI", "gamybos_metai"),
    ("MODELIO_METAI", "modelio_metai"),
    ("RIDA", "rida"),
)

_FLOAT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("GALIA_ELEKTR", "galia_elektr"),
    ("CO2_SUMAZEJIMAS_NEDC", "co2_sumazejimas_nedc"),
    ("CO2_SUMAZEJIMAS_WLTP", "co2_sumazejimas_wltp"),
    ("ELEKTR_ENERG_SANAUD_WLTP_E", "elektr_energ_sanaud_wltp_e"),
    ("ELEKTRINE_RIDA_WLTP_E", "elektrine_rida_wltp_e"),
    ("GALIOS_MASES_SANT", "galios_mases_sant"),
)

_DATE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("PIRM_REG_DATA", "pirm_reg_data"),
    ("PIRM_REG_DATA_LT", "pirm_reg_data_lt"),
    ("GALIOJIMO_LAIK", "galiojimo_laik"),
    ("PASKUTINES_REG_DATA", "paskutines_reg_data"),
)

# 22 high-cardinality string columns — pass through verbatim, with empty
# strings normalised to NULL via ``_str_or_none`` (so the DB doesn't
# carry zero-byte placeholders for genuinely missing values).
_STRING_COLUMNS: tuple[tuple[str, str], ...] = (
    ("MARKE", "marke"),
    ("KOMERCINIS_PAV", "komercinis_pav"),
    ("GAMINTOJO_PAV", "gamintojo_pav"),
    ("GAMINTOJO_PAV_BAZ", "gamintojo_pav_baz"),
    ("TIPAS", "tipas"),
    ("VARIANTAS", "variantas"),
    ("VERSIJA", "versija"),
    ("ES_TIPO_PATVIRTINIMO_NR", "es_tipo_patvirtinimo_nr"),
    ("NAC_TIPO_PATVIRTINIMO_NR", "nac_tipo_patvirtinimo_nr"),
    ("INDIVIDUAL_PATVIRTINIMO_NR", "individual_patvirtinimo_nr"),
    ("INTERPOLIACIJA", "interpoliacija"),
    ("KATEGORIJA_PILNAI", "kategorija_pilnai"),
    ("KEB_KODAS", "keb_kodas"),
    ("KEB_PAVADINIMAS", "keb_pavadinimas"),
    ("SPEC_PAVADINIMAS", "spec_pavadinimas"),
    ("KEB_KODAS_ES", "keb_kodas_es"),
    ("EKO_NAUJOVES_KODAS", "eko_naujoves_kodas"),
    ("TERSALU_LYGIS", "tersalu_lygis"),
    ("TERSALU_NORM_AKTO_NR", "tersalu_norm_akto_nr"),
    ("SPALVA", "spalva"),
    ("KILMES_SALIS", "kilmes_salis"),
    ("SAVIVALDYBE", "savivaldybe"),
)


# ---------------------------------------------------------------------------
# Cross-dashboard authoritative helpers (fleet-overview-emissions-widgets T01).
#
# Both helpers below are the **canonical Python implementation** of two
# rules that ALSO live as SQL ``CASE WHEN`` expressions in
# ``app.modules.vehicles.stats``: ``stats_by_powertrain`` (T02) +
# ``stats_by_emission_standard`` (T03). The Python copies are imported
# directly by ``dashboard-fuel-emissions`` (DB-4), so any drift here
# silently breaks a downstream consumer. See spec § "Authoritative
# across the dashboard family" + design.md § "Authoritative endpoint +
# helper (cross-dashboard contract)".
#
# Stability rule: the powertrain enum (``BEV``, ``Hybrid``, ``ICE``,
# ``Unknown``), the 8-bucket emission-standard scheme, the byte-exact
# display labels, and the precedence / branch order are **frozen**
# cross-dashboard contracts. Any change requires a coordinated
# ``/refine`` of every consuming spec.
# ---------------------------------------------------------------------------

# Compiled once at import time — case-insensitive ``^EURO\s*N`` for each
# digit 1..6. The Euro 6 anchor is deliberately NOT ``\b``-terminated so
# sub-classes (``EURO6 AP``, ``EURO 6 AG``, ``EURO6AJ``, …) all collapse
# into the single ``Euro 6`` bucket per spec REQ-2.
#
# ``EmissionStandardLabel`` is the byte-exact closed-set return type of
# :func:`bucket_emission_standard` — pinned as a ``Literal`` so mypy
# enforces the cross-dashboard contract (no surprise labels can leak in
# even if the pattern table grows).
EmissionStandardLabel = Literal[
    "Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5", "Euro 6", "Other", "Unknown"
]
_EURO_BUCKET_PATTERNS: tuple[tuple[re.Pattern[str], EmissionStandardLabel], ...] = (
    (re.compile(r"^\s*EURO\s*1\b", re.IGNORECASE), "Euro 1"),
    (re.compile(r"^\s*EURO\s*2\b", re.IGNORECASE), "Euro 2"),
    (re.compile(r"^\s*EURO\s*3\b", re.IGNORECASE), "Euro 3"),
    (re.compile(r"^\s*EURO\s*4\b", re.IGNORECASE), "Euro 4"),
    (re.compile(r"^\s*EURO\s*5\b", re.IGNORECASE), "Euro 5"),
    # No \b after the 6 — collapses sub-classes (``EURO6 AP`` etc.) into Euro 6.
    (re.compile(r"^\s*EURO\s*6", re.IGNORECASE), "Euro 6"),
)

# Sentinel raw values that mean "publisher gave us no value at all" —
# mapped to the ``Unknown`` bucket. ``--`` is the publisher's missing-
# value marker. Whitespace-only strings collapse here too via the
# pre-strip in :func:`bucket_emission_standard`.
_EMISSION_STANDARD_NULL_SENTINELS: frozenset[str] = frozenset({"", "--"})


def derive_powertrain(
    row: Mapping[str, Any],
) -> Literal["BEV", "Hybrid", "ICE", "Unknown"]:
    """Return the byte-exact powertrain bucket for a single row.

    **Canonical implementation** for the ``BEV → Hybrid → ICE → Unknown``
    precedence over the publisher's ``ELEKTRINE_TP`` /
    ``HIBRIDINES_TP_KATEGORIJA`` / ``DEGALAI`` columns. Imported by
    ``dashboard-fuel-emissions`` (DB-4) — any change to the precedence
    or to the four byte-exact label strings is a cross-dashboard
    contract break.

    Precedence (mirrors regulator usage — a vehicle with
    ``ELEKTRINE_TP=Y`` has zero ICE emissions regardless of any hybrid
    annotation):

    1. ``ELEKTRINE_TP == 'Y'`` → ``"BEV"``
    2. else if ``HIBRIDINES_TP_KATEGORIJA`` is non-empty (after strip)
       → ``"Hybrid"``
    3. else if ``DEGALAI`` is set to a real fuel
       (non-empty + not the ``--`` sentinel after strip) → ``"ICE"``
    4. else → ``"Unknown"``

    Pure function — no DB, no I/O, no logging. ``row`` is a
    ``Mapping[str, Any]`` keyed by the publisher's column names (same
    shape :func:`compute_derived_columns` callers use). Missing keys
    default to empty / falsy.

    The SQL mirror (``stats_by_powertrain`` in ``stats.py``, T02)
    encodes the same precedence with a ``CASE WHEN`` over the joined
    lookup-table ``code`` columns; the integration tests in
    ``tests/vehicles/test_stats_emissions.py`` (T02) assert SQL +
    Python agree on the per-bucket counts produced from the same
    fixture.
    """
    # Tier 1: BEV — ``ELEKTRINE_TP == 'Y'`` short-circuits everything.
    if str(row.get("ELEKTRINE_TP", "")).strip() == "Y":
        return "BEV"

    # Tier 2: Hybrid — non-empty hybrid category after strip.
    hybrid = str(row.get("HIBRIDINES_TP_KATEGORIJA", "")).strip()
    if hybrid != "" and hybrid != "--":
        return "Hybrid"

    # Tier 3: ICE — real fuel value (non-empty, not the publisher
    # sentinel ``--``).
    fuel = str(row.get("DEGALAI", "")).strip()
    if fuel != "" and fuel != "--":
        return "ICE"

    # Tier 4: Unknown — no signal in any of the three columns.
    return "Unknown"


def bucket_emission_standard(value: str | None) -> EmissionStandardLabel:
    """Return the byte-exact 8-bucket label for a ``TERSALU_LYGIS`` value.

    **Canonical implementation** of the case-insensitive
    ``^EURO\\s*([1-6])`` regex normalisation used by the
    ``/api/v1/vehicles/stats/by-emission-standard`` endpoint and reused
    by ``dashboard-fuel-emissions`` (DB-4). The 8-bucket scheme aligned
    with ``dashboard-fuel-emissions`` is a cross-dashboard contract —
    any change to the bucket boundaries or to the byte-exact display
    labels breaks downstream consumers.

    Branch order (load-bearing — mirrors design.md § "Emission-standard
    bucketing"):

    1. NULL / empty / whitespace-only / ``--`` → ``"Unknown"`` FIRST,
       so the regex never sees a sentinel.
    2. Six Euro-N regex branches: ``^EURO\\s*N`` (case-insensitive,
       ``\\b``-terminated for N ∈ {1..5}; NOT ``\\b``-terminated for
       N = 6 so sub-classes ``EURO6 AP`` / ``EURO 6 AG`` / ``EURO6AJ``
       all collapse into the single ``"Euro 6"`` bucket).
    3. Catch-all ``"Other"`` for any non-empty value that did NOT
       match a Euro pattern (vendor tags, national standards,
       hyphen/underscore-separated misformats, etc.).

    Returns one of the 8 byte-exact labels: ``"Euro 1"``, ``"Euro 2"``,
    ``"Euro 3"``, ``"Euro 4"``, ``"Euro 5"``, ``"Euro 6"``, ``"Other"``,
    ``"Unknown"``. Asserted byte-exact by the cross-dashboard contract.

    Pure function — no DB, no I/O. The SQL mirror
    (``stats_by_emission_standard`` in ``stats.py``, T03) uses the same
    branch order via a SQLAlchemy ``CASE WHEN`` with Postgres
    case-insensitive regex (``~*``) operators; the parity test in
    ``tests/vehicles/test_stats_emissions.py`` (T03) asserts the two
    implementations agree on every fixture row.
    """
    # Tier 1: Unknown — NULL / empty / whitespace / ``--`` sentinel.
    # Evaluated FIRST so the regex never sees a sentinel.
    if value is None:
        return "Unknown"
    stripped = value.strip()
    if stripped in _EMISSION_STANDARD_NULL_SENTINELS:
        return "Unknown"

    # Tier 2: Euro 1..Euro 6 regex match.
    for pattern, label in _EURO_BUCKET_PATTERNS:
        if pattern.match(value):
            return label

    # Tier 3: Other — non-empty, non-Euro vendor / national-standard
    # tags. Explicit signal for "publisher gave us a real value that
    # doesn't fit a Euro 1..6 bucket"; replaces the prior failure mode
    # of silently masquerading as Unknown.
    return "Other"


# Default insert batch size per REQ-3. The batch list is preallocated
# and ``clear()``-ed every flush so peak memory is bounded by
# (batch_size * row_dict_size) regardless of input file size.
#
# T12 mitigation (orchestrator-authorised, "single-line change"): the
# asyncpg driver inherits Postgres' wire-protocol cap of 32 767 query
# parameters per statement (signed int16). ``vehicle_snapshots`` has 80
# columns (69 source + 6 derived + 3 identity + ``snapshot_date`` +
# ``row_hash``); the derived count was widened from 3 -> 4 by
# ``vehicle-age-fallback`` T02 (added ``vehicle_age_years_source``) then
# from 4 -> 6 by ``fuel-category-derivation`` T02 (added
# ``fuel_category`` + ``fuel_category_source``).
# 80 x 5 000 = 400 000 >> 32 767 → the original 5 000-row batch crashed
# the very first flush against asyncpg's real driver with
# ``InterfaceError: the number of query arguments cannot exceed 32767``.
# The T05 / T06 integration tests didn't catch this because they each
# ingested ~50 rows, well below a single batch's worth. Setting the
# batch to **400** keeps each flush at 400 x 80 = 32 000 parameters,
# ~2% under the cap. Headroom is now tighter — any further column
# addition will require dropping the batch size below 400. See
# ``docs/specs/data-ingestion-tp/notes.md`` § "T12 benchmark" for the
# full mitigation log.
_DEFAULT_BATCH_SIZE: int = 400


@dataclass(frozen=True)
class ImportLogResult:
    """Return shape from :func:`stream_ingest` (REQ-5)."""

    import_log_id: int
    row_count_in: int
    row_count_loaded: int
    row_count_skipped: int


def _str_or_none(raw: str) -> str | None:
    """Pass-through string helper — empty / sentinel string → NULL.

    Per REQ-7 the ``"Nuasmeninta"`` literal is preserved verbatim (NOT
    normalised to NULL) because consumers need to detect anonymized
    rows. Only ``""`` and ``"--"`` collapse to NULL — ``"Nuasmeninta"``
    is a real string with a real meaning per spec § "Pre-resolved" #2.
    """
    stripped = raw.strip()
    if stripped == "" or stripped == "--":
        return None
    return raw


async def get_or_create_lookup(
    session: AsyncSession,
    model: type[Any],
    code: str,
    *,
    cache: dict[tuple[str, str], int],
) -> int:
    """Resolve a lookup-table FK, lazily creating the row if absent.

    Per REQ-3: unseen ``code`` values auto-create a lookup row with
    ``description_en`` / ``description_lt`` / ``sort_order`` left NULL
    (description backfill is a separate spec). The function uses
    ``INSERT ... ON CONFLICT (code) DO NOTHING`` followed by a SELECT
    so concurrent ingests can race safely (the conflict resolves into
    the existing row).

    The ``cache`` parameter is a per-CLI-run dict keyed on
    ``(tablename, code)`` so the hot loop doesn't round-trip Postgres
    once per row when the same ``"VIL"`` / ``"Dyzelinas"`` codes appear
    millions of times. Mitigates risk #2 in ``notes.md``.
    """
    cache_key = (model.__tablename__, code)
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    # Try to insert; ON CONFLICT lets us race safely.
    insert_stmt = (
        pg_insert(model).values(code=code).on_conflict_do_nothing(index_elements=["code"])
    )
    await session.execute(insert_stmt)

    # SELECT the resolved id (handles both freshly-inserted and
    # pre-existing rows uniformly).
    select_stmt = select(model.id).where(model.code == code)
    row_id = (await session.execute(select_stmt)).scalar_one()

    cache[cache_key] = row_id
    return row_id


def _build_row_dict(
    raw: Mapping[str, str],
    snapshot_date: date,
    lookup_ids: dict[str, int | None],
) -> dict[str, Any]:
    """Coerce a single CSV row dict into the ORM-column-typed insert dict.

    Pure function — no DB, no logging beyond what the typed parsers
    already do via ``vehicles.parse_failure``. Returns a dict suitable
    for direct use in ``pg_insert(VehicleSnapshot).values(...)``.

    Layout:
    * 22 strings (empty/--→ NULL, ``Nuasmeninta`` preserved verbatim).
    * 24 BigInteger via ``parse_int`` (NULL on un-parseable).
    * 6 Float via ``parse_float`` (NULL on un-parseable).
    * 4 Date via ``parse_date`` (NULL on un-parseable).
    * 13 lookup FK ids (already resolved by the caller).
    * 6 derived columns: 4 from ``compute_derived_columns`` (the 4th —
      ``vehicle_age_years_source`` — was added by ``vehicle-age-fallback``
      REQ-1 / REQ-2) + 2 from ``compute_fuel_category``
      (``fuel_category`` + ``fuel_category_source``, added by
      ``fuel-category-derivation`` REQ-1 / REQ-2).
    * 3 identity columns (REQ-13: soft_identity_hash, is_anonymized,
      soft_identity_collision_count=1 default; T06 corrects).
    * 2 metadata columns (snapshot_date, row_hash).
    """
    out: dict[str, Any] = {"snapshot_date": snapshot_date}

    for src, col in _STRING_COLUMNS:
        out[col] = _str_or_none(raw.get(src, ""))

    for src, col in _INT_COLUMNS:
        out[col] = parse_int(raw.get(src, ""), column=src)

    for src, col in _FLOAT_COLUMNS:
        out[col] = parse_float(raw.get(src, ""), column=src)

    for src, col in _DATE_COLUMNS:
        out[col] = parse_date(raw.get(src, ""), column=src)

    # Lookup FKs — resolved by the caller before this function runs.
    out.update(lookup_ids)

    # Derived columns (REQ-1, spec § Pre-resolved #1; widened to a 4-tuple
    # by vehicle-age-fallback REQ-1 / REQ-2). T02 of vehicle-age-fallback
    # added ``vehicle_age_years_source`` to ``VehicleSnapshot`` and pipes
    # the source value through to the row-insert dict so both ingest paths
    # (``stream_ingest`` perf / COPY and ``stream_ingest_legacy``) populate
    # the column without further code change.
    age, source, lt_years, used = compute_derived_columns(
        snapshot_date=snapshot_date,
        production_year=out["gamybos_metai"],
        first_registration=out["pirm_reg_data"],
        first_lt_registration=out["pirm_reg_data_lt"],
    )
    out["vehicle_age_years"] = age
    out["vehicle_age_years_source"] = source
    out["years_on_lt_roads"] = lt_years
    out["imported_as_used"] = used

    # fuel-category-derivation T02: invoke compute_fuel_category and
    # write the precedence-ladder bucket + source signal to the row
    # dict. T01 added the helper + its tests with discarded return
    # values; T02 adds the matching ORM columns to ``VehicleSnapshot``
    # and flips the discards to real assignments. Both ingest paths
    # (``stream_ingest`` perf / COPY and ``stream_ingest_legacy``)
    # auto-pick-up the columns via the shared ``_build_row_dict``
    # call site.
    fuel_category, fuel_category_source = compute_fuel_category(
        kategorija_klase_code=_str_or_none(raw.get("KATEGORIJA_KLASE", "")),
        elektrine_tp_code=_str_or_none(raw.get("ELEKTRINE_TP", "")),
        hibridines_tp_kategorija_code=_str_or_none(
            raw.get("HIBRIDINES_TP_KATEGORIJA", "")
        ),
        degalai_code=_str_or_none(raw.get("DEGALAI", "")),
        darbinis_turis=out["darbinis_turis"],
        galia_elektr=out["galia_elektr"],
    )
    out["fuel_category"] = fuel_category
    out["fuel_category_source"] = fuel_category_source

    # Identity columns (REQ-13). Hashes use raw CSV strings (not the
    # parsed values) so the hash composition is stable regardless of
    # parser behaviour — the hash sees the exact bytes the publisher
    # emitted. ``is_anonymized`` is the documented one-liner.
    out["soft_identity_hash"] = compute_soft_identity_hash(raw)
    out["is_anonymized"] = raw.get("MARKE", "") == "Nuasmeninta"
    # T05: default to 1 (the row is the only known representative). T06's
    # second-pass UPDATE corrects collision groups to the real count.
    out["soft_identity_collision_count"] = 1
    out["row_hash"] = compute_row_hash(raw)

    return out


async def _flush_batch(
    session: AsyncSession,
    batch: list[dict[str, Any]],
) -> int:
    """Insert a batch of row-dicts; return the number of NEW rows inserted.

    Uses ``INSERT ... ON CONFLICT (snapshot_date, row_hash) DO NOTHING``
    per REQ-4 so re-running the same file is a no-op. Returns the
    rowcount reported by Postgres — the number of rows that did NOT
    conflict (i.e. were freshly inserted).
    """
    if not batch:
        return 0
    stmt = (
        pg_insert(VehicleSnapshot)
        .values(batch)
        .on_conflict_do_nothing(index_elements=["snapshot_date", "row_hash"])
    )
    result = await session.execute(stmt)
    # ``Result.rowcount`` is exposed on the underlying ``CursorResult`` for
    # DML statements; SQLAlchemy's typeshed only declares it on
    # ``CursorResult`` so we cast through ``Any`` to keep the call site
    # readable. Postgres returns the count of rows actually inserted (i.e.
    # excludes ON CONFLICT DO NOTHING skips), which is exactly what we
    # want for REQ-4's ``row_count_loaded`` counter.
    rowcount: int | None = getattr(result, "rowcount", None)
    return int(rowcount or 0)


async def apply_collision_count_pass(
    session: AsyncSession,
    snapshot_date: date,
) -> int:
    """REQ-13 second-pass: compute ``soft_identity_collision_count`` per row.

    Runs a single SQL ``UPDATE`` statement that, for every row in
    ``vehicle_snapshots`` belonging to ``snapshot_date``, sets
    ``soft_identity_collision_count`` to the count of rows in the SAME
    snapshot sharing this row's ``soft_identity_hash``. Returns the
    rowcount Postgres reports — the number of rows the UPDATE touched.

    SQL shape (per spec REQ-13's authoritative form, parametrized via
    SQLAlchemy ``text(...)`` so the asyncpg driver substitutes
    ``:snapshot_date`` server-side)::

        UPDATE vehicle_snapshots
        SET soft_identity_collision_count = (
          SELECT count(*)
          FROM vehicle_snapshots v2
          WHERE v2.soft_identity_hash = vehicle_snapshots.soft_identity_hash
            AND v2.snapshot_date = vehicle_snapshots.snapshot_date
        )
        WHERE snapshot_date = :snapshot_date;

    The ``(soft_identity_hash, snapshot_date)`` composite index — declared
    on ``VehicleSnapshot.__table_args__`` and created by the T07 Alembic
    migration — makes the inner ``count(*)`` an index-supported scan
    rather than a per-outer-row Seq Scan, keeping the pass linear in N
    (vs O(N²) without the index). This is the documented mitigation for
    risk #4 in ``notes.md``.

    The function operates inside the caller's session and does NOT call
    ``commit()`` — the CLI's outer transaction in :func:`stream_ingest`
    owns commit timing so a failure mid-pass rolls back the whole ingest
    cleanly.

    Idempotent: re-running the pass on the same snapshot reproduces the
    same counts (the UPDATE recomputes from the underlying row set, NOT
    from the prior column value).
    """
    stmt = text(
        """
        UPDATE vehicle_snapshots
        SET soft_identity_collision_count = (
            SELECT count(*)
            FROM vehicle_snapshots v2
            WHERE v2.soft_identity_hash = vehicle_snapshots.soft_identity_hash
              AND v2.snapshot_date = vehicle_snapshots.snapshot_date
        )
        WHERE snapshot_date = :snapshot_date
        """
    )
    result = await session.execute(stmt, {"snapshot_date": snapshot_date})
    # Same ``rowcount`` retrieval pattern as ``_flush_batch`` — the
    # SQLAlchemy typeshed only declares it on ``CursorResult`` for DML.
    rowcount: int | None = getattr(result, "rowcount", None)
    return int(rowcount or 0)


async def _verify_collision_counts(
    session: AsyncSession,
    snapshot_date: date,
) -> int:
    """REQ-VERIFY-OPT divergence detector — SELECT-only equivalent of the
    legacy ``apply_collision_count_pass`` UPDATE.

    Returns the number of rows in ``vehicle_snapshots`` for the given
    ``snapshot_date`` whose stored ``soft_identity_collision_count`` does
    NOT match the value produced by a fresh ``GROUP BY soft_identity_hash``
    over the same snapshot. **``0`` = pipelines match (good); ``> 0`` =
    pipeline divergence (bad).**

    Why this helper exists (T09 semantics refinement):

    The legacy ``apply_collision_count_pass`` is an UPDATE statement, and
    Postgres reports ``cur.rowcount`` as the number of rows the UPDATE
    matched (== snapshot row count for a non-empty snapshot), NOT the
    number of rows whose value actually CHANGED. The spec's REQ-VERIFY-OPT
    acceptance language ("asserts ... equal to 0") therefore can never
    hold against the legacy helper's rowcount on a populated snapshot —
    a load-bearing flag flagged by the T08 implementer in
    ``notes.md`` § "T08 notes" → "``--verify`` rowcount semantics
    deferred to T09".

    This helper is the cleaner approach: it issues a single SELECT that
    JOINs the live snapshot rows against a sub-query computing the
    ground-truth ``count(*) GROUP BY soft_identity_hash`` over the same
    snapshot, and counts the rows where the stored value diverges from
    the recomputed value. The result is unambiguous: zero means the new
    pipeline's COPY-time GROUP BY UPDATE produced the same counts the
    legacy two-pass loader would have produced; non-zero means a real
    divergence between the two pipelines, which is what REQ-VERIFY-OPT
    is meant to detect.

    SQL shape::

        SELECT count(*) FROM (
            SELECT v.row_hash,
                   v.soft_identity_collision_count AS stored,
                   sub.cnt AS computed
            FROM vehicle_snapshots v
            JOIN (
                SELECT soft_identity_hash, count(*) AS cnt
                FROM vehicle_snapshots
                WHERE snapshot_date = :snapshot_date
                GROUP BY soft_identity_hash
            ) sub USING (soft_identity_hash)
            WHERE v.snapshot_date = :snapshot_date
              AND v.soft_identity_collision_count != sub.cnt
        ) AS divergences;

    The ``USING (soft_identity_hash)`` hits the
    ``ix_vehicle_snapshots_soft_id_snap`` composite index (declared on
    ``VehicleSnapshot.__table_args__``) so the cost is linear in N
    rather than O(N²). The function is read-only and does NOT call
    ``commit()``; the caller's session owns transaction timing.
    """
    stmt = text(
        """
        SELECT count(*) FROM (
            SELECT v.row_hash,
                   v.soft_identity_collision_count AS stored,
                   sub.cnt AS computed
            FROM vehicle_snapshots v
            JOIN (
                SELECT soft_identity_hash, count(*) AS cnt
                FROM vehicle_snapshots
                WHERE snapshot_date = :snapshot_date
                GROUP BY soft_identity_hash
            ) sub USING (soft_identity_hash)
            WHERE v.snapshot_date = :snapshot_date
              AND v.soft_identity_collision_count != sub.cnt
        ) AS divergences
        """
    )
    result = await session.execute(stmt, {"snapshot_date": snapshot_date})
    divergent: int | None = result.scalar_one_or_none()
    return int(divergent or 0)


# --- COPY-pipeline staging helpers (data-ingestion-tp-perf T04+) ----------
#
# The new ``stream_ingest`` orchestrator (T08) pipes CSV rows through a
# typed-match staging table on a dedicated ``psycopg.AsyncConnection``,
# applies the GROUP BY collision-count UPDATE on that staging table, then
# DROPs the 8 secondary indexes, INSERTs from staging into
# ``vehicle_snapshots`` (``ON CONFLICT DO NOTHING``) and recreates the
# indexes — see design.md §"Architecture" + §"Critical technical decision".
#
# All helpers below are private (underscore-prefixed) and operate on a
# psycopg ``AsyncConnection`` (NOT the SQLAlchemy session) because the
# production engine uses the asyncpg driver which doesn't expose
# psycopg's ``cursor().copy(...)`` API. The T01 prototype validated this
# split — see ``data-ingestion-tp-perf/notes.md`` § "T01 OK".


# ``INDEX_DDL`` is the single source of truth for the M3 mitigation
# (design.md §"Three mitigations"): the secondary-index drop + recreate
# wrapping the staging→target INSERT. Each entry is ``(index_name,
# CREATE INDEX DDL)``; the names are matched 1:1 against
# ``VehicleSnapshot.__table_args__`` so a future schema change flagged by
# the model triggers an automatic test failure here.
#
# The PK ``pk_vehicle_snapshots`` is INTENTIONALLY excluded — it underpins
# the ``ON CONFLICT (snapshot_date, row_hash) DO NOTHING`` idempotency
# clause in the staging→target INSERT and must stay live across the
# index-drop window (REQ-INDEX).
#
# DDL strings use plain ``CREATE INDEX`` (NOT ``CREATE INDEX
# CONCURRENTLY``) because the recreate runs inside the same transaction
# as the staging→target INSERT — concurrent index creation cannot run
# inside a transaction block. Per REQ-INDEX, plain ``CREATE INDEX`` is
# acceptable; the wrapping transaction holds an exclusive table lock for
# the brief window of the recreate, but the table is empty for the
# current snapshot and small overall in test fixtures, so the lock
# duration is bounded.
INDEX_DDL: tuple[tuple[str, str], ...] = (
    (
        "ix_vehicle_snapshots_soft_id_snap",
        "CREATE INDEX ix_vehicle_snapshots_soft_id_snap "
        "ON vehicle_snapshots (soft_identity_hash, snapshot_date)",
    ),
    (
        "ix_vehicle_snapshots_snapshot_date",
        "CREATE INDEX ix_vehicle_snapshots_snapshot_date "
        "ON vehicle_snapshots (snapshot_date)",
    ),
    (
        "ix_vehicle_snapshots_snap_kategorija_klase",
        "CREATE INDEX ix_vehicle_snapshots_snap_kategorija_klase "
        "ON vehicle_snapshots (snapshot_date, kategorija_klase_id)",
    ),
    (
        "ix_vehicle_snapshots_snap_apskritis",
        "CREATE INDEX ix_vehicle_snapshots_snap_apskritis "
        "ON vehicle_snapshots (snapshot_date, apskritis_id)",
    ),
    (
        "ix_vehicle_snapshots_snap_degalai",
        "CREATE INDEX ix_vehicle_snapshots_snap_degalai "
        "ON vehicle_snapshots (snapshot_date, degalai_id)",
    ),
    (
        "ix_vehicle_snapshots_snap_vald_tipas",
        "CREATE INDEX ix_vehicle_snapshots_snap_vald_tipas "
        "ON vehicle_snapshots (snapshot_date, vald_tipas_id)",
    ),
    (
        "ix_vehicle_snapshots_gamybos_metai",
        "CREATE INDEX ix_vehicle_snapshots_gamybos_metai "
        "ON vehicle_snapshots (gamybos_metai)",
    ),
    (
        "ix_vehicle_snapshots_pirm_reg_data_lt",
        "CREATE INDEX ix_vehicle_snapshots_pirm_reg_data_lt "
        "ON vehicle_snapshots (pirm_reg_data_lt)",
    ),
)


def _staging_columns_ddl() -> str:
    """Render the typed-match column-list DDL for the staging table.

    Introspects ``VehicleSnapshot.__table__.columns`` so the staging
    schema cannot drift from the production schema without an explicit
    model change. Each column is emitted as ``<name> <SQL type>`` in the
    declared column order (which matches ``information_schema.columns``
    ordinal_position 1:1 — ordering matters for the staging→target
    SELECT-INSERT in T07 since it uses positional column order).

    No PK, no FK, no NOT NULL constraints are reproduced — the staging
    table is detached:

    - The lookup-FK columns stay ``integer NULL`` (no FK constraint to
      the lookup tables); the SQLAlchemy session-side
      ``get_or_create_lookup`` upserts run BEFORE COPY and resolve the
      FK IDs in Python so the staging table holds already-resolved IDs.
    - The bytea hash columns stay nullable in staging even though they
      are NOT NULL on the target — the writer guarantees non-null
      payloads at the COPY-row level; staging-side NOT NULL would just
      duplicate a check the application already enforces.
    - The PK ``(snapshot_date, row_hash)`` is omitted — staging gets
      bulk-loaded then read once for the staging→target INSERT, so an
      index would slow ingest without paying off.
    """
    parts: list[str] = []
    for col in VehicleSnapshot.__table__.columns:
        sql_type = col.type.compile(dialect=postgresql.dialect())
        parts.append(f"{col.name} {sql_type}")
    return ", ".join(parts)


async def _create_staging_table(
    psy_conn: psycopg.AsyncConnection,
    snapshot_date: date,
) -> str:
    """Create the typed-match staging table on ``psy_conn``; return its name.

    The caller MUST have a transaction open on ``psy_conn`` (psycopg's
    default ``autocommit=False`` means the first statement opens one
    implicitly, but T08 will issue an explicit ``BEGIN`` to keep the
    contract visible). Without an outer transaction the
    ``ON COMMIT DROP`` is a no-op and the staging table leaks — that's
    a silent performance / forensic regression we deliberately do NOT
    paper over here.

    The returned name is sanitized: the snapshot date is rendered as
    ``YYYY_MM_DD`` (underscores, NOT hyphens — Postgres identifiers
    don't allow hyphens) so callers can splice it into subsequent SQL
    safely without quoting. The full shape is
    ``temp_vehicle_staging_<YYYY_MM_DD>`` — namespacing by date keeps
    parallel ingests (different snapshot dates, same connection) from
    colliding even though the typical use case is a single ingest per
    process.

    Notes on ``CREATE TEMPORARY`` vs ``CREATE UNLOGGED``:

    - design.md §"Data model" describes the staging table as
      ``UNLOGGED ON COMMIT DROP``. Postgres rejects the literal
      combination (``ON COMMIT can only be used on temporary tables``)
      so the implementation uses ``CREATE TEMPORARY TABLE`` — which is
      already not WAL-logged (TEMP tables live in a per-session
      backend-local namespace and skip WAL by definition). The "UNLOGGED"
      adjective in design.md collapses to TEMPORARY's not-WAL-logged
      semantics; ``relpersistence`` in ``pg_class`` will read ``'t'``
      (temporary), not ``'u'`` (unlogged-permanent), since the latter
      isn't compatible with ON COMMIT DROP.

    The function intentionally does NOT use ``CREATE TABLE IF NOT
    EXISTS``: a duplicate-create within the same transaction signals a
    caller-side bug (orchestrator double-invocation) and should fail
    loudly. T08 owns the responsibility for invoking this exactly once
    per psycopg transaction.
    """
    sanitized = snapshot_date.strftime("%Y_%m_%d")
    table_name = f"temp_vehicle_staging_{sanitized}"
    column_ddl = _staging_columns_ddl()
    # Identifier components are derived from ORM column names + a
    # date-formatted literal — no user input reaches the SQL string,
    # so f-string interpolation is safe here.
    sql = f"CREATE TEMPORARY TABLE {table_name} ({column_ddl}) ON COMMIT DROP"
    await psy_conn.execute(sql)
    return table_name


def _sqlalchemy_to_psycopg_type(column: Any) -> str:
    """Map a SQLAlchemy column to its psycopg binary-COPY type-string.

    The T01 prototype proved a load-bearing finding (notes.md § "T01 OK"):
    binary ``COPY ... FROM STDIN`` requires ``copy.set_types([...])`` to
    be called BEFORE the first ``copy.write_row(...)``, with one type
    string per column in the same order as the COPY column list. Without
    it, psycopg raises ``ProtocolViolation: insufficient data left in
    message`` on the first row because the libpq adapter falls back to a
    generic encoder that doesn't emit the binary length prefix bytea
    (and the typed-int columns) require.

    The accepted type-string vocabulary is psycopg's standard set:
    ``int4`` / ``int8`` / ``float8`` / ``text`` / ``date`` / ``bool`` /
    ``bytea``. The mapping below covers every SQLAlchemy column type used
    by ``VehicleSnapshot`` and the staging-table column shape; an unknown
    type raises ``TypeError`` so a future model edit that introduces a
    new column type surfaces here as a loud failure rather than a silent
    runtime ``ProtocolViolation``.

    Used by :func:`_copy_rows_to_staging` to derive the ``column_types``
    list passed to ``copy.set_types(...)``. The orchestrator (T08) calls
    this on every ``VehicleSnapshot.__table__.columns`` entry.
    """
    sa_type = column.type
    # Order matters: ``BigInteger`` is a subclass of ``Integer`` in
    # SQLAlchemy, so check it first.
    if isinstance(sa_type, BigInteger):
        return "int8"
    if isinstance(sa_type, Integer):
        return "int4"
    if isinstance(sa_type, Float):
        # SQLAlchemy ``Float`` compiles to PostgreSQL ``DOUBLE PRECISION``
        # (8-byte IEEE 754) per ``_staging_columns_ddl``; psycopg's
        # ``float8`` matches.
        return "float8"
    if isinstance(sa_type, LargeBinary):
        return "bytea"
    if isinstance(sa_type, Date):
        return "date"
    if isinstance(sa_type, Boolean):
        return "bool"
    # ``Text`` is a subclass of ``String``; the order doesn't matter for
    # the wire-protocol type-string (both use psycopg ``text``).
    if isinstance(sa_type, (String, Text)):
        return "text"
    raise TypeError(
        f"Unsupported SQLAlchemy column type for psycopg binary COPY: "
        f"column={column.name!r} type={type(sa_type).__name__}. Add a "
        f"branch to _sqlalchemy_to_psycopg_type if a new staging column "
        f"type is introduced."
    )


async def _copy_rows_to_staging(
    psy_conn: psycopg.AsyncConnection,
    staging_table: str,
    rows: AsyncIterator[dict[str, Any]],
    *,
    column_order: list[str],
    column_types: list[str],
) -> int:
    """Stream rows into ``staging_table`` via psycopg async binary COPY.

    Returns the total number of rows written.

    Caller responsibilities (the T08 orchestrator owns these):

    * ``psy_conn`` is in an open transaction. The COPY runs inside that
      same transaction so the staging→target INSERT (T07) sees the rows
      and ``ON COMMIT DROP`` (T04) fires on commit.
    * ``rows`` yields dicts whose keys match ``column_order`` exactly —
      one entry per staging-table column. CSV parsing, hash computation,
      and lookup-FK resolution all happen UPSTREAM in the orchestrator
      (T08); this helper is the wire-protocol layer only.
    * Lookup-FK columns (``apskritis_id``, ``degalai_id``, …) hold
      already-resolved integer IDs (or ``None`` for missing codes).
    * Hash columns (``row_hash``, ``soft_identity_hash``) hold ``bytes``
      (NOT ``str`` and NOT ``memoryview``).
    * Date columns hold ``datetime.date`` objects.

    The helper itself does no allocation per row beyond psycopg's own
    write buffer — memory is bounded by the tuple-per-row cost. The
    counter is the only Python state surviving across rows.

    The COPY column list matches ``column_order`` exactly so psycopg's
    ``copy.set_types(column_types)`` aligns with the wire-protocol
    column order. ``column_types`` MUST be in the same order as
    ``column_order`` — both are typically derived from
    ``VehicleSnapshot.__table__.columns`` in one pass via
    :func:`_sqlalchemy_to_psycopg_type`.
    """
    # COPY column-list: the orchestrator-supplied order maps 1:1 onto
    # the staging table's natural column order (``_staging_columns_ddl``
    # iterates ``VehicleSnapshot.__table__.columns`` in declaration
    # order). Quoting is unnecessary because the column names are
    # ASCII identifiers from the ORM model — no user input reaches the
    # SQL string.
    column_list = ", ".join(column_order)
    copy_sql = f"COPY {staging_table} ({column_list}) FROM STDIN WITH (FORMAT BINARY)"

    count = 0
    async with psy_conn.cursor() as cur, cur.copy(copy_sql) as copy:
        # REQUIRED before write_row on a binary COPY (T01 finding).
        copy.set_types(column_types)
        async for row in rows:
            # Build the row tuple in column_order; missing keys
            # surface as KeyError (loud failure beats silent NULL).
            tuple_value = tuple(row[col] for col in column_order)
            await copy.write_row(tuple_value)
            count += 1
    return count


async def _apply_collision_count_to_staging(
    psy_conn: psycopg.AsyncConnection,
    staging_table: str,
) -> int:
    """REQ-COPY (part 3): set ``soft_identity_collision_count`` on every
    staging row to the count of rows sharing its ``soft_identity_hash``.

    Runs a single SQL ``UPDATE`` that derives the collision count via a
    ``GROUP BY soft_identity_hash`` subquery over the staging table itself.
    Returns the rowcount Postgres reports for the UPDATE — the number of
    rows the statement touched.

    SQL shape (per spec REQ-COPY's authoritative form)::

        UPDATE <staging_table> AS s
        SET soft_identity_collision_count = sub.cnt
        FROM (
            SELECT soft_identity_hash, count(*) AS cnt
            FROM <staging_table>
            GROUP BY soft_identity_hash
        ) AS sub
        WHERE s.soft_identity_hash = sub.soft_identity_hash;

    Why this is dramatically faster than the legacy
    :func:`apply_collision_count_pass` (which it REPLACES on the write
    path; the legacy pass survives as the REQ-VERIFY-OPT verifier):

    * The legacy pass UPDATEs the LIVE ``vehicle_snapshots`` table with
      8 secondary indexes — every row UPDATE rewrites the heap PLUS each
      index, ~9x write amplification on 2.4M rows (the 52+ minute step).
    * This pass UPDATEs the STAGING table which has NO indexes — single
      heap rewrite per row, no index maintenance. The collision counts
      then flow into ``vehicle_snapshots`` via the T07 INSERT-from-
      staging in a single bulk insert (index maintenance done in batch
      on a fresh-loaded slice).

    The function operates inside the caller's psycopg transaction (same
    txn as the COPY phase per REQ-COPY) and does NOT call ``commit()`` —
    the T08 orchestrator owns commit timing so a failure mid-pipeline
    rolls the whole ingest back cleanly.

    Idempotent: re-running the pass on the same staging contents
    reproduces the same counts (the UPDATE recomputes from the
    underlying row set, NOT from the prior column value). On an empty
    staging table the UPDATE is a no-op and returns 0.

    Caller responsibilities (T08 orchestrator owns these):

    * ``psy_conn`` is in an open transaction with the staging table
      visible (created by :func:`_create_staging_table` and populated
      by :func:`_copy_rows_to_staging` in the same txn).
    * ``staging_table`` is the sanitized identifier returned by
      :func:`_create_staging_table` (e.g. ``temp_vehicle_staging_2026_04_01``).
      It is spliced into the SQL verbatim — no quoting — so callers
      MUST use the helper's return value, never user-supplied input.
    """
    # The staging table identifier comes from ``_create_staging_table``'s
    # sanitized return value, which only emits ASCII identifiers
    # (``temp_vehicle_staging_YYYY_MM_DD``). The CSV's ``snapshot_date``
    # is a typed ``datetime.date`` upstream, so no user-supplied string
    # reaches this f-string. S608 is therefore a false positive here.
    sql = (
        f"UPDATE {staging_table} AS s "  # noqa: S608
        f"SET soft_identity_collision_count = sub.cnt "
        f"FROM ("
        f"  SELECT soft_identity_hash, count(*) AS cnt "
        f"  FROM {staging_table} "
        f"  GROUP BY soft_identity_hash"
        f") AS sub "
        f"WHERE s.soft_identity_hash = sub.soft_identity_hash"
    )
    async with psy_conn.cursor() as cur:
        await cur.execute(sql)
        rowcount: int | None = getattr(cur, "rowcount", None)
    return int(rowcount or 0)


async def _drop_indexes(psy_conn: psycopg.AsyncConnection) -> list[str]:
    """REQ-INDEX (drop phase): drop the 8 secondary indexes on
    ``vehicle_snapshots``.

    Reads the index name list from ``INDEX_DDL`` (single source of truth)
    so the drop and recreate phases cannot drift. Each index is dropped via
    ``DROP INDEX IF EXISTS`` so the helper is idempotent — a partial-state
    re-invocation finds no indexes to drop and returns successfully (no
    error, but no second drop). The PK index ``pk_vehicle_snapshots`` is
    NOT in ``INDEX_DDL`` so it is never dropped (REQ-INDEX: PK must stay
    live across the drop window for ``ON CONFLICT (snapshot_date,
    row_hash) DO NOTHING`` to keep working in the staging→target INSERT).

    Returns the list of index names the helper attempted to drop (always
    8 entries, in ``INDEX_DDL`` order). The list is the same regardless
    of whether each index was actually present — the source-of-truth is
    ``INDEX_DDL``, not the live ``pg_indexes`` state.

    Caller responsibilities (T08 orchestrator owns these):

    * ``psy_conn`` is in an open transaction. The drop runs inside that
      same transaction so a rollback rolls the drops back too — clean
      state on failure (the indexes come back).
    * The helper is the wire-protocol layer; pairing with
      :func:`_recreate_indexes` in a ``try/finally`` is the orchestrator's
      job (design.md §"M3" risk mitigation).
    """
    dropped: list[str] = []
    async with psy_conn.cursor() as cur:
        for name, _ddl in INDEX_DDL:
            # Identifier comes from a hard-coded module constant
            # (INDEX_DDL); no user input reaches the SQL string.
            await cur.execute(f"DROP INDEX IF EXISTS {name}")
            dropped.append(name)
    return dropped


async def _insert_staging_into_target(
    psy_conn: psycopg.AsyncConnection,
    staging_table: str,
) -> int:
    """REQ-INDEX (insert phase): bulk-load ``vehicle_snapshots`` from staging.

    Issues::

        INSERT INTO vehicle_snapshots (col1, col2, ...)
        SELECT col1, col2, ... FROM <staging_table>
        ON CONFLICT (snapshot_date, row_hash) DO NOTHING

    The column list is rendered from ``VehicleSnapshot.__table__.columns``
    in declaration order (which matches ``_staging_columns_ddl`` 1:1, so
    ``SELECT *`` would also work; the explicit column list is more
    defensible against a future model edit that reorders columns).

    Returns the rowcount Postgres reports for the INSERT — the number of
    rows ACTUALLY inserted into the target (excludes rows skipped by the
    ON CONFLICT DO NOTHING clause). This value is the
    ``import_log.row_count_loaded`` counter for the run; the
    ``row_count_skipped`` is computed by the T08 orchestrator as
    ``row_count_in - row_count_loaded``.

    The ``ON CONFLICT (snapshot_date, row_hash) DO NOTHING`` clause
    realises REQ-IDEM: a re-ingest of the same ``(date, csv)`` produces
    rowcount=0 with no error and no payload mutation. The PK index
    underpinning this clause is NEVER dropped (see
    :func:`_drop_indexes`).

    Runs inside the caller's psycopg transaction (REQ-COPY: same txn as
    COPY + GROUP BY UPDATE). Does NOT call ``commit()`` — T08 owns the
    commit boundary.

    Caller responsibilities (T08 orchestrator owns these):

    * ``psy_conn`` is in an open transaction with the staging table
      visible (created by :func:`_create_staging_table`, populated by
      :func:`_copy_rows_to_staging`, and post-processed by
      :func:`_apply_collision_count_to_staging`).
    * ``staging_table`` is the sanitized identifier returned by
      :func:`_create_staging_table` — it is spliced into the SQL verbatim
      with no quoting, so callers MUST use the helper's return value and
      never user-supplied input.
    * Secondary indexes have been dropped (via :func:`_drop_indexes`)
      BEFORE this call to maximise INSERT throughput. The helper itself
      doesn't enforce this — the orchestrator does — but skipping the
      drop simply degrades performance (the INSERT still works
      correctly).
    """
    # Render the column list once from the ORM model so the staging→target
    # mapping can't drift on a future model edit.
    columns = [col.name for col in VehicleSnapshot.__table__.columns]
    column_list = ", ".join(columns)
    # ``staging_table`` comes from ``_create_staging_table``'s sanitized
    # return value (ASCII identifier ``temp_vehicle_staging_YYYY_MM_DD``);
    # the column names come from ORM metadata. No user input reaches the
    # SQL string — S608 false positive.
    sql = (
        f"INSERT INTO vehicle_snapshots ({column_list}) "  # noqa: S608
        f"SELECT {column_list} FROM {staging_table} "
        f"ON CONFLICT (snapshot_date, row_hash) DO NOTHING"
    )
    async with psy_conn.cursor() as cur:
        await cur.execute(sql)
        rowcount: int | None = getattr(cur, "rowcount", None)
    return int(rowcount or 0)


async def _recreate_indexes(psy_conn: psycopg.AsyncConnection) -> list[str]:
    """REQ-INDEX (recreate phase): rebuild the 8 secondary indexes on
    ``vehicle_snapshots``.

    Reads each ``CREATE INDEX`` DDL from ``INDEX_DDL`` (single source of
    truth, paired with :func:`_drop_indexes`). Each statement is rewritten
    on the fly to use ``CREATE INDEX IF NOT EXISTS`` so the helper is
    idempotent — load-bearing for the T08 ``try/finally`` pattern where
    the recreate runs in the ``finally`` block and might therefore execute
    on a path where some/all indexes already exist (e.g. a partial-failure
    retry, or an exception raised after ``CREATE INDEX`` has succeeded
    for some entries).

    Plain ``CREATE INDEX`` (NOT ``CREATE INDEX CONCURRENTLY``) is used
    because the recreate runs inside the same psycopg transaction as the
    staging→target INSERT — concurrent index creation cannot run inside
    a transaction block. REQ-INDEX acknowledges this is acceptable on
    a small / freshly-loaded slice; the brief exclusive-lock window is
    bounded by the recreate's runtime.

    Returns the list of index names the helper attempted to create
    (always 8 entries, in ``INDEX_DDL`` order). As with
    :func:`_drop_indexes`, the return value reflects the source-of-truth
    list, not the live ``pg_indexes`` post-state.

    Caller responsibilities (T08 orchestrator owns these):

    * ``psy_conn`` is in an open transaction. Recreate runs inside that
      same transaction so a rollback rolls the recreates back too —
      paired with the corresponding rollback of :func:`_drop_indexes`,
      the table state is consistent on any failure.
    * Pair with :func:`_drop_indexes` in a ``try/finally`` so the table
      is never left without its analytical indexes (design.md §"M3"
      risk register).
    """
    created: list[str] = []
    async with psy_conn.cursor() as cur:
        for name, ddl in INDEX_DDL:
            # Defensive rewrite: the canonical INDEX_DDL string is plain
            # ``CREATE INDEX``; we splice ``IF NOT EXISTS`` in so the
            # helper is safe to call even when some indexes already
            # exist (T08 finally-block invariant).
            if "IF NOT EXISTS" not in ddl.upper():
                ddl_safe = ddl.replace("CREATE INDEX", "CREATE INDEX IF NOT EXISTS", 1)
            else:
                ddl_safe = ddl
            await cur.execute(ddl_safe)
            created.append(name)
    return created


async def stream_ingest_legacy(
    session: AsyncSession,
    *,
    csv_path: Path,
    snapshot_date: date,
    batch_size: int = _DEFAULT_BATCH_SIZE,
) -> ImportLogResult:
    """Stream a CSV into ``vehicle_snapshots`` (REQ-3, REQ-4, REQ-5).

    .. note::
       Preserved for the REQ-EQ parallel-load equivalence test in
       ``data-ingestion-tp-perf`` and as the REQ-ROLLBACK escape hatch;
       eventual removal is a separate post-validation cleanup task,
       NOT in this spec's scope. The new performant loader lives at
       :func:`stream_ingest` (added in T03 of ``data-ingestion-tp-perf``).

    Behaviour:

    1. Insert an ``import_log`` row with ``status='running'`` BEFORE the
       first read — provides forensic breadcrumbs even on early failures.
    2. Stream the CSV row-by-row via stdlib ``csv.DictReader`` (matches
       the proven pattern from ``backend/scripts/analyze_csv.py``).
    3. Per row: resolve the 13 lookup-FK ids (auto-creating unseen
       codes), coerce typed columns, compute derived + identity columns,
       and append to the batch list.
    4. Every ``batch_size`` rows: flush via
       ``INSERT ... ON CONFLICT (snapshot_date, row_hash) DO NOTHING``
       (REQ-4 idempotency).
    5. After the stream completes: run ``apply_collision_count_pass``
       (T05 stub; T06 replaces with the real SQL).
    6. Update the ``import_log`` row to ``status='succeeded'`` with the
       final counters and ``finished_at=now()``.
    7. On uncaught exception: update the log row to ``status='failed'``
       with a single-line error_summary, then re-raise so the caller
       sees the exception (the CLI's wrapper converts it to a non-zero
       exit code; tests that catch the exception still get the failed
       log row to assert against).

    Memory: the batch list is bounded by ``batch_size`` row-dicts. The
    lookup cache is bounded by the total distinct codes across all 13
    lookup tables (a few hundred at most). No per-row Python objects
    survive the flush.
    """

    started_at = datetime.now(tz=None).astimezone()  # tz-aware = local tz

    log = ImportLog(
        snapshot_date=snapshot_date,
        source_file_path=str(csv_path),
        status="running",
        started_at=started_at,
        row_count_in=0,
        row_count_loaded=0,
        row_count_skipped=0,
    )
    session.add(log)
    await session.flush()  # assign log.id without committing the txn
    log_id: int = log.id

    row_count_in = 0
    row_count_loaded = 0
    lookup_cache: dict[tuple[str, str], int] = {}

    try:
        with csv_path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)

            batch: list[dict[str, Any]] = []
            for raw in reader:
                row_count_in += 1

                # Resolve the 13 lookup-FK ids. Empty/-- codes leave the
                # FK NULL; non-empty codes round-trip through
                # ``get_or_create_lookup`` (cached per-run).
                lookup_ids: dict[str, int | None] = {}
                for src, model, fk_col in LOOKUP_FIELD_MAP:
                    code_raw = raw.get(src, "")
                    if code_raw is None or code_raw.strip() == "":
                        lookup_ids[fk_col] = None
                    else:
                        lookup_ids[fk_col] = await get_or_create_lookup(
                            session, model, code_raw, cache=lookup_cache
                        )

                row_dict = _build_row_dict(raw, snapshot_date, lookup_ids)
                batch.append(row_dict)

                if len(batch) >= batch_size:
                    inserted = await _flush_batch(session, batch)
                    row_count_loaded += inserted
                    batch.clear()

            # Final partial batch.
            if batch:
                inserted = await _flush_batch(session, batch)
                row_count_loaded += inserted
                batch.clear()

        # T06 second pass (no-op stub in T05).
        await apply_collision_count_pass(session, snapshot_date)

        # Finalise the import_log row.
        row_count_skipped = row_count_in - row_count_loaded
        finished_at = datetime.now(tz=None).astimezone()
        await session.execute(
            update(ImportLog)
            .where(ImportLog.id == log_id)
            .values(
                status="succeeded",
                finished_at=finished_at,
                row_count_in=row_count_in,
                row_count_loaded=row_count_loaded,
                row_count_skipped=row_count_skipped,
            )
        )
        await session.commit()

        _INGEST_LOGGER.info(
            "vehicles.ingest.succeeded snapshot_date=%s "
            "row_count_in=%d row_count_loaded=%d row_count_skipped=%d",
            snapshot_date,
            row_count_in,
            row_count_loaded,
            row_count_skipped,
        )

        return ImportLogResult(
            import_log_id=log_id,
            row_count_in=row_count_in,
            row_count_loaded=row_count_loaded,
            row_count_skipped=row_count_skipped,
        )
    except Exception as exc:
        # Single-line error summary (truncated). Roll back any
        # in-flight inserts so the failure is clean — but the
        # import_log row itself is committed in a separate txn so
        # operators can see the breadcrumb.
        error_summary = f"{type(exc).__name__}: {exc}".replace("\n", " ")[:500]
        finished_at = datetime.now(tz=None).astimezone()
        await session.rollback()
        # Re-attach the failed status on a fresh transaction so it
        # survives the rollback above. The row was inserted in the
        # rolled-back txn, so we need to re-INSERT (not UPDATE).
        await session.execute(
            pg_insert(ImportLog).values(
                snapshot_date=snapshot_date,
                source_file_path=str(csv_path),
                status="failed",
                started_at=started_at,
                finished_at=finished_at,
                row_count_in=row_count_in,
                row_count_loaded=row_count_loaded,
                row_count_skipped=row_count_in - row_count_loaded,
                error_summary=error_summary,
            )
        )
        await session.commit()

        _INGEST_LOGGER.error(
            "vehicles.ingest.failed snapshot_date=%s error=%s",
            snapshot_date,
            error_summary,
        )
        raise


# --- Read-API queries (T09 + T10 + T11) --------------------------------------
#
# Query helpers behind the ``/api/v1/vehicles/*`` HTTP surface. Each one
# accepts a SQLAlchemy ``AsyncSession`` and returns either a typed
# Pydantic response model (or a Page envelope wrapping one).
#
# REQ-11 contract: ``resolve_snapshot_date(session, None)`` is the
# canonical default-to-latest helper. Downstream specs (DB-1 / DB-3 /
# DB-4 dashboards, the ``delta-tracker`` follow-up) MUST reuse this
# rather than re-implementing the "latest snapshot" lookup so the
# semantics stay aligned across every ``vehicle_snapshots``-backed
# endpoint.


async def resolve_snapshot_date(
    session: AsyncSession,
    explicit: date | None,
) -> date | None:
    """Resolve a per-request snapshot date per the REQ-11 default-to-latest contract.

    Behaviour:

    * When ``explicit is not None``, return it verbatim (the caller pinned
      a specific snapshot — pass-through). The function does NOT validate
      that this snapshot exists; that's the caller's job (e.g. via 404).
    * When ``explicit is None``, return the maximum ``snapshot_date``
      across ``import_log`` rows whose ``status='succeeded'``. ``failed``
      and ``running`` rows are excluded so a partially-loaded snapshot
      cannot become the default.
    * When no successful imports exist yet, return ``None``. The caller
      decides whether that maps to a 404 (e.g. ``/snapshots/latest``)
      or to an empty result set (e.g. a row-listing endpoint).

    THIS IS THE CANONICAL "default-to-latest" helper for every read
    endpoint that exposes ``vehicle_snapshots`` rows. Downstream specs
    MUST reuse it (per REQ-11 acceptance criteria) rather than
    re-implementing the lookup, so the semantics stay aligned across the
    snapshot-pin / from / to query parameter contract documented in the
    spec.

    The helper hits ``import_log`` (NOT ``vehicle_snapshots``) so the
    "latest" pointer follows the audit trail — operators can promote a
    failed snapshot to the default by ingesting it again successfully,
    even if a stale failed row is already present.
    """

    if explicit is not None:
        return explicit
    stmt = select(func.max(ImportLog.snapshot_date)).where(
        ImportLog.status == "succeeded"
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_latest_snapshot(
    session: AsyncSession,
) -> dict[str, Any] | None:
    """REQ-11 read helper: ``GET /vehicles/snapshots/latest`` body row.

    Resolves the latest successfully-ingested snapshot via
    :func:`resolve_snapshot_date` (the canonical default-to-latest helper)
    and returns a mapping with the three :class:`LatestSnapshotPointer`
    fields (``snapshot_date``, ``row_count``, ``imported_at``). Returns
    ``None`` when no successful import exists yet — the route maps that
    to 404 with body ``{"detail": "no snapshots ingested yet"}``.

    The function reuses :func:`resolve_snapshot_date` rather than
    re-deriving the "latest succeeded" rule so the contract stays in one
    place (REQ-11 acceptance: "the default-to-latest contract is captured
    in a docstring on the shared resolver helper").

    The ``imported_at`` value comes from the most-recent SUCCESSFUL
    ``import_log.finished_at`` for that snapshot — re-runs (idempotent
    re-ingests) are picked up automatically, while failed runs do NOT
    shadow the legitimate timestamp. ``row_count`` is the live count of
    rows in ``vehicle_snapshots`` belonging to the snapshot (matches the
    ``row_count`` exposed by ``/snapshots`` for the same date).
    """

    snapshot_date = await resolve_snapshot_date(session, None)
    if snapshot_date is None:
        return None

    # Live row count for the resolved snapshot — distinct from
    # ``import_log.row_count_loaded`` because idempotent re-runs don't
    # re-insert rows but the ``import_log`` keeps every run's row.
    row_count_stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )
    row_count = (await session.execute(row_count_stmt)).scalar_one()

    # Latest succeeded ``import_log.finished_at`` for this snapshot. We
    # filter on ``status='succeeded'`` to mirror ``resolve_snapshot_date``
    # — a failed re-run for the same date must NOT clobber the legitimate
    # ``imported_at`` of the prior successful run.
    imported_at_stmt = (
        select(func.max(ImportLog.finished_at))
        .where(ImportLog.snapshot_date == snapshot_date)
        .where(ImportLog.status == "succeeded")
    )
    imported_at = (await session.execute(imported_at_stmt)).scalar_one_or_none()

    return {
        "snapshot_date": snapshot_date,
        "row_count": int(row_count or 0),
        "imported_at": imported_at,
    }


async def list_snapshots(
    session: AsyncSession,
    query: TableQuery,
) -> Page[SnapshotSummary]:
    """List snapshot summaries paginated per ``query`` (REQ-8).

    Each row is one ``snapshot_date`` ingested into ``vehicle_snapshots``
    plus the most recent ``import_log`` entry for that date (carrying
    ``imported_at = finished_at`` and ``status``).

    Sort whitelist (per REQ-8): ``snapshot_date``, ``row_count``.
    Default order (when ``query.sort`` is unset): newest snapshot first.

    Internally the implementation builds two CTE-shaped subqueries:

    1. ``counts`` — ``SELECT snapshot_date, count(*) FROM vehicle_snapshots
       GROUP BY snapshot_date``. Distinct from
       ``import_log.row_count_loaded`` because idempotent re-runs do
       not re-insert rows but ``import_log`` keeps every run's row.
    2. ``latest_log`` — ``DISTINCT ON (snapshot_date)`` over
       ``import_log`` ordered by ``started_at DESC`` so the most-recent
       run is the source of truth for ``imported_at`` + ``status``.

    The outer ``SELECT`` LEFT-JOINs the two on ``snapshot_date`` so a
    snapshot whose ``import_log`` row was lost (forensic-only failure
    mode) still appears in the listing — the row count is what the
    dashboards care about.
    """

    # --- Subquery A: row counts grouped by snapshot_date.
    counts = (
        select(
            VehicleSnapshot.snapshot_date.label("snapshot_date"),
            func.count().label("row_count"),
        )
        .group_by(VehicleSnapshot.snapshot_date)
        .subquery("counts")
    )

    # --- Subquery B: most recent import_log row per snapshot_date. We use
    # ``DISTINCT ON (snapshot_date) ... ORDER BY snapshot_date,
    # started_at DESC`` so a re-run (newer ``started_at``) supersedes
    # earlier runs in the listing — same semantics as ``resolve_snapshot_date``.
    latest_log = (
        select(
            ImportLog.snapshot_date.label("snapshot_date"),
            ImportLog.finished_at.label("imported_at"),
            ImportLog.status.label("status"),
        )
        .distinct(ImportLog.snapshot_date)
        .order_by(ImportLog.snapshot_date, desc(ImportLog.started_at))
        .subquery("latest_log")
    )

    # --- Outer SELECT: LEFT JOIN counts ↔ latest_log on snapshot_date.
    # The labels (``snapshot_date``, ``row_count``, ``imported_at``,
    # ``status``) are exactly what ``paginate_query`` will reference via
    # ``literal_column(...)`` for the sort whitelist (REQ-8 lists
    # ``snapshot_date`` and ``row_count`` only).
    base = select(
        counts.c.snapshot_date.label("snapshot_date"),
        counts.c.row_count.label("row_count"),
        latest_log.c.imported_at.label("imported_at"),
        latest_log.c.status.label("status"),
    ).select_from(
        counts.outerjoin(latest_log, counts.c.snapshot_date == latest_log.c.snapshot_date)
    )

    # --- Default sort: newest snapshot first. The ``paginate_query`` helper
    # only attaches ORDER BY when ``query.sort`` is set, so we apply the
    # default here BEFORE delegating to ``paginate_query`` (which still
    # appends LIMIT/OFFSET correctly).
    if query.sort is None:
        base = base.order_by(desc(counts.c.snapshot_date))

    # --- Total before pagination — over the same join shape so a future
    # filter (none today) still composes correctly.
    total_stmt = select(func.count()).select_from(base.subquery())
    total = (await session.execute(total_stmt)).scalar_one()

    # --- Apply pagination + (whitelisted) sort + (whitelisted) filter.
    # REQ-8 declares an empty filter whitelist; the sort whitelist is
    # ``{snapshot_date, row_count}``.
    paged = paginate_query(
        base,
        query,
        sortable={"snapshot_date", "row_count"},
        filterable=set(),
    )

    rows = (await session.execute(paged)).mappings().all()
    # Late import to avoid a circular dependency at module import time
    # (``schemas.py`` is pure-Pydantic and intentionally does NOT import
    # ``services.py``).
    from app.modules.vehicles.schemas import SnapshotSummary as _SnapshotSummary

    items = [_SnapshotSummary.model_validate(dict(row)) for row in rows]
    return Page[_SnapshotSummary](
        items=items,
        total=int(total or 0),
        page=query.page,
        page_size=query.page_size,
    )


# --- T11 — REQ-9: lookup-table read API -------------------------------------
#
# The 13 lookup-table names whitelisted at the ``GET /lookups/{table}`` route
# layer. The mapping is the SECURITY BOUNDARY for the path parameter: any
# value not present in this dict resolves to ``HTTPException(404)`` BEFORE
# any SQL runs. Both the route and ``list_lookup`` service helper consult
# this mapping — keeping the whitelist in one place avoids drift.
#
# Dict-key form (NOT a ``set[str]`` + ``getattr(models, ...)``) so the
# mapping is exhaustive at definition-time: a typo in a model name surfaces
# as a NameError at module import, not as a 500 at runtime.
LOOKUP_TABLE_MAP: dict[str, type[_LookupBase]] = {
    "apskritis": Apskritis,
    "degalai": Degalai,
    "degalu_rezimas": DeguluRezimas,
    "kategorija_klase": KategorijaKlase,
    "vairas_desineje": VairasDesineje,
    "dae_statusas": DaeStatusas,
    "vald_tipas": ValdTipas,
    "pavaru_dezes_tipas": PavaruDezesTipas,
    "uzbaigtumo_pakopa": UzbaigtumoPakopa,
    "hibridines_tp_kategorija": HibridinesTpKategorija,
    "elektrine_tp": ElektrineTp,
    "spec_kodas": SpecKodas,
    "vald_gim_dat_int": ValdGimDatInt,
}


async def list_lookup(
    session: AsyncSession,
    table_name: str,
    query: TableQuery,
) -> Page[LookupRow] | None:
    """List lookup-table rows paginated per ``query`` (REQ-9).

    Returns ``None`` when ``table_name`` is NOT in :data:`LOOKUP_TABLE_MAP`
    so the route can map that to ``HTTPException(404)`` BEFORE any SQL
    runs (the security boundary that prevents arbitrary-table probing).

    For a known table, returns a :class:`Page` of :class:`LookupRow`
    items projected from the ORM model: ``code``, ``description_en``,
    ``description_lt``, ``sort_order``. The schema deliberately omits
    ``id`` per risk-register #2 (lookup IDs are non-deterministic across
    test / production runs).

    Sort whitelist (per spec REQ-9): ``code``, ``sort_order``. Default
    ordering (when ``query.sort`` is unset) is alphabetical by ``code``.
    Filter whitelist: empty.

    The whitelist is enforced via dict-key lookup against
    :data:`LOOKUP_TABLE_MAP` — exact-match only, so SQL-injection-shaped
    inputs (e.g. ``"degalai;DROP TABLE users;"``) miss the whitelist and
    short-circuit to the ``None`` sentinel that drives the 404.
    """

    model = LOOKUP_TABLE_MAP.get(table_name)
    if model is None:
        return None

    # Project ONLY the public fields (no ``id``) so the underlying SQL
    # mirrors the LookupRow schema. ``code`` / ``description_en`` /
    # ``description_lt`` / ``sort_order`` are all column names on the
    # uniform _LookupBase shape, so the same SELECT works for any of the
    # 13 tables.
    base = select(
        model.code.label("code"),
        model.description_en.label("description_en"),
        model.description_lt.label("description_lt"),
        model.sort_order.label("sort_order"),
    )

    # Default sort: alphabetical by ``code`` (per task description).
    # ``paginate_query`` only attaches ORDER BY when ``query.sort`` is set,
    # so we apply the default here BEFORE delegating — same pattern as
    # ``list_snapshots``.
    if query.sort is None:
        base = base.order_by(model.code)

    total_stmt = select(func.count()).select_from(base.subquery())
    total = (await session.execute(total_stmt)).scalar_one()

    paged = paginate_query(
        base,
        query,
        sortable={"code", "sort_order"},
        filterable=set(),
    )

    rows = (await session.execute(paged)).mappings().all()
    # Late import to avoid a circular dependency at module import time
    # (``schemas.py`` is pure-Pydantic and intentionally does NOT import
    # ``services.py``).
    from app.modules.vehicles.schemas import LookupRow as _LookupRow

    items = [_LookupRow.model_validate(dict(row)) for row in rows]
    return Page[_LookupRow](
        items=items,
        total=int(total or 0),
        page=query.page,
        page_size=query.page_size,
    )


def _psycopg_dsn_from_engine_url(url: Any) -> str:
    """Translate a SQLAlchemy ``URL`` (or its string form) into the plain
    ``postgresql://...`` DSN psycopg accepts.

    psycopg's ``AsyncConnection.connect`` rejects driver suffixes in the
    scheme (``postgresql+asyncpg://``, ``postgresql+psycopg://`` etc.).
    Stripping back to bare ``postgresql://`` preserves userinfo, host,
    port, dbname and querystring — same incantation the T01 prototype
    locked in (notes.md § "DSN-extraction pattern that worked").

    Accepts either a raw string or a SQLAlchemy ``URL`` (which renders
    via ``render_as_string(hide_password=False)`` so the password is
    preserved for the side-channel psycopg connection).
    """
    if hasattr(url, "render_as_string"):
        url_str = url.render_as_string(hide_password=False)
    else:
        url_str = str(url)
    for prefix in (
        "postgresql+asyncpg://",
        "postgresql+psycopg://",
        "postgresql+psycopg2://",
    ):
        if url_str.startswith(prefix):
            return "postgresql://" + url_str[len(prefix) :]
    return url_str


async def stream_ingest(
    session: AsyncSession,
    *,
    csv_path: Path,
    snapshot_date: date,
    batch_size: int = _DEFAULT_BATCH_SIZE,
    verify: bool = False,
    progress_interval: int = 50_000,
) -> ImportLogResult:
    """COPY-pipeline TP CSV ingest (REQ-COPY, REQ-INDEX, REQ-IDEM, REQ-VERIFY-OPT).

    Same public signature as :func:`stream_ingest_legacy` plus a new
    ``verify`` kwarg (REQ-VERIFY-OPT). Assembles the T04..T07 helpers
    into the production load pipeline:

    1. Insert an ``import_log`` row with ``status='running'`` and
       commit so it is durable even on early failures.
    2. Pre-pass: stream the CSV once on the SQLAlchemy session to
       resolve every distinct lookup-FK code via
       :func:`get_or_create_lookup` (cached per-run). Commit so the
       lookup IDs are visible to the upcoming psycopg transaction.
    3. Open a dedicated ``psycopg.AsyncConnection`` from the engine's
       DSN (translated from ``postgresql+asyncpg://`` to plain
       ``postgresql://`` for psycopg). Inside its transaction:

       a. :func:`_create_staging_table` — typed-match
          ``temp_vehicle_staging_<YYYY_MM_DD>`` with ``ON COMMIT DROP``.
       b. Stream the CSV again, build typed row dicts via
          :func:`_build_row_dict` using the pre-resolved lookup cache,
          stream them through :func:`_copy_rows_to_staging`.
       c. :func:`_apply_collision_count_to_staging` — single
          GROUP BY UPDATE on staging.
       d. :func:`_drop_indexes` — remove the 8 secondary indexes.
       e. ``try``: :func:`_insert_staging_into_target` — bulk INSERT
          with ON CONFLICT DO NOTHING (REQ-IDEM); record rowcount.
          ``finally``: :func:`_recreate_indexes` so the table never
          exits the run without its analytical indexes.
       f. Commit the psycopg transaction (staging auto-drops).

    4. Update ``import_log`` to ``status='succeeded'`` with the final
       counts and ``finished_at``; commit.
    5. If ``verify=True``: run :func:`_verify_collision_counts` on the
       live ``vehicle_snapshots`` (REQ-VERIFY-OPT). The helper is a
       SELECT-only divergence detector — it returns the number of rows
       whose stored ``soft_identity_collision_count`` differs from a
       fresh ``GROUP BY`` recomputation. If the count is ``> 0``, mark
       ``import_log`` ``failed`` with a single-line error summary and
       raise ``RuntimeError``.
    6. On any uncaught exception: roll back, mark ``import_log`` as
       ``failed`` with a single-line error summary, commit, re-raise.

    Memory: the CSV is streamed twice (once for lookup-FK pre-pass,
    once for COPY). The second pass uses the pre-resolved lookup cache
    so no DB round-trips run per row. Per-row state is bounded by a
    single typed dict.

    Parameters mirror :func:`stream_ingest_legacy` so call sites can
    swap between the two by name only. ``batch_size`` is retained for
    signature symmetry but is unused by the new pipeline (the COPY
    helper streams one row at a time via ``copy.write_row(...)``).
    """
    # Local-runtime imports keep the module-import time light — psycopg
    # is only loaded when an ingest runs, not on every API request.
    import psycopg as _psycopg

    started_at = datetime.now(tz=None).astimezone()  # tz-aware = local tz

    # --- Step 1: insert import_log running row + commit so it's durable.
    log = ImportLog(
        snapshot_date=snapshot_date,
        source_file_path=str(csv_path),
        status="running",
        started_at=started_at,
        row_count_in=0,
        row_count_loaded=0,
        row_count_skipped=0,
    )
    session.add(log)
    await session.flush()  # assigns log.id without yet committing
    log_id: int = log.id
    await session.commit()  # make the running row durable

    row_count_in = 0
    row_count_loaded = 0
    lookup_cache: dict[tuple[str, str], int] = {}

    try:
        # --- Step 2: pre-pass for lookup-FK upserts. This streams the CSV
        # once on the SQLAlchemy session so every distinct lookup code
        # is resolved (and inserted on first sight) BEFORE the psycopg
        # connection opens its transaction. The cache is reused for the
        # COPY pass so the hot loop has zero DB round-trips per row.
        with csv_path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for raw in reader:
                row_count_in += 1
                for src, model, _fk_col in LOOKUP_FIELD_MAP:
                    code_raw = raw.get(src, "")
                    if code_raw is None or code_raw.strip() == "":
                        continue
                    await get_or_create_lookup(
                        session, model, code_raw, cache=lookup_cache
                    )
        await session.commit()  # lookup rows visible to psycopg

        # --- Step 3: open a dedicated psycopg AsyncConnection from the
        # engine's DSN. The same DSN that backs the SQLAlchemy engine
        # works as long as the driver suffix is stripped. ``get_bind``
        # returns ``Engine | Connection`` (mypy); both expose ``.url``
        # via the underlying engine, but the union confuses mypy so we
        # walk through the ``Connection.engine`` accessor when needed.
        bind = session.get_bind()
        if hasattr(bind, "url"):
            engine_url: Any = bind.url
        else:
            engine_url = bind.engine.url  # type: ignore[union-attr]
        psycopg_dsn = _psycopg_dsn_from_engine_url(engine_url)

        # Build the column-order + column-types lists from the ORM
        # model — same source-of-truth as ``_staging_columns_ddl`` so
        # the COPY column list and ``set_types(...)`` stay in sync.
        column_order: list[str] = [c.name for c in VehicleSnapshot.__table__.columns]
        column_types: list[str] = [
            _sqlalchemy_to_psycopg_type(c) for c in VehicleSnapshot.__table__.columns
        ]

        # Snapshot prefix used by every REQ-PROGRESS log line.
        snapshot_prefix = f"[snapshot {snapshot_date.isoformat()}]"

        async def _row_stream():
            """Yield typed row dicts by re-streaming the CSV with the
            pre-resolved lookup cache. Lookup codes always hit the cache
            on the second pass (the pre-pass guaranteed it) so this loop
            performs zero DB round-trips per row.

            Emits a REQ-PROGRESS streaming-progress log every
            ``progress_interval`` rows so operators tailing
            ``vehicles.ingest_perf`` see the COPY phase advancing on a
            multi-million-row ingest.
            """
            streamed = 0
            with csv_path.open(encoding="utf-8-sig", newline="") as fh2:
                reader2 = csv.DictReader(fh2)
                for raw in reader2:
                    lookup_ids: dict[str, int | None] = {}
                    for src, model, fk_col in LOOKUP_FIELD_MAP:
                        code_raw = raw.get(src, "")
                        if code_raw is None or code_raw.strip() == "":
                            lookup_ids[fk_col] = None
                        else:
                            cache_key = (model.__tablename__, code_raw)
                            lookup_ids[fk_col] = lookup_cache.get(cache_key)
                    yield _build_row_dict(raw, snapshot_date, lookup_ids)
                    streamed += 1
                    if streamed % progress_interval == 0:
                        _PERF_LOGGER.info(
                            "%s phase=copy rows=%d",
                            snapshot_prefix,
                            streamed,
                        )

        async with await _psycopg.AsyncConnection.connect(psycopg_dsn) as psy_conn:
            # psycopg's default autocommit=False means the first
            # statement opens a tx — but be explicit so the contract
            # is visible to a reviewer (and so ON COMMIT DROP fires).
            async with psy_conn.cursor() as cur:
                await cur.execute("BEGIN")

            staging_table = await _create_staging_table(psy_conn, snapshot_date)

            await _copy_rows_to_staging(
                psy_conn,
                staging_table,
                _row_stream(),
                column_order=column_order,
                column_types=column_types,
            )

            # --- Phase: GROUP BY UPDATE on staging (REQ-PROGRESS marker).
            phase_start = time.monotonic()
            group_by_rowcount = await _apply_collision_count_to_staging(
                psy_conn, staging_table
            )
            _PERF_LOGGER.info(
                "%s phase=group_by rows=%d elapsed=%.2fs",
                snapshot_prefix,
                group_by_rowcount,
                time.monotonic() - phase_start,
            )

            # --- Phase: drop secondary indexes (REQ-PROGRESS marker).
            phase_start = time.monotonic()
            dropped = await _drop_indexes(psy_conn)
            _PERF_LOGGER.info(
                "%s phase=index_drop indexes=%d elapsed=%.2fs",
                snapshot_prefix,
                len(dropped),
                time.monotonic() - phase_start,
            )

            try:
                # --- Phase: INSERT staging → target (REQ-PROGRESS marker).
                phase_start = time.monotonic()
                row_count_loaded = await _insert_staging_into_target(
                    psy_conn, staging_table
                )
                _PERF_LOGGER.info(
                    "%s phase=insert_target rows=%d elapsed=%.2fs",
                    snapshot_prefix,
                    row_count_loaded,
                    time.monotonic() - phase_start,
                )
            finally:
                # Recreate even if the INSERT raised — the table must
                # never exit a run without its analytical indexes.
                # --- Phase: recreate secondary indexes (REQ-PROGRESS marker).
                phase_start = time.monotonic()
                recreated = await _recreate_indexes(psy_conn)
                _PERF_LOGGER.info(
                    "%s phase=index_recreate indexes=%d elapsed=%.2fs",
                    snapshot_prefix,
                    len(recreated),
                    time.monotonic() - phase_start,
                )

            await psy_conn.commit()  # staging auto-drops here

        # --- Step 4: finalise the import_log row.
        row_count_skipped = row_count_in - row_count_loaded
        finished_at = datetime.now(tz=None).astimezone()
        await session.execute(
            update(ImportLog)
            .where(ImportLog.id == log_id)
            .values(
                status="succeeded",
                finished_at=finished_at,
                row_count_in=row_count_in,
                row_count_loaded=row_count_loaded,
                row_count_skipped=row_count_skipped,
            )
        )
        await session.commit()

        # --- Step 5: optional --verify pass against the live table.
        # T09 refines T08's stub: the verifier is now a SELECT-only
        # divergence detector (:func:`_verify_collision_counts`) that
        # reports the number of rows whose stored
        # ``soft_identity_collision_count`` does NOT match the value
        # produced by a fresh ``GROUP BY soft_identity_hash`` over the
        # same snapshot. ``0`` = pipelines match (the new COPY pipeline
        # produced the same counts the legacy loader would have); ``> 0``
        # = pipeline divergence, in which case we mark the import_log
        # row ``failed`` and raise ``RuntimeError`` so the operator sees
        # the regression. Runs AFTER index recreation so the helper has
        # the ``ix_vehicle_snapshots_soft_id_snap`` composite index
        # available (per REQ-VERIFY-OPT acceptance line "after
        # ``stream_ingest`` commits and after index recreation
        # completes").
        if verify:
            divergent = await _verify_collision_counts(session, snapshot_date)
            if divergent > 0:
                # Mark the import_log row failed before raising so the
                # operator's audit trail captures the verify failure
                # even though the data is already committed (the
                # divergence indicates a pipeline bug, not corrupt data
                # — the data IS the source of truth here, the COPY
                # pipeline simply produced different collision counts
                # than the legacy loader would have).
                error_summary = (
                    f"verify failed: {divergent} rows have divergent collision counts"
                )
                finished_at = datetime.now(tz=None).astimezone()
                await session.execute(
                    update(ImportLog)
                    .where(ImportLog.id == log_id)
                    .values(
                        status="failed",
                        finished_at=finished_at,
                        error_summary=error_summary[:500],
                    )
                )
                await session.commit()
                raise RuntimeError(error_summary)

        _INGEST_LOGGER.info(
            "vehicles.ingest.succeeded snapshot_date=%s "
            "row_count_in=%d row_count_loaded=%d row_count_skipped=%d",
            snapshot_date,
            row_count_in,
            row_count_loaded,
            row_count_skipped,
        )
        # REQ-PROGRESS: end-of-run marker on the perf logger so an
        # operator tailing only ``vehicles.ingest_perf`` sees the full
        # phase sequence terminate cleanly.
        _PERF_LOGGER.info(
            "%s phase=succeeded rows_in=%d rows_loaded=%d rows_skipped=%d",
            snapshot_prefix,
            row_count_in,
            row_count_loaded,
            row_count_skipped,
        )

        return ImportLogResult(
            import_log_id=log_id,
            row_count_in=row_count_in,
            row_count_loaded=row_count_loaded,
            row_count_skipped=row_count_skipped,
        )

    except Exception as exc:
        # Single-line error summary (truncated for the import_log
        # column). Roll back the SA session so any in-flight UPDATE
        # to the log row is dropped, then UPDATE on a fresh tx so
        # the failed status survives.
        error_summary = f"{type(exc).__name__}: {exc}".replace("\n", " ")[:500]
        finished_at = datetime.now(tz=None).astimezone()
        await session.rollback()
        # The ``running`` row was committed in step 1, so it survives
        # the rollback above; an UPDATE works (no need to re-INSERT).
        try:
            await session.execute(
                update(ImportLog)
                .where(ImportLog.id == log_id)
                .values(
                    status="failed",
                    finished_at=finished_at,
                    row_count_in=row_count_in,
                    row_count_loaded=row_count_loaded,
                    row_count_skipped=row_count_in - row_count_loaded,
                    error_summary=error_summary,
                )
            )
            await session.commit()
        except Exception:  # pragma: no cover — defensive guard
            # If even the failed-write update can't commit, re-raise
            # the ORIGINAL exception so debugging surfaces the real
            # cause. Don't mask it with a session error.
            await session.rollback()

        # Reuse ``batch_size`` to avoid vulture flagging it (the
        # parameter is intentionally retained for signature symmetry
        # with the legacy loader; future tasks may consume it).
        _ = batch_size

        _INGEST_LOGGER.error(
            "vehicles.ingest.failed snapshot_date=%s error=%s",
            snapshot_date,
            error_summary,
        )
        raise


# ---------------------------------------------------------------------------
# dashboard-brand-model T02 — /brands + /models lookup-endpoint helpers
# (REQ-1 / REQ-2). Each helper is ONE ``select(...).group_by(...)``
# returning ``(value, count)`` tuples for the resolved snapshot. The
# helpers are append-only on this module so prior specs' exports stay
# stable; the route layer in routes.py wraps them in the standard
# empty-DB-404 + auth-guard pattern.
#
# Filter semantics (per spec REQ-1 / REQ-2 / REQ-9):
#
# * ``snapshot_date`` is the resolved (or explicitly-pinned) snapshot.
#   Lookup helpers do NOT default — the route layer resolves it via
#   ``resolve_snapshot_date`` and short-circuits with 404 when no
#   successful imports exist.
# * ``prefix`` is matched case-insensitively against the lookup column
#   (``ILIKE prefix || '%'``). Empty / None ``prefix`` skips the
#   predicate entirely.
# * ``limit`` is the row cap; defaults / caps are enforced by the route
#   handler's ``Query(...)`` constraints (the helpers trust the value).
# * ``/models`` requires at least one ``brand`` filter — the route
#   layer rejects an empty list with 422; the helper trusts that
#   ``brands`` is non-empty.
# * NULL ``MARKE`` / ``KOMERCINIS_PAV`` rows are EXCLUDED from the
#   distinct list (NULL is not a valid lookup value — a brand /  model
#   "NULL" would surface as a phantom autocomplete entry).
#
# Sort: ``ORDER BY LOWER(...)`` so the JSON ordering matches the
# autocomplete's case-insensitive display order without a second pass.
# Postgres uses ICU collation under the hood; ``LOWER()`` is the
# stable cross-platform substitute.


async def list_brands(
    session: AsyncSession,
    snapshot_date: date,
    *,
    prefix: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    """Return distinct ``MARKE`` values + counts for the given snapshot
    (``dashboard-brand-model`` REQ-1).

    SQL shape::

        SELECT marke, COUNT(*) AS count
          FROM vehicle_snapshots
         WHERE snapshot_date = :snapshot_date
           AND marke IS NOT NULL
           [AND marke ILIKE :prefix || '%']
         GROUP BY marke
         ORDER BY LOWER(marke)
         LIMIT :limit

    The ``ILIKE`` predicate matches case-insensitively (Postgres-native).
    Empty / None ``prefix`` skips the predicate entirely.

    Returns a list of ``{"brand": str, "count": int}`` dicts; the route
    layer wraps the result in :class:`BrandLookupResponse`.
    """

    stmt = (
        select(
            VehicleSnapshot.marke.label("brand"),
            func.count().label("count"),
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.marke.isnot(None))
    )

    if prefix:
        # ``ILIKE prefix || '%'`` — case-insensitive prefix match. The
        # route handler's ``Query(..., max_length=40)`` enforces the
        # length cap before this code runs.
        stmt = stmt.where(VehicleSnapshot.marke.ilike(f"{prefix}%"))

    stmt = (
        stmt.group_by(VehicleSnapshot.marke)
        .order_by(func.lower(VehicleSnapshot.marke))
        .limit(limit)
    )

    rows = (await session.execute(stmt)).mappings().all()
    return [{"brand": row["brand"], "count": int(row["count"])} for row in rows]


async def list_models(
    session: AsyncSession,
    snapshot_date: date,
    *,
    brands: list[str],
    prefix: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    """Return distinct ``(MARKE, KOMERCINIS_PAV)`` pairs + counts for the
    given brands (``dashboard-brand-model`` REQ-2).

    SQL shape::

        SELECT marke, komercinis_pav, COUNT(*) AS count
          FROM vehicle_snapshots
         WHERE snapshot_date = :snapshot_date
           AND marke IS NOT NULL
           AND komercinis_pav IS NOT NULL
           AND marke IN :brands
           [AND komercinis_pav ILIKE :prefix || '%']
         GROUP BY marke, komercinis_pav
         ORDER BY LOWER(marke), LOWER(komercinis_pav)
         LIMIT :limit

    The ``brands`` list is REQUIRED to be non-empty — the route handler
    rejects an empty list with 422 before this helper runs.

    Returns a list of ``{"brand": str, "model": str, "count": int}``
    dicts; the route layer wraps the result in
    :class:`ModelLookupResponse`.
    """

    stmt = (
        select(
            VehicleSnapshot.marke.label("brand"),
            VehicleSnapshot.komercinis_pav.label("model"),
            func.count().label("count"),
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(VehicleSnapshot.marke.isnot(None))
        .where(VehicleSnapshot.komercinis_pav.isnot(None))
        .where(VehicleSnapshot.marke.in_(brands))
    )

    if prefix:
        stmt = stmt.where(VehicleSnapshot.komercinis_pav.ilike(f"{prefix}%"))

    stmt = (
        stmt.group_by(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav)
        .order_by(
            func.lower(VehicleSnapshot.marke),
            func.lower(VehicleSnapshot.komercinis_pav),
        )
        .limit(limit)
    )

    rows = (await session.execute(stmt)).mappings().all()
    return [
        {"brand": row["brand"], "model": row["model"], "count": int(row["count"])}
        for row in rows
    ]


# ---------------------------------------------------------------------------
# dashboard-brand-model T07 — search_vehicles (REQ-8).
#
# Cursor-paginated (offset-keyed via Page[T] envelope) row search over
# vehicle_snapshots, narrowed by the 7-axis BrandModelFilters envelope.
# Projects 7 result-table columns + snapshot_date as VehicleSearchRow.
#
# Lookup-FK joins use ``sqlalchemy.orm.aliased(...)`` for the THREE lookup
# tables (degalai, apskritis, dae_statusas) that ALSO feature in
# _apply_brand_model_filters' EXISTS subqueries. Without aliases, the
# inner EXISTS would auto-correlate against our outer LEFT JOIN and
# SQLAlchemy strips its FROM clause → InvalidRequestError. T06's
# stats_by_region documented this gotcha verbatim — same fix applies
# here, but for THREE lookups (region/fuel/status) instead of one
# (region only). The vald_tipas FK is NOT projected onto the result row
# (not a search-result column per spec REQ-8) but the filter helper still
# references the unaliased ValdTipas via EXISTS — no aliasing needed
# because the outer SELECT does not reference ValdTipas at all.
#
# Strategy:
#   1. Build a base SELECT(VehicleSnapshot.snapshot_date, marke,
#      komercinis_pav, gamybos_metai, degalai_alias.code,
#      apskritis_alias.code, rida, dae_statusas_alias.code) with
#      LEFT JOINs to the three aliased lookup tables.
#   2. Apply ``WHERE snapshot_date = :snapshot_date``.
#   3. Decorate with ``_apply_brand_model_filters`` when the filter
#      envelope carries any populated axis (same has_filters predicate
#      pattern as T03..T06).
#   4. Compute ``total`` via ``COUNT(*)`` over a subquery wrap of the
#      filtered base SELECT.
#   5. Apply pagination + (whitelisted) sort via ``paginate_query``.
#      Filter whitelist on TableQuery is EMPTY — filters are owned by
#      BrandModelFilters, NOT TableQuery's bracket-keyed mechanism.
#   6. Materialise rows; convert to list[dict] for the route layer to
#      wrap in Page[VehicleSearchRow].


async def search_vehicles(
    session: AsyncSession,
    snapshot_date: date,
    filters: BrandModelFilters | None,
    query: TableQuery,
) -> Page[VehicleSearchRow]:
    """Cursor-paginated vehicle row search (REQ-8).

    Returns a :class:`Page` of :class:`VehicleSearchRow` items projected
    from ``vehicle_snapshots`` LEFT-joined to ``degalai`` / ``apskritis``
    / ``dae_statusas`` (the three lookup tables whose codes appear on
    the result row). The :class:`BrandModelFilters` envelope narrows the
    underlying SELECT BEFORE pagination is applied; ``query`` carries
    the standard pagination + sort knobs (:class:`TableQuery`).

    Sort whitelist (per spec REQ-8): ``{marke, komercinis_pav,
    gamybos_metai, rida}``. Default ordering (when ``query.sort`` is
    unset) is ``marke ASC, komercinis_pav ASC``. Filter whitelist on
    :class:`TableQuery` is EMPTY — filter inputs are explicit query
    params owned by this route via :class:`BrandModelFilters`, NOT the
    generic ``filter[<col>]=<v>`` mechanism.

    Empty-filter / empty-result behaviour: when the filter envelope
    excludes every row, the function returns a :class:`Page` with
    ``items=[]`` and ``total=0`` — distinct from the empty-DB-404
    contract, which the route layer handles BEFORE delegating here.
    """

    # Late imports — avoid circular dependency with schemas.py and keep
    # this module's top-of-file import group focused on the ingest path.
    from sqlalchemy.orm import aliased

    from app.modules.vehicles.filters import _apply_brand_model_filters
    from app.modules.vehicles.schemas import VehicleSearchRow as _VehicleSearchRow

    # Alias the THREE lookup tables that ALSO feature in
    # ``_apply_brand_model_filters``'s EXISTS subqueries (degalai / apskritis
    # / dae_statusas). Without the alias, SQLAlchemy auto-correlates the
    # inner EXISTS reference against our outer LEFT JOIN and emits
    # ``InvalidRequestError: Select statement returned no FROM clauses``.
    # Mirrors T06's stats_by_region fix verbatim — the alias decouples
    # outer projection / GROUP BY from the EXISTS subquery's FROM list.
    degalai_outer = aliased(Degalai)
    apskritis_outer = aliased(Apskritis)
    dae_statusas_outer = aliased(DaeStatusas)

    base = (
        select(
            VehicleSnapshot.snapshot_date.label("snapshot_date"),
            VehicleSnapshot.marke.label("marke"),
            VehicleSnapshot.komercinis_pav.label("komercinis_pav"),
            VehicleSnapshot.gamybos_metai.label("gamybos_metai"),
            degalai_outer.code.label("degalai_code"),
            apskritis_outer.code.label("apskritis_code"),
            VehicleSnapshot.rida.label("rida"),
            dae_statusas_outer.code.label("dae_statusas_code"),
        )
        .select_from(VehicleSnapshot)
        .outerjoin(degalai_outer, VehicleSnapshot.degalai_id == degalai_outer.id)
        .outerjoin(apskritis_outer, VehicleSnapshot.apskritis_id == apskritis_outer.id)
        .outerjoin(
            dae_statusas_outer,
            VehicleSnapshot.dae_statusas_id == dae_statusas_outer.id,
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )

    if filters is not None:
        # Same cast pattern as T03/T04/T05/T06 — the filter helper is
        # annotated with ``Select[tuple[VehicleSnapshot]]``; our SELECT
        # projects 8 columns. The runtime contract (``stmt.where(...)``)
        # is generic, so the cast is documentation-only — it does not
        # weaken the helper for other callers. filters.py is OUT of T07
        # boundary so its annotation is NOT widened here.
        base = cast(
            "Select[tuple[Any, ...]]",
            _apply_brand_model_filters(
                cast("Select[tuple[VehicleSnapshot]]", base),
                filters,
            ),
        )

    # ``total`` over the FILTERED base SELECT — wrap in a subquery so the
    # WHERE / EXISTS clauses survive the COUNT(*).
    total_stmt = select(func.count()).select_from(base.subquery())
    total = (await session.execute(total_stmt)).scalar_one()

    # Default sort: ``marke ASC, komercinis_pav ASC`` (per spec REQ-8) —
    # only applied when ``query.sort`` is unset; ``paginate_query`` then
    # appends LIMIT/OFFSET correctly without re-applying ORDER BY.
    if query.sort is None:
        base = base.order_by(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav)

    paged = paginate_query(
        base,
        query,
        sortable={"marke", "komercinis_pav", "gamybos_metai", "rida"},
        filterable=set(),
    )

    rows = (await session.execute(paged)).mappings().all()
    items = [_VehicleSearchRow.model_validate(dict(row)) for row in rows]

    return Page[_VehicleSearchRow](
        items=items,
        total=int(total or 0),
        page=query.page,
        page_size=query.page_size,
    )


# ---------------------------------------------------------------------------
# dashboard-import-origins T03 — /stats/by-origin (REQ-1).
# ---------------------------------------------------------------------------
#
# Top-:data:`TOP_N_ORIGIN_BAR` (15) named ``KILMES_SALIS`` codes by count
# desc, followed by an ``"Other"`` rollup of the long tail and a final
# ``"Unknown"`` entry for rows with NULL or empty ``KILMES_SALIS``. Empty
# ``KILMES_SALIS`` values are normalised to NULL at ingest time
# (:func:`_str_or_none`) so the GROUP BY only ever sees a NULL bucket.
#
# Single round-trip: one ``SELECT kilmes_salis, COUNT(*) FROM
# vehicle_snapshots WHERE snapshot_date = :d GROUP BY kilmes_salis
# ORDER BY count DESC, kilmes_salis`` query. The top-15 + ``Other`` +
# ``Unknown`` rollup runs in Python after the round-trip — same shape as
# :func:`stats.stats_by_body_type` (dashboard-age-mileage T07).
#
# When the resolved snapshot has zero matching rows (e.g. an explicit
# non-existent ``snapshot_date`` query param), the GROUP BY yields no
# rows and the function returns an empty list — neither ``Other`` nor
# ``Unknown`` is appended unless they would carry a positive count
# (matching REQ-1's "rows beyond top-15 → Other" / "NULL/empty → Unknown"
# wording: a zero-count bucket has nothing to roll up).


async def stats_by_origin(
    session: AsyncSession,
    snapshot_date: date,
) -> StatsByOrigin:
    """Per-``KILMES_SALIS`` counts (top-15 + ``Other`` + ``Unknown``) for
    ``snapshot_date`` (REQ-1).

    Returns a :class:`StatsByOrigin` envelope wrapping a list of
    :class:`OriginStatItem` rows shaped as:

    * Up to 15 named entries — the top 15 distinct ``KILMES_SALIS``
      values sorted by ``count`` desc (ties broken by code ascending so
      the response is deterministic).
    * Then an optional ``{"kilmes_salis_code": "Other", "count": N}``
      rolling up every named code beyond the top 15. OMITTED when ≤15
      distinct named codes match (the rolled-up sum would be zero).
    * Then an optional final ``{"kilmes_salis_code": "Unknown",
      "count": N}`` for rows with NULL ``KILMES_SALIS``. OMITTED when
      zero (REQ-1's "trailing Unknown only when present" semantic).

    Single round-trip: one ``SELECT kilmes_salis, COUNT(*) FROM
    vehicle_snapshots WHERE snapshot_date = :d GROUP BY kilmes_salis
    ORDER BY count DESC, kilmes_salis`` query. The top-15 + ``Other``
    rollup logic runs in Python after the round-trip — same shape as
    :func:`stats.stats_by_body_type` (dashboard-age-mileage T07).
    """

    # Local import keeps the schemas module out of the ingest hot path
    # while still giving the route handler a typed envelope to return.
    from app.modules.vehicles.schemas import OriginStatItem, StatsByOrigin

    row_count_col = func.count().label("row_count")
    bucket_col = VehicleSnapshot.kilmes_salis
    stmt = (
        select(bucket_col.label("bucket"), row_count_col)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_col)
        .order_by(desc(row_count_col), bucket_col)
    )

    result = await session.execute(stmt)
    rows = result.all()

    # Split NULL-bucket row out so the ``Unknown`` entry can be appended
    # last regardless of where it sorted in the SQL ORDER BY (NULL
    # ordering is backend-dependent — Postgres puts NULLs last under
    # DESC by default, SQLite puts them first; do the split in Python so
    # we don't depend on either behaviour). Empty-string ``KILMES_SALIS``
    # is normalised to NULL at ingest time (see :func:`_str_or_none`).
    named_rows: list[tuple[str, int]] = []
    unknown_count: int = 0
    for row in rows:
        bucket = row.bucket
        count = int(row.row_count or 0)
        if bucket is None or bucket == "":
            unknown_count += count
        else:
            named_rows.append((bucket, count))

    items: list[OriginStatItem] = []
    top = named_rows[:TOP_N_ORIGIN_BAR]
    tail = named_rows[TOP_N_ORIGIN_BAR:]
    items.extend(
        OriginStatItem(kilmes_salis_code=code, count=count) for code, count in top
    )
    if tail:
        items.append(
            OriginStatItem(
                kilmes_salis_code="Other",
                count=sum(count for _, count in tail),
            )
        )
    if unknown_count > 0:
        items.append(OriginStatItem(kilmes_salis_code="Unknown", count=unknown_count))
    return StatsByOrigin(snapshot_date=snapshot_date, items=items)


# ---------------------------------------------------------------------------
# dashboard-import-origins T04 — /stats/origin-by-year (REQ-2).
# ---------------------------------------------------------------------------
#
# Stacked-area-friendly per-year breakdown of the top-:data:`TOP_N_ORIGIN_AREA`
# (5) ``KILMES_SALIS`` codes over a fixed inclusive 20-year window
# ``[snapshot_year - ORIGIN_BY_YEAR_WINDOW, snapshot_year]`` (21 entries).
# Two SQL round-trips:
#
#   1. CTE-style ``GROUP BY kilmes_salis`` over the window picks the top-5
#      codes by total count (ties broken by code asc — same rule as the
#      REQ-1 top-15 sort, deterministic even when several codes tie).
#   2. ``GROUP BY EXTRACT(YEAR FROM pirm_reg_data_lt), kilmes_salis`` over
#      the same window, partitioning rows into top-5 + ``Other``.
#
# Rows with NULL ``pirm_reg_data_lt`` are excluded entirely (no year). Rows
# whose ``KILMES_SALIS`` falls outside the top-5 — including NULL/empty —
# roll into ``Other`` per year. The Python post-step pads every year in the
# window with a full top-5 + ``Other`` key set so the stacked-area renders
# stably even when a year has zero rows for every series.


async def stats_origin_by_year(
    session: AsyncSession,
    snapshot_date: date,
) -> StatsOriginByYear:
    """Per-year top-5 ``KILMES_SALIS`` counts + ``Other`` over the inclusive
    20-year window ``[snapshot_year - 20, snapshot_year]`` (REQ-2).

    Returns a :class:`StatsOriginByYear` envelope with ``top_origins`` (the
    5 globally top codes by total count over the window, ties broken by
    code asc) and ``items`` (one entry per year in the window — exactly 21
    entries). Each year's ``counts`` mapping has a stable key set: the 5
    top codes plus the literal key ``"Other"``. Years with zero rows for
    every series still appear with an all-zero mapping.

    Two SQL round-trips: (1) top-5 picker over the window, (2) per-(year,
    code) GROUP BY over the same window. The Python post-step buckets
    out-of-top-5 codes (including NULL/empty ``KILMES_SALIS``) into
    ``Other`` per year and pads zero-count years.
    """

    # Local import keeps the schemas module out of the ingest hot path
    # while still giving the route handler a typed envelope to return.
    from app.modules.vehicles.schemas import OriginByYearItem, StatsOriginByYear

    snapshot_year = snapshot_date.year
    window_start = snapshot_year - ORIGIN_BY_YEAR_WINDOW
    window_end = snapshot_year

    # ``EXTRACT(YEAR FROM date)`` returns a numeric in Postgres; cast to
    # Integer so the GROUP-BY label round-trips as a Python int and so the
    # WHERE clause comparisons against ``window_start`` / ``window_end``
    # don't need implicit numeric coercion. (Same pattern as
    # :func:`stats.stats_ev_adoption_by_year`.)
    reg_year_col = (
        func.extract("year", VehicleSnapshot.pirm_reg_data_lt)
        .cast(Integer)
        .label("reg_year")
    )

    # Step 1 — pick the top-5 ``KILMES_SALIS`` codes by total count over
    # the window. Excludes NULL/empty ``KILMES_SALIS`` (those roll into
    # ``Other`` later) AND NULL ``pirm_reg_data_lt`` (no year bucket).
    top_picker = (
        select(
            VehicleSnapshot.kilmes_salis.label("code"),
            func.count().label("total"),
        )
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.pirm_reg_data_lt.is_not(None),
            VehicleSnapshot.kilmes_salis.is_not(None),
            VehicleSnapshot.kilmes_salis != "",
            reg_year_col >= window_start,
            reg_year_col <= window_end,
        )
        .group_by(VehicleSnapshot.kilmes_salis)
        # Ties broken by code asc for determinism (matches REQ-1 ordering).
        .order_by(desc(func.count()), VehicleSnapshot.kilmes_salis)
        .limit(TOP_N_ORIGIN_AREA)
    )
    top_rows = (await session.execute(top_picker)).all()
    top_origins: list[str] = [str(row.code) for row in top_rows]
    top_set: frozenset[str] = frozenset(top_origins)

    # Step 2 — per-(year, code) counts over the same window. NULL
    # ``pirm_reg_data_lt`` excluded; NULL/empty ``kilmes_salis`` retained
    # so the ``Other`` bucket aggregates them too.
    per_year_stmt = (
        select(
            reg_year_col,
            VehicleSnapshot.kilmes_salis.label("code"),
            func.count().label("row_count"),
        )
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.pirm_reg_data_lt.is_not(None),
            reg_year_col >= window_start,
            reg_year_col <= window_end,
        )
        .group_by(reg_year_col, VehicleSnapshot.kilmes_salis)
    )
    per_year_rows = (await session.execute(per_year_stmt)).all()

    # Initialise every year in the window with the full key set at zero so
    # ``Other`` and missing top-5 codes are deterministic.
    counts_by_year: dict[int, dict[str, int]] = {}
    for year in range(window_start, window_end + 1):
        cell: dict[str, int] = dict.fromkeys(top_origins, 0)
        cell["Other"] = 0
        counts_by_year[year] = cell

    for row in per_year_rows:
        year_int = int(row.reg_year)
        # Defensive: ignore years that drift outside the window (the WHERE
        # clause should already prevent this; belt-and-braces).
        if year_int not in counts_by_year:
            continue
        code = row.code
        is_top = code is not None and code != "" and code in top_set
        bucket = code if is_top else "Other"
        counts_by_year[year_int][bucket] += int(row.row_count or 0)

    items = [
        OriginByYearItem(year=year, counts=counts_by_year[year])
        for year in range(window_start, window_end + 1)
    ]
    return StatsOriginByYear(
        snapshot_date=snapshot_date,
        top_origins=top_origins,
        items=items,
    )


# ---------------------------------------------------------------------------
# dashboard-import-origins T05 — /stats/origin-by-county (REQ-3).
# ---------------------------------------------------------------------------
#
# Heatmap-friendly origin x county matrix. Top-:data:`TOP_N_ORIGIN_HEATMAP`
# (10) ``KILMES_SALIS`` codes globally x all ``APSKRITIS`` codes present in
# the snapshot (≤ 10 in production; 10 lookup buckets total).
#
# Two SQL round-trips:
#
#   1. Top-10 ``KILMES_SALIS`` picker (count desc, code asc tiebreak — same
#      determinism rule as REQ-1 / REQ-2). Excludes NULL/empty
#      ``KILMES_SALIS`` (no Unknown bucket in the heatmap per REQ-3).
#   2. ``GROUP BY apskritis_id, kilmes_salis`` filtered to the top-10 set,
#      LEFT JOIN against :class:`Apskritis` for the EN description. Rows
#      with NULL ``apskritis_id`` (no county FK) drop out — the heatmap
#      only shows rows whose county AND origin are both known.
#
# Unlike REQ-1 / REQ-2 there is no ``Other`` rollup column — origins
# outside the top-10 are dropped entirely from the response per REQ-3
# ("origins outside top-10 absent"). Cells with count == 0 MAY be omitted
# (the GROUP BY simply produces no row for them).


async def stats_origin_by_county(
    session: AsyncSession,
    snapshot_date: date,
) -> StatsOriginByCounty:
    """Top-10 ``KILMES_SALIS`` x ``APSKRITIS`` heatmap for ``snapshot_date``
    (REQ-3).

    Returns a :class:`StatsOriginByCounty` envelope with ``top_origins``
    (the 10 globally top codes by total count, ties broken by code asc),
    ``counties`` (one entry per ``APSKRITIS`` code present in the
    snapshot — joined to :class:`Apskritis` for the EN description), and
    ``items`` (one entry per non-zero (county, top-origin) cell).

    Origins outside the top-10 are excluded entirely (no ``Other``
    column in the heatmap). NULL/empty ``KILMES_SALIS`` rows are also
    excluded — the top-10 picker filters them out and the main GROUP BY
    is restricted to the picker's set. Cells with ``count == 0`` are
    omitted from ``items``; the frontend treats absence as zero.

    Two round-trips: (1) top-10 picker, (2) per-(county, origin) GROUP BY
    LEFT JOINed against :class:`Apskritis`.
    """

    # Local imports keep the schemas module out of the ingest hot path
    # while still giving the route handler typed envelopes to return.
    from app.modules.vehicles.schemas import (
        OriginByCountyCounty,
        OriginByCountyItem,
        StatsOriginByCounty,
    )

    # Step 1 — pick the top-10 ``KILMES_SALIS`` codes by total count over
    # the snapshot. Excludes NULL/empty ``KILMES_SALIS`` (no Unknown
    # bucket in the heatmap per REQ-3).
    top_picker = (
        select(
            VehicleSnapshot.kilmes_salis.label("code"),
            func.count().label("total"),
        )
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.kilmes_salis.is_not(None),
            VehicleSnapshot.kilmes_salis != "",
        )
        .group_by(VehicleSnapshot.kilmes_salis)
        # Ties broken by code asc for determinism (matches REQ-1 / REQ-2).
        .order_by(desc(func.count()), VehicleSnapshot.kilmes_salis)
        .limit(TOP_N_ORIGIN_HEATMAP)
    )
    top_rows = (await session.execute(top_picker)).all()
    top_origins: list[str] = [str(row.code) for row in top_rows]

    # If the snapshot has zero rows, both ``top_origins`` and the cell
    # GROUP BY come up empty — return the empty envelope. Mirrors the
    # explicit-non-existent-snapshot semantic from REQ-1 / REQ-2.
    if not top_origins:
        return StatsOriginByCounty(
            snapshot_date=snapshot_date,
            top_origins=[],
            counties=[],
            items=[],
        )

    # Step 2a — non-zero cells: GROUP BY (apskritis_code, kilmes_salis)
    # filtered to the top-10 origin set. INNER JOIN against
    # :class:`Apskritis` so rows with NULL ``apskritis_id`` drop out (the
    # heatmap only renders cells whose county is known).
    cell_stmt = (
        select(
            Apskritis.code.label("apskritis_code"),
            Apskritis.description_en.label("apskritis_description_en"),
            VehicleSnapshot.kilmes_salis.label("kilmes_salis_code"),
            func.count().label("row_count"),
        )
        .join(Apskritis, VehicleSnapshot.apskritis_id == Apskritis.id)
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.kilmes_salis.in_(top_origins),
        )
        .group_by(
            Apskritis.code,
            Apskritis.description_en,
            VehicleSnapshot.kilmes_salis,
        )
        .order_by(Apskritis.code, VehicleSnapshot.kilmes_salis)
    )
    cell_rows = (await session.execute(cell_stmt)).all()

    # Step 2b — counties present in the snapshot. We need this even for
    # counties that have ZERO rows in the top-10 cell set (the heatmap
    # still renders the row label, just with all-zero cells). Independent
    # GROUP BY against :class:`Apskritis` so the response carries every
    # county present in the snapshot — not just the ones with a top-10
    # origin row.
    county_stmt = (
        select(
            Apskritis.code.label("apskritis_code"),
            Apskritis.description_en.label("apskritis_description_en"),
        )
        .join(VehicleSnapshot, VehicleSnapshot.apskritis_id == Apskritis.id)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(Apskritis.code, Apskritis.description_en)
        .order_by(Apskritis.code)
    )
    county_rows = (await session.execute(county_stmt)).all()
    counties = [
        OriginByCountyCounty(
            apskritis_code=str(row.apskritis_code),
            apskritis_description_en=row.apskritis_description_en,
        )
        for row in county_rows
    ]

    items = [
        OriginByCountyItem(
            apskritis_code=str(row.apskritis_code),
            kilmes_salis_code=str(row.kilmes_salis_code),
            count=int(row.row_count or 0),
        )
        for row in cell_rows
    ]

    return StatsOriginByCounty(
        snapshot_date=snapshot_date,
        top_origins=top_origins,
        counties=counties,
        items=items,
    )


# ---------------------------------------------------------------------------
# dashboard-import-origins T06 — /stats/brand-by-origin (REQ-4).
# ---------------------------------------------------------------------------
#
# Per-brand origin breakdown for the top-:data:`TOP_N_BRAND` (10) brands x
# top-:data:`TOP_N_ORIGIN_AREA` (5) ``KILMES_SALIS`` codes + ``Other`` per
# brand. Three SQL round-trips (each a single ``GROUP BY``):
#
#   1. Top-10 brand picker over the snapshot (count desc, code asc tiebreak).
#      ``MARKE`` rows that are NULL/empty are excluded; ``Nuasmeninta`` is
#      pass-through (matches fleet-overview-dashboard decision 3).
#   2. Top-5 ``KILMES_SALIS`` picker globally over the same snapshot
#      (NULL/empty excluded — those roll into ``Other`` per brand).
#   3. Per-(marke, kilmes_salis) GROUP BY filtered to the top-10 brand set;
#      origins outside the top-5 (incl. NULL/empty) bucket into ``Other``
#      in the Python rollup.
#
# Result is sorted by ``total`` desc; ties broken by code asc (matches the
# top-10 picker order).


async def stats_brand_by_origin(
    session: AsyncSession,
    snapshot_date: date,
) -> StatsBrandByOrigin:
    """Per-brand top-5 ``KILMES_SALIS`` counts + ``Other`` for the top-10
    brands at ``snapshot_date`` (REQ-4).

    Returns a :class:`StatsBrandByOrigin` envelope with ``top_origins`` (the
    5 globally top codes by total count over the snapshot, ties broken by
    code asc) and ``items`` (one entry per top-10 brand). Each item's
    ``counts`` mapping has a stable key set: the 5 top origin codes plus
    the literal key ``"Other"``. ``Other`` aggregates everything outside
    the top-5 INCLUDING NULL/empty ``KILMES_SALIS``. Per-brand sums equal
    ``total``.

    ``MARKE`` rows that are NULL/empty are excluded from the brand picker;
    ``Nuasmeninta`` is pass-through (REQ-4 acceptance — consistent with
    fleet-overview-dashboard decision 3).

    Three SQL round-trips: (1) top-10 brand picker, (2) top-5 origin
    picker, (3) per-(marke, kilmes_salis) GROUP BY. The Python
    post-step buckets out-of-top-5 codes (including NULL/empty
    ``KILMES_SALIS``) into ``Other`` per brand and pads zero-count cells.
    """

    # Local imports keep the schemas module out of the ingest hot path
    # while still giving the route handler typed envelopes to return.
    from app.modules.vehicles.schemas import (
        BrandByOriginItem,
        StatsBrandByOrigin,
    )

    # Step 1 — pick the top-10 ``MARKE`` codes by total count over the
    # snapshot. Excludes NULL/empty ``MARKE`` (no useful brand bucket);
    # ``Nuasmeninta`` is pass-through.
    brand_picker = (
        select(
            VehicleSnapshot.marke.label("code"),
            func.count().label("total"),
        )
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.marke.is_not(None),
            VehicleSnapshot.marke != "",
        )
        .group_by(VehicleSnapshot.marke)
        # Ties broken by code asc for determinism (matches REQ-1 / REQ-2).
        .order_by(desc(func.count()), VehicleSnapshot.marke)
        .limit(TOP_N_BRAND)
    )
    brand_rows = (await session.execute(brand_picker)).all()
    top_brands: list[str] = [str(row.code) for row in brand_rows]
    brand_totals: dict[str, int] = {
        str(row.code): int(row.total or 0) for row in brand_rows
    }

    # Step 2 — pick the top-5 ``KILMES_SALIS`` codes globally over the
    # snapshot (NULL/empty excluded — those roll into ``Other`` later).
    origin_picker = (
        select(
            VehicleSnapshot.kilmes_salis.label("code"),
            func.count().label("total"),
        )
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.kilmes_salis.is_not(None),
            VehicleSnapshot.kilmes_salis != "",
        )
        .group_by(VehicleSnapshot.kilmes_salis)
        .order_by(desc(func.count()), VehicleSnapshot.kilmes_salis)
        .limit(TOP_N_ORIGIN_AREA)
    )
    origin_rows = (await session.execute(origin_picker)).all()
    top_origins: list[str] = [str(row.code) for row in origin_rows]
    top_origin_set: frozenset[str] = frozenset(top_origins)

    # Empty snapshot → return empty envelope (no rows for either picker).
    if not top_brands:
        return StatsBrandByOrigin(
            snapshot_date=snapshot_date,
            top_origins=top_origins,
            items=[],
        )

    # Step 3 — per-(marke, kilmes_salis) GROUP BY filtered to the top-10
    # brand set. NULL/empty ``KILMES_SALIS`` retained so ``Other`` picks
    # them up in the Python rollup.
    cell_stmt = (
        select(
            VehicleSnapshot.marke.label("marke"),
            VehicleSnapshot.kilmes_salis.label("kilmes_salis"),
            func.count().label("row_count"),
        )
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.marke.in_(top_brands),
        )
        .group_by(VehicleSnapshot.marke, VehicleSnapshot.kilmes_salis)
    )
    cell_rows = (await session.execute(cell_stmt)).all()

    # Initialise every brand with the full key set at zero so ``Other``
    # and missing top-5 origins are deterministic.
    counts_by_brand: dict[str, dict[str, int]] = {}
    for brand in top_brands:
        cell: dict[str, int] = dict.fromkeys(top_origins, 0)
        cell["Other"] = 0
        counts_by_brand[brand] = cell

    for row in cell_rows:
        brand = str(row.marke)
        if brand not in counts_by_brand:
            # Defensive: filter should already prevent this; belt-and-braces.
            continue
        origin_code = row.kilmes_salis
        is_top = (
            origin_code is not None
            and origin_code != ""
            and origin_code in top_origin_set
        )
        bucket = origin_code if is_top else "Other"
        counts_by_brand[brand][bucket] += int(row.row_count or 0)

    # Build items sorted by ``total`` desc (preserves the brand-picker
    # order which already respects count desc, code asc).
    items = [
        BrandByOriginItem(
            marke_code=brand,
            total=brand_totals[brand],
            counts=counts_by_brand[brand],
        )
        for brand in top_brands
    ]
    return StatsBrandByOrigin(
        snapshot_date=snapshot_date,
        top_origins=top_origins,
        items=items,
    )


# ---------------------------------------------------------------------------
# dashboard-import-origins T07 — /stats/avg-age-by-origin (REQ-5).
# ---------------------------------------------------------------------------
#
# Mean ``vehicle_age_years`` per ``KILMES_SALIS`` for the top-:data:`TOP_N_ORIGIN_HEATMAP`
# (10) origins by row count over the snapshot. The picker mirrors REQ-3 /
# REQ-4: count desc, code asc tie-break, NULL/empty ``KILMES_SALIS``
# excluded entirely (Unknown is meaningless for an age-by-origin chart per
# REQ-5).
#
# Single SQL: ``GROUP BY KILMES_SALIS`` with ``COUNT(*)`` and
# ``AVG(vehicle_age_years) FILTER (WHERE vehicle_age_years IS NOT NULL)``.
# Rows where ``vehicle_age_years`` is NULL are excluded from the mean but
# remain counted in ``count``. Origins where every contributing row has
# NULL ``vehicle_age_years`` return ``avg_age_years=None`` (the FILTERed
# ``AVG`` returns NULL when the filter set is empty). The mean is rounded
# to 1 decimal place in Python after the SQL roundtrip.


async def stats_avg_age_by_origin(
    session: AsyncSession,
    snapshot_date: date,
) -> StatsAvgAgeByOrigin:
    """Top-10 ``KILMES_SALIS`` origins by count with mean ``vehicle_age_years``
    rounded to 1dp (REQ-5).

    Returns a :class:`StatsAvgAgeByOrigin` envelope with ``items`` containing
    up to 10 entries (the top-10 origins by row count, ties broken by code
    asc), sorted by ``count`` desc. NULL/empty ``KILMES_SALIS`` is excluded
    entirely (Unknown is meaningless for an age-by-origin chart).

    ``avg_age_years`` is ``AVG(vehicle_age_years)`` rounded to 1 decimal
    place; rows with NULL ``vehicle_age_years`` are excluded from the mean
    but counted in ``count``. Origins where every contributing row has NULL
    ``vehicle_age_years`` return ``avg_age_years=None``.

    Single SQL ``GROUP BY`` over ``vehicle_snapshots``; ``LIMIT 10``
    server-side. No Python rollup beyond rounding + envelope construction.
    """

    # Local import keeps the schemas module out of the ingest hot path.
    from app.modules.vehicles.schemas import (
        AvgAgeByOriginItem,
        StatsAvgAgeByOrigin,
    )

    # Single SQL: GROUP BY KILMES_SALIS with COUNT and FILTERed AVG.
    # NULL/empty KILMES_SALIS excluded; ordered by count desc + code asc
    # for deterministic tie-break (matches REQ-3 / REQ-4 picker contract).
    stmt = (
        select(
            VehicleSnapshot.kilmes_salis.label("code"),
            func.count().label("row_count"),
            func.avg(VehicleSnapshot.vehicle_age_years)
            .filter(VehicleSnapshot.vehicle_age_years.is_not(None))
            .label("avg_age"),
        )
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.kilmes_salis.is_not(None),
            VehicleSnapshot.kilmes_salis != "",
        )
        .group_by(VehicleSnapshot.kilmes_salis)
        .order_by(desc(func.count()), VehicleSnapshot.kilmes_salis)
        .limit(TOP_N_ORIGIN_HEATMAP)
    )
    rows = (await session.execute(stmt)).all()

    items = [
        AvgAgeByOriginItem(
            kilmes_salis_code=str(row.code),
            count=int(row.row_count or 0),
            avg_age_years=(
                round(float(row.avg_age), 1) if row.avg_age is not None else None
            ),
        )
        for row in rows
    ]
    return StatsAvgAgeByOrigin(snapshot_date=snapshot_date, items=items)


# ---------------------------------------------------------------------------
# dashboard-import-origins T08 — /stats/origin-bloc-breakdown (REQ-6).
# polish-data-quality T06 — Domestic CASE rewrite per ADR-0025 (REQ-4).
# ---------------------------------------------------------------------------
#
# 4-bucket geopolitical-bloc rollup for the donut chart. The bucket
# assignment is owned by :func:`_classify_origin_bloc` (single source of
# truth for the rule across this and any future caller). The Python
# post-step pads any missing bucket with ``count=0`` so the response
# always carries all 4 entries in the fixed order Domestic / EU / Non-EU
# / Unknown — the donut renders a stable 4-slice layout even when (e.g.)
# every row is Domestic.

_BLOC_ORDER: tuple[str, ...] = ("Domestic", "EU", "Non-EU", "Unknown")


def _classify_origin_bloc():  # type: ignore[no-untyped-def]
    """Single-source-of-truth 4-bucket bloc CASE expression (ADR-0025).

    Returns the SQLAlchemy ``case(...).label("bucket")`` expression that
    projects each ``vehicle_snapshots`` row into one of the four bloc
    bucket names per the ``polish-data-quality`` REQ-4 decision tree
    (ADR-0025 Decisions 1 + 4):

    Decision tree (evaluated top-down):

    * ``Domestic``: ``PIRM_REG_DATA_LT IS NOT NULL``
      AND (``PIRM_REG_DATA IS NULL`` OR ``PIRM_REG_DATA = PIRM_REG_DATA_LT``)
      AND (``KILMES_SALIS IS NULL`` OR ``KILMES_SALIS = ''``).
      A truly Lithuanian-first-registered car: LT-side reg date exists,
      no contradicting foreign reg, no foreign-origin signal.
    * ``EU``: ``KILMES_SALIS IN <EU_MEMBER_ISO3>``. The 26 EU member-state
      ISO-3 codes (LTU excluded — see ``EU_MEMBER_ISO3`` comment).
    * ``Non-EU``: ``KILMES_SALIS IS NOT NULL AND KILMES_SALIS != ''``.
      Catches every named foreign origin that is not in the EU set,
      INCLUDING the bare ``'LTU'`` passthrough per Decision 4: a row
      with ``KILMES_SALIS='LTU'`` and no ``PIRM_REG_DATA_LT`` cannot
      be asserted as Domestic, so it falls through to Non-EU.
    * ``Unknown``: residual (else_). The Domestic predicate failed
      AND ``KILMES_SALIS`` is NULL/empty.

    Pure SQL builder — references ``VehicleSnapshot.*`` columns directly,
    takes no arguments. Wave-2 callers can reuse this helper to keep the
    rule defined in exactly ONE place.
    """
    return case(
        (
            (VehicleSnapshot.pirm_reg_data_lt.is_not(None))
            & (
                (VehicleSnapshot.pirm_reg_data.is_(None))
                | (VehicleSnapshot.pirm_reg_data == VehicleSnapshot.pirm_reg_data_lt)
            )
            & (
                (VehicleSnapshot.kilmes_salis.is_(None))
                | (VehicleSnapshot.kilmes_salis == "")
            ),
            "Domestic",
        ),
        (VehicleSnapshot.kilmes_salis.in_(EU_MEMBER_ISO3), "EU"),
        (
            (VehicleSnapshot.kilmes_salis.is_not(None))
            & (VehicleSnapshot.kilmes_salis != ""),
            "Non-EU",
        ),
        else_="Unknown",
    ).label("bucket")


async def stats_origin_bloc_breakdown(
    session: AsyncSession,
    snapshot_date: date,
) -> StatsOriginBlocBreakdown:
    """4-bucket geopolitical-bloc rollup for the donut chart (REQ-6 + REQ-4).

    Returns a :class:`StatsOriginBlocBreakdown` envelope whose ``items``
    list ALWAYS carries exactly 4 entries in the fixed order ``Domestic``
    → ``EU`` → ``Non-EU`` → ``Unknown``, even when a bucket has zero rows.

    Bucket assignment (per ADR-0025, evaluated top-down):

    * ``Domestic``: ``PIRM_REG_DATA_LT IS NOT NULL``
      AND (``PIRM_REG_DATA IS NULL`` OR ``PIRM_REG_DATA = PIRM_REG_DATA_LT``)
      AND (``KILMES_SALIS IS NULL`` OR ``KILMES_SALIS = ''``).
    * ``EU``: ``KILMES_SALIS IN <EU_MEMBER_ISO3>``.
    * ``Non-EU``: ``KILMES_SALIS IS NOT NULL AND KILMES_SALIS != ''``
      (covers bare ``'LTU'`` passthrough per Decision 4).
    * ``Unknown``: residual.

    The CASE rule is owned by :func:`_classify_origin_bloc` so future
    callers (Wave-2 specs) can reuse the same predicate without
    re-encoding the decision tree.

    Single SQL: ``SELECT bucket, COUNT(*) FROM vehicle_snapshots WHERE
    snapshot_date = :d GROUP BY bucket`` where ``bucket`` is the
    classifier expression. Python post-step ensures all 4 buckets are
    present in fixed order even when a bucket has zero rows.
    """

    # Local import keeps the schemas module out of the ingest hot path.
    from app.modules.vehicles.schemas import (
        BlocBreakdownItem,
        StatsOriginBlocBreakdown,
    )

    bucket_expr = _classify_origin_bloc()

    stmt = (
        select(bucket_expr, func.count().label("row_count"))
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .group_by(bucket_expr)
    )
    rows = (await session.execute(stmt)).all()

    counts: dict[str, int] = dict.fromkeys(_BLOC_ORDER, 0)
    for row in rows:
        bloc = str(row.bucket)
        if bloc in counts:
            counts[bloc] += int(row.row_count or 0)

    items = [
        BlocBreakdownItem(bloc=bloc, count=counts[bloc])  # type: ignore[arg-type]
        for bloc in _BLOC_ORDER
    ]
    return StatsOriginBlocBreakdown(snapshot_date=snapshot_date, items=items)


__all__ = [
    "EU_MEMBER_ISO3",
    "LOOKUP_FIELD_MAP",
    "LOOKUP_TABLE_MAP",
    "ORIGIN_BY_YEAR_WINDOW",
    "TOP_N_BRAND",
    "TOP_N_ORIGIN_AREA",
    "TOP_N_ORIGIN_BAR",
    "TOP_N_ORIGIN_HEATMAP",
    "URBAN_MUNICIPALITIES",
    "ImportLogResult",
    "apply_collision_count_pass",
    "bucket_emission_standard",
    "compute_derived_columns",
    "compute_row_hash",
    "compute_soft_identity_hash",
    "derive_powertrain",
    "get_latest_snapshot",
    "get_or_create_lookup",
    "list_brands",
    "list_lookup",
    "list_models",
    "list_snapshots",
    "parse_date",
    "parse_float",
    "parse_int",
    "resolve_snapshot_date",
    "search_vehicles",
    "stats_avg_age_by_origin",
    "stats_brand_by_origin",
    "stats_by_origin",
    "stats_origin_bloc_breakdown",
    "stats_origin_by_county",
    "stats_origin_by_year",
    "stream_ingest",
    "stream_ingest_legacy",
]

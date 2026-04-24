"""Bounded Pydantic AI tool surface for the AI fleet-chat agent (T03).

Realises ``docs/specs/ai-fleet-chat/design.md`` § "Tool catalog" + Q2
Option A (no SQL escape hatch — tools-only) per ADR-0024. The 10 tools
wrap the highest-value :mod:`app.modules.vehicles` aggregate helpers as
:class:`pydantic_ai.Tool` callables; T04 registers them with the
:class:`pydantic_ai.Agent` constructed in :mod:`app.modules.chat.agent`.

Design constraints:

* **Aggregate-only** (Q9 spec resolution): every tool returns either
  count-by-bucket aggregates or a typed Pydantic envelope. NO tool
  surfaces row-level vehicle identity columns (``MARKE`` paired with
  registration date / mileage / commercial name; ``KILMES_SALIS`` with
  ``GAMYBOS_METAI``; etc.). Tests pin this contract.
* **Snapshot-defaulting**: every tool accepts ``snapshot_date: date |
  None = None`` and resolves ``None`` via
  :func:`services.resolve_snapshot_date` (the canonical default-to-
  latest helper). Tool docstrings tell the LLM "Omit ``snapshot_date``
  to use the most recent snapshot." so questions like "in 2026 January"
  still work without the LLM having to know the snapshot date.
* **Docstrings are LLM-load-bearing**: each tool's docstring is the
  ONLY signal Pydantic AI gives the model for *when* to call. We write
  them as crisp imperative one-liners with hints for typical questions
  (≥20 chars per the test guard).
* **No helper widening** (per task brief): when a helper's signature
  doesn't expose a filter axis (e.g. ``stats_top_brands`` has fixed
  ``_TOP_BRANDS_LIMIT=20``), we use the helper as-is and document the
  substitution rather than touching ``app.modules.vehicles.stats``.
* **ChartSpec on the chart-shaped tools**: bar / line / pie tools build
  a :class:`ChartSpec` inside the tool body before returning, so any
  drift fails *inside* the tool (the route's error ladder catches it
  as a ``tool_<name>_validation`` error frame in T04). The age-mileage
  matrix is the lone outlier — a 7x6 grid has no clean Recharts mapping,
  so it returns a structured :class:`AgeMileageMatrix` Pydantic model
  that the chat answer summarises textually.
* **Pure tool bodies**: no module-level state mutation, no DB connection
  pooling — every tool reads the request session via
  ``ctx.deps.session`` and returns. Tool registration is via
  :func:`build_tools` (factory) so T04 can mount the same set on a
  fresh :class:`Agent` per process.

Public API:

* :class:`ChatToolDeps` — deps dataclass passed at agent run-time;
  carries the request :class:`AsyncSession`.
* :class:`AgeMileageMatrix` / :class:`AgeMileageMatrixCell` — typed
  return shape for :func:`get_age_mileage_matrix`.
* The 10 tool callables (``get_total``, ``get_top_brands``, …,
  ``get_by_origin``) — exported individually so unit tests can call
  them with a hand-built :class:`pydantic_ai.RunContext`.
* :func:`build_tools` — registry factory the agent (T04) consumes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Literal

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict
from pydantic_ai import RunContext, Tool
from sqlalchemy.orm import aliased

from app.modules.chat.schemas import ChartSpec

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql.elements import ColumnElement


# ---------------------------------------------------------------------------
# Deps + return shapes
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class ChatToolDeps:
    """Run-time deps the agent injects into each tool call.

    Pydantic AI passes this object to every tool body via
    ``ctx.deps`` (where ``ctx: RunContext[ChatToolDeps]``). The route
    handler in T04 constructs one per request, carrying the request's
    :class:`AsyncSession`. Tools NEVER open their own session.

    Slots are enabled so a typo on the dotted access surfaces as
    ``AttributeError`` immediately rather than silently growing a stray
    attribute on the deps instance.
    """

    session: AsyncSession


class AgeMileageMatrixCell(BaseModel):
    """One cell of the 7x6 age x mileage matrix returned by
    :func:`get_age_mileage_matrix`.

    Mirrors the helper's row shape verbatim (``age_bucket`` + ``mileage_bucket``
    + ``count``); kept as a typed Pydantic model so any drift between the
    helper's projection and the LLM-consumed shape fails Pydantic-validation
    at the tool boundary.
    """

    model_config = ConfigDict(extra="forbid")

    age_bucket: str
    mileage_bucket: str
    count: int


class AgeMileageMatrix(BaseModel):
    """Typed envelope for :func:`get_age_mileage_matrix` (REQ-2 question family).

    The matrix is 7 age buckets x 6 mileage buckets = 42 cells in the
    fixed order documented by :func:`stats.stats_age_mileage_matrix`.
    Returned to the LLM as a structured Pydantic model rather than a
    :class:`ChartSpec` because a heatmap-style cross-tab has no clean
    Recharts mapping in v1; the chat answer summarises it textually
    (e.g. "37% of cars 6-10 years old fall in the 100-200k mileage
    band").
    """

    model_config = ConfigDict(extra="forbid")

    snapshot_date: date
    cells: list[AgeMileageMatrixCell]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _resolve_or_today(
    session: AsyncSession,
    snapshot_date: date | None,
) -> date:
    """Resolve ``snapshot_date`` to a concrete date, falling back to the
    latest successful import.

    Wraps :func:`services.resolve_snapshot_date` and adds the
    "no-snapshots-yet" guard. When ``snapshot_date is None`` and no
    successful import exists (an empty DB), the resolver returns
    ``None``; we promote that to a :class:`RuntimeError` so the agent's
    error ladder (T04) maps it to an ``error`` frame rather than letting
    a downstream helper crash with a TypeError on ``None``.
    """
    from app.modules.vehicles.services import resolve_snapshot_date

    resolved = await resolve_snapshot_date(session, snapshot_date)
    if resolved is None:
        msg = "no snapshots ingested yet — cannot answer aggregate questions"
        raise RuntimeError(msg)
    return resolved


# ---------------------------------------------------------------------------
# Filter-value normalisers — defensive layer between the LLM and the
# strict 3-letter-code / Lithuanian-label vocabulary the SQL filters
# expect. Without this, follow-up questions like "narrow to Kaunas" or
# "electric only" silently match zero rows because the LLM passes the
# user's natural-language phrasing instead of the canonical code (the
# T11 smoke surfaced this on "How many BMWs in Kaunas region?" → LLM
# sent `region="Kauno apskritis"` → 0 rows → "I cannot answer").
# ---------------------------------------------------------------------------

# 10 county codes (apskritis_code), mapped from common English /
# Lithuanian phrasings the LLM might emit. Keys are lower-cased + ASCII-
# folded; the normaliser does the same on incoming values before lookup.
_REGION_ALIASES: dict[str, str] = {
    # canonical codes (case-insensitive)
    "vil": "VIL",
    "kau": "KAU",
    "kla": "KLA",
    "sia": "ŠIA",
    "pan": "PAN",
    "aly": "ALY",
    "mar": "MAR",
    "tau": "TAU",
    "tel": "TEL",
    "ute": "UTE",
    # English city / region names
    "vilnius": "VIL",
    "kaunas": "KAU",
    "klaipeda": "KLA",
    "siauliai": "ŠIA",
    "panevezys": "PAN",
    "alytus": "ALY",
    "marijampole": "MAR",
    "taurage": "TAU",
    "telsiai": "TEL",
    "utena": "UTE",
    # Lithuanian county names ("Kauno apskritis" → KAU; the LLM tends
    # to copy the user's phrasing, so cover both bare and -as suffixed)
    "vilniaus": "VIL",
    "vilniaus apskritis": "VIL",
    "kauno": "KAU",
    "kauno apskritis": "KAU",
    "klaipedos": "KLA",
    "klaipedos apskritis": "KLA",
    "siauliu": "ŠIA",
    "siauliu apskritis": "ŠIA",
    "panevezio": "PAN",
    "panevezio apskritis": "PAN",
    "alytaus": "ALY",
    "alytaus apskritis": "ALY",
    "marijampoles": "MAR",
    "marijampoles apskritis": "MAR",
    "taurages": "TAU",
    "taurages apskritis": "TAU",
    "telsiu": "TEL",
    "telsiu apskritis": "TEL",
    "utenos": "UTE",
    "utenos apskritis": "UTE",
}

# Fuel codes (degalai_code) are Lithuanian labels; the LLM almost
# always sees English input. Map the obvious English keywords +
# the canonical Lithuanian forms back to the canonical labels.
# Multi-fuel variants ("petrol/electric" hybrids) collapse to the
# closest single canonical bucket; the chat answer mentions the
# substitution if it matters.
_FUEL_ALIASES: dict[str, str] = {
    # canonical (Lithuanian)
    "benzinas": "Benzinas",
    "dyzelinas": "Dyzelinas",
    "elektra": "Elektra",
    "dujos": "Dujos",
    # English keywords
    "petrol": "Benzinas",
    "gasoline": "Benzinas",
    "gas": "Benzinas",
    "diesel": "Dyzelinas",
    "electric": "Elektra",
    "ev": "Elektra",
    "bev": "Elektra",
    "lpg": "Dujos",
    "cng": "Dujos",
    # Common hybrid variants → map to the closest single bucket;
    # the LLM should prefer `get_ev_adoption_by_year` for true
    # hybrid trend questions anyway.
    "hybrid": "Benzinas / Elektra",
    "phev": "Benzinas / Elektra",
    "petrol hybrid": "Benzinas / Elektra",
    "diesel hybrid": "Dyzelinas / Elektra",
}

_OWNER_TYPE_ALIASES: dict[str, str] = {
    "fizinis": "Fizinis",
    "juridinis": "Juridinis",
    "private": "Fizinis",
    "personal": "Fizinis",
    "individual": "Fizinis",
    "corporate": "Juridinis",
    "company": "Juridinis",
    "business": "Juridinis",
    "legal": "Juridinis",
    "legal entity": "Juridinis",
}


# Canonical Lithuanian ``KEB_PAVADINIMAS`` (body-type) values from the
# production dataset, sorted alphabetically. Pulled from the latest
# ``vehicle_snapshots`` snapshot via:
#
#     SELECT DISTINCT keb_pavadinimas
#     FROM vehicle_snapshots
#     WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM vehicle_snapshots)
#       AND keb_pavadinimas IS NOT NULL
#     ORDER BY 1;
#
# Pinned here so T07's system-prompt rubric can name the exact strings
# the LLM must emit when filling the ``body_type`` axis on the four
# generic tools (``get_count``, ``get_top_by_metric``, ``get_time_series``,
# ``get_distribution``). Per the spec's Q11 resolution + REQ-5: v1 ships
# **Lithuanian-only** — no ``_BODY_TYPE_ALIASES`` table; the LLM must use
# these strings verbatim.
_KEB_PAVADINIMAS_VALUES: tuple[str, ...] = (
    "Autocisterna",
    "Autovežė",
    "Autovežis",
    "Bekėbulinė",
    "Bekėbulis",
    "Betonvežis",
    "Bortinė",
    "Bortinis",
    "Centrinės ašies",
    "Daugiatikslis",
    "dviratis motociklas",
    "Furgonas",
    "Gyvulinė",
    "Gyvulinis",
    "Hečbekas",
    "Izoterminiu kėbulu",
    "Kabrioletas",
    "Kaliniams vežti",
    "Keleivinis",
    "Kemperiai",
    "Keturratis atviras",
    "Keturratis su uždara kabina",
    "Kita specializuota krovinių vežimo TP",
    "Kitos specialios paskirties TP",
    "Kombinuotas furgonas",
    "Komercinis triratis (krovininis)",
    "Konteinerinė",
    "Konteinerinis",
    "Kupė",
    "Limuzinas",
    "Limuzinas (6-12 m)",
    "L kategorijos TP priekaba",
    "Mažasis vienaaukštis",
    "Mažasis vienaaukštis moksleiviams vežti",
    "Mažasis vienaaukštis ne verslui",
    "Mažasis žemagrindis vienaaukštis",
    "Mažasis žemagr. vienaaukštis ne verslui",
    "Mechanizmams vežti",
    "Miesto dviaukštis",
    "Miesto sujungtinis dviaukštis",
    "Miesto sujungtinis vienaaukštis",
    "Miesto sujungtinis žemagrindis vienaaukš",
    "Miesto vienaaukštis",
    "Miesto žemagrindis dviaukštis",
    "Miesto žemagrindis vienaaukštis",
    "Miškovežė",
    "Miškovežis",
    "Moksleiviams",
    "Motociklams vežti",
    "Motociklas",
    "Ne centrinės ašies",
    "Platforma",
    "Priekabos vilkikas",
    "Priemiestinis vienaaukštis",
    "Priemiestinis vienaaukštis mokyklinis",
    "Priemiestinis vienaaukštis ne verslui",
    "Priemiestinis žemagrindis vienaaukštis",
    "Priemist. sujungtinis žemagrindis vien.",
    "Puspriekabė",
    "Puspriekabės vilkikas",
    "Šaldytuvas",
    "Savivartė",
    "Savivartis",
    "Sedanas",
    "Specialiems kroviniams vežti",
    "Statybinei technikai vežti",
    "Statybiniams mechanizmams vežti",
    "Stiklavežė",
    "Stiklavežis",
    "Sujungtinis vienaaukštis troleibusas",
    "Sunkusis kvadramobilis",
    "Sunkvežimis",
    "Tarpmiestinis dviaukštis",
    "Tarpmiestinis moksleiviams vežti",
    "Tarpmiestinis sujungtinis vienaaukštis",
    "Tarpmiestinis vienaaukštis",
    "Tarpmiestinis vienaaukštis ne verslui",
    "TP suprojektuota vežti vandens TP",
    "Triratis atviras",
    "Triratis keleivinis mopedas",
    "Triratis krovininis mopedas",
    "Troleibusas",
    "Troleibusas žemagrindis vienaaukštis",
    "Universalas",
    "Vandens TP vežti",
    "Viršgabaritinė platforma",
    "Viršgabaritinė transporto priemonė",
)


# Lower-case-keyed identity table for ``body_type`` normalisation.
#
# Realises ``ai-chat-generic-tools`` REQ-5 + Q11: v1 ships
# **Lithuanian-only** body-type values (no English aliases). The LLM
# may emit any casing (``"Sedanas"`` / ``"sedanas"`` / ``"SEDANAS"``);
# callers lower-case their input before lookup, retrieving the
# canonical value as it lives in ``vehicle_snapshots.keb_pavadinimas``
# (one outlier, ``"dviratis motociklas"``, is itself stored lower-cased
# in the source data and round-trips correctly).
#
# This is an identity map (key = lower(value)) rather than an alias
# table because the spec resolution forbids English aliases in v1; the
# table exists purely so the per-tool body can do a case-insensitive
# lookup via ``_BODY_TYPE_NORMALIZER.get(value.lower(), value)`` and
# get back the canonical Lithuanian string.
_BODY_TYPE_NORMALIZER: dict[str, str] = {
    canonical.lower(): canonical for canonical in _KEB_PAVADINIMAS_VALUES
}


# Lithuanian municipalities (``savivaldybe``) live as free-text on
# ``vehicle_snapshots`` with the canonical suffix ``" m. sav."`` /
# ``" r. sav."``. The classifier below only needs to detect "is this
# value a municipality?" — a simple heuristic on the suffix is enough
# (and avoids a DB round-trip in a pure-helper). Pinned cases mirror
# the ``URBAN_MUNICIPALITIES`` constant from
# ``app.modules.vehicles.services``.
_MUNICIPALITY_SUFFIXES: tuple[str, ...] = (" m. sav.", " r. sav.", " sav.")


def _classify_region_granularity(
    values: list[str] | None,
) -> Literal["county", "municipality"]:
    """Decide whether a ``region`` filter list maps to county or municipality
    buckets.

    Realises ``ai-chat-generic-tools`` REQ-2 / Q3: ``group_by="region"``
    auto-detects granularity from the supplied filter values. Rules
    (evaluated in order):

    1. ``None`` / empty list ⇒ county granularity (10 buckets via
       ``apskritis.code``).
    2. Every supplied value normalises to a county code (3-letter
       canonical or the existing ``_REGION_ALIASES`` lookup) ⇒ county
       granularity.
    3. Any value matches the ``savivaldybe`` shape (the ``" sav."``
       suffix family) AND no value normalises to a county code ⇒
       municipality granularity (60 buckets).
    4. Mixed county + municipality values ⇒ county granularity
       (municipalities are treated as their parent counties).

    Pure helper — no DB I/O. Tests pin every branch.
    """

    if not values:
        return "county"

    has_county = False
    has_municipality = False
    for raw in values:
        # County match: either a canonical 3-letter code or any alias
        # in ``_REGION_ALIASES`` (covers English city names + Lithuanian
        # county-name forms).
        folded = _ascii_fold(raw)
        if folded in _REGION_ALIASES:
            has_county = True
            continue
        # Municipality match: free-text savivaldybe carrying the canonical
        # suffix family.
        if any(raw.endswith(suffix) for suffix in _MUNICIPALITY_SUFFIXES):
            has_municipality = True
            continue
        # Unknown values fall through — they don't tip the classifier.
        # The downstream filter passes them verbatim and the SQL ``IN``
        # / ``EXISTS`` simply won't match (existing helper convention).
    # Rule 4: mixed input ⇒ county wins.
    if has_county:
        return "county"
    # Rule 3: municipality-only.
    if has_municipality:
        return "municipality"
    # No recognisable values ⇒ default to county (most common).
    return "county"


def _ascii_fold(s: str) -> str:
    """Lower-case + strip Lithuanian diacritics for alias lookup.

    The LLM often emits "Šiauliai" / "Telšiai" / "Tauragė"; the alias
    table is keyed without diacritics so a single lookup covers both
    diacritic and ASCII-fold input. Pure ASCII helper — no `unicodedata`
    import (we only need to handle the 9 LT diacritics in the lookup
    table).
    """
    return (
        s.lower()
        .replace("ą", "a")
        .replace("č", "c")
        .replace("ę", "e")
        .replace("ė", "e")
        .replace("į", "i")
        .replace("š", "s")
        .replace("ų", "u")
        .replace("ū", "u")
        .replace("ž", "z")
        .strip()
    )


def _normalize_codes(values: list[str] | None, table: dict[str, str]) -> list[str] | None:
    """Apply an alias table to a list of LLM-supplied filter values.

    Returns ``None`` for ``None`` (no-filter passthrough) and ``[]`` for
    an empty list. Unknown values are passed through verbatim — the SQL
    layer's ``EXISTS`` subquery will simply not match, which is the
    correct behaviour (better than guessing wrong).
    """
    if values is None:
        return None
    out: list[str] = []
    for v in values:
        key = _ascii_fold(v)
        out.append(table.get(key, v))
    return out


def _build_brand_model_filters(
    *,
    snapshot_date: date,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    owner_type: list[str] | None = None,
) -> Any:
    """Construct a :class:`BrandModelFilters` from flat scalar / list args.

    The brand-model dashboard helpers accept a 7-axis
    :class:`BrandModelFilters` Pydantic model. We expose flat arguments
    on the tool surface so the LLM can fill them naturally (Pydantic AI
    handles nested-model schema generation, but flat scalars are easier
    for the model to reason about and for our tests to exercise).

    The ``modelis`` arg is named to avoid the Python builtin ``model``
    clash that the brand-model dashboard's HTTP query parameter
    intentionally accepts; the underlying field on
    :class:`BrandModelFilters` is ``model``.

    Returns ``None`` when every axis is empty so the helper takes the
    no-filter fast path (mirrors the design.md "no filter -> byte-
    identical SQL to the legacy aggregate" invariant).
    """
    from app.modules.vehicles.filters import BrandModelFilters

    has_axis = any(
        (
            marke,
            modelis,
            year_from is not None,
            year_to is not None,
            region,
            fuel,
            owner_type,
        )
    )
    if not has_axis:
        return None
    # Normalise the LLM-supplied values to canonical codes / labels
    # before constructing the strict Pydantic filter model. T11 smoke
    # surfaced silent zero-result queries when the LLM passed
    # natural-language phrasings instead of canonical 3-letter codes.
    region_codes = _normalize_codes(region, _REGION_ALIASES) or []
    fuel_codes = _normalize_codes(fuel, _FUEL_ALIASES) or []
    owner_type_codes = _normalize_codes(owner_type, _OWNER_TYPE_ALIASES) or []
    return BrandModelFilters(
        snapshot_date=snapshot_date,
        brand=list(marke) if marke else [],
        model=list(modelis) if modelis else [],
        year_from=year_from,
        year_to=year_to,
        region=region_codes,
        fuel=fuel_codes,
        owner_type=owner_type_codes,
    )


# ---------------------------------------------------------------------------
# _build_generic_filters — single shared SQL-clause emitter for the four new
# generic tools (``ai-chat-generic-tools`` REQ-5).
#
# The four generic tools (``get_count``, ``get_top_by_metric``,
# ``get_time_series``, ``get_distribution``) share this helper so the
# WHERE-clause shape is byte-identical across tools — REQ-5 acceptance:
# "tests pin that the same input produces the same SQL clause across
# tools". The 10 narrow tools keep using ``_build_brand_model_filters``
# (their existing 7-axis ``BrandModelFilters`` shape); this helper widens
# coverage to the 18 axes the new tools require, including 3 axes the
# narrow tools do not expose:
#
# * ``reg_date_from`` / ``reg_date_to`` — ``PIRM_REG_DATA_LT`` registration
#   date filter (drives ``get_time_series`` + the ``import_rate`` metric).
# * ``body_type`` — ``KEB_PAVADINIMAS`` (the spec ships Lithuanian-only
#   in v1, normalised via ``_BODY_TYPE_NORMALIZER`` for case-insensitive
#   look-ups).
# * ``status="all"`` — opt out of the default ``DAE_STATUSAS = 'T'``
#   active filter (covers Q15: "most commonly deregistered makes").
# * ``age_min`` / ``age_max`` — derived from ``snapshot_year - GAMYBOS_METAI``.
# * ``mileage_min`` / ``mileage_max`` — direct ``RIDA`` filter.
# * ``include_zero_mileage`` — opt-in flag consumed by per-tool aggregation
#   bodies (REQ-7); on its own this flag does NOT emit a predicate. The
#   default (False) is documented but only matters when a calling tool
#   computes a mileage aggregation (``avg_mileage``,
#   ``avg_mileage_per_year``) or builds the ``mileage_range`` bucket
#   axis in ``get_distribution``.
# * ``origin_country`` / ``origin_bloc`` — direct ``KILMES_SALIS`` IN-list
#   or geopolitical-bloc CASE (mirrors ``stats_origin_bloc_breakdown``).
#
# Always-on predicates (REQ-6 + REQ-8):
#
# * ``Nuasmeninta`` exclusion — ``marke != 'Nuasmeninta' OR marke IS
#   NULL``. Never user-suppressed in v1; appears in EVERY output of this
#   helper. Pinned by the dedicated multi-axis test.
# * ``status="active"`` default — every tool defaults to the active fleet;
#   ``status="all"`` opts out of this predicate (Nuasmeninta exclusion
#   stays). ``status="deregistered"`` swaps to ``DAE_STATUSAS = 'N'``.
#
# The helper is pure (no DB I/O, no module-level state mutation). It
# returns a ``list[ColumnElement[bool]]`` so callers can compose the
# predicates with ``sa.and_(...)`` (or pass directly to a
# ``select(...).where(*preds)``).
# ---------------------------------------------------------------------------


# Lithuanian-domestic ISO-3 country code — the ``Domestic`` bloc
# (matches the bucket-CASE in
# ``app.modules.vehicles.services.stats_origin_bloc_breakdown``).
_DOMESTIC_ISO3: str = "LTU"


def _build_generic_filters(
    snapshot_date: date,
    *,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    reg_date_from: date | None = None,
    reg_date_to: date | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    body_type: list[str] | None = None,
    owner_type: list[str] | None = None,
    status: Literal["active", "deregistered", "all"] = "active",
    age_min: int | None = None,
    age_max: int | None = None,
    mileage_min: int | None = None,
    mileage_max: int | None = None,
    include_zero_mileage: bool = False,  # noqa: ARG001 — consumed by per-tool agg bodies (REQ-7), not by the filter helper itself
    origin_country: list[str] | None = None,
    origin_bloc: Literal["Domestic", "EU", "Non-EU", "Unknown"] | None = None,
) -> list[ColumnElement[bool]]:
    """Build a list of SQLAlchemy boolean predicates for the four generic
    tools (``ai-chat-generic-tools`` REQ-5).

    See the module-level block-comment above for the full per-axis SQL
    shape. ``snapshot_date`` is taken positionally so a calling tool can
    apply it independently to the ``select(...)`` statement (the helper
    intentionally does NOT add a ``snapshot_date`` predicate; that is
    the per-tool body's responsibility — same convention as
    ``_apply_brand_model_filters``).

    Default behaviour (no axes populated, ``status="active"``):

        [Nuasmeninta exclusion, dae_statusas EXISTS code='T']

    The ``include_zero_mileage`` kwarg is accepted for signature parity
    with the per-tool surface but does NOT emit a predicate here — its
    semantic (``RIDA > 0`` guard on mileage aggregations) lives in the
    calling tool body (REQ-7).
    """

    # Local imports: deferred to call time so the module's import-time
    # cost stays light and the chat module stays decoupled from the
    # vehicles models at import time (mirrors the existing tool bodies'
    # convention).
    from app.modules.vehicles.models import (
        Apskritis,
        DaeStatusas,
        Degalai,
        ValdTipas,
        VehicleSnapshot,
    )
    from app.modules.vehicles.services import EU_MEMBER_ISO3

    predicates: list[ColumnElement[bool]] = []

    # -- REQ-8: ALWAYS-ON Nuasmeninta exclusion --------------------------
    # Anonymized rows live with ``marke = 'Nuasmeninta'`` per the publisher's
    # GDPR convention. We exclude them from every generic tool output;
    # NULL-marke rows pass through (no implicit filtering on data
    # completeness).
    predicates.append(
        sa.or_(
            VehicleSnapshot.marke != "Nuasmeninta",
            VehicleSnapshot.marke.is_(None),
        )
    )

    # -- REQ-6: status default "active" ----------------------------------
    if status != "all":
        status_code = "T" if status == "active" else "N"
        status_alias = aliased(DaeStatusas)
        predicates.append(
            sa.exists(
                sa.select(sa.literal(1))
                .select_from(status_alias)
                .where(status_alias.id == VehicleSnapshot.dae_statusas_id)
                .where(status_alias.code == status_code)
            )
        )

    # -- marke / modelis (direct columns) --------------------------------
    if marke:
        predicates.append(VehicleSnapshot.marke.in_(list(marke)))
    if modelis:
        predicates.append(VehicleSnapshot.komercinis_pav.in_(list(modelis)))

    # -- production-year range -------------------------------------------
    if year_from is not None:
        predicates.append(VehicleSnapshot.gamybos_metai >= year_from)
    if year_to is not None:
        predicates.append(VehicleSnapshot.gamybos_metai <= year_to)

    # -- registration-date range (PIRM_REG_DATA_LT) ----------------------
    if reg_date_from is not None:
        predicates.append(VehicleSnapshot.pirm_reg_data_lt >= reg_date_from)
    if reg_date_to is not None:
        predicates.append(VehicleSnapshot.pirm_reg_data_lt <= reg_date_to)

    # -- region (county FK-EXISTS vs municipality direct IN) -------------
    # Q3 resolution: the granularity classifier picks the SQL shape per
    # the supplied filter values. County values use the ``apskritis`` FK
    # lookup (we normalise via ``_REGION_ALIASES``); municipality values
    # use the ``savivaldybe`` free-text column directly.
    if region:
        if _classify_region_granularity(region) == "county":
            county_codes = _normalize_codes(region, _REGION_ALIASES) or []
            if county_codes:
                county_alias = aliased(Apskritis)
                predicates.append(
                    sa.exists(
                        sa.select(sa.literal(1))
                        .select_from(county_alias)
                        .where(county_alias.id == VehicleSnapshot.apskritis_id)
                        .where(county_alias.code.in_(county_codes))
                    )
                )
        else:
            predicates.append(VehicleSnapshot.savivaldybe.in_(list(region)))

    # -- fuel (FK-EXISTS via ``degalai`` lookup) -------------------------
    if fuel:
        fuel_codes = _normalize_codes(fuel, _FUEL_ALIASES) or []
        if fuel_codes:
            fuel_alias = aliased(Degalai)
            predicates.append(
                sa.exists(
                    sa.select(sa.literal(1))
                    .select_from(fuel_alias)
                    .where(fuel_alias.id == VehicleSnapshot.degalai_id)
                    .where(fuel_alias.code.in_(fuel_codes))
                )
            )

    # -- body_type (direct ``keb_pavadinimas`` IN; Lithuanian-only) ------
    if body_type:
        canonical_body_types = [
            _BODY_TYPE_NORMALIZER.get(value.lower(), value) for value in body_type
        ]
        predicates.append(VehicleSnapshot.keb_pavadinimas.in_(canonical_body_types))

    # -- owner_type (FK-EXISTS via ``vald_tipas`` lookup) ----------------
    if owner_type:
        owner_codes = _normalize_codes(owner_type, _OWNER_TYPE_ALIASES) or []
        if owner_codes:
            owner_alias = aliased(ValdTipas)
            predicates.append(
                sa.exists(
                    sa.select(sa.literal(1))
                    .select_from(owner_alias)
                    .where(owner_alias.id == VehicleSnapshot.vald_tipas_id)
                    .where(owner_alias.code.in_(owner_codes))
                )
            )

    # -- age range (derived from snapshot_year - gamybos_metai) ----------
    # Algebraic re-arrangement keeps the predicate index-friendly:
    #   age_min ≤ snapshot_year - gamybos_metai
    # ⇔ gamybos_metai ≤ snapshot_year - age_min
    snapshot_year = snapshot_date.year
    if age_min is not None:
        predicates.append(VehicleSnapshot.gamybos_metai <= snapshot_year - age_min)
    if age_max is not None:
        predicates.append(VehicleSnapshot.gamybos_metai >= snapshot_year - age_max)

    # -- mileage range (direct ``rida``) ---------------------------------
    if mileage_min is not None:
        predicates.append(VehicleSnapshot.rida >= mileage_min)
    if mileage_max is not None:
        predicates.append(VehicleSnapshot.rida <= mileage_max)

    # -- origin_country (direct ``kilmes_salis`` IN) ---------------------
    if origin_country:
        predicates.append(VehicleSnapshot.kilmes_salis.in_(list(origin_country)))

    # -- origin_bloc (geopolitical bucket; mirrors stats_origin_bloc_breakdown)
    if origin_bloc is not None:
        if origin_bloc == "Domestic":
            predicates.append(VehicleSnapshot.kilmes_salis == _DOMESTIC_ISO3)
        elif origin_bloc == "EU":
            predicates.append(VehicleSnapshot.kilmes_salis.in_(sorted(EU_MEMBER_ISO3)))
        elif origin_bloc == "Unknown":
            predicates.append(
                sa.or_(
                    VehicleSnapshot.kilmes_salis.is_(None),
                    VehicleSnapshot.kilmes_salis == "",
                )
            )
        else:  # "Non-EU"
            predicates.append(
                sa.and_(
                    VehicleSnapshot.kilmes_salis.is_not(None),
                    VehicleSnapshot.kilmes_salis != "",
                    VehicleSnapshot.kilmes_salis != _DOMESTIC_ISO3,
                    sa.not_(VehicleSnapshot.kilmes_salis.in_(sorted(EU_MEMBER_ISO3))),
                )
            )

    return predicates


# ---------------------------------------------------------------------------
# Tool 1 — get_total
# ---------------------------------------------------------------------------


async def get_total(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
) -> Any:
    """Return total / active / deregistered vehicle counts for the snapshot.

    Use this for fleet-size questions like "How big is the Lithuanian
    fleet?" or "How many active vehicles are there?". Omit
    ``snapshot_date`` to use the most recent snapshot.
    """
    from app.modules.vehicles.schemas import StatsTotal
    from app.modules.vehicles.stats import stats_total

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    counts = await stats_total(ctx.deps.session, resolved)
    return StatsTotal(
        snapshot_date=resolved,
        total_active=counts["total_active"],
        total_deregistered=counts["total_deregistered"],
        total=counts["total"],
    )


# ---------------------------------------------------------------------------
# Tool 2 — get_top_brands
# ---------------------------------------------------------------------------


async def get_top_brands(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
    marke: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    owner_type: list[str] | None = None,
) -> ChartSpec:
    """Return the top brands in the fleet as a bar chart, optionally narrowed
    by brand / production-year range / region / fuel / owner type.

    Use this for "Top brands in Kaunas" / "Most popular makes" /
    "BMW vs AUDI registrations" / "How many BMWs in Kaunas region?" style
    questions.

    Filter-arg vocabulary (synonyms are accepted — a normaliser maps
    common English/Lithuanian phrasings to the canonical codes):
    - ``marke``: brand names exactly as in the registry, UPPERCASE
      (e.g. ``["BMW"]``, ``["AUDI", "VOLKSWAGEN"]``).
    - ``region``: county codes (10): ``VIL`` (Vilnius), ``KAU`` (Kaunas),
      ``KLA`` (Klaipėda), ``ŠIA`` (Šiauliai), ``PAN`` (Panevėžys),
      ``ALY`` (Alytus), ``MAR`` (Marijampolė), ``TAU`` (Tauragė),
      ``TEL`` (Telšiai), ``UTE`` (Utena). Pass either the 3-letter code
      or the city / county name; the tool normalises.
    - ``fuel``: ``Benzinas`` (petrol), ``Dyzelinas`` (diesel),
      ``Elektra`` (electric/EV), ``Dujos`` (gas/LPG), or hybrid variants
      (``Benzinas / Elektra``). English keywords accepted.
    - ``owner_type``: ``Fizinis`` (private/individual) or ``Juridinis``
      (corporate/business). English keywords accepted.
    - ``year_from`` / ``year_to``: production-year integers (inclusive).

    The chart shows up to 20 distinct brands plus an ``Other`` roll-up.
    Omit ``snapshot_date`` to use the most recent snapshot.
    """
    from app.modules.vehicles.stats import stats_top_brands

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    filters = _build_brand_model_filters(
        snapshot_date=resolved,
        marke=marke,
        year_from=year_from,
        year_to=year_to,
        region=region,
        fuel=fuel,
        owner_type=owner_type,
    )
    rows = await stats_top_brands(ctx.deps.session, resolved, filters)
    return ChartSpec(
        type="bar",
        title="Top brands by registration count",
        data=[{"brand": row["brand"], "count": row["count"]} for row in rows],
        x_key="brand",
        y_keys=["count"],
        x_label="Brand",
        y_label="Registrations",
    )


# ---------------------------------------------------------------------------
# Tool 3 — get_top_models
# ---------------------------------------------------------------------------


async def get_top_models(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    owner_type: list[str] | None = None,
) -> ChartSpec:
    """Return the top (brand, model) pairs as a bar chart, optionally narrowed
    by brand / model / year range / region / fuel / owner type.

    Use this for "Top BMW models" / "Most common cars in Vilnius" /
    "Most popular electric models" style questions. Up to 15 distinct
    pairs plus an ``Other`` roll-up.

    Filter-arg vocabulary — same canonical codes as ``get_top_brands``
    (synonyms accepted; normaliser maps to canonical):
    - ``marke``: brand names UPPERCASE (e.g. ``["BMW"]``).
    - ``modelis``: model names UPPERCASE (e.g. ``["3 SERIES"]``).
    - ``region``: county codes ``VIL/KAU/KLA/ŠIA/PAN/ALY/MAR/TAU/TEL/UTE``
      or city/county names (Vilnius, Kauno apskritis, …).
    - ``fuel``: ``Benzinas/Dyzelinas/Elektra/Dujos`` or English equivalents.
    - ``owner_type``: ``Fizinis/Juridinis`` or ``private/corporate``.

    Omit ``snapshot_date`` to use the most recent snapshot.
    """
    from app.modules.vehicles.stats import stats_top_models

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    filters = _build_brand_model_filters(
        snapshot_date=resolved,
        marke=marke,
        modelis=modelis,
        year_from=year_from,
        year_to=year_to,
        region=region,
        fuel=fuel,
        owner_type=owner_type,
    )
    rows = await stats_top_models(ctx.deps.session, resolved, filters)
    return ChartSpec(
        type="bar",
        title="Top models by registration count",
        data=[
            {"brand": row["brand"], "model": row["model"], "count": row["count"]}
            for row in rows
        ],
        x_key="model",
        y_keys=["count"],
        x_label="Model",
        y_label="Registrations",
    )


# ---------------------------------------------------------------------------
# Tool 4 — get_by_year
# ---------------------------------------------------------------------------


async def get_by_year(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    owner_type: list[str] | None = None,
) -> ChartSpec:
    """Return registrations bucketed by production year as a bar chart,
    optionally narrowed by brand / model / region / fuel / owner type.

    Use this ONLY for "show me the production-year distribution" style
    questions where a 31-bucket bar chart is the desired output. For
    "how many X" → use ``get_count`` instead (returns a single integer,
    not a chart). For "top N by metric" → use ``get_top_by_metric``.
    For registration-date time series → use ``get_time_series``.

    The chart has a fixed 31-bucket layout: 30 individual recent years
    plus a ``>30 yrs`` catch-all.

    Filter-arg vocabulary — same canonical codes as ``get_top_brands``
    (synonyms accepted; normaliser maps to canonical). Region accepts
    3-letter codes ``VIL/KAU/KLA/ŠIA/PAN/ALY/MAR/TAU/TEL/UTE`` or city
    names. Fuel accepts ``Benzinas/Dyzelinas/Elektra/Dujos`` or English
    equivalents. Owner-type accepts ``Fizinis/Juridinis`` or
    ``private/corporate``.

    Omit ``snapshot_date`` to use the most recent snapshot.
    """
    from app.modules.vehicles.stats import stats_by_year

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    filters = _build_brand_model_filters(
        snapshot_date=resolved,
        marke=marke,
        modelis=modelis,
        region=region,
        fuel=fuel,
        owner_type=owner_type,
    )
    rows = await stats_by_year(ctx.deps.session, resolved, filters)
    return ChartSpec(
        type="bar",
        title="Registrations by production year",
        data=[{"year_bucket": row["year_bucket"], "count": row["count"]} for row in rows],
        x_key="year_bucket",
        y_keys=["count"],
        x_label="Production year",
        y_label="Registrations",
    )


# ---------------------------------------------------------------------------
# Tool 5 — get_by_region
# ---------------------------------------------------------------------------


async def get_by_region(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
    granularity: str = "county",
) -> ChartSpec:
    """Return per-region registration counts as a bar chart, with a
    ``county`` (10 apskritis buckets) or ``municipality`` (60 savivaldybe
    buckets) granularity.

    Use this for "Vehicles per county" / "Top regions by fleet size" /
    "Where are most cars registered?" style questions. NULL-region rows
    fall into a single ``Unknown`` bucket. Omit ``snapshot_date`` to use
    the most recent snapshot.
    """
    from app.modules.vehicles.regional import stats_by_region

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    rows = await stats_by_region(ctx.deps.session, resolved, granularity=granularity)
    return ChartSpec(
        type="bar",
        title=f"Registrations by {granularity}",
        data=[
            {
                "region_code": row["region_code"],
                "count": row["count"],
            }
            for row in rows
        ],
        x_key="region_code",
        y_keys=["count"],
        x_label=("County" if granularity == "county" else "Municipality"),
        y_label="Registrations",
    )


# ---------------------------------------------------------------------------
# Tool 6 — get_by_fuel_detail
# ---------------------------------------------------------------------------


async def get_by_fuel_detail(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
) -> ChartSpec:
    """Return the fuel-code distribution across the active fleet as a bar
    chart (one bar per ``DEGALAI`` lookup code, sorted by count desc).

    Use this for "Fuel breakdown" / "Diesel vs petrol counts" / "How
    many electric cars are there?" style questions. Surfaces every
    distinct fuel code (no top-N truncation); NULL-fuel rows fall into
    a single ``Unknown`` bucket. Omit ``snapshot_date`` to use the most
    recent snapshot.
    """
    from app.modules.vehicles.stats import stats_by_fuel_detail

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    rows = await stats_by_fuel_detail(ctx.deps.session, resolved)
    return ChartSpec(
        type="bar",
        title="Vehicles by fuel type",
        data=[
            {"degalai_code": row["degalai_code"], "count": row["count"]} for row in rows
        ],
        x_key="degalai_code",
        y_keys=["count"],
        x_label="Fuel",
        y_label="Vehicles",
    )


# ---------------------------------------------------------------------------
# Tool 7 — get_ev_adoption_by_year
# ---------------------------------------------------------------------------


async def get_ev_adoption_by_year(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
) -> ChartSpec:
    """Return BEV and Hybrid registration counts per production year as a
    multi-series line chart over the most-recent 15-year window.

    Use this for "EV adoption per year" / "Hybrid vs electric trend" /
    "Are people buying more electric cars?" style questions. Two series:
    ``bev_count`` (battery-electric) and ``hybrid_count`` (any hybrid
    powertrain). Leading zero years are trimmed. Omit ``snapshot_date``
    to use the most recent snapshot.
    """
    from app.modules.vehicles.stats import stats_ev_adoption_by_year

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    rows = await stats_ev_adoption_by_year(ctx.deps.session, resolved)
    return ChartSpec(
        type="line",
        title="EV and hybrid adoption per year",
        data=[
            {
                "year": row["year"],
                "bev_count": row["bev_count"],
                "hybrid_count": row["hybrid_count"],
            }
            for row in rows
        ],
        x_key="year",
        y_keys=["bev_count", "hybrid_count"],
        x_label="Production year",
        y_label="Registrations",
    )


# ---------------------------------------------------------------------------
# Tool 8 — get_age_mileage_matrix
# ---------------------------------------------------------------------------


async def get_age_mileage_matrix(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
) -> AgeMileageMatrix:
    """Return the 7x6 age x mileage matrix for the snapshot — 42 cells of
    ``(age_bucket, mileage_bucket, count)`` triples.

    Use this for "How does mileage relate to age?" / "Where do high
    mileage cars cluster?" / "Age vs km" style questions. Rows where
    mileage is unknown are excluded. Returns a typed Pydantic envelope
    (NOT a chart) — the chat answer summarises the cells textually
    because a 7x6 cross-tab has no clean line/bar mapping. Omit
    ``snapshot_date`` to use the most recent snapshot.
    """
    from app.modules.vehicles.stats import stats_age_mileage_matrix

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    rows = await stats_age_mileage_matrix(ctx.deps.session, resolved)
    cells = [
        AgeMileageMatrixCell(
            age_bucket=row["age_bucket"],
            mileage_bucket=row["mileage_bucket"],
            count=row["count"],
        )
        for row in rows
    ]
    return AgeMileageMatrix(snapshot_date=resolved, cells=cells)


# ---------------------------------------------------------------------------
# Tool 9 — get_origin_bloc_breakdown
# ---------------------------------------------------------------------------


async def get_origin_bloc_breakdown(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
) -> ChartSpec:
    """Return the four-bucket geopolitical origin breakdown
    (Domestic / EU / Non-EU / Unknown) as a pie chart.

    Use this for "Domestic vs EU vs non-EU" / "Where do our cars come
    from?" / "Lithuanian-origin share" style questions. Always returns
    exactly four slices in fixed order; an empty bucket appears with
    ``count=0``. Omit ``snapshot_date`` to use the most recent
    snapshot.
    """
    from app.modules.vehicles.services import stats_origin_bloc_breakdown

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    envelope = await stats_origin_bloc_breakdown(ctx.deps.session, resolved)
    return ChartSpec(
        type="pie",
        title="Vehicles by geopolitical origin",
        data=[{"bloc": item.bloc, "count": item.count} for item in envelope.items],
        x_key="bloc",
        y_keys=["count"],
        x_label="Origin bloc",
        y_label="Vehicles",
    )


# ---------------------------------------------------------------------------
# Tool 10 — get_by_origin
# ---------------------------------------------------------------------------


async def get_by_origin(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
) -> ChartSpec:
    """Return the top origin countries as a bar chart — top 15
    ``KILMES_SALIS`` codes plus an ``Other`` roll-up plus an
    ``Unknown`` bucket.

    Use this for "Top origin countries" / "Where are most imports
    from?" / "How many cars come from Germany?" style questions.
    Sorted by count desc; ``Other`` and ``Unknown`` always appear last
    (when present). Omit ``snapshot_date`` to use the most recent
    snapshot.
    """
    from app.modules.vehicles.services import stats_by_origin

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)
    envelope = await stats_by_origin(ctx.deps.session, resolved)
    return ChartSpec(
        type="bar",
        title="Vehicles by origin country",
        data=[
            {
                "kilmes_salis_code": item.kilmes_salis_code,
                "count": item.count,
            }
            for item in envelope.items
        ],
        x_key="kilmes_salis_code",
        y_keys=["count"],
        x_label="Origin country",
        y_label="Vehicles",
    )


# ---------------------------------------------------------------------------
# Generic-tool result cache (``ai-chat-generic-tools`` REQ-10)
#
# Process-local in-memory cache for the four new generic chat tools
# (``get_count``, ``get_top_by_metric``, ``get_time_series``,
# ``get_distribution``). REQ-10 acceptance pins:
#
# * deterministic key for ``(tool_name, sorted(args), snapshot_date)`` —
#   identical args ⇒ identical key.
# * a repeat call within the cache window skips the SQL helper (the
#   T03 ``test_get_count_cache_hit_skips_sql_on_second_call`` asserts
#   the underlying ``count_vehicles`` is invoked exactly once across
#   two identical calls).
# * cache invalidation on snapshot import follows the existing pattern
#   used by the 10 narrow tools — those tools have NO redis cache layer
#   today, so v1 of this generic tool family ships with a process-local
#   dict cache. A future refinement can swap to Redis behind the same
#   key shape (REQ-10 is satisfied either way; design.md flags this).
#
# The cache is intentionally process-local: the chat route runs inside
# a single FastAPI worker process per Cloud Run instance, so cross-
# request hits within an instance are fast; cross-instance cache misses
# are acceptable (the worst case is one extra SQL execution, not a
# correctness issue). T08's cache-hit test pins behaviour deterministically
# by resetting the dict between cases.
#
# The cache is unbounded by design — the per-tool argument space is
# small (each tool has <30 distinct realistic call shapes per session)
# and the chat-tool layer flushes the entire cache on each new
# snapshot import via ``_reset_generic_tools_cache`` (T03 ships the
# reset hook; later tasks wire it to the import pipeline).
# ---------------------------------------------------------------------------


def _now() -> datetime:
    """Return the current wall-clock datetime (UTC).

    Single seam for the wall-clock-relative-window semantics in
    ``get_time_series`` (and any future tool that needs "today" as its
    reference). Tests monkeypatch this helper so relative-window
    computations are deterministic regardless of when the test runs
    (REQ-3 / Q6 resolution).

    Production code MUST call ``_now()`` instead of ``datetime.utcnow()``
    directly so the test seam stays usable.
    """

    return datetime.utcnow()


_GENERIC_TOOLS_CACHE: dict[str, Any] = {}


def _generic_tools_cache_key(
    tool_name: str,
    snapshot_date: date,
    kwargs: dict[str, Any],
) -> str:
    """Build a deterministic cache key for a generic-tool invocation.

    Realises ``ai-chat-generic-tools`` REQ-10 acceptance: same
    ``(tool_name, sorted(args), snapshot_date)`` tuple ⇒ same key.
    Implementation: stable JSON-ish string with sorted keys, ``None``
    values dropped, lists sorted, dates ISO-stringified.
    """

    import json

    # Stage 1 — drop None values + canonicalise list-of-strings + dates.
    canonical: dict[str, Any] = {}
    for key in sorted(kwargs):
        value = kwargs[key]
        if value is None:
            continue
        if isinstance(value, list):
            # Sort list-of-string filter values so ["AUDI","BMW"] and
            # ["BMW","AUDI"] hit the same cache key (REQ-10 / Q-determinism).
            canonical[key] = sorted(str(v) for v in value)
        elif isinstance(value, date):
            canonical[key] = value.isoformat()
        else:
            canonical[key] = value
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return f"chat:tool:{tool_name}:{payload}:{snapshot_date.isoformat()}"


def _reset_generic_tools_cache_for_tests() -> None:
    """Clear the process-local generic-tool cache.

    Test seam — the cache-hit unit tests in
    ``backend/tests/chat/test_generic_tools.py`` call this between cases
    so call-count assertions are deterministic regardless of test
    ordering. Production code never calls this.
    """
    _GENERIC_TOOLS_CACHE.clear()


# ---------------------------------------------------------------------------
# Tool 11 — get_count (``ai-chat-generic-tools`` REQ-1)
# ---------------------------------------------------------------------------


async def get_count(
    ctx: RunContext[ChatToolDeps],
    snapshot_date: date | None = None,
    *,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    reg_date_from: date | None = None,
    reg_date_to: date | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    body_type: list[str] | None = None,
    owner_type: list[str] | None = None,
    status: Literal["active", "deregistered", "all"] = "active",
    age_min: int | None = None,
    age_max: int | None = None,
    mileage_min: int | None = None,
    mileage_max: int | None = None,
    include_zero_mileage: bool = False,
    origin_country: list[str] | None = None,
    origin_bloc: Literal["Domestic", "EU", "Non-EU", "Unknown"] | None = None,
) -> int:
    """Return the count of vehicles matching the supplied filter axes
    (``ai-chat-generic-tools`` REQ-1).

    Use this for single-number questions like "How many BMWs in Kaunas?"
    / "How many diesel universals imported in 2024?" / "How many active
    Volvos?". Every filter axis is optional and AND-combined; defaults
    return the active fleet (``status="active"``) on the latest snapshot
    with anonymised rows excluded (``Nuasmeninta`` per REQ-8).

    Filter-arg vocabulary (synonyms accepted via the same alias tables
    used by ``get_top_brands`` / ``get_top_models``):
    - ``marke`` / ``modelis``: UPPERCASE registry strings
      (e.g. ``["BMW"]``, ``["3 SERIES"]``).
    - ``year_from`` / ``year_to``: production-year integers (inclusive).
    - ``reg_date_from`` / ``reg_date_to``: ISO dates filtering
      ``PIRM_REG_DATA_LT`` (first-LT-registration date). For relative
      windows like "last 12 months", compute the ISO date against
      today's wall clock at tool-call time.
    - ``region``: county codes (10) ``VIL/KAU/KLA/ŠIA/PAN/ALY/MAR/TAU/TEL/UTE``
      or city / county / municipality names; auto-normalised.
    - ``fuel``: ``Benzinas/Dyzelinas/Elektra/Dujos`` or English
      equivalents (``petrol/diesel/electric/gas``).
    - ``body_type``: Lithuanian ``KEB_PAVADINIMAS`` values only —
      ``Sedanas``, ``Universalas``, ``Hečbekas``, ``Daugiatikslis``,
      ``Furgonas``, … (the system prompt enumerates the full list).
    - ``owner_type``: ``Fizinis/Juridinis`` or ``private/corporate``.
    - ``status``: ``"active"`` (default) / ``"deregistered"`` / ``"all"``.
      "active" maps to ``DAE_STATUSAS = 'T'``; "deregistered" to ``'N'``;
      "all" drops the status filter entirely (use this for questions
      about the historical fleet including deregistered vehicles).
    - ``age_min`` / ``age_max``: years (derived from
      ``snapshot_year - GAMYBOS_METAI``).
    - ``mileage_min`` / ``mileage_max``: km (filtered against ``RIDA``).
    - ``include_zero_mileage``: opt-in flag. ``False`` (default) is the
      right choice for ``get_count`` — this flag only matters in tools
      that compute mileage aggregations.
    - ``origin_country``: 3-letter ``KILMES_SALIS`` codes
      (e.g. ``["DEU", "JPN"]``).
    - ``origin_bloc``: one of ``"Domestic"`` (LTU) / ``"EU"`` /
      ``"Non-EU"`` / ``"Unknown"``.

    Anonymised rows (``MARKE = 'Nuasmeninta'``) are excluded in v1.
    Mention this in the answer when the question asks about fleet-wide
    totals. Omit ``snapshot_date`` to use the most recent snapshot.
    """

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)

    # Build the cache key BEFORE building predicates so different
    # snapshots / arg shapes don't collide.
    cache_kwargs: dict[str, Any] = {
        "marke": marke,
        "modelis": modelis,
        "year_from": year_from,
        "year_to": year_to,
        "reg_date_from": reg_date_from.isoformat() if reg_date_from else None,
        "reg_date_to": reg_date_to.isoformat() if reg_date_to else None,
        "region": region,
        "fuel": fuel,
        "body_type": body_type,
        "owner_type": owner_type,
        "status": status,
        "age_min": age_min,
        "age_max": age_max,
        "mileage_min": mileage_min,
        "mileage_max": mileage_max,
        "include_zero_mileage": include_zero_mileage,
        "origin_country": origin_country,
        "origin_bloc": origin_bloc,
    }
    cache_key = _generic_tools_cache_key("get_count", resolved, cache_kwargs)
    cached = _GENERIC_TOOLS_CACHE.get(cache_key)
    if cached is not None:
        # ``int`` values can be ``0`` — but ``dict.get`` returns ``None``
        # for missing keys, so the ``is not None`` guard is correct.
        return int(cached)

    predicates = _build_generic_filters(
        resolved,
        marke=marke,
        modelis=modelis,
        year_from=year_from,
        year_to=year_to,
        reg_date_from=reg_date_from,
        reg_date_to=reg_date_to,
        region=region,
        fuel=fuel,
        body_type=body_type,
        owner_type=owner_type,
        status=status,
        age_min=age_min,
        age_max=age_max,
        mileage_min=mileage_min,
        mileage_max=mileage_max,
        include_zero_mileage=include_zero_mileage,
        origin_country=origin_country,
        origin_bloc=origin_bloc,
    )

    # Import inside the body — defers the cross-module dependency until
    # the tool is actually invoked (mirrors the existing 10 narrow
    # tools' convention) and lets the cache-hit test monkeypatch the
    # helper on the ``generic_aggregates`` module.
    from app.modules.vehicles import generic_aggregates

    result = await generic_aggregates.count_vehicles(
        ctx.deps.session,
        resolved,
        predicates=predicates,
    )
    _GENERIC_TOOLS_CACHE[cache_key] = result
    return result


# ---------------------------------------------------------------------------
# Tool 12 — get_top_by_metric (``ai-chat-generic-tools`` REQ-2)
# ---------------------------------------------------------------------------


# Per-metric chart label so the chat-side answer can describe units
# without round-tripping through the metric enum.
_METRIC_Y_LABELS: dict[str, str] = {
    "count": "Vehicles",
    "avg_mileage": "Avg mileage (km)",
    "avg_age": "Avg age (years)",
    "avg_mileage_per_year": "Avg km / year",
    "pct_older_than_N": "% older than N",
    "pct_active": "% active",
    "import_rate": "Import rate (window / fleet)",
}


_TopByMetricGroupBy = Literal[
    "marke", "modelis", "region", "fuel", "body_type", "year", "origin_country"
]
_TopByMetricMetric = Literal[
    "count",
    "avg_mileage",
    "avg_age",
    "avg_mileage_per_year",
    "pct_older_than_N",
    "pct_active",
    "import_rate",
]


async def get_top_by_metric(
    ctx: RunContext[ChatToolDeps],
    group_by: _TopByMetricGroupBy = "marke",
    metric: _TopByMetricMetric = "count",
    n: int = 10,
    older_than: int = 15,
    snapshot_date: date | None = None,
    *,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    reg_date_from: date | None = None,
    reg_date_to: date | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    body_type: list[str] | None = None,
    owner_type: list[str] | None = None,
    status: Literal["active", "deregistered", "all"] = "active",
    age_min: int | None = None,
    age_max: int | None = None,
    mileage_min: int | None = None,
    mileage_max: int | None = None,
    include_zero_mileage: bool = False,
    origin_country: list[str] | None = None,
    origin_bloc: Literal["Domestic", "EU", "Non-EU", "Unknown"] | None = None,
) -> ChartSpec:
    """Return the top-``n`` groupings by a chosen aggregation metric as a
    bar chart (``ai-chat-generic-tools`` REQ-2).

    Use this for "Top 5 makes 5-10yr by avg mileage" / "Top BMW models" /
    "Most deregistered makes" / "Cities with highest concentration of
    >12yr cars" / "Imports vs existing fleet" style questions.

    ``group_by`` axis ∈ ``marke / modelis / region / fuel / body_type /
    year / origin_country``. For ``group_by="region"`` the granularity
    is auto-detected from the supplied ``region`` filter values: county
    codes / names ⇒ county buckets (10); municipality names with the
    ``" m. sav."`` / ``" r. sav."`` suffix family ⇒ municipality buckets
    (60); mixed input ⇒ county. No ``region`` filter ⇒ county.

    Metrics:
      * ``count`` — number of rows per group (default).
      * ``avg_mileage`` — average ``RIDA`` per group; ``RIDA = 0`` rows
        excluded by default (REQ-7); pass ``include_zero_mileage=True``
        to opt in.
      * ``avg_age`` — average ``snapshot_year - GAMYBOS_METAI``.
      * ``avg_mileage_per_year`` — same exclusion as ``avg_mileage``.
      * ``pct_older_than_N`` — % of group older than ``older_than``
        years (integer arg, default 15).
      * ``pct_active`` — % of group with ``DAE_STATUSAS = 'T'``. NOTE
        the ``status`` filter is automatically relaxed to ``"all"`` for
        this metric (otherwise the denominator would exclude
        deregistered rows and the result would be 100% by definition).
      * ``import_rate`` — ``count(rows in window) / count(rows in
        fleet)`` per group, where "window" = rows matching
        ``reg_date_from`` / ``reg_date_to`` (and other filters) and
        "fleet" = the same group_by + same non-date filters but with
        ``reg_date_*`` stripped.

    Filter-arg vocabulary — same canonical codes as ``get_count``.
    Anonymised rows (``MARKE = 'Nuasmeninta'``) are excluded in v1.
    Rows where mileage is unrecorded (``RIDA = 0``) are excluded from
    mileage aggregations by default; pass ``include_zero_mileage=True``
    to include them. Omit ``snapshot_date`` to use the most recent
    snapshot.
    """

    import logfire

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)

    # ----- Subtle invariants pinned by the planner ------------------------
    # (1) ``pct_active`` MUST relax ``status`` to ``"all"`` BEFORE building
    #     predicates — otherwise the denominator (``COUNT(*)``) would
    #     exclude deregistered rows by construction and every group's
    #     answer would be 100%. Log a Logfire debug line so the chat-
    #     side observability captures the relaxation.
    effective_status = status
    if metric == "pct_active" and status != "all":
        logfire.debug(
            "get_top_by_metric.pct_active: relaxing status to 'all' "
            "(denominator must include deregistered rows)",
            original_status=status,
            metric=metric,
        )
        effective_status = "all"

    # ----- Cache key ------------------------------------------------------
    cache_kwargs: dict[str, Any] = {
        "group_by": group_by,
        "metric": metric,
        "n": n,
        "older_than": older_than,
        "marke": marke,
        "modelis": modelis,
        "year_from": year_from,
        "year_to": year_to,
        "reg_date_from": reg_date_from.isoformat() if reg_date_from else None,
        "reg_date_to": reg_date_to.isoformat() if reg_date_to else None,
        "region": region,
        "fuel": fuel,
        "body_type": body_type,
        "owner_type": owner_type,
        "status": effective_status,
        "age_min": age_min,
        "age_max": age_max,
        "mileage_min": mileage_min,
        "mileage_max": mileage_max,
        "include_zero_mileage": include_zero_mileage,
        "origin_country": origin_country,
        "origin_bloc": origin_bloc,
    }
    cache_key = _generic_tools_cache_key("get_top_by_metric", resolved, cache_kwargs)
    cached = _GENERIC_TOOLS_CACHE.get(cache_key)
    if cached is not None:
        # Re-validate the cached payload via Pydantic so a stale shape
        # blows up loudly rather than silently shipping the wrong type.
        return ChartSpec.model_validate(cached)

    # ----- Region granularity auto-detection (Q3) ------------------------
    region_granularity: Literal["county", "municipality"] = (
        _classify_region_granularity(region) if group_by == "region" else "county"
    )

    # ----- Build numerator predicates ------------------------------------
    numerator_predicates = _build_generic_filters(
        resolved,
        marke=marke,
        modelis=modelis,
        year_from=year_from,
        year_to=year_to,
        reg_date_from=reg_date_from,
        reg_date_to=reg_date_to,
        region=region,
        fuel=fuel,
        body_type=body_type,
        owner_type=owner_type,
        status=effective_status,
        age_min=age_min,
        age_max=age_max,
        mileage_min=mileage_min,
        mileage_max=mileage_max,
        include_zero_mileage=include_zero_mileage,
        origin_country=origin_country,
        origin_bloc=origin_bloc,
    )

    from app.modules.vehicles import generic_aggregates

    if metric == "import_rate":
        # (2) ``import_rate`` invariant: numerator query carries the full
        #     predicates (with ``reg_date_*``); denominator strips
        #     ``reg_date_*`` so it represents the existing fleet for the
        #     group. The denominator is a separate query.
        denominator_predicates = _build_generic_filters(
            resolved,
            marke=marke,
            modelis=modelis,
            year_from=year_from,
            year_to=year_to,
            # Explicitly DROP reg_date_from / reg_date_to.
            reg_date_from=None,
            reg_date_to=None,
            region=region,
            fuel=fuel,
            body_type=body_type,
            owner_type=owner_type,
            status=effective_status,
            age_min=age_min,
            age_max=age_max,
            mileage_min=mileage_min,
            mileage_max=mileage_max,
            include_zero_mileage=include_zero_mileage,
            origin_country=origin_country,
            origin_bloc=origin_bloc,
        )

        # Numerator: per-group counts within the reg-date window. We ask
        # the helper for a wide-net result (n=1000 — bigger than any
        # realistic axis cardinality) so we can join with the
        # denominator before applying the user's ``n`` cap.
        numerator_rows = await generic_aggregates.top_by_metric(
            ctx.deps.session,
            resolved,
            group_by=group_by,
            metric="import_rate",  # numerator-only count via top_by_metric
            n=1000,
            predicates=numerator_predicates,
            older_than=older_than,
            region_granularity=region_granularity,
            include_zero_mileage=include_zero_mileage,
        )
        denom = await generic_aggregates.import_rate_denominator(
            ctx.deps.session,
            resolved,
            group_by=group_by,
            predicates_no_dates=denominator_predicates,
            region_granularity=region_granularity,
        )
        # Compute ratio per group; keep only groups with a non-zero
        # denominator (otherwise the ratio is undefined). Cap at n.
        group_key = "year" if group_by == "year" else group_by
        ratio_rows: list[dict[str, Any]] = []
        for row in numerator_rows:
            label = row[group_key]
            denom_key = "" if label is None else str(label)
            denom_count = denom.get(denom_key, 0)
            if denom_count == 0:
                continue
            ratio = row["value"] / denom_count
            ratio_rows.append({group_key: label, "value": float(ratio)})
        # Sort + cap.
        ratio_rows.sort(key=lambda r: r["value"], reverse=True)
        rows = ratio_rows[:n]
    else:
        rows = await generic_aggregates.top_by_metric(
            ctx.deps.session,
            resolved,
            group_by=group_by,
            metric=metric,
            n=n,
            predicates=numerator_predicates,
            older_than=older_than,
            region_granularity=region_granularity,
            include_zero_mileage=include_zero_mileage,
        )

    # Build the ChartSpec. The ``x_key`` is the group_by column name as
    # the helper labels it ("year" for year axis; otherwise the axis
    # name itself).
    group_key = "year" if group_by == "year" else group_by
    title = f"Top {n} by {metric} ({group_by})"
    chart = ChartSpec(
        type="bar",
        title=title,
        data=[
            {
                group_key: ("Unknown" if row[group_key] is None else row[group_key]),
                "value": row["value"],
            }
            for row in rows
        ],
        x_key=group_key,
        y_keys=["value"],
        x_label=group_key.capitalize(),
        y_label=_METRIC_Y_LABELS.get(metric, metric),
        stacked=False,
    )

    # Cache the validated payload so a future cache hit re-validates via
    # ``ChartSpec.model_validate`` (cheap; same shape).
    _GENERIC_TOOLS_CACHE[cache_key] = chart.model_dump()
    return chart


# ---------------------------------------------------------------------------
# Tool 13 — get_time_series (``ai-chat-generic-tools`` REQ-3)
# ---------------------------------------------------------------------------

# Granularity → approx-month-multiplier used to compute the default 36-month
# back window via ``_now() - relativedelta(months=36)``. We avoid pulling in
# ``dateutil`` and approximate via 30-day buckets — close enough for the
# wall-clock-relative semantics (the LLM is steered to compute exact ISO
# dates whenever precision matters via the system-prompt rubric).
_DEFAULT_TIME_SERIES_WINDOW_MONTHS = 36

_TimeSeriesMetric = Literal["count", "avg_mileage", "avg_age"]
_TimeSeriesGranularity = Literal["month", "quarter", "year"]
_TimeSeriesGroupBy = Literal["fuel", "body_type", "marke", "region", "owner_type"]

_TIME_SERIES_MULTI_SERIES_CAP = 8


def _subtract_months(d: date, months: int) -> date:
    """Subtract ``months`` from ``d`` calendar-aware (no dateutil).

    Mirrors ``relativedelta(months=...)`` semantics: clamps the day-of-
    month if the target month has fewer days (e.g. 2026-03-31 - 1 month
    becomes 2026-02-28).
    """

    year = d.year
    month = d.month - months
    while month <= 0:
        month += 12
        year -= 1
    while month > 12:
        month -= 12
        year += 1
    # Clamp the day if necessary.
    import calendar

    last_day = calendar.monthrange(year, month)[1]
    day = min(d.day, last_day)
    return date(year, month, day)


async def get_time_series(
    ctx: RunContext[ChatToolDeps],
    metric: _TimeSeriesMetric = "count",
    granularity: _TimeSeriesGranularity = "month",
    group_by: _TimeSeriesGroupBy | None = None,
    snapshot_date: date | None = None,
    *,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    reg_date_from: date | None = None,
    reg_date_to: date | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    body_type: list[str] | None = None,
    owner_type: list[str] | None = None,
    status: Literal["active", "deregistered", "all"] = "active",
    age_min: int | None = None,
    age_max: int | None = None,
    mileage_min: int | None = None,
    mileage_max: int | None = None,
    include_zero_mileage: bool = False,
    origin_country: list[str] | None = None,
    origin_bloc: Literal["Domestic", "EU", "Non-EU", "Unknown"] | None = None,
) -> ChartSpec:
    """Return a registration-date time-series line chart
    (``ai-chat-generic-tools`` REQ-3).

    Use this for "How many new vehicles in Q1 2026" / "Body types growing
    fastest in last 3 years" / "Fuel dominant in last 2 years" style
    questions.

    Buckets vehicles by their first-LT-registration date
    (``PIRM_REG_DATA_LT``). ``granularity`` chooses the bucket size:
      * ``month`` (default) ⇒ ``"YYYY-MM"`` labels.
      * ``quarter`` ⇒ ``"YYYY-QN"`` labels.
      * ``year`` ⇒ ``"YYYY"`` labels.

    ``metric`` ∈ ``count / avg_mileage / avg_age``.

    ``group_by`` (optional) ∈ ``fuel / body_type / marke / region /
    owner_type``. When set, the chart is multi-series (one line per
    distinct value) — capped at top-8 by total count over the window
    plus a single ``Other`` series rolling up the tail.

    Date-window semantics:
      * Pass explicit ``reg_date_from`` / ``reg_date_to`` for an exact
        window (e.g. ``2026-01-01`` / ``2026-03-31`` for "Q1 2026").
      * For relative windows like "last 12 months" / "last 3 years",
        compute the ISO date against today's wall clock at tool-call
        time and pass it as ``reg_date_from``.
      * When BOTH ``reg_date_from`` and ``reg_date_to`` are omitted,
        the default window is the **last 36 months** relative to
        today's wall clock.

    Filter-arg vocabulary — same canonical codes as ``get_count``.
    Anonymised rows (``MARKE = 'Nuasmeninta'``) are excluded in v1.
    Omit ``snapshot_date`` to use the most recent snapshot.
    """

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)

    # ----- Default window resolution (REQ-3 / Q6) ------------------------
    # When BOTH reg_date_from and reg_date_to are missing, the window
    # defaults to the last 36 months relative to wall-clock today.
    effective_reg_date_from = reg_date_from
    effective_reg_date_to = reg_date_to
    if reg_date_from is None and reg_date_to is None:
        now = _now()
        today = now.date()
        effective_reg_date_to = today
        effective_reg_date_from = _subtract_months(
            today, _DEFAULT_TIME_SERIES_WINDOW_MONTHS
        )

    # ----- Cache key ------------------------------------------------------
    cache_kwargs: dict[str, Any] = {
        "metric": metric,
        "granularity": granularity,
        "group_by": group_by,
        "marke": marke,
        "modelis": modelis,
        "year_from": year_from,
        "year_to": year_to,
        "reg_date_from": (
            effective_reg_date_from.isoformat() if effective_reg_date_from else None
        ),
        "reg_date_to": (
            effective_reg_date_to.isoformat() if effective_reg_date_to else None
        ),
        "region": region,
        "fuel": fuel,
        "body_type": body_type,
        "owner_type": owner_type,
        "status": status,
        "age_min": age_min,
        "age_max": age_max,
        "mileage_min": mileage_min,
        "mileage_max": mileage_max,
        "include_zero_mileage": include_zero_mileage,
        "origin_country": origin_country,
        "origin_bloc": origin_bloc,
    }
    cache_key = _generic_tools_cache_key("get_time_series", resolved, cache_kwargs)
    cached = _GENERIC_TOOLS_CACHE.get(cache_key)
    if cached is not None:
        return ChartSpec.model_validate(cached)

    # ----- Region granularity auto-detect (Q3) ---------------------------
    region_granularity: Literal["county", "municipality"] = (
        _classify_region_granularity(region) if group_by == "region" else "county"
    )

    # ----- Build the predicate list once ---------------------------------
    predicates = _build_generic_filters(
        resolved,
        marke=marke,
        modelis=modelis,
        year_from=year_from,
        year_to=year_to,
        reg_date_from=effective_reg_date_from,
        reg_date_to=effective_reg_date_to,
        region=region,
        fuel=fuel,
        body_type=body_type,
        owner_type=owner_type,
        status=status,
        age_min=age_min,
        age_max=age_max,
        mileage_min=mileage_min,
        mileage_max=mileage_max,
        include_zero_mileage=include_zero_mileage,
        origin_country=origin_country,
        origin_bloc=origin_bloc,
    )

    from app.modules.vehicles import generic_aggregates

    if group_by is None:
        # ----- Single-series mode -----------------------------------------
        rows = await generic_aggregates.time_series(
            ctx.deps.session,
            resolved,
            metric=metric,
            granularity=granularity,
            group_by=None,
            predicates=predicates,
            region_granularity=region_granularity,
        )
        chart = ChartSpec(
            type="line",
            title=f"{metric} by {granularity}",
            data=[{"bucket": row["bucket"], "value": row["value"]} for row in rows],
            x_key="bucket",
            y_keys=["value"],
            x_label="Bucket",
            y_label=_METRIC_Y_LABELS.get(metric, metric),
            stacked=False,
        )
        _GENERIC_TOOLS_CACHE[cache_key] = chart.model_dump()
        return chart

    # ----- Multi-series mode ----------------------------------------------
    # Pre-compute the per-series totals over the window so we can pick the
    # top-N + roll the rest into "Other" (REQ-3 / Q5). Reuses the existing
    # ``top_by_metric`` helper with ``metric="count"`` and a wide n cap so
    # we capture every series (fuel / body_type / marke / region /
    # owner_type cardinalities are bounded — fewer than 1000 each).
    totals_rows = await generic_aggregates.top_by_metric(
        ctx.deps.session,
        resolved,
        group_by=group_by,
        metric="count",
        n=1000,
        predicates=predicates,
        region_granularity=region_granularity,
    )
    # Each row is ``{<group_key>: label, "value": count}`` — pull the labels
    # ordered by total count desc.
    series_labels: list[str] = []
    other_labels: list[str] = []
    for idx, row in enumerate(totals_rows):
        # The helper labels the group column with the axis name (or "year"
        # for the year axis — but year isn't a time_series group_by); for
        # other axes it's the axis name itself.
        label_value = row.get(group_by)
        # Skip NULL series labels (None / empty string) — they collapse to
        # an unattributed bucket which we can't usefully name on the chart.
        if label_value is None or label_value == "":
            continue
        label_str = str(label_value)
        if (
            idx < _TIME_SERIES_MULTI_SERIES_CAP
            and len(series_labels) < _TIME_SERIES_MULTI_SERIES_CAP
        ):
            series_labels.append(label_str)
        else:
            other_labels.append(label_str)

    # Issue the multi-series query for the explicit top-N labels.
    top_rows = await generic_aggregates.time_series(
        ctx.deps.session,
        resolved,
        metric=metric,
        granularity=granularity,
        group_by=group_by,
        predicates=predicates,
        region_granularity=region_granularity,
        series_keys=series_labels,
    )

    # Compute the "Other" series only if there are tail labels.
    other_by_bucket: dict[str, Any] = {}
    if other_labels:
        # ``time_series`` only takes one batch of series_keys; for the
        # "Other" rollup we re-issue with the tail labels and sum across
        # them per bucket.
        other_rows = await generic_aggregates.time_series(
            ctx.deps.session,
            resolved,
            metric=metric,
            granularity=granularity,
            group_by=group_by,
            predicates=predicates,
            region_granularity=region_granularity,
            series_keys=other_labels,
        )
        for row in other_rows:
            bucket = row["bucket"]
            running = 0.0
            count = 0
            for label in other_labels:
                value = row.get(label)
                if value is None:
                    continue
                if metric == "count":
                    running += float(value)
                else:
                    running += float(value)
                    count += 1
            if metric == "count":
                other_by_bucket[bucket] = int(running)
            else:
                # For avg metrics, take the simple mean of per-series
                # averages weighted equally — close enough as a "rest of
                # the tail" rollup; precision-sensitive callers should
                # narrow their group_by to fewer values.
                other_by_bucket[bucket] = running / count if count else 0.0

    # Merge top-rows + Other into the final ChartSpec data.
    final_y_keys = list(series_labels)
    if other_labels:
        final_y_keys.append("Other")

    data: list[dict[str, str | int | float]] = []
    for row in top_rows:
        merged: dict[str, str | int | float] = {"bucket": row["bucket"]}
        for label in series_labels:
            value = row.get(label, 0)
            merged[label] = value if value is not None else 0
        if other_labels:
            merged["Other"] = other_by_bucket.get(row["bucket"], 0)
        data.append(merged)

    # Build the chart.
    chart = ChartSpec(
        type="line",
        title=f"{metric} by {granularity} — {group_by}",
        data=data,
        x_key="bucket",
        y_keys=final_y_keys if final_y_keys else ["value"],
        x_label="Bucket",
        y_label=_METRIC_Y_LABELS.get(metric, metric),
        stacked=False,
    )
    _GENERIC_TOOLS_CACHE[cache_key] = chart.model_dump()
    return chart


# ---------------------------------------------------------------------------
# Tool 14 — get_distribution (``ai-chat-generic-tools`` REQ-4)
# ---------------------------------------------------------------------------


_DistributionBucketsOf = Literal[
    "mileage_range",
    "age_range",
    "year_range",
    "registration_year_range",
    "fuel",
    "body_type",
    "marke",
    "region",
    "owner_type",
]
_DistributionGroupBy = Literal["fuel", "body_type", "marke", "region", "owner_type"]

# Top-N + Other cap on the ``group_by`` axis when 2-D cross-tab cardinality
# exceeds this threshold. Mirrors :data:`_TIME_SERIES_MULTI_SERIES_CAP` so
# REQ-3 / REQ-4 use the same Q5-resolved cap.
_DISTRIBUTION_MULTI_SERIES_CAP = 8


async def get_distribution(
    ctx: RunContext[ChatToolDeps],
    buckets_of: _DistributionBucketsOf = "mileage_range",
    group_by: _DistributionGroupBy | None = None,
    snapshot_date: date | None = None,
    *,
    marke: list[str] | None = None,
    modelis: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    reg_date_from: date | None = None,
    reg_date_to: date | None = None,
    region: list[str] | None = None,
    fuel: list[str] | None = None,
    body_type: list[str] | None = None,
    owner_type: list[str] | None = None,
    status: Literal["active", "deregistered", "all"] = "active",
    age_min: int | None = None,
    age_max: int | None = None,
    mileage_min: int | None = None,
    mileage_max: int | None = None,
    include_zero_mileage: bool = False,
    origin_country: list[str] | None = None,
    origin_bloc: Literal["Domestic", "EU", "Non-EU", "Unknown"] | None = None,
) -> ChartSpec:
    """Return a distribution bar chart bucketing vehicles along a chosen
    axis (``ai-chat-generic-tools`` REQ-4).

    Use this for "Distribution by mileage range across fuel types" /
    "Most common engine types by make" / "Age distribution of the active
    fleet" style questions.

    ``buckets_of`` axis ∈ ``mileage_range / age_range / year_range /
    registration_year_range / fuel / body_type / marke / region /
    owner_type``. Range axes use fixed boundaries:
      * ``mileage_range``: ``0-50k, 50-100k, 100-150k, 150-200k,
        200-300k, 300k+`` (and ``0 km (new)`` prepended when
        ``include_zero_mileage=True``).
      * ``age_range``: ``0-3, 4-6, 7-10, 11-15, 16-20, 21+``.
      * ``year_range`` / ``registration_year_range``: ``Pre-1990,
        1990-1999, 2000-2009, 2010-2014, 2015-2019, 2020+``.

    Categorical axes (``fuel / body_type / marke / region / owner_type``)
    emit one x-bucket per distinct value with no bucketing applied,
    sorted by count desc.

    ``group_by`` (optional) ∈ ``fuel / body_type / marke / region /
    owner_type``. When set, the chart is a 2-D cross-tab — rendered as
    a stacked bar (``stacked=True``). The group_by axis is capped at
    top-8 by total count + a single ``Other`` series rolling up the
    tail (REQ-4 / Q5).

    ``include_zero_mileage`` opt-in flag (default ``False``):
      * ``False`` (default): rows with ``RIDA = 0`` are excluded from
        ``mileage_range`` distributions.
      * ``True``: rows with ``RIDA = 0`` are included in a dedicated
        ``0 km (new)`` bucket prepended at the front of the
        ``mileage_range`` sequence. Useful for new-car volume questions.

    Filter-arg vocabulary — same canonical codes as ``get_count``.
    Anonymised rows (``MARKE = 'Nuasmeninta'``) are excluded in v1.
    Omit ``snapshot_date`` to use the most recent snapshot.
    """

    resolved = await _resolve_or_today(ctx.deps.session, snapshot_date)

    # ----- Cache key -----------------------------------------------------
    cache_kwargs: dict[str, Any] = {
        "buckets_of": buckets_of,
        "group_by": group_by,
        "marke": marke,
        "modelis": modelis,
        "year_from": year_from,
        "year_to": year_to,
        "reg_date_from": reg_date_from.isoformat() if reg_date_from else None,
        "reg_date_to": reg_date_to.isoformat() if reg_date_to else None,
        "region": region,
        "fuel": fuel,
        "body_type": body_type,
        "owner_type": owner_type,
        "status": status,
        "age_min": age_min,
        "age_max": age_max,
        "mileage_min": mileage_min,
        "mileage_max": mileage_max,
        "include_zero_mileage": include_zero_mileage,
        "origin_country": origin_country,
        "origin_bloc": origin_bloc,
    }
    cache_key = _generic_tools_cache_key("get_distribution", resolved, cache_kwargs)
    cached = _GENERIC_TOOLS_CACHE.get(cache_key)
    if cached is not None:
        return ChartSpec.model_validate(cached)

    # ----- Build the predicate list once ---------------------------------
    predicates = _build_generic_filters(
        resolved,
        marke=marke,
        modelis=modelis,
        year_from=year_from,
        year_to=year_to,
        reg_date_from=reg_date_from,
        reg_date_to=reg_date_to,
        region=region,
        fuel=fuel,
        body_type=body_type,
        owner_type=owner_type,
        status=status,
        age_min=age_min,
        age_max=age_max,
        mileage_min=mileage_min,
        mileage_max=mileage_max,
        include_zero_mileage=include_zero_mileage,
        origin_country=origin_country,
        origin_bloc=origin_bloc,
    )

    # ----- REQ-7: ``rida > 0`` guard for mileage_range -------------------
    # When buckets_of is ``mileage_range`` and the user has NOT opted in
    # to include zero-mileage rows, the chat-tool body adds the predicate.
    # When the user opts in, we DO NOT add the guard — instead we account
    # for the zero rows out-of-band by prepending a ``0 km (new)`` bucket
    # to the helper's output (the helper itself never sees zero rows
    # because the prepend is computed via a separate count query below).
    zero_mileage_count = 0
    if buckets_of == "mileage_range":
        if include_zero_mileage:
            # Compute the number of RIDA=0 rows under the same predicates
            # so the prepended ``0 km (new)`` bucket has an accurate count.
            zero_predicates = [*predicates, _rida_zero_predicate()]
            from app.modules.vehicles import generic_aggregates as _ga_zero

            zero_mileage_count = await _ga_zero.count_vehicles(
                ctx.deps.session,
                resolved,
                predicates=zero_predicates,
            )
            # Then exclude zero rows from the helper call so the helper's
            # ``mileage_range`` CASE never sees them.
            predicates = [*predicates, _rida_positive_predicate()]
        else:
            # Default: zero rows are dropped from results entirely.
            predicates = [*predicates, _rida_positive_predicate()]

    from app.modules.vehicles import generic_aggregates

    # ----- Single-series mode -------------------------------------------
    if group_by is None:
        rows = await generic_aggregates.distribution(
            ctx.deps.session,
            resolved,
            buckets_of=buckets_of,
            group_by=None,
            predicates=predicates,
        )
        # Prepend the 0 km bucket if include_zero_mileage was requested.
        if buckets_of == "mileage_range" and include_zero_mileage:
            zero_label = generic_aggregates._ZERO_MILEAGE_LABEL
            rows = [
                {"bucket": zero_label, "count": zero_mileage_count},
                *rows,
            ]
        # Drop NULL-bucket rows for categorical axes (NULL labels become
        # the empty-string key from the helper; surface them as
        # "Unknown" only if material — for v1 we drop to keep the chart
        # focused on the named values).
        rows = [row for row in rows if row["bucket"] not in (None, "")]
        chart = ChartSpec(
            type="bar",
            title=f"Distribution by {buckets_of}",
            data=[
                {"bucket": str(row["bucket"]), "count": int(row["count"])} for row in rows
            ],
            x_key="bucket",
            y_keys=["count"],
            x_label="Bucket",
            y_label="Vehicles",
            stacked=False,
        )
        _GENERIC_TOOLS_CACHE[cache_key] = chart.model_dump()
        return chart

    # ----- Multi-series mode --------------------------------------------
    # Pre-compute the per-series totals (sum across buckets for the chosen
    # group_by axis) so we can pick the top-N + roll the rest into "Other"
    # (REQ-4 / Q5). Reuses ``top_by_metric`` with ``metric="count"`` and a
    # wide ``n`` cap so we capture every series.
    region_granularity: Literal["county", "municipality"] = (
        _classify_region_granularity(region) if group_by == "region" else "county"
    )
    totals_rows = await generic_aggregates.top_by_metric(
        ctx.deps.session,
        resolved,
        group_by=group_by,
        metric="count",
        n=1000,
        predicates=predicates,
        region_granularity=region_granularity,
    )
    series_labels: list[str] = []
    other_labels: list[str] = []
    for idx, row in enumerate(totals_rows):
        label_value = row.get(group_by)
        if label_value is None or label_value == "":
            continue
        label_str = str(label_value)
        if (
            idx < _DISTRIBUTION_MULTI_SERIES_CAP
            and len(series_labels) < _DISTRIBUTION_MULTI_SERIES_CAP
        ):
            series_labels.append(label_str)
        else:
            other_labels.append(label_str)

    # Issue the multi-series query for the top-N labels.
    top_rows = await generic_aggregates.distribution(
        ctx.deps.session,
        resolved,
        buckets_of=buckets_of,
        group_by=group_by,
        predicates=predicates,
        series_keys=series_labels,
    )

    # Compute the "Other" series only if there are tail labels.
    other_by_bucket: dict[str, int] = {}
    if other_labels:
        other_rows = await generic_aggregates.distribution(
            ctx.deps.session,
            resolved,
            buckets_of=buckets_of,
            group_by=group_by,
            predicates=predicates,
            series_keys=other_labels,
        )
        for row in other_rows:
            bucket = row["bucket"]
            running = 0
            for label in other_labels:
                value = row.get(label)
                if value is None:
                    continue
                running += int(value)
            other_by_bucket[str(bucket) if bucket is not None else ""] = running

    # Optionally prepend the ``0 km (new)`` bucket to the multi-series
    # data — for v1 we keep it simple: the per-series counts in the
    # zero-mileage bucket are NOT split (chart-side prepend with all
    # series=0 is a confusing chart shape; the LLM should narrate the
    # zero count separately or callers can omit ``group_by`` for the
    # ``0 km (new)`` view). We still compute the row so the bucket appears.
    final_y_keys = list(series_labels)
    if other_labels:
        final_y_keys.append("Other")

    data: list[dict[str, str | int | float]] = []
    if buckets_of == "mileage_range" and include_zero_mileage:
        zero_row: dict[str, str | int | float] = {
            "bucket": generic_aggregates._ZERO_MILEAGE_LABEL,
        }
        # All series default to 0 for the zero-mileage bucket — the chat
        # answer can call out the total separately.
        for label in series_labels:
            zero_row[label] = 0
        if other_labels:
            zero_row["Other"] = zero_mileage_count
        data.append(zero_row)
    for row in top_rows:
        bucket_key = row["bucket"]
        if bucket_key in (None, ""):
            continue
        merged: dict[str, str | int | float] = {"bucket": str(bucket_key)}
        for label in series_labels:
            value = row.get(label, 0)
            merged[label] = int(value) if value is not None else 0
        if other_labels:
            merged["Other"] = other_by_bucket.get(str(bucket_key), 0)
        data.append(merged)

    chart = ChartSpec(
        type="bar",
        title=f"Distribution by {buckets_of} — {group_by}",
        data=data,
        x_key="bucket",
        y_keys=final_y_keys if final_y_keys else ["count"],
        x_label="Bucket",
        y_label="Vehicles",
        stacked=True,
    )
    _GENERIC_TOOLS_CACHE[cache_key] = chart.model_dump()
    return chart


def _rida_zero_predicate() -> ColumnElement[bool]:
    """Helper — predicate ``rida = 0`` for the ``include_zero_mileage`` path.

    Imported lazily to keep the chat module decoupled from the
    vehicles-models import at module-import time (mirrors the existing
    convention of inline imports inside tool bodies).
    """

    from app.modules.vehicles.models import VehicleSnapshot

    return VehicleSnapshot.rida == 0


def _rida_positive_predicate() -> ColumnElement[bool]:
    """Helper — predicate ``rida > 0`` for the default-exclude path."""

    from app.modules.vehicles.models import VehicleSnapshot

    return VehicleSnapshot.rida > 0


# ---------------------------------------------------------------------------
# Registry factory — T04's :class:`Agent` constructor consumes this
# ---------------------------------------------------------------------------


def build_tools() -> list[Tool[ChatToolDeps]]:
    """Build the :class:`pydantic_ai.Tool` instances for the chat agent.

    T04's :func:`agent.build_agent` calls this when constructing the
    Pydantic AI :class:`Agent` so every tool registered with the agent
    has the same docstring / arg schema / wrapping that this module
    exposes individually for direct unit testing.

    Pydantic AI infers the LLM-visible schema (name, description,
    JSON-arg shape) from each function's signature + docstring; we do
    NOT pass explicit ``name=`` / ``description=`` overrides so the
    docstring stays the single source of truth.

    Returns 15 tools after the AI-1 Phase 2 Gemini lookup landed (10
    narrow + ``get_count`` + ``get_top_by_metric`` + ``get_time_series``
    + ``get_distribution`` + ``lookup_service_schedule``). The
    Phase 2 ``lookup_service_schedule`` tool is callable from the chat
    agent but does NOT persist rows to ``service_schedule`` — DB
    upserts happen exclusively from the CLI warm loop per ADR-0029
    Pinned Decision #7.
    """
    # Lazy-imported here so the chat tools module retains its narrow
    # import surface (the parts module is otherwise unrelated to
    # ``chat.tools``). Importing at function-call time also keeps the
    # chat module out of the ``upsert_service_schedule_rows`` import
    # graph entirely (verified by a unit test in the parts module).
    from app.modules.parts.gemini_lookup import lookup_service_schedule

    return [
        Tool(get_total),
        Tool(get_top_brands),
        Tool(get_top_models),
        Tool(get_by_year),
        Tool(get_by_region),
        Tool(get_by_fuel_detail),
        Tool(get_ev_adoption_by_year),
        Tool(get_age_mileage_matrix),
        Tool(get_origin_bloc_breakdown),
        Tool(get_by_origin),
        Tool(get_count),
        Tool(get_top_by_metric),
        Tool(get_time_series),
        Tool(get_distribution),
        Tool(lookup_service_schedule),
    ]


__all__ = [
    "AgeMileageMatrix",
    "AgeMileageMatrixCell",
    "ChatToolDeps",
    "build_tools",
    "get_age_mileage_matrix",
    "get_by_fuel_detail",
    "get_by_origin",
    "get_by_region",
    "get_by_year",
    "get_count",
    "get_distribution",
    "get_ev_adoption_by_year",
    "get_origin_bloc_breakdown",
    "get_time_series",
    "get_top_brands",
    "get_top_by_metric",
    "get_top_models",
    "get_total",
]

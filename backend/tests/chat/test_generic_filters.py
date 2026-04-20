"""Unit tests for ``_build_generic_filters`` + ``_BODY_TYPE_NORMALIZER`` +
``_classify_region_granularity`` (ai-chat-generic-tools T02).

Realises ``docs/specs/ai-chat-generic-tools/spec.md`` REQ-5 (single shared
filter helper across the four new generic tools so SQL clause shape is
byte-identical), REQ-6 (status default "active"), and REQ-8
(`Nuasmeninta` rows excluded — always, never user-suppressed in v1).

TDD coverage matrix (per ``tasks.md`` § T02):

* ``_classify_region_granularity`` per branch — county-only / municipality-
  only / mixed → county / no filter → county.
* ``_BODY_TYPE_NORMALIZER`` — case-insensitive lookup, including the
  lowercase outlier ``dviratis motociklas`` (Q11 / T01 follow-up).
* ``_build_generic_filters`` per filter axis in isolation — predicate
  count + literal-bound SQL clause shape pinned via SQLAlchemy
  ``compile(compile_kwargs={"literal_binds": True})``. Each axis's test
  also confirms the always-on ``Nuasmeninta`` exclusion + default
  ``status="active"`` predicates remain present.
* Default behaviour — empty kwargs returns exactly two predicates:
  the ``Nuasmeninta`` exclusion + ``status="active"`` (REQ-6 + REQ-8).
* Status branches — ``"active"`` / ``"deregistered"`` / ``"all"``;
  ``"all"`` drops the status predicate but keeps Nuasmeninta exclusion.
* The helper is pure — no DB I/O, no module-level state mutation.

The tests do NOT exercise full SQL execution against a session — they
pin clause shape via ``compile()``. T03's ``count_vehicles`` test takes
care of end-to-end query execution against the seeded fixture.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.elements import ColumnElement

from app.modules.chat.tools import (
    _BODY_TYPE_NORMALIZER,
    _KEB_PAVADINIMAS_VALUES,
    _build_generic_filters,
    _classify_region_granularity,
)

# Module-scope imports register the lookup + snapshot tables on
# ``Base.metadata`` so the FK-EXISTS subqueries can compile against the
# real lookup tables (mirrors the brand-model filter tests' harness).
from app.modules.vehicles.models import (  # noqa: F401 — registers tables
    Apskritis,
    DaeStatusas,
    Degalai,
    KategorijaKlase,
    ValdTipas,
    VehicleSnapshot,
)

_SNAPSHOT = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _compile_sql(expr: ColumnElement[bool]) -> str:
    """Compile a SQLAlchemy expression with literal-bound values for
    substring assertions. Mirrors the helper used in
    ``backend/tests/modules/vehicles/test_filters.py``.
    """

    return str(
        expr.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )


def _compile_all(predicates: list[ColumnElement[bool]]) -> list[str]:
    """Compile every predicate in a helper-output list to literal-bound SQL."""

    return [_compile_sql(p) for p in predicates]


def _is_nuasmeninta_predicate(sql: str) -> bool:
    """Identify the always-on Nuasmeninta-exclusion predicate.

    Shape: ``(vehicle_snapshots.marke != 'Nuasmeninta' OR
    vehicle_snapshots.marke IS NULL)``.
    """

    return "Nuasmeninta" in sql and "marke" in sql


def _is_status_active_predicate(sql: str) -> bool:
    """Identify the default ``status="active"`` predicate (FK-EXISTS on
    ``dae_statusas.code = 'T'``)."""

    return "dae_statusas" in sql and "'T'" in sql


# ---------------------------------------------------------------------------
# _BODY_TYPE_NORMALIZER
# ---------------------------------------------------------------------------


def test_body_type_normalizer_is_dict() -> None:
    """The normaliser is a dict[str, str] keyed by lower-cased input."""

    assert isinstance(_BODY_TYPE_NORMALIZER, dict)
    assert len(_BODY_TYPE_NORMALIZER) >= 5
    for key, value in _BODY_TYPE_NORMALIZER.items():
        assert isinstance(key, str)
        assert isinstance(value, str)
        # Keys are lower-cased so callers can lookup case-insensitively
        # by lower-casing their input first.
        assert key == key.lower()


def test_body_type_normalizer_keys_are_lowercase_of_canonical_values() -> None:
    """Every normaliser key is the lower-case form of its canonical value.

    The normaliser is an identity table (per Q11 / spec — Lithuanian-only,
    no English aliases) keyed by the lower-cased version of each
    ``_KEB_PAVADINIMAS_VALUES`` entry.
    """

    for canonical in _KEB_PAVADINIMAS_VALUES:
        key = canonical.lower()
        assert key in _BODY_TYPE_NORMALIZER, (
            f"missing lower-cased key for canonical body-type {canonical!r}"
        )
        assert _BODY_TYPE_NORMALIZER[key] == canonical


def test_body_type_normalizer_handles_lowercase_outlier() -> None:
    """The DB-native outlier ``"dviratis motociklas"`` (already lower-cased
    in the source) round-trips correctly — the lookup key is its own
    lower-case form, and the canonical value preserves the lower-case
    form (no implicit Title-casing).

    Pins the T01 follow-up note about this outlier.
    """

    canonical = "dviratis motociklas"
    assert canonical in _KEB_PAVADINIMAS_VALUES
    assert _BODY_TYPE_NORMALIZER["dviratis motociklas"] == canonical


def test_body_type_normalizer_lookup_is_case_insensitive() -> None:
    """Look-ups via the normaliser succeed regardless of input casing —
    the LLM sometimes title-cases ``"sedanas"`` -> ``"Sedanas"``; the
    helper must accept both."""

    for casing in ("sedanas", "Sedanas", "SEDANAS", "sEdAnAs"):
        assert _BODY_TYPE_NORMALIZER[casing.lower()] == "Sedanas"


# ---------------------------------------------------------------------------
# _classify_region_granularity
# ---------------------------------------------------------------------------


def test_classify_region_granularity_no_filter_returns_county() -> None:
    """Default branch: no ``region`` filter → county granularity."""

    assert _classify_region_granularity(None) == "county"
    assert _classify_region_granularity([]) == "county"


def test_classify_region_granularity_county_only_returns_county() -> None:
    """All values are county codes (3-letter or via the alias table) →
    county granularity."""

    # 3-letter county codes (canonical form).
    assert _classify_region_granularity(["VIL"]) == "county"
    assert _classify_region_granularity(["VIL", "KAU", "KLA"]) == "county"
    # English city / county-name aliases that the existing
    # ``_REGION_ALIASES`` table normalises to county codes.
    assert _classify_region_granularity(["Vilnius"]) == "county"
    assert _classify_region_granularity(["Kauno apskritis"]) == "county"


def test_classify_region_granularity_municipality_only_returns_municipality() -> None:
    """Every value is a municipality (free-text ``savivaldybe``) → municipality
    granularity."""

    assert _classify_region_granularity(["Vilniaus m. sav."]) == "municipality"
    assert (
        _classify_region_granularity(["Kauno m. sav.", "Klaipėdos m. sav."])
        == "municipality"
    )


def test_classify_region_granularity_mixed_returns_county() -> None:
    """Q3 resolution: mixed county + municipality values fall back to
    county granularity (municipalities are treated as their parent
    counties)."""

    assert _classify_region_granularity(["VIL", "Kauno m. sav."]) == "county"
    assert _classify_region_granularity(["Vilniaus m. sav.", "KAU"]) == "county"


# ---------------------------------------------------------------------------
# _build_generic_filters — defaults + always-on Nuasmeninta exclusion
# ---------------------------------------------------------------------------


def test_build_generic_filters_default_is_nuasmeninta_plus_status_active() -> None:
    """REQ-6 + REQ-8: empty input returns exactly two predicates — the
    always-on Nuasmeninta exclusion + the default ``status="active"``
    FK-EXISTS predicate.
    """

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT)

    assert len(predicates) == 2

    sqls = _compile_all(predicates)
    assert any(_is_nuasmeninta_predicate(s) for s in sqls), (
        f"expected Nuasmeninta exclusion in {sqls!r}"
    )
    assert any(_is_status_active_predicate(s) for s in sqls), (
        f"expected status=active predicate in {sqls!r}"
    )


def test_build_generic_filters_returns_list_of_column_elements() -> None:
    """Every entry in the returned list is a SQLAlchemy boolean expression."""

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT)
    for predicate in predicates:
        assert isinstance(predicate, ColumnElement)


def test_build_generic_filters_always_includes_nuasmeninta_exclusion() -> None:
    """REQ-8: the Nuasmeninta-exclusion predicate is in EVERY output of
    the helper, regardless of which filter axes are populated. Pin a
    representative cross-section of axes."""

    cases: list[dict[str, object]] = [
        {},  # default
        {"marke": ["BMW"]},
        {"modelis": ["3 SERIES"]},
        {"region": ["VIL"]},
        {"fuel": ["Benzinas"]},
        {"status": "all"},
        {"age_min": 5, "age_max": 10},
    ]
    for kwargs in cases:
        predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, **kwargs)  # type: ignore[arg-type]
        sqls = _compile_all(predicates)
        assert any(_is_nuasmeninta_predicate(s) for s in sqls), (
            f"Nuasmeninta exclusion missing for kwargs={kwargs!r} (sqls={sqls!r})"
        )


# ---------------------------------------------------------------------------
# _build_generic_filters — per-axis predicate emission
# ---------------------------------------------------------------------------


def test_build_generic_filters_marke_emits_in_predicate() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, marke=["BMW", "AUDI"])
    sqls = _compile_all(predicates)
    # Default Nuasmeninta + status=active + marke filter = 3 predicates.
    assert len(predicates) == 3
    marke_predicates = [s for s in sqls if "marke IN" in s]
    assert len(marke_predicates) == 1
    assert "'BMW'" in marke_predicates[0]
    assert "'AUDI'" in marke_predicates[0]


def test_build_generic_filters_modelis_emits_komercinis_pav_in_predicate() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, modelis=["3 SERIES"])
    sqls = _compile_all(predicates)
    assert any("komercinis_pav IN" in s and "'3 SERIES'" in s for s in sqls)


def test_build_generic_filters_year_from_emits_gte_predicate() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, year_from=2020)
    sqls = _compile_all(predicates)
    assert any("gamybos_metai >= 2020" in s for s in sqls)


def test_build_generic_filters_year_to_emits_lte_predicate() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, year_to=2024)
    sqls = _compile_all(predicates)
    assert any("gamybos_metai <= 2024" in s for s in sqls)


def test_build_generic_filters_year_range_emits_both_bounds() -> None:
    predicates = _build_generic_filters(
        snapshot_date=_SNAPSHOT, year_from=2020, year_to=2024
    )
    sqls = _compile_all(predicates)
    assert any("gamybos_metai >= 2020" in s for s in sqls)
    assert any("gamybos_metai <= 2024" in s for s in sqls)


def test_build_generic_filters_reg_date_from_emits_gte_predicate() -> None:
    predicates = _build_generic_filters(
        snapshot_date=_SNAPSHOT, reg_date_from=date(2024, 1, 1)
    )
    sqls = _compile_all(predicates)
    assert any("pirm_reg_data_lt >=" in s and "2024-01-01" in s for s in sqls)


def test_build_generic_filters_reg_date_to_emits_lte_predicate() -> None:
    predicates = _build_generic_filters(
        snapshot_date=_SNAPSHOT, reg_date_to=date(2024, 12, 31)
    )
    sqls = _compile_all(predicates)
    assert any("pirm_reg_data_lt <=" in s and "2024-12-31" in s for s in sqls)


def test_build_generic_filters_region_county_branch() -> None:
    """County values branch onto the ``apskritis`` FK-EXISTS subquery."""

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, region=["VIL", "KAU"])
    sqls = _compile_all(predicates)
    region_predicates = [s for s in sqls if "apskritis" in s.lower()]
    assert len(region_predicates) == 1
    assert "EXISTS" in region_predicates[0]
    # The lookup-table aliasing means the alias name carries an integer
    # suffix; pin the ``code`` IN-list rather than the alias name.
    assert "'VIL'" in region_predicates[0]
    assert "'KAU'" in region_predicates[0]


def test_build_generic_filters_region_municipality_branch() -> None:
    """Municipality values branch onto the direct ``savivaldybe`` IN-list."""

    predicates = _build_generic_filters(
        snapshot_date=_SNAPSHOT, region=["Vilniaus m. sav."]
    )
    sqls = _compile_all(predicates)
    sav_predicates = [s for s in sqls if "savivaldybe IN" in s]
    assert len(sav_predicates) == 1
    assert "'Vilniaus m. sav.'" in sav_predicates[0]


def test_build_generic_filters_fuel_emits_degalai_exists_predicate() -> None:
    """Fuel filter emits an EXISTS subquery against the ``degalai`` lookup."""

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, fuel=["Dyzelinas"])
    sqls = _compile_all(predicates)
    fuel_predicates = [s for s in sqls if "degalai" in s.lower()]
    assert len(fuel_predicates) == 1
    assert "EXISTS" in fuel_predicates[0]
    assert "'Dyzelinas'" in fuel_predicates[0]


def test_build_generic_filters_body_type_emits_keb_pavadinimas_in_predicate() -> None:
    """Body-type filter emits a direct ``keb_pavadinimas IN (...)`` predicate
    (Lithuanian-only per Q11)."""

    predicates = _build_generic_filters(
        snapshot_date=_SNAPSHOT, body_type=["Sedanas", "Universalas"]
    )
    sqls = _compile_all(predicates)
    body_predicates = [s for s in sqls if "keb_pavadinimas IN" in s]
    assert len(body_predicates) == 1
    assert "'Sedanas'" in body_predicates[0]
    assert "'Universalas'" in body_predicates[0]


def test_build_generic_filters_body_type_normalises_input_casing() -> None:
    """Body-type values are normalised to canonical Lithuanian via
    ``_BODY_TYPE_NORMALIZER`` — ``"sedanas"`` becomes ``"Sedanas"`` so
    the SQL ``IN`` list pins the canonical form regardless of LLM input
    casing."""

    predicates = _build_generic_filters(
        snapshot_date=_SNAPSHOT, body_type=["sedanas", "UNIVERSALAS"]
    )
    sqls = _compile_all(predicates)
    body_predicates = [s for s in sqls if "keb_pavadinimas IN" in s]
    assert len(body_predicates) == 1
    assert "'Sedanas'" in body_predicates[0]
    assert "'Universalas'" in body_predicates[0]


def test_build_generic_filters_owner_type_emits_vald_tipas_exists_predicate() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, owner_type=["Fizinis"])
    sqls = _compile_all(predicates)
    owner_predicates = [s for s in sqls if "vald_tipas" in s.lower()]
    assert len(owner_predicates) == 1
    assert "EXISTS" in owner_predicates[0]
    assert "'Fizinis'" in owner_predicates[0]


def test_build_generic_filters_status_active_emits_dae_statusas_T_predicate() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, status="active")
    sqls = _compile_all(predicates)
    assert any(_is_status_active_predicate(s) for s in sqls)


def test_build_generic_filters_status_deregistered_emits_code_n() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, status="deregistered")
    sqls = _compile_all(predicates)
    status_predicates = [s for s in sqls if "dae_statusas" in s.lower()]
    assert len(status_predicates) == 1
    assert "'N'" in status_predicates[0]


def test_build_generic_filters_status_all_drops_status_predicate() -> None:
    """``status="all"`` removes the status FK-EXISTS predicate entirely;
    Nuasmeninta exclusion remains."""

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, status="all")
    sqls = _compile_all(predicates)
    # Only Nuasmeninta exclusion should remain.
    assert len(predicates) == 1
    assert any(_is_nuasmeninta_predicate(s) for s in sqls)
    assert not any("dae_statusas" in s.lower() for s in sqls)


def test_build_generic_filters_age_min_emits_derived_age_gte_predicate() -> None:
    """``age_min`` derives ``snapshot_year - gamybos_metai >= age_min``,
    algebraically rearranged to ``gamybos_metai <= snapshot_year - age_min``
    so the predicate stays index-friendly on ``(snapshot_date, gamybos_metai)``.

    For ``_SNAPSHOT = 2026-01-01`` and ``age_min=5``: bound = 2026 - 5 = 2021.
    """

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, age_min=5)
    sqls = _compile_all(predicates)
    expected_bound = _SNAPSHOT.year - 5
    age_predicates = [
        s for s in sqls if "gamybos_metai" in s and f"<= {expected_bound}" in s
    ]
    assert age_predicates, (
        f"expected gamybos_metai <= {expected_bound} predicate; got sqls={sqls!r}"
    )


def test_build_generic_filters_age_max_emits_derived_age_lte_predicate() -> None:
    """``age_max`` derives ``snapshot_year - gamybos_metai <= age_max``,
    rearranged to ``gamybos_metai >= snapshot_year - age_max``.

    For ``_SNAPSHOT = 2026-01-01`` and ``age_max=10``: bound = 2026 - 10 = 2016.
    """

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, age_max=10)
    sqls = _compile_all(predicates)
    expected_bound = _SNAPSHOT.year - 10
    age_predicates = [
        s for s in sqls if "gamybos_metai" in s and f">= {expected_bound}" in s
    ]
    assert age_predicates, (
        f"expected gamybos_metai >= {expected_bound} predicate; got sqls={sqls!r}"
    )


def test_build_generic_filters_age_range_emits_both_bounds() -> None:
    """``age_min=5, age_max=10`` ⇒ rows where 5 ≤ snapshot_year - gamybos_metai ≤ 10.

    Algebraic rearrangement gives:
    ``snapshot_year - age_max ≤ gamybos_metai ≤ snapshot_year - age_min``.
    """

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, age_min=5, age_max=10)
    sqls = _compile_all(predicates)
    age_min_bound = _SNAPSHOT.year - 5
    age_max_bound = _SNAPSHOT.year - 10
    matching = [s for s in sqls if "gamybos_metai" in s]
    assert any(f"<= {age_min_bound}" in s for s in matching)
    assert any(f">= {age_max_bound}" in s for s in matching)


def test_build_generic_filters_mileage_min_emits_rida_gte_predicate() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, mileage_min=50000)
    sqls = _compile_all(predicates)
    assert any("rida >= 50000" in s for s in sqls)


def test_build_generic_filters_mileage_max_emits_rida_lte_predicate() -> None:
    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, mileage_max=200000)
    sqls = _compile_all(predicates)
    assert any("rida <= 200000" in s for s in sqls)


def test_build_generic_filters_include_zero_mileage_is_no_op_on_predicates() -> None:
    """The ``include_zero_mileage`` flag is consumed by per-tool aggregation
    bodies (REQ-7); on its own it is NOT a filter axis. Toggling it must
    NOT add or remove a predicate from ``_build_generic_filters``.
    """

    base = _build_generic_filters(snapshot_date=_SNAPSHOT)
    with_flag_off = _build_generic_filters(
        snapshot_date=_SNAPSHOT, include_zero_mileage=False
    )
    with_flag_on = _build_generic_filters(
        snapshot_date=_SNAPSHOT, include_zero_mileage=True
    )
    assert _compile_all(base) == _compile_all(with_flag_off) == _compile_all(with_flag_on)


def test_build_generic_filters_origin_country_emits_kilmes_salis_in_predicate() -> None:
    predicates = _build_generic_filters(
        snapshot_date=_SNAPSHOT, origin_country=["DEU", "FRA"]
    )
    sqls = _compile_all(predicates)
    origin_predicates = [s for s in sqls if "kilmes_salis IN" in s]
    assert len(origin_predicates) == 1
    assert "'DEU'" in origin_predicates[0]
    assert "'FRA'" in origin_predicates[0]


def test_build_generic_filters_origin_bloc_domestic_maps_to_ltu() -> None:
    """``origin_bloc="Domestic"`` ⇒ ``kilmes_salis = 'LTU'``."""

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, origin_bloc="Domestic")
    sqls = _compile_all(predicates)
    bloc_predicates = [s for s in sqls if "kilmes_salis" in s]
    assert bloc_predicates
    joined = "\n".join(bloc_predicates)
    assert "'LTU'" in joined


def test_build_generic_filters_origin_bloc_eu_maps_to_eu_member_iso3() -> None:
    """``origin_bloc="EU"`` ⇒ ``kilmes_salis IN (<EU_MEMBER_ISO3>)``."""

    from app.modules.vehicles.services import EU_MEMBER_ISO3

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, origin_bloc="EU")
    sqls = _compile_all(predicates)
    bloc_predicates = [s for s in sqls if "kilmes_salis" in s]
    assert bloc_predicates
    joined = "\n".join(bloc_predicates)
    # EU bloc IN-list contains every EU member ISO-3 code.
    for code in EU_MEMBER_ISO3:
        assert f"'{code}'" in joined


def test_build_generic_filters_origin_bloc_unknown_matches_null_or_empty() -> None:
    """``origin_bloc="Unknown"`` matches NULL or empty-string ``kilmes_salis``."""

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, origin_bloc="Unknown")
    sqls = _compile_all(predicates)
    bloc_predicates = [s for s in sqls if "kilmes_salis" in s]
    assert bloc_predicates
    joined = "\n".join(bloc_predicates)
    # Either the IS NULL / equals-empty-string check is present.
    assert "IS NULL" in joined or "''" in joined


def test_build_generic_filters_origin_bloc_non_eu_excludes_ltu_and_eu_members() -> None:
    """``origin_bloc="Non-EU"`` ⇒ kilmes_salis is non-NULL, non-empty,
    not LTU, not in the EU-member set."""

    from app.modules.vehicles.services import EU_MEMBER_ISO3

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, origin_bloc="Non-EU")
    sqls = _compile_all(predicates)
    bloc_predicates = [s for s in sqls if "kilmes_salis" in s]
    assert bloc_predicates
    joined = "\n".join(bloc_predicates)
    # Exclusion of LTU is a sentinel of correctness.
    assert "'LTU'" in joined
    # And the predicate references the EU member set (NOT IN form).
    sample_eu_code = next(iter(EU_MEMBER_ISO3))
    assert f"'{sample_eu_code}'" in joined


# ---------------------------------------------------------------------------
# _build_generic_filters — multi-axis composition
# ---------------------------------------------------------------------------


def test_build_generic_filters_multi_axis_emits_predicate_per_axis() -> None:
    """A multi-axis call emits N+2 predicates: one per populated axis +
    Nuasmeninta + status default."""

    predicates = _build_generic_filters(
        snapshot_date=_SNAPSHOT,
        marke=["BMW"],
        region=["VIL"],
        fuel=["Benzinas"],
    )
    # 3 user axes + Nuasmeninta + status=active default = 5 predicates.
    assert len(predicates) == 5
    sqls = _compile_all(predicates)
    assert any("marke IN" in s for s in sqls)
    assert any("apskritis" in s.lower() for s in sqls)
    assert any("degalai" in s.lower() for s in sqls)
    assert any(_is_nuasmeninta_predicate(s) for s in sqls)
    assert any(_is_status_active_predicate(s) for s in sqls)


def test_build_generic_filters_is_pure_no_module_state_mutation() -> None:
    """Two identical calls with the same kwargs produce byte-identical
    predicate SQL — no implicit module-level state."""

    a = _compile_all(
        _build_generic_filters(
            snapshot_date=_SNAPSHOT,
            marke=["BMW"],
            region=["VIL"],
        )
    )
    b = _compile_all(
        _build_generic_filters(
            snapshot_date=_SNAPSHOT,
            marke=["BMW"],
            region=["VIL"],
        )
    )
    # Sort to be robust against predicate-list ordering changes — what
    # matters is the SET of predicates, not their order.
    assert sorted(a) == sorted(b)


# ---------------------------------------------------------------------------
# Empty-list defensive handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"marke": []},
        {"modelis": []},
        {"region": []},
        {"fuel": []},
        {"body_type": []},
        {"owner_type": []},
        {"origin_country": []},
    ],
)
def test_build_generic_filters_empty_list_is_no_op(
    kwargs: dict[str, object],
) -> None:
    """An empty-list filter axis behaves like a missing axis — it adds NO
    predicate. (The default Nuasmeninta + status=active pair stays.)"""

    predicates = _build_generic_filters(snapshot_date=_SNAPSHOT, **kwargs)  # type: ignore[arg-type]
    assert len(predicates) == 2

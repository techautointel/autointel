"""T03 — unit tests for the type-coercion + derived-column helpers (REQ-1, REQ-6).

These are **pure-function** tests — no DB, no async, no fixtures beyond
``caplog``. They cover:

- ``parse_int`` / ``parse_float`` / ``parse_date`` (forgiving coercion):

  * empty string → ``None`` (no parse-failure log; empty is the publisher's
    expected "field absent" marker, not a data error).
  * literal ``"--"`` → ``None`` (publisher's missing-value sentinel; expected,
    not a data error).
  * literal ``"Nuasmeninta"`` → ``None`` for typed parsers (the anonymization
    marker is a string, so int/float/date parsers correctly reject it; this is
    expected behaviour, not a real parse failure — no log line emitted).
  * Whitespace-padded valid values parse cleanly (publisher occasionally pads).
  * Truly malformed values (e.g. ``"abc"`` for int, ``"foo-bar"`` for date)
    return ``None`` AND emit a debug log on the ``vehicles.parse_failure``
    logger so silent data-quality drift is auditable per REQ-6.
  * The 18M-kg outlier (``"18000130"`` for ``MAKS_MASE``) parses as ``int``
    — these helpers do NOT range-check; that's a downstream concern.

- ``compute_derived_columns`` (REQ-1 derived columns + vehicle-age-fallback
  REQ-1 / REQ-6):

  * All-null source dates → ``(None, None, None, None)`` (the new 4-tuple).
  * Happy path: ``snapshot_date.year - GAMYBOS_METAI`` with source tag
    ``'gamybos_metai'``.
  * ``imported_as_used`` is ``True`` iff ``PIRM_REG_DATA < PIRM_REG_DATA_LT``
    (strict less-than).
  * Equal first-registration dates → ``imported_as_used = False``.
  * The full 8-bucket presence matrix from vehicle-age-fallback REQ-1 /
    REQ-6 acceptance — every combination of (``GAMYBOS_METAI`` x
    ``PIRM_REG_DATA`` x ``PIRM_REG_DATA_LT``) presence asserts the
    chosen ``vehicle_age_years_source`` label and the resulting age.

REQ-6's contract: NEVER raise on bad input — always log + return ``None``.
The ``caplog`` assertions confirm the debug log fires with the column name
and the offending raw value so downstream operators can grep import-day
logs for unexpected drift.
"""

from __future__ import annotations

import logging
from datetime import date

import pytest

from app.modules.vehicles.services import (
    _FUEL_CATEGORY_DESCRIPTIONS,
    compute_derived_columns,
    compute_fuel_category,
    parse_date,
    parse_float,
    parse_int,
)

# --- parse_int -------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", None),  # empty → None, no log
        ("--", None),  # publisher's missing-value sentinel → None, no log
        ("Nuasmeninta", None),  # anonymization marker → None, no log
        ("1234", 1234),
        ("  42  ", 42),  # whitespace-padded valid
        ("18000130", 18_000_130),  # 18 M-kg outlier — NOT range-checked
        ("0", 0),
        ("-5", -5),
    ],
)
def test_parse_int_known_inputs(
    raw: str,
    expected: int | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="vehicles.parse_failure")
    assert parse_int(raw, column="MAKS_MASE") == expected
    # Expected sentinels and valid values must NOT emit parse-failure logs.
    assert not caplog.records


def test_parse_int_malformed_returns_none_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-6: a truly malformed int value returns None AND emits a debug log."""

    caplog.set_level(logging.DEBUG, logger="vehicles.parse_failure")
    assert parse_int("abc", column="GAMYBOS_METAI") is None
    assert any(
        "GAMYBOS_METAI" in record.getMessage() and "abc" in record.getMessage()
        for record in caplog.records
    ), "expected a vehicles.parse_failure debug log naming column + raw value"


def test_parse_int_float_string_is_malformed(caplog: pytest.LogCaptureFixture) -> None:
    """A float-shaped string ('12.5') is NOT a valid int → None + log."""

    caplog.set_level(logging.DEBUG, logger="vehicles.parse_failure")
    assert parse_int("12.5", column="GALIA") is None
    assert caplog.records, "expected a parse-failure log for non-int input"


# --- parse_float -----------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", None),
        ("--", None),
        ("Nuasmeninta", None),
        ("1234.56", 1234.56),
        ("  3.14  ", 3.14),  # whitespace-padded valid
        ("0", 0.0),
        ("1234", 1234.0),  # int literal also parses as float
        ("-2.5", -2.5),
    ],
)
def test_parse_float_known_inputs(
    raw: str,
    expected: float | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="vehicles.parse_failure")
    assert parse_float(raw, column="GALIA_ELEKTR") == expected
    assert not caplog.records


def test_parse_float_malformed_returns_none_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="vehicles.parse_failure")
    assert parse_float("not-a-number", column="GALIA_ELEKTR") is None
    assert any(
        "GALIA_ELEKTR" in record.getMessage() and "not-a-number" in record.getMessage()
        for record in caplog.records
    )


# --- parse_date ------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", None),
        ("--", None),
        ("Nuasmeninta", None),
        ("2024-11-18", date(2024, 11, 18)),
        ("  2024-11-18  ", date(2024, 11, 18)),  # whitespace-padded valid
        ("2026-01-01", date(2026, 1, 1)),
    ],
)
def test_parse_date_known_inputs(
    raw: str,
    expected: date | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="vehicles.parse_failure")
    assert parse_date(raw, column="PIRM_REG_DATA") == expected
    assert not caplog.records


def test_parse_date_malformed_returns_none_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="vehicles.parse_failure")
    assert parse_date("foo-bar", column="PIRM_REG_DATA") is None
    assert any(
        "PIRM_REG_DATA" in record.getMessage() and "foo-bar" in record.getMessage()
        for record in caplog.records
    )


def test_parse_date_wrong_format_returns_none_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A US-style ``MM/DD/YYYY`` is not the publisher's ISO format → None + log."""

    caplog.set_level(logging.DEBUG, logger="vehicles.parse_failure")
    assert parse_date("11/18/2024", column="PIRM_REG_DATA_LT") is None
    assert caplog.records


def test_parse_int_never_raises_on_arbitrary_garbage() -> None:
    """REQ-6 hardening: NEVER raise. Any string returns None gracefully."""

    for garbage in ("", "--", "Nuasmeninta", "abc", "12.5x", "∞", "  ", "\x00"):
        assert parse_int(garbage, column="X") is None


def test_parse_float_never_raises_on_arbitrary_garbage() -> None:
    for garbage in ("", "--", "Nuasmeninta", "abc", "1,2,3", "∞", "\t", "\x00"):
        result = parse_float(garbage, column="X")
        # Some Python versions parse "∞" as float('inf'); we accept either a
        # finite-or-inf float or None. The contract is just "no raise".
        assert result is None or isinstance(result, float)


def test_parse_date_never_raises_on_arbitrary_garbage() -> None:
    for garbage in ("", "--", "Nuasmeninta", "abc", "2024", "2024-13-99", "\x00"):
        assert parse_date(garbage, column="X") is None


# --- compute_derived_columns -----------------------------------------------


def test_compute_derived_columns_all_null_source_returns_all_none() -> None:
    """All-null source → all four derived columns NULL (incl. source tag)."""

    result = compute_derived_columns(
        snapshot_date=date(2026, 1, 1),
        production_year=None,
        first_registration=None,
        first_lt_registration=None,
    )
    assert result == (None, None, None, None)


def test_compute_derived_columns_happy_path() -> None:
    """REQ-1 happy path: snapshot 2026-01-01 + GAMYBOS_METAI=2018 → age 8.

    Source tag is ``'gamybos_metai'`` — production year wins over the
    fallback dates.
    """

    age, source, years_lt, imported_used = compute_derived_columns(
        snapshot_date=date(2026, 1, 1),
        production_year=2018,
        first_registration=date(2016, 5, 1),
        first_lt_registration=date(2024, 11, 18),
    )
    assert age == 8
    assert source == "gamybos_metai"
    # 2024-11-18 → 2026-01-01 spans roughly one calendar year; integer years
    # between dates is 1.
    assert years_lt == 1
    # 2016-05-01 < 2024-11-18 → imported_as_used = True.
    assert imported_used is True


def test_compute_derived_columns_imported_as_used_strict_less_than() -> None:
    """``PIRM_REG_DATA == PIRM_REG_DATA_LT`` → imported_as_used = False."""

    same_day = date(2024, 11, 18)
    _, _, _, imported_used = compute_derived_columns(
        snapshot_date=date(2026, 1, 1),
        production_year=None,
        first_registration=same_day,
        first_lt_registration=same_day,
    )
    assert imported_used is False


def test_compute_derived_columns_imported_as_used_first_lt_only_is_none() -> None:
    """Only ``PIRM_REG_DATA_LT`` present → imported_as_used = None (need both)."""

    _, _, years_lt, imported_used = compute_derived_columns(
        snapshot_date=date(2026, 1, 1),
        production_year=None,
        first_registration=None,
        first_lt_registration=date(2024, 11, 18),
    )
    # years_on_lt_roads CAN be computed from first_lt_registration alone.
    assert years_lt == 1
    # imported_as_used requires BOTH dates.
    assert imported_used is None


def test_compute_derived_columns_only_production_year() -> None:
    """Only GAMYBOS_METAI present → only vehicle_age_years populated."""

    age, source, years_lt, imported_used = compute_derived_columns(
        snapshot_date=date(2026, 4, 1),
        production_year=2020,
        first_registration=None,
        first_lt_registration=None,
    )
    assert age == 6
    assert source == "gamybos_metai"
    assert years_lt is None
    assert imported_used is None


def test_compute_derived_columns_age_zero_for_brand_new_vehicle() -> None:
    """A vehicle produced in the snapshot year has age 0."""

    age, source, _, _ = compute_derived_columns(
        snapshot_date=date(2026, 4, 1),
        production_year=2026,
        first_registration=None,
        first_lt_registration=None,
    )
    assert age == 0
    assert source == "gamybos_metai"


def test_compute_derived_columns_imported_as_used_false_when_lt_first() -> None:
    """``PIRM_REG_DATA_LT < PIRM_REG_DATA`` → imported_as_used = False.

    Edge case where the publisher data has the LT registration BEFORE the
    world-first registration — physically improbable but the helper must
    not lie about the strict-less-than semantics.
    """

    _, _, _, imported_used = compute_derived_columns(
        snapshot_date=date(2026, 1, 1),
        production_year=None,
        first_registration=date(2024, 11, 18),
        first_lt_registration=date(2016, 5, 1),
    )
    assert imported_used is False


# --- vehicle-age-fallback REQ-1 / REQ-6: 8-bucket presence matrix ---------
#
# Every combination of (``GAMYBOS_METAI``, ``PIRM_REG_DATA``,
# ``PIRM_REG_DATA_LT``) present/absent maps to a known
# ``vehicle_age_years_source`` label and a known ``vehicle_age_years``
# value. The hierarchy is GAMYBOS_METAI > PIRM_REG_DATA >
# PIRM_REG_DATA_LT > NULL — see spec.md REQ-1 acceptance.
#
# Buckets are numbered 1..8 in the spec table — the parametrise IDs below
# match that ordering for traceability.


@pytest.mark.parametrize(
    (
        "bucket_id",
        "snapshot",
        "production_year",
        "first_registration",
        "first_lt_registration",
        "expected_age",
        "expected_source",
    ),
    [
        # 1: all three present → gamybos_metai wins.
        (
            "1-all-present",
            date(2026, 1, 1),
            2018,
            date(2019, 5, 1),
            date(2020, 6, 1),
            8,
            "gamybos_metai",
        ),
        # 2: GAMYBOS + PIRM_REG_DATA, no LT → still gamybos_metai.
        (
            "2-gamybos-and-firstreg",
            date(2026, 4, 1),
            2017,
            date(2019, 5, 1),
            None,
            9,
            "gamybos_metai",
        ),
        # 3: GAMYBOS + PIRM_REG_DATA_LT, no first → still gamybos_metai.
        (
            "3-gamybos-and-lt",
            date(2026, 1, 1),
            2010,
            None,
            date(2015, 6, 1),
            16,
            "gamybos_metai",
        ),
        # 4: GAMYBOS only → gamybos_metai.
        (
            "4-gamybos-only",
            date(2026, 4, 1),
            2024,
            None,
            None,
            2,
            "gamybos_metai",
        ),
        # 5: no GAMYBOS, both registration dates → pirm_reg_data wins.
        (
            "5-no-gamybos-both-regs",
            date(2026, 1, 1),
            None,
            date(2019, 5, 1),
            date(2020, 6, 1),
            7,
            "pirm_reg_data",
        ),
        # 6: no GAMYBOS, only PIRM_REG_DATA → pirm_reg_data.
        (
            "6-only-firstreg",
            date(2026, 4, 1),
            None,
            date(2014, 5, 1),
            None,
            12,
            "pirm_reg_data",
        ),
        # 7: no GAMYBOS, no PIRM_REG_DATA, only LT → pirm_reg_data_lt.
        (
            "7-only-lt",
            date(2026, 1, 1),
            None,
            None,
            date(2018, 6, 1),
            8,
            "pirm_reg_data_lt",
        ),
        # 8: nothing present → both age and source are None.
        (
            "8-all-absent",
            date(2026, 4, 1),
            None,
            None,
            None,
            None,
            None,
        ),
    ],
    ids=lambda v: v if isinstance(v, str) and "-" in v else repr(v),
)
def test_compute_derived_columns_source_priority_matrix(
    bucket_id: str,
    snapshot: date,
    production_year: int | None,
    first_registration: date | None,
    first_lt_registration: date | None,
    expected_age: int | None,
    expected_source: str | None,
) -> None:
    """REQ-1 + REQ-6: the 8-bucket fallback-source priority matrix.

    Every (GAMYBOS_METAI x PIRM_REG_DATA x PIRM_REG_DATA_LT) presence
    combination resolves to a known ``vehicle_age_years_source`` label
    and a known ``vehicle_age_years`` value.
    """

    age, source, _, _ = compute_derived_columns(
        snapshot_date=snapshot,
        production_year=production_year,
        first_registration=first_registration,
        first_lt_registration=first_lt_registration,
    )
    assert age == expected_age, f"bucket {bucket_id}: expected age {expected_age}"
    assert source == expected_source, (
        f"bucket {bucket_id}: expected source {expected_source!r}"
    )


# --- compute_fuel_category (REQ-1, REQ-6) ----------------------------------
#
# fuel-category-derivation T01: 8-bucket parametrized test matrix asserting
# the precedence ladder and the per-bucket source label. The buckets are
# numbered 1..8 in the spec table — the parametrize IDs below match that
# ordering for traceability. Each bucket has at least one positive case
# AND at least one "would be misclassified by simpler logic" precedence
# edge case per REQ-6 acceptance.
#
# Precedence (top-to-bottom, first match wins):
#   1. KATEGORIJA_KLASE in {O1, O2, O3, O4} -> no_engine / kategorija_klase
#   2. ELEKTRINE_TP == 'Y'                  -> electric / elektrine_tp
#   3. GALIA_ELEKTR > 0 AND DARBINIS_TURIS in (None, 0)
#                                           -> electric / galia_elektr
#   4. HIBRIDINES_TP_KATEGORIJA non-null    -> hybrid / hibridines_tp_kategorija
#   5. DEGALAI == 'Dyzelinas'               -> diesel / degalai
#   6. DEGALAI == 'Benzinas'                -> petrol / degalai
#   7. DEGALAI contains Dujos / Suskystintos_dujos / Gamtinės_dujos
#                                           -> petrol_gas / degalai
#   8. DARBINIS_TURIS > 0                   -> ice_unspecified / darbinis_turis
#   else                                    -> unknown / None


_FUEL_CATEGORY_WHITELIST: frozenset[str] = frozenset(
    {
        "no_engine",
        "electric",
        "hybrid",
        "diesel",
        "petrol",
        "petrol_gas",
        "ice_unspecified",
        "unknown",
    }
)

_FUEL_CATEGORY_SOURCE_WHITELIST: frozenset[str] = frozenset(
    {
        "kategorija_klase",
        "elektrine_tp",
        "galia_elektr",
        "hibridines_tp_kategorija",
        "degalai",
        "darbinis_turis",
    }
)


@pytest.mark.parametrize(
    (
        "case_id",
        "kategorija_klase_code",
        "elektrine_tp_code",
        "hibridines_tp_kategorija_code",
        "degalai_code",
        "darbinis_turis",
        "galia_elektr",
        "expected_category",
        "expected_source",
    ),
    [
        # --- bucket 1: no_engine (KATEGORIJA_KLASE in O1..O4) ---
        # 1a: positive — O1 trailer with everything else blank.
        (
            "1a-no_engine-O1",
            "O1",
            None,
            None,
            None,
            None,
            None,
            "no_engine",
            "kategorija_klase",
        ),
        # 1b: positive — O2.
        (
            "1b-no_engine-O2",
            "O2",
            None,
            None,
            None,
            None,
            None,
            "no_engine",
            "kategorija_klase",
        ),
        # 1c: positive — O3.
        (
            "1c-no_engine-O3",
            "O3",
            None,
            None,
            None,
            None,
            None,
            "no_engine",
            "kategorija_klase",
        ),
        # 1d: positive — O4.
        (
            "1d-no_engine-O4",
            "O4",
            None,
            None,
            None,
            None,
            None,
            "no_engine",
            "kategorija_klase",
        ),
        # 1e: precedence edge — O1 trailer with stray ELEKTRINE_TP=Y must
        # still bucket as no_engine (no_engine fires FIRST).
        (
            "1e-no_engine-precedence-vs-elektrine_tp",
            "O2",
            "Y",
            None,
            None,
            None,
            None,
            "no_engine",
            "kategorija_klase",
        ),
        # 1f: precedence edge — O2 trailer with stray DARBINIS_TURIS > 0
        # must still bucket as no_engine.
        (
            "1f-no_engine-precedence-vs-darbinis_turis",
            "O2",
            None,
            None,
            None,
            2000,
            None,
            "no_engine",
            "kategorija_klase",
        ),
        # 1g: precedence edge — O3 trailer with DEGALAI='Dyzelinas' (data
        # oddity) must still bucket as no_engine.
        (
            "1g-no_engine-precedence-vs-degalai",
            "O3",
            None,
            None,
            "Dyzelinas",
            None,
            None,
            "no_engine",
            "kategorija_klase",
        ),
        # --- bucket 2: electric via ELEKTRINE_TP='Y' flag ---
        # 2a: positive — M1 with ELEKTRINE_TP='Y'.
        (
            "2a-electric-elektrine_tp",
            "M1",
            "Y",
            None,
            None,
            None,
            None,
            "electric",
            "elektrine_tp",
        ),
        # 2b: precedence edge — EV with stray DARBINIS_TURIS=2000 (still
        # electric because flag wins over the displacement signal).
        (
            "2b-electric-precedence-vs-darbinis_turis",
            "M1",
            "Y",
            None,
            None,
            2000,
            None,
            "electric",
            "elektrine_tp",
        ),
        # 2c: precedence edge — EV with stray DEGALAI='Benzinas' must
        # still bucket as electric.
        (
            "2c-electric-precedence-vs-degalai",
            "M1",
            "Y",
            None,
            "Benzinas",
            None,
            None,
            "electric",
            "elektrine_tp",
        ),
        # --- bucket 3: electric via GALIA_ELEKTR > 0 AND no displacement ---
        # 3a: positive — GALIA_ELEKTR=85 with DARBINIS_TURIS=None.
        (
            "3a-electric-galia_elektr",
            "M1",
            None,
            None,
            None,
            None,
            85.0,
            "electric",
            "galia_elektr",
        ),
        # 3b: boundary — DARBINIS_TURIS=0 (zero, not None) must still
        # trigger the galia_elektr branch (per design: "in (None, 0)").
        (
            "3b-electric-galia_elektr-darbinis_turis-zero",
            "M1",
            None,
            None,
            None,
            0,
            150.0,
            "electric",
            "galia_elektr",
        ),
        # 3c: negative — GALIA_ELEKTR > 0 BUT DARBINIS_TURIS > 0 means a
        # combustion engine is also present; this is NOT pure-EV and
        # must fall through to a later bucket. Expected: ice_unspecified
        # (no DEGALAI label, displacement > 0).
        (
            "3c-not-electric-when-displacement-present",
            "M1",
            None,
            None,
            None,
            1968,
            85.0,
            "ice_unspecified",
            "darbinis_turis",
        ),
        # --- bucket 4: hybrid (HIBRIDINES_TP_KATEGORIJA non-null) ---
        # 4a: positive — NOVC-HEV.
        (
            "4a-hybrid-NOVC-HEV",
            "M1",
            None,
            "NOVC-HEV",
            None,
            None,
            None,
            "hybrid",
            "hibridines_tp_kategorija",
        ),
        # 4b: positive — OVC-HEV.
        (
            "4b-hybrid-OVC-HEV",
            "M1",
            None,
            "OVC-HEV",
            None,
            None,
            None,
            "hybrid",
            "hibridines_tp_kategorija",
        ),
        # 4c: precedence edge — hybrid with DEGALAI='Benzinas' must still
        # bucket as hybrid (hybrid fires before degalai).
        (
            "4c-hybrid-precedence-vs-degalai",
            "M1",
            None,
            "NOVC-HEV",
            "Benzinas",
            None,
            None,
            "hybrid",
            "hibridines_tp_kategorija",
        ),
        # 4d: precedence edge — hybrid with DEGALAI='Dyzelinas' must
        # still bucket as hybrid.
        (
            "4d-hybrid-precedence-vs-diesel",
            "M1",
            None,
            "OVC-HEV",
            "Dyzelinas",
            None,
            None,
            "hybrid",
            "hibridines_tp_kategorija",
        ),
        # --- bucket 5: diesel (DEGALAI='Dyzelinas') ---
        # 5a: positive — clean Dyzelinas.
        (
            "5a-diesel",
            "M1",
            None,
            None,
            "Dyzelinas",
            None,
            None,
            "diesel",
            "degalai",
        ),
        # 5b: precedence edge — diesel with DARBINIS_TURIS > 0 still
        # buckets as diesel (degalai fires before darbinis_turis).
        (
            "5b-diesel-with-darbinis_turis",
            "M1",
            None,
            None,
            "Dyzelinas",
            2000,
            None,
            "diesel",
            "degalai",
        ),
        # --- bucket 6: petrol (DEGALAI='Benzinas') ---
        # 6a: positive — clean Benzinas.
        (
            "6a-petrol",
            "M1",
            None,
            None,
            "Benzinas",
            None,
            None,
            "petrol",
            "degalai",
        ),
        # 6b: precedence edge — petrol with DARBINIS_TURIS > 0 still
        # buckets as petrol.
        (
            "6b-petrol-with-darbinis_turis",
            "M1",
            None,
            None,
            "Benzinas",
            1600,
            None,
            "petrol",
            "degalai",
        ),
        # --- bucket 7: petrol_gas (Dujos / Suskystintos_dujos / Gamtinės_dujos) ---
        # 7a: positive — Benzinas / Dujos.
        (
            "7a-petrol_gas-benzinas-dujos",
            "M1",
            None,
            None,
            "Benzinas / Dujos",
            None,
            None,
            "petrol_gas",
            "degalai",
        ),
        # 7b: positive — Benzinas / Suskystintos_dujos.
        (
            "7b-petrol_gas-suskystintos_dujos",
            "M1",
            None,
            None,
            "Benzinas / Suskystintos_dujos",
            None,
            None,
            "petrol_gas",
            "degalai",
        ),
        # 7c: positive — bare Suskystintos_dujos (rare but valid).
        (
            "7c-petrol_gas-bare-suskystintos_dujos",
            "M1",
            None,
            None,
            "Suskystintos_dujos",
            None,
            None,
            "petrol_gas",
            "degalai",
        ),
        # 7d: positive — Gamtinės_dujos (Lithuanian collation check;
        # contains the ė character — load-bearing for the SQL substring
        # match in T03's migration).
        (
            "7d-petrol_gas-gamtines_dujos",
            "M1",
            None,
            None,
            "Gamtinės_dujos",
            None,
            None,
            "petrol_gas",
            "degalai",
        ),
        # 7e: positive — bare Dujos.
        (
            "7e-petrol_gas-bare-dujos",
            "M1",
            None,
            None,
            "Dujos",
            None,
            None,
            "petrol_gas",
            "degalai",
        ),
        # --- bucket 8: ice_unspecified (DARBINIS_TURIS > 0, no clean DEGALAI) ---
        # 8a: positive — DARBINIS_TURIS=1968, no DEGALAI label.
        (
            "8a-ice_unspecified",
            "M1",
            None,
            None,
            None,
            1968,
            None,
            "ice_unspecified",
            "darbinis_turis",
        ),
        # 8b: positive — DARBINIS_TURIS=2000 with publisher sentinel
        # DEGALAI='--' must NOT be passed in here (caller normalises to
        # None first via _str_or_none); but if a stray empty string
        # leaks in we still expect ice_unspecified.
        (
            "8b-ice_unspecified-with-empty-degalai",
            "M1",
            None,
            None,
            "",
            2000,
            None,
            "ice_unspecified",
            "darbinis_turis",
        ),
        # --- bucket 9: unknown (no signal) ---
        # 9a: positive — every field None / empty.
        (
            "9a-unknown-all-none",
            None,
            None,
            None,
            None,
            None,
            None,
            "unknown",
            None,
        ),
        # 9b: edge — DARBINIS_TURIS=0 (zero displacement, not > 0) and
        # no other signal: must NOT match ice_unspecified, must fall
        # through to unknown.
        (
            "9b-unknown-darbinis_turis-zero",
            None,
            None,
            None,
            None,
            0,
            None,
            "unknown",
            None,
        ),
        # 9c: edge — GALIA_ELEKTR=0 (not > 0) with no other signal must
        # bucket as unknown (zero electric power is no signal).
        (
            "9c-unknown-galia_elektr-zero",
            None,
            None,
            None,
            None,
            None,
            0.0,
            "unknown",
            None,
        ),
    ],
    ids=lambda v: v if isinstance(v, str) and "-" in v else repr(v),
)
def test_compute_fuel_category_precedence_matrix(
    case_id: str,
    kategorija_klase_code: str | None,
    elektrine_tp_code: str | None,
    hibridines_tp_kategorija_code: str | None,
    degalai_code: str | None,
    darbinis_turis: int | None,
    galia_elektr: float | None,
    expected_category: str,
    expected_source: str | None,
) -> None:
    """REQ-1 + REQ-6: 8-bucket precedence ladder + source-label matrix.

    Every (KATEGORIJA_KLASE x ELEKTRINE_TP x HIBRIDINES_TP_KATEGORIJA x
    DEGALAI x DARBINIS_TURIS x GALIA_ELEKTR) presence combination resolves
    to a known ``fuel_category`` bucket and a known
    ``fuel_category_source`` label (or ``None`` for the ``'unknown'``
    bucket). Includes precedence edge cases that would be misclassified
    by simpler logic (trailers with stray ELEKTRINE_TP / DEGALAI / etc.).
    """

    category, source = compute_fuel_category(
        kategorija_klase_code=kategorija_klase_code,
        elektrine_tp_code=elektrine_tp_code,
        hibridines_tp_kategorija_code=hibridines_tp_kategorija_code,
        degalai_code=degalai_code,
        darbinis_turis=darbinis_turis,
        galia_elektr=galia_elektr,
    )
    assert category == expected_category, (
        f"case {case_id}: expected category {expected_category!r}, got {category!r}"
    )
    assert source == expected_source, (
        f"case {case_id}: expected source {expected_source!r}, got {source!r}"
    )


def test_compute_fuel_category_returns_closed_set_values() -> None:
    """REQ-6 closed-set membership: every returned ``fuel_category`` is
    in the 8-string whitelist; every ``fuel_category_source`` is in the
    6-string whitelist or ``None`` (only for the ``'unknown'`` bucket).
    """

    # Sample a representative slice of input combinations; the parametrized
    # matrix above exhaustively covers the buckets so this is a defensive
    # spot-check that no out-of-whitelist value can leak through.
    samples = [
        # bucket 1
        ("O1", None, None, None, None, None),
        ("O4", "Y", None, "Dyzelinas", 2000, 100.0),
        # bucket 2
        ("M1", "Y", None, None, None, None),
        # bucket 3
        ("M1", None, None, None, None, 85.0),
        # bucket 4
        ("M1", None, "NOVC-HEV", None, None, None),
        # bucket 5 / 6 / 7
        ("M1", None, None, "Dyzelinas", None, None),
        ("M1", None, None, "Benzinas", None, None),
        ("M1", None, None, "Benzinas / Dujos", None, None),
        # bucket 8
        ("M1", None, None, None, 1968, None),
        # bucket 9
        (None, None, None, None, None, None),
    ]
    for kk, etp, hyb, dg, dt, ge in samples:
        category, source = compute_fuel_category(
            kategorija_klase_code=kk,
            elektrine_tp_code=etp,
            hibridines_tp_kategorija_code=hyb,
            degalai_code=dg,
            darbinis_turis=dt,
            galia_elektr=ge,
        )
        assert category in _FUEL_CATEGORY_WHITELIST, (
            f"out-of-whitelist category {category!r} for sample "
            f"{(kk, etp, hyb, dg, dt, ge)!r}"
        )
        if category == "unknown":
            assert source is None, f"unknown bucket must have source None, got {source!r}"
        else:
            assert source in _FUEL_CATEGORY_SOURCE_WHITELIST, (
                f"out-of-whitelist source {source!r} for sample "
                f"{(kk, etp, hyb, dg, dt, ge)!r}"
            )


def test_fuel_category_descriptions_cover_all_buckets() -> None:
    """REQ-6: ``_FUEL_CATEGORY_DESCRIPTIONS`` must have an entry for
    every one of the 8 buckets (used by T06's stats endpoint to surface
    a non-null description per response item).
    """

    assert set(_FUEL_CATEGORY_DESCRIPTIONS.keys()) == _FUEL_CATEGORY_WHITELIST
    # Every description is a non-empty string (no NULL leak into the API).
    for bucket, description in _FUEL_CATEGORY_DESCRIPTIONS.items():
        assert isinstance(description, str) and description, (
            f"bucket {bucket!r} has empty / non-string description {description!r}"
        )

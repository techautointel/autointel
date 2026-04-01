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
    compute_derived_columns,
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

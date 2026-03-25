"""Vehicles bounded-context service layer (T03 — pure helpers only).

This module ships the **pure-function** helpers used during CSV ingest:

- ``parse_int`` / ``parse_float`` / ``parse_date`` — forgiving CSV-string
  coercion. Per REQ-6 they NEVER raise on bad input: they return ``None``
  and emit a debug log line on the ``vehicles.parse_failure`` logger so
  data-quality drift remains auditable without crashing the ingest.
- ``compute_derived_columns`` — REQ-1's three derived columns
  (``vehicle_age_years``, ``years_on_lt_roads``, ``imported_as_used``)
  computed from the snapshot date + the row's source dates.

Future tasks layer hash + DB helpers on top of this module:

- T04: ``compute_row_hash`` + ``compute_soft_identity_hash``.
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

import logging
from datetime import date, datetime

# Sentinels the publisher uses to mean "no value" — these are EXPECTED
# and must NOT trigger parse-failure logging (would otherwise emit
# millions of debug lines per ingest run).
_EMPTY_SENTINELS: frozenset[str] = frozenset({"", "--", "Nuasmeninta"})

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
) -> tuple[int | None, int | None, bool | None]:
    """Compute REQ-1's three derived columns from the row's source values.

    Returns ``(vehicle_age_years, years_on_lt_roads, imported_as_used)``
    where each element is ``None`` when the inputs needed to compute it
    are absent.

    Semantics (locked in spec § "Pre-resolved decisions" #1):

    - ``vehicle_age_years`` = ``snapshot_date.year - production_year``
      when ``production_year`` is not None; else ``None``.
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

    if production_year is not None:
        vehicle_age_years: int | None = snapshot_date.year - production_year
    else:
        vehicle_age_years = None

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

    return (vehicle_age_years, years_on_lt_roads, imported_as_used)


# --- Commands ---


__all__ = [
    "compute_derived_columns",
    "parse_date",
    "parse_float",
    "parse_int",
]

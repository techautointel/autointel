# Notes: Vehicle Age Fallback Hierarchy

> Implementation notes appended by the implementer / debugger / orchestrator.

## T01 notes

- Attempt 1: PASS (single attempt, no retries needed).
- Refactored `compute_derived_columns` from a 3-tuple to a 4-tuple
  `(vehicle_age_years, vehicle_age_years_source, years_on_lt_roads,
  imported_as_used)` with the if/elif fallback ladder
  GAMYBOS_METAI -> PIRM_REG_DATA.year -> PIRM_REG_DATA_LT.year -> None.
  The companion source label is one of the closed set
  `{'gamybos_metai', 'pirm_reg_data', 'pirm_reg_data_lt', None}`.
- Updated `_build_row_dict` to discard the new source value via
  `age, _source, lt_years, used = compute_derived_columns(...)` per the
  orchestrator override that keeps T01 pure-helper-only. T02 will replace
  the discard with `out["vehicle_age_years_source"] = source`.
- Tests: refactored 7 existing `compute_derived_columns_*` tests to the
  4-tuple shape and added a parametrised 8-bucket matrix
  (`test_compute_derived_columns_source_priority_matrix`) covering every
  combination of (GAMYBOS_METAI x PIRM_REG_DATA x PIRM_REG_DATA_LT)
  presence. Total: 45 tests in `test_parsers.py` (was 30).
- Decision: kept the existing strict happy-path tests untouched in
  semantics (they pass `production_year=2018` so `gamybos_metai` still
  wins) — no test was deleted.
- Surprise: ruff RUF002 flags Unicode multiplication sign `x` (U+00D7) in
  docstrings as ambiguous; replaced with ASCII `x`. The existing module
  docstring uses an em-dash and arrow chars happily, so RUF002 only
  triggers on the multiplication sign.
- `make check-backend`: green (729 passed, 1 skipped, 2 xfailed,
  1 xpassed in ~77s; +8 over the 721 baseline given the bucket matrix
  collapsed some of the +15 raw test-additions via parametrisation).
- Followups for T02: replace `_source` discard with
  `out["vehicle_age_years_source"] = source` in `_build_row_dict`; bump
  the layout-comment count from "3 derived columns" to "4 derived
  columns" in the docstring.

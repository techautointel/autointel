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

## T02 notes

- Attempt 1: PASS (single attempt, no retries needed).
- Added `vehicle_age_years_source: Mapped[str | None] = mapped_column(Text,
  nullable=True)` to `VehicleSnapshot`, placed adjacent to
  `vehicle_age_years`. Imported `Text` from SQLAlchemy in `models.py`.
- Wired `_build_row_dict` in `services.py` to write the new column —
  replaced the T01 `_source` discard with
  `out["vehicle_age_years_source"] = source`. Bumped the docstring
  count from "3 derived columns" to "4 derived columns".
- Updated the `VehicleSnapshot` class docstring to capture REQ-5's
  per-row read-shape contract verbatim: future per-row endpoints that
  surface `vehicle_age_years` MUST also surface
  `vehicle_age_years_source`. Reviewer enforces this against future
  per-row endpoint specs.
- Tests in `test_models.py`: updated `test_vehicle_snapshots_total_column_count`
  from 77 -> 78 and from 3-derived -> 4-derived; extended
  `test_vehicle_snapshots_derived_columns_nullable` to assert the new
  column is `Text` + nullable; added a dedicated
  `test_vehicle_snapshots_age_source_column_shape` test asserting the
  full REQ-2 contract (Text, nullable, no server_default, no Python
  default, python_type is str, primary_key is False).
- Boundary expansion: the orchestrator briefing explicitly authorised
  2 files beyond the tasks.md boundary — `services.py` (for the
  row-dict wiring per the T01 followup note) and
  `tests/modules/vehicles/test_stream_ingest_perf.py` (because the
  perf test cross-checks `VehicleSnapshot` columns against
  `information_schema` and hard-codes `len(column_names) == 77`). The
  perf-test fix was 2 changes:
  1. Bumped the column count assertion 77 -> 78.
  2. Updated the `information_schema_to_sa` mapping so `text` no
     longer collapses onto `varchar` — the new `Text` column compiles
     to `text` while the 22 `String` source columns still compile to
     `varchar`. Without this the test fails with `varchar != text`
     for the new column. The mapping change is backward-compatible:
     `String` columns continue to round-trip via
     `character varying -> varchar -> varchar`.
- Updated comment-only references to "77 columns" in `services.py`
  (the parameter-cap comment near `_DEFAULT_BATCH_SIZE`: 78 x 400 =
  31 200 params, ~5% headroom under the 32 767 cap; was ~6%) and in
  `test_stream_ingest_perf.py` (representative-sample comment +
  legacy/perf equivalence-test comment).
- Surprise: the perf-test mapping collapsed `text -> varchar` — a
  detail that was invisible until a `Text`-typed column was
  introduced. The fix is the right one (preserve the distinction)
  rather than coercing both sides; if a future column lands as `Text`
  it gets the right round-trip without further test-mapping edits.
- `test_migration_file.py::test_vehicle_snapshots_has_three_derived_columns`
  was NOT updated because it asserts against the **historical**
  initial Alembic migration text (which doesn't yet contain the new
  column). T03 of this spec adds a NEW migration revision; the
  existing initial migration is a frozen artifact and the test
  rightly continues to assert its 3-derived-column shape.
- `make check-backend`: GREEN (730 passed, 1 skipped, 2 xfailed,
  1 xpassed in ~77s; +1 over the 729 baseline given the new
  `test_vehicle_snapshots_age_source_column_shape` assertion).
- T02 Accept-criterion python check passed:
  `from app.modules.vehicles.models import VehicleSnapshot; col =
  VehicleSnapshot.__table__.columns['vehicle_age_years_source']; assert
  col.nullable and col.type.python_type is str` exits 0.

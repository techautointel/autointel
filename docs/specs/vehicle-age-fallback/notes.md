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

## T03 notes

- Attempt 1: PASS (single attempt, no retries needed).
- Created `backend/alembic/versions/4f0a9c75db47_vehicle_age_fallback_source_column.py`
  via `uv run alembic revision -m "vehicle age fallback source column"`
  (no `--autogenerate` — backfill SQL is hand-written). Hand-edited the
  body to:
  1. `op.add_column("vehicle_snapshots", sa.Column("vehicle_age_years_source",
     sa.Text(), nullable=True))` in `upgrade()`.
  2. `op.execute(UP_BACKFILL_SQL)` running the 3-tier
     `gamybos_metai → pirm_reg_data → pirm_reg_data_lt → NULL`
     CASE-WHEN UPDATE on both `vehicle_age_years` and
     `vehicle_age_years_source`.
  3. `op.execute(DOWN_BACKFILL_SQL)` followed by
     `op.drop_column("vehicle_snapshots", "vehicle_age_years_source")`
     in `downgrade()` — DOWN restores strict-`gamybos_metai`-only
     semantic on `vehicle_age_years` per REQ-2 acceptance.
- The UP and DOWN SQL bodies are exposed as module-level constants
  `UP_BACKFILL_SQL` and `DOWN_BACKFILL_SQL` so the migration test
  imports byte-identical SQL to what production runs. Drift between
  the two surfaces as a red test, not a silent data discrepancy.
- Created `backend/tests/modules/vehicles/test_age_fallback_migration.py`
  with 7 tests using the `async_db_session` testcontainer fixture:
  1. `test_up_backfill_sets_age_and_source_per_row` — 10-row truth
     table covering all 8 source-presence combinations + 2 cross-year
     edge cases (late-2025 pirm_reg_data → age 1; 2026-01-01
     pirm_reg_data_lt → age 0). Asserts per-row
     `(vehicle_age_years, vehicle_age_years_source)` matches expected
     AND `count(*) before == count(*) after`.
  2. `test_up_backfill_overwrites_sentinel_values` — sets
     pre-migration sentinels (-999 / 'pre-migration-marker'), runs
     UP, asserts no row still holds them. Defends against the
     "expected output by chance" failure mode.
  3. `test_down_backfill_restores_strict_gamybos_semantic` — applies
     UP then DOWN, asserts `vehicle_age_years IS NULL` for rows where
     `gamybos_metai IS NULL` and `vehicle_age_years = snap_year -
     gamybos_metai` otherwise. Then drops the column and asserts it
     disappears from `information_schema.columns`.
  4. `test_migration_file_has_required_structure` — text-level
     assertion that the file contains `UP_BACKFILL_SQL`,
     `DOWN_BACKFILL_SQL`, the `op.add_column(...)` /
     `op.drop_column(...)` calls, and `sa.Text()`. Quote-style and
     whitespace-agnostic via collapsed-whitespace substring match.
  5. `test_migration_up_sql_uses_three_tier_case_when` — semantic
     assertion that the UP SQL's CASE-WHEN ordering is gamybos →
     pirm_reg_data → pirm_reg_data_lt and that all 3 source labels
     appear, AND that snapshot_year is derived per-row from
     `EXTRACT(YEAR FROM snapshot_date)` (REQ-3 acceptance).
  6. `test_migration_down_sql_restores_strict_gamybos` — semantic
     assertion that DOWN does NOT mention `pirm_reg_data*` (strict
     semantic only).
  7. `test_migration_chains_to_vehicles_revision` — `down_revision`
     points at `a278cfc66b69` (the vehicles ingestion migration).
- Surprise: `make check-backend` flagged the new test file with one
  ruff E501 (line 493 of the test file's docstring) and one
  `ruff format` reformat. Both fixed (docstring shortened; ran
  `uv run ruff format`).
- `alembic check` exits **non-zero** with `Target database is not up
  to date` — this is the expected/documented state per the briefing
  ("acceptable: 0 OR non-zero with 'target not up to date'") because
  T04 hasn't applied the migration to the live dev DB yet. NO
  `alembic upgrade head` run in this task per orchestrator override.
- `make check-backend`: GREEN — 737 passed, 1 skipped, 2 xfailed,
  1 xpassed in ~78s. +7 over the 730 baseline (the 7 new migration
  tests).
- The SQL CASE-WHEN branch order is locked to
  `compute_derived_columns`' Python if/elif ladder
  (gamybos_metai → pirm_reg_data → pirm_reg_data_lt → NULL) and the
  test pins the equivalence — reviewer enforces this load-bearing
  cross-implementation check during T03 review.
- Followups for T04: orchestrator runs `cd backend && uv run alembic
  upgrade head` against the dev DB and captures wall-time + sanity
  query distributions in this notes file under
  `## Backfill sanity check — 2026-04-25 dev DB`.

## T04 backfill sanity check — 2026-04-27 dev DB

**Migration applied**: `a278cfc66b69 → 4f0a9c75db47` ("vehicle age fallback source column").
**Wall-time**: 3m 11s (longer than the 30s estimate; the UPDATE on 2.33M rows with 8 indexes + WAL writes is dominated by index maintenance, not the SQL itself).
**Alembic head after**: `4f0a9c75db47` (verified via `SELECT version_num FROM alembic_version`).

### `vehicle_age_years_source` distribution

| Source | Count | % of 2.33M |
|---|---:|---:|
| `pirm_reg_data` | 2,086,485 | 89.4% |
| `gamybos_metai` | 124,812 | 5.3% |
| `pirm_reg_data_lt` | 113,179 | 4.9% |
| NULL (truly unknown) | 9,189 | 0.4% |

Matches predicted distribution from the morning's investigation (94.7% sparsity on GAMYBOS_METAI confirmed; PIRM_REG_DATA fallback covers the bulk of the unknown rows; PIRM_REG_DATA_LT picks up the imports that had no global registration date).

### Age-bucket distribution (the dashboard's chart)

**Before backfill** (strict GAMYBOS_METAI semantic):

| Bucket | Count |
|---|---:|
| unknown | 2,208,853 |
| >20 | 105,878 |
| 16-20 | 15,220 |
| 11-15 | 3,297 |
| 6-10 | 265 |
| 3-5 | 89 |
| <3 yrs | 63 |

**After backfill** (3-tier fallback):

| Bucket | Count |
|---|---:|
| >20 | 777,576 |
| 16-20 | 545,216 |
| 11-15 | 367,468 |
| 6-10 | 337,882 |
| 3-5 | 181,375 |
| <3 yrs | 114,959 |
| unknown | 9,189 |

The unknown bucket dropped from **94.7% → 0.4%**. The Lithuanian fleet's actual age distribution is now visible: dominated by older vehicles (>20 yrs and 16-20 yrs together = 1.32M, ~57% of the fleet), reasonable tapering for younger vehicles. Sanity-consistent with anecdotal Lithuanian vehicle-age expectations (older imported fleet).

### What this unblocks

- The `/api/v1/vehicles/stats/by-age` dashboard endpoint now serves meaningful aggregates.
- Future parts-demand prediction models (AI-1 in features.md) get usable age data for ~99.6% of the fleet.
- Analysts who need the highest-precision subset can filter on `vehicle_age_years_source = 'gamybos_metai'`.

## T05 notes

- Attempt 1: PASS (single attempt, no retries needed).
- **Perf-path auto-pickup VERIFIED**: `stream_ingest` derives
  `column_order` and `column_types` from
  `VehicleSnapshot.__table__.columns` (services.py:2139-2142). The
  T02 model addition automatically propagates: the new
  `vehicle_age_years_source` Text column appears in the COPY column
  list, `_sqlalchemy_to_psycopg_type` returns `"text"` for it
  (services.py:1198-1201, the existing `isinstance(sa_type, (String,
  Text))` branch), and `_build_row_dict` writes the source value
  into the dict key `vehicle_age_years_source` (T02 wiring). NO
  production code changes required for the perf path beyond what
  T01/T02 already shipped.
- **Legacy-path verification**: `stream_ingest_legacy` calls
  `_build_row_dict` directly (services.py:1588) for batched
  `pg_insert(VehicleSnapshot).values(batch)` calls; the new key is
  passed through to the ORM-level INSERT. Confirmed via the new
  integration test below.
- **Fixture extension** (`tests/modules/vehicles/conftest.py`):
  added 2 rows to `_FIXTURE_ROWS` per the T05 task description's
  "extend the ingest test fixture CSV" hint:
  1. **Row 16 — INFINITI Q50** (tier-2 source: `pirm_reg_data`).
     `GAMYBOS_METAI=""`, `PIRM_REG_DATA="2019-04-01"`,
     `PIRM_REG_DATA_LT="2022-06-15"`. Expected output:
     `vehicle_age_years=7`,
     `vehicle_age_years_source='pirm_reg_data'`.
  2. **Row 17 — JAGUAR XF** (tier-3 source: `pirm_reg_data_lt`).
     `GAMYBOS_METAI=""`, `PIRM_REG_DATA=""`,
     `PIRM_REG_DATA_LT="2018-05-01"`. Expected output:
     `vehicle_age_years=8`,
     `vehicle_age_years_source='pirm_reg_data_lt'`.
  The existing **OPEL ASTRA** row (row 5) covers the all-NULL
  tier-4 case (every source absent, both age and source NULL). The
  canonical **VW Passat** row (row 1, `GAMYBOS_METAI=2016`) covers
  the tier-1 case. All 4 source-tier outcomes are now exercised by
  the fixture without a separate dedicated CSV.
- **Tests added** (2):
  1. `test_stream_ingest_legacy_populates_vehicle_age_years_source`
     in `tests/modules/vehicles/test_cli_ingest.py` — ingests via
     the legacy path; asserts the source label and age value for
     all 4 tiers (gamybos_metai, pirm_reg_data, pirm_reg_data_lt,
     and the all-NULL residual).
  2. `test_stream_ingest_populates_vehicle_age_years_source` in
     `tests/modules/vehicles/test_stream_ingest_perf.py` — ingests
     the SAME fixture via the COPY-based perf path; asserts the
     same per-tier outcomes. This is the load-bearing test that
     pins the perf-path auto-pickup claim above.
- **Cross-pipeline equivalence**: the existing
  `test_stream_ingest_equivalence` test loops over every column in
  `VehicleSnapshot.__table__.columns` and asserts row-by-row
  equality between legacy and perf snapshots (excluding only
  snapshot-date-dependent columns). It already covers
  `vehicle_age_years_source` for free since the column was
  auto-added to its iteration set when T02 widened the table —
  confirmed green in the full test run.
- **Idempotency / row_hash**: `_ROW_HASH_FIELDS` was NOT touched
  semantically; a comment was appended just above the constant
  reaffirming that derived columns (including the new source
  column) are NOT part of the hash, so re-ingesting a snapshot
  loaded under `data-ingestion-tp`'s 3-derived-column world is
  still a clean ON-CONFLICT-DO-NOTHING no-op. The existing
  `test_stream_ingest_legacy_idempotent_on_second_run` and
  `test_stream_ingest_idempotency` tests passed with the new
  fixture — both still report `row_count_loaded == 0` and
  `row_count_skipped == row_count_in` on the second run.
- **No production code change** to `services.py` beyond the
  `_ROW_HASH_FIELDS` comment block (REQ-4 idempotency
  re-affirmation). T01 + T02 already shipped the actual wiring
  (`compute_derived_columns` 4-tuple + `_build_row_dict` writes
  the source key). T05 is verification + fixture-coverage
  extension.
- **Surprise**: none. The auto-pickup story panned out exactly as
  the planner predicted — both pipelines absorbed the new column
  with zero ingest-orchestration changes. The `Text` mapping that
  T02 fixed in `_sqlalchemy_to_psycopg_type` was the only
  load-bearing prerequisite.
- **Followups**: T06 final-gate test (regression in `test_stats.py`
  asserting a `pirm_reg_data_lt`-only row lands in a known age
  bucket via `/stats/by-age`).
- `make check-backend`: GREEN — 739 passed, 1 skipped, 2 xfailed,
  1 xpassed in ~82s. +2 over the 737 baseline (the 2 new tier-
  coverage ingest tests). ruff / ruff-format / mypy / vulture /
  deptry all clean.

## T06 final-gate review — vehicle-age-fallback (2026-04-25)

- Attempt 1: PASS (single attempt, no retries needed).
- Added `test_stats_by_age_includes_fallback_derived_ages` in
  `backend/tests/modules/vehicles/test_stats.py` — the cross-REQ
  regression test pinning REQ-1 (3-tier fallback) + REQ-3 (backfill
  semantics) + REQ-6 (dashboard chart) together via a single
  end-to-end assertion. The test builds a 1-row inline CSV in
  `tmp_path` with `GAMYBOS_METAI=""`, `PIRM_REG_DATA=""`, and
  `PIRM_REG_DATA_LT="2018-05-01"`, ingests it via the legacy
  pipeline against snapshot date `2026-01-01`, then asserts the row
  lands in the `6-10` bucket (age 8 from 2026 - 2018) with the
  `unknown` bucket holding 0. Without the fallback this row would
  have appeared in `unknown` and the test would fail.
- Did NOT extend `sample-stats.csv` — the existing 10-row fixture is
  load-bearing for the byte-exact `test_stats_by_age_returns_7_fixed_buckets_in_order_after_ingest`
  comparison, and adding a fallback row would have shifted the
  `6-10` bucket's count from 8 to 9 and broken that assertion. The
  inline-tmp-CSV approach keeps the existing fixture invariant
  while still exercising the fallback path through the dashboard.

### Per-REQ verification matrix

| REQ | Coverage | Test name(s) |
|---|---|---|
| REQ-1 (3-tier fallback in `compute_derived_columns`) | T01 | `test_compute_derived_columns_source_priority_matrix` (8-bucket parametrised) + `test_compute_derived_columns_*` happy/strict tests in `test_parsers.py` |
| REQ-2 (`vehicle_age_years_source` column on `VehicleSnapshot`) | T02 | `test_vehicle_snapshots_age_source_column_shape` + `test_vehicle_snapshots_total_column_count` + `test_vehicle_snapshots_derived_columns_nullable` in `test_models.py` |
| REQ-3 (Alembic migration with backfill UP + reversible DOWN) | T03 + T04 applied | `test_up_backfill_sets_age_and_source_per_row`, `test_up_backfill_overwrites_sentinel_values`, `test_down_backfill_restores_strict_gamybos_semantic`, `test_migration_up_sql_uses_three_tier_case_when`, `test_migration_down_sql_restores_strict_gamybos`, `test_migration_chains_to_vehicles_revision`, `test_migration_file_has_required_structure` in `test_age_fallback_migration.py` |
| REQ-4 (both ingest paths populate the new column) | T05 | `test_stream_ingest_legacy_populates_vehicle_age_years_source` in `test_cli_ingest.py` + `test_stream_ingest_populates_vehicle_age_years_source` in `test_stream_ingest_perf.py` + `test_stream_ingest_equivalence` (auto-iterates `VehicleSnapshot.__table__.columns`); idempotency preserved by `test_stream_ingest_legacy_idempotent_on_second_run` and `test_stream_ingest_idempotency` |
| REQ-5 (per-row read endpoints surface the source column) | T02 | `VehicleSnapshot` class docstring captures the contract verbatim; reviewer enforces it against future per-row endpoint specs (e.g. QB-1 dynamic query builder). No per-row endpoints ship in this spec — the contract is dormant but pinned. |
| REQ-6 (dashboard sees fallback-derived ages) | T06 | `test_stats_by_age_includes_fallback_derived_ages` in `test_stats.py` (this task) — proves a `PIRM_REG_DATA_LT`-only row reaches the correct dashboard bucket end-to-end. Existing `test_stats_by_age_returns_7_fixed_buckets_in_order_after_ingest` continues to pass against the fixture (which has GAMYBOS_METAI populated on every row, so the fallback never fires there). |

### Gate results

- `cd backend && uv run pytest tests/modules/vehicles/ -v`: 449 passed in 45.32s.
- `make check-backend`: EXIT 0 — 740 passed, 1 skipped, 2 xfailed, 1 xpassed in 78.89s. +1 over the 739 baseline (the new T06 regression test). ruff / ruff format --check / mypy / vulture / deptry / pytest all clean.
- `cd backend && uv run alembic current`: `4f0a9c75db47 (head)` — the vehicle-age-fallback migration is the live HEAD on the dev DB.

### Live dev-DB `/stats/by-age` distribution (post-backfill, 2.33M rows, snapshot 2026-01-01)

Captured via `docker compose exec db psql ...` with the same `CASE WHEN`
expression the API endpoint uses:

| Age bucket | Count | % of fleet |
|---|---:|---:|
| `>20` | 777,576 | 33.4% |
| `16-20` | 545,216 | 23.4% |
| `11-15` | 367,468 | 15.8% |
| `6-10` | 337,882 | 14.5% |
| `3-5` | 181,375 | 7.8% |
| `<3 yrs` | 114,959 | 4.9% |
| `unknown` | 9,189 | 0.4% |

Pre-migration (strict `GAMYBOS_METAI` semantic, captured in T04 notes
above): `unknown` = 2,208,853 / 94.7%. Post-migration: `unknown` = 9,189
/ 0.4%. Headline win: **the dashboard's age chart went from showing
"94.7% unknown" — useless — to showing the fleet's actual age
distribution in 6 meaningful buckets.** Older vehicles dominate (>20 +
16-20 = 1.32M, ~57%), consistent with the Lithuanian imported-fleet
reality.

### Spec verdict

**SPEC COMPLETE.** All 6 REQs satisfied; all 6 tasks (T01-T06) ✅; live
dev DB carrying the 4f0a9c75db47 head; `make check-backend` exit 0;
`/stats/by-age` dashboard endpoint serves meaningful aggregates for
99.6% of the fleet (up from 5.3%).

### Followups outside this spec's scope

- **AI-1 parts demand prediction** (in `docs/features.md`) can now train
  on the high-precision subset (`vehicle_age_years_source = 'gamybos_metai'`,
  ~125k rows) and predict over the full fleet (~2.3M rows) using the
  `pirm_reg_data` / `pirm_reg_data_lt` fallback ages.
- **QB-1 dynamic query builder**: when the per-row read endpoint lands,
  it MUST surface `vehicle_age_years_source` alongside `vehicle_age_years`
  per the `VehicleSnapshot` model docstring (REQ-5 contract). Reviewer
  enforces this during QB-1 review.
- **Multi-source confidence weighting** (deferred to AI-1): a future
  ML model may want to weight `gamybos_metai`-derived ages higher than
  `pirm_reg_data_lt`-derived ages. Out of scope for this spec.

# Design: Vehicle Age Fallback Hierarchy

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Refine the existing `compute_derived_columns` pure helper in
`backend/app/modules/vehicles/services.py` so the `vehicle_age_years` value
is sourced from a three-tier fallback (`GAMYBOS_METAI` →
`PIRM_REG_DATA.year` → `PIRM_REG_DATA_LT.year`) and add a fourth return
value carrying the source label (`'gamybos_metai' | 'pirm_reg_data' |
'pirm_reg_data_lt' | None`). Add a nullable `Text` column
`vehicle_age_years_source` to `VehicleSnapshot` and pipe the new return
value through the single per-row assembler `_build_row_dict` — that
function is shared by both `stream_ingest` (perf / COPY pipeline) and
`stream_ingest_legacy`, so one edit covers both ingest paths and both
ingest tests pick up the column automatically. Add a single Alembic
revision that (a) adds the column and (b) backfills BOTH
`vehicle_age_years` and `vehicle_age_years_source` for ALL existing rows
with one SQL `UPDATE ... CASE WHEN ...` statement that mirrors the
helper's tier order verbatim. The migration's `downgrade()` drops the
new column AND restores the strict-`GAMYBOS_METAI` semantic on
`vehicle_age_years`. No new modules, no new endpoints, no schema-shape
changes to the existing column set.

## Architecture

```mermaid
flowchart LR
    A["CSV row<br/>(GAMYBOS_METAI<br/>PIRM_REG_DATA<br/>PIRM_REG_DATA_LT)"] --> B[parse_int / parse_date]
    B --> C[compute_derived_columns<br/>4-tuple return]
    C --> D[_build_row_dict<br/>+ vehicle_age_years_source]
    D --> E[stream_ingest<br/>COPY pipeline]
    D --> F[stream_ingest_legacy<br/>INSERT batches]
    E --> G[(vehicle_snapshots<br/>+ vehicle_age_years_source col)]
    F --> G
    H["Alembic revision<br/>UPDATE ... CASE"] -.one-time backfill.-> G
```

## File plan

Files this feature creates or modifies. Grouped by module.

### Create

- `backend/alembic/versions/<rev>_vehicle_age_fallback_source_column.py` —
  Alembic revision that ADDs `vehicle_age_years_source TEXT NULL` to
  `vehicle_snapshots` and backfills via a single `UPDATE ... CASE WHEN`
  statement; downgrade drops the column AND restores the strict
  `vehicle_age_years = snapshot_year - gamybos_metai` semantic (sets
  `vehicle_age_years` to `NULL` where `gamybos_metai IS NULL`).
- `backend/tests/modules/vehicles/test_age_fallback_migration.py` —
  migration-flavoured pytest that uses the testcontainer engine to
  insert a hand-crafted ~16-row fixture covering all 8 source-presence
  combinations, runs the backfill UPDATE statement (extracted to a
  helper or inlined SQL string fixture), and asserts each row's
  resulting `(vehicle_age_years, vehicle_age_years_source)` pair
  per REQ-3 / REQ-6.

### Modify

- `backend/app/modules/vehicles/services.py` — change
  `compute_derived_columns` return type from
  `tuple[int | None, int | None, bool | None]` to
  `tuple[int | None, str | None, int | None, bool | None]` (age, source,
  years_on_lt_roads, imported_as_used) implementing the three-tier
  fallback; update `_build_row_dict` to consume the 4-tuple and write
  the new column.
- `backend/app/modules/vehicles/models.py` — add
  `vehicle_age_years_source: Mapped[str | None] = mapped_column(Text,
  nullable=True)` to `VehicleSnapshot`. Update the docstring on
  `VehicleSnapshot` to capture REQ-5's contract: any future per-row
  read-shape that exposes `vehicle_age_years` MUST also expose
  `vehicle_age_years_source` in the same response.
- `backend/tests/modules/vehicles/test_parsers.py` — update existing
  `compute_derived_columns` tests to the 4-tuple return shape; add the
  full 8-combination matrix from REQ-1 + REQ-6 acceptance.
- `backend/tests/modules/vehicles/test_models.py` — extend the
  `VehicleSnapshot` column-shape assertions to include the new
  `vehicle_age_years_source` column (Text, nullable).
- `docs/specs/vehicle-age-fallback/notes.md` — risk register seeded by
  the implementer; backfill sanity-query results captured in T04;
  before/after `/stats/by-age` distribution comparison captured in T06.

### Touch (auto-pickup, no code change)

- `backend/app/modules/vehicles/cli.py` — drives `stream_ingest`; picks
  up the new column transparently via `_build_row_dict`.
- `backend/tests/modules/vehicles/test_cli_ingest.py` and
  `backend/tests/modules/vehicles/test_ingest_perf.py` (or whichever
  perf-path integration test the data-ingestion-tp-perf spec shipped) —
  re-run unchanged; T05 adds explicit assertions on the new column.

## Data model

### `VehicleSnapshot` (modified)

Single additive column:

| Column | Type | Nullable | Default | Notes |
|---|---|---|---|---|
| `vehicle_age_years_source` | `Text` | yes | (none) | Whitelist: `'gamybos_metai'` / `'pirm_reg_data'` / `'pirm_reg_data_lt'` / `NULL`. App-layer enforced (no DB ENUM per REQ-2 acceptance). |

`vehicle_age_years` shape unchanged (nullable Integer). Composite PK,
the 8 secondary indexes, and `row_hash` composition are all untouched.

### `compute_derived_columns` signature delta

| Before (data-ingestion-tp T03) | After (this spec, T01) |
|---|---|
| `tuple[int \| None, int \| None, bool \| None]` | `tuple[int \| None, str \| None, int \| None, bool \| None]` |
| Returns `(age, years_on_lt, imported_as_used)` | Returns `(age, age_source, years_on_lt, imported_as_used)` |

Source priority (REQ-1):

1. `production_year` (parsed `GAMYBOS_METAI`) → `'gamybos_metai'`
2. else `first_registration.year` (parsed `PIRM_REG_DATA`) → `'pirm_reg_data'`
3. else `first_lt_registration.year` (parsed `PIRM_REG_DATA_LT`) → `'pirm_reg_data_lt'`
4. else `(None, None)`

The `years_on_lt_roads` and `imported_as_used` outputs keep their
data-ingestion-tp semantics verbatim.

## API contract

This spec adds NO new endpoints. The fleet-overview `/stats/by-age`
endpoint is aggregate-only and intentionally does NOT surface the new
source column (per REQ-5). The new column's read-API contract is
captured as a docstring on `VehicleSnapshot` so downstream specs that
ship per-row endpoints inherit the rule (REQ-5 acceptance: the
contract is captured on the model layer).

OpenAPI delta: none. `make generate-client` is NOT triggered by this
spec.

## Backfill SQL (canonical form for T03)

The migration's UP body issues one statement (Postgres-flavoured):

```sql
UPDATE vehicle_snapshots
SET
    vehicle_age_years = CASE
        WHEN gamybos_metai IS NOT NULL
            THEN EXTRACT(YEAR FROM snapshot_date)::int - gamybos_metai
        WHEN pirm_reg_data IS NOT NULL
            THEN EXTRACT(YEAR FROM snapshot_date)::int
                 - EXTRACT(YEAR FROM pirm_reg_data)::int
        WHEN pirm_reg_data_lt IS NOT NULL
            THEN EXTRACT(YEAR FROM snapshot_date)::int
                 - EXTRACT(YEAR FROM pirm_reg_data_lt)::int
        ELSE NULL
    END,
    vehicle_age_years_source = CASE
        WHEN gamybos_metai IS NOT NULL THEN 'gamybos_metai'
        WHEN pirm_reg_data IS NOT NULL THEN 'pirm_reg_data'
        WHEN pirm_reg_data_lt IS NOT NULL THEN 'pirm_reg_data_lt'
        ELSE NULL
    END;
```

The DOWN body restores the strict semantic + drops the column:

```sql
UPDATE vehicle_snapshots
SET vehicle_age_years = CASE
    WHEN gamybos_metai IS NOT NULL
        THEN EXTRACT(YEAR FROM snapshot_date)::int - gamybos_metai
    ELSE NULL
END;
ALTER TABLE vehicle_snapshots DROP COLUMN vehicle_age_years_source;
```

The CASE-WHEN branch order in the UP statement MUST match
`compute_derived_columns`' Python tier order line-by-line — this is the
load-bearing equivalence reviewer should confirm. Both forms are tested
against the same hand-crafted fixture in
`test_age_fallback_migration.py` (T03) so a future drift surfaces as a
red test, not a silent data discrepancy between backfilled rows and
freshly-ingested rows.

## Test strategy

- **Unit (T01)**: `test_parsers.py::compute_derived_columns_*` —
  parametrised over all 8 (production_year × first_registration ×
  first_lt_registration) presence combinations. Asserts the
  `vehicle_age_years` value AND the `vehicle_age_years_source` label
  per REQ-1 acceptance. Existing tests refactored to the new 4-tuple.
- **Unit / shape (T02)**: `test_models.py` — asserts the new column
  is declared on `VehicleSnapshot.__table__.columns` with type `Text`,
  `nullable=True`, no default.
- **Migration / integration (T03)**: `test_age_fallback_migration.py`
  — uses the `async_test_engine` testcontainer; creates a small
  fixture with hand-crafted rows covering the 8 buckets + a baseline
  row that already had `vehicle_age_years` populated under the strict
  semantic; runs the backfill SQL and asserts the (age, source) pair
  per row. Also asserts `count(*) before == count(*) after` (no data
  loss) and that the `unknown` count drops as expected.
- **Integration / ingest (T05)**: extend the existing
  `test_cli_ingest.py` (or its equivalent `_perf` cousin) with one
  fixture-CSV row per source tier; assert the resulting
  `vehicle_snapshots` row exposes the right `vehicle_age_years_source`
  value for each.
- **End-to-end / cross-REQ (T06)**: re-run `test_stats.py` (the
  `/stats/by-age` integration tests) — fixture-CSV has
  `GAMYBOS_METAI` populated on every row so existing assertions stay
  green; add a single regression test that ingests a row with
  ONLY `PIRM_REG_DATA_LT` populated and asserts it lands in a known
  age bucket (NOT the `unknown` bucket). Local-DB sanity queries
  documented in `notes.md`.

## Risks & rollback

- **Risk**: Migration backfill SQL drifts from `compute_derived_columns`
  Python implementation.
  - **Mitigation**: `test_age_fallback_migration.py` (T03) runs the
    same fixture through BOTH paths and asserts identical outputs;
    reviewer compares the SQL CASE branches against the Python
    if/elif ladder line-by-line.
- **Risk**: Breaking signature change of `compute_derived_columns`
  blows up callers we missed.
  - **Mitigation**: planning-time `Grep` confirmed only
    `_build_row_dict` (used by both `stream_ingest` paths) and the
    `test_parsers.py` test module call the helper directly. T01's
    boundary covers both. mypy is part of `make check-backend` and
    will catch any other call site as a typecheck failure.
- **Risk**: 2.33M-row UPDATE on local Postgres exceeds the 30-second
  expectation.
  - **Mitigation**: the UPDATE has no WHERE clause and no index
    interaction beyond the heap rewrite; ~30s is the empirical
    estimate, 2 minutes is the alarm threshold per spec REQ-3
    acceptance. T04 records actual wall-time in `notes.md`.
- **Risk**: Existing tests that asserted the strict
  `vehicle_age_years` semantic break in unexpected places.
  - **Mitigation**: `make check-backend` is the gate — pytest
    failures surface immediately. The only test file that exercises
    `compute_derived_columns` directly is `test_parsers.py` (T01
    updates it deliberately). Integration tests use fixture CSVs
    where every row has `GAMYBOS_METAI` set, so the fallback never
    fires and assertions stay valid.
- **Risk**: Auto-applied migration corrupts the live dev DB if the
  CASE-WHEN has an off-by-one error.
  - **Mitigation**: T03 ships the migration with a unit-tested DOWN
    path; T04 sanity queries verify the UP result matches the
    expected source-bucket distribution before any further work
    proceeds; if `notes.md` shows an unexpected distribution the
    orchestrator stops and surfaces the issue.

**Rollback**: `cd backend && uv run alembic downgrade -1` restores the
prior schema (drops `vehicle_age_years_source`, restores strict
`vehicle_age_years` semantic) on the dev DB. `git revert <commit>`
reverts the code path. Both rollback steps are independent — schema
rollback alone is sufficient if the code change has not yet committed.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/data-ingestion-tp/spec.md` — ships
  `compute_derived_columns`, `_build_row_dict`, `VehicleSnapshot`,
  `stream_ingest_legacy`, and the initial Alembic head (✅ done).
- `docs/specs/data-ingestion-tp-perf/spec.md` — ships `stream_ingest`
  (perf / COPY pipeline) which also calls `_build_row_dict` (✅ done;
  validated by the 2.33M-row T12 benchmark from yesterday).

## Decisions recorded

No new ADR. The Text-vs-ENUM choice, the UPDATE-vs-re-ingest strategy,
and the column nullability are all captured in `spec.md` per the
user's pre-resolved decisions.

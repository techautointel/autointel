# Design: Fuel Category Derivation

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Mirror the `vehicle-age-fallback` architectural template line-by-line: add a
**pure helper** `compute_fuel_category(...)` next to `compute_derived_columns`
in `backend/app/modules/vehicles/services.py`, returning a 2-tuple
`(fuel_category, fuel_category_source)` produced by an 8-rank precedence
ladder over six orthogonal publisher signals. Add **two nullable `Text`
columns** (`fuel_category` + `fuel_category_source`) to `VehicleSnapshot`
adjacent to `vehicle_age_years_source`. Pipe the helper's output through the
existing single per-row assembler `_build_row_dict` — that function is shared
by `stream_ingest` (perf / COPY pipeline) and `stream_ingest_legacy`, so one
edit covers both ingest paths and both ingest tests pick up the new columns
automatically (the perf path's `column_order` is already derived from
`VehicleSnapshot.__table__.columns` so the COPY pipeline auto-picks up the
two new Text columns). Add a single Alembic revision that (a) adds the two
columns and (b) backfills BOTH `fuel_category` and `fuel_category_source`
for ALL existing rows with one SQL `UPDATE ... CASE WHEN` statement that
mirrors the helper's precedence ladder verbatim. Migration UP/DOWN are
**purely additive** (no semantic to restore on DOWN, unlike
`vehicle-age-fallback`) — DOWN drops both columns and that's it. Reshape
`/api/v1/vehicles/stats/by-fuel` from `GROUP BY degalai_id` (LEFT JOIN
through the `degalai` lookup) to `GROUP BY fuel_category` (no join at all)
and update the response schema's items from `{degalai_code,
degalai_description_en, count}` to `{fuel_category,
fuel_category_description_en, count}`. Frontend's `FuelStatItem` interface
in `lib/dashboard.ts` is updated in lockstep, plus any chart consumer that
reads the old field names. The `degalai` lookup table and `degalai_id` /
`degalu_rezimas_id` FKs stay untouched — purely additive.

## Architecture

```mermaid
flowchart LR
    A["CSV row<br/>(KATEGORIJA_KLASE<br/>ELEKTRINE_TP<br/>HIBRIDINES_TP_KATEGORIJA<br/>DEGALAI<br/>DARBINIS_TURIS<br/>GALIA_ELEKTR)"] --> B[parse_int / parse_float / _str_or_none]
    B --> C[compute_fuel_category<br/>2-tuple return]
    C --> D[_build_row_dict<br/>+ fuel_category<br/>+ fuel_category_source]
    D --> E[stream_ingest<br/>COPY pipeline]
    D --> F[stream_ingest_legacy<br/>INSERT batches]
    E --> G[(vehicle_snapshots<br/>+ fuel_category<br/>+ fuel_category_source)]
    F --> G
    H["Alembic revision<br/>UPDATE ... CASE"] -.one-time backfill.-> G
    G --> I["GET /stats/by-fuel<br/>GROUP BY fuel_category"]
    I --> J[FuelStatItem<br/>frontend FuelChart]
```

## File plan

Files this feature creates or modifies. Grouped by module.

### Create

- `backend/alembic/versions/<rev>_fuel_category_derivation.py` — Alembic
  revision that ADDs `fuel_category TEXT NULL` and
  `fuel_category_source TEXT NULL` to `vehicle_snapshots` and backfills
  via a single `UPDATE ... CASE WHEN` statement mirroring
  `compute_fuel_category`'s precedence ladder. UP/DOWN SQL strings are
  exposed as module-level constants so the migration test can import
  them byte-identically. DOWN drops both columns (no semantic restore
  needed — purely additive feature, unlike `vehicle-age-fallback`).
- `backend/tests/modules/vehicles/test_fuel_category_migration.py` —
  migration-flavoured pytest using the testcontainer engine: inserts a
  hand-crafted ~16-row fixture covering all 8 buckets + the 5 precedence
  edge cases from REQ-1 acceptance, runs the backfill UPDATE statement
  imported from the migration's module-level constant, and asserts each
  row's resulting `(fuel_category, fuel_category_source)` pair byte-
  matches the Python helper's output for the same input row dict (REQ-6
  byte-equivalence test).
- `docs/specs/fuel-category-derivation/notes.md` — risk register seeded
  by the implementer in T01; backfill sanity-query results captured in
  T04; before/after `/stats/by-fuel` distribution comparison captured in
  T07.

### Modify

- `backend/app/modules/vehicles/services.py`
  - Add `compute_fuel_category(row: Mapping[str, Any]) -> tuple[str, str | None]`
    pure helper near `compute_derived_columns` (above the `# --- Commands ---`
    marker). Function is invoked from `_build_row_dict` and accepts the
    parsed-row dict (so it can read `kategorija_klase`, `darbinis_turis`,
    `galia_elektr` after parsing) — see the §"Helper signature" section
    below for the exact contract.
  - Add module-level closed-set type annotations:
    `FuelCategory = Literal['no_engine', 'electric', 'hybrid', 'diesel',
    'petrol', 'petrol_gas', 'ice_unspecified', 'unknown']` and
    `FuelCategorySource = Literal['kategorija_klase', 'elektrine_tp',
    'galia_elektr', 'hibridines_tp_kategorija', 'degalai',
    'darbinis_turis']`. mypy enforces the whitelist at the type layer
    (REQ-2 acceptance).
  - Update `_build_row_dict` to invoke the helper after lookup-FK
    resolution + the `compute_derived_columns` call, writing
    `fuel_category` and `fuel_category_source` into the row dict.
  - Add `_FUEL_CATEGORY_DESCRIPTIONS` mapping from each of the 8 buckets
    to its canonical English-prose description (e.g.
    `'ice_unspecified' -> "ICE — fuel unspecified"`) so T06's stats
    endpoint can surface a friendly description without the consumer
    having to hard-code labels.
- `backend/app/modules/vehicles/models.py` — add
  `fuel_category: Mapped[str | None] = mapped_column(Text, nullable=True)`
  and `fuel_category_source: Mapped[str | None] = mapped_column(Text,
  nullable=True)` to `VehicleSnapshot`, placed adjacent to
  `vehicle_age_years_source`. Update the class docstring to bump derived-
  column count from 4 → 6 and capture the closed-set whitelist verbatim.
- `backend/app/modules/vehicles/stats.py` — replace `stats_by_fuel`'s
  current LEFT-JOIN-through-`Degalai` shape with a direct
  `GROUP BY VehicleSnapshot.fuel_category` query. Each row's
  `fuel_category_description_en` is filled from
  `_FUEL_CATEGORY_DESCRIPTIONS` (NOT a SQL join — the description map
  is static). NULL `fuel_category` rows (theoretically zero post-
  backfill, but defensive) collapse into the `'unknown'` bucket.
- `backend/app/modules/vehicles/schemas.py` — replace `FuelStatItem`'s
  fields from `{degalai_code, degalai_description_en, count}` to
  `{fuel_category, fuel_category_description_en, count}`. `StatsByFuel`
  envelope shape unchanged (still `{snapshot_date, items: [...]}`).
- `backend/tests/modules/vehicles/test_parsers.py` — extend with the
  parametrised `compute_fuel_category` 8-bucket matrix + the precedence
  edge-case tests from REQ-6 (trailer-with-displacement → `no_engine`;
  EV-with-stray-DEGALAI → `electric`; hybrid-with-DEGALAI → `hybrid`;
  clean diesel/petrol/petrol_gas; ICE-no-label → `ice_unspecified`;
  no-signal → `unknown`).
- `backend/tests/modules/vehicles/test_models.py` — bump column-count
  assertion from 78 → 80; add `test_vehicle_snapshots_fuel_category_columns_shape`
  asserting both new columns exist on `VehicleSnapshot.__table__.columns`
  with type `Text`, `nullable=True`, no defaults.
- `backend/tests/modules/vehicles/test_cli_ingest.py` — extend the
  existing legacy-path ingest fixture with rows covering at least 4
  fuel buckets; assert `fuel_category` + `fuel_category_source` are
  populated correctly per ingested row.
- `backend/tests/modules/vehicles/test_stream_ingest_perf.py` (or the
  perf-path test file from `data-ingestion-tp-perf`) — mirror the
  legacy-path assertion on the perf-path's COPY pipeline. Cross-pipeline
  equivalence is auto-covered by the existing
  `test_stream_ingest_equivalence` loop over
  `VehicleSnapshot.__table__.columns`.
- `backend/tests/modules/vehicles/test_stats.py` — update the existing
  `/stats/by-fuel` integration tests to the new response shape
  (`fuel_category` field instead of `degalai_code`) and add an explicit
  per-bucket regression test asserting that ingesting 8 fixture rows —
  one per bucket — produces an 8-bucket distribution in the response,
  ordered by count desc.
- `frontend/src/lib/dashboard.ts` — update the `FuelStatItem` interface
  fields from `{degalai_code, degalai_description_en, count}` to
  `{fuel_category, fuel_category_description_en, count}`.
- `frontend/src/lib/dashboard.test.ts` — update the `FuelStatItem`
  shape-test to the new field names; if the existing test imports a
  fixture object, update it.
- Frontend chart consumer (`FuelChart.tsx` / `Dashboard.tsx` /
  whichever file currently reads `degalai_code` / `degalai_description_en`)
  — updated to read `fuel_category` / `fuel_category_description_en`.
  Implementer is free to keep the snake_case bucket strings as-is on
  the chart (REQ acceptance: friendly relabeling is a non-goal); the
  `fuel_category_description_en` field is available on each item if
  the chart wants to surface a human-readable label like
  `"ICE — fuel unspecified"`.

### Touch (auto-pickup, no code change)

- `backend/app/modules/vehicles/cli.py` — drives `stream_ingest`; picks
  up the two new columns transparently via `_build_row_dict`. No code
  change.
- The perf path's `column_order` / `column_types` lists derived from
  `VehicleSnapshot.__table__.columns` automatically include the new
  columns once T02 ships them. Verified read-only in T05.

## Helper signature

The pure helper accepts the **parsed** row dict (post-`_build_row_dict`
field coercion) so trailer-detection can use the lookup-FK code via the
caller's pre-resolved `kategorija_klase` source string. Concretely the
caller passes the raw CSV row (`Mapping[str, str]`) and the helper does
its own minimal coercion using the existing `_str_or_none` helper, so the
helper stays usable in the migration's byte-equivalence test fixture
without forcing the test to construct a fully-parsed row dict.

```python
def compute_fuel_category(
    row: Mapping[str, Any],
) -> tuple[FuelCategory, FuelCategorySource | None]:
    """Compute (fuel_category, fuel_category_source) per the 8-rank ladder.

    Reads from the row's RAW source-CSV columns (UPPER_SNAKE_CASE keys):
    KATEGORIJA_KLASE, ELEKTRINE_TP, HIBRIDINES_TP_KATEGORIJA, DEGALAI,
    DARBINIS_TURIS, GALIA_ELEKTR. Returns the bucket string + the source
    label (or None for the 'unknown' bucket). Pure function — no DB, no
    I/O. Whitelist enforced at the type layer via Literal annotations.
    """
```

Precedence (load-bearing — must mirror the SQL backfill line-by-line):

1. `'no_engine'` — `KATEGORIJA_KLASE` ∈ {`O1`, `O2`, `O3`, `O4`} → source `'kategorija_klase'`
2. `'electric'` — `ELEKTRINE_TP == 'Y'` → source `'elektrine_tp'`; OR `parse_float(GALIA_ELEKTR) > 0` AND `parse_int(DARBINIS_TURIS) in (None, 0)` → source `'galia_elektr'`
3. `'hybrid'` — `HIBRIDINES_TP_KATEGORIJA` non-empty (post-`_str_or_none`) → source `'hibridines_tp_kategorija'`
4. `'diesel'` — `DEGALAI == 'Dyzelinas'` → source `'degalai'`
5. `'petrol'` — `DEGALAI == 'Benzinas'` → source `'degalai'`
6. `'petrol_gas'` — `DEGALAI` contains any of `'Dujos'`, `'Suskystintos_dujos'`, `'Gamtinės_dujos'` (case-sensitive substring match per the publisher's literal labels) → source `'degalai'`
7. `'ice_unspecified'` — `parse_int(DARBINIS_TURIS) > 0` → source `'darbinis_turis'`
8. `'unknown'` — none of the above → source `None`

## Data model

### `VehicleSnapshot` (modified)

Two additive columns:

| Column | Type | Nullable | Default | Notes |
|---|---|---|---|---|
| `fuel_category` | `Text` | yes | (none) | Whitelist: 8 buckets above. App-layer enforced (no DB ENUM per REQ-2 acceptance). Backfilled to non-NULL on every existing row by T03's UPDATE; column is nullable so the schema tolerates the brief mid-migration window between `ALTER TABLE ADD COLUMN` and the `UPDATE` (REQ-2 acceptance: "nullable, no default"). |
| `fuel_category_source` | `Text` | yes | (none) | Whitelist: 6 source strings + NULL. NULL only for the `'unknown'` bucket. |

Total `vehicle_snapshots` columns: **80** (was 78 after `vehicle-age-fallback`).
PK, indexes, `row_hash` composition all untouched.

### `FuelStatItem` (response-schema shape change)

| Before (fleet-overview-dashboard T02) | After (this spec, T06) |
|---|---|
| `{degalai_code: str, degalai_description_en: str \| None, count: int}` | `{fuel_category: str, fuel_category_description_en: str, count: int}` |

`fuel_category_description_en` is now NON-nullable: every bucket has a
canonical description (the static map `_FUEL_CATEGORY_DESCRIPTIONS`),
unlike the old shape where `degalai.description_en` was a NULL-tolerant
lookup-table column. The frontend may safely consume it as `string`
(not `string | null`).

`StatsByFuel` envelope unchanged: `{snapshot_date, items: [FuelStatItem, ...]}`.

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/by-fuel` | `?snapshot_date=YYYY-MM-DD` (optional) | `StatsByFuel` (8-bucket items, sorted by `count` desc) | session cookie |

OpenAPI delta: the `FuelStatItem` schema's field names change. The
frontend openapi-ts client is currently NOT used for this endpoint
(`lib/dashboard.ts` is hand-rolled, see ADR comment in the file), so
`make generate-client` does NOT need to be invoked. The hand-rolled
TypeScript interface in `lib/dashboard.ts` is the manual mirror; T06
updates it in lockstep with the Pydantic schema.

## Backfill SQL (canonical form for T03)

The migration's UP body issues two operations in sequence (Postgres-
flavoured), with the SQL strings exposed as module-level constants for
the migration test to import:

```sql
-- UP_BACKFILL_SQL: mirrors compute_fuel_category's precedence ladder
-- line-by-line. Drift would silently produce different categories for
-- backfilled rows vs. freshly-ingested rows.
UPDATE vehicle_snapshots
SET
    fuel_category = CASE
        WHEN kategorija_klase_id IN (
            SELECT id FROM kategorija_klase WHERE code IN ('O1', 'O2', 'O3', 'O4')
        ) THEN 'no_engine'
        WHEN elektrine_tp_id IN (
            SELECT id FROM elektrine_tp WHERE code = 'Y'
        ) THEN 'electric'
        WHEN galia_elektr > 0
             AND (darbinis_turis IS NULL OR darbinis_turis = 0)
            THEN 'electric'
        WHEN hibridines_tp_kategorija_id IS NOT NULL THEN 'hybrid'
        WHEN degalai_id IN (
            SELECT id FROM degalai WHERE code = 'Dyzelinas'
        ) THEN 'diesel'
        WHEN degalai_id IN (
            SELECT id FROM degalai WHERE code = 'Benzinas'
        ) THEN 'petrol'
        WHEN degalai_id IN (
            SELECT id FROM degalai
            WHERE code LIKE '%Dujos%'
               OR code LIKE '%Suskystintos_dujos%'
               OR code LIKE '%Gamtinės_dujos%'
        ) THEN 'petrol_gas'
        WHEN darbinis_turis > 0 THEN 'ice_unspecified'
        ELSE 'unknown'
    END,
    fuel_category_source = CASE
        WHEN kategorija_klase_id IN (
            SELECT id FROM kategorija_klase WHERE code IN ('O1', 'O2', 'O3', 'O4')
        ) THEN 'kategorija_klase'
        WHEN elektrine_tp_id IN (
            SELECT id FROM elektrine_tp WHERE code = 'Y'
        ) THEN 'elektrine_tp'
        WHEN galia_elektr > 0
             AND (darbinis_turis IS NULL OR darbinis_turis = 0)
            THEN 'galia_elektr'
        WHEN hibridines_tp_kategorija_id IS NOT NULL THEN 'hibridines_tp_kategorija'
        WHEN degalai_id IN (
            SELECT id FROM degalai WHERE code IN ('Dyzelinas', 'Benzinas')
        ) THEN 'degalai'
        WHEN degalai_id IN (
            SELECT id FROM degalai
            WHERE code LIKE '%Dujos%'
               OR code LIKE '%Suskystintos_dujos%'
               OR code LIKE '%Gamtinės_dujos%'
        ) THEN 'degalai'
        WHEN darbinis_turis > 0 THEN 'darbinis_turis'
        ELSE NULL
    END;
```

The DOWN body is purely additive-reversal:

```sql
ALTER TABLE vehicle_snapshots DROP COLUMN fuel_category_source;
ALTER TABLE vehicle_snapshots DROP COLUMN fuel_category;
```

**Note on SQL form**: the `IN (SELECT ...)` subqueries dereference the
`kategorija_klase` / `elektrine_tp` / `degalai` lookup tables to compare
codes via the FK columns. Postgres' planner converts these to hash semi-
joins against the tiny lookup tables (~30 rows total across the three);
they're not nested-loop hot paths. Implementer may swap to explicit
JOINs or CTEs at their discretion if the planner produces a worse plan
on the dev DB — the only invariant is that the SQL output matches the
Python helper's output byte-for-byte on every fixture row (REQ-6
byte-equivalence test).

The CASE-WHEN branch order in the UP statement MUST match
`compute_fuel_category`'s if/elif ladder line-by-line — this is the
load-bearing equivalence reviewer should confirm. Both forms are tested
against the same hand-crafted fixture in
`test_fuel_category_migration.py` (T03) so a future drift surfaces as a
red test, not a silent data discrepancy between backfilled rows and
freshly-ingested rows.

## Test strategy

- **Unit (T01)**: `test_parsers.py::test_compute_fuel_category_*` —
  parametrised over all 8 buckets with at least one positive case AND
  at least one precedence-ordering edge case per bucket per REQ-6
  acceptance (trailer-with-displacement → `no_engine`; EV-with-stray-
  DEGALAI → `electric`; hybrid-with-DEGALAI → `hybrid`; etc.). Asserts
  return-tuple shape (string + string|None) AND that the returned
  values are members of the closed sets.
- **Unit / shape (T02)**: `test_models.py` — asserts both new columns
  declared on `VehicleSnapshot.__table__.columns` with type `Text`,
  `nullable=True`, no default. Bumps total column count to 80.
- **Migration / integration (T03)**: `test_fuel_category_migration.py`
  — uses the `async_test_engine` testcontainer; creates a small fixture
  with hand-crafted rows covering all 8 buckets PLUS the 5 precedence
  edge cases; runs the backfill SQL imported from the migration's
  module-level constant; asserts the (`fuel_category`,
  `fuel_category_source`) pair per row matches `compute_fuel_category`'s
  Python output for the same input. Asserts `count(*) before == count(*)
  after` (REQ-6 acceptance: no data loss). Adds a DOWN-direction test:
  after applying UP, run the DOWN SQL DROP COLUMN statements and assert
  the columns are gone.
- **Live-DB sanity (T04)**: orchestrator runs `alembic upgrade head` on
  the 2.33M-row dev DB, captures wall-time, runs sanity queries against
  Postgres directly, documents the bucket distribution in `notes.md`.
  Expected: ~631k diesel, ~223k petrol, ~54k petrol_gas, ~129k hybrid,
  ~28k electric, ~235k no_engine, ~1.13M ice_unspecified, ~50k unknown.
- **Integration / ingest (T05)**: extends `test_cli_ingest.py` with
  fixture rows covering at least 4 buckets, asserts the resulting
  `vehicle_snapshots` rows expose the right `fuel_category` +
  `fuel_category_source` per row. Mirror the assertion on the perf-path
  test. Verify `_ROW_HASH_FIELDS` is unchanged (REQ-4 idempotency
  contract: re-ingesting still produces `row_count_loaded == 0`).
- **Endpoint regression (T06)**: `test_stats.py` — update the existing
  `/stats/by-fuel` integration tests to the new response shape (the
  fixture's `DEGALAI`-populated rows now bucket into `diesel`/`petrol`/
  etc. instead of via the lookup join); add a per-bucket regression
  test asserting that ingesting 8 fixture rows (one per bucket) yields
  an 8-bucket distribution in the API response.
- **Frontend (T06)**: `lib/dashboard.test.ts` — update `FuelStatItem`
  shape assertions to the new field names. If a `FuelChart`-level test
  exists, update it. `make check-frontend` (eslint + prettier + tsc +
  knip + vitest) must be green.
- **End-to-end / cross-REQ (T07)**: re-run the full
  `tests/modules/vehicles/` suite + both `make check-*` gates. Live-DB
  smoke: hit the dashboard's `/stats/by-fuel` endpoint and verify the
  8-bucket distribution surfaces. Document the before/after distribution
  in `notes.md`.

## Risks & rollback

- **Risk**: Migration backfill SQL drifts from `compute_fuel_category`
  Python implementation — divergence would silently produce different
  categories for backfilled rows vs. freshly-ingested rows.
  - **Mitigation**: `test_fuel_category_migration.py` (T03) runs the
    same fixture through BOTH paths and asserts identical outputs;
    reviewer compares the SQL CASE branches against the Python if/elif
    ladder line-by-line. Same mitigation pattern as
    `vehicle-age-fallback` T03.
- **Risk**: Precedence ordering reversal — e.g. a trailer
  (`KATEGORIJA_KLASE='O2'`) with `ELEKTRINE_TP='Y'` would be
  misclassified as `electric` if `no_engine` doesn't fire FIRST. In
  practice trailers don't have ELEKTRINE_TP=Y but the precedence
  guards against future data oddities.
  - **Mitigation**: REQ-6 acceptance explicitly demands
    "would-be-misclassified-by-simpler-logic" tests per bucket. T01's
    parametrised matrix covers each precedence-edge case as its own
    parameter row.
- **Risk**: `'petrol_gas'` substring match against `'Gamtinės_dujos'`
  (with the Lithuanian `ė` character) fails at the SQL layer due to
  Postgres collation / `LIKE` case-sensitivity quirks.
  - **Mitigation**: T03's byte-equivalence test inserts a fixture row
    with the exact `Gamtinės_dujos` code and asserts both Python and
    SQL classify it as `petrol_gas`. If SQL diverges, swap to a
    case-insensitive `ILIKE` or an explicit code list. The fix lives
    in T03's SQL constants and the Python helper in lockstep.
- **Risk**: Frontend `FuelStatItem` type-change cascades to chart
  consumer code that hard-coded `degalai_code` / `degalai_description_en`
  field names — breakage may not surface until visual smoke.
  - **Mitigation**: T06's boundary explicitly includes the chart
    consumer file(s); `make check-frontend` (tsc) catches any missed
    rename at compile time. Implementer's first action in T06 is
    `grep -r "degalai_code\|degalai_description_en" frontend/src`.
- **Risk**: 2.33M-row UPDATE on local Postgres exceeds the 2-minute
  alarm threshold (REQ-3 acceptance: ≤30s target, ≤2 min alarm). The
  `vehicle-age-fallback` migration took 3m 11s on the same table due
  to index maintenance.
  - **Mitigation**: this UPDATE touches only two new (un-indexed)
    columns + zero existing columns, so heap rewrite is the only
    cost — ~30s is the empirical estimate, 2 minutes is the alarm
    threshold. T04 records actual wall-time in `notes.md`. If the
    UPDATE exceeds 5 minutes the orchestrator stops and surfaces the
    issue.
- **Risk**: `'ice_unspecified'` bucket reads opaquely on the chart —
  ~1.13M rows (~half the dataset) lands in this bucket and a snake_case
  bucket name confuses end users.
  - **Mitigation**: the API response includes `fuel_category_description_en`
    populated from `_FUEL_CATEGORY_DESCRIPTIONS` (e.g.
    `"ICE — fuel unspecified"` for `'ice_unspecified'`). The frontend
    chart MAY surface the description as the axis label without
    additional plumbing. UX polish (chart legends, tooltips) is
    explicitly deferred per spec § Non-goals.
- **Risk**: Dashboard regression — fleet-overview-dashboard's existing
  by-fuel test fixtures populate `DEGALAI` and assert against
  `degalai_code` strings.
  - **Mitigation**: T06's boundary includes `test_stats.py`; the
    implementer updates the assertions to the new field names and the
    fixture's expected bucket distribution (a row with
    `DEGALAI='Dyzelinas'` now buckets into `'diesel'` instead of
    asserting `degalai_code='Dyzelinas'`).

**Rollback**: `cd backend && uv run alembic downgrade -1` restores the
prior schema (drops both new columns) on the dev DB. `git revert
<commit-range>` reverts the code path. Both rollback steps are
independent — schema rollback alone is sufficient if the code change
has not yet committed.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/data-ingestion-tp/spec.md` — ships `_build_row_dict`,
  `VehicleSnapshot`, `stream_ingest_legacy`, the initial Alembic head,
  and the `degalai` / `kategorija_klase` / `elektrine_tp` /
  `hibridines_tp_kategorija` lookup tables (✅ done).
- `docs/specs/data-ingestion-tp-perf/spec.md` — ships `stream_ingest`
  (perf / COPY pipeline) which also calls `_build_row_dict` (✅ done).
- `docs/specs/vehicle-age-fallback/spec.md` — established the
  derived-column + `*_source` column + UPDATE backfill + dual-ingest
  wiring template this spec mirrors (✅ done; the +1 to column-count
  78 baseline is inherited).
- `docs/specs/fleet-overview-dashboard/spec.md` — ships the
  `/stats/by-fuel` endpoint that this spec reshapes (✅ done).

## Decisions recorded

No new ADR. The architectural pattern is the same as
`vehicle-age-fallback`. If a future spec needs to formalize "derived
column + companion source column + UPDATE backfill + dual-ingest
wiring" as a project pattern, that's a candidate ADR — but this spec
does not introduce a new pattern, just applies the existing one to a
second instance.

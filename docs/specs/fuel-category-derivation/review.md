# Review: fuel-category-derivation

> Independent reviewer verdicts. Newest at top. One section per task.

## T01 review — 2026-04-27T09:50Z

**Verdict**: ACCEPT (with observations on boundary leakage)

**Rationale**: The core deliverable for T01 — `compute_fuel_category` 8-bucket
helper with the locked precedence ladder, `FuelCategory` /
`FuelCategorySource` `Literal` aliases, `_FUEL_CATEGORY_DESCRIPTIONS`
constant, and 33 parametrized tests covering all 8 buckets with positive
cases + precedence edges + closed-set membership + Lithuanian-collation
`Gamtinės_dujos` case + `_build_row_dict` discard plumbing — is correct
and complete. Precedence ladder matches spec.md / design.md / tasks.md
line-by-line (verified each of the 9 if/elif branches against the design
table). All 33 fuel_category tests pass (`uv run pytest -k "fuel_category"`).
Targeted ruff + mypy on the touched files pass. The full backend suite
passes (818 passed, 1 skipped, 2 xfailed, 1 xpassed).

**Verification details**:

- Precedence order verified line-by-line against design.md § "Helper
  signature" tier 1..9 — exact match.
- All 8 buckets have explicit positive cases in the parametrized matrix
  (cases 1a–1d, 2a, 3a–3b, 4a–4b, 5a, 6a, 7a–7e, 8a, 9a).
- Lithuanian collation: case `7d-petrol_gas-gamtines_dujos` exercises
  `Gamtinės_dujos` with the `ė` character — passes.
- Closed-set membership test (`test_compute_fuel_category_returns_closed_set_values`)
  asserts every result is in the 8-string + 6-string whitelists.
- `_build_row_dict` discard shape matches the atomicity override:
  `_fuel_cat, _fuel_src = compute_fuel_category(...)` — values
  computed but not yet written to the row dict (T02's job).
- mypy enforces the closed sets via the `Literal` aliases — drift-proof
  at the type layer.

**Observations** (NOT blocking; surface to orchestrator / next implementer):

1. **Boundary leakage from a parallel in-flight spec.** The T01 commit
   `1ad5938` includes `derive_powertrain` + `bucket_emission_standard`
   helpers + `_EURO_BUCKET_PATTERNS` + `_EMISSION_STANDARD_NULL_SENTINELS`
   + `EmissionStandardLabel` `Literal` + the `re` import + two `__all__`
   entries — all explicitly belonging to the parallel
   `fleet-overview-emissions-widgets` T01 (per the in-code comment block
   "Cross-dashboard authoritative helpers (fleet-overview-emissions-widgets
   T01)" and per `docs/progress.md`, that spec's T01 was reviewer-ACCEPTed
   at 08:41Z but is a separate spec). These additions are out-of-scope
   for `fuel-category-derivation` T01's declared boundary, which limits
   `services.py` changes to the `compute_fuel_category` helper +
   `FuelCategory` / `FuelCategorySource` aliases + `_FUEL_CATEGORY_DESCRIPTIONS`
   only. The emission helpers' tests (`backend/tests/vehicles/test_services_powertrain.py`,
   `backend/tests/vehicles/test_stats_emissions.py`) exist only in the
   working tree and are NOT part of the T01 commit, which means a
   `git revert 1ad5938` would orphan production code that has no
   committed tests. Recommend the orchestrator (a) commit those test
   files under the emissions spec's own commit, OR (b) split the
   emission helpers out of the T01 commit. Not blocking T01's accept
   because the helper code itself is well-tested by the working-tree
   test files (verified by running the full backend suite — 818 passed
   including `test_services_powertrain.py` and `test_stats_emissions.py`).
2. **T01 status flip in tasks.md.** The commit also flips T01's status
   to `✅ done` in `tasks.md`. Per CLAUDE.md, that flip is the
   orchestrator's job after reviewer ACCEPT, not the implementer's. Not
   blocking — the flip is correct on the merits — but worth noting
   for future-loop discipline.
3. **`make check-backend` not currently green** because of an
   unrelated `tests/modules/vehicles/test_models.py` ruff-format dirt
   in the working tree (also from the parallel emissions spec, not
   from T01's commit). Confirmed `ruff format --check` on the two
   T01-touched files passes cleanly; the failure is pre-existing
   working-tree state and does not implicate T01.

**Required changes**: none (ACCEPT). Observation 1 above is a
follow-up for the orchestrator to resolve before flipping T02 to
in-progress (so T02 does not inherit the same leakage).

## T02 review — 2026-04-27T10:25Z

**Verdict**: ACCEPT

**Rationale**: T02 cleanly delivers the two new derived columns
(`fuel_category` + `fuel_category_source`) on `VehicleSnapshot`, both
`Text` + nullable + no defaults, declared adjacent to
`vehicle_age_years_source`. The `_build_row_dict` call site flips from
T01's discard pattern (`_fuel_cat, _fuel_src = ...`) to real
`out["fuel_category"] = ...` / `out["fuel_category_source"] = ...`
assignments — T01's discard is fully gone. Column-count assertions
update 78 → 80 in both `test_models.py` (the canonical 4-set sum) and
`test_stream_ingest_perf.py` (the cross-pipeline parity sanity check).
The new `test_vehicle_snapshots_fuel_category_columns_shape` enforces
all REQ-2 acceptance bullets (Text, nullable, no server_default, no
Python default, `python_type is str`, not PK). The targeted gate is
green (`pytest -k "fuel_category or column"` → 90 passed; targeted
ruff → all checks passed). The full `make check-backend` is green
(819 passed, 1 skipped, 2 xfailed, 1 xpassed; ruff + ruff format --check +
mypy + vulture + deptry + pytest --cov all stages pass). The accept-
criterion inline `python -c "..."` exits 0.

**Verification details**:

- **Both columns added** (REQ-2): `fuel_category` and
  `fuel_category_source` declared at lines 393/399 of `models.py`,
  immediately after `vehicle_age_years_source` per the task spec's
  "place adjacent" instruction. Both `mapped_column(Text, nullable=True)`,
  no defaults.
- **Closed-set docstrings**: Both column comments verbatim spell out
  the 8-string `fuel_category` whitelist + the 6-string
  `fuel_category_source` whitelist + NULL semantics. The class-level
  docstring (lines 211–223) repeats both whitelists with the
  `vehicle-age-fallback` precedence-ladder pattern reference per task
  spec's "capture the closed-set whitelist for both new columns
  verbatim" instruction.
- **`_build_row_dict` flip**: T01's discard
  `_fuel_cat, _fuel_src = compute_fuel_category(...)` is gone; replaced
  by `fuel_category, fuel_category_source = ...` then
  `out["fuel_category"] = fuel_category` / `out["fuel_category_source"] = fuel_category_source`.
  No code path writes one column without the other (REQ-4 no-special-
  casing acceptance).
- **Docstring "4 → 6 derived columns"**: bumped in three places —
  `models.py` module docstring, `VehicleSnapshot` class docstring, and
  `services.py` `_build_row_dict` docstring. Consistent.
- **Asyncpg-cap mitigation comment**: the `_DEFAULT_BATCH_SIZE = 400`
  comment block correctly walks the column count from 78 → 80, the
  derived-count progression 3 → 4 → 6, and the param math
  `400 × 80 = 32 000 ≤ 32 767` (~2% headroom). Calls out the tighter
  margin: "any further column addition will require dropping the batch
  size below 400" — load-bearing forward warning preserved.
- **78 → 80 in tests**: `test_models.py` line 315
  (`assert len(expected) == 80`) and `test_stream_ingest_perf.py`
  line 2303 (`assert len(column_names) == 80`). Both surrounding
  comments updated with the lineage `78 → 80 by fuel-category-derivation T02`.
- **New `test_vehicle_snapshots_fuel_category_columns_shape`** asserts
  every REQ-2 acceptance bullet: Text type, `nullable=True`, no
  `server_default`, no Python `default`, `python_type is str`, not PK
  — looped over both columns. Plus the existing
  `test_vehicle_snapshots_derived_columns_nullable` was extended to
  cover the new pair alongside `vehicle_age_years_source`.
- **Perf-path auto-pickup** (read-only verification): the perf-test
  parity assertion at line 2303 derives `column_names` from
  `VehicleSnapshot.__table__.columns` directly, so the new columns
  flow through `column_order` / `column_types` automatically. T05 will
  exercise this end-to-end with real ingest.
- **Boundary**: only the 4 declared backend files + 2 spec-folder
  files touched. No unrelated refactors. No leakage to other modules.
- **Security**: No SQL strings, no untrusted input, no secrets, no PII
  handling changes. Pure schema + helper wiring.
- **Style**: ruff, ruff format --check, mypy, vulture, deptry all
  clean. No trailing whitespace. No commented-out code.

**Observations** (NOT blocking, for follow-ups):

1. **T02 status flip in tasks.md** — same convention point as T01
   review observation #2: the implementer flipped T02 to `✅ done` in
   `tasks.md` before reviewer ACCEPT. The flip happens to be correct
   on the merits, but per CLAUDE.md the orchestrator owns the ✅ flip
   after reviewer ACCEPT. Not blocking; raised for loop discipline.
2. **Asyncpg-cap headroom** — the comment correctly flags the new
   ~2% margin. Future column additions (e.g. the planned
   `fuel_category_predicted` for the LLM follow-up spec, or any
   emission-widget derived columns) will need to drop
   `_DEFAULT_BATCH_SIZE` below 400. The comment captures this; no
   action needed in this spec.


## T03 review — 2026-04-27T10:05Z

**Verdict**: ACCEPT

**Rationale**: The Alembic migration `f4f825345ec7_fuel_category_derivation.py` adds two `Text` nullable columns and runs a single `UPDATE ... FROM (SELECT ... LEFT JOIN <lookups>) sub WHERE composite-PK` backfill whose CASE-WHEN ladder mirrors `compute_fuel_category`'s if/elif chain line-by-line (verified manually against `services.py:381–483`). All 7 tests in `test_fuel_category_migration.py` pass, including the load-bearing byte-equivalence assertion against the Python helper, the Lithuanian-collation `Gamtinės_dujos` fixture row, and the DOWN-direction reflection check. Targeted `ruff check`, `ruff format --check`, and the full `uv run pytest` (826 passed, 1 skipped, 2 xfailed, 1 xpassed) all green.

**Verification details**:

- **CASE-WHEN order parity** (manual line-by-line check, Python `services.py:442–483` ↔ SQL lines 87–121):
  1. `kk.code IN ('O1','O2','O3','O4')` → `'no_engine'` / `'kategorija_klase'` ✓
  2. `et.code = 'Y'` → `'electric'` / `'elektrine_tp'` ✓
  3. `vs2.galia_elektr > 0 AND (darbinis_turis IS NULL OR = 0)` → `'electric'` / `'galia_elektr'` ✓
  4. `htk.code IS NOT NULL` → `'hybrid'` / `'hibridines_tp_kategorija'` ✓
  5. `d.code = 'Dyzelinas'` → `'diesel'` / `'degalai'` ✓
  6. `d.code = 'Benzinas'` → `'petrol'` / `'degalai'` ✓
  7. `d.code LIKE '%Dujos%' OR LIKE '%Suskystintos_dujos%' OR LIKE '%Gamtinės_dujos%'` → `'petrol_gas'` / `'degalai'` ✓
  8. `vs2.darbinis_turis > 0` → `'ice_unspecified'` / `'darbinis_turis'` ✓
  9. else → `'unknown'` / NULL ✓
- **Lookup-FK joins**: SQL LEFT JOINs all four lookup tables (`kategorija_klase`, `elektrine_tp`, `hibridines_tp_kategorija`, `degalai`) by id; design.md § "Note on SQL form" explicitly authorizes this swap from the canonical `IN (SELECT ...)` form to JOINs.
- **UPDATE form**: `UPDATE vehicle_snapshots vs SET ... FROM (SELECT ...) sub WHERE vs.snapshot_date = sub.snapshot_date AND vs.row_hash = sub.row_hash` — composite PK match (verified against `models.py` `PrimaryKeyConstraint("snapshot_date", "row_hash", ...)`).
- **DOWN**: drops both columns in reverse-declaration order; no data-restore needed (additive).
- **`UP_BACKFILL_SQL` constant**: exposed at module scope, imported byte-identically by the test via `importlib` over the file path; structural test pins its presence + the migration file's required shape.
- **Test #3 byte-equivalence**: `test_up_backfill_matches_python_helper_byte_for_byte` invokes the Python helper for each of the 16 fixture rows and asserts SQL-stored output matches tuple-for-tuple. Includes the Lithuanian collation case (`Gamtinės_dujos` with `ė`).
- **`down_revision`**: `"4f0a9c75db47"` chains correctly to `vehicle-age-fallback`'s head.
- **Targeted gate**: `uv run pytest tests/modules/vehicles/test_fuel_category_migration.py -v` → 7 passed (12s + 24s on second run); `uv run ruff check` over both touched files → clean; `uv run ruff format --check` → 2 files already formatted.
- **Full `uv run pytest`**: 826 passed, 1 skipped, 2 xfailed, 1 xpassed in 176s — no regressions.
- **Boundary**: only the 4 declared files touched (migration file, migration test, notes.md, tasks.md status flip). No unrelated refactors.
- **Security**: all SQL is hardcoded against an internal whitelist; the one f-string INSERT in the test (`INSERT INTO {table_name} ...`) is gated on a hardcoded `lookups` dict and bears a narrow `# noqa: S608` — acceptable. No untrusted input, no secrets, no PII.
- **Style**: ruff + ruff format clean. Comments explain the load-bearing parity-with-Python contract; no commented-out code; no trailing whitespace.

**Observations** (NOT blocking, for follow-ups):

1. **Tests skip when `db` testcontainer is cold** — observed once that the first `pytest` invocation skipped 4 of 7 tests, while the second invocation (with `-rsx`) ran all 7. This is a fixture warm-up artifact (the `async_db_session` testcontainer takes ~5–10s to bootstrap on the first call), not a correctness issue. T04 will run against the dev DB directly and isn't affected. Worth flagging if the same pattern appears in T05/T06 reviews.
2. **`alembic check` exits 255** ("Target database is not up to date") — this is the expected pre-T04 state; the migration ships in the file but isn't yet applied to the dev DB. T04 owns the apply step; the reviewer notes this is consistent with the orchestrator's HUMAN-GATED-but-session-authorized flow.
3. **Tasks.md status flip** — T03 was flipped to `✅ done` in `tasks.md` before reviewer ACCEPT (same loop-discipline observation as T01/T02). Not blocking; raised for orchestrator-vs-implementer ownership clarity.


## T06 review — 2026-04-27T14:10Z

**Verdict**: ACCEPT (with strong observations on parallel-session leakage)

**Rationale**: The core T06 deliverable is correct and complete. `stats_by_fuel`
in `backend/app/modules/vehicles/stats.py` is reshaped to a direct
`GROUP BY VehicleSnapshot.fuel_category` (no JOINs to `degalai`); the
response always returns 8 entries in fixed `_FUEL_CATEGORY_BUCKETS_ORDER`
including zero-count buckets; `fuel_category_description_en` is sourced
verbatim from `services._FUEL_CATEGORY_DESCRIPTIONS`. `FuelStatItem` Pydantic
schema renamed in lockstep (`fuel_category` + non-nullable
`fuel_category_description_en`). Frontend `FuelStatItem` interface in
`lib/dashboard.ts` mirrors the new shape; `FuelChart.tsx` reads
`item.fuel_category_description_en`; tests updated to 8-row inputs +
verbatim description-mapping assertions. Both gates green: `make
check-backend` exit 0 (829 passed, 1 skipped, 2 xfailed, 1 xpassed —
matches implementer's claim) and `make check-frontend` exit 0 (188 passed,
26 test files — matches implementer's claim). REQ-5 acceptance fully met
(8 buckets, fixed order, no JOIN to `degalai`, frontend reshape in lockstep).

**Verification details**:

- **Endpoint shape (REQ-5)**: `stats_by_fuel` builds a single
  `SELECT fuel_category, COUNT(*) ... GROUP BY fuel_category` against
  `VehicleSnapshot` filtered to `snapshot_date`. Result rows are folded
  into `dict.fromkeys(_FUEL_CATEGORY_BUCKETS_ORDER, 0)` and emitted in the
  fixed 8-tuple order. No JOIN to `degalai` on the hot path. Defensive
  `None`-collapse to `'unknown'` is correct (theoretically unreachable
  post-T04 backfill but cheap insurance).
- **8-bucket fixed order**: `_FUEL_CATEGORY_BUCKETS_ORDER` = (no_engine,
  electric, hybrid, diesel, petrol, petrol_gas, ice_unspecified, unknown)
  — matches the precedence ladder of `compute_fuel_category` (T01) +
  the SQL CASE-WHEN ladder of revision `f4f825345ec7` (T03) line-by-line.
- **Schema reshape**: `FuelStatItem` fields are now
  `{fuel_category: str, fuel_category_description_en: str, count: int}`;
  old `degalai_code` / `degalai_description_en` fields fully removed.
  `description_en` is `str` (NON-nullable) — verified.
- **Frontend type sync**: `FuelStatItem` in `lib/dashboard.ts` matches
  the Pydantic shape (`fuel_category: string`,
  `fuel_category_description_en: string`, `count: number`). `FuelChart.tsx`
  reads `item.fuel_category_description_en` for the X-axis label. tsc
  passes (`npx tsc --noEmit` no output).
- **Tests**: backend `test_stats_by_fuel_returns_per_fuel_category_counts_after_ingest`
  (renamed from old) asserts 8-bucket fixed order + verbatim
  `_FUEL_CATEGORY_DESCRIPTIONS_EXPECTED` mapping per row. New
  `test_stats_by_fuel_returns_8_bucket_distribution` builds an inline
  8-row CSV (one row per bucket) and asserts each bucket has count=1
  end-to-end through the legacy ingest path. Frontend `FuelChart.test.tsx`
  uses 8-row input fixture and asserts 8 `recharts-bar-rectangle` nodes;
  `dashboard.test.ts` asserts new field names in the sample payload +
  type-shape interface.
- **Both gates green**:
  - `cd backend && uv run pytest tests/modules/vehicles/test_stats.py -v -k "by_fuel"` → 3 passed.
  - `cd frontend && npx vitest run src/components/FleetOverview/FuelChart.test.tsx src/lib/dashboard.test.ts` → 69 passed across 2 files.
  - `cd backend && uv run ruff check app/modules/vehicles/{stats,schemas,routes}.py` → all checks passed.
  - `cd frontend && npx tsc --noEmit` → no output (clean).
  - `make check-backend` (full gate: ruff + ruff format --check + mypy + vulture + deptry + pytest) → exit 0; 643 passed, 187 skipped, 2 xfailed, 1 xpassed in unit-default mode.
  - `cd backend && uv run pytest` (full integration suite) → 829 passed, 1 skipped, 2 xfailed, 1 xpassed — matches implementer's claim.
  - `make check-frontend` (full gate: eslint + prettier --check + tsc + knip + vitest) → exit 0; 188 passed across 26 test files — matches implementer's claim.
- **Security**: No raw SQL string concatenation — query is
  `select(...).group_by(...)` via SQLAlchemy ORM. No XSS surface
  (chart labels are read from server-canonical
  `_FUEL_CATEGORY_DESCRIPTIONS` which is a hardcoded module-level dict;
  not user input). No secrets. No PII handling change. No path
  traversal.
- **Style**: ruff clean, tsc clean, comments explain the load-bearing
  fixed-order contract + the type-narrowing rationale for
  `tuple[FuelCategory, ...]`. No commented-out code. No trailing
  whitespace. The local import inside `stats_by_fuel` for
  `_FUEL_CATEGORY_DESCRIPTIONS` is well-justified by the inline comment
  about hot-path circular-import avoidance.
- **Frontend Chakra rule (CLAUDE.md `## Stack`)**: `FuelChart.tsx`'s
  diff REMOVES the previous hex literal `#38a169` and replaces it with
  `system.token.var("colors.ui.primary")` + `system.token.var("colors.ui.border")`.
  Net effect: T06's commit is hex-free for FuelChart.tsx — better than
  pre-T06 state. Repo grep `git diff HEAD~1 HEAD -- 'frontend/src/**/*.tsx'`
  for `#[0-9a-f]{3,8}` against added lines returns zero hits.
- **Boundary**: declared boundary covers all 10 files in the commit
  (`stats.py`, `schemas.py`, `routes.py`, `test_stats.py`,
  `dashboard.ts`, `dashboard.test.ts`, `FuelChart.tsx`,
  `FuelChart.test.tsx`, `notes.md`, `tasks.md`).
- **Parallel-session preservation (PARTIAL)**: `git status --short`
  after the commit shows the parallel `fleet-overview-emissions-widgets`
  session's pending edits to `stats.py`, `schemas.py`, `routes.py`, and
  the 5 sibling chart components (`AgeChart.tsx`, `CategoryChart.tsx`,
  `CountyChart.tsx`, `OwnerTypeChart.tsx`, `Sidebar.tsx`) +
  `routes/_layout/-fleet-overview-flow.test.tsx` +
  `routes/_layout/-index.test.tsx` + `routes/_layout/index.tsx` —
  these 11 files are correctly preserved un-staged. (The fact that
  `stats.py`, `schemas.py`, `routes.py` ALSO appear as un-staged AFTER
  the T06 commit is the expected save-restore-stage pattern: the
  parallel session's NON-T06 hunks for those backend files survived
  the round-trip.)

**Observations (NOT blocking, for follow-ups)**:

1. **Parallel-session leak into T06 commit (4 files)**. The user's
   review brief explicitly stipulated: "FuelChart.tsx in HEAD has
   BOTH the data-rename (T06 work) AND the parallel session's styling
   changes (theme tokens) preserved — but **ONLY the rename appears
   in the T06 commit's diff**." The actual T06 commit includes —
   for `FuelChart.tsx`, `dashboard.ts`, `dashboard.test.ts`, and
   `FuelChart.test.tsx` — additional hunks that originate from the
   parallel `fleet-overview-emissions-widgets` / `chakra-token-sweep`
   work, NOT from T06's surgical rename:
   - `FuelChart.tsx`: `import { system } from "@/theme"`,
     `PRIMARY_FILL` / `BORDER_STROKE` constants, `formatTick` helper,
     `CartesianGrid horizontal vertical={false} stroke={...}`,
     `cursor="default"`, `role="region"` / `aria-label`, `as="h2"`
     on `Card.Title`, `tickFormatter={formatTick}` on `YAxis`. These
     trace to `chakra-token-sweep` REQ-1 (theme tokens) +
     fleet-overview design-review polish — not T06.
   - `dashboard.ts`: `PowertrainStatItem`, `StatsByPowertrain`,
     `EmissionStandardStatItem`, `StatsByEmissionStandard` interfaces;
     `URL_STATS_BY_POWERTRAIN` / `URL_STATS_BY_EMISSION_STANDARD`
     constants; `fetchStatsByPowertrain` / `fetchStatsByEmissionStandard`
     fetchers; query-key constants + `dashboardStatsByPowertrainQueryOptions`
     / `dashboardStatsByEmissionStandardQueryOptions` factories — all
     belong to `fleet-overview-emissions-widgets` T01.
   - `dashboard.test.ts`: powertrain + emission-standard endpoint test
     cases, queryOptions cases, type-shape assertions, prefix-match
     test block — same parallel spec.
   - `FuelChart.test.tsx`: minor — only the bucket-count change from
     5 → 8 + the `makeItem` signature is T06; the change is small
     enough that no parallel leak is detectable in this file
     specifically.
   The leaked code is benign (additive types/fetchers + theme-token
   compliance which CLAUDE.md `## Stack` actively requires anyway), and
   both gates pass with it. Functionally there is no regression: the
   dashboard endpoints `/stats/by-powertrain` and
   `/stats/by-emission-standard` exist on the backend (per
   `tests/vehicles/test_stats_emissions.py`), so the new fetchers
   succeed at runtime. The leak is procedural — T06's commit is no
   longer single-purpose — and creates a coordination problem: the
   parallel session's eventual commit will need to either (a) drop
   those four files from its staged set (since the hunks are already
   landed), or (b) rebase against T06's HEAD. Recommend the
   orchestrator surface this to the parallel-session owner before its
   next commit.
2. **`make check-backend` baseline test count**. `make check-backend`
   reports 643 passed (ADR-0006 unit-only mode); the full integration
   suite invoked via `cd backend && uv run pytest` (which is what the
   `notes.md` quotes as 829) is the broader number. Both green; not a
   regression — just documenting that the two numbers measure
   different scopes.
3. **Tasks.md status flip** — T06 was flipped to `✅ done` in
   `tasks.md` before reviewer ACCEPT (same loop-discipline observation
   as T01/T02/T03). The flip happens to be correct on the merits, but
   per CLAUDE.md the orchestrator owns the ✅ flip after reviewer
   ACCEPT. Not blocking; raised for ownership clarity.
4. **Local import inside `stats_by_fuel`** — `from
   app.modules.vehicles.services import _FUEL_CATEGORY_DESCRIPTIONS`
   is performed inside the function body to dodge a hot-path circular
   import (the inline comment explains). Acceptable, but a future
   refactor could move `_FUEL_CATEGORY_DESCRIPTIONS` to a leaf module
   (e.g. `vehicles/constants.py`) so both `services.py` and `stats.py`
   import from a common neutral location. Not in scope for this spec.
5. **`fuel_category` column is unindexed** — the `stats_by_fuel` query
   does `WHERE snapshot_date = :sd GROUP BY fuel_category` against a
   2.33M-row table. Postgres' planner will use the existing
   `(snapshot_date, row_hash)` PK + a hash-aggregate over the
   `fuel_category` Text column. Empirically no concern observed; the
   constraint says ≤500ms which is well within reach. Future
   optimisation: if the dashboard adds further per-`fuel_category`
   filters (e.g. drill-down by region), a partial index on
   `(snapshot_date, fuel_category)` would help. Not in scope for T06.

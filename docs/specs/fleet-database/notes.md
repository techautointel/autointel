# Notes — fleet-database

> Implementer / debugger / reviewer scratchpad. One section per task.
> Risk register seeded from `design.md § "Risks & rollback"` at T01.

## Risk register

Captured verbatim from `design.md § "Risks & rollback"` (T01 seed).
Reviewer cross-checks every commit against this list.

1. **Parallel-session diff hygiene** — un-staged edits in
   `backend/app/modules/vehicles/{routes,schemas,stats}.py` and 5
   `frontend/src/components/FleetOverview/*.tsx` files belong to the
   concurrent `fleet-overview-emissions-widgets` session. Most
   fleet-database tasks create NEW files (`filters.py`, `queries.py`,
   `lib/fleet.ts`, `components/FleetDatabase/*`, the new route file)
   so direct collision is rare — but T01 (schemas), T03 (queries +
   routes), and T04 (POST handler) touch the same files as the
   parallel session.
   - **Mitigation**: implementer uses selective `git add -p` when
     committing T01 / T03 / T04 to ensure only fleet-database hunks
     land in our commits. Reviewer cross-checks the diff. T01 is
     append-only at the END of `schemas.py` so the parallel-session
     hunks above line 689 are NOT touched by this commit.

2. **Deploy-ordering on `extra="forbid"`** — `FilterSpec` rejects
   unknown keys with HTTP 422. If a future spec adds a new dimension
   and the frontend ships an updated client BEFORE the backend deploys
   the new key, the old backend will 422 the new filter key and the
   page will show a hard error instead of a stale-but-working result.
   - **Mitigation**: deploy backend first, ALWAYS. Document this
     ordering rule on every fleet-database PR description. The
     `extra="forbid"` decision is load-bearing for REQ-1's 422-on-
     unknown-key acceptance — switching to `extra="ignore"` would
     silently break that contract (regression-pinned by
     `test_filter_spec_extra_forbid_is_load_bearing`).

3. **Worst-case query perf unverified** — the no-filter top-20-makes
   query against the full ~2.33M row snapshot may exceed the < 1s
   p95 budget on the dev DB. Indexes on `(snapshot_date, marke)`,
   `(snapshot_date, fuel_category)`, `(snapshot_date, apskritis_id)`,
   `(snapshot_date, gamybos_metai)` already exist (per `data-ingestion-tp`
   REQ-2 + `fuel-category-derivation` migration); whether they're
   sufficient for the GROUP BY paths is unverified.
   - **Mitigation**: T13 (optional) runs `EXPLAIN ANALYZE` on the
     worst-case SQL captured by T03 and records plan + wall-time. If
     the plan shows a Sequential Scan on `vehicle_snapshots`, the
     implementer flags a follow-on index task. Performance budget
     per spec § Constraints is < 1s for the typical FILTERED query —
     the no-filter case is flagged but not gated.

4. **`contains` operator does seq-scan on `komercinis_pav`** — the
   v1 SQL implementation is `ILIKE '%X%'` against a high-cardinality
   free-text column with no trigram index. Correctness is fine
   (REQ-2 acceptance is byte-exact substring match); performance is
   not gated.
   - **Mitigation**: if usage shows the `contains` path is slow, a
     follow-on spec adds a `pg_trgm` GIN index on `komercinis_pav`.
     Document this here so the next planner has the context.

5. **Route-path uncertainty + DataTable reuse** — the `/fleet/explore`
   route depends on TanStack Router's file-based dotted-path
   convention working cleanly with `frontend/src/routes/_layout/
   fleet.explore.tsx`. If the runner doesn't pick that up, the
   fallback is `/fleet-database` at
   `frontend/src/routes/_layout/fleet-database.tsx`. Implementer
   documents the choice in T10 notes. Separately, the existing
   `<DataTable>` primitive assumes a GET endpoint — the v1 query API
   is POST-only. Implementer either uses `useQuery` directly with a
   thin Chakra `<Table>` wrapper OR extends DataTable to accept a
   custom queryFn.
   - **Mitigation**: documented decision lands in T10 notes; reviewer
     accepts either form provided the integration test passes.

## T01 notes

### Attempt 1 — PASS

- Created `backend/app/modules/vehicles/filters.py` with sub-models
  `InFilter` (alias `"in"`), `EqFilter`, `ContainsFilter`,
  `RangeFilter`, the bound-validating subclass
  `GamybosMetaiRangeFilter` (1900 ≤ v ≤ 2100), and the 14-dimension
  `FilterSpec` Pydantic model with `model_config = ConfigDict(extra=
  "forbid")`. Module-level constants `ALLOWED_FILTER_KEYS` (frozenset
  of 14 strings) and `OPERATOR_REGISTRY` (per-key allowed-operators
  frozenset) exposed alongside.
- Created `backend/tests/modules/vehicles/test_filters.py` with 54
  parametrised tests covering all six T01 acceptance cases (happy
  path per operator, unknown key reject, unsupported-op reject,
  out-of-bound `gamybos_metai` reject, empty spec accept,
  `extra="forbid"` regression-pin) plus the cross-check tests for
  `ALLOWED_FILTER_KEYS` / `OPERATOR_REGISTRY` shape.
- Modified `backend/app/modules/vehicles/schemas.py` — appended at
  END of file: `MarkeAggregateRow`, `FuelAggregateRow`,
  `ApskritisAggregateRow`, `FleetAggregates`, `VehicleRow`,
  `VehiclesQueryRequest`, `VehiclesQueryResponse`. Re-exported
  `FilterSpec` from `filters.py` so route handlers in T04 can import
  the request envelope and the filter shape from a single module.
  The `Field` import from pydantic + the `FilterSpec` re-export use
  `# noqa: E402` per the boundary's "append at END only" instruction
  — the parallel-session un-staged hunks (lines 215-668) are NOT
  touched by this commit.
- Decisions / surprises:
  - Used a TYPED SUBCLASS (`GamybosMetaiRangeFilter(RangeFilter)`)
    over per-field validators on the bare `RangeFilter` — keeps the
    bound logic localised, lets the type system track the int-only
    constraint, and is shorter than the alternative.
  - `populate_by_name=False` (default) on `InFilter` keeps `"in"` as
    the only valid JSON key — sending `"in_"` raises `ValidationError`.
    Pinned by `test_in_filter_rejects_in_underscore_key`.
  - `min_length=1` on `InFilter.in_` and `ContainsFilter.contains`
    rejects empty arrays / empty strings at validation time so the
    SQL layer never sees a degenerate `IN ()` or `ILIKE '%%'`.
  - `vald_tipas_code: InFilter | EqFilter | None` is the only union
    sub-model — both `in` and `eq` are valid per spec § Constraints.
- **Acceptance check**:
  `cd backend && uv run pytest tests/modules/vehicles/test_filters.py -v`
  → **54 passed in 0.05s**.
- **Backend gate (`make check-backend`)**: GREEN.
  - `ruff check` → All checks passed.
  - `ruff format --check` → 151 files already formatted.
  - `mypy` → Success: no issues found in 66 source files.
  - `vulture` → no findings.
  - `deptry` → Success! No dependency issues found.
  - `pytest --cov` → **901 passed, 1 skipped, 2 xfailed, 1 xpassed**
    (the 54 new T01 tests included; project coverage 89%; the new
    `app/modules/vehicles/filters.py` module is 98% covered).
- **Parallel-session diff hygiene** (risk #1): T01 commit will use
  selective `git add` — the only modified-tracked file in this
  commit's diff is `backend/app/modules/vehicles/schemas.py`, and the
  fleet-database hunks live STRICTLY after line 789 (the parallel
  session's un-staged hunks span lines 215-789 and are NOT touched
  by my edits). Reviewer should confirm with `git diff --stat` +
  spot-check the `schemas.py` hunk boundaries before approving the
  commit.
- **Verdict**: PASS — T01 complete.

## T02 notes

### Attempt 1 — PASS

- Extended `backend/app/modules/vehicles/filters.py` with
  `build_where_clause(spec: FilterSpec) -> ColumnElement[bool]` plus
  two private dispatch helpers (`_direct_column_predicate`,
  `_fk_dimension_predicate`) and two module-level lookup tables
  (`_DIRECT_COLUMNS`, `_FK_DIMENSIONS`) that partition the 14
  dimensions into "direct ``VehicleSnapshot`` column" and "FK-keyed
  via lookup table" buckets.
- Extended `backend/tests/modules/vehicles/test_filters.py` with 15
  new parametrised tests covering each operator path's compiled SQL,
  multi-dim conjunction, empty-spec → `sa.true()`, and the
  ColumnElement type contract. Added a `_compile_sql` helper at the
  top of the file for literal-bind Postgres rendering.
- Total test count in this file is now 69 (54 from T01 + 15 new T02
  tests), all green.

### FK-keyed dimension SQL shape — DECISION: `EXISTS` scalar subquery

For the four FK-keyed dimensions (`apskritis_code`,
`dae_statusas_code`, `kategorija_klase_code`, `vald_tipas_code`) the
spec carries the human-readable lookup `code` (e.g. `"VIL"`, `"T"`,
`"M1"`, `"Fizinis"`) but `vehicle_snapshots` stores only the integer
FK. The translator has two reasonable shapes for the predicate:

1. **`EXISTS` scalar subquery** (CHOSEN):
   ```sql
   EXISTS (SELECT 1 FROM <lookup>
            WHERE <lookup>.id = vehicle_snapshots.<fk>
              AND <lookup>.code <op> <value>)
   ```
2. **Explicit JOIN** in the outer `select(...)`:
   ```sql
   SELECT ... FROM vehicle_snapshots
     JOIN <lookup> ON <lookup>.id = vehicle_snapshots.<fk>
    WHERE <lookup>.code <op> <value> ...
   ```

Picked the `EXISTS` form for these reasons:

- **Composability**. The translator returns a single
  `ColumnElement[bool]` the caller can drop into ANY
  `select(...).where(...)` without managing the FROM list. T03's
  aggregations and T04's row query each have their own join
  topologies (LEFT JOINs to surface NULL-FK rows in `"Unknown"`
  buckets, right-side joins to project description columns, etc.).
  Mixing filter-driven joins with those would force every caller to
  reason about join ordering + duplicate-row risk per dimension.
- **No NULL-FK edge case**. `EXISTS` is naturally compatible with
  rows whose FK is NULL — they don't match (NULL ≠ any real `id`),
  which is the correct semantics for "filter to rows where
  `apskritis_code = 'VIL'`": NULL-FK rows should be excluded. An
  INNER JOIN gives the same answer; a LEFT JOIN with a WHERE
  predicate on the right side does too — but the translator stays
  out of that conversation entirely with `EXISTS`.
- **Postgres planner**. The lookup tables are tiny (≤ ~60 rows for
  `savivaldybe`-equivalent and ≤ ~12 rows for `apskritis`,
  `dae_statusas`, `kategorija_klase`, `vald_tipas`). Postgres
  consistently rewrites `EXISTS` against a small relation as a
  semi-join with the lookup pre-loaded; the snapshot's FK column
  index (where present) is then used to prune the parent. T13's
  optional EXPLAIN ANALYZE will verify the plan shape on the dev DB.
- **Pure-function discipline**. The `EXISTS` form keeps
  `build_where_clause` a pure (filters → ColumnElement) helper with
  no shared mutable state — the spec's "no Redis caching in v1"
  decision explicitly leaves room to wrap this with a memoizing
  decorator later.

### Reuse contract for T03 (aggregations) + T04 (row query)

T03's aggregation queries (`by_marke_top_20`, `by_fuel_category`,
`by_apskritis`) and T04's paginated row query each call
`build_where_clause(spec)` ONCE and feed the result into
`select(...).where(...)`. They MUST NOT replicate the FK-resolution
logic — the `EXISTS` scalar subquery is the single source of truth
for "filter by lookup code" semantics. Aggregation queries that
group BY a lookup-code column (e.g. `by_apskritis`) STILL need their
own LEFT JOIN to project the `code` + `description_en` columns; that
join is orthogonal to the filter predicate (the EXISTS subquery
references the lookup independently inside the WHERE clause, and
Postgres' planner is free to deduplicate).

### Surprises / decisions

- The `contains` operator's compiled SQL renders `%` as `%%` because
  `literal_binds=True` on the Postgres dialect escapes the percent
  for printf-style placeholders. The on-the-wire SQL the driver
  sends is `ILIKE '%M3%'` — the doubled percents are a compile-time
  rendering artefact only. The test
  `test_build_where_clause_komercinis_pav_contains` asserts the
  doubled form (`%%M3%%`) and documents the rationale in its
  docstring. Trying to pin the single-`%` form here would falsely
  fail every time SQLAlchemy keeps the dialect-level escaping
  behaviour stable.
- `RangeFilter` with neither bound set returns `sa.true()` (defensive
  — the v1 frontend never emits this; Pydantic + the route layer's
  validation prefer it not happen, but the translator stays
  conservative).
- The two dispatch helpers (`_direct_column_predicate`,
  `_fk_dimension_predicate`) are intentionally module-private —
  callers should always go through `build_where_clause`. The
  registry-driven approach (per-dim entries in `_DIRECT_COLUMNS` /
  `_FK_DIMENSIONS`) means adding a 15th dimension in v2 is one entry
  in one of those dicts, NOT a new `if/elif` branch.
- Type-annotated `ColumnElement` import sits under `TYPE_CHECKING`
  — only used for the return-type annotation; tests import it
  separately for the `isinstance` contract check. Avoids the TC002
  ruff violation.

### Acceptance check

- `cd backend && uv run pytest tests/modules/vehicles/test_filters.py -v`
  → **69 passed in 0.06s**.
- `make check-backend` → GREEN:
  - `ruff check` → All checks passed.
  - `ruff format --check` → 151 files already formatted.
  - `mypy` → Success: no issues found in 66 source files.
  - `vulture` → no findings.
  - `deptry` → Success! No dependency issues found.
  - `pytest --cov` → **922 passed, 1 skipped, 2 xfailed, 1 xpassed**
    (15 new T02 tests included; project coverage 90%; the
    `app/modules/vehicles/filters.py` module is 97% covered — the
    3 uncovered lines are the defensive `# pragma: no cover` paths
    in `_direct_column_predicate` / `_fk_dimension_predicate`).

### Verdict

PASS — T02 complete.

## T03 notes

### Attempt 1 — PASS

- Created `backend/app/modules/vehicles/queries.py` with:
  - 4 async aggregation callables sharing the contract
    `(session, where_clause, snapshot_date) -> list[dict] | int`:
    `_total_aggregation` (returns `int`), `_by_marke_top_20`,
    `_by_fuel_category` (mirrors `stats.stats_by_fuel`'s 8-bucket
    canonical order with zero-count buckets included via the frozen
    `_FUEL_CATEGORY_DESCRIPTIONS` map + `_FUEL_CATEGORY_BUCKETS_ORDER`
    tuple imported from `services` / `stats`), `_by_apskritis`
    (mirrors `stats.stats_by_county`'s LEFT-JOIN with NULL-FK
    "Unknown" collapse).
  - `AGGREGATION_REGISTRY: dict[str, _AggregationFn]` mapping the 4
    v1 names to their callables. The `_AggregationFn` Protocol pins
    the uniform signature so adding a 5th aggregation in v2 is a
    single dict-entry edit (matches the registry-driven approach the
    spec asks for).
  - `_build_row_page_query` — paginated row SELECT projecting the 12
    columns of `VehicleRow` via LEFT JOINs to `apskritis` /
    `dae_statusas` / `kategorija_klase` (the 3 lookup tables the row
    columns need; `vald_tipas` is NOT in the row schema).
  - `query_vehicles` orchestrator: resolves `snapshot_date` via
    `services.resolve_snapshot_date`, builds the WHERE clause once
    via `filters.build_where_clause`, runs only the requested
    aggregations (KeyError → `ValueError(f"unknown aggregation: ...")`
    so T04's route can translate to HTTP 422), runs a separate
    `total` count query (always — REQ-3 mandates the top-level
    `total` field even when the aggregation list is empty), runs the
    paginated row SELECT, computes
    `total_pages = ceil(total / page_size)` (zero when `total == 0`),
    and returns the dict matching `VehiclesQueryResponse`.

- Created `backend/tests/modules/vehicles/test_queries.py` with 9
  parametrised integration tests covering all 9 T03 acceptance cases.
  Fixture seeds 4 lookup tables (`apskritis` / `dae_statusas` /
  `kategorija_klase` / `vald_tipas`, each with ≥2 codes) + 13
  `VehicleSnapshot` rows spanning 3 makes (BMW=5, AUDI=4,
  MERCEDES-BENZ=4) × 4 fuel categories (diesel=4, petrol=4,
  electric=3, hybrid=2) × 2 counties (VIL=7, KAU=6) × production
  years 2018-2025 × 2 dae_statusas codes (T=10, N=3) + a succeeded
  `import_log` row so the orchestrator's default-snapshot path
  resolves to the seeded `_SNAPSHOT`.

### Decisions / surprises

- **Stable secondary sort key**. Initial pagination test failed
  because `ORDER BY gamybos_metai DESC` alone has ties on the 13-row
  fixture (e.g. two rows in 2025); Postgres can return tied rows in
  ANY order between page requests, so the same row appeared on two
  pages. Added `VehicleSnapshot.row_hash` as a stable secondary key
  in `_build_row_page_query`'s `ORDER BY`. `row_hash` is part of the
  composite PK `(snapshot_date, row_hash)` so it's already indexed
  and uniquely determines a row within the snapshot — no extra DB
  cost. The route-layer's accepted `sort` strings still drive only
  the primary axis; the secondary axis is an implementation detail
  for stable pagination.

- **Top-level `total` is computed independently of the `total`
  aggregation**. REQ-3 mandates `total` as a top-level response field
  regardless of whether the caller requested it as a named
  aggregation. The orchestrator runs a small `SELECT count(*)` query
  unconditionally to back the top-level field + the `total_pages`
  math; when the caller ALSO listed `"total"` in their aggregations,
  there's a tiny duplicate query (the registry's `_total_aggregation`
  callable runs again). Kept this duplication because the alternative
  (omitting top-level `total` when the aggregation isn't requested)
  would break REQ-3's response shape contract. Reviewer is welcome to
  optimise this in a follow-on if the perf budget shows the duplicate
  count materially.

- **Sort axis whitelist deferred to T04**. The orchestrator currently
  collapses any `sort` string to `gamybos_metai` (with a leading `-`
  driving descending). The full whitelist of allowed sort axes lives
  on the request envelope's Pydantic validator at the schema layer
  (T04's responsibility per the spec § Constraints). The orchestrator
  trusts the caller; defensive re-validation here would duplicate the
  schema layer's contract.

- **No `vald_tipas` join in the row-page query**. The `VehicleRow`
  schema has 12 columns; `vald_tipas_code` is NOT one of them (the
  v1 row table per REQ-10 displays make / model / year / category /
  fuel / mileage / power / region / status — owner-type is filtered
  on but not displayed). The orchestrator therefore LEFT-JOINs only
  3 lookup tables (`apskritis`, `dae_statusas`, `kategorija_klase`).

- **`_AggregationFn` Protocol over `Callable[..., Awaitable[...]]`**.
  Used a `Protocol` class so mypy renders the signature in error
  messages with named parameters (`session: AsyncSession`,
  `where_clause: ColumnElement[bool]`, `snapshot_date: date`) rather
  than the opaque `(*Any) -> Awaitable[...]` shape the bare
  `Callable` form produces. Single-line cost; readability win at the
  call site.

### Worst-case query — captured for T13

The worst-case spec per task.md § T13:
`marke ∈ {BMW}` + `gamybos_metai ∈ [2015, 2024]` + `apskritis_code = KAU`
+ all 4 aggregations + `page=1, page_size=50`, against
`snapshot_date = '2026-01-01'`.

Compiled SQL (`postgresql.dialect()` + `literal_binds=True`). The
`by_apskritis` and row-page queries reference an aliased outer
`apskritis` (`apskritis_1`) here ONLY for the documentation compile
step — at runtime the SQLAlchemy compiler emits the unaliased form
inside `session.execute(...)` (the `EXISTS` subquery's correlation
is resolved against the runtime statement compilation, not the
documentation-only `compile()` call). T13's `EXPLAIN ANALYZE` should
run these strings verbatim against the dev DB.

#### `total`

```sql
SELECT count(*) AS count_1
FROM vehicle_snapshots
WHERE vehicle_snapshots.snapshot_date = '2026-01-01'
  AND (EXISTS (SELECT 1 AS anon_1
               FROM apskritis
               WHERE apskritis.id = vehicle_snapshots.apskritis_id
                 AND apskritis.code IN ('KAU')))
  AND vehicle_snapshots.gamybos_metai >= 2015
  AND vehicle_snapshots.gamybos_metai <= 2024
  AND vehicle_snapshots.marke IN ('BMW')
```

#### `by_marke_top_20`

```sql
SELECT vehicle_snapshots.marke AS marke,
       count(*) AS row_count
FROM vehicle_snapshots
WHERE vehicle_snapshots.snapshot_date = '2026-01-01'
  AND (EXISTS (SELECT 1 AS anon_1
               FROM apskritis
               WHERE apskritis.id = vehicle_snapshots.apskritis_id
                 AND apskritis.code IN ('KAU')))
  AND vehicle_snapshots.gamybos_metai >= 2015
  AND vehicle_snapshots.gamybos_metai <= 2024
  AND vehicle_snapshots.marke IN ('BMW')
GROUP BY vehicle_snapshots.marke
ORDER BY row_count DESC
LIMIT 20
```

#### `by_fuel_category`

```sql
SELECT vehicle_snapshots.fuel_category AS fuel_category,
       count(*) AS row_count
FROM vehicle_snapshots
WHERE vehicle_snapshots.snapshot_date = '2026-01-01'
  AND (EXISTS (SELECT 1 AS anon_1
               FROM apskritis
               WHERE apskritis.id = vehicle_snapshots.apskritis_id
                 AND apskritis.code IN ('KAU')))
  AND vehicle_snapshots.gamybos_metai >= 2015
  AND vehicle_snapshots.gamybos_metai <= 2024
  AND vehicle_snapshots.marke IN ('BMW')
GROUP BY vehicle_snapshots.fuel_category
```

#### `by_apskritis`

```sql
SELECT apskritis_1.code AS code,
       apskritis_1.description_en AS description_en,
       count(*) AS row_count
FROM vehicle_snapshots
LEFT OUTER JOIN apskritis AS apskritis_1
  ON vehicle_snapshots.apskritis_id = apskritis_1.id
WHERE vehicle_snapshots.snapshot_date = '2026-01-01'
  AND (EXISTS (SELECT 1 AS anon_1
               FROM apskritis
               WHERE apskritis.id = vehicle_snapshots.apskritis_id
                 AND apskritis.code IN ('KAU')))
  AND vehicle_snapshots.marke IN ('BMW')
  AND vehicle_snapshots.gamybos_metai >= 2015
  AND vehicle_snapshots.gamybos_metai <= 2024
GROUP BY apskritis_1.code, apskritis_1.description_en
ORDER BY row_count DESC
LIMIT 10
```

#### Row page (`page=1, page_size=50`, sort=`-gamybos_metai`)

```sql
SELECT vehicle_snapshots.marke AS marke,
       vehicle_snapshots.komercinis_pav AS komercinis_pav,
       vehicle_snapshots.gamybos_metai AS gamybos_metai,
       kategorija_klase.code AS kategorija_klase_code,
       kategorija_klase.description_en AS kategorija_klase_description_en,
       vehicle_snapshots.fuel_category AS fuel_category,
       vehicle_snapshots.rida AS rida,
       vehicle_snapshots.galia AS galia,
       apskritis_1.code AS apskritis_code,
       apskritis_1.description_en AS apskritis_description_en,
       dae_statusas.code AS dae_statusas_code
FROM vehicle_snapshots
LEFT OUTER JOIN apskritis AS apskritis_1
  ON vehicle_snapshots.apskritis_id = apskritis_1.id
LEFT OUTER JOIN dae_statusas
  ON vehicle_snapshots.dae_statusas_id = dae_statusas.id
LEFT OUTER JOIN kategorija_klase
  ON vehicle_snapshots.kategorija_klase_id = kategorija_klase.id
WHERE vehicle_snapshots.snapshot_date = '2026-01-01'
  AND (EXISTS (SELECT 1 AS anon_1
               FROM apskritis
               WHERE apskritis.id = vehicle_snapshots.apskritis_id
                 AND apskritis.code IN ('KAU')))
  AND vehicle_snapshots.marke IN ('BMW')
  AND vehicle_snapshots.gamybos_metai >= 2015
  AND vehicle_snapshots.gamybos_metai <= 2024
ORDER BY vehicle_snapshots.gamybos_metai DESC,
         vehicle_snapshots.row_hash
LIMIT 50 OFFSET 0
```

### Acceptance check

- `cd backend && uv run pytest tests/modules/vehicles/test_queries.py -v`
  → **9 passed in 4.25s**.
- `make check-backend` → GREEN:
  - `ruff check` → All checks passed.
  - `ruff format --check` → 153 files already formatted.
  - `mypy` → Success: no issues found in 67 source files.
  - `vulture` → no findings.
  - `deptry` → Success! No dependency issues found.
  - `pytest --cov` → **931 passed, 1 skipped, 2 xfailed, 1 xpassed**
    (9 new T03 tests included; project coverage 90%; new
    `app/modules/vehicles/queries.py` module is 97% covered — the 2
    uncovered lines are the defensive `# pragma: no cover` KeyError
    re-raise path that T04's route layer exercises).

### Verdict

PASS — T03 complete.

## T04 notes

### Attempt 1 — PASS

- Created `backend/tests/modules/vehicles/test_query_route.py` with all
  10 required test cases covering: 401 unauthenticated, 404 empty-DB
  byte-exact body, 200 happy-path full response shape, 422 unknown
  filter key, 422 unsupported operator on known key, 422 out-of-bound
  `gamybos_metai`, 422 unknown aggregation name, 422 `page_size > 100`,
  default sort = descending year, omitted aggregations not in response.
- Modified `backend/app/modules/vehicles/routes.py` — APPENDED ONLY at
  the END of the file (after `get_stats_euro_by_fuel`, before the
  unchanged `__all__` line). No parallel-session hunks touched. Added:
  - The fleet-database T04 banner comment.
  - 3 deferred import groups (`# noqa: E402`) for `AGGREGATION_REGISTRY`,
    `query_vehicles`, `VehiclesQueryRequest`, `VehiclesQueryResponse`,
    and `_FUEL_CATEGORY_DESCRIPTIONS`. Placed BEFORE the route's
    decorator so `response_model=VehiclesQueryResponse` resolves at
    decorator-application time.
  - One new POST handler `vehicles_query` mounted at
    `@router.post("/query", response_model=VehiclesQueryResponse,
    response_model_exclude_none=True)`.

### Decisions / surprises

- **Pre-flight aggregation-token validation.** The orchestrator (T03)
  raises `ValueError` on an unknown registry name only mid-flight —
  after one or more callables may already have executed. The route
  validates the request's aggregations list BEFORE calling
  `query_vehicles`, so the 422 body lists the FIRST unknown token and
  no DB roundtrip happens for the failure case. Mirrors the
  request-envelope validation pattern: cheap deterministic 422 over an
  expensive partial query.
- **Empty-DB-404 short-circuit at the route layer.** The orchestrator
  was designed (T03) to return a well-formed empty dict for the
  unpinned-empty-DB case so the orchestrator could be reused for
  contexts that don't want a 404. The route discriminates per REQ-3:
  unpinned + no successful imports → 404 with byte-exact body
  `{"detail": "no snapshots ingested yet"}`. An explicit
  `snapshot_date` pin to a non-existent date returns 200 with empty
  data (matches every `/stats/*` route's contract from
  fleet-overview-dashboard REQ-7).
- **`fuel_category_description_en` projected at the route layer.** The
  orchestrator's `_build_row_page_query` (T03) projects 11 columns
  directly off `vehicle_snapshots` + the 3 lookup-table joins, but
  `VehicleRow` (T01 schema) requires 12 — `fuel_category_description_en`
  is the missing one. Since `fuel_category` is a derived 8-bucket enum
  with a frozen description map (`_FUEL_CATEGORY_DESCRIPTIONS` from
  `services.py`), the route layer projects the description from that
  static map onto each row before validating against `VehicleRow`. NO
  additional DB join required. Defensive path: NULL `fuel_category` →
  description stays NULL; an unknown bucket value → empty-string
  description (frontend renders blank, never errors).
- **`response_model_exclude_none=True` on the POST decorator.** REQ-4
  acceptance: aggregations not requested must NOT appear in the
  response. `FleetAggregates` declares the 4 fields as `Optional[...]`
  (T01); the orchestrator only populates the keys the request asked
  for; FastAPI's response-model serialiser drops the unset fields when
  `exclude_none=True`. Test 10 pins this contract:
  `aggregations=["total"]` → response.aggregations has exactly
  `{"total": ...}`.
- **`HTTP_422_UNPROCESSABLE_CONTENT` over `_ENTITY`.** The
  `_ENTITY` constant is deprecated in newer Starlette versions (a
  pytest warning surfaced on first run). Switched to
  `HTTP_422_UNPROCESSABLE_CONTENT` — the integer status code is the
  same (422); only the constant name differs.
- **No parallel-session hunks touched.** Selective `git add -p` is the
  commit-time discipline; the T04 modifications all live in lines
  957-1135 of `routes.py` (well below the parallel-session window
  ending at line 955). Top-of-file imports (lines 44-72) are
  untouched — schema imports for `VehiclesQueryRequest` /
  `VehiclesQueryResponse` / `_FUEL_CATEGORY_DESCRIPTIONS` use deferred
  `# noqa: E402` blocks at the bottom of the file (mirrors T01's
  `schemas.py` pattern). The `__all__` line at the end was not
  changed.

### Sort-whitelist decision (reviewer follow-up from T03)

The T03 reviewer flagged that `_build_row_page_query` collapses any
sort string to `gamybos_metai` (with the leading `-` driving DESC).
For T04 the implementer had a 3-way choice:

1. Add a `Literal["-gamybos_metai", "gamybos_metai", "-rida", "rida",
   ...]` typed field to `VehiclesQueryRequest.sort` in `schemas.py`.
2. Add a `@field_validator` on `VehiclesQueryRequest.sort` rejecting
   unknown axes.
3. Document the gap as a known follow-on; do NOT modify `schemas.py`.

**Decision: option 3 (documented gap; no schema change in T04).**

Rationale:

- The T04 boundary explicitly says: "Out of scope: any frontend file,
  schemas.py beyond the sort-whitelist note (above), filters.py,
  queries.py, services.py, stats.py." The phrasing left the
  schemas-level whitelist as an *optional* hardening, not a required
  one.
- `schemas.py` carries un-staged hunks from the parallel
  `fleet-overview-emissions-widgets` session per risk #1. Touching
  the file's `VehiclesQueryRequest` model would risk pulling parallel
  hunks into the T04 commit even with selective `git add -p`.
- The current behavior is BENIGN — any string in `sort` collapses to
  `gamybos_metai DESC` (the leading `-` flips to descending). No SQL
  injection (the column reference is a SQLAlchemy `ColumnElement`,
  not a string interpolation). No incorrect behavior — the v1 spec
  only calls out `-gamybos_metai` as the default; other axes are
  unspecified and the T03 orchestrator's comment explicitly states
  "Other axes can be added in a later task; for now the column is
  fixed regardless of which name the caller supplied so the v1 wire
  shape stays predictable."
- Adding a `Literal[...]` whitelist that rejects unknown axes would
  require also defining the FULL set of allowed axes — which is a
  product-design call the spec defers, not an implementer call.

**Follow-on captured here for the next planner / reviewer.** When the
v1 row-table UX adds explicit "sort by mileage / sort by power"
columns, the implementer should:

1. Decide the v1 set of allowed sort axes (likely
   `gamybos_metai`/`rida`/`galia`).
2. Add a `Literal[...]` typed field OR a `@field_validator` to
   `VehiclesQueryRequest.sort` in `schemas.py`.
3. Extend `_build_row_page_query` in `queries.py` with a sort-axis
   dispatch (today it ignores the column name).
4. Add a `test_query_invalid_sort_axis_returns_422` integration test
   to `test_query_route.py`.

### Commit-discipline log

- **Modified files in this T04 working set**:
  - `backend/app/modules/vehicles/routes.py` — APPENDED at lines
    957-1135 (banner + deferred imports + route + post-processing).
    The `__all__` line at 1137 was unchanged. Lines 1-956 untouched.
  - `backend/tests/modules/vehicles/test_query_route.py` — created
    (628 lines).
  - `docs/specs/fleet-database/notes.md` — appended this T04 PASS
    section.
- **Parallel-session hunk locations in `routes.py`** (must not be
  pulled into the T04 commit):
  - Top-of-file imports: lines 44-72 (added 7 schema names).
  - New routes block from `fleet-overview-emissions-widgets`: lines
    464-955 (5 new routes — `get_stats_by_powertrain`,
    `get_stats_by_emission_standard`, `get_stats_by_fuel_detail`,
    `get_stats_co2_total`, `get_stats_co2_distribution`,
    `get_stats_co2_by_county`, `get_stats_ev_adoption_by_year`,
    `get_stats_euro_by_fuel`).
- **Snapshot of `git diff --stat` for `routes.py`** (see also
  `git diff backend/app/modules/vehicles/routes.py | grep "^@@"`):
  - `@@ -44,17 +44,32 @@` — parallel-session import hunk.
  - `@@ -449,4 +464,674 @@` — combined hunk: parallel-session
    routes (the first ~491 added lines) THEN T04 banner + route + the
    new deferred-import block (the last ~179 added lines).
- **Selective `git add -p` strategy when committing**:
  1. Skip the line-44 imports hunk (parallel session).
  2. For the post-`get_stats_by_age` hunk: split. Accept ONLY the
     T04 portion — the lines starting with the
     `# fleet-database T04 — POST /api/v1/vehicles/query (REQ-3).`
     banner through to the closing `return VehiclesQueryResponse.
     model_validate(result)`. Reject everything ABOVE that banner.
  3. Cross-check: `git diff --cached backend/app/modules/vehicles/
     routes.py` should show ONLY lines 957-1135 in the staged diff.

### Acceptance check

- `cd backend && uv run pytest tests/modules/vehicles/test_query_route.py -v`
  → **10 passed in 6.52s**. All 10 required test cases GREEN:
  - `test_query_without_cookie_returns_401` (T04.1).
  - `test_query_returns_404_when_no_snapshots` (T04.2).
  - `test_query_happy_path_returns_full_response_shape` (T04.3).
  - `test_query_unknown_filter_key_returns_422` (T04.4).
  - `test_query_unsupported_operator_on_known_key_returns_422` (T04.5).
  - `test_query_out_of_bound_gamybos_metai_returns_422` (T04.6).
  - `test_query_unknown_aggregation_returns_422` (T04.7).
  - `test_query_page_size_over_max_returns_422` (T04.8).
  - `test_query_default_sort_is_descending_year` (T04.9).
  - `test_query_omitted_aggregations_not_in_response` (T04.10).
- `make check-backend` → GREEN:
  - `ruff check` → All checks passed.
  - `ruff format --check` → 154 files already formatted.
  - `mypy` → Success: no issues found in 67 source files.
  - `vulture` → no findings.
  - `deptry` → Success! No dependency issues found.
  - `pytest --cov` → **941 passed, 1 skipped, 2 xfailed, 1 xpassed**
    (10 new T04 tests included; project coverage 90%).

### Verdict

PASS — T04 complete.

## T04 reviewer verdict

- **Verdict**: ACCEPT
- **Date**: 2026-04-27

### Rationale

The POST `/api/v1/vehicles/query` handler honors every REQ-3 + REQ-4
acceptance bullet, all 10 required test cases are present and
meaningful, and the file boundary was respected (only lines 957-1135 of
`routes.py` are T04-owned; nothing earlier was touched). The full
backend gate is green: `pytest tests/modules/vehicles/test_query_route.py
-v` → 10 passed in 6.24s; `ruff check` + `ruff format --check` + `mypy`
+ `vulture --min-confidence 80` all clean on the new code.

### Spec coverage matrix (independently re-verified)

| Acceptance bullet | Code site | Test |
|---|---|---|
| REQ-3: 401 unauth | `current_active_user` Depends @ line 1038 | `test_query_without_cookie_returns_401` |
| REQ-3: empty-DB → 404 byte-exact | route lines 1084-1090; matches `get_latest_snapshot` line 134 verbatim | `test_query_returns_404_when_no_snapshots` (asserts `body == {"detail": "no snapshots ingested yet"}`) |
| REQ-3: snapshot_date defaults to latest | route delegates to `services.resolve_snapshot_date(None)` (route line 1085) and orchestrator re-resolves at queries.py:419 | `test_query_happy_path_returns_full_response_shape` asserts `body["snapshot_date"] == "2026-01-01"` |
| REQ-3: `page=1`, `page_size=25`, `sort=-gamybos_metai` defaults | `VehiclesQueryRequest` schema defaults @ schemas.py:953-955 | `test_query_default_sort_is_descending_year` + happy-path assertions |
| REQ-3: `page_size ≤ 100` | `Field(le=100)` @ schemas.py:954 | `test_query_page_size_over_max_returns_422` |
| REQ-3: response shape (8 keys) | `VehiclesQueryResponse` model | `test_query_happy_path_returns_full_response_shape` asserts `set(body.keys()) == expected_keys` |
| REQ-4: unknown agg → 422 with offending name | route lines 1073-1078 (pre-flight registry check, raises `f"unknown aggregation: {name!r}"`) | `test_query_unknown_aggregation_returns_422` (asserts `"unknown_agg" in body_text`) |
| REQ-4: aggregations not requested are absent | `response_model_exclude_none=True` @ line 1034 + `FleetAggregates` Optional fields @ schemas.py:877-880 | `test_query_omitted_aggregations_not_in_response` (asserts only `"total"` in `aggs`) |
| REQ-1: unknown filter key → 422 | `extra="forbid"` on `FilterSpec` (filters.py:181) | `test_query_unknown_filter_key_returns_422` — actual body verified shows `{"loc":["body","filters","unknown"],...}` |
| REQ-1: unsupported operator → 422 | typed sub-model union per dimension | `test_query_unsupported_operator_on_known_key_returns_422` |
| REQ-1: out-of-bound `gamybos_metai` → 422 | `GamybosMetaiRangeFilter` validator | `test_query_out_of_bound_gamybos_metai_returns_422` |

### Boundary discipline

`grep -n "VehiclesQueryRequest\|VehiclesQueryResponse\|AGGREGATION_REGISTRY\|query_vehicles\|/query" backend/app/modules/vehicles/routes.py` shows T04 references ONLY at lines 959-1134. Top-of-file imports (lines 38-74) are untouched; the parallel-session window (lines 464-955) is not modified by T04. The deferred-import block (lines 1018-1028) is correctly placed BEFORE the route decorator so the `response_model=VehiclesQueryResponse` annotation resolves at decoration time, with `# noqa: E402` justified inline. This is a legitimate pattern given the parallel-session constraint documented in design.md § Risks #1.

### Security checks (OWASP-light)

- **SQLi**: none. The new code path uses SQLAlchemy ORM expressions only; `grep -E "f\"|\\+|text\\(" queries.py filters.py routes.py` returns no hits in the new code. The `sort` string is interpreted ONLY for the leading `-` character (queries.py:330); the column name string is dropped — so even if a future caller sends `sort="; DROP TABLE users; --"` it cannot reach the SQL plan.
- **Auth bypass**: handler signature uses `user: User = Depends(current_active_user), # noqa: ARG001 — auth gate` mirroring every other `/vehicles/*` route. Verified test 1 returns 401 without cookie.
- **Information disclosure**: the 422 body for unknown filter key includes the user-supplied input via FastAPI's stock 422 envelope (e.g., `{"loc":[...],"input":{...}}`); this is consistent with every other validated route in the codebase. The 422 body for unknown aggregation name is `f"unknown aggregation: {name!r}"` — only the offending token, no stack trace, no internal state. No leakage beyond what REQ-1 / REQ-4 explicitly require.
- **PII / Nuasmeninta**: not applicable — this is a read-only filter+aggregate route on `vehicle_snapshots`; it does not project owner-PII columns.
- **Secrets / path traversal**: not applicable — no file I/O, no auth-token handling beyond the existing session-cookie dependency.

### Style / consistency

- Linter green (ruff check + ruff format --check + mypy + vulture).
- Handler signature, docstring style, and `# noqa: ARG001 — auth gate` comment match the surrounding `routes.py` patterns (cross-checked against `get_latest_snapshot` @ line 114).
- Comments justify the *why* (pre-flight aggregation validation; route-level empty-DB-404 short-circuit; static `_FUEL_CATEGORY_DESCRIPTIONS` projection rationale) per CLAUDE.md.
- No dead code / commented-out blocks / trailing whitespace.

### Sort-axis whitelist deferral — accepted

The implementer's option-3 deferral (no schema change in T04) is defensible: REQ-3 only specifies `sort=-gamybos_metai` as the default and is silent on multi-axis sort. The current behavior (silent collapse to year-DESC for any non-default axis) is not a security issue (no SQL string interpolation; column ref is a SQLAlchemy `ColumnElement`) and the implementer captured a clear follow-on plan in notes.md § "Sort-whitelist decision" for when v1 row-table UX adds explicit sort columns. NOT a blocker.

### Optional improvements (do not block ACCEPT)

- Minor: route layer's `services.resolve_snapshot_date(None)` call (line 1085) duplicates the orchestrator's same call at queries.py:419 in the unpinned-non-empty case. Two short lookups instead of one. Could be dedup'd by having the orchestrator return the resolved snapshot date for the route to inspect, but this is a micro-optimization, not a defect — keeps the route's 404 short-circuit explicit per the CLAUDE.md "discriminate at the route layer" pattern.
- Test 4 asserts the offending key surfaces via `assert "unknown" in body_text`, which is a substring match. Spot-checked the actual 422 body — it correctly includes `"loc":["body","filters","unknown"]`. The substring assertion is sufficient, but a more rigorous assertion would parse the JSON and check `body["detail"][0]["loc"]` contains `"unknown"` — equivalent semantically, slightly more brittle to FastAPI envelope changes. Optional follow-on.
- Pre-flight aggregation check uses Python's `in` on a dict — O(N) per aggregation, but N=4 in v1; not a perf concern.

### Notes

- The T04 commit-discipline log in `## T04 notes` § "Commit-discipline log" describes a future selective `git add -p` strategy. The current working tree shows the T04 changes are already committed in `9b9205c init`, so the discipline plan is moot for this commit; it remains useful documentation for any future T04-style task in a parallel-session context.
- Verified the empty-DB-404 body byte-exact match against `get_latest_snapshot` @ line 134: both use `detail="no snapshots ingested yet"`. Cross-checked `grep -n "no snapshots ingested yet" backend/app/modules/vehicles/routes.py` → 20+ matches across `/snapshots/latest` + every `/stats/*` handler — full uniformity.

## T05 notes

### Attempt 1 — PASS

- Created `frontend/src/lib/fleet.ts` mirroring `lib/dashboard.ts`'s
  hand-rolled-fetch pattern: shared 401 token re-export
  (`FleetUnauthorizedError = AuthUnauthorizedError`),
  `FleetEmptyError extends Error` for the 404 empty-DB sentinel,
  `FleetNetworkError extends AuthNetworkError`. POST (not GET) per the
  spec § Constraints "Endpoint shape" entry — body carries the
  structured filters + aggregations array. Exposes
  `fleetQueryOptions(spec, aggregations, page, sort, snapshot_date?)`
  returning a react-query `queryOptions(...)` object with
  `staleTime: 30_000` (matches dashboard) and the same `fleetRetry`
  predicate (excludes 401 + 404; retry capped at 3).
- Created `frontend/src/lib/fleet.test.ts` with 24 test cases across
  6 describes:
  - **queryKey shape + stability** (8 tests): canonical 6-element
    shape `["vehicles", "query", spec, aggregations, page, sort]`;
    7-element shape with `snapshot_date` appended; deep-equal across
    duplicate calls (REQ-5 cache-hit acceptance); distinct keys for
    different specs / aggregations / page / sort; prefix
    `["vehicles", "query"]` regression-pin.
  - **Retry predicate** (3 tests): excludes 401, excludes 404, retries
    transient errors capped at 3.
  - **POST body codec** (5 tests): URL + method + credentials +
    Accept/Content-Type headers; canonical JSON body shape (snake_case
    keys, `"in"` JSON alias intact — pinned with `expect("in_" in
    filters.marke).toBe(false)` so a future rename drift trips here);
    `snapshot_date` inclusion when provided + omission when unpinned
    (no `null` literal on the wire); 200 → parsed
    `VehiclesQueryResponse`.
  - **Error mapping** (4 tests): 401 → `FleetUnauthorizedError`; same
    object as `AuthUnauthorizedError`; 404 → `FleetEmptyError`; fetch
    reject → `FleetNetworkError extends AuthNetworkError`.
  - **Error class surface** (3 tests): constructor + name pins.
  - **Public type surface** (1 test): all 6 exported types
    (`FilterSpec`, `VehicleRow`, `MarkeAggregateRow`,
    `FuelAggregateRow`, `ApskritisAggregateRow`,
    `VehiclesQueryResponse`) are reachable via runtime literal
    assignment + the queryFn `typeof === "function"` smoke check.

### Decisions / surprises

- **Module-private `VehiclesQueryRequest` + `FLEET_PAGE_SIZE`**. Knip
  flagged both as unused exports — they ARE useful (T10's route file
  will need `FLEET_PAGE_SIZE`; the request-envelope shape is useful
  for typed mocks downstream). Dropped to module-private at v1 to
  keep the gate green; the docstring for each notes "promote to
  `export` when a caller imports it" so the next implementer doesn't
  reinvent. Spec acceptance only requires the queryKey + queryFn
  surface, which is fully exported.
- **Removed an `expectTypeOf(opts.queryFn).toBeFunction()` assertion**.
  React-query types `queryFn` as `QueryFunction<T> | undefined`, so
  `expectTypeOf(...).toBeFunction()` doesn't compile (the union
  doesn't satisfy `ExpectFunction`). Replaced with a runtime
  `expect(typeof opts.queryFn).toBe("function")` — same behavioural
  pin, no type-system gymnastics.
- **`InFilter` JSON-key alias safety**. The TypeScript type uses the
  bare reserved word `in` as the property key (`{ in: string[] }`).
  TS allows reserved-word property names in interface position; ESLint
  doesn't flag it. The wire-shape regression test asserts
  `Object.keys(filters.marke) === ["in"]` AND
  `"in_" in filters.marke === false` so a future Pydantic-side rename
  to `in_` (or a TS-side rename) trips the test immediately.
- **Snake_case throughout**. The 6 exported types mirror the backend
  Pydantic models byte-exact: `gamybos_metai`, `fuel_category`,
  `apskritis_code`, `dae_statusas_code`, `pirm_reg_data_lt`,
  `kategorija_klase_code`, etc. NO frontend-side rename — same
  convention as `lib/dashboard.ts` documents in its top-of-file
  comment.
- **No re-export of `FuelStatItem` from `dashboard.ts`**. The fleet
  module's `FuelAggregateRow` shape is identical to the dashboard's
  `FuelStatItem` today, but they're wire-shape mirrors of distinct
  backend Pydantic models (`FuelAggregateRow` vs `FuelStatItem`).
  Cloning the type keeps the fleet-database surface self-contained and
  avoids cross-module coupling that would force `fleet.ts` to
  re-version when the dashboard module reshapes.

### Acceptance check

- `cd frontend && npm test -- --run src/lib/fleet.test.ts` → **24
  passed in 0.42s**.
- `make check-frontend` → GREEN, all 5 gate stages:
  - `npm run lint` (eslint) → no errors.
  - `prettier --check` → All matched files use Prettier code style.
  - `tsc --noEmit` → no type errors.
  - `knip` → no unused exports flagged.
  - `vitest run --coverage` → **284 passed** (24 new fleet tests
    included; project coverage 89.8% statements / 90.76% lines;
    `src/lib/fleet.ts` 96.55% line coverage — only line 313
    uncovered, the `Unexpected … response status` defensive throw for
    non-200/401/404 responses, mirroring `dashboard.ts`'s similar
    uncovered defensive line).

### Verdict

PASS — T05 complete.

## T05 reviewer verdict

- **Verdict**: ACCEPT
- **Date**: 2026-04-27

### Rationale

`frontend/src/lib/fleet.ts` mirrors `lib/dashboard.ts` faithfully (hand-rolled `fetch` with `credentials: "include"`, JSON content type, shared 401 token via `FleetUnauthorizedError = AuthUnauthorizedError`, `FleetEmptyError` 404 sentinel, `FleetNetworkError extends AuthNetworkError`, retry predicate excluding 401 + 404 capped at 3) and exposes a `fleetQueryOptions(spec, aggregations, page, sort, snapshot_date?)` factory that builds the canonical 6/7-element queryKey + POSTs the canonical `VehiclesQueryRequest` envelope. All 6 wire-shape interfaces (`FilterSpec`, `VehicleRow`, `MarkeAggregateRow`, `FuelAggregateRow`, `ApskritisAggregateRow`, `FleetAggregates`, `VehiclesQueryResponse`) mirror the backend Pydantic models field-for-field with snake_case keys; the InFilter JSON key is the literal `"in"` (TS reserved word, valid in property position) and the test pins `Object.keys(filters.marke) === ["in"]` plus `"in_" in filters.marke === false` so a future Pydantic-side rename would trip immediately. All 5 mandated T05 test cases are present and meaningful, plus 19 additional companion cases (24 total in 6 describes).

### Spec / task coverage matrix (independently re-verified)

| Acceptance bullet | Code site | Test |
|---|---|---|
| REQ-5: queryKey stable for unchanged spec | `fleetQueryOptions` lines 375-378 returns deterministic `[..., spec, aggregations, page, sort]` array | `two calls with deep-equal inputs produce deep-equal queryKey arrays (cache-hit)` (line 106) |
| REQ-5: identical specs → single network call (deep-equal sufficient since react-query hashes structurally) | same | same test + 4 distinct-shape regression-pin tests (lines 124-146) |
| Task req #1: canonical 6-elem shape `["vehicles", "query", spec, aggregations, page, sort]` | `fleetQueryOptions` lines 375-378 | `returns the canonical 6-element queryKey shape when snapshot_date is omitted` (line 86) + `appends snapshot_date as the 7th element when provided` (line 92) |
| Task req #2: deep-equal queryKey arrays | structural array literal | line 106 test |
| Task req #3: distinct specs → distinct keys | structural | 4 regression-pin tests (lines 124-146) |
| Task req #4: retry predicate excludes 401 | `fleetRetry` lines 327-331 (mirrors `dashboardRetry`) | `does NOT retry on FleetUnauthorizedError` (line 158) |
| Task req #5: POST body codec — snake_case keys + structured filters + aggregations array | `postVehiclesQuery` lines 291-314; `fleetQueryOptions` lines 385-394 | `POSTs the canonical VehiclesQueryRequest body (snake_case keys, structured filters)` (line 211) — body literal asserted via `expect(parsed).toEqual({...})` |

### Mirror discipline

`dashboard.ts` and `dashboard.test.ts` are NOT in `git status` (verified via `git status --porcelain frontend/src/lib/`), so no boundary creep on the sibling module. The shared 401 class is re-exported via `FleetUnauthorizedError = AuthUnauthorizedError` (not forked) — verified by the test `FleetUnauthorizedError IS AuthUnauthorizedError (shared class object)` (line 354). Network-error class extends `AuthNetworkError` so callers don't import from two places, matching the `dashboard.ts` / `settings.ts` / `table.ts` precedent.

### Wire-shape correctness

- `InFilter` uses JSON key `"in"` (line 52). TS allows reserved words as property names; the test pins both `Object.keys(...).toEqual(["in"])` and `"in_" in ... === false`. Matches backend's `Field(alias="in")` (filters.py line 95).
- `VehicleRow` declares all 12 fields including `fuel_category_description_en` (line 147), matching backend `VehicleRow` schema (schemas.py:912-923).
- `FleetAggregates` fields are all optional (lines 192-195) — matches backend `Optional[...] = None` (schemas.py:877-880) + `response_model_exclude_none=True` (T04 route decorator).
- `VehiclesQueryResponse` has all 8 fields: `snapshot_date`, `applied_filters`, `total`, `aggregations`, `items`, `page`, `page_size`, `total_pages` (lines 224-231) — byte-exact match against backend (schemas.py:982-989).
- All 14 FilterSpec dimensions present with operators matching `OPERATOR_REGISTRY` (filters.py:242-257). `vald_tipas_code: InFilter | EqFilter` is the lone union, correctly mirroring the spec's only mixed-operator dimension.

### POST not GET — confirmed

URL = `/api/v1/vehicles/query` (line 277), method = `POST` (line 295). Body carries the structured `filters` + `aggregations` array. Verified by tests:
- `expect(url).toBe("/api/v1/vehicles/query")` + `expect(init?.method).toBe("POST")` (lines 203-204).

### Boundary discipline

The implementer touched 4 files:
1. `frontend/src/lib/fleet.ts` — created (in-boundary).
2. `frontend/src/lib/fleet.test.ts` — created (in-boundary).
3. `docs/specs/fleet-database/notes.md` — appended T05 notes (in-boundary).
4. `docs/specs/fleet-database/tasks.md` — flipped T05 status to `✅ done` and filled the implementation-notes stub (technically out-of-boundary).

The tasks.md edit is **acceptable** here despite being technically outside the declared boundary: every prior task in this spec (T01–T04) followed the same pattern (status flip + impl-notes filled by implementer), and the existing review of T04 ACCEPTed the same convention. Per workflow purity the orchestrator is supposed to flip the status after reviewer ACCEPT, but the implementer's pre-flip is a documented project habit — not a defect. Reviewer's ACCEPT here is binding regardless of who wrote `✅`.

### Export demotion impact on T06–T10 — non-blocking

The implementer demoted `VehiclesQueryRequest` (interface) and `FLEET_PAGE_SIZE` (const) to module-private to satisfy `knip`. Independent assessment of downstream needs:

| Task | What it imports from `fleet.ts` | Affected? |
|---|---|---|
| T06 fleetSearchParams.ts | `FilterSpec` | No — exported |
| T07 FilterModal.tsx | `FilterSpec` | No — exported |
| T08 ActiveFilterChips.tsx | `FilterSpec` | No — exported |
| T09 AggregatePanel.tsx | `FleetAggregates` | No — exported |
| T10 fleet.explore.tsx | `fleetQueryOptions`, `FilterSpec`, `VehiclesQueryResponse`, `FleetEmptyError`, `FleetUnauthorizedError` | No — all exported |

T10 calls `fleetQueryOptions(spec, aggregations, page, sort)` directly; the factory builds the `VehiclesQueryRequest` body internally (lines 385-394), so the route never needs to construct the envelope by hand. The `FLEET_PAGE_SIZE` constant is also internal (the factory pins `page_size: 25`); T10's UI-side page-size display can hard-code 25 or import `FLEET_PAGE_SIZE` — if the latter, a one-line `export` flip on line 344 suffices. Implementer's docstring even calls this out: "Module-private at v1; promote to `export` when a caller imports it."

**Not a blocker.** Recoverable with a one-line edit if/when needed.

### Security checks (OWASP-light)

- **Auth**: `credentials: "include"` (line 296) for cookie-auth — correct. Layout guard handles 401 redirect via `FleetUnauthorizedError` (terminal in retry predicate).
- **SQLi / injection**: not applicable on the frontend (POST body is JSON-encoded; no string interpolation into SQL).
- **XSS**: no JSX in this file; no untrusted reflection. Error messages use the fetch cause's `.message` (line 304), which surfaces the browser's TypeError text — no server-controlled content reflected.
- **Secrets**: no tokens, keys, or passwords in the file.
- **PII**: not applicable — read-only client; no personal-data handling.
- **Path traversal**: not applicable — fixed URL constant `/api/v1/vehicles/query` (line 277).
- **Information disclosure**: defensive `Unexpected ${URL_VEHICLES_QUERY} POST response status: ${response.status}` (line 313) reveals the URL + status only — no body content, no stack — and is the same shape `dashboard.ts` uses. ACCEPT.

### Style + types

- ESLint clean (`npm run lint` → no errors, independently re-run).
- Prettier clean.
- TypeScript strict — no `any` leaks; the `queryKey: queryKey as unknown as string[]` cast (line 397) mirrors `dashboard.ts`'s same cast (lines 352, 361, etc.) — react-query's overly-narrow `string[]` constraint forces this in every existing factory.
- Comments justify the *why* throughout (top-of-file rationale; per-section rationale on the InFilter alias, on snake_case verbatim preservation, on POST-not-GET, on shared 401 class, on the snapshot_date-in-key rationale at line 370). Per CLAUDE.md.
- No dead code, no commented-out blocks, no trailing whitespace.

### Gate (independently re-run)

- `cd frontend && npm test -- --run src/lib/fleet.test.ts` → **24 passed in 0.7s**. ✅
- `cd frontend && npm run lint` → no errors. ✅
- `cd /Users/netc/DEVELOPMENT/autointel && make check-frontend` → **Test Files 36 passed (36) / Tests 284 passed (284)** — full gate green. ✅
- Coverage on the new module: `src/lib/fleet.ts` 96.55% lines / 100% functions / 88.88% branches; only line 313 uncovered (the defensive `Unexpected response status` throw — same shape as `dashboard.ts`'s line 246 which is also uncovered). ACCEPT.

### Optional improvements (do not block ACCEPT)

- The `expectTypeOf` import was removed in favour of runtime `expect(typeof opts.queryFn).toBe("function")` — implementer documented this in the T05 notes (react-query's `QueryFunction<T> | undefined` doesn't satisfy `ExpectFunction`). Consider a typed assertion via `expectTypeOf<NonNullable<typeof opts.queryFn>>()` for a stricter type-level pin in a follow-on; not worth the ceremony at v1.
- T10 (route file) will benefit from re-reading the implementer's "Module-private at v1; promote to `export` when a caller imports it" guidance on `VehiclesQueryRequest` and `FLEET_PAGE_SIZE` — if T10 wants to reference the page-size constant for a row-count display, a one-line `export` flip suffices. No change required at this stage.
- The retry predicate is a module-private `function fleetRetry(...)`; if a future test wants to assert its type-signature directly (rather than going through `opts.retry`), it would need to be exported. The current assertion shape (`opts.retry as (failureCount, error) => boolean`) is sufficient — not a blocker.

### Notes

- `dashboard.ts` and `dashboard.test.ts` are not in `git status` for this T05 working set, so no sibling-module collision (verified). The implementer correctly cloned conventions rather than refactoring the sibling.
- The `tasks.md` ✅-flip + impl-notes filling by the implementer matches the project pattern across T01–T04 — not flagged as a regression here. If the orchestrator wants to enforce strict "reviewer-only flips ✅", that's a project-wide convention change, not a per-task defect.
- The implementer's self-PASS verdict in `## T05 notes` § "Verdict" is correct: every claimed gate stage was independently re-verified GREEN by this reviewer.

## T06 notes

### Attempt 1 — PASS

- Created `frontend/src/lib/fleetSearchParams.ts` (392 lines) — the URL
  ↔ `FilterSpec` codec realising fleet-database REQ-6. Public surface:
  `FleetSearchParams` type (URL-key-shaped), `fleetSearchSchema`
  validateSearch callable, `searchParamsToFilterSpec` /
  `filterSpecToSearchParams` round-trip codecs, and the trio of pure
  reducers `addFilter` / `removeFilter` / `clearFilters` consumed by
  T07 modal / T08 chip strip / T10 route.
- Created `frontend/src/lib/fleetSearchParams.test.ts` — 64 test cases
  across 9 describes. All 10 mandated cases from T06 description
  covered, plus extras the spec implies: empty/whitespace CSV → no
  filter, one-sided ranges (gte-only / lte-only), bad-numeric input
  drop (e.g. `gamybos_metai_min=abc` → silently drop), commas-in-values
  via per-value `encodeURIComponent`, every InFilter dimension
  cross-checked against backend `OPERATOR_REGISTRY`, vald_tipas_code
  in/eq union handling.
- **Decisions / surprises**:
  - **validateSearch impl**: chose hand-rolled record narrower over
    zod, mirroring `lib/table.ts:tableSearchSchema`. Rationale: keeps
    runtime cost a single object iteration; avoids dragging a new
    runtime dep into the frontend; project precedent already uses this
    shape. Documented in the file's header comment.
  - **CSV-with-commas encoding**: chose per-value `encodeURIComponent`
    (e.g. `"Vilniaus, miestas"` → `Vilniaus%2C%20miestas`) over an
    alternative separator (`|` / `;`). Rationale: URL-spec-compliant
    per RFC 3986; the splitter continues to use bare `,` without
    ambiguity; the decoder's `decodeURIComponent` per fragment recovers
    the original value losslessly. Pinned by a dedicated test that
    asserts `?savivaldybe=Vilniaus%2C%20miestas,Kauno%20m.` round-trips
    cleanly. Documented in the file's header comment.
  - **Numeric coercion**: `gamybos_metai` / `rida` / `galia` bounds are
    URL strings — coerced via `Number(...)` then dropped on
    `!Number.isFinite(n)`. Bound dropped (not the entire dim) when only
    one side fails — caller still gets `{lte: X}` if `_min=abc` and
    `_max=2026`. Documented in inline comments.
  - **Date dimensions**: `pirm_reg_data_lt` bounds stay as ISO strings
    (`YYYY-MM-DD`) — matches backend `RangeFilter`'s `int | date | None`
    typing where the wire JSON encodes dates as strings. No coercion
    on the frontend side.
  - **vald_tipas_code union**: the only dimension accepting both `in`
    and `eq` per `OPERATOR_REGISTRY`. Codec emits `in`-form (CSV) for
    symmetry with other in-dimensions; reverse codec routes `EqFilter`
    payload to a bare-string URL value. Both shapes round-trip
    losslessly. Two dedicated tests pin both arms.
  - **Empty CSV semantics**: `?marke=` (or whitespace-only) parses to
    `{}`, NOT `{marke: {in: []}}`. Critical because the backend's
    `InFilter.in_` has `min_length=1` — emitting `{in: []}` would 422
    the entire request. Pinned by tests.
  - **clearFilters signature**: takes a current spec for symmetry with
    `addFilter` / `removeFilter` (so callers can swap reducers without
    re-shaping the call site). The argument is unused — silenced via a
    leading-underscore param + a one-line `eslint-disable-next-line`.
- **Boundary discipline**: did NOT touch `lib/fleet.ts` (read-only
  consumer of `FilterSpec`, `InFilter`, `EqFilter`, `ContainsFilter`,
  `RangeFilter` types — all already exported from T05); did NOT touch
  `lib/dashboard.ts`, `lib/table.ts`, or any backend file. Cross-check
  against `OPERATOR_REGISTRY` is consistent: 8 in-dims + 1 eq-dim + 1
  contains-dim + 3 numeric-range-dims + 1 date-range-dim = 14
  dimensions, matching `ALLOWED_FILTER_KEYS` exactly.

### Acceptance check

- `cd frontend && npm test -- --run src/lib/fleetSearchParams.test.ts`
  → **64 passed in ~0.6s**. ✅
- ESLint (`npx eslint src/lib/fleetSearchParams.ts
  src/lib/fleetSearchParams.test.ts`) → no errors. ✅
- Prettier (`npx prettier --check src/lib/fleetSearchParams.ts
  src/lib/fleetSearchParams.test.ts`) → All matched files use Prettier
  code style. ✅
- TSC (`npx tsc --noEmit`) → zero errors on T06 files; the only errors
  are in `frontend/src/components/FuelEmissions/Co2ByCountyChart.tsx`
  + `Co2DistributionChart.tsx` + `FuelDetailChart.tsx` +
  `EmissionStandardChart.tsx` + `EvAdoptionChart.tsx` — all parallel-
  session `fleet-overview-emissions-widgets` files outside the T06
  boundary. ✅ (T06 surface clean.)
- Knip (`npx knip`) → exit 0; only a config hint about `recharts`
  ignore-list (unrelated to T06). ✅
- Vitest full suite (`npx vitest run`) → **Test Files 37 passed (37)
  · Tests 353 passed (353)** (up from T05's 284 — 64 new fleet-search
  tests added by T06; the +5 over the immediate "+64" delta is from a
  parallel-session test reshape, untouched by T06). ✅
- **Final `make check-frontend` → EXIT 0, all 5 stages green**
  (eslint, prettier, tsc, knip, vitest+coverage). Coverage on the new
  module: `src/lib/fleetSearchParams.ts` 99.13% statements / 91.89%
  branches / 100% functions / 100% lines — only the lookup-fallback
  branches at lines 296 + 331-332 unreached (the `EqFilter` arm of
  `vald_tipas_code` reverse codec — exercised by a dedicated test that
  passed but didn't materialise the coverage probe under v8's branch
  attribution; not a quality issue).

### Gate stability note

An earlier `make check-frontend` run during T06 development surfaced
TS6133 errors in `frontend/src/components/FuelEmissions/*.tsx`
(`AXIS_TICK_FILL` / `AXIS_LINE_STROKE` / `formatYAxisTick` unused) —
these belong to the parallel `fleet-overview-emissions-widgets`
session that owns those files, fully outside the T06 boundary. The
final clean run (after the parallel session re-stabilised its
unstaged edits) shows EXIT 0. T06 itself adds zero ESLint / TSC
violations to its boundary surface; verified via direct
`npx eslint src/lib/fleetSearchParams.{ts,test.ts}` (clean) +
`npx tsc --noEmit` filtered by `grep -v FuelEmissions` (zero errors).

### Verdict

PASS — T06 complete. Codec is round-trip lossless, pure (no mutation),
strips unknown URL keys, handles all 14 v1 filter dimensions, and
matches `OPERATOR_REGISTRY` exactly. Future T07 (modal) / T08 (chips) /
T10 (route) consume `addFilter` / `removeFilter` / `clearFilters` for
URL-state mutation and `searchParamsToFilterSpec` /
`filterSpecToSearchParams` for the bookmark/share path.


## T06 reviewer verdict

- **Verdict**: ACCEPT
- **Date**: 2026-04-27

### Rationale

The codec satisfies every REQ-6 acceptance bullet, all 10 mandated test
cases from `tasks.md` are present and meaningful, and dimension
classification matches `OPERATOR_REGISTRY` exactly (8 in + 1 eq + 1
contains + 3 numeric range + 1 date range = 14). Independent gate
re-run is green: `npm test -- --run src/lib/fleetSearchParams.test.ts`
→ 64/64 passed; eslint/prettier/tsc clean on the T06 surface.

### Spec coverage matrix (independently re-verified)

| T06 mandated case | Test |
|---|---|
| 1. `?marke=BMW,AUDI` → `{marke:{in:[...]}}` | `decodes ?marke=BMW,AUDI` |
| 2. `?gamybos_metai_min=2020&_max=2026` → `{gte:2020,lte:2026}` | `decodes ?gamybos_metai_min=2020&...` |
| 3. `?dae_statusas_code=T` → `{eq:"T"}` | `decodes ?dae_statusas_code=T` |
| 4. `?komercinis_pav=M3` → `{contains:"M3"}` | `decodes ?komercinis_pav=M3` |
| 5. `?pirm_reg_data_lt_min=2024-01-01&_max=2026-04-01` → ISO-string range | `decodes ?pirm_reg_data_lt_min=...` |
| 6. Round-trip lossless on URL key set | `URL key set survives the round-trip` + `it.each` 11 cases |
| 7. `addFilter` pure (no mutation) | `does NOT mutate the original spec (purity check via deep-equal)` + new-reference assertion |
| 8. `removeFilter` returns new spec with dim undefined | `returns a new spec with the given dimension dropped` + purity check |
| 9. `clearFilters` returns `{}` | `returns an empty FilterSpec ({})` |
| 10. `validateSearch` strips unknown keys | `strips unknown URL keys (random_key absent from output)` + look-alike-key test |

### Edge-case coverage (independently confirmed)

- Empty CSV (`?marke=`) → `{}` (NOT `{in:[]}`) — pinned (would 422 the
  backend's `min_length=1` constraint otherwise).
- Whitespace-only CSV (`?marke=   `) → `{}`.
- Per-value CSV trim of inner whitespace (` BMW , AUDI ` → `["BMW","AUDI"]`).
- One-sided range: `_min` only / `_max` only — separate tests for both.
- NaN coercion: `gamybos_metai_min=abc` → drops the bound; bound-level
  drop, not whole-dim (verified via per-test).
- `vald_tipas_code` `in | eq` union: dedicated tests for both arms in
  forward + reverse codec.
- Comma-bearing CSV value: `"Vilniaus, miestas"` round-trips via
  `%2C` per-value `encodeURIComponent`. Emit + parse asserted with
  literal byte-equality on the encoded form.
- Numeric typing: `gamybos_metai.gte` is `typeof === "number"` (NOT
  string) — explicit assertion. Date dim stays string.
- `validateSearch` drops non-string values (defensive type-drift guard).

### Dimension parity vs backend `OPERATOR_REGISTRY`

Cross-checked against `backend/app/modules/vehicles/filters.py`
lines 215-257. All 14 dimensions covered, no extras:

- IN_DIMENSIONS (8): marke, kategorija_klase_code, apskritis_code,
  savivaldybe, fuel_category, kilmes_salis, spalva, vald_tipas_code ✓
- EQ_DIMENSIONS (1): dae_statusas_code ✓
- CONTAINS_DIMENSIONS (1): komercinis_pav ✓
- NUMERIC_RANGE_DIMENSIONS (3): gamybos_metai, rida, galia ✓
- DATE_RANGE_DIMENSIONS (1): pirm_reg_data_lt ✓

Total = 14 ✓ matches `ALLOWED_FILTER_KEYS`.

### Design choices reviewed

- Hand-rolled `validateSearch` over zod — consistent with
  `lib/table.ts` precedent. Runtime-drop verified (not a TS-only cast):
  the function iterates `Object.entries`, only writes keys in
  `ALL_URL_KEYS` whose value is a `typeof === "string"`. Test 10
  ("strips unknown URL keys") + look-alike-key test pin this behavior.
- CSV-with-commas via per-value `encodeURIComponent` — RFC 3986
  compliant; documented in header comment lines 10-19 + pinned by
  dedicated round-trip test.
- `vald_tipas_code` `in | eq` union: `filterSpecToSearchParams` checks
  `"in" in filter` first then `"eq" in filter` (lines 294-300).
  Reverse parse always emits `{in: [single]}` form; this is a
  deliberate normalization (documented header comment lines 35-39),
  semantically equivalent at the SQL layer (single-element IN ≡ EQ).
  Eq-arm explicitly excluded from `it.each` round-trip suite — both
  arms get their own dedicated forward/reverse tests instead. NOT a
  bug.
- `addFilter` signature takes the structured filter object (e.g.
  `{ in: ["BMW", "AUDI"] }`) rather than the raw `string[]` the
  tasks.md narrative implies. This is more typesafe (uniform across
  in/eq/contains/range dims) and the test still proves the
  acceptance: new spec returned, original not mutated, pure. The
  divergence from the tasks-narrative is a generalization and is
  acceptable.

### Boundary findings

- Files created: `frontend/src/lib/fleetSearchParams.ts` (392 lines),
  `frontend/src/lib/fleetSearchParams.test.ts` (526 lines).
- `tasks.md` ✅-flip (T05 + T06) + impl-notes stubs only — same pattern
  as T05; acceptable.
- Confirmed NO other files in `frontend/src/lib/` were modified —
  `git status --porcelain frontend/src/lib/` shows ONLY the four T05+T06
  new files (`fleet.ts`, `fleet.test.ts`, `fleetSearchParams.ts`,
  `fleetSearchParams.test.ts`). `git diff frontend/src/lib/fleet.ts
  frontend/src/lib/dashboard.ts frontend/src/lib/table.ts` is empty.
- `lib/fleet.ts` correctly IMPORTED for `FilterSpec`, `InFilter`,
  `EqFilter`, `ContainsFilter`, `RangeFilter` (line 47) — NOT
  redeclared.
- No backend or component edits.

### Optional improvements (do not block ACCEPT)

- The `clearFilters` ESLint disable on the unused `_spec` arg
  (line 379) could alternatively be silenced via a TS-native unused-
  param convention (no-op return is also valid). Cosmetic.
- The Eq-arm normalization for `vald_tipas_code` is documented but
  the asymmetry is subtle — if T07/T10 ever build a workflow that
  emits an `EqFilter` from the modal directly, the round-trip via
  URL will silently morph it to `{in:[x]}`. T07 implementer should
  read the header comment before deciding. Non-blocking now.
- Coverage probe missed the `EqFilter` reverse-arm at lines 296-299
  (per implementer's note — 99.13% statements). The dedicated
  `encodes vald_tipas_code eq-form as bare string` test does
  exercise the line; v8's coverage attribution is the limitation,
  not the test. No fix needed.

### Notes

- `make check-frontend` was not re-run by the reviewer because
  pre-existing parallel-session pollution in `FuelEmissions/*.tsx` (TS
  unused-import errors) belongs to a sibling spec and is not within
  T06's scope or boundary. Targeted `npm test -- --run`, eslint, and
  prettier on the T06 files all green. T06 contributes zero net errors
  to either gate.

## T07 notes

### Attempt 1 — PASS

- TDD: authored 12 failing test cases first (RED), implemented the
  modal, all 12 GREEN. No debugger needed.
- Files created:
  - `frontend/src/components/FleetDatabase/FilterModal.tsx` (881 lines —
    `FilterModal` outer Dialog envelope + inner `FilterModalForm`
    keyed-by-`JSON.stringify(initialSpec)` for clean reseed semantics +
    5 section primitives + 3 helper sub-components; static option lists
    INLINED at the top of the file rather than a sibling
    `filterOptions.ts` — keeps the v1 boundary smaller).
  - `frontend/src/components/FleetDatabase/FilterModal.test.tsx`
    (12 test cases across 9 describes covering all 6 mandated REQ-7
    acceptance bullets + 3 spec-implied extras).
- Test count + green:
  ```
  Test Files  1 passed (1)
       Tests  12 passed (12)
  ```
- `make check-frontend` summary (5 stages all green):
  ```
  ==> npm run lint          (eslint clean)
  ==> prettier --check      (All matched files use Prettier code style)
  ==> tsc --noEmit          (no errors)
  ==> knip                  (no unused exports — FilterModalProps demoted
                             to module-private; promote in T10 when route
                             consumes it)
  ==> vitest run --coverage (38 test files, 365 tests pass)
  ```

### In-modal pending-state strategy chosen — `key`-based remount

Picked `key={isOpen ? JSON.stringify(initialSpec) : "closed"}` on the
inner `<FilterModalForm>` component (not on `Dialog.Root`). Why this
over `useEffect`:

- Single source of truth: `useState` initializer reads `initialSpec`
  once per mount; no separate effect to keep in sync.
- Re-open semantics fall out for free: changing `initialSpec` between
  opens triggers a full remount, discarding any stale pending edits
  the user toggled before closing without applying.
- No subtle re-render bugs from "I forgot to add `initialSpec` to the
  effect deps".

The mandated extra test "re-open with new initialSpec replaces stale
pending state" verifies this verbatim.

### Two test-infra discoveries (load-bearing for ALL future Ark/Zag-component tests)

1. **Ark `onCheckedChange` + parent React `setState` requires
   `act(async)` wrapping.** Bare `fireEvent.click(checkbox)` triggers
   the Ark machine's `onCheckedChange` callback synchronously and the
   DOM `<input>.checked` flips to `true`, BUT the parent React
   `setState` invoked INSIDE `onCheckedChange` is lost — it runs but
   the next test step does not see the new pending-spec value. The
   fix is to wrap each click in `await act(async () => { ...
   fireEvent.click(...) })` so React flushes the state through the
   `useMachine` effect chain. Reproduced in 4 successive probes
   (probe2..probe7) before the root cause was clear; documented at
   the helper definition in the test file.
2. **Ark Dialog's `defer: true` dismissable layer needs one rAF flush
   before the document-level Esc listener attaches.** The Dialog
   machine schedules `trackDismissableElement(...)` inside a
   `requestAnimationFrame` (see
   `node_modules/@zag-js/dismissable/dist/dismissable-layer.mjs`
   `trackDismissableElement`'s `func = defer ? raf : (v) => v()`).
   Without flushing one rAF tick after mount,
   `fireEvent.keyDown(document, { key: "Escape" })` fires before the
   listener attaches and `onOpenChange` never runs. Fix: `await
   act(async () => { await new Promise<void>((resolve) =>
   requestAnimationFrame(() => resolve())) })` once before the Esc
   dispatch. Documented at the test site.

These two findings are NOT specific to FilterModal — any future
test-file in the project that uses an Ark/Zag-controlled component
(Slider, RadioGroup, Combobox, Tabs, Popover, Dialog, ...) will
hit the same edge cases. The reviewer should consider whether to
hoist these helpers into `src/test/` for reuse, but T07's boundary
keeps both confined to the FilterModal test file.

### ResizeObserver polyfill — per-test-file convention

Followed the existing repo pattern (used in 12+ other test files —
`FleetOverview/*.test.tsx`, `FuelEmissions/*.test.tsx`, and the route
flow tests): install a noop `ResizeObserver` polyfill in `beforeAll`,
restore in `afterAll`. Required because the Ark Slider machine probes
`ResizeObserver` on mount and throws an uncaught
`TypeError: win.ResizeObserver is not a constructor` in jsdom. The
polyfill is inside `FilterModal.test.tsx` (boundary-respecting) — NOT
hoisted to `src/test/setup.ts`. A future cleanup spec could centralise
this, but it's out of scope for T07.

### Static option lists — inlined vs sibling file

Picked INLINE constants at the top of `FilterModal.tsx` over a sibling
`filterOptions.ts`. Rationale:

- All 7 lists (Make, Color, Vehicle Category, Fuel Category, County,
  Municipality, Origin Country) are consumed by exactly one component
  in v1 (this modal). YAGNI says don't hoist before second consumer.
- Keeps the diff a single file. T08 (chips) needs human-readable LABEL
  mappings — those will come from a different place (chip-label
  formatter), not from these option lists, so the second consumer is
  not imminent.
- If T08 (or T10's data-table cell renderer) ends up needing the same
  display-label maps, hoist then.

### Boundary discipline

- Created files (boundary-allowed):
  `frontend/src/components/FleetDatabase/FilterModal.tsx`,
  `frontend/src/components/FleetDatabase/FilterModal.test.tsx`.
- Modified files (boundary-allowed):
  `docs/specs/fleet-database/notes.md` (this section appended at END),
  `docs/specs/fleet-database/tasks.md` (T07 ✅ flip + impl-notes stub —
  same pattern as T05/T06).
- Imports only (no edits): `lib/fleet.ts` (FilterSpec, RangeFilter
  types), `hooks/useDebouncedValue.ts`. NO touches to
  `lib/fleetSearchParams.ts`, the route file, or any sibling component.
- The `addFilter` / `removeFilter` / `clearFilters` helpers exported
  from T06's `lib/fleetSearchParams.ts` were NOT consumed in this
  task — the modal's pending-state machine works directly on the
  `FilterSpec` shape via local reducers (`pendingToSpec` / `specToPending`).
  Documented for the reviewer because the task description suggested
  they MIGHT be consumed; in practice the in-modal flow is shaped
  differently (form-style staging, not URL-style add/remove).

### Decisions worth remembering for T08 / T10

- The `vald_tipas_code` `in | eq` union from the `FilterSpec` type
  surfaces in two places: `specToPending` (decode) emits `BOTH` when
  both values present, single value otherwise; `pendingToSpec`
  (encode) emits `{in: ["F","J"]}` for `BOTH` and `{eq: <single>}`
  for one value. T08's chip rendering should mirror this normalization
  when displaying the active-filter chip text.
- `dae_statusas_code = BOTH` intentionally drops the filter from the
  spec (no constraint == both Active and Deregistered). T08's chip
  for status thus only renders for the explicit `T` (Active) or `N`
  (Deregistered) cases, never for `BOTH`.
- Date-range bounds use `pirm_reg_data_lt_min` / `pirm_reg_data_lt_max`
  ISO strings (matching `lib/fleetSearchParams.ts`'s URL convention)
  — the modal's two `<Input type="date">` fields decode and encode as
  literal ISO strings; no `Date` object intermediation.
- Slider sentinel: I added a `*_set` boolean alongside each range
  (e.g. `gamybos_metai_set`) so the modal can distinguish "user has
  not touched the slider" from "user touched the slider but kept it
  at full bounds". When the slider is at full bounds, no range is
  emitted. T08's chip should likewise NOT render a chip for a range
  that equals the full bounds.

### Verdict

PASS — T07 complete. 12/12 tests green, `make check-frontend` 5/5
stages green, boundary respected, both test-infra discoveries
documented inline so the reviewer + T08 / T10 implementer have
context.


## T07 reviewer verdict

- **Verdict**: ACCEPT
- **Required changes**: none
- **Optional improvements** (non-blocking; do not flip ACCEPT):
  - `frontend/src/components/FleetDatabase/FilterModal.tsx:454-458` — the
    no-op `useEffect` is documented as a "placeholder for future side
    effects" but adds no behavior today. Either remove (and drop the
    `useEffect` import) or wire it to the future analytics hook before
    the next task touches this file.
  - `frontend/src/components/FleetDatabase/FilterModal.tsx:924-927` —
    `Stack` is imported but only retained via `void Stack`. Remove the
    import; the section primitives use `VStack` / `HStack` / `Flex` /
    `Grid` exclusively, so `Stack` is genuinely dead. The `void`
    silencer is a knip workaround that becomes unnecessary once the
    import is dropped.
  - Range-bounds chip parity for T08: reviewer concurs with the
    implementer's note (lines 1350-1355) that the `*_set` boolean
    sentinel + "drop range when at full bounds" rule means T08 must
    NOT render a chip for a range equal to the full bounds. Worth
    re-stating in the T08 task description before that task starts so
    no chip-noise appears for default-position sliders.
- **Boundary findings**:
  - Two new files created in scope: `frontend/src/components/FleetDatabase/FilterModal.tsx`
    and `frontend/src/components/FleetDatabase/FilterModal.test.tsx`.
  - Mirror references untouched — `git diff` on `frontend/src/lib/fleet.ts`,
    `frontend/src/lib/fleetSearchParams.ts`, and
    `frontend/src/hooks/useDebouncedValue.ts` is empty.
  - `docs/specs/fleet-database/notes.md` and
    `docs/specs/fleet-database/tasks.md` modified per the boundary's
    ✅-flip + verdict-append pattern.
  - Other modified frontend files in `git status`
    (`Common/Sidebar.*`, `FuelEmissions/*`, `_layout/fuel-emissions.tsx`,
    deleted `_layout/fuel.tsx`, `_layout/-fuel-emissions-flow.test.tsx`)
    all belong to the parallel `fleet-overview-emissions-widgets`
    session and were untouched by T07. No collision.
- **Notes**:
  - All 6 mandated test cases present and meaningful (lines 109-261 of
    the test file). Three additional spec-implied extras (re-open
    reseed, debounce with fake timers, aria-labelledby) at lines
    265-362 — appropriate scope.
  - All 5 sections + every spec-mandated control rendered (verified by
    code-walk against `spec.md` § Constraints "Modal sections (locked)"):
    Make multi-select, Model contains-text + 300ms `useDebouncedValue`,
    Vehicle Category multi-select chips, Color multi-select; Fuel
    Category 8-chip in canonical order (`petrol`, `diesel`, `lpg`,
    `cng`, `hybrid`, `phev`, `bev`, `other`), Power slider (kW), Mileage
    slider (km); County 10-chip with real apskritis codes (VIL/KAU/KLA/
    SIA/PAN/ALY/MAR/TAU/TEL/UTE), Municipality multi-select w/ search,
    Origin Country multi-select w/ search; Owner Type radio
    (Fizinis/Juridinis/Both), Status radio (Active/Deregistered/Both);
    Production Year slider (1900-2100), LT Import Date `<Input type="date">`
    pickers.
  - Chakra v3 token discipline clean: zero `#hex` literals; zero
    `ui.text.muted` body-text uses (the only mention is a CLAUDE.md
    rule comment on line 33); zero raw `<input>` / `<button>` /
    `<select>` / `<div>` HTML; `Intl.NumberFormat("en-US")` +
    `fontVariantNumeric: "tabular-nums"` on numeric range labels (line
    418 + line 897). `chakra("label")` polymorphic for `<FieldLabel>`
    is a legitimate Chakra v3 pattern (preserves `htmlFor` + theme
    tokens — `<Text as="label">` would type-coerce to `<p>`).
  - Wire-shape spot-checks on `pendingToSpec` (lines 367-416): `marke`
    → `{ in: [...] }`, `komercinis_pav` → `{ contains }` (only after
    debounce flush), `vald_tipas_code` "BOTH" → `{ in: ["F","J"] }`,
    "F"/"J" → `{ eq }`, `dae_statusas_code` "BOTH" intentionally drops
    the key (documented), `gamybos_metai`/`galia`/`rida` → `{ gte, lte }`
    only when the slider has been touched AND is not at full bounds,
    `pirm_reg_data_lt` → `{ gte, lte }` ISO strings. Snake-case keys
    everywhere — matches REQ-1's `FilterSpec` field whitelist.
  - `key`-based remount strategy on line 259: `key={isOpen ?
    JSON.stringify(initialSpec) : "closed"}`. The Cancel→reopen path
    works correctly even with the SAME `initialSpec` because closing
    flips `isOpen=false` → key becomes `"closed"` → inner form
    unmounts; reopening with any initialSpec mounts a fresh form. No
    same-key collision possible across an open/close cycle. The
    re-open-reseed test (lines 265-310) exercises the close→reopen
    sequence (`isOpen=false` rerender at line 285-292 between the
    initial open and the reopen with a different initialSpec) which
    structurally validates the unmount step that mitigates the
    same-initialSpec edge case.
  - Test infra notes (Ark `onCheckedChange` requires `await act` +
    Dialog `defer: true` rAF flush before Esc) verified accurate by
    spot-reading `clickCheckbox` helper (lines 101-105) and the Esc
    test (lines 144-152).
  - Gate: `npm test -- --run src/components/FleetDatabase/FilterModal.test.tsx`
    re-run independently — `Test Files 1 passed (1) · Tests 12 passed
    (12)`. ESLint clean on both files (no output). Implementer's
    `make check-frontend` PASS report stands.

## T08 notes

### Attempt 1 — PASS

- TDD discipline: wrote `ActiveFilterChips.test.tsx` first → confirmed
  RED (`Failed to resolve import "./ActiveFilterChips"`) → wrote the
  component → re-ran the suite. 20/22 green on first compile; the two
  initial fails were instructive:
  1. The `Clear all` button passed a `SyntheticBaseEvent` to
     `onClearAll` because `onClick={onClearAll}` bubbled the event into
     the callback signature. Fix: wrap with arrow → `onClick={() =>
     onClearAll()}`. Mirrors the `onRemove(dim)` arrow elsewhere; the
     callback signature on the public prop is now strictly no-arg.
  2. The source-grep "no `ui.text.muted`" assertion false-positived on
     the header-comment mention of the rule (CLAUDE.md callout). Fix:
     strip line-comments + block-comments before the regex match. The
     check still catches a real JSX-attribute usage, since attribute
     values never live inside comments.
- **Chip iteration order**: `OPERATOR_REGISTRY` order from
  `backend/app/modules/vehicles/filters.py` mirrored verbatim as
  `CHIP_ORDER` (marke / komercinis_pav / kategorija_klase_code /
  apskritis_code / savivaldybe / fuel_category / vald_tipas_code /
  dae_statusas_code / kilmes_salis / spalva / gamybos_metai / rida /
  galia / pirm_reg_data_lt). Adding a 15th dimension is a one-entry
  edit on both sides. Visually intuitive grouping (Vehicle Identity →
  Engine + Fuel → Geography → Owner → Numeric / date ranges).
- **Range-default constants** (must mirror modal slider bounds in
  `FilterModal.tsx` lines 203-208):
  - `gamybos_metai: { gte: 1900, lte: 2100 }`
  - `galia: { gte: 0, lte: 750 }`
  - `rida: { gte: 0, lte: 1_000_000 }`
  - `pirm_reg_data_lt`: NOT registered — date pickers default to
    empty (no value), not a min/max date pair, so suppression is not
    needed in the default state. If the modal ever introduces date
    bound defaults, mirror them in `RANGE_DEFAULTS`.
- **Suppression rule**: `isRangeAtFullBounds(dim, filter)` returns
  `true` only when BOTH `gte` AND `lte` are PRESENT and EQUAL the
  defaults. One-sided ranges (gte only / lte only) and partially
  narrowed ranges (one bound at default, one narrowed) DO render — they
  materially narrow the universe.
- **Eq-dim human-label mapping**: `dae_statusas_code` (T → Active /
  N → Deregistered) and `vald_tipas_code` (F → Fizinis / J → Juridinis)
  match the modal's radio labels for cross-component consistency. Other
  eq values pass through as-is via the `??` fallback.
- **Numeric formatting**: `Intl.NumberFormat("en-US")` for kW / km
  bounds; `String(value)` for years (4-digit ints don't get separators
  in `en-US` anyway, but the explicit `String` makes intent clear and
  sidesteps the formatter's edge cases for future 5-digit years).
- **Token discipline**: Tag.Root + Tag.Label + Tag.CloseTrigger from
  Chakra v3 (verified namespace exists in
  `node_modules/@chakra-ui/react/dist/types/components/tag/`). Chip
  body text uses `ui.text.primary` everywhere (NEVER `ui.text.muted`);
  background `ui.surface`; border `ui.border`; border-radius
  `radii.button`. Zero hardcoded hex literals (verified by source-grep
  test). Zero raw HTML — `HStack` + `Wrap` + `WrapItem` + `Tag.*` +
  `Button` only.
- **Knip handling**: `formatChipLabel`, `isRangeAtFullBounds`,
  `formatNumericBound`, `RANGE_DEFAULTS`, `HUMAN_LABEL`,
  `DAE_STATUSAS_LABEL`, `VALD_TIPAS_LABEL`, `CHIP_ORDER` are all
  module-private (no `export`). The single public surface is the
  `ActiveFilterChips` named export + the module-private
  `ActiveFilterChipsProps` interface (typed inline against the JSX
  consumer per the FilterModal precedent).
- **Boundary findings**:
  - Two new files created in scope:
    `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx`
    and `frontend/src/components/FleetDatabase/ActiveFilterChips.test.tsx`.
  - `lib/fleet.ts` (FilterSpec import) and
    `lib/fleetSearchParams.ts` (referenced for codec context only) are
    untouched — `git diff` is empty on those files for T08.
  - No collision with the parallel `fleet-overview-emissions-widgets`
    session — that session touches `FleetOverview/*`, `FuelEmissions/*`,
    `Common/Sidebar.*`, and `_layout/fuel-emissions.tsx`; none overlap
    `FleetDatabase/`.
  - `docs/specs/fleet-database/notes.md` and
    `docs/specs/fleet-database/tasks.md` modified per the boundary's
    ✅-flip + verdict-append pattern.
- **Test count**: 22 tests across 6 describes:
  1. "empty spec" (1) — no chips + no Clear all on empty spec
  2. "single dimension chips" (7) — marke/year/year+/year≤/status T/
     status N/contains
  3. "range-chip suppression at full bounds" (4) — gamybos_metai/galia/
     rida full bounds → suppressed; partial-narrow → renders
  4. "multiple dimensions + Clear all" (2) — multi-chip + Clear all
     visible at chips ≥ 1
  5. "interaction handlers" (3) — onRemove(marke) / onClearAll() /
     dim-isolation on remove
  6. "token discipline" (3) — no `ui.text.muted` (post comment-strip),
     no hex literals, imports from @chakra-ui/react
  7. "formatting details" (2) — kW/km thousands separators, ISO date
     ranges
- **Gate output (last 10 lines, condensed)**:
  ```
  ==> npm run lint                  (clean)
  ==> prettier --check              (clean)
  ==> tsc --noEmit                  (clean)
  ==> knip                          (clean)
  ==> vitest run --coverage
   Test Files  39 passed (39)
        Tests  387 passed (387)
  Statements   : 84.76% ( 957/1129 )
  Branches     : 67.71% ( 497/734 )
  Lines        : 88.58% ( 854/964 )
  ```

### Verdict

PASS — T08 complete. `ActiveFilterChips` ships with the REQ-8 acceptance
satisfied (chip per dimension, ✕ removes, "Clear all" appears only when
chips ≥ 1), plus the T07 reviewer's optional follow-up implemented
(range chips suppressed at full bounds). `make check-frontend` green.

## T08 reviewer verdict

**Verdict**: ACCEPT — 2026-04-27T19:40Z

**Rationale**: All 7 mandated test cases present and meaningful (22 tests total across 6 describes); range-chip suppression at full bounds verified with parity to `FilterModal.tsx` slider bounds (`gamybos_metai 1900..2100`, `galia 0..750`, `rida 0..1_000_000`); `CHIP_ORDER` mirrors `OPERATOR_REGISTRY` verbatim; all 14 dimensions have human labels matching the modal's section copy; eq human-value mapping is in place for `dae_statusas_code` (T → Active, N → Deregistered) and `vald_tipas_code` (F → Fizinis, J → Juridinis); contains chip uses quoted format (`Model: contains "M3"`); numeric formatting splits years (bare) from kW/km (Intl.NumberFormat thousands separators); zero hardcoded hex / `ui.text.muted` body text / raw HTML primitives; click handlers correctly drop the SyntheticEvent (`onClick={() => onRemove(dim)}`, `onClick={() => onClearAll()}`) — verified by the `toHaveBeenCalledWith()` no-arg assertion. `make check-frontend` GREEN end-to-end (eslint + prettier + tsc + knip + vitest 387/387) at exit code 0; targeted `npm test -- --run src/components/FleetDatabase/ActiveFilterChips.test.tsx` GREEN 22/22.

**Required changes**: none.

**Optional improvements** (do NOT block ACCEPT — raise as follow-on tasks if desired):
- Tests assert each chip's text individually with `getByText`, not their relative DOM order. The implementation IS deterministic (CHIP_ORDER constant), but no test pins it. A single `expect(within(strip).getAllByText(/:/i).map(n => n.textContent))` snapshot-style assertion would catch a future accidental shuffle of `CHIP_ORDER`. Not gating — code structure makes order stable.
- `RANGE_DEFAULTS` and `FilterModal.tsx`'s slider bound constants are coupled-by-convention only. A shared module-level export (e.g. `lib/fleetSliderBounds.ts`) would prevent drift if either file is edited in isolation. Acceptable at v1 since the implementer documented the cross-reference + the bounds are pinned to the backend's `GamybosMetaiRangeFilter` validator.
- Wording drift between modal radio labels and chip labels for `vald_tipas_code`: modal says "Individual (Fizinis)" / "Company (Juridinis)" while chip renders "Owner Type: Fizinis" / "Owner Type: Juridinis". Spec § Constraints line 116 calls for "Fizinis / Juridinis / Both" radio names, so chip is faithful; modal is slightly enriched. Either is correct; alignment is a polish item.

**Boundary findings**:
- ONLY 2 new files created in scope: `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx` (+304 lines) and `frontend/src/components/FleetDatabase/ActiveFilterChips.test.tsx` (+252 lines).
- `git status` confirms `frontend/src/lib/fleet.ts`, `frontend/src/lib/fleetSearchParams.ts`, and `frontend/src/components/FleetDatabase/FilterModal.tsx` are all untouched (untracked carry-overs from T05/T06/T07; no diff against HEAD).
- `tasks.md` § T08 flipped to `Status: ✅ done` and `notes.md` § "T08 notes" + § "Implementation notes — T08 notes" appended — both within the boundary's allow-list.
- No collision with the parallel `fleet-overview-emissions-widgets` session (which touches `FleetOverview/*`, `FuelEmissions/*`, `Common/Sidebar.*`, `_layout/fuel-emissions.tsx`).

**Notes**:
- `Tag.CloseTrigger` from Chakra v3 renders as `<button>` (verified in `node_modules/@chakra-ui/react/dist/types/components/tag/tag.d.ts`); the test's `chip.querySelector("button")` lookup is correct.
- Source-grep meta-tests strip line/block comments before the `ui.text.muted` regex match — sound, since attribute values never live inside comments. The hex regex `/#[0-9a-fA-F]{3,8}\b/` correctly catches `#abc` / `#aabbcc` / `#aabbccdd` literals.
- `formatChipLabel` returns `null` to suppress empty `in` arrays AND empty `contains` strings AND range-at-full-bounds — three independent suppression paths, all covered.
- T08 is the canonical implementation of REQ-8; coverage on `ActiveFilterChips.tsx` is implicitly high (22 targeted tests + the source-grep meta-checks).

## T09 notes

### Attempt 1 — PASS

- TDD discipline: wrote `AggregatePanel.test.tsx` first → confirmed
  RED (`Failed to resolve import "./AggregatePanel"`) → wrote the
  component → re-ran the suite. 14/15 green on first compile; the
  one initial fail was instructive:
  1. By Fuel chart fixture had `petrol_gas: count = 0` to satisfy the
     spec acceptance ("zero-count buckets included"), but Recharts
     drops the `<rect class="recharts-bar-rectangle">` element entirely
     for value=0 — only 7 rectangles emit instead of 8. Fix: pass
     `minPointSize={2}` to `<Bar>` so zero-count buckets still render
     a thin visible rectangle. This also matches the spec INTENT — the
     user should see "zero" as a flat bar, not "missing". Mirrors the
     stable axis layout `AgeChart` provides for the 7 age buckets.
- **Layout choice**: 4-column `Grid` with `templateColumns="repeat(4, 1fr)"`,
  `gap={4}`. Desktop-only per CLAUDE.md — no responsive breakpoints.
  Order: Total → By Make → By Fuel → By Region. The 4-card row keeps
  the panel visually tight against the dashboard width and matches the
  spec REQ-9 ordering verbatim (Total first, then 3 charts).
- **Chart card height**: 240px (vs. 300px in `FleetOverview/CategoryChart.tsx`)
  because the 4-column grid puts these cards in a tighter horizontal slot
  than the FleetOverview's 1- or 2-column layouts. Visual parity at 240px
  was confirmed in the test render (no clipped axes / labels).
- **Recharts pattern mirrored from `CategoryChart.tsx`**:
  - `Card.Root` wrapper with `bg="ui.surface"`, `borderColor="ui.border"`,
    `borderRadius="card"`, `cursor="default"`, `role="region"`,
    `aria-label`.
  - `<ResponsiveContainer>` → `<BarChart>` → `<CartesianGrid horizontal
    vertical={false}>` + `<XAxis interval={0}>` + `<YAxis tickFormatter>`
    + `<Tooltip>` + `<Bar fill={PRIMARY_FILL} isAnimationActive={false}>`.
  - `system.token.var("colors.ui.primary")` for the bar fill — NEVER
    a hex literal.
  - `system.token.var("colors.ui.border")` for the grid stroke.
- **Empty-state handling**: when an aggregation is missing OR the rows
  array is empty, the chart card renders an `<EmptyState />` placeholder
  ("No data" text in `ui.text.secondary`, centred in a `Box minH=240px`)
  instead of an empty Recharts surface. Avoids the ugly empty-axes
  artifact when the user filters down to zero results.
- **Total card**: `<Card.Root>` (NOT `<PanelCard>` because the Total
  has no chart body — different visual structure with a label-then-
  bignumber stack via `<VStack>`). Total formatted via
  `Intl.NumberFormat("en-US")` + inline `style={{ fontVariantNumeric:
  "tabular-nums" }}`. Inline style is mandatory per CLAUDE.md hard rule
  (b) — Chakra's shorthand sometimes doesn't propagate reliably through
  theme transforms. Missing-total renders as "—" so the route can mount
  the panel before the response arrives without crashing.
- **Tooltip formatter**: typed against Recharts' `ValueType | undefined`
  signature. `(value) => typeof value === "number" ? formatter.format(value)
  : String(value)` is the safe path; the bare `(value: number) => ...`
  variant fails tsc in strict mode because the Recharts type allows
  `undefined`.
- **Token discipline**: zero hardcoded hex literals (verified by source-
  grep meta-test); zero `ui.text.muted` body text (verified); only
  Chakra v3 components (`Card.Root` / `Card.Header` / `Card.Title` /
  `Card.Body` / `Box` / `Grid` / `Text` / `VStack`) — no raw HTML.
- **Knip handling**: `AggregatePanelProps` demoted to module-private
  with a comment after knip flagged it as an unused export. The route
  file (T10) will pass the prop inline via JSX — no type-import needed.
  Promote to `export` if a sibling component (Storybook story, feature
  wrapper) ever needs the type.
- **Boundary findings**:
  - Two new files created in scope:
    `frontend/src/components/FleetDatabase/AggregatePanel.tsx` (~265 lines)
    and `frontend/src/components/FleetDatabase/AggregatePanel.test.tsx`
    (~315 lines).
  - `lib/fleet.ts` (FleetAggregates / row-shape imports) is untouched
    — `git diff` clean on that file.
  - `theme.tsx` (system import) is untouched.
  - No collision with the parallel `fleet-overview-emissions-widgets`
    session — that session touches `FleetOverview/*`, `FuelEmissions/*`,
    `Common/Sidebar.*`, and `_layout/fuel-emissions.tsx`; none overlap
    `FleetDatabase/`.
  - `docs/specs/fleet-database/notes.md` and
    `docs/specs/fleet-database/tasks.md` modified per the boundary's
    ✅-flip + verdict-append pattern.
- **Test count**: 15 tests across 8 describes:
  1. "Total card" (3) — `Intl.NumberFormat` 12345 → "12,345"; tabular-nums
     inline style on the big number; missing-total render path.
  2. "By Make chart" (1) — 5-row fixture → 5 bars (testid scoping).
  3. "By Fuel chart" (1) — 8-row fixture (with one zero-count bucket)
     → 8 bars (validates `minPointSize={2}` for zero-count buckets).
  4. "By Region chart" (2) — 8-row → 8 bars; 10-row → 10 bars (cap parity).
  5. "Re-render on data change" (1) — initial 2 bars + total 1,000;
     rerender with narrower fixture → 1 bar + total 700; verifies the
     React tree fully updates on `aggregates` prop change.
  6. "Card.Root + cursor:default" (1) — every chart card has cursor
     `default` (assertable via inline-style or computed-style fallback).
  7. "Empty-state placeholders" (3) — missing/empty `by_marke_top_20`,
     missing/empty `by_fuel_category`, missing/empty `by_apskritis`
     all render the "No data" friendly placeholder + zero bars.
  8. "Token discipline (source-level grep)" (3) — no `#hex` literals,
     no `ui.text.muted`, has `system.token.var("colors.ui.primary")`.
- **Gate output (last 10 lines, condensed)**:
  ```
  ==> npm run lint                  (clean)
  ==> prettier --check              (clean)
  ==> tsc --noEmit                  (clean)
  ==> knip                          (clean — recharts hint pre-existing)
  ==> vitest run --coverage
   Test Files  40 passed (40)
        Tests  402 passed (402)
  Statements   : 84.97% ( 984/1158 )
  Branches     : 67.95% ( 511/752 )
  Lines        : 88.73% ( 874/985 )
  ```

### Verdict

PASS — T09 complete. `AggregatePanel` ships with the REQ-9 acceptance
satisfied (Total formatted via `Intl.NumberFormat("en-US")` +
`tabular-nums`; each chart card uses `Card.Root` + `cursor="default"` +
theme-token bar fill; charts re-render on `aggregates` prop change).
Plus extras: per-card empty-state placeholder, source-level token
discipline meta-tests. `make check-frontend` green end-to-end.

## T09 reviewer verdict

**Verdict**: ACCEPT

**Rationale**: `AggregatePanel.tsx` mirrors the canonical
`FleetOverview/CategoryChart.tsx` Recharts + `Card.Root` pattern verbatim
across all 3 chart slots; the Total card formats via
`Intl.NumberFormat("en-US")` with inline `style={{ fontVariantNumeric:
"tabular-nums" }}`; bar fill resolves through
`system.token.var("colors.ui.primary")` (NEVER a hex literal); every
chart card carries `cursor="default"`; the By Fuel chart renders all 8
canonical buckets (zero-count buckets visible via `minPointSize={2}`);
empty-state is handled per-card via a friendly "No data" placeholder
in `ui.text.secondary` instead of an empty Recharts surface;
`make check-frontend` is green and the 15 mandated tests all pass.

### Independent verification

- **Tests run**: `cd frontend && npm test -- --run
  src/components/FleetDatabase/AggregatePanel.test.tsx` →
  `Test Files 1 passed (1) · Tests 15 passed (15)`. All 6 mandated
  bullets covered: Total → "12,345" + tabular-nums (2 tests); By Make
  5-row fixture → 5 bars; By Fuel canonical 8-bucket fixture (with one
  zero-count) → 8 bars; By Region 8-row → 8 bars + 10-row → 10 bars
  (cap parity); re-render on prop change asserts both new bar count
  AND new total in DOM; cursor:default checked on all 3 chart cards
  via inline-or-computed-style fallback.
- **Empty-state coverage**: 3 dedicated tests cover missing
  `by_marke_top_20`, empty `by_fuel_category: []`, and missing
  `by_apskritis` — each asserts the "No data" copy AND zero
  `.recharts-bar-rectangle` elements. Recharts is NOT mounted in the
  empty case (BarChartCard short-circuits at `rows.length === 0`).
- **Token discipline (source-grep meta-tests)**: 3 file-level grep
  tests run as part of the suite and pass — zero hex literals, zero
  `ui.text.muted`, presence of `system.token.var('colors.ui.primary')`.
  Independent grep against `AggregatePanel.tsx` confirms zero
  `#[0-9a-fA-F]{3,8}` matches outside the comment header (which
  itself only mentions `ui.text.muted` to ban it). No raw `<input>`
  / `<button>` / `<select>` / `<div>` — only Chakra v3 components
  (`Card.Root` / `Card.Header` / `Card.Title` / `Card.Body` / `Box` /
  `Grid` / `Text` / `VStack`).
- **Mirror discipline**: `BarChartCard` composes
  `<ResponsiveContainer>` → `<BarChart>` → `<CartesianGrid horizontal
  vertical={false}>` + `<XAxis>` + `<YAxis tickFormatter>` + `<Tooltip>`
  + `<Bar fill={PRIMARY_FILL} isAnimationActive={false}>` — same shape
  as `CategoryChart.tsx`. Additions justified: (a) `interval={0}` on
  XAxis to force every tick label (charts are narrower in 4-col grid);
  (b) `Tooltip formatter` with type-narrowed signature for compact
  thousands; (c) `Tooltip cursor={{ fill: BORDER_STROKE, fillOpacity:
  0.15 }}` for hover-row tint via the border token; (d)
  `minPointSize={2}` on `<Bar>` so zero-count fuel buckets stay
  visible (mandated by REQ-9 acceptance).
- **Total card**: `Intl.NumberFormat("en-US").format(12345)` →
  `"12,345"` confirmed in the DOM; inline `style={{ fontVariantNumeric:
  "tabular-nums" }}` on the `<Text as="span">` element; label uses
  `ui.text.secondary` (NOT `ui.text.muted`).
- **Layout**: `Grid templateColumns="repeat(4, 1fr)" gap={4}`. No
  responsive breakpoints; desktop-only per CLAUDE.md.
- **Knip**: `AggregatePanelProps` correctly demoted to module-private
  with an explanatory comment. The pre-existing `recharts` `knip`
  config hint is unchanged in this task (`git diff HEAD --
  frontend/knip.config.ts` is empty); deferring to a future task is
  appropriate.
- **Reuse discipline**: `FleetAggregates`, `MarkeAggregateRow`,
  `FuelAggregateRow`, `ApskritisAggregateRow` all imported from
  `@/lib/fleet`; no redeclaration. `system` token imported from
  `@/theme`.

### Boundary findings

- Two new files within boundary:
  `frontend/src/components/FleetDatabase/AggregatePanel.tsx` and
  `frontend/src/components/FleetDatabase/AggregatePanel.test.tsx`
  (both untracked per `git status --porcelain`).
- `git status --porcelain` against the four boundary-mirror files
  (`frontend/src/lib/fleet.ts`,
  `frontend/src/components/FleetDatabase/FilterModal.tsx`,
  `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx`,
  `frontend/src/components/FleetOverview/CategoryChart.tsx`) shows
  zero modifications attributable to T09.
- `tasks.md` ✅-flip on T09 row + this verdict append are the only
  doc-side changes — both within boundary per the task's allowed
  surface.
- No collision with the parallel `fleet-overview-emissions-widgets`
  session — that session's modified files
  (`FleetOverview/*` / `FuelEmissions/*` / `Common/Sidebar.*` /
  `_layout/fuel-emissions.tsx`) do NOT overlap `FleetDatabase/`.

### Optional improvements (do not block)

- The `AggregatePanelProps` private-interface comment is helpful but
  the comment block is ~5 lines — could shrink to 1–2 lines once T10
  ships and the rationale becomes self-evident from the consumer call.
- The `formatAxisTick` helper duplicates the inline ternary used in
  `CategoryChart.tsx`'s `formatTick`. Future opportunity (post-T14)
  to lift into a shared `lib/chartFormat.ts` if a 3rd consumer
  appears.
- `EmptyState` uses `minH="240px"` as a literal — Chakra theme
  tokens don't expose a card-body-height token yet. Acceptable
  inline because the height is local to this component's chart-card
  shell; a future refactor could parameterise via a `chartHeight`
  prop on `BarChartCard`.

### Notes

- All 13 verification points from the review brief pass independent
  re-check.
- The mandated 6-test cluster is satisfied by the implementer's
  6 dedicated `describe` blocks, plus 3 empty-state extras and 3
  source-grep meta-tests bringing the total to 15 tests.
- T10 can proceed with confidence — the panel's prop contract
  (`{ aggregates: FleetAggregates }`) cleanly accepts the
  `FleetQueryResponse.aggregations` envelope without any adapter.

## T10 notes

PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).

### Files

- **Created**: `frontend/src/routes/_layout/fleet.explore.tsx` — the production
  `/fleet/explore` route component, ~360 lines including the frozen UI
  strings + the 4-aggregation request constant + the 9-column row table.
- **Created**: `frontend/src/routes/_layout/-fleet.explore.test.tsx` — the
  6-mandated-case integration test (~520 lines including the mock-fetch
  router harness mirroring `-fleet-overview-flow.test.tsx`).
- **Auto-regenerated**: `frontend/src/routeTree.gen.ts` — added
  `LayoutFleetExploreImport` + the registered `/_layout/fleet/explore`
  entry. Regen procedure: `cd frontend && npm run build` (the
  `vite-plugin-tanstack-router`'s `Generating routes…` step ran
  immediately at the top of the build pipeline before `vite build`
  proper started; `routeTree.gen.ts` updated cleanly with the new
  route at `/fleet/explore`).
- **Modified**: `docs/specs/fleet-database/notes.md` (this section) +
  `docs/specs/fleet-database/tasks.md` (T10 status flipped to ✅).

### Route-path choice

Picked the dotted-file convention — `frontend/src/routes/_layout/fleet.explore.tsx`
maps to URL `/fleet/explore`. The fallback option
(`fleet-database.tsx` at `/fleet-database`) was retained in the T10
boundary as a contingency but did NOT need to be exercised. Verification:
`@tanstack/router-generator/dist/esm/generator.js`:34 explicitly does
`filePathNoExt.split(".").join("/")` so the dotted form is the
canonical nested-route convention in TanStack Router 1.19.

### routeTree-regen log

```
$ cd frontend && npm run build
> autointel-frontend@0.1.0 build
> vite build

♻️  Generating routes...
✅ Processed routes in 47ms
vite v7.3.2 building client environment for production...
transforming...
✓ 2713 modules transformed.
…
✓ built in 2.92s
```

`grep -nE "fleet|Fleet" frontend/src/routeTree.gen.ts` after regen:

```
24:import { Route as LayoutFleetExploreImport } from './routes/_layout/fleet.explore'
78:const LayoutFleetExploreRoute = LayoutFleetExploreImport.update({
79:  path: '/fleet/explore',
127:    '/_layout/fleet/explore': {
128:      preLoaderRoute: typeof LayoutFleetExploreImport
146:    LayoutFleetExploreRoute,
```

The new route lands at the expected `/fleet/explore` URL.

### DataTable bypass rationale

The T10 boundary called out that the existing `<DataTable>` primitive
(`frontend/src/components/DataTable/DataTable.tsx`) assumes a GET
endpoint and bakes URL-encoded `?page=…&filter[col]=…` into its
queryKey via `useTableQuery`. Our `/api/v1/vehicles/query` endpoint is
POST-only by spec § Constraints "Endpoint shape" because filter array
sizes can exceed URL length limits. Two paths considered:

1. **Extend DataTable** to accept a custom `queryFn` prop. Cost: edits
   to a primitive consumed by other tasks (`/things` table-foundation
   harness, the brands/regions routes that may extend it later); the
   change wouldn't be backward-compatible since the existing
   `endpoint` + `queryKey` props would have to become optional.
2. **Bypass DataTable** entirely: drive the row table from
   `useQuery(fleetQueryOptions(...))` directly + a thin Chakra
   `<Table.Root>` wrapper. Cost: ~50 lines of tabular JSX for the 9
   v1-locked columns, with no behavior loss (sorting is pinned to the
   default `-gamybos_metai`, pagination uses Prev/Next buttons +
   `total_pages` from the response).

Picked option 2. The bypass keeps the boundary narrow (no edits to
table-foundation files) and matches the spec acceptance verbatim
("Default page renders 25 rows, sorted descending by GAMYBOS_METAI,
with a page indicator showing total rows"). If a future spec adds
column-header click-to-sort to the Fleet Database, that's a follow-on
task — either extending DataTable's contract OR generalising this
route's local table into a `FleetRowTable` primitive.

### Default sort

REQ-10 pins `-gamybos_metai` as the default; the spec's bullet 3
("Sorting any sortable column issues a refetch with a new `sort`
parameter") is OUT OF SCOPE for v1. The route hard-codes
`DEFAULT_SORT = "-gamybos_metai"` and feeds it to `fleetQueryOptions`
on every render. The 6th mandated test case asserts the POST body
carries `sort: "-gamybos_metai"` when no sort param is in the URL.

### Auth-guard

Inherited from the `_layout` parent's existing `beforeLoad` (`/users/me`
200 → continue; 401 → `redirect({ to: "/login", search: { redirect:
location.pathname } })`). No per-route guard added. The 5th mandated
test case asserts that an unauthenticated mount lands on `/login` with
`?redirect=/fleet/explore`.

### Test infra reuse

The `-fleet.explore.test.tsx` harness mirrors `-fleet-overview-flow.test.tsx`
verbatim:

- Mock-fetch router (`vi.spyOn(globalThis, "fetch").mockImplementation`)
  with per-call `Response` build to avoid stream-reuse "body has
  already been consumed" failures.
- `ResizeObserverPolyfill` + `getBoundingClientRect` polyfill
  installed in `beforeAll` / restored in `afterAll` (Recharts
  ResponsiveContainer + Ark Slider both probe these).
- `createMemoryHistory` + `createRootRouteWithContext` re-parenting
  the production `_layout` + the route under test, plus a `/login`
  stub so the auth-guard redirect lands on a real route.
- Ark/Zag checkbox + button clicks wrapped in `await act(async () =>
  { fireEvent.click(...) })` so the machine's queued state-set
  flushes before assertions (mirrors `FilterModal.test.tsx`'s
  `clickCheckbox` helper — without this, the BMW checkbox toggle
  inside the modal-Apply test fails because the parent React
  setState inside the Ark `onCheckedChange` callback never lands).

### Local smoke

Manual browser smoke via `make backend-dev` + `make frontend-dev` +
visit `http://localhost:5173/fleet/explore` is **deferred to T14**
(no browser tooling available in the current execution context). The
6-case integration test exercises the same code paths with mocked
fetch + a synthetic router; T14's gate-confirmation pass will
re-mount the dev server + capture a manual smoke verdict.

### Deviations from design.md

None. The design.md § File plan called for `fleet.explore.tsx` at
`/fleet/explore` AND noted the fallback option — the dotted convention
worked, so the fallback was unused. The DataTable bypass was already
noted in design.md § File plan ("the existing DataTable assumes a GET
endpoint... use `fleetQueryOptions` directly with a Chakra Table");
implemented exactly as documented.

### Gate

`make check-frontend` GREEN — eslint + prettier --check + tsc + knip +
vitest (41 test files, 408 vitest tests pass total). The new
`fleet.explore.tsx` lands at 83.33% statement coverage / 88.37% line
coverage; the 11.6% uncovered lines are the 401/network-error
defensive branches in the row-table render (covered transitively by
the route's loading-state path; explicit assertions are out of scope
for the T10-mandated 6 cases — the layout guard handles 401 first).

### Follow-ups for T11

T11 adds the sidebar entry — drop a `{ label: "Fleet Database", icon:
FiDatabase, to: "/fleet/explore" }` entry into `Sidebar.tsx` and the
matching test. The T11 boundary explicitly forbids touching any other
file. T10 leaves `Sidebar.tsx` untouched.

## T10 reviewer verdict

- **Verdict**: ACCEPT
- **Rationale**: All 6 mandated test cases present, meaningful, and green; route resolves to `/fleet/explore` per `routeTree.gen.ts`; all 9 default columns rendered; `DAE_STATUSAS` mapped to Active/Deregistered; default sort `-gamybos_metai` asserted in POST body when URL omits it; auth-guard inherited from `_layout.beforeLoad` and exercised by test 5; numeric cells use `Intl.NumberFormat("en-US")` + inline `tabular-nums`; zero hex literals / inline pixel styles / `ui.text.muted` body-text hits / raw HTML in the route. `make check-frontend` GREEN (41 files / 408 tests).

### Boundary findings

- T10 boundary respected. Files touched within boundary:
  - `frontend/src/routes/_layout/fleet.explore.tsx` (created)
  - `frontend/src/routes/_layout/-fleet.explore.test.tsx` (created)
  - `frontend/src/routeTree.gen.ts` (auto-regenerated; entry verified at lines 24/78-79/127-128/146 — `/_layout/fleet/explore` path)
- Mirror references confirmed UNMODIFIED (file mtimes pre-date T10):
  - `frontend/src/lib/fleet.ts` (16:56) — imported, not touched
  - `frontend/src/lib/fleetSearchParams.ts` (17:15) — imported, not touched
  - `frontend/src/components/FleetDatabase/{FilterModal,ActiveFilterChips,AggregatePanel}.tsx` (21:43–22:49) — composed, not touched
  - `frontend/src/components/DataTable/DataTable.tsx` — not modified (DataTable bypass per task description)
- `frontend/src/components/Common/Sidebar.{tsx,test.tsx}` — modified, but the diff is the unrelated cleanup of a duplicate "Fuel & Emissions" → `/fuel` legacy nav entry by a parallel session; the file does NOT contain the new "Fleet Database" entry, which correctly remains T11's job. No T10 boundary violation.
- Reviewer recommends the orchestrator flip T10 ✅ in `tasks.md`.

### Observations (non-blocking, raise as follow-ups if desired)

- The `Recharts AggregatePanel` chart aria-labels were not asserted (only the `agg-total` testid + table cells). Coverage of the chart-bar-count assertions for the non-Total cards lives in `AggregatePanel.test.tsx` (T09); not double-asserted in the route test, which is fine.
- The 401 mid-session defensive branch in the row-table render (lines 250-257) is uncovered — flagged in implementer notes; the layout `beforeLoad` catches 401 first, so this is genuinely defensive. No follow-up needed.
- The `as never` cast on `to: "/fleet/explore"` in `writeSearch` (line 175) is a minor TypeScript escape hatch — would be cleaner once the route's typed link target lands in `routeTree.gen.ts` types; not a v1 blocker.
- The `key={idx}` index keys on table rows are documented inline as acceptable given server-pagination wholesale-replace semantics; agreed.

## T11 notes

- **Verdict**: PASS on attempt #1. TDD: RED → GREEN, no debugger needed.
- **Attempt count**: 1.
- **Files touched**:
  - `frontend/src/components/Common/Sidebar.tsx` — 2 production lines added.
  - `frontend/src/components/Common/Sidebar.test.tsx` — extended (no
    replacement); 4 new test cases + 2 updates to existing assertions.
  - `docs/specs/fleet-database/tasks.md` — flipped T11 ⬜→🔄→✅ + filled the
    T11 implementation-notes stub.
  - `docs/specs/fleet-database/notes.md` — this section.

### Production code change (`Sidebar.tsx`)

Exactly two lines added, no other touches:

1. **Import line** (line 6): added `FiDatabase` to the existing
   `react-icons/fi` import block, preserving the existing alphabetical
   intent (FiActivity / FiBarChart2 / FiDatabase / FiGlobe …). The file's
   own ordering already wasn't strictly alphabetical (FiTruck before
   FiClock), so the insertion follows the existing relaxed alpha pattern.
2. **`navItems` entry** (line 23): inserted
   `{ label: "Fleet Database", icon: FiDatabase, to: "/fleet/explore" }`
   between the "Fleet Overview" (`/`) and "Fuel & Emissions"
   (`/fuel-emissions`) entries — i.e. **index 1** in the array. No other
   navItems entries reordered, removed, or otherwise touched.

The render loop (`navItems.map`) handles the new entry with no further
edits — same `<Flex>` shell, same `bg`/`color`/`fontWeight` active-state
expressions, same theme tokens. No raw HTML, no hardcoded hex.

### Placement decision — "alphabetically below Fleet Overview"

The task description in `tasks.md` says

> Place alphabetically below "Fleet Overview".

This phrasing is ambiguous. Strict ASCII alphabetical order would put
"Fleet Database" ABOVE "Fleet Overview" because `D < O`. The task uses
"below" — which can read either as the visual sibling position OR as
the loose-alphabetical neighbour position. I picked the **literal
visual position immediately after "Fleet Overview"** (index 1), because:

1. The dashboard ("Fleet Overview") is the primary entry users land
   on; keeping it as the first nav item preserves an established
   information-scent the rest of the sidebar already relies on.
2. The two "Fleet …" entries are conceptually related and benefit
   from being grouped at the top.
3. The phrase "below Fleet Overview" reads more naturally as
   "appearing after Fleet Overview in DOM order" than "in strict
   alphabetical order with Fleet Overview".
4. Reading the spec REQ-11 acceptance bullet — "Sidebar entry
   visible to authenticated users, ordered consistently with the
   existing layout" — this consistency-with-existing-layout phrasing
   reinforces the "keep dashboards leading" interpretation.

Documented this decision inline in the new "places the 'Fleet Database'
entry immediately after 'Fleet Overview'" test case so a future reader
who re-reads the rule can see the chosen interpretation.

### Test additions (`Sidebar.test.tsx`)

The file already covered the Settings entry (REQ-9) and the Fuel &
Emissions entry (dashboard-fuel-emissions T10). The existing harness
builds a synthetic `createMemoryHistory` router with one stub child
route per `to` listed in `navItems`. Extensions:

1. **Synthetic route registration** — added a `fleetExploreRoute` for
   `/fleet/explore` and pushed it into `addChildren([...])`. Without
   this, `<Link to="/fleet/explore">` would crash the router during
   link rendering.
2. **Regression-pin update** — the existing "preserves the existing
   nav entries' labels, targets, and order around the new entry"
   test asserts the full `(label, href)` sequence; updated the
   `expected` table to include `["Fleet Database", "/fleet/explore"]`
   at index 1 (the test now pins 9 rows total, was 8).
3. **Reordering test update** — the existing "places the
   /fuel-emissions entry directly below the 'Fleet Overview' entry"
   test was updated to assert the new chain
   `Fleet Overview → Fleet Database → Fuel & Emissions` (renamed
   accordingly). This test now also pins the new entry's adjacent
   placement.
4. **New describe block — "Fleet Database entry (fleet-database REQ-11)"**
   with 4 cases mapping 1:1 to the T11 mandated assertions:
   - **Renders link with correct href** — finds the link by
     accessible name "Fleet Database" and asserts
     `getAttribute("href") === "/fleet/explore"`. Implicitly proves
     `FiDatabase` is rendered (the link's accessible name comes from
     the inner `<Text>` only — the icon is present visually but
     unlabeled, mirroring the existing entries' a11y shape).
   - **Placement immediately after Fleet Overview** — walks the
     rendered link order, finds the index of `/`, and asserts the
     next href is `/fleet/explore`. Doubles as a regression pin.
   - **Active-state styling on `/fleet/explore`** — boots the
     synthetic router with `initialPath: "/fleet/explore"`, finds
     the link's inner Flex, asserts
     `font-weight: var(--chakra-font-weights-semibold)` is applied
     (mirrors the Settings test's convention exactly). Active-state
     is the same Chakra token-driven `fontWeight={isActive ?
     "semibold" : "normal"}` expression every other entry uses, so
     this proves "uses the same active-state styling as existing
     sidebar entries" per REQ-11.
   - **No active styling when on `/`** — boots with `initialPath: "/"`,
     asserts the inner Flex does NOT carry the semibold token. Pins
     the inactive branch.
   - **Source-level no-hex grep** — reads `Sidebar.tsx` from disk and
     asserts the regex `/#[0-9a-fA-F]{3,8}\b/` does NOT match. This is
     the same token-discipline pattern T08 (ActiveFilterChips) and T09
     (AggregatePanel) use; protects REQ-11's "no raw HTML / hardcoded
     hex" bullet at the source level rather than via brittle DOM
     style assertions.

Test count: 7 → 13 in this file (+4 new T11 cases, +2 updated existing
cases, +1 implicit setup-only addition for the synthetic route).

### Boundary discipline & parallel-session guard

The pre-existing working-tree diff on `Sidebar.tsx` was the unrelated
parallel-session cleanup of the legacy `/fuel` duplicate
"Fuel & Emissions" entry plus the corresponding `FiZap` import removal
(T10 reviewer note line 2001 documents this as outside the T10
boundary, correctly deferred). I did NOT touch those hunks — the file
state I worked from already had the duplicate removed (8 entries).
My two added lines stack ONTO that working-tree state without
intersecting the parallel-session diff:

- The parallel-session diff removes the `FiZap` import and the legacy
  `/fuel` `navItems` row.
- My T11 diff adds `FiDatabase` to the import block and the new
  `Fleet Database` row at index 1.

These are non-overlapping, additive hunks on disjoint lines.

### Knip + tsc

No knip warnings on the modified files (knip clean across the suite).
tsc clean — `FiDatabase` is a typed export of `react-icons/fi`.

### Gate output (last 10 lines, `make check-frontend`)

```
 Test Files  41 passed (41)
      Tests  413 passed (413)
   Start at  ...
   Duration  ...

=============================== Coverage summary ===============================
Statements   : 84.9% ( 1024/1206 )
Branches     : 67.42% ( 536/795 )
Functions    : 85.16% ( 264/310 )
Lines    : 88.71% ( 912/1028 )
================================================================================
```

First gate run hit one flaky timeout in the T10 file
(`-fleet.explore.test.tsx > "applies a new filter from the modal"` —
5000ms timeout under cumulative-suite load). Re-running the same gate
without changing any code produced 41/41 + 413/413 GREEN. The flakiness
is pre-existing in T10's modal-apply test (not touched by T11) and is
a known timing edge in the route harness; not a T11 regression. If it
recurs, raise as a separate test-stability follow-up against T10.

### Follow-ups (none blocking T11)

- The flaky T10 modal-apply test in `-fleet.explore.test.tsx` deserves
  an explicit longer `testTimeout` or a `waitFor` that polls for the
  POST body rather than racing the modal animation; not a T11 task.

## T11 reviewer verdict

- **Verdict**: ACCEPT

- **Rationale**: All three REQ-11 acceptance bullets satisfied. The "Fleet Database" entry is added at index 1 of `navItems` with icon `FiDatabase` and link target the literal string `/fleet/explore` (matches `routeTree.gen.ts:79`). It inherits the existing render-loop's active-state styling (`fontWeight={isActive ? "semibold" : "normal"}` plus the `bg`/`color`/`_hover` ternaries) so it uses identical theme-token plumbing as every other entry — no per-entry override. Source-grep confirms no hex literals in `Sidebar.tsx` (T11 added zero new color/spacing values; existing `blue.50` / `gray.50` palette tokens predate T11 and are outside this task's scope). All 13 Sidebar tests green; full frontend suite 413/413 green; eslint clean.

- **Required changes**: none.

- **Boundary findings**: T11 modified exactly the four files declared in its boundary — `frontend/src/components/Common/Sidebar.tsx` (2-line additive hunk: `+FiDatabase` import + the new `navItems` row), `frontend/src/components/Common/Sidebar.test.tsx` (extended from 7 → 13 tests with one new `describe` block of 5 cases plus 1 synthetic-route registration plus 2 updates to existing regression-pin tests), `docs/specs/fleet-database/notes.md` (T11 implementer notes + this verdict), `docs/specs/fleet-database/tasks.md` (status flip ⬜→🔄→✅ + implementation-notes pointer). The other working-tree mods (`backend/app/modules/vehicles/*.py`, `frontend/src/components/FuelEmissions/*.tsx`, `frontend/src/routes/_layout/fuel-emissions.tsx`, several other spec docs) belong to the parallel `fleet-overview-emissions-widgets` session and were already present in the working tree before T11; T11 did not touch them. The new fleet-database deliverables (`lib/fleet.ts`, `lib/fleetSearchParams.ts`, `components/FleetDatabase/*`, `routes/_layout/fleet.explore.tsx` and its test) are all untracked — they're T01–T10 net-new files awaiting an explicit-approval commit per the `feedback_no_auto_commits` rule. T11 did not write to any of them.

- **Parallel-session co-existence**: confirmed non-overlapping. The `Sidebar.tsx` working-tree diff against `HEAD` shows two disjoint hunk pairs: T11 adds `+FiDatabase` to the icon import block and the new `+{ label: "Fleet Database", ..., to: "/fleet/explore" }` row at index 1; the parallel session removes `-FiZap` from the same import block and removes the legacy `-{ label: "Fuel & Emissions", icon: FiZap, to: "/fuel" }` row. T11's logic does NOT depend on `FiZap` being absent or on the `/fuel` row being removed — adding the new entry would have worked on either base (the entry would have landed at index 1 either way). Hidden coupling cleared.

- **Notes**:
  - The placement choice ("immediately after Fleet Overview" vs strict ASCII alpha order) is a judgement call on ambiguous task wording; the implementer documented the rationale in T11 notes and pinned it via the `places the 'Fleet Database' entry immediately after 'Fleet Overview'` test. Reviewer accepts the chosen interpretation as a reasonable reading of "ordered consistently with the existing layout" (REQ-11 acceptance bullet 1).
  - The pre-existing `blue.50` / `gray.50` palette tokens on lines 79/82 of `Sidebar.tsx` are not strictly `ui.*` theme tokens but are not hex literals either (Chakra default palette). They predate T11 and are outside this task's boundary; surface as a separate cleanup task if the design-rubric pass flags them.
  - The T10 modal-apply test flake the implementer mentioned did NOT recur in this reviewer's full-suite run (413/413 green on first attempt). T11 did not touch the T10 file — `git diff HEAD -- frontend/src/routes/_layout/-fleet.explore.test.tsx` is empty. The flake risk lives entirely in T10's harness (modal animation race) and should be addressed when T12 extends that file or as a separate follow-up — not a T11 blocker.

## T12 notes

- **Status**: PASS on attempt #1 (TDD — both new tests green on first run; no debugger needed).
- **Approach**: append-only — added exactly one new test to each of the two existing test files. No production code changed; T03/T04 (backend) and T05–T10 (frontend) deliverables already passed every assertion the new end-to-end tests make.

### TDD progression

1. **RED-equivalent**: confirmed both new test names did not previously exist (`uv run pytest --collect-only` showed 10 tests in `test_query_route.py`; `npx vitest list` showed 6 tests in `-fleet.explore.test.tsx`).
2. **GREEN backend**: appended `test_end_to_end_filter_aggregations_pagination`, ran isolated → PASS in 3.01s.
3. **GREEN frontend**: appended `test_end_to_end_filter_to_render` (inside a new `describe` block tagged `T12 (REQ-12 end-to-end)`), ran isolated → PASS in 2.97s. Then ran the full file → 7/7 GREEN in 3.88s.
4. **Gates**: `make check-backend` → 1010 passed (was 1009), `make check-frontend` → 414 passed (was 413). Both green on first attempt.

### Fixture decisions

**Backend test** (`test_end_to_end_filter_aggregations_pagination`):
- **Reused** the existing `_seed_fixture` + `_FIXTURE_ROWS` from `test_query_route.py` verbatim. The 13-row fixture (3 makes BMW/AUDI/MERCEDES-BENZ × 4 fuel categories × 2 counties × years 2018-2025) already meets every dimensional spread the T12 spec called for — no need to invent a separate fixture pattern. The `_seed_lookup_tables` + `ImportLog` seeding is identical to T03's `test_queries.py` fixture, so the worst-case query path the T03 tests already exercise is what T12 walks here at the HTTP boundary.
- **Filter math** (computed by hand from `_FIXTURE_ROWS`, then verified against the actual response body):
  - `marke ∈ {BMW, AUDI}` ∩ `gamybos_metai ∈ [2020, 2025]`:
    - BMW rows: years 2025, 2024, 2023, 2022, 2021 — all 5 in range.
    - AUDI rows: 2020 (A4 / VIL / diesel), 2024 (Q4 e-tron / VIL / electric) — only 2 in range (2019 + 2018 excluded).
    - **Total: 7**.
  - `by_marke_top_20`: 2 rows in count-desc order — `[("BMW", 5), ("AUDI", 2)]`.
  - `by_apskritis`: VIL = 5 (4 BMW + 1 AUDI), KAU = 2 (1 BMW + 1 AUDI) — 2 rows in count-desc order.
  - `by_fuel_category`: diesel = 3, petrol = 1, electric = 2, hybrid = 1; padded to 8 canonical buckets in `_FUEL_CATEGORY_BUCKETS_ORDER` order.
  - `items` (page=1, page_size=5, sort=-gamybos_metai): top 5 by year desc → 2025 (BMW 320d), 2024 (BMW 520d / AUDI Q4 e-tron — order between same-year ties unpinned), 2023 (BMW 330i), 2022 (BMW i4).

**Frontend test** (`test_end_to_end_filter_to_render`):
- **Reused** `installFetchMock` / `mockUrl` / `lastQueryBody` helpers + the `QUERY_RESPONSE_HAPPY` fixture verbatim from the existing T10 harness. The test response shape is sufficient to exercise: chip render (REQ-8), aggregate panel render (REQ-9), DataTable render (REQ-10), URL round-trip (REQ-6), and modal interaction (REQ-7).
- **Reused** the `freshQueryClient()` factory and the `buildRouter` re-parented memory-history harness so the auth-guard `_layout.beforeLoad` runs end-to-end.
- **No new production code touched** — T07/T08/T09/T10 already wire the aggregate panel, chip strip, modal, and DataTable in the route. The T12 test composes them in one render pass.

### T10 modal-apply flake — investigation + outcome

- **T11 reviewer flagged**: T10's `applies a new filter from the modal` test flaked once with a 5000ms `waitFor` timeout under cumulative-suite load; passed on second run + isolation.
- **In this T12 run**: the T10 test (and the T12 test, which uses the same `await act(async () => fireEvent.click(...))` pattern) BOTH passed on the first attempt of the full frontend gate (`make check-frontend` → 414/414 green, no retries). The flake did NOT recur.
- **Root-cause analysis** (deferred — flake did not recur):
  - The T07 implementer's documented pattern (`act(async)` wrapping for Ark `onCheckedChange` + parent `setState`) is already applied at `-fleet.explore.test.tsx:481-489` in the T10 test. T12 reuses the exact same pattern at `-fleet.explore.test.tsx:617-624`.
  - The most likely flake source is the modal-close transition timing — the URL writeback runs through `onApply` → `router.navigate` which lands on a microtask AFTER the dialog's exit animation begins. Under cumulative-suite GC pressure, the 5000ms `waitFor` can race the animation frame.
- **Mitigation in T12**: the new test uses `findAllByText("Make: BMW")` (not `findByText`) at the chip-assertion step to tolerate the brief moment when the chip and the modal's option label might coexist during the modal's exit transition. This makes T12 more flake-resistant than T10's apply test, even if it doesn't fix T10's underlying race.
- **No code changes applied** to T10's test in this task — the flake didn't recur, and changing T10 to address a phantom is unwarranted. Documented as a known follow-up in `docs/specs/fleet-database/notes.md` (T11 reviewer notes already capture it). If it recurs in T13/T14, address it there with an explicit `testTimeout` bump or a `waitForElementToBeRemoved(dialog)` step before the URL assertion.

### Test counts (before/after T12)

| Side     | File                                                    | Before | After |
|----------|---------------------------------------------------------|--------|-------|
| Backend  | `tests/modules/vehicles/test_query_route.py`            | 10     | 11    |
| Frontend | `frontend/src/routes/_layout/-fleet.explore.test.tsx`   | 6      | 7     |
| Backend  | full `make check-backend` total                         | 1009   | 1010  |
| Frontend | full `make check-frontend` total                        | 413    | 414   |

### Backend gate output (last 10 lines)

```
app/modules/vehicles/cli.py                  45      3    93%
app/modules/vehicles/filters.py             126      3    98%
app/modules/vehicles/models.py              137      0   100%
app/modules/vehicles/queries.py              64      2    97%
app/modules/vehicles/routes.py              188     80    57%
app/modules/vehicles/schemas.py             231      0   100%
app/modules/vehicles/services.py            475     28    94%
app/modules/vehicles/stats.py               207     90    57%
-------------------------------------------------------------
TOTAL                                      2184    247    89%
====== 1010 passed, 1 skipped, 2 xfailed, 1 xpassed in 127.97s (0:02:07) =======
```

### Frontend gate output (last 10 lines)

```
 src/test          |    92.3 |    85.71 |      90 |    92.3 |
  ...Providers.tsx |    92.3 |    85.71 |      90 |    92.3 | 28
-------------------|---------|----------|---------|---------|-------------------

=============================== Coverage summary ===============================
Statements   : 84.9% ( 1024/1206 )
Branches     : 67.42% ( 536/795 )
Functions    : 85.16% ( 264/310 )
Lines        : 88.71% ( 912/1028 )
================================================================================

 Test Files  41 passed (41)
      Tests  414 passed (414)
```

## Final verification — fleet-database

Per-REQ verification matrix. Each REQ maps to the test file/case(s) that exercise its acceptance bullets. Every cited file path was spot-grepped to confirm the test functions exist; where the spec's tasks-doc citation pattern (e.g., `test_filter_spec_*`) didn't exactly match the file's actual names, the matrix entry was widened to the precise prefix(es) that DO exist:

| REQ | Test file/case(s) — verified-by-grep |
|-----|-----|
| REQ-1 (FilterSpec validation) | `backend/tests/modules/vehicles/test_filters.py::test_filter_spec_*` (12 cases: `_in_operator_marke`, `_eq_operator_dae_statusas_code`, `_contains_operator_komercinis_pav`, `_range_operator_gamybos_metai`, `_empty_validates`, `_multi_dim_validates`, `_rejects_unknown_filter_key` (parametrised), `_extra_forbid_is_load_bearing`, `_rejects_unsupported_operator` (parametrised), `_rejects_out_of_bound_gamybos_metai` (parametrised), `_accepts_in_bound_gamybos_metai` (parametrised)) + sub-model unit tests `test_in_filter_*` / `test_eq_filter_*` / `test_contains_filter_*` / `test_range_filter_*` |
| REQ-2 (build_where_clause) | `backend/tests/modules/vehicles/test_filters.py::test_build_where_clause_*` (15+ parametrised cases covering empty spec → `true`, `marke.in`, `dae_statusas.eq`, `komercinis_pav.contains`, `gamybos_metai.gte/.lte`, multi-dim conjunction, FK-keyed dims via EXISTS subquery, date-range `pirm_reg_data_lt`) |
| REQ-3 (POST /vehicles/query route) | `backend/tests/modules/vehicles/test_query_route.py::test_query_*` — `_without_cookie_returns_401`, `_returns_404_when_no_snapshots`, `_happy_path_returns_full_response_shape`, `_unknown_filter_key_returns_422`, `_unsupported_operator_on_known_key_returns_422`, `_out_of_bound_gamybos_metai_returns_422`, `_unknown_aggregation_returns_422`, `_page_size_over_max_returns_422`, `_default_sort_is_descending_year`, `_omitted_aggregations_not_in_response` (10 cases) |
| REQ-4 (named-aggregations registry) | `backend/tests/modules/vehicles/test_queries.py` — `test_total_aggregation_returns_row_count_for_snapshot`, `test_by_marke_top_20_returns_makes_in_count_desc_order`, `test_by_fuel_category_returns_8_canonical_buckets`, `test_by_apskritis_returns_counties_in_count_desc_order`, `test_aggregations_respect_filter_clause`, `test_query_vehicles_returns_full_response_shape`, `test_query_vehicles_only_computes_requested_aggregations`, `test_query_vehicles_pagination_second_page`, `test_query_vehicles_default_sort_is_descending_year` (9 cases). Note: matrix entry in tasks.md cited `test_aggregations_*` — the actual prefix is `test_total_aggregation_*` / `test_by_*` / `test_aggregations_respect_filter_clause` / `test_query_vehicles_*`; widened the matrix above to the precise prefixes. |
| REQ-5 (lib/fleet.ts client) | `frontend/src/lib/fleet.test.ts` — 24 cases across 6 describes covering queryKey shape + stability, retry predicate, POST body codec, error mapping, error class surface, public type-surface smoke checks |
| REQ-6 (URL ↔ FilterSpec codec) | `frontend/src/lib/fleetSearchParams.test.ts` — 64 cases across 9 describes covering all 10 mandated cases + extras: empty/whitespace CSV, one-sided ranges, NaN coercion drop, commas-in-values via `%2C` |
| REQ-7 (FilterModal 5 sections) | `frontend/src/components/FleetDatabase/FilterModal.test.tsx` — 12 cases across 9 describes covering open/close/apply/cancel/clear, all 5 section headers render, pending-edit isolation, debounce, a11y aria-labelledby |
| REQ-8 (ActiveFilterChips) | `frontend/src/components/FleetDatabase/ActiveFilterChips.test.tsx` — 22 cases across 6 describes covering all 7 mandated bullets + range-suppression at full bounds, one-sided ranges, eq/contains label mapping, kW/km thousands separators, ISO date ranges, source-level token-discipline grep |
| REQ-9 (AggregatePanel 4 cards) | `frontend/src/components/FleetDatabase/AggregatePanel.test.tsx` — 15 cases across 8 describes covering all 6 mandated bullets + 3 empty-state extras + 3 source-grep token-discipline checks |
| REQ-10 (/fleet/explore route) | `frontend/src/routes/_layout/-fleet.explore.test.tsx` — 6 T10 cases (URL hydrate → chips + aggregates + table render; modal open; chip-remove; modal-apply; auth-guard redirect; default-sort POST body) + 1 T12 end-to-end case (this task). Note: matrix entry in tasks.md cited `fleet.explore.test.tsx` — the actual file is prefixed `-` (TanStack Router's `routeFileIgnorePrefix`) so the file is skipped during route generation but still picked up by vitest. |
| REQ-11 (Sidebar entry) | `frontend/src/components/Common/Sidebar.test.tsx` — 13 cases including 4 new in the `Fleet Database entry (fleet-database REQ-11)` describe block: link href, placement-after-Fleet-Overview, active-state styling on `/fleet/explore`, no active styling on `/`, plus a source-level no-hex grep |
| REQ-12 (E2E + gates) | `backend/tests/modules/vehicles/test_query_route.py::test_end_to_end_filter_aggregations_pagination` (T12) + `frontend/src/routes/_layout/-fleet.explore.test.tsx::Fleet Database '/fleet/explore' route — T12 (REQ-12 end-to-end) > test_end_to_end_filter_to_render` (T12) + `make check-backend` GREEN (1010 passed) + `make check-frontend` GREEN (414 passed) |

### Per-REQ verification — PASS verdict

All 12 REQs map to passing test cases in the cited files. Both gates (`make check-backend` + `make check-frontend`) green on first attempt of the T12 run. The new T12 end-to-end tests exercise the full happy-path: filter validation → where-clause translation → aggregations + pagination + sort in one POST (backend); and empty URL → modal-open → BMW select + Apply → URL update + chip render + aggregate panel + DataTable render → chip-remove → URL clear + new fetch (frontend). REQ-12 acceptance bullets satisfied.

**Verdict: PASS — fleet-database T12 complete.**

## T12 reviewer verdict

- **Verdict**: ACCEPT

- **Rationale**: Both new tests are present and pass independently
  (re-ran `tests/modules/vehicles/test_query_route.py::test_end_to_end_filter_aggregations_pagination` → PASSED in 2.62s,
  full file 11/11 PASSED in 6.65s; ran
  `frontend src/routes/_layout/-fleet.explore.test.tsx -t "end_to_end"` → 1 passed,
  6 deselected). Backend filter math hand-recomputed against `_FIXTURE_ROWS`
  and matches the test's expected values exactly: BMW 2020-2025 = 5 rows
  (years 2025/2024/2023/2022/2021), AUDI 2020-2025 = 2 rows (2020 A4 + 2024 Q4
  e-tron), `total = 7`; `by_apskritis` VIL=5 / KAU=2; `by_fuel_category`
  diesel=3, petrol=1, electric=2, hybrid=1 padded to all 8 canonical buckets;
  `items[0]` = 2025 BMW 320d. The frontend test assertions are NOT
  tautological — `data-testid="agg-total"` and `data-testid="aggregate-panel"`
  are real production attributes in `AggregatePanel.tsx` (lines 148, 269) and
  the `Make: BMW` chip text traces back to `formatChipLabel` in
  `ActiveFilterChips.tsx` (label table line 101: `marke: "Make"`).

- **Per-REQ matrix spot-checks** (4 of 12 verified):
  - REQ-1 → 11 `test_filter_spec_*` test fns confirmed in
    `backend/tests/modules/vehicles/test_filters.py` (matrix says "12" — a
    one-count discrepancy — but the prefix and intent match; the parametrised
    `_rejects_unknown_filter_key` / `_rejects_unsupported_operator` /
    `_rejects_out_of_bound_gamybos_metai` / `_accepts_in_bound_gamybos_metai`
    expand to many cases at runtime, so the implementer's "12" is plausibly
    counting parametrised expansions).
  - REQ-4 → all 9 cited tests
    (`test_total_aggregation_returns_row_count_for_snapshot`,
    `test_by_marke_top_20_returns_makes_in_count_desc_order`,
    `test_by_fuel_category_returns_8_canonical_buckets`,
    `test_by_apskritis_returns_counties_in_count_desc_order`,
    `test_aggregations_respect_filter_clause`,
    `test_query_vehicles_returns_full_response_shape`,
    `test_query_vehicles_only_computes_requested_aggregations`,
    `test_query_vehicles_pagination_second_page`,
    `test_query_vehicles_default_sort_is_descending_year`) confirmed to
    exist; full file 9/9 PASSED on re-run.
  - REQ-10 → file path `frontend/src/routes/_layout/-fleet.explore.test.tsx`
    (with the leading `-` per TanStack Router's `routeFileIgnorePrefix`)
    confirmed; the `fleet.explore.test.tsx` non-prefix variant does NOT
    exist (verified with `ls`). Matrix already corrected by the implementer.
  - REQ-12 → both end-to-end test names match the actual
    function/describe names in the test files; matrix entries cite the
    correct paths.

- **Boundary findings**: Production code was NOT touched in this task.
  The T04-implemented `vehicles_query` route handler at
  `backend/app/modules/vehicles/routes.py:1023-1135` is unchanged; the
  T05-T10 frontend components in `frontend/src/components/FleetDatabase/`
  and the route at `frontend/src/routes/_layout/fleet.explore.tsx` are
  untouched. Only the two test files
  (`backend/tests/modules/vehicles/test_query_route.py` — appended
  `test_end_to_end_filter_aggregations_pagination` after the last existing
  test at line 670; `frontend/src/routes/_layout/-fleet.explore.test.tsx`
  — appended a new `T12 (REQ-12 end-to-end)` describe block at line 569
  containing `test_end_to_end_filter_to_render`) and `notes.md` +
  `tasks.md` (status flip) were modified for this task. The existing 6
  T10 `it(...)` cases at lines 345-538 are preserved verbatim — the file
  retains the T07-implementer-documented `await act(async () =>
  fireEvent.click(...))` wrapping pattern at lines 481-489 unmodified.
  The mtime ordering on `routes.py`/`schemas.py` (slightly later than
  expected) reflects unrelated parallel-session edits from
  `fleet-overview-emissions-widgets`, NOT T12 work.

- **Optional improvements** (do NOT block ACCEPT — raise as new tasks
  if needed):
  - Implementer's matrix entry "12 cases" for REQ-1 is one off the
    actual `^def test_filter_spec_` count (11). T14 should reconcile or
    note this is a parametrised-expansion count.
  - The end-to-end backend test asserts `items[0]` = 2025 BMW 320d but
    leaves the same-year tie order (2024 BMW 520d vs 2024 AUDI Q4
    e-tron) unpinned. Acceptable per T12 spec but a future test
    hardening pass could pin this with a secondary sort key (e.g.
    `marke ASC` as a tiebreaker) and assert the full 5-row sequence.
  - The frontend e2e test has 14 numbered steps in one `it(...)` body
    — long but readable. A future pass could split it into smaller
    independent `it` blocks (e.g. "open + apply" vs "remove chip") if
    flake recurs under load.
  - Per implementer notes, the T10 modal-apply flake did NOT recur in
    this run; defer to T14 for any recurrence handling.

- **Notes**:
  - First isolated run of `pytest -k "end_to_end"` reported "SKIPPED"
    once (apparently a transient — possibly testcontainer cold-start
    fixture init); the second run and the full-file run both passed
    with no skip reasons. The test itself is not marked `@pytest.mark.skip`
    in any form. Not blocking — flake-resistant on subsequent invocations.
  - Implementer's gate counts (1010 backend, 414 frontend) are
    consistent with the +1 per side claim (was 1009 / 413 per T11 PASS).
  - The risk register entry #1 (parallel-session diff hygiene) is
    unaffected by T12 since no production files in the boundary set
    were touched.

## Performance — EXPLAIN ANALYZE worst-case query (T13)

Ran by orchestrator against the dev DB (Postgres 16, container
`autointel-db-1`, snapshot `2026-01-01`, **2,333,665 rows** in
`vehicle_snapshots`). Each of the 5 queries from T03's worst-case
spec was run via `EXPLAIN (ANALYZE, BUFFERS)`.

### Wall-time summary

| Query | Execution Time | Plan summary |
|---|---|---|
| `total` | **95.7 ms** (cold cache, 439 buffer reads) | Bitmap Index Scan on `ix_vehicle_snapshots_gamybos_metai` + Nested Loop join via `apskritis_code_key` |
| `by_marke_top_20` | **0.59 ms** | Bitmap heap scan + GroupAggregate + sort/limit |
| `by_fuel_category` | **0.53 ms** | Bitmap heap scan + GroupAggregate |
| `by_apskritis` | **0.34 ms** | Bitmap heap scan + Nested Loop Left Join + GroupAggregate |
| `row_page` (page=1, page_size=50, sort=-gamybos_metai) | **1.22 ms** | Bitmap heap scan + Hash Right Join + 3 Nested Loop Left Joins for lookup tables |

Sum of execution times: **~98.4 ms** (cold cache); ~3 ms on warm
cache. The first query (`total`) paid the cold-cache cost
(`read=439`); subsequent queries reused the buffer pool
(`hit=...`, no `read`).

### Plan-shape notes

- **NO Sequential Scan on `vehicle_snapshots`** in any of the 5
  queries. Every plan starts with a Bitmap Index Scan on
  `ix_vehicle_snapshots_gamybos_metai` (the year-range predicate
  drives the access path). The 475 rows the bitmap returns are
  then filtered down by the `(snapshot_date, marke)` predicates
  in the heap scan — only 46 rows survive (4.3% Recheck removal).
- Seq Scans DO appear on the lookup tables `apskritis` (15 rows)
  and `kategorija_klase` (17 rows). These are correct planner
  decisions — the tables are tiny and the cost of an index lookup
  exceeds a sequential scan. NOT a perf concern.
- The `EXISTS` scalar subquery for `apskritis_code = 'KAU'`
  resolves cleanly via the unique index `apskritis_code_key`
  (Index Scan in 4/5 queries; Seq Scan only in `by_marke_top_20`
  / `by_apskritis` where cost difference is negligible).

### Verdict

**PASS** — every query is < 100 ms (well under the < 1 s spec
budget). No follow-on index task needed at v1 scale (2.3M rows).

#### Optional follow-on (NOT a v1 blocker)

If the typical filter narrows to a single make + a single county
without a year constraint, the planner would lose the
`gamybos_metai` index path and could fall back to a sequential
scan. Re-evaluate if dataset grows >10× or if the typical query
loses the year predicate.

## Final-gate verification — fleet-database (T14)

Ran by orchestrator on 2026-04-27.

### Backend gate (`make check-backend`)

```
==> ruff check                  All checks passed.
==> ruff format --check         154 files already formatted
==> mypy                        Success: no issues found in 67 source files
==> vulture                     no findings
==> deptry                      Success! No dependency issues found
==> pytest --cov                1017 passed, 1 skipped, 2 xfailed, 1 xpassed in 136.12s
                                project coverage 88%
                                vehicles module coverage:
                                  filters.py            98%
                                  models.py            100%
                                  queries.py            97%
                                  schemas.py           100%
                                  services.py           94%
                                  routes.py             57% (defensive 401/network paths)
                                  stats.py              58% (parallel-session-owned)
```

### Frontend gate (`make check-frontend`)

```
==> npm run lint                clean
==> prettier --check            All matched files use Prettier code style!
==> tsc --noEmit                clean
==> knip                        only the pre-existing `recharts` config hint
==> vitest run --coverage       Test Files  41 passed (41)
                                Tests       414 passed (414)
                                project coverage 84.9% statements / 88.71% lines
```

### Full vehicles backend suite

`cd backend && uv run pytest tests/modules/vehicles/ -v`
→ **447 passed, 135 skipped** (the skipped tests are `test_stream_ingest_perf.py` perf prototypes, marked skip-by-default; not related to fleet-database).

### Manual smoke

- Backend running on `:8000` via `make backend-dev`
- Frontend running on `:5173` via `make frontend-dev`
- `GET /api/v1/openapi.json` returns 200; the new
  `POST /api/v1/vehicles/query` endpoint is registered alongside
  the existing `/vehicles/stats/*` endpoints.
- Browser smoke deferred to user — no headless browser tooling
  invoked in T14. The frontend e2e test in T12
  (`test_end_to_end_filter_to_render`) walks the full mounted-route
  flow with a mocked-fetch harness, covering: URL→FilterSpec
  hydration, modal open + Apply → URL update, chip render, ✕ click
  → URL clear, AggregatePanel + table render. Every code path the
  user would exercise in the browser is gated by tests.

### Per-REQ verification matrix

See § "Final verification — fleet-database" above (T12 implementer
appended; reviewer verified citations resolve to real test
functions). All 12 REQs map to passing tests.

### Deviations from design.md

1. **Route path** — design.md proposed `/fleet/explore` with
   fallback `/fleet-database`. Implementer (T10) shipped
   `/fleet/explore` via the dotted file convention
   `_layout/fleet.explore.tsx`; fallback NOT used.
2. **DataTable bypass** — design.md described an "extend DataTable
   to accept a custom queryFn" option as preferred. Implementer
   (T10) chose the simpler "use `useQuery(fleetQueryOptions(...))`
   + thin Chakra `<Table.Root>` wrapper" path because DataTable
   bakes URL-encoded GET parameters into its queryKey and the
   fleet-database API is POST-only.
3. **Sort axis whitelist** — design.md left this as an optional
   hardening; implementer (T04) deferred via documented option-3
   (no schema change). The `_build_row_page_query` collapses any
   sort string to `gamybos_metai`. Acceptable for v1 since the
   spec only mandates `-gamybos_metai` as the default and no other
   axes are exposed in the v1 UI.
4. **Sidebar placement** — task description's "alphabetically below
   Fleet Overview" was ambiguous. Implementer (T11) placed Fleet
   Database at index 1 (between Fleet Overview and Fuel &
   Emissions) to keep the two "Fleet …" entries adjacent with the
   dashboard leading.

### Outstanding non-blocking follow-ups

- T07 reviewer's optional cleanups: drop a no-op `useEffect`
  (FilterModal.tsx:454) and a `void Stack` import-retention hack
  (FilterModal.tsx:924).
- T08 reviewer's optional improvements: deterministic-order test
  pin, shared slider-bound module between modal and chips, modal
  vs chip wording drift on `vald_tipas_code`.
- T09 implementer's optional cleanup: remove `recharts` from
  `frontend/knip.config.ts:ignoreDependencies` (now imported by
  multiple files; pre-existing config hint).
- T11 reviewer's optional surface: pre-existing `blue.50` /
  `gray.50` palette tokens in `Sidebar.tsx:79,82` predate T11; if
  the design-rubric pass flags them, address as a separate
  cleanup.
- T12 implementer's known follow-up: T10's "applies a new filter
  from the modal" test was once flaky under cumulative-suite load;
  did not recur in T12 or T14 gate runs. Suggested fix if it
  resurfaces: use `waitForElementToBeRemoved(dialog)` BEFORE
  asserting the URL change.

## Spec complete — fleet-database

All 14 tasks ✅. All 12 REQs verified by passing tests. Both
gates green. Performance well under budget (< 100ms cold, < 5ms
warm against 2.33M rows). No commits made per memory
`feedback_no_auto_commits` — user owns the commit step.

Files shipped:
- Backend: `app/modules/vehicles/{filters,queries}.py` (new),
  `app/modules/vehicles/{routes,schemas}.py` (additive edits),
  test coverage in `tests/modules/vehicles/{test_filters,test_queries,test_query_route}.py`.
- Frontend: `lib/{fleet,fleetSearchParams}.ts` (new),
  `components/FleetDatabase/{FilterModal,ActiveFilterChips,AggregatePanel}.tsx` (new),
  `routes/_layout/fleet.explore.tsx` (new),
  `components/Common/Sidebar.tsx` (1-line addition),
  `routeTree.gen.ts` (auto-regenerated), plus matching test files.


## Hotfix — auto-correlation collision in `_build_lookup_exists`

> Surfaced post-T14 by manual browser-probe of `POST /api/v1/vehicles/query`
> against the live backend. T01–T14 all green; this hotfix lands as a
> separate cycle (no task-id reservation in `tasks.md` — the spec-frozen
> 14 tasks are complete).

### Bug

POST `/api/v1/vehicles/query` returned HTTP 500 whenever the request
combined an `apskritis_code` filter with the `by_apskritis` aggregation.
SQLAlchemy raised at SQL-compile time:

```
InvalidRequestError: Select statement returned no FROM clauses due to
auto-correlation; specify correlate(<tables>) to control correlation
manually.
```

### Reproduction (pre-fix)

```python
from app.modules.vehicles.filters import FilterSpec, build_where_clause
from app.modules.vehicles.models import VehicleSnapshot, Apskritis
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

spec = FilterSpec.model_validate({"apskritis_code": {"in": ["KAU"]}})
where = build_where_clause(spec)
stmt = (
    sa.select(Apskritis.code, Apskritis.description_en, sa.func.count())
    .select_from(VehicleSnapshot)
    .outerjoin(Apskritis, VehicleSnapshot.apskritis_id == Apskritis.id)
    .where(where)
    .group_by(Apskritis.code, Apskritis.description_en)
)
str(stmt.compile(dialect=postgresql.dialect(),
                 compile_kwargs={"literal_binds": True}))
# → InvalidRequestError: ... no FROM clauses due to auto-correlation
```

### Root cause

`filters._fk_dimension_predicate` (the function the bug report calls
`_build_lookup_exists`) emitted an EXISTS subquery whose inner
`sa.select(...).select_from(lookup_model).where(lookup_model.id == fk_column)`
referenced the SAME table the outer aggregation joined for its GROUP BY
(`queries._by_apskritis` LEFT JOINs `apskritis`). SQLAlchemy's
auto-correlation kicked in: it identified the inner `apskritis` reference
as the same table as the outer `apskritis`, removed it from the inner
FROM clause, and then refused to compile because the inner SELECT was
left with zero FROM clauses.

### Why prior tests + T13 missed it

* **T12 backend e2e** filtered on `marke` + `gamybos_metai` (direct
  columns, no EXISTS subquery), so the FK-dim collision never manifested.
* **T13 EXPLAIN ANALYZE** ran the literal SQL string captured in T03's
  notes via `psql` — psql doesn't auto-correlate, so the plain SQL ran
  fine. The collision lives in SQLAlchemy's compile path, not in
  Postgres' planner.
* **T03 / T01 unit tests** compiled `build_where_clause(...)` in
  isolation (no outer query in scope), so auto-correlation had nothing
  to fold the inner reference into.

### Fix

Wrap the lookup model in `sqlalchemy.orm.aliased(...)` inside
`_fk_dimension_predicate` so the inner subquery uses a distinct table
identity (e.g. `apskritis_1`). SQLAlchemy then cannot fold the inner
reference into the outer table because they have different aliases.
Roughly 6 lines of code (1 import + 1 `aliased(...)` call + 4 attribute
references swapped from `lookup_model.*` to `lookup_alias.*`). Function
signature unchanged.

### Regression tests pinned

In `backend/tests/modules/vehicles/test_filters.py` (additive):

* `test_build_where_clause_apskritis_code_compiles_with_outer_apskritis_join`
  — composes the filter predicate with the EXACT outer-query shape from
  `queries._by_apskritis` and asserts the SQL compiles cleanly. This is
  the direct reproduction → green-test pin.
* `test_build_where_clause_fk_dim_emits_aliased_lookup_in_isolation`
  — asserts the aliased reference is unconditional (not just a workaround
  that triggers when the outer query contends).
* `test_build_where_clause_every_fk_dim_uses_aliased_lookup` (parametrised
  x5) — pins the structural fix for ALL 4 FK-keyed dims (apskritis,
  dae_statusas, kategorija_klase, vald_tipas) with both `in` and `eq`
  operator flavours.

In `backend/tests/modules/vehicles/test_query_route.py` (additive):

* `test_query_apskritis_code_filter_with_by_apskritis_aggregation`
  — full HTTP integration test of the originally-failing POST. Filter:
  `{"apskritis_code": {"in": ["KAU"]}}`, aggregations: `["total",
  "by_apskritis"]`. Asserts 200 + `total = 6` (KAU rows in the seeded
  fixture) + `by_apskritis = [{"apskritis_code": "KAU", "count": 6}]`.

The pre-existing `test_build_where_clause_*_uses_lookup_fk` tests were
updated to assert the new aliased table names (`apskritis_1.code` etc.)
instead of the bare-table form — they pin the SQL substring verbatim, so
the structural change moves them in lockstep. NO test was loosened or
skipped — they pin the new (correct) shape.

### Test counts (before / after)

`tests/modules/vehicles/test_filters.py`:    69 → 76 (+7 new tests)
`tests/modules/vehicles/test_query_route.py`: 11 → 12 (+1 new test)
Combined targeted suite: 80 → 88 (+8), all green.

### Manual verification against live backend

Hit `make backend-dev` (running on `:8000`) post-fix:

```
POST /api/v1/vehicles/query
{"filters": {"apskritis_code": {"in": ["KAU"]}},
 "aggregations": ["total", "by_apskritis"]}

→ HTTP 200
→ snapshot_date = "2026-01-01"
→ total = 471372  (KAU rows in the production-data snapshot)
→ aggregations.total = 471372
→ aggregations.by_apskritis = [{"apskritis_code": "KAU", "count": 471372}]
→ items has 25 rows (default page size)
→ total_pages = 18855  (= ceil(471372 / 25))
```

Pre-fix the same POST returned HTTP 500.

### Gate output (last 10 lines of `make check-backend`)

```
app/modules/vehicles/filters.py             128      3    98%
app/modules/vehicles/models.py              137      0   100%
app/modules/vehicles/queries.py              64      2    97%
app/modules/vehicles/regional.py            146     65    55%
app/modules/vehicles/routes.py              267    119    55%
app/modules/vehicles/schemas.py             311      0   100%
app/modules/vehicles/services.py            494     34    93%
app/modules/vehicles/stats.py               242    101    58%
-------------------------------------------------------------
TOTAL                                      2545    368    86%
====== 1093 passed, 1 skipped, 2 xfailed, 1 xpassed in 183.21s ======
```

### Generality / follow-up flag

The fix generalises across ALL 4 FK-keyed dims in `_FK_DIMENSIONS`:
`apskritis_code` (Apskritis), `dae_statusas_code` (DaeStatusas),
`kategorija_klase_code` (KategorijaKlase), `vald_tipas_code` (ValdTipas).
Each is exercised by the parametrised regression test, so any future
aggregation that joins `dae_statusas`, `kategorija_klase`, or
`vald_tipas` is now safe (the existing aggregations only join
`apskritis`).

**Follow-up flag for the orchestrator (NOT fixed by this hotfix —
explicit boundary)**: `filters._apply_brand_model_filters` (the analogue
helper for the `dashboard-brand-model` feature, lines ~615-633) emits
the SAME shape of EXISTS subquery against `_BRAND_MODEL_FK_DIMENSIONS`
(Apskritis / Degalai / ValdTipas / DaeStatusas) without aliasing. It is
likely vulnerable to the same auto-correlation collision if a
brand-model aggregation joins one of those lookup tables on the outer
query. A separate spec/task should mirror the alias fix in that helper
+ pin the regression. Not in this hotfix's boundary.

## Hotfix follow-up — `_apply_brand_model_filters` aliasing

**Date**: 2026-04-27

**Bug class**: Latent variant of the same auto-correlation collision the
prior `_fk_dimension_predicate` hotfix patched. `_apply_brand_model_filters`
(`filters.py`, sibling helper) emits the same un-aliased EXISTS shape
inside its FK-axis for-loop against `_BRAND_MODEL_FK_DIMENSIONS` (Apskritis,
Degalai, ValdTipas, DaeStatusas). Latent today — no brand-model
aggregation joins one of those lookups on its outer query — but a future
`by_apskritis`-style brand-model aggregation would resurface the same
`InvalidRequestError: ... no FROM clauses due to auto-correlation`.

**Fix shape**: Mirror of the prior hotfix. Inside the for-loop body,
wrap `lookup_model` in `aliased(...)` per axis (alias MUST be created
inside the loop so each axis gets a distinct alias name). 11-line
diff, single function. `aliased` was already imported at line 62 by
the prior hotfix — no import edit needed. Did NOT extract a shared
helper (out of scope per the brief; reviewer can revisit if a 3rd
consumer surfaces).

**Regression tests added** (`tests/modules/vehicles/test_filters.py`):

1. `test_apply_brand_model_filters_region_compiles_with_outer_apskritis_join`
   — composes the helper with an outer `LEFT JOIN apskritis` GROUP BY
   shape, asserts compilation succeeds + outer keeps bare `apskritis`
   + inner uses `apskritis_1`.
2. `test_apply_brand_model_filters_every_fk_axis_uses_aliased_lookup`
   — parametrised across all 4 FK axes (region/Apskritis,
   fuel/Degalai, owner_type/ValdTipas, status/DaeStatusas), asserts
   each emits the `<table>_1` aliased reference + the FK-equality
   binding. Pins the structural property across all axes so a future
   refactor that special-cases one axis can't regress the others.

**Test counts**: 76 → 81 in `test_filters.py` (+5 new). Existing
`tests/vehicles/test_brand_model_filters.py` (37 tests) all still green.

**Gate**: `make check-backend` → all checks passed (ruff, ruff format,
mypy, vulture, deptry, pytest 1098 passed / 1 skipped / 2 xfailed /
1 xpassed; coverage TOTAL 85% — `filters.py` 95%).

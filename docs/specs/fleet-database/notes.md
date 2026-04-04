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

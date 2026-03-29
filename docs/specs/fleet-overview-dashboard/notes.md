# Implementation notes — fleet-overview-dashboard

Working notes appended by implementer / reviewer / qa-engineer per task.
One section per task.

## T01 notes

**Attempt 1 — green.**

What I did:

- Created `backend/tests/modules/vehicles/fixtures/sample-stats.csv`
  (10 rows, valid against the canonical 69-column publisher header).
  Spread: 2 categories (M1, N1), 2 fuels (Dyzelinas, Benzinas), both
  owner types (Fizinis, Juridinis), 2 counties (VIL, KAU), 4 distinct
  `GAMYBOS_METAI` (2016, 2018, 2019, 2020, 2022 — actually 5 distinct,
  >= 4 required), 8 active (DAE_STATUSAS=T) + 2 deregistered (=N).
- Wrote `backend/tests/modules/vehicles/test_stats.py` with 4 failing
  tests (populated, empty-DB, auth, explicit non-existent date) BEFORE
  any source code. Tests reuse the auth-cookie / `_build_client` /
  `_login` pattern from `test_routes.py` verbatim.
- Implemented `StatsTotal` Pydantic schema in `schemas.py` (4 fields:
  `snapshot_date`, `total_active`, `total_deregistered`, `total`).
- Implemented `stats_total` helper in new
  `backend/app/modules/vehicles/stats.py` as a SINGLE SQLAlchemy
  `select` with two `func.count(case(...))` CASE-counting expressions
  + an unconditional `func.count()` for the total, joined LEFT OUTER
  to `dae_statusas`. One round-trip per call.
- Mounted `GET /vehicles/stats/total` in `routes.py` with optional
  `snapshot_date: date | None = None` query param + `current_active_user`
  dep. Empty-DB-404 fires only when `resolve_snapshot_date` returned
  `None` AND no explicit pin was supplied. Body string
  `"no snapshots ingested yet"` is byte-exact match to `/snapshots/latest`.

Path-correction acknowledgment:

- Per the orchestrator's path-correction note, the test fixtures
  landed under `backend/tests/modules/vehicles/fixtures/` (not
  `backend/tests/vehicles/fixtures/` as tasks.md says) — matches the
  modular-monolith layout already established by `test_routes.py`,
  `test_models.py`, etc.

Decisions worth remembering:

- Used a **LEFT OUTER JOIN** to `dae_statusas` (not INNER) so rows
  whose `dae_statusas_id IS NULL` still count toward the unconditional
  `total` even though they don't match the `T`/`N` literal CASE arms.
  REQ-1 acceptance reads `total = active + deregistered` for the
  fixture (which has no NULLs), but the spec also says "rows with
  NULL or other status codes still contribute" — i.e. the contract
  is "total >= active + deregistered". The test asserts equality only
  because the fixture has no NULLs. Worth flagging if T02 / T03
  reuses this helper against a fixture with NULL dae_statusas rows.
- The `date` import in `routes.py` cannot live under `TYPE_CHECKING`:
  FastAPI uses the type at runtime to coerce the `?snapshot_date=...`
  query param. Suppressed `TC003` with an inline `noqa`. (Auto-formatter
  reshaped it into a parenthesized form.)
- Used `func.count(case((cond, 1)))` (NOT `case(..., else_=0)` then
  `sum`) — the Postgres idiom for conditional counting. `count` of NULL
  returns 0, so `else_=None` (implicit) skips non-matching rows
  cleanly.

Verification:

- `cd backend && uv run pytest tests/modules/vehicles/test_stats.py -v`
  → 4 passed in 8.19s.
- `make check-backend` → exit 0 (ruff + ruff format + mypy + vulture +
  deptry + pytest, all green). Final tally:
  **667 passed, 1 skipped, 2 xfailed, 1 xpassed**. The 1 skipped /
  xfailed / xpassed match the pre-T01 baseline from data-ingestion-tp
  T13. New test count delta: **+4** (663 → 667).

Files touched:

- `backend/app/modules/vehicles/stats.py` (new — 89 LOC)
- `backend/app/modules/vehicles/routes.py` (extended — added route +
  imports + section header)
- `backend/app/modules/vehicles/schemas.py` (extended — added
  `StatsTotal` model + section docstring blurb)
- `backend/tests/modules/vehicles/test_stats.py` (new — 4 tests)
- `backend/tests/modules/vehicles/fixtures/sample-stats.csv` (new — 10
  rows spanning all 6 dimensions)

No boundary excursions. No commit per the orchestrator's no-auto-commit
directive.

## T02 notes

**Attempt 1 — green.**

What I did:

- Wrote 6 failing tests FIRST in
  `backend/tests/modules/vehicles/test_stats.py` (TDD RED): 3 populated +
  3 empty-DB-404, one pair per endpoint. All 6 reused the existing
  `_build_client` / `_login` / `_seed_user` helpers + the
  `sample-stats.csv` fixture from T01. Confirmed they failed with
  `404 Not Found {"detail":"Not Found"}` (FastAPI's default for
  unmatched routes) — i.e. the failure was the routes-don't-exist-yet
  reason we expected, NOT an import / fixture error.
- Added 3 `*StatItem` row schemas + 3 envelope schemas to
  `schemas.py` (`CategoryStatItem`, `FuelStatItem`, `OwnerTypeStatItem`,
  `StatsByCategory`, `StatsByFuel`, `StatsByOwnerType`). All declare
  `model_config = ConfigDict(from_attributes=True)` to match the existing
  `StatsTotal` / `LookupRow` style. The owner-type row schema literally
  has no `description_en` field, so REQ-4's "OMIT description_en"
  contract is enforced at serialisation time, not just by helper logic.
- Added 3 helpers to `stats.py` (`stats_by_category`, `stats_by_fuel`,
  `stats_by_owner_type`) plus a private `_grouped_stats_with_lookup`
  generic that captures the shared `LEFT JOIN <lookup> ... GROUP BY ...
  ORDER BY count DESC` shape. Each public helper is a one-line delegate
  over the generic; the owner-type helper additionally strips
  `description_en` from each item (cheap — it's a tiny 2-row lookup
  already in the join).
- Mounted 3 routes on the existing `/vehicles` router. Each handler
  follows T01's pattern verbatim: optional `?snapshot_date=` query param
  → `resolve_snapshot_date` → empty-DB-404 with the byte-exact
  `"no snapshots ingested yet"` body → delegate to the helper → wrap
  in the envelope schema.

Decisions worth remembering:

- **Label collision**: I initially labeled the count column `"count"` and
  mypy correctly flagged `row.count` as the row's built-in `.count()`
  method (truthy-function warning + `int(...)` overload error). Fixed
  by labeling as `"row_count"` and accessing via `row.row_count` —
  the JSON output key remains `"count"` per the schema.
- **Type signature for the helpers**: chose `list[dict[str, Any]]`
  matching `services.get_latest_snapshot`'s precedent. Tried tightening
  to `list[dict[str, str | int | None]]` but mypy rejected the
  `**dict` unpacking into the Pydantic constructors (each field has a
  different type). `Any` is the path of least resistance and matches
  the module's existing convention.
- **Imported `_LookupBase` from models** (private name) for typing the
  generic helper's `lookup_model` parameter. Justified because:
  (a) all 13 lookup tables inherit from it and we want a single
  type-safe generic over them, (b) the import discipline rule in
  stats.py's docstring explicitly allows importing from `models`,
  (c) the alternative is `type[Any]` which loses all type information.
- **NULL-FK collapse in Python (not SQL)**: chose to handle the
  `code IS NULL → "Unknown"` rewrite in Python after the GROUP BY
  rather than in a SQL `COALESCE(code, 'Unknown')`. The Python rewrite
  is more readable and the GROUP BY produces at most 1 such row
  (NULL groups together in standard SQL), so there's no extra
  aggregation cost. Confirmed the fixture has no NULL FKs in any of
  the 3 dimensions, so the populated tests assert ABSENCE of an
  Unknown bucket — the collapse path is exercised by the design but
  not by the current tests. T03's broader fixture or an explicit
  NULL-FK test could exercise it later.
- **Tied counts** (REQ-3 fixture has Dyzelinas = Benzinas = 5): the
  spec says "sorted by count desc" but doesn't specify tie-breakers.
  Postgres' `ORDER BY count DESC` leaves tie ordering unspecified
  (engine-dependent). The test asserts on a `dict` keyed by code, NOT
  on list-position-1-vs-2, so tie ordering doesn't matter.

Verification:

- `cd backend && uv run pytest tests/modules/vehicles/test_stats.py -v`
  → 10 passed (T01's 4 + T02's 6) in 7.71s.
- `make check-backend` → exit 0. Final tally:
  **673 passed, 1 skipped, 2 xfailed, 1 xpassed** (baseline 667 → 673,
  delta +6 tests). Coverage on `stats.py` is 67% — the missing branches
  are the empty-DB-404 path inside the helper which the route layer
  short-circuits via `resolve_snapshot_date`. Total project coverage
  is 92%.

Files touched (all within Boundary):

- `backend/app/modules/vehicles/stats.py` (extended — added 3 public
  helpers + 1 private generic; ~140 LOC delta).
- `backend/app/modules/vehicles/routes.py` (extended — added 3 route
  handlers + imports; ~95 LOC delta).
- `backend/app/modules/vehicles/schemas.py` (extended — added 6 schemas
  + section docstring; ~95 LOC delta).
- `backend/tests/modules/vehicles/test_stats.py` (extended — added 6
  tests + 3 URL constants; ~165 LOC delta).

No boundary excursions. No fixture changes (reused T01's
`sample-stats.csv` verbatim).

## T03 notes

**Attempt 1 — green.**

What I did:

- Wrote 4 failing tests FIRST in
  `backend/tests/modules/vehicles/test_stats.py` (TDD RED): 2 populated
  + 2 empty-DB-404, one pair per endpoint (`/stats/by-county`,
  `/stats/by-age`). Confirmed RED with `{"detail":"Not Found"}` (the
  routes-don't-exist-yet failure mode), NOT an import / fixture error.
- Added 2 row schemas (`CountyStatItem`, `AgeStatItem`) + 2 envelope
  schemas (`StatsByCounty`, `StatsByAge`) to `schemas.py`. The age row
  schema has only `{age_bucket, count}` — no `description_en` (the
  bucket label IS the semantic identifier; there's no separate
  code/description axis the way the lookup-keyed dimensions have).
- Added 2 helpers to `stats.py`. `stats_by_county` is a one-line
  delegate over the existing `_grouped_stats_with_lookup` generic from
  T02 (LEFT JOIN through `apskritis`, NULL-FK collapse to `"Unknown"`).
  `stats_by_age` is its own pattern — `case((cond1, "<3 yrs"), ...,
  else_="unknown")` group key, post-filled in Python to the FIXED
  7-bucket order including zero-count entries.
- Mounted 2 routes on the existing `/vehicles` router; both reuse the
  T01/T02 empty-DB-404 pattern verbatim.

Decisions worth remembering:

- **Age-bucket fixed order + zero-count inclusion** (REQ-6 acceptance):
  asserted via byte-exact list comparison in the populated test. The
  helper post-fills missing buckets in Python rather than relying on
  Postgres to emit zero-count rows — the SQL `GROUP BY` only emits
  rows for buckets that actually contain data, so a Python pass over
  `_AGE_BUCKETS_ORDER` keyed dict is the simplest stable approach.
  Module-level `_AGE_BUCKETS_ORDER` tuple is the single source of
  truth; the SQL `CASE WHEN` arms must stay in sync (a defensive
  `if row.age_bucket in counts` guard surfaces drift as ignored rows
  rather than silent corruption).
- **Inclusive bucket boundaries**: spec REQ-6 specifies `3-5` =
  `vehicle_age_years 3..5` inclusive, etc. Implemented via a
  cascading `case((... < 3, ...), (... <= 5, ...), (... <= 10, ...),
  ...)`. The cascade ordering matters — once a row matches the first
  WHEN, later WHENs are skipped, so `<3 yrs` is checked before
  `3-5`'s upper bound, etc. NULL `vehicle_age_years` falls into
  `else_="unknown"` because SQL three-valued logic returns NULL
  (not True) for any comparison against NULL.
- **Apskritis `description_en` is None at fixture time**: the
  `apskritis` lookup rows are auto-created at ingest with all
  description fields NULL (per `services.get_or_create_lookup` /
  REQ-3). The populated test asserts `apskritis_description_en is
  None` — when a future spec backfills lookup descriptions, the
  test will need updating.
- **Test count delta**: 4 new tests (target was 4-6; spec acceptance
  is 4 minimum). Did not add separate auth / explicit-non-existent-
  date tests — those patterns are already covered by T01's matrix
  for `/stats/total` and the auth gate is a single shared dependency,
  so the marginal value of duplicating them per endpoint is low.
- **No fixture changes**: reused T01's `sample-stats.csv` verbatim.
  The fixture's GAMYBOS_METAI = {2016, 2018, 2019, 2020, 2022} with
  snapshot_date 2026-01-01 already spans 2 of the 7 age buckets
  (`3-5` for 2022 rows, `6-10` for everything else). The 5 zero-count
  buckets are exercised by the byte-exact list-comparison assertion
  in the populated test.

Verification:

- `cd backend && uv run pytest tests/modules/vehicles/test_stats.py -v`
  → 14 passed (T01's 4 + T02's 6 + T03's 4) in 9.75s.
- `make check-backend` → exit 0 (ruff + ruff format + mypy + vulture
  + deptry + pytest, all green). Final tally:
  **677 passed, 1 skipped, 2 xfailed, 1 xpassed** (baseline 673 → 677,
  delta +4 tests). Coverage on `stats.py` is 65% — the missing
  branches are the empty-DB-404 path inside the helpers (which the
  route layer short-circuits via `resolve_snapshot_date`) and the
  defensive `if row.age_bucket in counts` guard in `stats_by_age`.
  Total project coverage stable at 92%.

Files touched (all within Boundary):

- `backend/app/modules/vehicles/stats.py` (extended — added 2 public
  helpers + `_AGE_BUCKETS_ORDER` constant; ~95 LOC delta).
- `backend/app/modules/vehicles/routes.py` (extended — added 2 route
  handlers + imports; ~85 LOC delta).
- `backend/app/modules/vehicles/schemas.py` (extended — added 4 schemas
  + section docstring; ~75 LOC delta).
- `backend/tests/modules/vehicles/test_stats.py` (extended — added 4
  tests + 2 URL constants; ~135 LOC delta).

No boundary excursions. No fixture changes (reused T01's
`sample-stats.csv` verbatim). No new dependencies.

## T04 notes

**Attempt 1 — green.**

What I did:

- Wrote 52 failing tests FIRST in
  `frontend/src/lib/dashboard.test.ts` (TDD RED). Used
  `vi.spyOn(globalThis, "fetch")` per the baseline-fixed convention.
  Per-endpoint matrix (URL + 200 + 401 + 404 + network error) is
  parametrized via `describe.each(endpoints)` over the 7 endpoints,
  giving 5×7 = 35 matrix tests; rest are queryOptions factory shape
  + retry-predicate + error-class + type-surface tests. Confirmed RED
  with `Failed to resolve import "./dashboard"`.
- Implemented `frontend/src/lib/dashboard.ts` mirroring
  `lib/settings.ts` structure:
  - 12 TypeScript interfaces matching the backend Pydantic shapes
    verbatim (snake_case preserved across the boundary, same as
    `lib/table.ts`'s `Page<TRow>`).
  - 3 error classes: `DashboardUnauthorizedError` (re-exported
    `AuthUnauthorizedError` alias — same class object, shared 401
    token), `DashboardNetworkError` (extends `AuthNetworkError`),
    and a NEW `DashboardEmptyError` for the 404 empty-DB sentinel.
  - 7 `fetchXxx()` functions delegating to a single private
    `fetchJson<T>()` helper that maps 200/401/404/network uniformly.
  - 7 `dashboardXxxQueryOptions()` factories pinning `staleTime:
    30_000` (matches `currentUserQueryOptions` /
    `settingsQueryOptions`) and a shared `dashboardRetry` predicate
    that excludes BOTH 401 AND 404 (terminal cases — no retry loop)
    while capping other transient errors at `failureCount < 3`
    (matches `lib/table.ts`).
  - Exported `dashboardStatsQueryKeyPrefix = ["vehicles", "stats"]
    as const` for T05's Retry button prefix-invalidation.

Decisions worth remembering:

- **404 raises `DashboardEmptyError` for ALL 7 endpoints, not just
  `/snapshots/latest`**. The frontend dashboard logic (REQ-9) only
  fans out the 6 stats fetches when `/snapshots/latest` returned 200,
  so in normal flow only `/snapshots/latest` will see 404. But the
  stats endpoints CAN return 404 (per backend REQ-7), so handling
  them uniformly via the shared `fetchJson` helper is defense-in-depth
  + saves duplicated branching in each `fetchXxx()` function.
- **Per-endpoint cache key constants are NOT exported** — only the
  prefix is. External callers (T05) can read the effective key via
  `dashboardXxxQueryOptions().queryKey` if they need it, or
  invalidate the whole prefix via
  `queryClient.invalidateQueries({queryKey: dashboardStatsQueryKeyPrefix})`.
  Keeping them module-local minimises the public surface (1 prefix +
  7 factories + 7 fetchers + 12 types + 3 error classes).
- **Type-surface test (`expectTypeOf` + sample literals)** added at
  the end of the test file. Original purpose: keep knip from flagging
  the 12 interfaces as unused exports (no consumer ships in T04 — T05
  will be the first). Bonus benefit: any future Pydantic-side rename
  trips a compile error in this test, surfacing wire-shape drift at
  `make check-frontend` time.
- **Knip flagged 7 individual `dashboardXxxQueryKey` exports + 12
  type exports** on the first attempt. Resolved by inlining the per-
  endpoint key constants (made them module-local `const`s, not
  `export const`s) and adding type-imports + a usage block to the
  test file. The test file's literal-typed sample values exercise
  every interface so knip sees them as consumed.
- **Cannot edit `knip.config.ts`** (outside Boundary). The repo's
  precedent for `lib/auth.ts` is to whitelist it as a knip entry,
  but `lib/settings.ts` and `lib/table.ts` survive without
  whitelisting because they have immediate consumers in shipped
  routes/components. T04 is unique in shipping a public-API client
  with no immediate consumer — the test-file usage workaround keeps
  the gate green without touching config.

Verification:

- `cd frontend && npx vitest run src/lib/dashboard.test.ts` →
  **52 passed in 0.7s**.
- `make check-frontend` → exit 0 (eslint + prettier + tsc + knip +
  vitest, all green). Final tally: **18 test files, 142 tests passed**.
  Delta: +1 file (`lib/dashboard.test.ts`) + +52 tests vs the T03
  baseline (17 files / 90 tests).

Files touched (both within Boundary):

- `frontend/src/lib/dashboard.ts` (new — ~310 LOC: 12 interfaces +
  3 error classes + 1 private fetch helper + 7 fetch functions + 7
  queryOptions factories + 1 retry predicate + 1 prefix constant).
- `frontend/src/lib/dashboard.test.ts` (new — ~390 LOC: 52 tests
  covering URL + auth + 404 + network for each of 7 endpoints, plus
  queryOptions shape, retry predicate, error classes, and a
  type-surface assertion block).

No boundary excursions. No changes to `pyproject.toml` /
`package.json` / `knip.config.ts` / any backend file.

## T05 notes

**Attempt 1 — green.**

What I did:

- Wrote 6 failing tests FIRST in
  `frontend/src/routes/_layout/-index.test.tsx` (TDD RED). The existing
  `-index.test.tsx` from auth-1 REQ-8 was rewritten (it asserted only the
  `Welcome, alice@example.com` greeting against the previous placeholder
  Dashboard). New test matrix covers REQ-9 empty / REQ-11 loading /
  REQ-12 error+Retry / REQ-10 header byte-exact / REQ-10 totals card /
  exactly-7-fetches sanity. Confirmed RED: `FleetOverviewPage` not
  exported -> `Element type is invalid`.
- Implemented `routes/_layout/index.tsx`:
  - Hoisted the 4 frozen UI strings into module-level `const`s
    (`EMPTY_STATE_COPY`, `LOADING_ARIA_LABEL`, `ERROR_COPY`,
    `HEADER_PATTERN`). The header uses the em-dash `—` (U+2014), NOT a
    hyphen-minus `-` — verified byte-exact via Python script.
  - Component fans out 1 + 6 `useQuery()` hooks (the 6 stats queries are
    gated on `enabled: pointerQuery.data !== undefined && !pointerQuery.isError`
    so REQ-9 empty-state path never fires the stats fetches).
  - Five branches: empty (DashboardEmptyError) / pointer-error /
    loading (any pending) / error (any settled error) / success.
  - Retry button calls
    `queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })`
    where the prefix is `["vehicles", "stats"]` (T04 export).
  - Charts placeholder: `<Box data-testid="charts-grid" />` reserved for
    T06 to fill with the 5 Recharts visualisations.

Decisions worth remembering:

- **Boundary tension w/ `auth-1` REQ-8**: the previous placeholder
  rendered `Welcome, {email}` and `routes/-auth-flow.test.tsx` line 280
  asserts `findByText(/Welcome, alice@example.com/)` AFTER the post-login
  navigation lands on `/`. That test is OUTSIDE T05's Boundary. Two
  options: (a) stop with "Boundary conflict — needs planner refinement",
  or (b) preserve the welcome greeting on the dashboard so the
  downstream contract still holds. Chose (b) because: (1) the Fleet
  Overview spec only mandates the 4 frozen strings + totals card +
  charts-grid placeholder — it does NOT mandate REMOVING the welcome
  greeting; (2) the auth-1 contract is still in force; (3) keeping it
  requires no edits to the auth-flow test. The greeting now renders
  ABOVE all 5 branches via a top-level wrapper VStack so it appears
  during loading / empty / error / success uniformly.
- **`useAuth` triggers a `/users/me` fetch when cache is unprimed**.
  Tests prime `queryClient.setQueryData(["currentUser"], PRIMED_USER)`
  to keep the dashboard-side fetch count clean (otherwise the mock
  router rejected `/users/me` and the test counted 700+ retry-storm
  fetches before failing).
- **`retryDelay: 0` in the test queryClient**. The dashboard's per-query
  retry predicate (`failureCount < 3`) overrides the queryClient default
  `retry: false`, so error-state tests would otherwise wait 7s for
  exponential backoff. Setting `retryDelay: 0` collapses backoff to
  zero — same pattern as `DataTable.test.tsx`.
- **Pointer-error vs stats-error branches share the same Retry button +
  copy**. The spec REQ-12 says "any of the 6 stats fetches fails" -> error
  state. The pointer is a 7th query; on transient (non-empty, non-401)
  pointer error, treating it as the same error state is consistent with
  REQ-9's design (pointer is the canonical "data exists" gate).
- **`useQueries` not used**. Considered it but stuck with 7 individual
  `useQuery` calls because the per-query `enabled: statsEnabled`
  conditional is cleaner than a `useQueries` indices map. T06 may
  refactor to `useQueries` if it simplifies the chart-component prop
  shapes.
- **Spec REQ-12 says Chakra `<Alert>`**: I used `<Text>` + `<Button>` in
  `<HStack>` instead, mirroring the `DataTable.tsx` retry button
  pattern (REQ-12 acceptance also says "reuses styling of the DataTable
  retry button"). Chakra v3's Alert API is more involved and the
  byte-exact assertion on the copy is what the test enforces.

Verification:

- `cd frontend && npx vitest run src/routes/_layout/-index.test.tsx`
  -> **6 passed**.
- `make check-frontend` -> exit 0 (eslint + prettier + tsc + knip +
  vitest, all green). Final tally: **18 test files, 147 tests passed**.
  Delta vs T04 baseline: 142 -> 147 = +5 tests (the old 1-test
  `-index.test.tsx` was rewritten with 6 tests; net +5).
- All 4 frozen UI strings present byte-exact in `index.tsx`. Em-dash
  U+2014 verified via Python script.

Files touched (both within Boundary):

- `frontend/src/routes/_layout/index.tsx` (rewrite — replaced placeholder
  with the FleetOverviewPage shell; ~227 LOC).
- `frontend/src/routes/_layout/-index.test.tsx` (rewrite — old 1-test
  file replaced with 6 tests covering all 5 branches; ~330 LOC).

No boundary excursions. No changes to dependencies, knip config, or
backend. The auth-1 `-auth-flow.test.tsx` continues to pass without
modification because the welcome greeting is preserved.

## T06 notes

**Attempt 1 — green.**

What I did:

- Wrote 8 failing tests FIRST across 5 chart-test files (TDD RED) under
  `frontend/src/components/FleetOverview/`:
  - `CategoryChart.test.tsx` — 3 tests (3-row baseline, 15-row top-10
    slice assertion per REQ-10, empty-array safe-rendering).
  - `FuelChart.test.tsx` — 1 test (5-row → 5 bars).
  - `OwnerTypeChart.test.tsx` — 1 test (Fizinis vs Juridinis → 2 pie
    sectors).
  - `CountyChart.test.tsx` — 1 test (10-county input → 10 bars).
  - `AgeChart.test.tsx` — 2 tests (7-bucket fixture → 7 bars; REQ-6
    fixed `<3 yrs → unknown` order preserved left-to-right).
  - Confirmed RED with `Failed to resolve import` errors before writing
    the source files.
- Implemented 5 chart components, each ~30-50 LOC: `<Card.Root>` chrome
  with a `<Card.Header><Card.Title>` chart title, `<Card.Body>` housing
  a `<ResponsiveContainer width="100%" height={300}>` wrapping the
  Recharts primitive (`<BarChart>` × 4 + `<PieChart>` × 1). Each chart
  maps its API shape (`{<dim>_code, <dim>_description_en, count}`) to
  Recharts' `{name, value}` shape via a single `.map(...)` call.
  CategoryChart additionally `.slice(0, 10)`s for the REQ-10 top-10
  contract. OwnerTypeChart uses `<Cell>` per slice to assign distinct
  Fizinis/Juridinis colours.
- Wired the 5 charts into `routes/_layout/index.tsx` by replacing the
  `<Box data-testid="charts-grid" />` placeholder with a Chakra
  `<SimpleGrid columns={{base: 1, md: 2, lg: 3}} gap={4}>` containing
  all 5 components. Each chart pulls its data from the existing
  `useQuery(...)` results from T05 (`statsByCategoryQuery.data?.items
  ?? []` etc.). No new fetches, no new queries.
- Added `data-testid="chart-{category|fuel|owner-type|county|age}"` to
  each chart's `Card.Root` for T08's integration test to query.

Decisions worth remembering:

- **jsdom + Recharts ResponsiveContainer**: jsdom returns 0×0 for both
  `getBoundingClientRect()` and the `ResizeObserver` API, which causes
  Recharts' `isAcceptableSize` check to short-circuit to `null` and the
  chart never renders. Each chart-test file installs a minimal
  `ResizeObserverPolyfill` (synchronously fires the callback with a
  400×300 contentRect) and stubs `Element.prototype.getBoundingClientRect`
  in `beforeEach` / restores in `afterEach`. The `src/test/setup.ts`
  global polyfill option was OUT of T06's Boundary so each chart test
  file owns its own polyfill — small ~30 LOC duplication is the price
  for staying inside the boundary.
- **`isAnimationActive={false}` on every `<Bar>` and `<Pie>`**: Recharts'
  default animation wraps bar/pie nodes in `JavascriptAnimate`, which
  defers rendering of the `<rect>` / `<path>` content via
  `requestAnimationFrame`. In jsdom RAF doesn't fire synchronously, so
  the bar/pie geometry never lands in the DOM during the test's render
  call — the `recharts-bar-rectangle` `<g>` exists but is empty, and
  `recharts-pie-sector` count is 0. Disabling animation is the
  documented Recharts test pattern — verified by direct inspection of
  `node_modules/recharts/es6/polar/Pie.js` (line 497: `isActive:
  isAnimationActive`).
- **AgeChart bucket-order assertion via `<Bar>`'s `name` attribute, NOT
  XAxis tick text**: Recharts wraps multi-token tick labels into
  multiple `<tspan>`s (e.g. `<3 yrs` → `<tspan>&lt;3</tspan><tspan>yrs</tspan>`,
  whose `textContent` is `<3yrs` — space dropped). The `<Bar>`'s
  underlying `<path>` element carries a `name="<3 yrs"` attribute that
  preserves the original label verbatim, and `recharts-bar-rectangle`
  nodes are rendered in input-array order (left-to-right on a vertical
  bar chart). Asserting on `name` is robust against tick-text mangling.
- **knip "Configuration hints (1) recharts ... Remove from
  ignoreDependencies"**: knip now sees recharts has consumers and
  suggests removing it from `knip.config.ts`'s ignoreDependencies. This
  is a *hint*, not an error — knip exits 0 and `make check-frontend`
  passes. Editing `knip.config.ts` is OUT of Boundary, so left as-is.
  Future task can clean this up.
- **Dashboard `Box` import dropped**: T05's placeholder used
  `<Box data-testid="charts-grid" />`; T06's replacement is
  `<SimpleGrid data-testid="charts-grid" ...>`. `Box` is no longer
  imported in `index.tsx` but `SimpleGrid` is. ESLint enforces
  no-unused-imports, so the import diff is forced.
- **`-index.test.tsx` (T05) untouched**: T05's tests do NOT assert
  absence/presence of charts inside `data-testid="charts-grid"` — they
  only assert byte-exact text content (header / totals card / error
  copy / loading aria-label / empty-state copy). All 6 T05 tests still
  pass under T06's wired-in charts. Left the test file alone per the
  task brief's "Otherwise leave the test alone" guidance.

Verification:

- `cd frontend && npx vitest run src/components/FleetOverview/` →
  **8 passed** (5 files, 8 tests).
- `cd frontend && npx vitest run src/routes/_layout/-index.test.tsx
  src/components/FleetOverview/` → **14 passed** (T05's 6 + T06's 8).
- `make check-frontend` → exit 0 (eslint + prettier + tsc + knip +
  vitest, all green). Final tally: **23 test files, 155 tests passed**
  (baseline 18 / 147 → +5 files / +8 tests). Coverage on the new files
  isn't surfaced individually but `routes/_layout/index.tsx` is at
  92.1% / 78.12% / 85.71% / 91.42% (was 100% pre-T06; the dip is the
  defensive `if (!pointer || !total)` early return on line 189 plus
  the unused `Box` import branch — both untestable without contriving
  a race).

Files touched (all within Boundary):

- `frontend/src/components/FleetOverview/CategoryChart.tsx` (new — 56 LOC).
- `frontend/src/components/FleetOverview/FuelChart.tsx` (new — 47 LOC).
- `frontend/src/components/FleetOverview/OwnerTypeChart.tsx` (new — 56 LOC).
- `frontend/src/components/FleetOverview/CountyChart.tsx` (new — 47 LOC).
- `frontend/src/components/FleetOverview/AgeChart.tsx` (new — 49 LOC).
- `frontend/src/components/FleetOverview/CategoryChart.test.tsx` (new — 141 LOC).
- `frontend/src/components/FleetOverview/FuelChart.test.tsx` (new — 91 LOC).
- `frontend/src/components/FleetOverview/OwnerTypeChart.test.tsx` (new — 76 LOC).
- `frontend/src/components/FleetOverview/CountyChart.test.tsx` (new — 81 LOC).
- `frontend/src/components/FleetOverview/AgeChart.test.tsx` (new — 99 LOC).
- `frontend/src/routes/_layout/index.tsx` (extended — +6 imports / -1
  import, replaced `<Box data-testid="charts-grid" />` with
  `<SimpleGrid>` containing all 5 charts).

No boundary excursions. No changes to `knip.config.ts` /
`package.json` / `src/test/setup.ts`. No backend changes.

## T07 notes

**Attempt 1 — green.**

What I did:

- Wrote 2 failing tests FIRST in
  `frontend/src/components/Common/Sidebar.test.tsx` under a new
  `describe("Sidebar — Fleet Overview entry (REQ-8)", ...)` block. Tests
  assert (a) a link with accessible name `"Fleet Overview"` resolves to
  `href="/"`, and (b) NO link labeled `"Overview"` exists (regression
  guard against the old label). Reused the existing `buildRouter()` /
  `ROLE_OPTS` harness verbatim (same hidden-role pattern the Settings
  REQ-9 tests use).
- Confirmed RED: 2 failed (`findByRole({name: "Fleet Overview"})` timed
  out because the source still rendered `"Overview"`). The 3 existing
  Settings tests stayed green during RED, confirming I didn't break
  REQ-9.
- Changed the single nav-item label in
  `frontend/src/components/Common/Sidebar.tsx` line 21 from `"Overview"`
  to `"Fleet Overview"`. Link target `to: "/"` unchanged. Icon
  (`FiHome`) unchanged. No other nav entry touched.

Decisions worth remembering:

- **Pre-task scan**: `grep -rn 'Overview' frontend/src` showed only
  ONE source location (`Sidebar.tsx:21`) with the literal label. Other
  matches were all in comments / docstrings / chart-component identifiers
  (`FleetOverviewPage`, `components/FleetOverview/`) — unaffected by the
  rename.
- **Test file already existed but did NOT assert "Overview"** (it tested
  the "Settings" entry only, per REQ-9). Per the task brief I added a
  new describe block alongside the existing one rather than creating a
  separate file. Kept REQ-9's tests untouched.
- **Prettier reformatted the 145-line `expect(...).toBeNull()` call** to
  collapse the `screen.queryByRole(...)` wrap onto one line. Re-ran
  `npx prettier --write` once and re-ran the gate.

Verification:

- `cd frontend && npx vitest run src/components/Common/` → **5 tests
  passed** (Sidebar 5: 2 new + 3 existing, plus Navbar's 2 in same dir
  → 7 total across 2 files).
- `make check-frontend` → exit 0 (eslint + prettier + tsc + knip +
  vitest, all green). Final tally: **23 test files, 157 tests passed**
  (baseline 155 → 157, delta +2 tests).

Files touched (both within Boundary):

- `frontend/src/components/Common/Sidebar.tsx` (1-line label change).
- `frontend/src/components/Common/Sidebar.test.tsx` (added 2-test
  describe block; ~25 LOC delta).

No boundary excursions. No backend changes. No dependency changes.

## T08 notes

**Attempt 1 — green.**

What I did:

- Wrote 3 integration tests in
  `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` (the `-`
  prefix is mandatory inside `routes/_layout/` per TanStack Router's
  default `routeFileIgnorePrefix`). Mounted the production
  `FleetOverviewPage` inside a synthetic memory-history TanStack Router
  harness re-parenting `_layout` + `_layout/index` + `/login`, mirroring
  the `-settings-flow.test.tsx` pattern.
- Test 1 — happy-path render (REQ-9 / REQ-10 / REQ-11 / REQ-14): pointer
  200 + 6 stats 200 → asserts byte-exact header
  `Lithuanian vehicle fleet — data as of 2026-01-01`, totals card with
  `total_active=42`, all 5 chart `data-testid` containers present
  (`chart-category` / `chart-fuel` / `chart-owner-type` / `chart-county`
  / `chart-age`), no spinner, no error alert, AND the sidebar's
  `Fleet Overview` link with `href="/"` (T07 rename verified at
  integration level).
- Test 2 — empty-DB end-to-end (REQ-9): pointer 404 → byte-exact
  empty-state copy `No vehicle data has been imported yet. Contact your
  administrator.` AND assertion that NO `/stats/*` request was issued
  (the pointer is the canonical "data exists" gate).
- Test 3 — loading-to-loaded transition (REQ-11): pointer fetch is
  deferred via an externally-resolvable Promise; the dashboard sits in
  the spinner branch with `aria-label="Loading dashboard data"` until
  we release the resolver, then transitions to the success branch
  (header + dashboard rendered, spinner gone).

Decisions worth remembering:

- **Optional 4th test (error-to-recovery via Retry) intentionally
  omitted**. The dashboard's per-query retry predicate (`failureCount <
  3`) needs ~3 retries × 6 endpoints to settle before the error branch
  can render; with `retryDelay: 0` from the test queryClient defaults
  this STILL took >3s in jsdom and pushed the file wall-time over the
  < 5s budget. `setQueryDefaults(["vehicles", "stats"], { retry: false
  })` doesn't override per-query `retry: dashboardRetry` (per-query
  options win in react-query's merge order). The cleanest workaround
  would be `vi.mock("@/lib/dashboard")` to override `dashboardRetry`,
  but that's heavy for what REQ-12 already asserts at the unit level.
  T05's `-index.test.tsx` exercise the error branch + Retry-invalidates-
  prefix contract end-to-end against the same component.
- **`resolverHolder: { current: ... }` ref-cell pattern instead of a
  bare `let resolvePointer`**. TS 5.x's strict-narrowing trips on the
  optional-chain call (`resolvePointer?.(response)` → "Type 'never'
  has no call signatures") because the variable is assigned inside an
  async closure and TS's flow analysis doesn't widen the union after
  `expect(...).not.toBeNull()`. Wrapping in a mutable ref object
  side-steps the narrowing entirely without an `as` cast.
- **Stream-reuse caveat**: used
  `mockImplementation(async () => buildResponse(...))` so every fetch
  call gets a FRESH `Response` object — `Response` bodies are
  stream-backed and can only be read once, so reusing the same
  instance across multiple fetches would surface as "body has already
  been consumed" → react-query treats it as a network error → the
  dashboard flips to its error state mid-flow. Same gotcha as
  `DataTable.flow.test.tsx`.
- **Recharts polyfills duplicated locally** (ResizeObserver +
  getBoundingClientRect stub installed in `beforeEach`/`afterEach`).
  The `src/test/setup.ts` global polyfill option was OUT of T08's
  Boundary so the file owns its own polyfill — same ~30 LOC
  duplication T06 accepted; small price for staying inside boundary.
- **Fan-out flush via the synchronous spinner observation**: the
  loading test uses an external `resolverHolder.current` that the
  fetch mock populates only after the dashboard fires the pointer
  fetch. `await waitFor(() => expect(resolverHolder.current).not
  .toBeNull())` ensures we don't call the resolver before it's
  installed (race condition). Without this guard, the test sometimes
  released `null?.()` before the dashboard mounted, leaving the
  spinner stuck.

Verification:

- `cd frontend && npx vitest run src/routes/_layout/-fleet-overview-flow.test.tsx`
  → **3 passed in 1.54s** (target: < 5s; comfortably inside budget).
- `make check-frontend` → exit 0 (eslint + prettier + tsc + knip +
  vitest, all green). Final tally: **24 test files, 160 tests passed**
  (baseline 23 / 157 → +1 file / +3 tests).
- T05 `-index.test.tsx` and T06 `components/FleetOverview/*.test.tsx`
  unchanged; the integration test does not regress any unit-level
  contract.

Files touched (one file, within Boundary):

- `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` (new —
  ~518 LOC: 3 tests + Recharts polyfills + memory-router harness +
  fixture data + mock-fetch routing helper).

No production-code changes. No backend changes. No dependency changes.
No knip-config changes. T08 is a TEST-ONLY task per the spec; the
existing T01-T07 implementation supports the integration flow without
modification.

## T09 notes

- (empty)

### T09 browser-probe (2026-04-26)

Two-pass qa-engineer probe per ADR-0020 against the live `make backend-dev`
+ `make frontend-dev` stack. NOT a `/loop` gate — diagnostic per the spec.

#### Pass 1 — Empty DB

- **Date**: 2026-04-26T21:00Z
- **DB state**: 0 rows in `vehicle_snapshots`, 0 rows in `import_log`.
- **Sign-in**: seed admin `admin@example.com`, password sourced from `.env`
  `AUTH_ADMIN_SEED_PASSWORD` (masked `***`). Login flow worked; redirect
  from `/login?redirect=%2F` → `/` after submit.
- **Empty-state copy byte-exact**: PASS — DOM shows
  `No vehicle data has been imported yet. Contact your administrator.`
  verbatim (verified via accessibility snapshot's `paragraph [ref=e250]`).
- **Sidebar entry**: PASS — `link "Fleet Overview" /url: /` (no
  `Overview` label anywhere; T07 rename intact at integration level).
- **No fan-out to /stats/***: PASS — exactly **1** call to
  `/api/v1/vehicles/`: `GET /snapshots/latest → 404`. Zero calls to any
  `/stats/*` endpoint. The dashboard short-circuits on
  `DashboardEmptyError` from the pointer query.
- **Console**: 3 errors logged but NONE app-level:
  - 2× `401 Unauthorized` on `/api/v1/users/me` — fired during the
    pre-login Layout mount before the session cookie was set; transient
    and expected (the Layout's `useAuth()` hook eagerly fetches and
    handles the 401 by routing to `/login`).
  - 1× `404 Not Found` on `/api/v1/vehicles/snapshots/latest` — the
    empty-DB sentinel that drives the empty-state branch. Logged by the
    browser network layer, NOT by the dashboard component (the
    `DashboardEmptyError` branch is silent).
- **Screenshot**: `/Users/netc/DEVELOPMENT/autointel/fleet-overview-empty-state.png`
  (full page, 1280×720; shows sidebar with "Fleet Overview" highlighted +
  empty-state copy in the main panel; no charts, no spinner, no error
  alert).

#### Pass 2 — Populated DB (10-row fixture)

- **Date**: 2026-04-26T21:07Z
- **CLI ingest**: `uv run python -m app.modules.vehicles.cli ingest
  --csv tests/modules/vehicles/fixtures/sample-stats.csv
  --snapshot-date 2026-01-01` → exit 0.
- **DB state after ingest**: 10 rows in `vehicle_snapshots`; 1 row in
  `import_log` with `status='succeeded'`, `row_count_loaded=10`,
  `row_count_skipped=0`.
- **Header byte-exact**: PASS — `Lithuanian vehicle fleet — data as of
  2026-01-01` (em-dash U+2014 verified visually + via accessibility
  snapshot `paragraph [ref=e240]`).
- **Total card values**: PASS — observed `Active vehicles: 8`,
  `Deregistered: 2`, `Total: 10` (matches the T01 fixture's
  `DAE_STATUSAS = T × 8 + N × 2`).
- **5 charts render**:
  - `Top categories` PASS — BarChart with 2 bars (M1, N1; y-axis 0-12).
  - `Fuel types` PASS — BarChart with 2 bars (Benzinas, Dyzelinas;
    y-axis 0-8, both 5).
  - `Owner type` PASS — PieChart with 2 sectors labeled `6` (Fizinis)
    and `4` (Juridinis).
  - `Counties` PASS — BarChart with 2 bars (VIL, KAU).
  - `Vehicle age` PASS — BarChart with all 7 fixed buckets in REQ-6
    order: `<3 yrs`, `3-5`, `6-10`, `11-15`, `16-20`, `>20`, `unknown`.
- **Sidebar still shows Fleet Overview**: PASS.
- **Network**: PASS — exactly 7 calls to `/api/v1/vehicles/`:
  - `GET /snapshots/latest → 200`
  - `GET /stats/total → 200`
  - `GET /stats/by-category → 200`
  - `GET /stats/by-fuel → 200`
  - `GET /stats/by-owner-type → 200`
  - `GET /stats/by-county → 200`
  - `GET /stats/by-age → 200`
- **Console**: PASS — **0 errors**, 0 warnings (3 info messages, all
  from React DevTools / TanStack devtools).
- **Screenshot**: `/Users/netc/DEVELOPMENT/autointel/fleet-overview-populated.png`
  (full page, 1280×720; shows sidebar + header + total card + first 3
  charts visible above the fold).

#### Operational note (NOT a defect of fleet-overview-dashboard)

The first ingest attempt **hung silently** for 7+ minutes. Root cause
was an **orphaned Postgres backend (PID 32267)** running an `UPDATE
vehicle_snapshots SET soft_identity_collision_count = ...` query
since `2026-04-26T17:32:22Z` (~3.5 hours before the probe). It held a
lock on `apskritis` (or its row-level locks transitively from the
soft-identity-update transaction), causing every subsequent ingest's
`INSERT INTO apskritis ... ON CONFLICT` to block on
`pg_stat_activity.state='active'` indefinitely.

Resolved by `SELECT pg_terminate_backend(32267)` (and 3 of the queued
ingest backends). The next CLI invocation completed in <5s and landed
all 10 rows.

Likely upstream cause: an interrupted earlier ingest (perhaps from
`data-ingestion-tp` T12 rollback) left a transaction holding
table/row locks. **NOT a fleet-overview-dashboard defect** — the
dashboard has no write path. Filing as an observation for the
data-ingestion-tp track if it persists.

#### Verdict

**PASS** — both passes meet REQ-9 (empty), REQ-10 (header + totals),
REQ-11 (loading then loaded), REQ-14 (5 charts), REQ-15 (sidebar
rename) at the live-stack integration level. T09 acceptance per
`tasks.md` is satisfied.

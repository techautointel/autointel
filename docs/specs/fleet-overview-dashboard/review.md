# Review log — fleet-overview-dashboard

## T01 review — 2026-04-25T22:55Z

**Verdict**: ACCEPT

**Rationale**: All four spec-required test cases (populated, empty-DB 404 byte-exact, 401 unauth, explicit non-existent date → 200 zeros) pass. The endpoint implements REQ-1 + REQ-7 contractually: single SQLAlchemy `select` with two `func.count(case(...))` arms LEFT-joined to `dae_statusas` (one DB round-trip, not three), reuses `services.resolve_snapshot_date` from data-ingestion-tp T09, and the empty-DB body string `"no snapshots ingested yet"` is byte-exact-equal to `/snapshots/latest`'s 404 detail. Targeted gates green: `pytest tests/modules/vehicles/test_stats.py -v` 4/4 passed; `ruff check` on the 4 boundary files clean; `mypy` on stats.py + routes.py + schemas.py clean.

**Verification details**:

- **Boundary**: 7 files in commit (5 within stated boundary plus notes.md / tasks.md status flip). The path correction `tests/vehicles/` → `tests/modules/vehicles/` is documented in notes.md and matches the existing modular-monolith convention (`test_routes.py`, `test_models.py`, `test_cli_ingest.py`).
- **Single query**: 1 `session.execute(stmt)` call in `stats.py`. CASE-counting arms emit a single `SELECT` with three labelled aggregates over a `LEFT OUTER JOIN`. NULL `dae_statusas_id` rows correctly count toward `total` but not toward active/deregistered.
- **Empty-DB 404 string**: `grep -F "no snapshots ingested yet"` finds exactly the same byte-exact occurrence in `routes.py` for both `/snapshots/latest` and `/stats/total` route bodies. T02–T03 can copy this literal safely.
- **Auth**: Both endpoints depend on `current_active_user`; the auth path is unmodified from the data-ingestion-tp T09/T10 baseline.
- **Pydantic schema**: `StatsTotal` (Pydantic v2, `ConfigDict(from_attributes=True)`) matches REQ-1's wire shape verbatim (`snapshot_date: date`, three int counts).
- **Fixture**: 10 data rows + 1 header in `sample-stats.csv`; spans 2 categories (M1/N1), 2 fuels, both owner types, 2 counties, 5 distinct `GAMYBOS_METAI`, 8 active + 2 deregistered. Satisfies T01 boundary spec.
- **Security**: No raw SQL string concatenation; all WHERE/JOIN clauses are SQLAlchemy expressions. No secrets/PII committed. The 10-row fixture is synthetic (non-real Lithuanian plates).
- **Style**: Module-level docstring + comment blocks explain the *why* (single-query rationale, LEFT-join NULL semantics, empty-DB-404 placement at route boundary). No commented-out code, no trailing whitespace, no dead imports.

**Observations** (no action required):

- The implementer's notes flag a sharp edge for T02/T03: the `total` field's contract is `total >= total_active + total_deregistered` (with NULL `dae_statusas_id` rows contributing to total only). The current fixture has zero NULL rows so the test asserts equality. T02/T03 should not regress this LEFT-vs-INNER-join distinction when extending `stats.py`.
- The design.md (lines 61–67) lists test path as `backend/tests/vehicles/test_stats.py`; recommend planner update design.md alongside tasks.md to cite `tests/modules/vehicles/` so T02/T03 boundaries don't re-trigger the same path-correction.

## T02 review — 2026-04-25T23:30Z

**Verdict**: ACCEPT

**Rationale**: All three endpoints (`/stats/by-category`, `/stats/by-fuel`, `/stats/by-owner-type`) implement REQ-2 / REQ-3 / REQ-4 contractually with a single shared `LEFT JOIN <lookup> + GROUP BY + ORDER BY count DESC` SQL helper (`_grouped_stats_with_lookup`); each public helper does exactly one DB round-trip. `OwnerTypeStatItem` literally declares only `vald_tipas_code` + `count` fields (no `description_en`), enforcing REQ-4's omission at Pydantic serialisation time. The byte-exact `"no snapshots ingested yet"` body now appears at 5 raise sites (one per stats endpoint plus `/snapshots/latest`) — verified via `grep -nF`. Targeted gates green: 10 stats tests pass under `pytest tests/modules/vehicles/test_stats.py -v` (4 from T01 + 6 new); `ruff check` clean on all 4 boundary files; `mypy` clean on stats.py + routes.py + schemas.py.

**Verification details**:

- **Boundary**: 6 files in commit (4 source/test files within boundary + notes.md + tasks.md status flip). No scope creep.
- **Three contracts (REQ-2/3/4)**:
  - `/stats/by-category` items shape `{kategorija_klase_code, kategorija_klase_description_en, count}` — asserted byte-exact in `test_stats_by_category_returns_per_category_counts_after_ingest` (lines 311–315).
  - `/stats/by-fuel` items shape `{degalai_code, degalai_description_en, count}` — asserted byte-exact in `test_stats_by_fuel_*` (lines 377–381).
  - `/stats/by-owner-type` items shape `{vald_tipas_code, count}` — `description_en` is OMITTED both in the `OwnerTypeStatItem` Pydantic schema (schemas.py lines 206–219) AND in the helper's projection (stats.py lines 218–220 strip the key); the test (lines 439–440) asserts `set(item.keys()) == {"vald_tipas_code", "count"}` which would fail if `description_en` leaked.
- **Single SQL query**: `grep -nE "await.*execute" stats.py` finds 2 sites total — one for T01's `stats_total` and one inside `_grouped_stats_with_lookup` (shared by all 3 T02 helpers). Each call is a single `LEFT JOIN <lookup> + GROUP BY (code, description_en) + ORDER BY desc(row_count)`. No N+1, no fan-out per row.
- **Empty-DB-404 byte-exact (REQ-7)**: `grep -nF '"no snapshots ingested yet"' routes.py` finds 5 `detail=` raise sites (lines 115, 221, 276, 303, 330) — one per of `/snapshots/latest`, `/stats/total`, `/stats/by-category`, `/stats/by-fuel`, `/stats/by-owner-type`. Byte-exact with `/snapshots/latest`. Three new empty-DB tests assert `response.json() == {"detail": "no snapshots ingested yet"}`.
- **NULL-FK collapse**: implemented in Python after the GROUP BY (stats.py lines 269–285). The `LEFT OUTER JOIN` preserves NULL-FK rows; SQL groups them under a single NULL-`code` bucket which the helper rewrites to `{<dim>_code: "Unknown", <dim>_description_en: None, count: N}`. The fixture has no NULL FKs so the path is exercised by design but not by tests — flagged as a follow-up gap below.
- **`?snapshot_date=YYYY-MM-DD` support**: each route accepts `snapshot_date: date | None = None` and delegates to `services.resolve_snapshot_date` exactly like T01.
- **Auth**: each route depends on `current_active_user` (routes.py lines 256, 289, 316). Tests assert 401 only for `/stats/total` from T01; the new endpoints inherit the same dep — sufficient since the dep is the security boundary, not per-route logic.
- **Sort order**: REQ-2 fixture asserts `M1 (9) → N1 (1)` strict order via `items[0]/items[1]` index (line 317–320); REQ-4 asserts `Fizinis (6) → Juridinis (4)` strict order (line 442–445); REQ-3 has a 5-vs-5 tie so the test asserts membership via dict, not index — appropriate per the spec's silence on tie-breakers.
- **Security**: No raw SQL string concatenation. `_grouped_stats_with_lookup` parameters (`lookup_model`, `fk_column`) are typed Python objects (model class + Column) consumed by the SQLAlchemy expression builder — there is no path for a route caller to inject raw SQL. No secrets/PII added. The shared `sample-stats.csv` fixture is the same synthetic 10-row file from T01.
- **Style**: Module-level + per-section comment blocks explain the *why* (single-query rationale, NULL-FK Python rewrite vs SQL `COALESCE`, REQ-4 description_en omission, label collision avoidance). No commented-out code, no trailing whitespace, no dead imports. The shared private helper `_grouped_stats_with_lookup` has a leading underscore and an explicit docstring noting it's NOT public API.

**Observations** (no action required for ACCEPT, file as follow-ups):

- **NULL-FK code path uncovered by tests**: implementer correctly notes the fixture has no NULL FKs in any of the three dimensions, so the `"Unknown"` collapse rewrite branch (stats.py lines 270–277) is not exercised. Recommend either extending `sample-stats.csv` with one row per dimension where the source code is unknown / not in the lookup, OR adding a unit-style test that constructs a NULL-FK row directly via the ORM. Could be folded into T03 (which also reuses `_grouped_stats_with_lookup`-style logic for `apskritis`).
- **Coverage gap on `_grouped_stats_with_lookup`**: implementer reports 67 % coverage on `stats.py` — the missing branches are the empty-DB 404 path that lives in `routes.py` (short-circuited before the helper is called) plus the NULL-FK rewrite branch. Acceptable for now; resolved by the NULL-FK fixture work above.
- **`type[_LookupBase]` import**: the helper imports the private `_LookupBase` from `models` to type its `lookup_model` parameter generically. Justified (single source of truth across 13 lookup tables) and the implementer's notes acknowledge it; flagging only so a future reviewer doesn't treat the leading-underscore import as a smell.

## T03 review — 2026-04-26T20:15Z

**Verdict**: ACCEPT

**Rationale**: `/stats/by-county` and `/stats/by-age` implement REQ-5 / REQ-6 contractually. `by-county` reuses T02's `_grouped_stats_with_lookup` generic over the `apskritis` lookup (LEFT JOIN, NULL-FK → `"Unknown"` collapse, `ORDER BY count DESC`); `by-age` is the spec's outlier and uses an in-SQL `case((...))` cascade keyed off `vehicle_age_years`, with a Python post-fill to guarantee the FIXED 7-element item list including zero-count buckets per REQ-6 acceptance. The byte-exact `"no snapshots ingested yet"` body is now raised in 7 sites (one per `/snapshots/latest` + 6 stats endpoints). Targeted gates green: 14 stats tests pass under `pytest tests/modules/vehicles/test_stats.py -v` (4 T01 + 6 T02 + 4 T03); `ruff check` clean on all 4 boundary files; `mypy` clean on stats.py + routes.py + schemas.py.

**Verification details**:

- **Boundary**: 6 files in commit (4 source/test within boundary + notes.md + tasks.md status flip). No scope creep. The boundary in tasks.md still cites `backend/tests/vehicles/test_stats.py` but the actual modular layout uses `backend/tests/modules/vehicles/` — same path-correction acknowledgment from T01 applies, intentional.
- **REQ-5 (`/stats/by-county`)**: shape `{snapshot_date, items: [{apskritis_code, apskritis_description_en, count}, ...]}`, sorted by count desc. Implemented via `_grouped_stats_with_lookup(... lookup_model=Apskritis, fk_column=VehicleSnapshot.apskritis_id, ...)`. LEFT JOIN preserves NULL-FK rows; sort enforced in Postgres via `ORDER BY desc(row_count)`. Test asserts `VIL (6) → KAU (4)` order with byte-exact key sets, sum-to-fixture-size, and absence of `"Unknown"` bucket.
- **REQ-6 (`/stats/by-age`) — interpretation question resolved**: spec.md REQ-6 acceptance (lines 178-181) explicitly states *"Buckets with `count == 0` are STILL included in the response so the client can render a stable 7-bar chart."* The implementer's "post-fill in Python to all 7 buckets in fixed order" interpretation is the **correct** one — the alternative the brief mentioned ("zero-count OMITTED") contradicts spec.md. No defect here.
- **REQ-6 boundaries — cascading CASE correctness**: spec inclusive ranges are `<3`, `3..5`, `6..10`, `11..15`, `16..20`, `>20`, NULL. Implementation in stats.py:387-393:
  ```
  case(
    (vehicle_age_years < 3, "<3 yrs"),
    (vehicle_age_years <= 5, "3-5"),
    (vehicle_age_years <= 10, "6-10"),
    (vehicle_age_years <= 15, "11-15"),
    (vehicle_age_years <= 20, "16-20"),
    (vehicle_age_years > 20, ">20"),
    else_="unknown",
  )
  ```
  Cascade semantics: SQL `CASE` short-circuits on first match, so age=5 hits the `<=5` arm (after failing `<3`) → `"3-5"` correctly. Age=10 hits `<=10` after failing `<3` and `<=5` → `"6-10"`. Age=11 fails `<=10`, hits `<=15` → `"11-15"`. Age=20 fails `<=15`, hits `<=20` → `"16-20"`. Age=21 fails all `<=20` cascades, hits `>20` → `">20"`. NULL: every comparison returns NULL (SQL three-valued logic), no WHEN matches, falls to `else_="unknown"`. All boundary semantics match spec REQ-6.
- **REQ-6 fixed order + zero-count inclusion**: stats.py:317-325 declares `_AGE_BUCKETS_ORDER` as the load-bearing tuple; helper post-fills via `dict.fromkeys(_AGE_BUCKETS_ORDER, 0)` then re-shapes to the list comprehension over `_AGE_BUCKETS_ORDER` — order is guaranteed by Python dict-iteration order matching insertion order. Test `test_stats_by_age_returns_7_fixed_buckets_in_order_after_ingest` (lines 607-615) asserts the ENTIRE list byte-exactly via `assert items == [...]` — the most rigorous form of order check. Also asserts `set(item.keys()) == {"age_bucket", "count"}` per item so `description_en` cannot leak.
- **AgeStatItem schema correctness**: `AgeStatItem` (schemas.py:281-292) declares only `age_bucket: str` + `count: int`; no `description_en` field, so Pydantic strips any accidental extras at serialisation time.
- **Single SQL query**: `stats_by_age` issues exactly one `select(bucket_expr, row_count_col).group_by(bucket_expr)` round-trip; the post-fill is pure Python over the result set. `stats_by_county` is one round-trip via the shared helper. Round-trip count per endpoint stays at 1 (matches the spec's <1s p95 target at 2.4M rows).
- **Empty-DB-404 byte-exact (REQ-7)**: `grep -nF '"no snapshots ingested yet"' routes.py` finds 7 `detail=` raise sites (lines 119, 225, 280, 307, 334, 387, 432) — one per `/snapshots/latest` + 6 stats endpoints. Two new empty-DB tests assert `response.json() == {"detail": "no snapshots ingested yet"}` for the new routes.
- **Auth**: both new routes depend on `current_active_user` (routes.py:366, 400). Inherited per-route, no per-route auth tests this round (already covered by T01's matrix on `/stats/total`).
- **Apskritis `description_en is None` at fixture time**: implementer correctly notes lookup rows are auto-created at ingest with NULL descriptions; test asserts `apskritis_description_en is None` accordingly. Worth flagging as a future-spec dependency (when descriptions get backfilled, this assertion needs updating).
- **Security**: No raw SQL string concatenation. `case()` arms are SQLAlchemy expression objects, not interpolated strings. The age-bucket label literals are Python string constants, not user input. No secrets/PII added. Shared `sample-stats.csv` fixture from T01 reused unchanged.
- **Style**: Module-level + per-section comment blocks explain the *why* (NULL-FK collapse via Python vs SQL COALESCE, post-fill rationale, cascading CASE ordering, defensive `if row.age_bucket in counts` guard). The defensive guard is documented as drift detection, not silent corruption — appropriate. `_AGE_BUCKETS_ORDER` is module-private with leading underscore. No commented-out code, no trailing whitespace, no dead imports. `__all__` re-sorted to include the 2 new helpers.

**Observations** (no action required for ACCEPT, file as follow-ups):

- **NULL-FK collapse path still uncovered**: same gap noted in T02 review; the Apskritis NULL-FK branch (`"Unknown"` collapse for county) is implemented but not exercised by `sample-stats.csv` (no rows with NULL `APSKRITIS`). Could be addressed in a future task by extending the fixture with 1-2 rows whose `APSKRITIS` value is absent from the publisher's lookup.
- **Defensive `if row.age_bucket in counts` guard**: stats.py:411-412 silently skips any row whose label is NOT in `_AGE_BUCKETS_ORDER`. Implementer documents this as drift detection (CASE-vs-tuple mismatch surfaces as ignored rows rather than KeyError). Acceptable; could optionally raise/log instead of silently skipping in a hardening pass.
- **No explicit empty-snapshot test for `/stats/by-age`**: an explicit `?snapshot_date=` to a non-existent date would test that the helper still returns all 7 buckets with `count=0` (not `items=[]`). The current test matrix covers populated + empty-DB-404 but not the explicit-pin-zero-snapshot path for `/stats/by-age`. Spec REQ-6 implicitly requires this (7 buckets always); could be a small T03-follow-up test.

## T04 review — 2026-04-25T23:18Z

**Verdict**: ACCEPT

**Rationale**: `frontend/src/lib/dashboard.ts` mirrors the `lib/auth.ts` / `lib/settings.ts` / `lib/table.ts` carve-out pattern faithfully. All 12 TypeScript interfaces preserve snake_case verbatim across the wire boundary (`snapshot_date`, `total_active`, `kategorija_klase_code`, `kategorija_klase_description_en`, `degalai_code`, `vald_tipas_code`, `apskritis_description_en`, `age_bucket`, etc.) — no codec drift. The three error classes are correctly differentiated: `DashboardUnauthorizedError` is a re-export alias of `AuthUnauthorizedError` (shared 401 token, asserted in tests), `DashboardNetworkError` extends `AuthNetworkError`, and `DashboardEmptyError` is a NEW dedicated class extending `Error` for the 404 empty-DB sentinel — semantically distinct from auth/network failures, load-bearing for T05's empty-state branch. The `dashboardRetry` predicate excludes BOTH 401 AND 404 (terminal) and caps transient retries at `failureCount < 3`, matching `lib/table.ts`'s shape. `dashboardStatsQueryKeyPrefix = ["vehicles", "stats"] as const` is exported and every per-stats-endpoint queryKey starts with that prefix (parametrized assertion in tests). Targeted gates green: 52/52 tests pass, eslint clean, prettier clean, tsc clean.

**Verification details**:

- **Boundary**: `git show --name-only addcc7d` lists exactly 4 files: `frontend/src/lib/dashboard.ts` (new, 339 LOC), `frontend/src/lib/dashboard.test.ts` (new, 419 LOC), `docs/specs/fleet-overview-dashboard/tasks.md` (status flip), `docs/specs/fleet-overview-dashboard/notes.md` (T04 section). No scope creep.
- **Snake-case wire format on all 12 interfaces (REQ + design.md)**: read every interface in `dashboard.ts:38-123`. `LatestSnapshotPointer` (3 keys), `StatsTotal` (4 keys), `CategoryStatItem` + `StatsByCategory`, `FuelStatItem` + `StatsByFuel`, `OwnerTypeStatItem` + `StatsByOwnerType`, `CountyStatItem` + `StatsByCounty`, `AgeStatItem` + `StatsByAge`. Every key is snake_case. `OwnerTypeStatItem` correctly omits `description_en` per backend REQ-4 (only `vald_tipas_code` + `count`). `AgeStatItem` correctly uses `age_bucket` (not `age_bucket_code`) — matches T03's `AgeStatItem` Pydantic schema. Test `it("item-row interfaces match the documented snake_case wire shape", ...)` constructs a literal of every item-row interface and asserts the snake_case keys at runtime + compile time.
- **Three error classes differentiated**:
  - `DashboardUnauthorizedError = AuthUnauthorizedError` (line 131, plus the `type` re-export on line 132). Test `it("DashboardUnauthorizedError IS AuthUnauthorizedError (shared class object)")` asserts class-object identity (`expect(DashboardUnauthorizedError).toBe(AuthUnauthorizedError)`).
  - `DashboardNetworkError extends AuthNetworkError` (line 136). Test asserts `instanceof DashboardNetworkError` AND `instanceof AuthNetworkError` AND `instanceof Error` (lines 359-365 of test file).
  - `DashboardEmptyError extends Error` (line 152) — NEW class with `readonly status = 404` and default message `"No snapshots ingested yet."` Test asserts it is constructible, an `instanceof Error`, an `instanceof DashboardEmptyError`, and has `name === "DashboardEmptyError"`. Critically, it is NOT an alias of `AuthUnauthorizedError` or `DashboardNetworkError` — it's a distinct class. Required for T05's empty-state branch to work.
- **Retry predicate (lines 265-269)**: `dashboardRetry(failureCount, error)` returns `false` for `DashboardUnauthorizedError`, `false` for `DashboardEmptyError`, otherwise `failureCount < 3`. Verified by:
  - `it("retry predicate does NOT retry on DashboardUnauthorizedError")` — `retryFn(0, new DashboardUnauthorizedError()) === false`.
  - `it("retry predicate does NOT retry on DashboardEmptyError")` — `retryFn(0, new DashboardEmptyError()) === false`.
  - `it("retry predicate DOES retry on a generic transient error (capped at 3)")` — `retryFn(0, new Error("boom")) === true`, `retryFn(2, ...) === true`, `retryFn(3, ...) === false`.
  - The parametrized stats test `${name} returns queryOptions with the expected key + url + retry predicate` re-asserts the same three retry conditions for each of the 6 stats factories.
- **7 fetch functions + 7 queryOptions factories**: read lines 208-234 (7 fetch functions, one per endpoint, each delegating to `fetchJson<T>` with the URL constant). Each calls `fetch(url, { method: "GET", credentials: "include", headers: { Accept: "application/json" } })` exactly once. The internal `fetchJson` (lines 172-191) maps `200 → typed payload`, `401 → DashboardUnauthorizedError`, `404 → DashboardEmptyError`, network reject → `DashboardNetworkError`, other status → generic `Error` (so retry kicks in for 5xx). Lines 278-339 declare 7 queryOptions factories, each pinning `staleTime: 30_000` and `retry: dashboardRetry`. Parametrized test asserts each fetch function: (a) GETs the right URL, (b) sets `credentials: "include"`, (c) sends `Accept: application/json`, (d) returns parsed JSON on 200, (e) throws `DashboardUnauthorizedError` on 401, (f) shared 401 token also matches `AuthUnauthorizedError`, (g) throws `DashboardEmptyError` on 404, (h) throws `DashboardNetworkError` on network reject. 7 endpoints × 5 assertions = 35 cases, plus the queryOptions-snapshot factory tests (4) + parametrized stats factory tests (6 × via `it.each`) + cache-key prefix test (1) + 3 error-class tests + 2 type-surface tests = 52 total.
- **Cache key prefix**: `dashboardStatsQueryKeyPrefix = ["vehicles", "stats"] as const` (line 243). Per-endpoint keys (lines 250-255): `["vehicles", "stats", "total"]`, `["vehicles", "stats", "by-category"]`, `["vehicles", "stats", "by-fuel"]`, `["vehicles", "stats", "by-owner-type"]`, `["vehicles", "stats", "by-county"]`, `["vehicles", "stats", "by-age"]` — all 6 share the prefix. The snapshot-pointer key `["vehicles", "snapshots", "latest"]` deliberately does NOT share the prefix (its sentinel is the dashboard's empty-state gate, not a stats query). T05's Retry button can call `queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })` to refetch all 6 stats queries via prefix-match. Test `cache key prefix matches dashboardStatsQueryKeyPrefix` asserts `key.slice(0, 2) === ["vehicles", "stats"]` for each of the 6 stats factories.
- **Test count**: `grep -c "^\s*it(\|^\s*it.each(" frontend/src/lib/dashboard.test.ts` = 17 (a mix of bare `it()` blocks and `it.each` blocks; vitest expanded these to 52 actual test cases). Matches the implementer's reported "5 × 7 + extras" matrix. `npx vitest run` reports `Tests 52 passed (52)`.
- **Targeted gates**:
  - `cd frontend && npx vitest run src/lib/dashboard.test.ts` — 52/52 passed in 672ms.
  - `cd frontend && npx eslint src/lib/dashboard.ts src/lib/dashboard.test.ts` — clean (no output).
  - `cd frontend && npx prettier --check src/lib/dashboard.ts src/lib/dashboard.test.ts` — `All matched files use Prettier code style!`.
  - `cd frontend && npx tsc --noEmit` — clean (no errors). The implementer's `make check-frontend` was reported green; spot-check confirms.
- **Security**: Hand-rolled fetch with `credentials: "include"` (cookie-bearing) is the established pattern from `lib/auth.ts` / `lib/settings.ts` / `lib/table.ts`. No raw URL templating with untrusted input — URLs are module-level constants. No HTML rendering of fetched data in this file (T05/T06's concern). No secrets / tokens / passwords committed. `Accept: application/json` is set explicitly so a server-side content-type confusion attack on JSON endpoints is short-circuited. Generic `Error` is thrown for unexpected statuses (not the response body) so unsanitized server text cannot leak into UI strings.
- **Style**: Module-level + per-section comment blocks explain the *why* (carve-out vs openapi-ts, snake_case preservation, sentinel-vs-null for empty DB, retry-predicate terminal cases, cache key prefix rationale). No commented-out code, no trailing whitespace, no dead imports. The 7 fetch helpers + 7 queryOptions factories follow a uniform shape; the shared internal `fetchJson` helper avoids duplication. `dashboardSnapshotPointerQueryKey` and the 6 per-stats query-key constants are module-private (leading-underscore convention not used here, but they are not exported — the public surface is `dashboardStatsQueryKeyPrefix` + 7 factory functions).

**Observations** (no action required):

- The 6 per-stats `dashboardStatsBy*QueryKey` constants are module-private but not prefixed with `_`. The codebase convention from `lib/table.ts` is to keep such constants module-private without an underscore prefix; consistent.
- T05's empty-state branch contract is now well-typed: `useQuery(dashboardSnapshotPointerQueryOptions())` will surface `error instanceof DashboardEmptyError` as the sentinel for the friendly empty-state copy, and `error instanceof DashboardUnauthorizedError` as the redirect-to-login signal. Both are statically distinguishable.
- `DashboardEmptyError` carries `readonly status = 404`. T05 doesn't currently need this, but it's a nice future-proof signal if any caller wants to differentiate between empty-DB-404 and a misrouted-404 (which would currently also map to `DashboardEmptyError` — the dashboard's 6 stats endpoints don't have any other 404 source, so this is fine for now).
- `dashboardRetry` does not exclude generic 5xx via type discriminant — it falls through to `failureCount < 3`. This is the desired behaviour (let react-query's default exponential backoff handle 5xx) and matches `lib/table.ts`. Flagging only because it's a legitimate question a future reader might raise.

## T05 review — 2026-04-25T00:00Z

**Verdict**: ACCEPT

**Rationale**: All four byte-frozen UI strings present byte-exact (em-dash confirmed as U+2014 via direct codepoint inspection of both `index.tsx` line 57 and `-index.test.tsx` line 286). REQ-9 empty-state branch correctly gates the 6 stats queries via `enabled: pointerQuery.data !== undefined && !pointerQuery.isError`, and the test `does NOT fan out /stats/*` asserts zero stats calls. REQ-11 spinner uses `aria-label="Loading dashboard data"`. REQ-12 Retry button calls `queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })` (prefix = `["vehicles", "stats"]`) and the test verifies the invalidation call shape. REQ-10 header pattern + totals card render correctly on success. The 7-fetch sanity test confirms no extra fetches beyond pointer + 6 stats.

**Spec REQ-12 alignment with Text+Button choice**: Spec REQ-12 main text says Chakra `<Alert>` but the acceptance bullet explicitly mandates "The retry button reuses the styling of the `<DataTable>` retry button for consistency." Inspection of `frontend/src/components/DataTable/DataTable.tsx:317-320` shows DataTable uses `<HStack><Text>Failed to load data.</Text><Button>Retry</Button></HStack>` — the exact pattern T05 implements. The acceptance bullet's reference-to-real-code wins over the suggestive prose; byte-exact copy + Retry semantics + prefix-invalidation are all satisfied.

**Welcome-greeting preservation**: The greeting from auth-1 REQ-8 is preserved at the top of every dashboard branch (loading / empty / error / success). The auth-1 `routes/-auth-flow.test.tsx:280` (`findByText(/Welcome, alice@example.com/)`) still passes (verified: 3/3 tests green). This is NOT a boundary excursion — auth-1's test is enforcing a contract on `/`, and T05 honors it without touching the auth-flow test file.

**Gates**:
- `npx vitest run src/routes/_layout/-index.test.tsx` -> 6/6 passed
- `npx vitest run` (full) -> 147/147 passed (auth-flow + dashboard library + new dashboard route)
- `npx eslint src/routes/_layout/index.tsx src/routes/_layout/-index.test.tsx` -> clean
- `npx prettier --check ...` -> clean
- `npx tsc --noEmit` -> clean

**Boundary**: 4 files exactly as declared (`frontend/src/routes/_layout/index.tsx`, `frontend/src/routes/_layout/-index.test.tsx`, `docs/specs/fleet-overview-dashboard/notes.md`, `docs/specs/fleet-overview-dashboard/tasks.md`). No scope creep.

**Security**: No secrets / tokens / API keys. No `dangerouslySetInnerHTML`, no `eval`. The interpolated `pointer.snapshot_date` flows through React's text-node escaping path. No raw SQL / path traversal exposure (frontend-only task).

**Observations** (no follow-up required):
- The implementer flagged a minor spec ambiguity in REQ-12 (Alert vs Text+Button). Worth noting in `delta-tracker` or a future spec refinement that REQ-12 could be tightened to remove the `<Alert>` mention since acceptance honors the DataTable pattern.
- The defensive `<Spinner>` fallback at `index.tsx:175` is unreachable in normal flow (loading branch above already short-circuits) but provides a graceful runtime guard if `pointer` or `total` is somehow falsy on success — acceptable defensive coding.
- Charts-grid placeholder (`<Box data-testid="charts-grid" />`) correctly reserved for T06.

## T06 review — 2026-04-25T22:30Z

**Verdict**: ACCEPT

**Rationale**: All 5 chart components correctly satisfy REQ-10 acceptance — each uses the right Recharts primitive (`<BarChart>` × 4, `<PieChart>` × 1), each maps its API shape to Recharts' `{name, value}` shape via a single `.map()`, each is wrapped in `<ResponsiveContainer width="100%" height={300}>` inside a Chakra `Card.Root`, and `isAnimationActive={false}` is applied uniformly across all 5 charts (4 on `<Bar>`, 1 on `<Pie>`). The dashboard wiring in `routes/_layout/index.tsx` adds NO new fetches — charts feed off T05's existing 6 `useQuery` results. Targeted gates pass: vitest (14/14 tests passed across 6 files, full suite 155/155), eslint clean, prettier clean, tsc clean, knip exit 0 (configuration hint about `recharts` is informational and does not fail the gate).

**Specific verifications**:
- Boundary: `git show --name-only 4a370ee` lists exactly the 13 declared files. No scope creep.
- AgeChart fixed order: `data.map((item) => ({name: item.age_bucket, value: item.count}))` preserves insertion order; no `.sort()` call. Test asserts `barNames` equal `["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]` byte-exact via the `<path name=...>` attribute (robust against `<tspan>` mangling).
- CategoryChart top-10: `.slice(0, TOP_N)` where `TOP_N = 10`, with a test feeding 15 items and asserting exactly 10 `recharts-bar-rectangle` nodes.
- OwnerTypeChart 2 slices + distinct colors: `<Cell key={entry.name} fill={SLICE_COLORS[index % SLICE_COLORS.length]}>` paints Fizinis (#3182ce) and Juridinis (#dd6b20) distinctly. Test asserts 2 `recharts-pie-sector` nodes.
- CountyChart sorted desc by count: backend (REQ-5) returns sorted-desc; chart preserves insertion order. No client-side sort. Test feeds 10 buckets and asserts 10 bars.
- FuelChart all (no slice): `.map(...)` only, no `.slice()`. Test feeds 5 items and asserts 5 bars.
- Card.Root + ResponsiveContainer wrapping: every chart matches the structure (`Card.Root` -> `Card.Header`/`Card.Title` -> `Card.Body` -> `ResponsiveContainer width="100%" height={300}` -> Recharts primitive).
- `isAnimationActive={false}` consistent across all 5 (verified via grep — 4 `<Bar>` + 1 `<Pie>`).
- index.tsx adds no new useQuery: still exactly 7 queries (1 pointer + 6 stats); charts pull from `statsByXxxQuery.data?.items ?? []`.
- ResizeObserver polyfill is duplicated 5x across test files (~30 LOC each). The implementer noted this is an intentional boundary trade-off — `src/test/setup.ts` was out of scope. Recommend a follow-up cleanup task to dedupe via a shared `src/test/recharts.ts` helper.

**Security**: No new secrets, tokens, or API keys. Chart `name` strings flow through Recharts' SVG `<text>` rendering which sanitizes via React text nodes (no `dangerouslySetInnerHTML`). No SQL / path traversal exposure (frontend-only). `Nuasmeninta` records are aggregated counts only (per spec business decision 3) — no individual-row PII surfaces in any chart.

**Style / consistency**: Lint, prettier, tsc, knip all clean. Files match design.md layout (`frontend/src/components/FleetOverview/<Name>Chart.tsx` + colocated `.test.tsx`). Naming consistent with shipped patterns (PascalCase component, kebab-cased `data-testid`). Comments explain the *why* (e.g. AgeChart fixed-order rationale, jsdom polyfill rationale, knip ignoreDependencies hint) per CLAUDE.md.

**Observations** (no follow-up required for T06, but worth filing):
- knip hint: `recharts` can now be removed from `knip.config.ts`'s `ignoreDependencies` since it has consumers. Out of T06 boundary; raise as a small cleanup task.
- ResizeObserverPolyfill + `getBoundingClientRect` stub duplicated in all 5 chart test files. Implementer correctly noted this and left it within boundary; recommend a future task to extract to `src/test/recharts.ts`.
- T05's defensive `<Spinner>` fallback at `index.tsx:189` remains in the success branch; coverage dipped slightly for that unreachable line, which is acceptable defensive coding.

## T07 review

## T07 — 2026-04-26T20:44Z

**Verdict**: ACCEPT

**Rationale**: The diff is exactly a one-line label change in `Sidebar.tsx` (`"Overview"` → `"Fleet Overview"`) with link target `to: "/"` and icon (`FiHome`) preserved, plus a new `describe("Sidebar — Fleet Overview entry (REQ-8)")` block in `Sidebar.test.tsx` adding the two required assertions (link with name "Fleet Overview" resolves to `href="/"`, and a regression guard that no link labeled "Overview" remains). Boundary is clean — only the 4 declared files in commit `bd9c2ce` — and the existing T09 Settings-entry tests are byte-identical (untouched).

**Verification re-run**:
- `cd frontend && npx vitest run src/components/Common/Sidebar.test.tsx` → 5 tests passed (3 existing Settings REQ-9 + 2 new Fleet Overview REQ-8).
- `cd frontend && npx vitest run src/components/Common/` → 7 tests passed across 2 files (Sidebar 5 + Navbar 2).
- `cd frontend && npx eslint src/components/Common/Sidebar.tsx src/components/Common/Sidebar.test.tsx` → clean (no output).
- `cd frontend && npx prettier --check src/components/Common/Sidebar.tsx src/components/Common/Sidebar.test.tsx` → "All matched files use Prettier code style!".
- `grep -rn '"Overview"' frontend/src` → only one residual hit, the intentional regression-guard string in the new test (`Sidebar.test.tsx:145`). No source-side stragglers.

**REQ-8 acceptance bullet**: "Sidebar entry pointing to `/` is renamed to **Fleet Overview** (the previous "Home" label is replaced; the link target `/` is unchanged)." → Satisfied: label is now `"Fleet Overview"`, `to: "/"` byte-identical pre/post.

**Security / scope**: No untrusted input, no new dependencies, no auth/CORS/Compose changes, no secrets. Pure UI label string. Within Boundary.

**Observations** (no follow-up required):
- The new describe block sensibly reuses the existing `buildRouter()` / `ROLE_OPTS` / `renderWithProviders` harness — same pattern as the REQ-9 tests, no test-helper drift.
- The notes.md "test count delta +2" claim (155 → 157) is consistent with the diff (2 new `it()` blocks added, none removed).

## T08 review — 2026-04-26T22:30Z

**Verdict**: ACCEPT

**Rationale**: The single new file `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` (518 LOC, 3 tests) integration-tests the FleetOverviewPage end-to-end inside a synthetic TanStack Router memory-history harness re-parenting the production `_layout` + `_layout/index` + `/login` routes — same pattern as `-settings-flow.test.tsx`. All three flow scenarios (happy-path, empty-DB, loading-to-loaded) cover the REQ-9 / REQ-10 / REQ-11 / REQ-14 contracts byte-exactly. The optional error-to-recovery (REQ-12) test is intentionally skipped per the implementer's analysis of the per-query retry-storm wall-time budget; T05's `-index.test.tsx` test #3 ("renders the byte-exact error copy + Retry button when /stats/total fails, and Retry invalidates the ['vehicles','stats'] prefix", lines 239-273) fully covers REQ-12 at the unit level — asserting the byte-exact `Failed to load dashboard data.`, fireEvent.click on the Retry button, and `invalidateSpy.mock.calls.filter(... key[0] === "vehicles" && key[1] === "stats")` matches at least once. Skip is justified.

**Verification details**:

- **Boundary**: `git show --name-only 64e4b5a` lists exactly 3 files: the new test file + tasks.md status flip + notes.md T08 section. No production code changes (`git diff HEAD~1 HEAD -- frontend/src/` shows only the test file added). Within Boundary.
- **Test-only**: `git show --stat 64e4b5a` confirms 3 files / 612 insertions / 2 deletions; the only frontend file is `-fleet-overview-flow.test.tsx`. No source `.tsx` / `.ts` / `.css` regression.
- **Three flow tests (REQ-9 / REQ-10 / REQ-11 / REQ-14)**:
  - Happy-path (lines 349-399): pointer 200 + 6 stats 200 → byte-exact header `Lithuanian vehicle fleet — data as of 2026-01-01` (em-dash U+2014), `total_active=42` rendered, all 5 chart containers via `findByTestId("chart-{category|fuel|owner-type|county|age}")`, no spinner, no error alert, AND the sidebar `Fleet Overview` link with `href="/"` (T07 verification at integration level).
  - Empty-DB (lines 401-431): pointer 404 → byte-exact `No vehicle data has been imported yet. Contact your administrator.`. Stats fan-out is short-circuited: `fetchedUrls.filter(u => u.includes("/api/v1/vehicles/stats/"))` asserts ZERO matches. Defensive `mockUrlMatch(/\/api\/v1\/vehicles\/stats\//, { status: 500, ... })` would surface a regression as a counted call (not a body-consumed error).
  - Loading-to-loaded (lines 433-503): pointer fetch deferred via externally-resolvable Promise. Initially `findByLabelText("Loading dashboard data")` succeeds AND the header is absent (`queryByText(...)` returns null). After `resolverHolder.current?.(buildResponse(...))` fires, the header appears and `queryByLabelText("Loading dashboard data")` returns null. The `resolverHolder` ref-cell pattern correctly side-steps TS narrowing on the optional-chain call.
- **`mockImplementation` (not `mockResolvedValue`)**: `grep -F "mockImplementation" -fleet-overview-flow.test.tsx` matches 3 sites (1 doc-comment + 2 actual usages); `grep -F "mockResolvedValue"` finds ZERO matches. Each fetch call returns a fresh `Response` per call, dodging the stream-reuse "body consumed" gotcha that bit table-foundation T06.
- **Skipped 4th test verification (REQ-12 covered at T05 unit level)**: read `frontend/src/routes/_layout/-index.test.tsx:239-273` — the test imports `fireEvent`, mocks `/snapshots/latest` 200 + `/stats/total` 500 (other 5 stats happy), spies `queryClient.invalidateQueries`, asserts byte-exact `Failed to load dashboard data.` is in DOM, finds Retry button via `findByRole("button", { name: "Retry" })`, fires click, awaits `invalidateSpy.toHaveBeenCalled()`, then filters mock calls for `key[0] === "vehicles" && key[1] === "stats"` and asserts at least one match. This fully covers REQ-12's contract: byte-exact copy + Retry button presence + click + correct prefix invalidation. Skipping the integration-level repeat is sound — no REQ coverage gap.
- **Targeted gates**:
  - `cd frontend && npx vitest run src/routes/_layout/-fleet-overview-flow.test.tsx` → **3 passed in 2.05s** (target: < 5s; comfortably inside budget).
  - `cd frontend && npx eslint src/routes/_layout/-fleet-overview-flow.test.tsx` → clean (no output).
  - `cd frontend && npx prettier --check src/routes/_layout/-fleet-overview-flow.test.tsx` → "All matched files use Prettier code style!".
  - `cd frontend && npx tsc --noEmit` → clean (no output / no errors).
- **Security**: No raw HTML / `dangerouslySetInnerHTML` / `eval`. No secrets / API keys / passwords committed. Fixture data is hand-crafted synthetic (no real LT plates / VINs / `Nuasmeninta` records). The `Response` mock uses `JSON.stringify(spec.body)` for object payloads (no untrusted-input → string interpolation). XSS surface is zero (jsdom test environment, no real renderer). Path traversal: not applicable (frontend test).
- **Style**: Module-level docstring + per-section comment blocks (jsdom polyfills, mock-fetch routing, router harness, fixtures, tests) explain the *why* per CLAUDE.md (em-dash byte-frozen separator, stream-reuse caveat, jsdom 0×0 rectangle issue, ref-cell pattern for TS narrowing). The "NOTE: optional error-to-recovery omitted" block at lines 505-517 documents the skip rationale verbatim. No commented-out code, no trailing whitespace, no dead imports. Naming + structure mirror `-settings-flow.test.tsx` and the colocated `-index.test.tsx`.

**Observations** (no follow-up required):

- ResizeObserver polyfill + `getBoundingClientRect` stub are duplicated in `-fleet-overview-flow.test.tsx` (same as the 5 chart-test files in T06 and `-index.test.tsx` style). The cumulative ~30 LOC × 7 files = ~210 LOC of duplication is acknowledged in T06's review observations. Recommend a future cleanup task to extract a shared `src/test/recharts.ts` helper.
- The wall-time difference between the implementer's reported 1.54s and the reviewer's 2.05s is within normal jitter (cold test cache vs warm); both well under the 5s budget.
- Test count delta: 23 → 24 files, 157 → 160 tests (+1 file, +3 tests). Consistent with the diff.

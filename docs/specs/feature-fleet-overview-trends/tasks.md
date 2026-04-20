# Tasks: Fleet Overview — Trends Widgets

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Scaffold + failing happy-path test for `/stats/registrations-by-month` (REQ-1)

- **Status**: ⬜ pending
- **Boundary**: `backend/tests/vehicles/test_stats_registrations_by_month.py`, `backend/tests/vehicles/fixtures/sample-stats.csv` (extend ONLY if existing fixture lacks ≥3 distinct months in the trailing 24-month window — read first; prefer extension over a new fixture)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_registrations_by_month.py::test_registrations_by_month_happy_path -v` — fails because the route does not exist yet (RED state of TDD)
- **Description**:
  - Write the REQ-1 happy-path integration test FIRST (TDD red). Test calls `GET /api/v1/vehicles/stats/registrations-by-month` against a hand-crafted fixture with rows in ≥3 distinct months inside the trailing 24-month window relative to a pinned snapshot date, ≥1 month with zero registrations inside the window, ≥1 row with `PIRM_REG_DATA_LT` outside the window, ≥1 row with NULL `PIRM_REG_DATA_LT`.
  - Assertions: status 200; `len(items) == 24`; chronological ASC ordering by `month` (lexicographic on `YYYY-MM` is sufficient); last entry's `month` equals `<snapshot_date.year>-<snapshot_date.month>` zero-padded; first entry's `month` equals the calendar month 23 months earlier; absent-month buckets have `count == 0`; out-of-window + NULL rows are excluded from all bucket counts.
  - Inspect existing `backend/tests/vehicles/fixtures/sample-stats.csv` first; extend it (≤20 total rows) only if needed. Do NOT touch the schemas/routes/stats files in this task — leave the test failing.

## T02 — Backend implementation: `stats_registrations_by_month` helper + route + schemas (REQ-1, REQ-3)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/stats.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_stats_registrations_by_month.py` (test additions only — empty-DB-404 case)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_registrations_by_month.py -v` — all green; `make check-backend` green
- **Description**:
  - Append `MonthlyRegistrationItem` + `StatsRegistrationsByMonth` Pydantic models to `schemas.py` (mirror the established envelope pattern: `snapshot_date: date` + `items: list[...]`).
  - Append `stats_registrations_by_month(session, snapshot_date)` async helper to `stats.py`. Single SQL round-trip: `SELECT date_trunc('month', pirm_reg_data_lt) AS bucket_month, COUNT(*) ... WHERE snapshot_date = :snapshot_date AND pirm_reg_data_lt BETWEEN :window_start AND :snapshot_date GROUP BY bucket_month`. Excludes NULL `pirm_reg_data_lt` via the BETWEEN predicate (NULL never satisfies BETWEEN). Python pads the result to a 24-entry list in chronological ASC order with zero-fill for absent buckets. Derive both the SQL window predicate AND the Python pad iteration from a single internal `_compute_24_month_window(snapshot_date)` helper so the two cannot drift (Risk C in design.md).
  - Append `GET /vehicles/stats/registrations-by-month` route handler to `routes.py`. Mirror the `get_stats_by_age` shape verbatim: optional `snapshot_date: date | None = None` query param, `current_active_user` auth gate, `services.resolve_snapshot_date` defaulting, `404 {"detail": "no snapshots ingested yet"}` byte-exact when resolved is None.
  - Add the empty-DB-404 test in the same test file (REQ-3 acceptance): `test_registrations_by_month_empty_db_returns_404` — asserts byte-exact body match.
  - Do NOT touch `/stats/top-brands` in this task.

## T03 — Backward-compat regression test for `/stats/top-brands` (REQ-2 acceptance #2 (a))

- **Status**: ⬜ pending
- **Boundary**: `backend/tests/vehicles/test_stats_top_brands_limit.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_top_brands_limit.py::test_top_brands_no_limit_backward_compat -v` — green against the UNCHANGED endpoint (proves baseline before T04 widens it)
- **Description**:
  - Write a NEW test file dedicated to the `limit` widening regression. The first test, `test_top_brands_no_limit_backward_compat`, calls `GET /api/v1/vehicles/stats/top-brands` (NO `limit` param) against a fixture with ≥11 distinct brands and asserts: status 200; `len(items) <= 21`; items are sorted by `count` desc; if `>20` distinct brands present, the final entry is `{"brand": "Other", "count": ...}`; the `applied_filters` envelope key is preserved when no filters are supplied (per the existing endpoint's `response_model_exclude_defaults=True` contract — the key may be absent OR present-and-empty depending on FastAPI serialization, mirror the existing `dashboard-brand-model` test asserts).
  - This test MUST PASS against today's code (pre-widening) to anchor the baseline. The very same test must continue passing after T04 widens the helper — that's the regression contract.
  - Read `backend/tests/vehicles/fixtures/sample-stats.csv` first; extend it ONLY if it lacks ≥11 distinct brands (boundary allows extension).

## T04 — Backend widening: add optional `limit` to `stats_top_brands` + route (REQ-2)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/stats.py`, `backend/app/modules/vehicles/routes.py`, `backend/tests/vehicles/test_stats_top_brands_limit.py` (test additions only — `limit=10` happy path + 422 boundaries)
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_top_brands_limit.py -v` — all green (regression + new tests); `make check-backend` green
- **Description**:
  - Widen `stats_top_brands(session, snapshot_date, filters=None, *, limit=None)` to accept an optional `limit: int | None`. When `limit is None`, fall back to the existing `_TOP_BRANDS_LIMIT` (20) constant — this preserves byte-equivalent behaviour for legacy callers (Risk A). Thread `limit` through to `_top_n_with_other_bucket`'s already-parametric `limit` arg.
  - Widen the route handler `get_stats_top_brands` with `limit: int | None = Query(default=None, ge=1, le=20)` query param. Forward to the helper. The `ge=1, le=20` bounds give Pydantic-style 422 responses for out-of-range values automatically.
  - Add new tests in the same file:
    - `test_top_brands_limit_10_happy_path` — fixture has >10 distinct brands; assert `len(items) <= 11`, last entry is `{"brand": "Other", ...}` when >10 brands match.
    - `test_top_brands_limit_below_threshold_no_other` — fixture has ≤10 distinct brands (e.g., filter the fixture down or use an explicit `?limit=10` against a snapshot with fewer brands); assert NO `Other` row.
    - `test_top_brands_limit_zero_returns_422` and `test_top_brands_limit_21_returns_422` — assert 422 status.
  - Do NOT modify the response schema (`StatsTopBrands`) — only the query-param surface widens.

## T05 — Frontend factories: 2 new `*QueryOptions()` in `lib/dashboard.ts` (REQ-5)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/lib/dashboard.ts`
- **Depends**: T02, T04
- **Accept**: `cd frontend && npm run build` — green (tsc + vite build); `cd frontend && npm test -- src/lib` — green (existing tests still pass; no new test required at this layer — coverage comes via T08 unit tests + T09 flow test)
- **Description**:
  - Append (do NOT reorder existing exports) the following at the end of `lib/dashboard.ts`:
    - `MonthlyRegistrationItem` interface (`month: string; count: number`).
    - `StatsRegistrationsByMonth` interface (`snapshot_date: string; items: MonthlyRegistrationItem[]`).
    - `URL_STATS_REGISTRATIONS_BY_MONTH = "/api/v1/vehicles/stats/registrations-by-month"`.
    - `URL_STATS_TOP_BRANDS_KPI = "/api/v1/vehicles/stats/top-brands?limit=10"`.
    - `fetchStatsRegistrationsByMonth()` and `fetchStatsTopBrandsKpi()` (the latter returns a `StatsTopBrands` shape — define the local TS interface here mirroring the backend `StatsTopBrands` envelope: `{ snapshot_date: string; items: { brand: string; count: number }[]; applied_filters?: Record<string, unknown> }` if not already exported elsewhere — search first to avoid duplication).
    - 2 new query keys: `["vehicles", "stats", "registrations-by-month"]` and `["vehicles", "stats", "top-brands", { limit: 10 }]` (the object suffix distinguishes this fetch from any future filter-aware top-brands query per spec REQ-5).
    - 2 new factories: `dashboardStatsRegistrationsByMonthQueryOptions()` + `dashboardStatsTopBrandsKpiQueryOptions()`. Both pin `staleTime: 30_000` and `retry: dashboardRetry` — same shape as every other factory in this file.
  - The query keys MUST start with `["vehicles", "stats", ...]` so the existing Retry button's `invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })` invalidates them via prefix-match. NO Retry-button code change.

## T06 — Frontend component: `<MonthlyRegistrationsChart>` + unit test (REQ-4, REQ-8 #1)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/FleetOverview/MonthlyRegistrationsChart.tsx`, `frontend/src/components/FleetOverview/MonthlyRegistrationsChart.test.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npm test -- src/components/FleetOverview/MonthlyRegistrationsChart` — green; `cd frontend && npm run build` — green
- **Description**:
  - Write the failing unit test FIRST (TDD red): renders the component with a mocked 24-bucket payload; asserts a Recharts `<LineChart>` primitive is in the DOM (search for `recharts-line` SVG class or use `data-testid` + Recharts' rendered `<line>` shape — mirror the pattern from `frontend/src/components/FleetOverview/CategoryChart.test.tsx`); asserts X-axis tick labels are formatted as `MMM YYYY` (e.g., `Apr 2024`, en-US locale).
  - Implement `MonthlyRegistrationsChart.tsx`. Recharts `<LineChart>` wrapped in `<ResponsiveContainer width="100%" height={300}>`, X-axis = `month` formatted via `Intl.DateTimeFormat("en-US", { month: "short", year: "numeric" })`, Y-axis = `count`, single line stroked with `system.token.var("colors.ui.primary")`. Wrapped in `<Card.Root cursor="default" data-testid="chart-monthly-registrations" role="region" aria-label="Monthly new registrations (trailing 24 months)">`. Tooltip renders `<month> · <count> new registrations` with `count` formatted via `Intl.NumberFormat("en-US")`; tabular-nums via `style={{ fontVariantNumeric: "tabular-nums" }}` on the count text.
  - Theme tokens only — no hex literals. No `ui.text.muted` for body text. Mirror styling with `frontend/src/components/FleetOverview/CategoryChart.tsx`.
  - Do NOT modify the route file in this task.

## T07 — Frontend component: `<TopBrandsKPI>` + unit test (REQ-4, REQ-8 #2)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/FleetOverview/TopBrandsKPI.tsx`, `frontend/src/components/FleetOverview/TopBrandsKPI.test.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npm test -- src/components/FleetOverview/TopBrandsKPI` — green; `cd frontend && npm run build` — green
- **Description**:
  - Write the failing unit test FIRST (TDD red): renders with a mocked 11-row payload (top-10 + `Other`); asserts a Recharts horizontal `<BarChart>` primitive is in the DOM (`layout="vertical"` Recharts prop); asserts count labels are formatted via `Intl.NumberFormat("en-US")` (e.g., `1,234`); asserts the `Other` bar (when present) is rendered with a distinct greyer fill — same visual rule as Brand & Model's `<TopBrandsChart>`. Mirror the assertion style from `frontend/src/components/FleetOverview/CategoryChart.test.tsx`.
  - Implement `TopBrandsKPI.tsx`. Recharts horizontal `<BarChart layout="vertical">` wrapped in `<ResponsiveContainer width="100%" height={400}>`. Mirror the styling pattern from `BrandModel/TopBrandsChart` (read it first to lift conventions). Theme tokens (`ui.primary` for the standard bars, `ui.border` or a theme-defined neutral for the `Other` bar). Wrapped in `<Card.Root cursor="default" data-testid="chart-top-brands-kpi" role="region" aria-label="Top 10 brands">`. Numeric labels render via `Intl.NumberFormat("en-US")` with `style={{ fontVariantNumeric: "tabular-nums" }}`.
  - Theme tokens only — no hex literals. Do NOT modify the route file in this task.

## T08 — Wire the 2 new widgets into the Fleet Overview route (REQ-4, REQ-5, REQ-6)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/routes/_layout/index.tsx`
- **Depends**: T05, T06, T07
- **Accept**: `cd frontend && npm run build` — green; `cd frontend && npm test -- src/routes/_layout` (existing index tests stay green)
- **Description**:
  - Add 2 `import` lines for `MonthlyRegistrationsChart` + `TopBrandsKPI`; add 2 import names from `@/lib/dashboard` for the new factories.
  - Add 2 new `useQuery` calls (`statsRegistrationsByMonthQuery`, `statsTopBrandsKpiQuery`) gated on `enabled: statsEnabled` — same pattern as the existing 7.
  - Grow the `statsQueries` tuple from 8 → 10 entries by appending the 2 new queries. The discriminated branch ordering (empty → pointer-error → loading → stats-error → success) is unchanged.
  - In the success branch's `<VStack>`, insert TWO new full-width children BETWEEN the existing 3-card `<SimpleGrid>` and the existing `<VStack data-testid="charts-grid">`:
    1. `<MonthlyRegistrationsChart data={statsRegistrationsByMonthQuery.data?.items ?? []} />`
    2. `<TopBrandsKPI data={statsTopBrandsKpiQuery.data?.items ?? []} />`
  - Per ADR-0027, both new widgets are full-width (each on its own row inside the parent `<VStack>` — the wrapping `<VStack align="stretch" gap={6}>` already gives them full width). Do NOT introduce a new `<SimpleGrid>` around them.
  - Do NOT modify any frozen UI strings. Do NOT modify the `dashboardStatsQueryKeyPrefix` import or the Retry-button handler.

## T09 — End-to-end integration flow test (REQ-4, REQ-5, REQ-6, REQ-8)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- src/routes/_layout/-fleet-overview-flow` — all (extended) flow tests green; `make check-frontend` green; `make check-backend` green (re-verify backend still passes); `make check` green overall
- **Description**:
  - Extend the existing flow test:
    - Add fixture payloads for `/stats/registrations-by-month` (24 buckets, realistic counts) and `/stats/top-brands` (`?limit=10` variant — 11 items including `Other`). Define them next to the existing `SNAPSHOT_PAYLOAD` / `TOTAL_PAYLOAD` consts.
    - Register fetch-mock routes for both URLs (use `mockUrlMatch(/\/stats\/top-brands(\?.*)?$/, ...)` if the existing test has no top-brands mock — search first; the existing flow may not currently mock top-brands at all since this is a new dependency). Ensure mocks distinguish `?limit=10` from any future filter-aware top-brands fetch if both are mocked.
    - Happy-path test extension: assert `screen.getByTestId("chart-monthly-registrations")` and `screen.getByTestId("chart-top-brands-kpi")` are both rendered after fetches resolve. Assert both endpoint URLs appear in `fetchedUrls`.
    - Empty-state test extension: assert `fetchedUrls` does NOT contain either new endpoint when pointer 404s (pointer-gating contract holds for all 9 stats queries).
    - Error-state test extension: include the 2 new endpoints in the "all stats fail" set; assert the shared error UI renders (NOT a per-widget message); after Retry, assert the 2 new endpoints are re-fetched (count of new requests >= 1 each).
    - Loading-state test extension: with the 2 new endpoints pending, the shared spinner stays visible.
  - Verify the pre-existing 4 flow tests continue passing unchanged.
  - Run `make check` at the end to confirm backend + frontend gates are both green.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty)

### T09 notes

- (empty)

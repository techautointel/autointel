# Tasks: Import Origins Dashboard

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commits**: NO auto-commit for this spec. The implementer leaves the
  working tree dirty for human review unless the orchestrator explicitly
  authorizes a commit.
- **Gate**: every task that touches backend code MUST pass
  `make check-backend`; every task that touches frontend code MUST pass
  `make check-frontend`.
- **TDD**: every implementer task starts by writing a failing test, then
  the minimum code to make it green. Tests live next to the boundary
  files listed in each task.

---

## T01 — Backend: schemas + sample-origins fixture

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/fixtures/sample-origins.csv` (new)
  - `backend/tests/vehicles/test_stats_origins.py` (new — schema-import smoke only)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Hand-craft `sample-origins.csv` (~20 rows, valid against the publisher's
    69-column header) covering: ≥17 distinct `KILMES_SALIS` codes (so
    REQ-1's "Other" exists), ≥1 LTU + ≥1 EU member (e.g. DEU) +
    ≥1 Non-EU (e.g. USA) + ≥1 NULL/empty `KILMES_SALIS`, ≥2 years of
    `PIRM_REG_DATA_LT`, ≥2 counties, ≥3 brands, mix of
    `vehicle_age_years` source values (`GAMYBOS_METAI`) including ≥1 that
    yields NULL.
  - Add Pydantic response schemas to `schemas.py` per design.md's
    "Pydantic response shapes" section: `OriginStatItem`, `StatsByOrigin`,
    `OriginByYearItem`, `StatsOriginByYear`, `OriginByCountyCounty`,
    `OriginByCountyItem`, `StatsOriginByCounty`, `BrandByOriginItem`,
    `StatsBrandByOrigin`, `AvgAgeByOriginItem`, `StatsAvgAgeByOrigin`,
    `BlocBreakdownItem`, `StatsOriginBlocBreakdown`.
  - Write a minimal failing schema-import smoke test in
    `test_stats_origins.py` (e.g. assert
    `StatsOriginBlocBreakdown(snapshot_date=..., items=[...]).model_dump()`
    round-trips). Do NOT add endpoint tests yet.
  - No routes / services modified in this task.

## T02 — Backend: `EU_MEMBER_ISO3` constant + top-N caps + dedicated unit test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/tests/vehicles/test_eu_member_iso3.py` (new)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_eu_member_iso3.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write the failing unit test FIRST in `test_eu_member_iso3.py`:
    - `assert len(EU_MEMBER_ISO3) == 26`.
    - `assert "LTU" not in EU_MEMBER_ISO3`.
    - Pin the exact set: `assert EU_MEMBER_ISO3 == frozenset({"AUT",
      "BEL", "BGR", "HRV", "CYP", "CZE", "DNK", "EST", "FIN", "FRA",
      "DEU", "GRC", "HUN", "IRL", "ITA", "LVA", "LUX", "MLT", "NLD",
      "POL", "PRT", "ROU", "SVK", "SVN", "ESP", "SWE"})` — well-known
      stable set; drift-detection.
    - Assert each top-N constant: `TOP_N_ORIGIN_BAR == 15`,
      `TOP_N_ORIGIN_HEATMAP == 10`, `TOP_N_ORIGIN_AREA == 5`,
      `TOP_N_BRAND == 10`, `ORIGIN_BY_YEAR_WINDOW == 20`.
  - Implement the constants as module-level names in `services.py`. No
    other service functions added yet.
  - Do NOT add the bloc-CASE SQL helper here — that lands with T08.

## T03 — Backend: `GET /stats/by-origin` (REQ-1)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_stats_origins.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests FIRST (3): populated (top-15 + Other + Unknown
    split sums to fixture size, ≥17 distinct origins exercised), empty-DB
    (404 + `{"detail": "no snapshots ingested yet"}`), explicit non-existent
    snapshot_date (200 with empty `items`).
  - Implement `services.stats_by_origin(session, snapshot_date) ->
    StatsByOrigin`. Single SQL `GROUP BY KILMES_SALIS` with an outer
    Python-side rollup of rows beyond top-15 into `Other`; NULL/empty
    `KILMES_SALIS` becomes the trailing `Unknown` item. Sorted by `count`
    desc within the top-15.
  - Mount `GET /api/v1/vehicles/stats/by-origin` in `routes.py` with
    `current_active_user` + optional `snapshot_date` query param. Reuse
    the empty-DB-404 pattern established by T01–T03 of
    `fleet-overview-dashboard`.

## T04 — Backend: `GET /stats/origin-by-year` (REQ-2)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_stats_origins.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests FIRST (2): populated (assert stable key set across
    every year bucket = 5 top codes + `Other`; per-year totals match
    fixture; 21-year window present even when fixture has rows in only 2
    years), empty-DB 404.
  - Implement `services.stats_origin_by_year`. Two-step: (1) SQL CTE picks
    the top-5 `KILMES_SALIS` codes by total count over the 20-year
    window; (2) `GROUP BY EXTRACT(YEAR FROM PIRM_REG_DATA_LT),
    KILMES_SALIS` over the same window. Pad zero-count years in Python
    so every year in `[snapshot_year - 20, snapshot_year]` (21 entries)
    has the full top-5 + `Other` key set.
  - Window: `EXTRACT(YEAR FROM PIRM_REG_DATA_LT) BETWEEN
    EXTRACT(YEAR FROM CURRENT_DATE) - 20 AND EXTRACT(YEAR FROM
    CURRENT_DATE)`. Rows with NULL `PIRM_REG_DATA_LT` excluded entirely.
    Origins outside top-5 (including NULL/empty `KILMES_SALIS`) roll into
    `Other` per year.
  - Mount `GET /api/v1/vehicles/stats/origin-by-year`.

## T05 — Backend: `GET /stats/origin-by-county` (REQ-3)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_stats_origins.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests FIRST (2): populated (assert each fixture
    (county, top-origin) cell appears with expected count; cells with
    `count == 0` may be omitted; origins outside top-10 absent),
    empty-DB 404.
  - Implement `services.stats_origin_by_county`. CTE picks top-10
    `KILMES_SALIS` codes globally; main query joins `apskritis` lookup +
    `GROUP BY apskritis_code, kilmes_salis` filtered to the top-10 set.
    Returns `top_origins`, `counties` (all counties in snapshot ≤10),
    `items` (one entry per non-zero cell).
  - Mount `GET /api/v1/vehicles/stats/origin-by-county`.

## T06 — Backend: `GET /stats/brand-by-origin` (REQ-4)

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_stats_origins.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests FIRST (2): populated (top-10 brands × top-5
    origins + `Other`; assert stable key set; per-brand sums equal
    `total`; `Nuasmeninta` may legitimately appear), empty-DB 404.
  - Implement `services.stats_brand_by_origin`. Two CTEs: (a) top-10
    brands by total count, (b) top-5 origins globally. Main query groups
    by `marke_code, kilmes_salis_code` filtered to the top-10 brand set;
    Python rollup buckets origins outside top-5 (including NULL/empty)
    into `Other` per brand. Sorted by `total` desc.
  - Mount `GET /api/v1/vehicles/stats/brand-by-origin`.

## T07 — Backend: `GET /stats/avg-age-by-origin` (REQ-5)

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_stats_origins.py`
- **Depends**: T06
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests FIRST (2): populated (top-10 origins by count;
    `avg_age_years` = `AVG(vehicle_age_years)` rounded to 1dp; rows with
    NULL `vehicle_age_years` excluded from mean but counted in `count`;
    origin where every row has NULL → `avg_age_years: null`; values
    match a hand-computed reference), empty-DB 404.
  - Implement `services.stats_avg_age_by_origin`. Single SQL: `GROUP BY
    KILMES_SALIS` with `COUNT(*)` and `AVG(vehicle_age_years)
    FILTER (WHERE vehicle_age_years IS NOT NULL)`; restrict to top-10 by
    count; sort by `count` desc. NULL/empty `KILMES_SALIS` excluded
    (this endpoint reports per-origin and Unknown is meaningless for an
    age-by-origin chart).
  - Mount `GET /api/v1/vehicles/stats/avg-age-by-origin`.

## T08 — Backend: `GET /stats/origin-bloc-breakdown` (REQ-6)

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_stats_origins.py`
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests FIRST (2): populated (4 buckets ALWAYS present in
    fixed order Domestic / EU / Non-EU / Unknown, even when count == 0;
    assignment matches the bloc-rule decision tree; fixture covers all
    four buckets), empty-DB 404.
  - Implement `services.stats_origin_bloc_breakdown`. Single SQL with a
    CASE expression projecting bucket name from `KILMES_SALIS`:
    - `WHEN kilmes_salis IS NULL OR kilmes_salis = '' THEN 'Unknown'`
    - `WHEN kilmes_salis = 'LTU' THEN 'Domestic'`
    - `WHEN kilmes_salis IN (<EU_MEMBER_ISO3 binding>) THEN 'EU'`
    - `ELSE 'Non-EU'`
    Group by bucket. Python post-step ensures all 4 buckets are present
    in the fixed order even if a bucket has zero rows.
  - Mount `GET /api/v1/vehicles/stats/origin-bloc-breakdown`.

## T09 — Frontend: `lib/importOrigins.ts` API client + types

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/lib/importOrigins.ts` (new)
  - `frontend/src/lib/importOrigins.test.ts` (new)
- **Depends**: T08
- **Accept**: `cd frontend && npx vitest run src/lib/importOrigins.test.ts`
  green AND `make check-frontend` green.
- **Description**:
  - Mirror `frontend/src/lib/dashboard.ts` exactly: hand-rolled `fetch`
    with `credentials: "include"`; 401 → `AuthUnauthorizedError`;
    network errors → `AuthNetworkError`; 404 (only meaningful for
    `/snapshots/latest`) → `DashboardEmptyError` (re-import or alias).
  - Export 6 `*QueryOptions()` factories — one per stats endpoint. Each
    pins `staleTime: 30_000`, `retry: (n, err) => !(err instanceof
    AuthUnauthorizedError)`. The `/snapshots/latest` factory may be
    re-exported from `lib/dashboard.ts` rather than redefined.
  - Export TypeScript interfaces matching the backend Pydantic shapes
    verbatim (snake_case preserved).
  - Export `importOriginsQueryKeyPrefix = ["vehicles", "stats",
    "import-origins"] as const` for the Retry button to invalidate.
  - Tests: `vi.spyOn(global, "fetch")` for 200 / 401 / network-error
    paths per helper.

## T10 — Frontend: `OriginBlocDonut` + `OriginBar` components

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/ImportOrigins/OriginBlocDonut.tsx` (new)
  - `frontend/src/components/ImportOrigins/OriginBlocDonut.test.tsx` (new)
  - `frontend/src/components/ImportOrigins/OriginBar.tsx` (new)
  - `frontend/src/components/ImportOrigins/OriginBar.test.tsx` (new)
- **Depends**: T09
- **Accept**: `cd frontend && npx vitest run src/components/ImportOrigins/`
  green AND `make check-frontend` green.
- **Description**:
  - Write failing tests FIRST. For the donut: assert it mounts a Recharts
    `<PieChart>` (`.recharts-pie-sector`) with exactly 4 slices in the
    fixed order `Domestic`, `EU`, `Non-EU`, `Unknown`; assert the slice
    label strings appear byte-exact in the DOM.
  - For the bar chart: assert `<BarChart>` (`.recharts-bar-rectangle`)
    renders the expected number of bars given a top-15 + `Other` payload;
    assert the byte-exact `"Other"` label appears.
  - Implement components: each accepts a typed `data` prop matching
    `StatsOriginBlocBreakdown` / `StatsByOrigin`. Donut uses Recharts
    `<PieChart>` with `innerRadius > 0`. Bar uses Recharts `<BarChart>`.
    Wrap in `<ResponsiveContainer>`.

## T11 — Frontend: `OriginByYearArea` + `BrandByOriginBar` + `AvgAgeByOriginBar`

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/ImportOrigins/OriginByYearArea.tsx` (new)
  - `frontend/src/components/ImportOrigins/OriginByYearArea.test.tsx` (new)
  - `frontend/src/components/ImportOrigins/BrandByOriginBar.tsx` (new)
  - `frontend/src/components/ImportOrigins/BrandByOriginBar.test.tsx` (new)
  - `frontend/src/components/ImportOrigins/AvgAgeByOriginBar.tsx` (new)
  - `frontend/src/components/ImportOrigins/AvgAgeByOriginBar.test.tsx` (new)
- **Depends**: T10
- **Accept**: `cd frontend && npx vitest run src/components/ImportOrigins/`
  green AND `make check-frontend` green.
- **Description**:
  - Write failing tests FIRST per component:
    - Area: assert `<AreaChart>` renders 6 stacked series (5 top + `Other`)
      across 21 year ticks given a hand-crafted payload.
    - BrandByOriginBar: assert `<BarChart layout="vertical">` renders 10
      brand bars × 6 stacks (5 top + `Other`).
    - AvgAgeByOriginBar: assert `<BarChart>` renders ≤10 bars with
      `avg_age_years` as the y-value.
  - Implement components: each accepts a typed `data` prop matching the
    corresponding API shape. Transform via a single `.map(...)` inside
    the component. Wrap in `<ResponsiveContainer>`.

## T12 — Frontend: `OriginCountyMatrix` Chakra-Grid component

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/ImportOrigins/OriginCountyMatrix.tsx` (new)
  - `frontend/src/components/ImportOrigins/OriginCountyMatrix.test.tsx` (new)
- **Depends**: T11
- **Accept**: `cd frontend && npx vitest run src/components/ImportOrigins/OriginCountyMatrix.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Write failing test FIRST: given a fixture payload with 10 top origins
    × 10 counties, assert the rendered DOM contains exactly 10 rows × 10
    cols = 100 data cells (query by `data-testid` on each cell, e.g.
    `data-testid={\`cell-\${countyCode}-\${originCode}\`}`); assert the
    container has `data-testid="origin-county-matrix"`. Cover the
    cells-with-zero-count case (absence-as-zero per REQ-3) by passing a
    payload where some `(county, origin)` tuples are omitted from
    `items` and asserting those cells render with `0`.
  - Implement using Chakra `<Grid templateColumns="repeat(11, 1fr)">`
    (1 label column + 10 origin columns) and 11 rows (1 header + 10
    counties). Reuse the styling pattern from `dashboard-age-mileage`'s
    `<AgeMileageMatrix>` if present in the codebase; otherwise apply a
    simple per-cell color scale based on `count / max`. NOT Recharts.

## T13 — Frontend: `/import-origins` route shell — header + state machine

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/routes/_layout/import-origins.tsx` (new)
  - `frontend/src/routes/_layout/-import-origins.test.tsx` (new)
  - `frontend/src/routeTree.gen.ts` (auto-regenerated)
- **Depends**: T12
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-import-origins.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Hoist the 4 frozen UI strings into module-level `const`s at the top
    of `import-origins.tsx` (byte-exact per spec Constraints):
    - `EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."`
    - `LOADING_ARIA_LABEL = "Loading import-origins dashboard"`
    - `ERROR_COPY = "Failed to load import-origins data."`
    - `HEADER_PATTERN = (date) => \`Vehicle import origins — data as of \${date}\``
  - Write failing tests FIRST in `-import-origins.test.tsx` mirroring the
    `fleet-overview-dashboard` T05 pattern:
    - Loading: mock `/snapshots/latest` pending → assert
      `getByLabelText("Loading import-origins dashboard")` present.
    - Empty: mock `/snapshots/latest` 404 → assert byte-exact empty-state
      copy AND `vi.spyOn(global, "fetch")` was NOT called for any
      `/api/v1/vehicles/stats/(by-origin|origin-by-year|origin-by-county|brand-by-origin|avg-age-by-origin|origin-bloc-breakdown)` URL.
    - Error: mock `/snapshots/latest` 200 + `/stats/by-origin` 500 →
      assert byte-exact `Failed to load import-origins data.` AND
      clicking Retry calls
      `queryClient.invalidateQueries({ queryKey: ["vehicles", "stats",
      "import-origins"] })`.
    - Header byte-exact: `/snapshots/latest` 200 returning
      `{snapshot_date: "2026-01-01", ...}` + all 6 stats happy → assert
      `Vehicle import origins — data as of 2026-01-01`.
  - Implement the route component as a `createFileRoute("/_layout/import-origins")`
    module. Gate on `useQuery(latestSnapshotQueryOptions())`. 404 →
    empty state; pending → spinner; 200 → fan out 6 `useQuery(...)`,
    aggregate loading/error states; on success render header + a
    placeholder `<div data-testid="charts-grid" />` (filled in T14).
  - Run `cd frontend && npm run dev` (or build) once locally so the
    TanStack Router plugin re-emits `routeTree.gen.ts`; commit the
    regenerated tree.

## T14 — Frontend: wire 6 widgets into the dashboard grid

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/routes/_layout/import-origins.tsx`
  - `frontend/src/routes/_layout/-import-origins.test.tsx`
- **Depends**: T13
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-import-origins.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Replace the `data-testid="charts-grid"` placeholder with a
    `<SimpleGrid columns={{base: 1, md: 2, lg: 3}}>` holding the 6
    widgets in this order:
    1. `<OriginBlocDonut data={blocData} />`
    2. `<OriginBar data={byOriginData} />`
    3. `<OriginByYearArea data={byYearData} />`
    4. `<OriginCountyMatrix data={byCountyData} />`
    5. `<BrandByOriginBar data={brandData} />`
    6. `<AvgAgeByOriginBar data={avgAgeData} />`
  - Each widget receives its `data` prop from the corresponding
    `useQuery` result. Pass `data-testid` wrappers
    (`chart-origin-bloc`, `chart-origin-bar`, `chart-origin-year`,
    `chart-origin-county`, `chart-brand-origin`, `chart-avg-age`) so
    integration tests can locate each.
  - Extend `-import-origins.test.tsx` with an assertion that all 6
    `data-testid` wrappers are present when all queries succeed; verify
    the 4 frozen UI strings are still byte-exact.

## T15 — Frontend: sidebar entry `Import Origins`

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx`
  - `frontend/src/components/Common/Sidebar.test.tsx`
- **Depends**: T14
- **Accept**: `cd frontend && npx vitest run src/components/Common/`
  green AND `make check-frontend` green.
- **Description**:
  - Update the sidebar test FIRST (failing): assert a new entry with
    label byte-exact `Import Origins` linking to `/import-origins`
    appears; assert all existing entries are unchanged in label, target,
    and order; assert total nav-item count increased by 1.
  - Add the `Import Origins` entry to `Sidebar.tsx` (placed beneath the
    other dashboard entries — `Fleet Overview`, `Age & Mileage`, brand
    & model, in the same group). Do NOT change any other label, target,
    or icon.

## T16 — Frontend: integration flow test

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/routes/_layout/-import-origins-flow.test.tsx` (new)
- **Depends**: T15
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-import-origins-flow.test.tsx`
  green AND `make check-frontend` green AND `make check-backend` green
  (no backend regression).
- **Description**:
  - Mount the `/import-origins` route inside a TanStack Router
    `RouterProvider` (same pattern as the fleet-overview integration
    test) with all 7 fetches mocked happy-path:
    - `/snapshots/latest` → `{snapshot_date: "2026-01-01", row_count: 20,
      imported_at: "2026-01-01T00:00:00Z"}`.
    - 6 `/stats/*` endpoints → realistic-shaped payloads exercising each
      widget (≥6 origins for the bar; ≥2 years for the area; ≥3 counties
      × ≥3 origins for the heatmap; ≥4 brands for the brand×origin chart;
      ≥4 origins for avg-age; all 4 buckets for bloc).
  - Assert in a single test:
    - Header byte-exact: `Vehicle import origins — data as of 2026-01-01`.
    - Bloc donut shows 4 slices via `.recharts-pie-sector` count == 4
      AND slice labels `Domestic`, `EU`, `Non-EU`, `Unknown` present in
      the DOM.
    - All 6 `data-testid` chart wrappers present
      (`chart-origin-bloc`, `chart-origin-bar`, `chart-origin-year`,
      `chart-origin-county`, `chart-brand-origin`, `chart-avg-age`).
    - No spinner (`queryByLabelText("Loading import-origins dashboard")`
      null) and no error alert (`queryByText("Failed to load
      import-origins data.")` null).
  - Add a separate test for the empty path: mock `/snapshots/latest`
    404; assert byte-exact empty-state copy AND zero
    `/api/v1/vehicles/stats/*` requests issued.

## T17 — qa-engineer browser-probe (two-pass: populated + empty)

- **Status**: ⬜ pending
- **Boundary**:
  - `docs/specs/dashboard-import-origins/notes.md` (append findings)
  - `backend/tests/fixtures/sample-50.csv` (use existing — created by
    `fleet-overview-dashboard` T09; do NOT regenerate unless absent)
- **Depends**: T16
- **Accept**: notes.md updated with both passes' screenshots + network
  log + console log; manual verification via `make backend-dev` +
  `make frontend-dev` confirms both passes pass acceptance per REQ-15.
- **Description**:
  - This is a qa-engineer (NOT implementer) task per ADR-0020. Browser
    probe runs MANUALLY against the live dev stack — NOT via the
    autonomous `/loop` gate.
  - **Pass 1 — populated**:
    - `cd backend && uv run python -m app.modules.vehicles.cli ingest
      --csv tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`.
    - `make backend-dev` + `make frontend-dev` (background processes).
    - Sign in via the seeded admin (`AUTH_ADMIN_SEED_PASSWORD` from
      `.env`).
    - Navigate to `/import-origins`. Capture: console log, network log,
      DOM screenshot.
    - Assert byte-exact: `Vehicle import origins — data as of 2026-01-01`.
    - Assert: bloc donut shows 4 slices.
    - Assert: 5 Recharts SVGs present (`.recharts-surface` count
      including the donut == 5).
    - Assert: `<OriginCountyMatrix>` rendered (`data-testid="origin-county-matrix"`).
    - Assert: no console errors.
    - Assert: all 6 `/api/v1/vehicles/stats/*` requests returned 200.
  - **Pass 2 — empty**:
    - Truncate `vehicle_snapshots` + `import_log`.
    - Reload `/import-origins`. Capture: console log, network log, DOM
      screenshot.
    - Assert byte-exact empty-state copy is visible.
    - Assert: NO request to any `/api/v1/vehicles/stats/*` URL was
      issued (only `/snapshots/latest` returning 404).
    - Assert: sidebar `Import Origins` entry visible and links to
      `/import-origins`.
  - Append findings (screenshots + network log excerpts + console log
    excerpts + both pass/fail outcomes) to `notes.md` under
    `## REQ-15 browser-probe findings`.

---

## Implementation notes

Appended by implementer/debugger/qa-engineer. One section per task.

### T01 notes

- Added 13 Pydantic shapes (envelope + item per REQ-1..REQ-6) to `schemas.py`
  + extended `__all__`; same `from_attributes=True` ConfigDict pattern as the
  rest of the module. `BlocBreakdownItem.bloc` uses `Literal["Domestic","EU",
  "Non-EU","Unknown"]` to lock the 4-bucket vocabulary at the type layer.
- Hand-crafted `sample-origins.csv` (20 rows, 69 cols) covering 18 distinct
  KILMES_SALIS codes (10 EU members + LTU + 7 Non-EU + 1 empty), 3 counties
  (VIL/KAU/KLA), 15 brands, 16 unique PIRM_REG_DATA_LT years, 1 NULL
  GAMYBOS_METAI. Exceeds the ≥17-distinct-codes bar so REQ-1 "Other" rolls.
- Ruff RUF002 flagged an ambiguous "x" multiplication sign in a docstring;
  swapped to ASCII "x" (kept "≤" — that one isn't flagged).

### T02 notes

- Added `EU_MEMBER_ISO3` (26-member frozenset, LTU excluded) + 5 top-N
  caps (`TOP_N_ORIGIN_BAR=15`, `_HEATMAP=10`, `_AREA=5`, `TOP_N_BRAND=10`,
  `ORIGIN_BY_YEAR_WINDOW=20`) as module-level constants in `services.py`,
  placed beside the existing `URBAN_MUNICIPALITIES` frozenset.
- 8 drift-pin unit tests in `tests/vehicles/test_eu_member_iso3.py`.
- Ruff SIM300 forced literal-on-left (`canonical == EU_MEMBER_ISO3`),
  mirroring the project's `URBAN_MUNICIPALITIES` test pattern.

### T03 notes

- Implemented `services.stats_by_origin` (single GROUP BY kilmes_salis with
  Python top-15 + Other + Unknown rollup, mirroring `stats.stats_by_body_type`)
  and mounted `GET /api/v1/vehicles/stats/by-origin` reusing the
  empty-DB-404 pattern via `services.resolve_snapshot_date`.
- Empty-string `kilmes_salis` is normalised to NULL at ingest by
  `_str_or_none`, so the Python rollup defensively buckets BOTH NULL and
  ""→Unknown and ALSO appends Other/Unknown only when their counts > 0
  (mirrors the body-type "omit when zero" semantic).
- 18 distinct named codes in `sample-origins.csv`; 15 land in top-15 (DEU=2
  + 14 singletons), 3 → Other, 1 NULL → Unknown; 16+3+1 == 20 fixture rows.
- Forward-ref `StatsByOrigin` return type forced a TYPE_CHECKING-block import
  in `services.py` (F821 under future-annotations); also exported the 5 top-N
  caps + EU_MEMBER_ISO3 + new helper in `__all__`.

### T04 notes

- Implemented `services.stats_origin_by_year` (two SQL round-trips: top-5 picker
  over the 20-yr window with desc(count)+code-asc tiebreak, then GROUP BY
  EXTRACT(YEAR), kilmes_salis over the same window) and mounted
  `GET /api/v1/vehicles/stats/origin-by-year` mirroring the T03 empty-DB-404
  pattern via `services.resolve_snapshot_date`.
- Pinned snapshot_date semantics to `snapshot_date.year` (not `CURRENT_DATE`)
  so the test against the 2026-01-01 fixture is deterministic — task spec
  text said `CURRENT_DATE` but orchestrator clarified it must be tied to
  `snapshot_date`'s year.
- Origin selection: code-asc tiebreak over the singletons gives top-5
  `["DEU", "AUS", "CAN", "CHE", "CZE"]` for the fixture; the empty-KILMES_SALIS
  row + GBR/ESP/FRA/ITA/JPN/KOR/LTU/NLD/NOR/POL/ROU/SWE/USA/POL all roll into
  per-year `Other`.
- Window padding: every year in `[2006, 2026]` (21 entries) seeded with
  full top-5 + `Other` zero-cell BEFORE merging SQL rows so zero-count years
  carry the full key set.
- ruff SIM108 + E501 forced an interim `is_top` boolean instead of an inline
  ternary that exceeded 90 cols.

### T05 notes

- Implemented `services.stats_origin_by_county` — two SQL round-trips: top-10
  picker over non-NULL/non-empty `KILMES_SALIS` (count desc, code asc tiebreak),
  then per-(apskritis_code, kilmes_salis) GROUP BY filtered to the top-10 set
  via INNER JOIN on `Apskritis`. A separate small GROUP BY over `Apskritis` x
  `VehicleSnapshot` enumerates counties present in the snapshot so zero-cell
  counties still appear in `counties` (frontend renders the row label).
- Fixture top-10 = {DEU, AUS, CAN, CHE, CZE, ESP, FRA, GBR, ITA, JPN}; 11
  non-zero cells across VIL/KAU/KLA. The 9 non-top-10 origins (LTU, NLD, POL,
  ROU, SWE, USA, KOR, NOR, "") drop out entirely per REQ-3 — no `Other` column.
- Forward-ref `StatsOriginByCounty` added to the TYPE_CHECKING import block
  alongside the existing T03/T04 schemas + `__all__` extended.

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty)

### T09 notes

- (empty)

### T10 notes

- (empty)

### T11 notes

- (empty)

### T12 notes

- (empty)

### T13 notes

- (empty)

### T14 notes

- (empty)

### T15 notes

- (empty)

### T16 notes

- (empty)

### T17 notes

- (empty)

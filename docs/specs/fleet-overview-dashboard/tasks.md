# Tasks: Fleet Overview Dashboard

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commits**: NO auto-commit for this spec. The implementer leaves the
  working tree dirty for human review unless the orchestrator explicitly
  authorizes a commit. (The data-ingestion-tp loop's auto-commit override
  does NOT carry over.)
- **Gate**: every task that touches backend code MUST pass
  `make check-backend`; every task that touches frontend code MUST pass
  `make check-frontend`. T08 + T09 require BOTH.
- **TDD**: every implementer task starts by writing a failing test, then
  the minimum code to make it green. Tests live next to the boundary
  files listed in each task.

---

## T01 — Backend: `/stats/total` endpoint + empty-DB 404 contract

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py` (new)
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_stats.py` (new)
  - `backend/tests/vehicles/fixtures/sample-stats.csv` (new — ~10 rows
    spanning ≥2 categories, ≥2 fuels, both owner types, ≥2 counties,
    ≥4 distinct `GAMYBOS_METAI` values, ≥1 active (`DAE_STATUSAS=T`)
    + ≥1 deregistered (`DAE_STATUSAS=N`)).
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write the fixture CSV first (~10 hand-crafted rows, valid against
    the publisher's 69-column header).
  - Write failing tests for `GET /api/v1/vehicles/stats/total`:
    - **Populated**: ingest the fixture; assert response shape +
      `total_active`, `total_deregistered`, `total` match the fixture.
    - **Empty DB**: no fixture; assert 404 + body
      `{"detail": "no snapshots ingested yet"}`.
    - **Auth**: unauthenticated request returns 401 (mirrors
      `/snapshots/latest`).
    - **Explicit `snapshot_date`**: pin a non-existent date; assert 200
      with all three counts == 0 (no 404 when explicitly pinned).
  - Implement `stats_total` helper in
    `backend/app/modules/vehicles/stats.py` as a single SQLAlchemy
    `select` with a CASE-counting `dae_statusas.code` join.
  - Add `StatsTotal` Pydantic schema to `schemas.py`.
  - Mount `GET /stats/total` in `routes.py` with `current_active_user`
    + optional `snapshot_date` query param. 404 if
    `resolve_snapshot_date(session, explicit) is None` AND `explicit`
    was None.
  - Hardcode the empty-DB body string `"no snapshots ingested yet"` to
    match `/snapshots/latest`.
  - Establishes the auth + snapshot-defaulting + empty-DB-404 pattern
    that T02 + T03 follow.

## T02 — Backend: `/stats/by-category` + `/stats/by-fuel` + `/stats/by-owner-type`

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_stats.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing populated + empty-DB tests for all three endpoints
    (6 tests total). Reuse the `sample-stats.csv` fixture from T01.
  - Each endpoint follows the same shape:
    `{"snapshot_date": ..., "items": [{"<dim>_code": str,
    "<dim>_description_en": str | null, "count": int}, ...]}` sorted
    by `count` desc.
  - For `by-owner-type`, `description_en` is intentionally OMITTED
    (REQ-4 acceptance: only `vald_tipas_code` + `count`).
  - Rows with NULL FK (`kategorija_klase_id IS NULL` etc.) collapse
    into a single `{"<dim>_code": "Unknown", "<dim>_description_en":
    null, "count": N}` entry — only included when N > 0.
  - All three SQL queries use `LEFT JOIN <lookup>` + `GROUP BY` +
    `ORDER BY count DESC`.
  - Add `StatsByCategory` / `StatsByFuel` / `StatsByOwnerType` schemas
    plus their `*StatItem` row models.
  - Mount the three routes; reuse the empty-DB-404 pattern from T01.

## T03 — Backend: `/stats/by-county` + `/stats/by-age`

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_stats.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing populated + empty-DB tests for both endpoints
    (4 tests total).
  - `by-county` mirrors T02's shape but joins through `apskritis`
    (≤10 LT counties + optional `Unknown` bucket).
  - `by-age` requires a CASE expression on `vehicle_age_years` to
    project the 7 fixed buckets:
    `"<3 yrs"`, `"3-5"`, `"6-10"`, `"11-15"`, `"16-20"`, `">20"`,
    `"unknown"` (NULL `vehicle_age_years`). The response items list
    is ALWAYS 7 items long, in this fixed order, INCLUDING zero-count
    buckets — assert via byte-exact list comparison.
  - Implement the age-bucket SQL via `case((cond1, "<3 yrs"), ...,
    else_="unknown")` group key — single round trip.
  - Add `StatsByCounty` / `StatsByAge` schemas + their item models.
  - Mount both routes; the spec's REQ-7 empty-DB matrix now covers all
    6 endpoints — keep the assertion in T01's empty-DB test pattern.

## T04 — Frontend: `lib/dashboard.ts` API client + types

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/lib/dashboard.ts` (new)
  - `frontend/src/lib/dashboard.test.ts` (new — colocated; not a route file)
- **Depends**: T03
- **Accept**: `cd frontend && npx vitest run src/lib/dashboard.test.ts` green
  AND `make check-frontend` green.
- **Description**:
  - Mirror the structure of `lib/settings.ts`: hand-rolled `fetch` with
    `credentials: "include"`, 401 → `AuthUnauthorizedError`, network
    errors → `AuthNetworkError` (re-imported from `lib/auth`).
  - Export 7 `*QueryOptions()` factories (one per stats endpoint plus
    one for `/snapshots/latest`). Each pins
    `staleTime: 30_000`, `retry: (n, err) => !(err instanceof
    AuthUnauthorizedError)`.
  - Export TypeScript interfaces matching the backend Pydantic shapes
    verbatim (snake_case preserved across the boundary, same as
    `lib/table.ts` Page type).
  - Export `dashboardStatsQueryKeyPrefix = ["vehicles", "stats"] as const`
    so the error-state Retry button can call
    `queryClient.invalidateQueries({queryKey: ["vehicles", "stats"]})`.
  - Write failing tests for each helper using `vi.spyOn(global,
    "fetch")` (matches the `lib/auth.test.ts` pattern):
    - 200 → typed payload returned.
    - 401 → throws `AuthUnauthorizedError`.
    - 404 (only meaningful for `/snapshots/latest`) → typed sentinel
      OR specific error class — match the data-ingestion-tp client
      pattern; if it doesn't have one, throw a typed
      `DashboardEmptyError` so callers can `instanceof`-check.
    - Network error → throws `AuthNetworkError`.

## T05 — Frontend: dashboard route shell — header + totals + 4 frozen UI strings

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/routes/_layout/index.tsx` (rewrite)
  - `frontend/src/routes/_layout/-index.test.tsx` (new — `-` prefix
    mandatory inside `routes/_layout/` per the TanStack Router file-based
    discovery convention)
- **Depends**: T04
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-index.test.tsx` green
  AND `make check-frontend` green.
- **Description**:
  - Hoist the 4 frozen UI strings into module-level `const`s at the top
    of `routes/_layout/index.tsx`:
    ```ts
    const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
    const LOADING_ARIA_LABEL = "Loading dashboard data"
    const ERROR_COPY = "Failed to load dashboard data."
    const HEADER_PATTERN = (date: string) => `Lithuanian vehicle fleet — data as of ${date}`
    ```
  - Write failing tests in `-index.test.tsx`:
    - **Loading**: mock `/snapshots/latest` pending → assert
      `getByLabelText("Loading dashboard data")` is in the DOM.
    - **Empty**: mock `/snapshots/latest` 404 → assert
      `getByText("No vehicle data has been imported yet. Contact your administrator.")`
      AND `vi.spyOn(global, "fetch")` was NOT called for any
      `/api/v1/vehicles/stats/*` URL.
    - **Error**: mock `/snapshots/latest` 200 + `/stats/total` 500 →
      assert `getByText("Failed to load dashboard data.")` AND clicking
      Retry calls `queryClient.invalidateQueries({queryKey: ["vehicles",
      "stats"]})` (use `vi.spyOn(queryClient, "invalidateQueries")`).
    - **Header byte-exact**: mock `/snapshots/latest` 200 returning
      `{snapshot_date: "2026-01-01", ...}` + all stats fetches happy →
      assert `getByText("Lithuanian vehicle fleet — data as of 2026-01-01")`.
    - **Totals card**: assert `total_active` rendered as the prominent
      number; `total_deregistered` and `total` as secondary lines.
  - Implement the route component:
    - Gate on `useQuery(latestSnapshotQueryOptions())`. 404 → empty
      state; pending → spinner; 200 → continue.
    - Fan out 6 `useQuery(...)` calls (one per stats endpoint).
    - Aggregate loading: any pending → spinner.
    - Aggregate error: any error → error alert + Retry button (reuses
      the `<DataTable>` retry button styling per REQ-12).
    - All success → render header + totals card + a placeholder
      `<div data-testid="charts-grid" />` (T06 fills it with 5 charts).
  - Replace the existing placeholder content; the file must be a valid
    TanStack Router `createFileRoute("/_layout/")` module.

## T06 — Frontend: 5 Recharts visualizations + wire into dashboard

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/FleetOverview/CategoryChart.tsx` (new)
  - `frontend/src/components/FleetOverview/FuelChart.tsx` (new)
  - `frontend/src/components/FleetOverview/OwnerTypeChart.tsx` (new)
  - `frontend/src/components/FleetOverview/CountyChart.tsx` (new)
  - `frontend/src/components/FleetOverview/AgeChart.tsx` (new)
  - `frontend/src/components/FleetOverview/CategoryChart.test.tsx` (new)
  - `frontend/src/components/FleetOverview/FuelChart.test.tsx` (new)
  - `frontend/src/components/FleetOverview/OwnerTypeChart.test.tsx` (new)
  - `frontend/src/components/FleetOverview/CountyChart.test.tsx` (new)
  - `frontend/src/components/FleetOverview/AgeChart.test.tsx` (new)
  - `frontend/src/routes/_layout/index.tsx` (extend — replace
    `data-testid="charts-grid"` placeholder with the 5 chart components
    inside a responsive `<SimpleGrid>`)
- **Depends**: T05
- **Accept**: `cd frontend && npx vitest run` green AND
  `make check-frontend` green.
- **Description**:
  - Per-chart pattern (each ~30 LOC):
    - Accept a typed `data: <CorrespondingApiShape>` prop.
    - Transform the API shape (`{<dim>_code, <dim>_description_en,
      count}`) into Recharts' `[{name, value}, ...]` shape via a
      single `.map(...)` inside the component.
    - Render `<BarChart>` for category / fuel / county / age;
      `<PieChart>` for owner type (REQ-10 acceptance).
    - Wrap in `<ResponsiveContainer width="100%" height={...}>` so
      grid layout is fluid.
  - Per-chart test (each ~20 LOC): mount with hand-crafted data; assert
    `container.querySelectorAll(".recharts-bar-rectangle")` (or
    `.recharts-pie-sector` for the pie) returns the expected count;
    assert `container.querySelector(".recharts-surface")` is present.
    Tests run inside vitest's jsdom environment; Recharts emits
    deterministic class names suitable for query-selector assertions.
  - In `routes/_layout/index.tsx`, replace the `data-testid="charts-grid"`
    placeholder with a `<SimpleGrid columns={{base: 1, md: 2, lg: 3}}>`
    holding the 5 chart components. Pass each chart's `data` from the
    corresponding `useQuery` result.
  - Verify the 4 frozen UI strings are still byte-exact in the
    `-index.test.tsx` tests from T05 (no regression).

## T07 — Frontend: sidebar label rename (`Overview` → `Fleet Overview`)

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx`
  - `frontend/src/components/Common/Sidebar.test.tsx` (if it exists; else
    create alongside)
- **Depends**: T06
- **Accept**: `cd frontend && npx vitest run src/components/Common/`
  green AND `make check-frontend` green.
- **Description**:
  - The current sidebar entry for `/` reads `"Overview"`. REQ-8 requires
    the label become `"Fleet Overview"` (the link target `/` is
    unchanged).
  - If `Sidebar.test.tsx` exists and asserts the `"Overview"` label,
    update the assertion to `"Fleet Overview"` FIRST (failing test),
    then change the source.
  - If `Sidebar.test.tsx` does NOT exist, create a minimal one
    asserting both: (a) the link targeting `/` shows the label
    `"Fleet Overview"`, (b) all 8 nav items render in the expected
    order. Use the existing pattern from any nearby `*.test.tsx` in
    `components/Common/`.
  - Do NOT change any other nav label, target, or icon.

## T08 — Frontend: integration flow test

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` (new —
    `-` prefix mandatory)
- **Depends**: T07
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-fleet-overview-flow.test.tsx`
  green AND `make check-frontend` green AND `make check-backend` green
  (no backend regression).
- **Description**:
  - Mount the dashboard route inside a TanStack Router `RouterProvider`
    (same setup pattern as the existing `_layout` route tests) with all
    7 fetches mocked happy-path:
    - `/snapshots/latest` → `{snapshot_date: "2026-01-01", row_count:
      10, imported_at: "2026-01-01T00:00:00Z"}`.
    - 6 `/stats/*` endpoints → realistic-shaped happy-path payloads
      (use ≥3 buckets per dimension so charts render multiple bars).
  - Assert ALL of the following in a single test:
    - Header byte-exact: `Lithuanian vehicle fleet — data as of 2026-01-01`.
    - Totals card: `total_active` value rendered.
    - All 5 chart containers present (query by `data-testid` on each
      chart wrapper, e.g. `data-testid="chart-category"`).
    - No spinner (`queryByLabelText("Loading dashboard data")` returns
      null).
    - No error alert (`queryByText("Failed to load dashboard data.")`
      returns null).
  - Also add a separate test asserting the empty-state path is
    integration-correct: mock `/snapshots/latest` 404; assert the
    empty-state copy is in the DOM AND no `/stats/*` request was issued
    (`vi.spyOn(global, "fetch")`).

## T09 — qa-engineer browser-probe (two-pass: empty + populated)

- **Status**: ⬜ pending
- **Boundary**:
  - `docs/specs/fleet-overview-dashboard/notes.md` (append findings)
  - `backend/tests/fixtures/sample-50.csv` (create if absent — ~50 rows
    extracted from `src/data/Atviri_TP_parko_duomenys.csv` preserving
    the publisher's CSV header)
- **Depends**: T08
- **Accept**: notes.md updated with both passes' screenshots + network
  log + console log; manual verification via `make backend-dev` +
  `make frontend-dev` confirms both passes pass acceptance per REQ-15.
- **Description**:
  - This is a qa-engineer (not implementer) task per ADR-0020. Browser
    probe runs MANUALLY against the live dev stack — NOT via the
    autonomous `/loop` gate.
  - **Pass 1 — empty DB**:
    - Ensure `vehicle_snapshots` and `import_log` are empty (or use a
      fresh testcontainer DB).
    - `make backend-dev` + `make frontend-dev` (background processes).
    - Sign in via the seeded admin (`AUTH_ADMIN_SEED_PASSWORD` from
      `.env`).
    - Navigate to `/`. Capture: console log, network log, DOM screenshot.
    - Assert byte-exact: `No vehicle data has been imported yet.
      Contact your administrator.` is visible.
    - Assert: NO request to any `/api/v1/vehicles/stats/*` URL was
      issued (only `/snapshots/latest` returning 404).
    - Assert: sidebar shows `Fleet Overview` (not `Overview`) for the
      `/` link.
  - **Pass 2 — populated**:
    - Run `cd backend && uv run python -m app.modules.vehicles.cli
      ingest --csv tests/fixtures/sample-50.csv --snapshot-date
      2026-01-01` (creates the fixture inline if it doesn't exist:
      `head -n 51 src/data/Atviri_TP_parko_duomenys.csv >
      backend/tests/fixtures/sample-50.csv` — preserves header + 50
      data rows).
    - Reload `/`. Capture: console log, network log, DOM screenshot.
    - Assert byte-exact: header text matches
      `Lithuanian vehicle fleet — data as of 2026-01-01`.
    - Assert: totals card shows non-zero `total_active`.
    - Assert: 5 Recharts SVGs are present in the DOM (query
      `.recharts-surface`).
    - Assert: no console errors.
    - Assert: all 6 `/api/v1/vehicles/stats/*` requests returned 200.
  - Append findings (screenshots, network log excerpts, console log
    excerpts, both pass/fail outcomes) to `notes.md` under a `## REQ-15
    browser-probe findings` section.

---

## Implementation notes

Appended by implementer/debugger/qa-engineer. One section per task.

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

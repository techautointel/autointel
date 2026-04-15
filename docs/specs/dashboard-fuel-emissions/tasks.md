# Tasks: Fuel & Emissions Dashboard

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commits**: NO auto-commit for this spec. Implementer leaves the
  working tree dirty for human review unless the orchestrator
  explicitly authorizes a commit.
- **Gate**: every task that touches backend code MUST pass
  `make check-backend`; every task that touches frontend code MUST
  pass `make check-frontend`. Cross-cutting tasks (T11 / T12) require
  BOTH.
- **TDD**: every implementer task starts by writing a failing test,
  then the minimum code to make it green. Tests live next to the
  boundary files listed in each task.
- **Inter-spec dependency (HARD)**: `fleet-overview-emissions-widgets`
  MUST have shipped before T01 starts. Three concrete artefacts must
  exist:
  1. `derive_powertrain(row)` in `backend/app/modules/vehicles/services.py`
  2. `/api/v1/vehicles/stats/by-emission-standard` route +
     `derive_emission_standard` helper in
     `backend/app/modules/vehicles/{routes.py, stats.py}`
  3. `dashboardStatsByEmissionStandardQueryOptions` (or
     `useByEmissionStandardQuery`) in `frontend/src/lib/dashboard.ts`
  No stub fallback. T01 begins with a grep that confirms all three
  exist; halts the loop and surfaces to the orchestrator if any are
  missing.
- **Parallel-edit hot spot**:
  `backend/app/modules/vehicles/{stats.py, routes.py, schemas.py}`
  and `frontend/src/lib/dashboard.ts` are also touched by
  `fleet-overview-emissions-widgets`. The shipping order resolves
  endpoint-label drift; the remaining risk is purely Git-level merge
  conflicts. Mitigation: ship sibling first, append-only here.

---

## T01 — Backend: dependency check + 12-row fixture + failing test for REQ-1 happy path

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/fixtures/sample-fuel-emissions.csv` (new)
  - `backend/tests/vehicles/test_fuel_emissions_stats.py` (new)
  - `docs/specs/dashboard-fuel-emissions/notes.md` (new)
- **Depends**: —
- **Accept**:
  `cd backend && uv run pytest backend/tests/vehicles/test_fuel_emissions_stats.py::test_by_fuel_detail_populated -v`
  fails with `404` / route-not-found (endpoint not yet implemented).
  The test must reach the assertion stage — i.e. fixture loads
  successfully via `services.stream_ingest`. `make check-backend` MAY
  fail at this task (failing test is the artefact). Task is "done"
  when the failing test exists and the failure mode is "endpoint not
  yet wired", NOT a fixture-loading or sibling-dependency error.
- **Description**:
  - **Step 1 — Inter-spec dependency check** (do this FIRST, before
    any code):
    - Grep `backend/app/modules/vehicles/services.py` for
      `def derive_powertrain`. If absent → halt, append a 1-line
      "BLOCKED: sibling derive_powertrain missing" to `notes.md`,
      surface to orchestrator.
    - Grep `backend/app/modules/vehicles/routes.py` for
      `by-emission-standard`. If absent → halt similarly.
    - Grep `backend/app/modules/vehicles/stats.py` for
      `derive_emission_standard` (or equivalent SQL helper that the
      sibling exposes). If absent → halt similarly.
    - Grep `frontend/src/lib/dashboard.ts` for
      `dashboardStatsByEmissionStandardQueryOptions`. If absent →
      halt similarly.
    - Only proceed when all four greps succeed.
  - **Step 2 — Open `notes.md`** with a 6-line block listing the four
    sibling-owned artefacts confirmed present, the parallel-edit
    hot-spot warning, and the rule "append-only on the four shared
    files; never reorder existing exports".
  - **Step 3 — Hand-craft the fixture**
    `backend/tests/vehicles/fixtures/sample-fuel-emissions.csv` with
    the publisher's 77-column header (copy from
    `backend/tests/vehicles/fixtures/sample-stats.csv` if present, or
    `head -n 1 src/data/Atviri_TP_parko_duomenys.csv`) and ~12 data
    rows spanning every dimension per REQ-14 acceptance:
    - ≥3 distinct fuels including ≥1 BEV (`ELEKTRINE_TP=Y`) and ≥1
      Hybrid (`HIBRIDINES_TP_KATEGORIJA=` non-empty);
    - ≥3 Euro classes (`TERSALU_LYGIS` matching at least EURO3,
      EURO5, EURO6 patterns);
    - CO₂ values across ≥3 of the 20-g/km bins + ≥1 row with both
      `CO2_KIEKIS_WLTP` and `CO2_KIEKIS` NULL (Unknown bucket) +
      ≥1 row using NEDC fallback only (WLTP NULL, NEDC non-null);
    - ≥2 distinct counties (`APSKRITIS`);
    - ≥1 active (`DAE_STATUSAS=T`) + ≥1 deregistered (`DAE_STATUSAS=N`);
    - ≥3 distinct registration years (`PIRM_REG_DATA_LT`) inside the
      15-year window leading up to a fixed snapshot date `2026-01-01`,
      with at least one mid-window year having both BEV and Hybrid
      counts == 0 (to validate REQ-2's "preserve mid-window zeros").
  - **Step 4 — Write the failing populated test for REQ-1
    (`/stats/by-fuel-detail`)** only — pin `snapshot_date=2026-01-01`,
    ingest the fixture via the existing `stream_ingest` helper
    (mirror the harness pattern in
    `backend/tests/vehicles/test_stats.py`), assert response shape +
    sorted-desc + every fuel from the fixture appears with the
    correct count.
  - Do NOT touch `stats.py` / `routes.py` / `schemas.py` yet — T02
    covers those.

## T02 — Backend: REQ-1 `/stats/by-fuel-detail` endpoint + helper + schema

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py` (extend)
  - `backend/app/modules/vehicles/routes.py` (extend)
  - `backend/app/modules/vehicles/schemas.py` (extend)
  - `backend/tests/vehicles/test_fuel_emissions_stats.py`
- **Depends**: T01
- **Accept**:
  `cd backend && uv run pytest backend/tests/vehicles/test_fuel_emissions_stats.py -v -k by_fuel_detail`
  green AND `make check-backend` green.
- **Description**:
  - Add the empty-DB-404 test for `/stats/by-fuel-detail` first
    (failing).
  - Implement `stats_by_fuel_detail(session, snapshot_date)` in
    `stats.py` as a `LEFT JOIN degalai` + `GROUP BY` + `ORDER BY count
    DESC`. Rows with NULL `degalai_id` collapse into a single
    `Unknown` bucket only when count > 0.
  - Add `FuelDetailItem` + `StatsByFuelDetail` to `schemas.py`.
  - Add the route handler in `routes.py` reusing the empty-DB-404
    pattern from `get_stats_total` (resolve via
    `services.resolve_snapshot_date`; raise 404 with byte-exact
    `"no snapshots ingested yet"` body when both resolved is None
    and explicit was None).
  - This is the "happy path REQ-1" task; subsequent backend tasks
    layer on the same shape.

## T03 — Backend: shared `_per_row_co2_expr()` helper + REQ-6 `/stats/co2-total`

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_fuel_emissions_stats.py`
- **Depends**: T02
- **Accept**:
  `cd backend && uv run pytest backend/tests/vehicles/test_fuel_emissions_stats.py -v -k co2_total`
  green AND `make check-backend` green.
- **Description**:
  - Land the `_per_row_co2_expr()` private SQL-expression builder in
    `stats.py` first (returns a SQLAlchemy `func.coalesce(co2_kiekis_wltp,
    co2_kiekis)` expression, callable from any helper). T04 + T05
    will reuse it; isolating it here proves the contract.
  - Write failing populated + empty-DB tests for `/stats/co2-total`
    asserting:
    - `total_co2_g_per_km` = exact integer sum of fixture rows where
      `dae_statusas == 'T'` AND per-row CO₂ non-null (after fallback);
    - `total_co2_tonnes_per_km` = `total_co2_g_per_km / 1_000_000`
      rounded to 2 dp, within ±0.01 tolerance;
    - `active_vehicle_count` = total active rows;
    - `covered_vehicle_count` = active rows with non-null per-row CO₂.
  - Implement `stats_co2_total(session, snapshot_date)` using
    `_per_row_co2_expr()` + a join to `dae_statusas` filtered to
    code `T`.
  - Add `StatsCo2Total` to `schemas.py`.
  - Mount `/stats/co2-total` in `routes.py`.

## T04 — Backend: REQ-3 `/stats/co2-distribution` (22-bin histogram) + REQ-4 `/stats/co2-by-county`

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_fuel_emissions_stats.py`
- **Depends**: T03
- **Accept**:
  `cd backend && uv run pytest backend/tests/vehicles/test_fuel_emissions_stats.py -v -k "co2_distribution or co2_by_county"`
  green AND `make check-backend` green.
- **Description**:
  - Land the module-level constant `CO2_BIN_LABELS: tuple[str, ...]`
    listing the 23 fixed labels in stable order:
    `("0–19", "20–39", "40–59", ..., "380–399", "400+", "Unknown")`.
    Use ASCII en-dash `–` per spec — assert byte-exact via the test.
  - Write failing populated + empty-DB tests for both endpoints.
    Histogram test: assert `[item["bin_label"] for item in
    body["items"]] == list(CO2_BIN_LABELS)` byte-exact, asserts ≥3
    non-zero buckets + at least one zero bucket emitted with
    `count: 0`, asserts the `Unknown` bucket count matches the rows
    where both CO₂ columns are NULL, asserts a NEDC-fallback row
    falls into the correct bin.
  - County test: assert all distinct `apskritis_code`s in the fixture
    appear, sorted desc by `avg_co2_g_per_km` with NULLs last,
    rounded properly, vehicle_count excludes Unknown-CO₂ rows.
  - Implement `stats_co2_distribution(session, snapshot_date)` as
    a SQL `CASE WHEN` returning the `bin_label` directly + `GROUP BY
    bin_label`, then pad against `CO2_BIN_LABELS` in Python before
    returning.
  - Implement `stats_co2_by_county(session, snapshot_date)` as
    `LEFT JOIN apskritis` + `GROUP BY` with `AVG(_per_row_co2_expr())`
    filtered to non-null per-row CO₂; `vehicle_count` is the same
    filtered count.
  - Add `Co2BinItem` + `StatsCo2Distribution` + `Co2ByCountyItem` +
    `StatsCo2ByCounty` to `schemas.py`.
  - Mount both routes.

## T05 — Backend: REQ-2 `/stats/ev-adoption-by-year` + REQ-5 `/stats/euro-by-fuel`

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_fuel_emissions_stats.py`
- **Depends**: T04
- **Accept**:
  `cd backend && uv run pytest backend/tests/vehicles/test_fuel_emissions_stats.py -v -k "ev_adoption or euro_by_fuel"`
  green AND `make check-backend` green.
- **Description**:
  - Re-grep `backend/app/modules/vehicles/stats.py` for
    `derive_emission_standard` (the sibling-owned SQL builder used by
    `/by-emission-standard`). If the symbol name differs, use the
    actual sibling export. Append the actual import path to
    `notes.md` so reviewers can verify reuse.
  - Write failing populated + empty-DB tests for both endpoints.
  - **EV adoption** test: assert response sorted asc by year,
    leading zero-years suppressed (fixture has at least one
    leading-zero year — assert it's absent), mid-window zero-years
    preserved (assert the fixture's mid-window zero year IS present
    with `bev_count: 0, hybrid_count: 0`), 15-year window pinned to
    `(snapshot_year - 14)..snapshot_year`, NULL `pirm_reg_data_lt`
    rows excluded, `bev_count` counts `ELEKTRINE_TP='Y'`,
    `hybrid_count` counts non-null `HIBRIDINES_TP_KATEGORIJA`.
  - **Euro × Fuel** test: assert the canonical 8-bucket Euro labels
    BYTE-EXACT (`Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`,
    `Euro 6`, `Other`, `Unknown` — ASCII space, mixed case); assert
    that for every fuel code in the fixture, all 8 Euro buckets are
    emitted (zero-count combinations included with `count: 0`);
    assert at least one `Euro N × <fuel>` cell with count 0 exists
    and is present in the response.
  - Implement `stats_ev_adoption_by_year` as a SQL
    `EXTRACT(YEAR FROM pirm_reg_data_lt)` + `GROUP BY year`, padded
    to the full 15-year window in Python with a left-trim of leading
    zero-rows.
  - Implement `stats_euro_by_fuel` as a `GROUP BY (emission_standard,
    degalai_code)` using the **sibling-owned** `derive_emission_standard`
    SQL builder for the Euro axis and the same NULL-collapse rule
    from REQ-1 for the fuel axis. Pad in Python so every fuel code
    emits all 8 Euro buckets in fixed order.
  - Add `EvAdoptionItem` + `StatsEvAdoptionByYear` +
    `EuroByFuelItem` + `StatsEuroByFuel` to `schemas.py`.
  - Mount both routes.

## T06 — Backend: empty-DB-404 matrix for all 6 owned endpoints

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/test_fuel_emissions_stats.py`
- **Depends**: T05
- **Accept**:
  `cd backend && uv run pytest backend/tests/vehicles/test_fuel_emissions_stats.py -v -k empty_db`
  green AND `make check-backend` green.
- **Description**:
  - Sweep T02–T05 for empty-DB coverage and consolidate the six
    `test_<endpoint>_empty_db` tests into a parametrised test that
    asserts each owned endpoint returns
    `404 {"detail": "no snapshots ingested yet"}` when called against
    an empty DB without `snapshot_date`. Covers REQ-7.
  - Also add a parametrised `test_<endpoint>_explicit_snapshot_date_zero_rows`
    test asserting that `?snapshot_date=2099-01-01` returns 200 with
    zero-count items (NOT 404) — confirms the explicit-pin contract
    parity with `fleet-overview-dashboard`.
  - Do NOT change `stats.py` / `routes.py` / `schemas.py` here. If
    the sweep reveals a missing 404, file it as a regression and fix
    minimally inside the boundary of the originating task — surface
    in `notes.md`.

## T07 — Frontend: extend `lib/dashboard.ts` with 6 new query-options factories + types + helper tests

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/lib/dashboard.ts`
  - `frontend/src/lib/dashboard.test.ts`
- **Depends**: T06
- **Accept**:
  `cd frontend && npx vitest run src/lib/dashboard.test.ts` green
  AND `make check-frontend` green.
- **Description**:
  - Re-grep `frontend/src/lib/dashboard.ts` for
    `dashboardStatsByEmissionStandardQueryOptions` (the
    sibling-owned factory). Halt + surface to orchestrator if absent.
  - Append 6 new `*QueryOptions()` factories — one per owned endpoint
    — to `lib/dashboard.ts`:
    - `dashboardStatsByFuelDetailQueryOptions`
    - `dashboardStatsEvAdoptionByYearQueryOptions`
    - `dashboardStatsCo2DistributionQueryOptions`
    - `dashboardStatsCo2ByCountyQueryOptions`
    - `dashboardStatsEuroByFuelQueryOptions`
    - `dashboardStatsCo2TotalQueryOptions`
  - Each factory:
    - reuses `dashboardStatsQueryKeyPrefix` (so the existing Retry
      button invalidates them via prefix-match);
    - pins `staleTime: 30_000`;
    - uses the existing `retry` policy (no retry on 401);
    - throws `AuthUnauthorizedError` on 401, `AuthNetworkError` on
      network failure (reuses the existing helpers in the file).
  - Append 6 new TypeScript interfaces (`StatsByFuelDetail`, etc.)
    matching the backend Pydantic shapes verbatim (snake_case
    preserved across the boundary, same as the existing types).
  - Append 6 new vitest cases in `dashboard.test.ts` per the existing
    pattern (200 happy / 401 / network error). Use
    `vi.spyOn(global, "fetch")`.
  - Do NOT modify any sibling-owned export. Append-only.

## T08 — Frontend: 7 component scaffolds + per-component unit tests (incl. widget #3 sibling-hook reuse)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FuelEmissions/TotalCo2Card.tsx` (new)
  - `frontend/src/components/FuelEmissions/FuelDetailChart.tsx` (new)
  - `frontend/src/components/FuelEmissions/EvAdoptionChart.tsx` (new)
  - `frontend/src/components/FuelEmissions/EmissionStandardChart.tsx` (new)
  - `frontend/src/components/FuelEmissions/Co2DistributionChart.tsx` (new)
  - `frontend/src/components/FuelEmissions/Co2ByCountyChart.tsx` (new)
  - `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx` (new)
  - `frontend/src/components/FuelEmissions/TotalCo2Card.test.tsx` (new)
  - `frontend/src/components/FuelEmissions/FuelDetailChart.test.tsx` (new)
  - `frontend/src/components/FuelEmissions/EvAdoptionChart.test.tsx` (new)
  - `frontend/src/components/FuelEmissions/EmissionStandardChart.test.tsx` (new)
  - `frontend/src/components/FuelEmissions/Co2DistributionChart.test.tsx` (new)
  - `frontend/src/components/FuelEmissions/Co2ByCountyChart.test.tsx` (new)
  - `frontend/src/components/FuelEmissions/EuroByFuelChart.test.tsx` (new)
- **Depends**: T07
- **Accept**:
  `cd frontend && npx vitest run src/components/FuelEmissions/`
  green AND `make check-frontend` green.
- **Description**:
  - **Per-chart pattern** (each ~30 LOC):
    - Accept a typed `data: <CorrespondingApiShape>` prop (or, for
      widget #3, no prop — fetch internally via the sibling hook).
    - Transform the API shape into Recharts' expected shape via a
      single `.map(...)` (or a `.flatMap()` for widget #6's stacked
      bar) inside the component.
    - Render the appropriate Recharts primitive:
      - `FuelDetailChart`: `<BarChart>` (no top-N truncation).
      - `EvAdoptionChart`: `<LineChart>` with TWO `<Line>` series
        (BEV, Hybrid).
      - `EmissionStandardChart` (widget #3): `<BarChart>` with 8
        bars in fixed sibling order.
      - `Co2DistributionChart`: `<BarChart>` with 22 bars.
      - `Co2ByCountyChart`: `<BarChart layout="vertical">` (10
        counties).
      - `EuroByFuelChart`: stacked `<BarChart>` with one stack key
        per Euro bucket (8 keys, in fixed sibling order, byte-exact).
    - Wrap in `<ResponsiveContainer width="100%" height={...}>`.
    - Each chart owns a `data-testid` on the `Card.Root`:
      `chart-fuel-detail`, `chart-ev-adoption`,
      `chart-emission-standard`, `chart-co2-distribution`,
      `chart-co2-by-county`, `chart-euro-by-fuel`.
  - **`TotalCo2Card`**: indicator-card component (NOT a Recharts chart).
    - Hoist 3 frozen strings to module-level `const`s in the file:
      ```ts
      const TITLE = "Total fleet CO₂ proxy"
      const DISCLAIMER = "Per-km proxy only — sum of catalogue CO₂ across active vehicles. Not actual emitted CO₂; we do not have annual mileage data."
      const COVERAGE_FMT = (covered: number, active: number) =>
        `Based on ${covered} of ${active} active vehicles with catalogue CO₂.`
      ```
    - Accept `data: StatsCo2Total` prop. Render the title, the value
      formatted as `{total_co2_tonnes_per_km.toFixed(2)} t/km`, the
      disclaimer, and the coverage subtext.
    - `data-testid="card-total-co2"`.
  - **Per-test pattern** (each ~25 LOC): mount with hand-crafted data,
    assert the Recharts primitive class
    (`.recharts-bar-rectangle`, `.recharts-line-curve`, etc.) is
    present in the expected count, assert
    `container.querySelector(".recharts-surface")` exists.
  - **Widget #3 (`EmissionStandardChart.test.tsx`) extra assertions
    (REQ-11)**:
    - The component imports `dashboardStatsByEmissionStandardQueryOptions`
      (or `useByEmissionStandardQuery`) from `frontend/src/lib/dashboard.ts`.
      Assert this import path explicitly with a string-match against
      the file's source (`fs.readFileSync` of `EmissionStandardChart.tsx`
      includes `from "@/lib/dashboard"` AND
      `dashboardStatsByEmissionStandardQueryOptions`).
    - Mock `fetch`; render the component inside a
      `QueryClientProvider`; assert the fetch URL is exactly
      `/api/v1/vehicles/stats/by-emission-standard`.
    - Assert the rendered DOM contains all 8 Euro labels in fixed
      order, byte-exact: `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`,
      `Euro 5`, `Euro 6`, `Other`, `Unknown` (use
      `getAllByText(/^Euro [1-6]$/)` plus
      `getByText("Other")` / `getByText("Unknown")` and
      assert exactly 8 axis-tick labels in a stable order).
    - Assert NO local `fetch(.*by-emission-standard)` literal exists
      in any file under `frontend/src/components/FuelEmissions/`
      (use `glob` + `fs.readFileSync` + regex; fails if a duplicate
      fetcher is introduced).
  - **Widget #6 (`EuroByFuelChart.test.tsx`) extra assertion**:
    assert the 8 Euro stack-key labels are rendered byte-exact in
    fixed order, including any zero-count empty stack layers.
  - **`TotalCo2Card.test.tsx` extra assertion**: assert the
    byte-exact disclaimer string and the coverage subtext format.

## T09 — Frontend: route shell `/fuel-emissions` + frozen UI strings + state-machine tests

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/fuel-emissions.tsx` (new)
  - `frontend/src/routes/_layout/-fuel-emissions.test.tsx` (new — `-` prefix mandatory)
  - `frontend/src/routeTree.gen.ts` (auto-regenerated by TanStack Router; do not hand-edit)
- **Depends**: T08
- **Accept**:
  `cd frontend && npx vitest run src/routes/_layout/-fuel-emissions.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Hoist frozen UI strings into module-level `const`s at the top
    of the route file:
    ```ts
    const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
    const LOADING_ARIA_LABEL = "Loading dashboard data"
    const ERROR_COPY = "Failed to load dashboard data."
    const HEADER_PATTERN = (date: string) => `Fuel & emissions — data as of ${date}`
    ```
  - Write failing tests in `-fuel-emissions.test.tsx`:
    - **Loading**: mock `/snapshots/latest` pending → assert
      `getByLabelText("Loading dashboard data")` is in the DOM.
    - **Empty**: mock `/snapshots/latest` 404 → assert
      `getByText(EMPTY_STATE_COPY)` AND `vi.spyOn(global, "fetch")`
      was NOT called for any `/api/v1/vehicles/stats/*` URL
      **including** `/by-emission-standard`.
    - **Error**: mock `/snapshots/latest` 200 + at least one
      `/stats/*` 500 → assert `getByText(ERROR_COPY)` AND clicking
      Retry calls
      `queryClient.invalidateQueries({queryKey: dashboardStatsQueryKeyPrefix})`.
    - **Header byte-exact**: mock `/snapshots/latest` 200 returning
      `{snapshot_date: "2026-01-01", ...}` + all 7 stats fetches
      happy → assert
      `getByText("Fuel & emissions — data as of 2026-01-01")`.
  - Implement the route component:
    - Create the route via `createFileRoute("/_layout/fuel-emissions")`.
    - Gate on `useQuery(latestSnapshotQueryOptions())`. 404 → empty
      state; pending → spinner; 200 → continue.
    - Fan out **7** `useQuery(...)` calls — 6 owned factories +
      `dashboardStatsByEmissionStandardQueryOptions` (the
      sibling-imported one). Aggregate loading: any pending →
      spinner. Aggregate error: any error → error alert + Retry.
    - Render a `<TotalCo2Card>` (T08), the header strip, and a
      `<SimpleGrid columns={{base: 1, md: 2, lg: 3}}>` placeholder
      with the 6 chart components in the order specified by
      REQ-10.

## T10 — Frontend: sidebar entry + sidebar test update

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx`
  - `frontend/src/components/Common/Sidebar.test.tsx`
- **Depends**: T09
- **Accept**:
  `cd frontend && npx vitest run src/components/Common/Sidebar.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Update `Sidebar.test.tsx` FIRST (failing test). Assert: (a) a new
    nav entry with label `Fuel & Emissions` and target
    `/fuel-emissions` exists; (b) it appears directly below the
    existing `Fleet Overview` entry; (c) all other nav entries are
    unchanged in label, target, and order.
  - Insert the entry into `Sidebar.tsx` immediately after the
    `Fleet Overview` row. Reuse the existing icon prop convention
    (e.g. choose an existing emoji/icon already imported, or follow
    the pattern of the sibling rows).
  - Do NOT change any other nav label, target, or icon.

## T11 — Frontend: integration flow test (populated + empty paths)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/-fuel-emissions-flow.test.tsx` (new — `-` prefix mandatory)
- **Depends**: T10
- **Accept**:
  `cd frontend && npx vitest run src/routes/_layout/-fuel-emissions-flow.test.tsx`
  green AND `make check-frontend` green AND `make check-backend`
  green (no backend regression).
- **Description**:
  - Mount the dashboard route inside a TanStack Router
    `RouterProvider` (same setup pattern as
    `-fleet-overview-flow.test.tsx`) with all 7 fetches mocked
    happy-path:
    - `/snapshots/latest` →
      `{snapshot_date: "2026-01-01", row_count: 12, imported_at:
      "2026-01-01T00:00:00Z"}`.
    - 6 owned `/stats/*` endpoints → realistic-shaped happy-path
      payloads (use ≥3 buckets per dimension where applicable, the
      22-bin fixed CO₂ array, etc.).
    - sibling-owned `/stats/by-emission-standard` → 8-bucket payload
      `[{emission_standard: "Euro 1", count: …}, …, {emission_standard:
      "Unknown", count: …}]` byte-exact, fixed order.
  - Assert ALL of the following in a single test:
    - Header byte-exact: `Fuel & emissions — data as of 2026-01-01`.
    - Total CO₂ card present with byte-exact title `Total fleet CO₂
      proxy`, value formatted `{x.xx} t/km`, byte-exact disclaimer,
      and coverage subtext.
    - All 6 chart containers present
      (`getByTestId("chart-fuel-detail")` etc.).
    - Widget #3 fetched `/api/v1/vehicles/stats/by-emission-standard`
      and rendered the 8 byte-exact Euro labels.
    - No spinner (`queryByLabelText("Loading dashboard data")` returns
      null).
    - No error alert
      (`queryByText("Failed to load dashboard data.")` returns
      null).
  - Add a separate test asserting the empty-state path:
    `/snapshots/latest` 404 → assert empty-state copy in DOM AND
    no `/stats/*` request was issued (`vi.spyOn(global, "fetch")`),
    **including** the sibling-owned `/by-emission-standard`.

## Tcleanup-1 — Frontend: delete legacy `/fuel` placeholder route + sidebar entry

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx`
  - `frontend/src/components/Common/Sidebar.test.tsx`
  - `frontend/src/routes/_layout/fuel.tsx` (DELETE)
- **Depends**: T10
- **Accept**:
  - `cd frontend && npx vitest run src/components/Common/Sidebar.test.tsx` green
  - `cd frontend && grep -r "/fuel\b" src/ --include="*.tsx" --include="*.ts" | grep -v "/fuel-emissions" | grep -v routeTree.gen.ts` returns no matches
  - `make check-frontend` green
  - Sidebar renders only ONE entry labeled "Fuel & Emissions", pointing to `/fuel-emissions`
- **Description**: T10 surfaced a duplicate-label issue: the sidebar has TWO entries labeled "Fuel & Emissions" (new dashboard at `/fuel-emissions`, legacy stub at `/fuel`). Remove the legacy entry from `Sidebar.tsx`, drop the `FiZap` import (now unused), delete `frontend/src/routes/_layout/fuel.tsx`, and update `Sidebar.test.tsx` to drop the `/fuel` route stub from `buildRouter()` and the legacy row from the byte-exact 9-row sequence assertion (now 8 rows). `routeTree.gen.ts` regenerates automatically on the next vite/vitest run.

## T12 — qa-engineer browser-probe (two-pass: populated + empty) per REQ-15

- **Status**: ⬜ pending
- **Boundary**:
  - `docs/specs/dashboard-fuel-emissions/notes.md` (append findings)
  - `backend/tests/fixtures/sample-50.csv` (create only if absent;
    otherwise reuse the file seeded by `fleet-overview-dashboard`
    T09)
- **Depends**: T11
- **Accept**: `notes.md` updated with both passes' screenshots +
  network log + console log; manual verification via `make
  backend-dev` + `make frontend-dev` confirms both passes pass
  acceptance per REQ-15.
- **Description**:
  - This is a qa-engineer (not implementer) task per ADR-0020.
    Browser probe runs MANUALLY against the live dev stack — NOT
    via the autonomous `/loop` gate.
  - **Pass 1 — populated**:
    - Ensure `tests/fixtures/sample-50.csv` exists; if not,
      `head -n 51 src/data/Atviri_TP_parko_duomenys.csv >
      backend/tests/fixtures/sample-50.csv`.
    - Run `cd backend && uv run python -m
      app.modules.vehicles.cli ingest --csv tests/fixtures/sample-50.csv
      --snapshot-date 2026-01-01`.
    - `make backend-dev` + `make frontend-dev` (background processes).
    - Sign in via the seeded admin (`AUTH_ADMIN_SEED_PASSWORD` from
      `.env`).
    - Navigate to `/fuel-emissions`. Capture: console log, network
      log, DOM screenshot.
    - Assert byte-exact: header text matches
      `Fuel & emissions — data as of 2026-01-01`.
    - Assert the `Total fleet CO₂ proxy` card is present with the
      byte-exact disclaimer string visible in the DOM.
    - Assert: 6 Recharts SVGs are present in the DOM (query
      `.recharts-surface`).
    - Assert: no console errors.
    - Assert: all 7 `/api/v1/vehicles/stats/*` requests returned
      200 (the 6 owned by this spec + the sibling-owned
      `/by-emission-standard`).
    - Assert: sidebar shows the new `Fuel & Emissions` entry under
      `Fleet Overview`.
  - **Pass 2 — empty**:
    - Truncate `vehicle_snapshots` + `import_log` (or use a fresh
      testcontainer DB).
    - Reload `/fuel-emissions`. Capture console + network + DOM.
    - Assert byte-exact: `No vehicle data has been imported yet.
      Contact your administrator.` is visible.
    - Assert: NO request to any `/api/v1/vehicles/stats/*` URL was
      issued — including the sibling-owned `/by-emission-standard`
      — only `/snapshots/latest` returning 404.
  - Append findings (screenshots, network log excerpts, console log
    excerpts, both pass/fail outcomes) to `notes.md` under a
    `## Browser-probe findings` section.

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

### T10 notes

- (empty)

### T11 notes

- (empty)

### T12 notes

- (empty)

---

### Tdesign-1 — Apply design-review fixes (iteration 1)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FuelEmissions/FuelDetailChart.tsx`
  - `frontend/src/components/FuelEmissions/FuelDetailChart.test.tsx`
  - `frontend/src/components/FuelEmissions/EvAdoptionChart.tsx`
  - `frontend/src/components/FuelEmissions/EvAdoptionChart.test.tsx`
  - `frontend/src/components/FuelEmissions/EmissionStandardChart.tsx`
  - `frontend/src/components/FuelEmissions/EmissionStandardChart.test.tsx`
  - `frontend/src/components/FuelEmissions/Co2DistributionChart.tsx`
  - `frontend/src/components/FuelEmissions/Co2DistributionChart.test.tsx`
  - `frontend/src/components/FuelEmissions/Co2ByCountyChart.tsx`
  - `frontend/src/components/FuelEmissions/Co2ByCountyChart.test.tsx`
  - `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx`
  - `frontend/src/components/FuelEmissions/EuroByFuelChart.test.tsx`
  - `frontend/src/routes/_layout/fuel-emissions.tsx`
- **Depends**: T11
- **Accept**: `make check-frontend` green AND a re-run of design-reviewer no longer flags the same items.
- **Description**: Apply the 7 fixes from `docs/specs/dashboard-fuel-emissions/design-review.md` (iteration 1). Do NOT refactor beyond them.

  1. **Y-axis tick clipping** (5 charts: FuelDetail, EvAdoption, Co2Distribution, Co2ByCounty, EuroByFuel) — Y-axis labels cut off at left card edge at production data scales (`1,200,000` reads as `200000`). Bump `<BarChart margin={{...left: 12, ...}}>`, set `<YAxis width={64}>`, add a compact-number tickFormatter outputting `1.2M / 550k / 0` (e.g. `Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 })`).
  2. **X-axis label overlap on FuelDetail + EuroByFuel** — at lg-3 column width labels collide. Apply 30° rotation matching the sibling EmissionStandardChart pattern: `<XAxis angle={-30} textAnchor="end" height={50}>` + `margin.bottom={8}`.
  3. **Co2ByCountyChart silently dropping 6/13 Y-labels** — add `<YAxis interval={0}>`, filter out dirty `apskritis_code` sentinel rows starting with `"- "`, bump `<ResponsiveContainer height={420}>`.
  4. **EuroByFuel ui.warning palette regrade** — currently `ui.warning` orange dominates; re-grade to a gray ladder with `ui.primary` reserved for the focal Euro 6 bucket. Use existing theme tokens (no hex literals).
  5. **Hero/full-width pattern** in route — restructure `fuel-emissions.tsx` grid into 1-row hero (TotalCo2Card full width) + 2-row charts, halving X-axis collision pressure. Use Chakra `Grid` with `templateAreas` or `SimpleGrid columns={{base:1, md:2, lg:2}}` with the hero spanning all columns.
  6. **Recharts axis ticks at #666 instead of theme token** — hoist `const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")` (or equivalent) and pass `tick={{ fill: AXIS_TICK_FILL }}` to every `<XAxis>` and `<YAxis>` across the 5 affected charts.
  7. **EvAdoptionChart Hybrid cyan competes with BEV blue** — demote Hybrid line color to gray (e.g. `gray.500` via theme token). BEV stays on `ui.primary`.

  Update tests where they assert visual contracts (e.g. tickFormatter outputs, axis-tick fill colors, the gray Hybrid stroke). Keep all existing byte-exact label/title/testid assertions intact.

---

## Change log

- 2026-04-27 — re-planned after spec consolidation refinement. Removed
  the old T05 (`/by-emission-standard` endpoint) — that endpoint is
  now exclusively owned by `fleet-overview-emissions-widgets`. Merged
  REQ-3 (CO₂ histogram) and REQ-4 (CO₂ by county) into a single T04
  to keep task count tight; merged REQ-2 (EV adoption) and REQ-5
  (Euro × Fuel) into T05. Total task count: 15 → 12. The widget #3
  task became part of the broader chart-component scaffold (T08) as
  a thin "wire up the sibling hook" sub-task with explicit
  byte-exact label and import-path assertions. Added an explicit
  Step-1 dependency check at the top of T01 that grep-confirms the
  three sibling artefacts exist before any code is written — halts
  and surfaces if absent (no stub fallback). Updated the
  parallel-edit hot-spot warning: the risk is now Git-level merge
  conflict, not endpoint label drift. Pinned all references to the
  sibling-owned 8-bucket Euro scheme byte-exact in T05 (Euro × Fuel)
  and T08 (widget #3 chart).

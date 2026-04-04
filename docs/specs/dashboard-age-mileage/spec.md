# Spec: Vehicle Age & Mileage Dashboard

> **Slug:** `dashboard-age-mileage`  **Priority:** P0  **Source:** `docs/features.md` § DB-5

## Background

Second pre-built dashboard in the platform after `fleet-overview-dashboard`.
Answers Level-2 product questions about **fleet age and wear** for the
Lithuanian vehicle fleet ("how old and how worn is my market?"). Reads the
same `vehicle_snapshots` schema (77 cols + materialized `vehicle_age_years`)
shipped by `data-ingestion-tp` REQ-1; reuses the snapshot-default contract
(`data-ingestion-tp` REQ-11) and the `<DataTable>` primitive from
`table-foundation` for the high-mileage segment table.

### Downstream consumer — AI-1 link

This dashboard is the **data foundation for AI-1 Parts Demand Estimation**
(`docs/features.md` § AI-1, P0). The age × mileage matrix and the high-
mileage brand+model segment table are the same dimensions AI-1 will use to
estimate parts demand per make/model/age/mileage cohort. The seven backend
stats endpoints added here therefore become the read-side substrate AI-1
later layers a maintenance-schedule lookup over. AI-1's predictive logic and
maintenance data source (open question in `features.md`) remain out of scope
for this spec — DB-5 only delivers the descriptive cohort dimensions.

### Data this dashboard reads

The materialized `vehicle_age_years` derived column (computed at ingest from
`GAMYBOS_METAI` per `data-ingestion-tp` REQ-1), `RIDA` (mileage in km, may be
NULL), `GAMYBOS_METAI` (production year, may be NULL), `PIRM_REG_DATA_LT`
(date of first LT registration; the **year** of this date drives REQ-2),
`KEB_PAVADINIMAS` (Lithuanian bodywork description, lookup-table backed),
`MARKE` and `KOMERCINIS_PAV` (make + commercial model name; both may be the
literal `"Nuasmeninta"` per the `findings.md` privacy note — pass-through,
no special UI handling, matching `fleet-overview-dashboard` decision 3).

### Pre-resolved business decisions (do NOT re-litigate)

1. **Reuse the 7 age buckets verbatim** from `fleet-overview-dashboard`
   REQ-6 — fixed order `["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20",
   "unknown"]` with the SAME inclusive boundaries (`<3` = `vehicle_age_years
   < 3`; `3-5` = `3..5`; `6-10` = `6..10`; `11-15` = `11..15`; `16-20` =
   `16..20`; `>20` = `vehicle_age_years > 20`; `unknown` = `vehicle_age_years
   IS NULL`). DO NOT redefine.
2. **Mileage bins are FIXED, in this order**:
   `["<50k", "50-100k", "100-200k", "200-300k", "300-500k", ">500k",
   "Unknown"]`. Boundaries (km, inclusive lower / exclusive upper unless
   noted): `<50k` = `RIDA < 50000`; `50-100k` = `50000 ≤ RIDA < 100000`;
   `100-200k` = `100000 ≤ RIDA < 200000`; `200-300k` = `200000 ≤ RIDA <
   300000`; `300-500k` = `300000 ≤ RIDA < 500000`; `>500k` = `RIDA ≥
   500000`; `Unknown` = `RIDA IS NULL`. DO NOT redefine.
3. **High-mileage threshold:** `RIDA > 200000` (km). Used by REQ-7's
   segment table.
4. **Production-year histogram cap (REQ-1):** clamp at 30 years prior to the
   resolved snapshot's calendar year. Bins are 1-year wide for years in the
   range `[snapshot_year - 30, snapshot_year]` (31 individual buckets).
   Anything older collapses into a single `">30 yrs"` bucket. NULL
   `GAMYBOS_METAI` collapses into `"Unknown"`.
5. **First-LT-registration histogram cap (REQ-2):** same 30-year cap +
   `">30 yrs"` overflow, computed against `EXTRACT(YEAR FROM
   PIRM_REG_DATA_LT)`. NULL `PIRM_REG_DATA_LT` collapses into `"Unknown"`.
   Distinct from REQ-1: REQ-1 captures **manufacturing waves**; REQ-2
   captures **import waves** (year a vehicle entered the LT register).
6. **Heatmap implementation (REQ-4):** **CSS-grid / SVG matrix**, NOT a
   Recharts `ScatterChart`. Justification: 7 × 6 = 42 cells render trivially
   with Chakra `Grid` + per-cell color scale; Recharts `ScatterChart`
   requires axis machinery, custom shape rendering, and tooltip wiring that
   add boilerplate without clarity gain at this cell count. The component
   exposes `data-testid="age-mileage-matrix"` so tests + browser-probe can
   assert structure.
7. **Body type chart (REQ-5):** top 8 distinct `KEB_PAVADINIMAS` values by
   count + a single rolled-up `"Other"` bucket containing everything else.
   NULL collapses into `"Unknown"`.
8. **Snapshot-default + 404 empty-state** match `fleet-overview-dashboard`
   verbatim: `/snapshots/latest` is fetched first, on 404 the dashboard
   renders the friendly empty state and DOES NOT fan out the seven stats
   fetches.
9. **Auth:** every endpoint requires `current_active_user` (ADR-0007,
   ADR-0014, ADR-0019).
10. **EN-only.** No i18n scaffolding. Hardcoded English strings.
11. **No new dependencies.** Recharts already shipped; the heatmap is
    chart-lib-free (Chakra `Grid` only).
12. **Sidebar entry** `Age & Mileage` → route `/age-mileage` (new TanStack
    Router file at `frontend/src/routes/_layout/age-mileage.tsx`).
13. **No filters in v1.** Filtering belongs to QB-1.
14. **`Nuasmeninta` rows pass through** to REQ-7's segment table without
    special handling — same convention as `fleet-overview-dashboard`
    decision 3.

### Pre-resolved technical scaffolding (already shipped)

- Backend module: `backend/app/modules/vehicles/` (routes, services, schemas)
  with `services.resolve_snapshot_date` from `data-ingestion-tp` REQ-11.
- Read API foundations: `GET /api/v1/vehicles/snapshots/latest` and the
  six existing `/stats/*` endpoints from `fleet-overview-dashboard`.
- Frontend: TanStack Router file-based routing under
  `frontend/src/routes/_layout/`; Chakra UI v3; react-query;
  `<DataTable>` primitive at `frontend/src/components/DataTable/` (reused
  by REQ-7).
- Charting: **Recharts** (existing dep). Heatmap is Chakra `Grid` only.

### Frozen UI strings (assert byte-exact in tests)

- Empty state: `No vehicle data has been imported yet. Contact your administrator.`
- Loading aria-label: `Loading age and mileage data`
- Error: `Failed to load age and mileage data.`
- Header pattern: `Vehicle age and mileage — data as of {snapshot_date}`
  where `{snapshot_date}` is ISO `YYYY-MM-DD`.
- Sidebar label: `Age & Mileage`.
- Heatmap test id: `age-mileage-matrix`.

### Browser-probe caveat

Same two-pass approach as `fleet-overview-dashboard` REQ-15: the qa-engineer
ingests a tiny fixture (`tests/fixtures/sample-50.csv` or equivalent
covering all 7 age × 6 mileage cells with at least one row each), captures
populated screenshots + console + network, then truncates and asserts the
empty-state copy.

## Summary

Add **seven** aggregate-statistic endpoints under
`backend/app/modules/vehicles/routes.py` (production-year histogram, first-LT-
registration-year histogram, mileage distribution, age × mileage matrix, body
type distribution, average mileage by age bucket, high-mileage brand+model
segments) plus a new Vehicle Age & Mileage React route at `/age-mileage` with
seven widgets: production-year bar, first-LT-reg bar, mileage bar, age ×
mileage matrix (CSS-grid, NOT Recharts), body-type bar (top 8 + Other),
average-mileage-by-age line, and a high-mileage segments table reusing
`<DataTable>`. Empty-DB rendering matches `fleet-overview-dashboard` exactly.

## Requirements (EARS-lite)

### Backend — aggregate stats endpoints

All seven endpoints below:

- live under `backend/app/modules/vehicles/routes.py` (ADR-0003);
- require `current_active_user` (ADR-0007);
- accept an optional `snapshot_date=YYYY-MM-DD` query param and default to
  the latest successfully-ingested snapshot via the shared
  `services.resolve_snapshot_date` helper (`data-ingestion-tp` REQ-11);
- return `404 {"detail": "no snapshots ingested yet"}` when no snapshot
  exists AND no explicit `snapshot_date` was provided (matches
  `/snapshots/latest`);
- compute the aggregate via a single SQL `GROUP BY` query against
  `vehicle_snapshots` (no materialized views; no Redis cache in v1);
- include `snapshot_date` in the response body.

- **REQ-1**: WHEN a client calls `GET /api/v1/vehicles/stats/by-production-year`,
  THE SYSTEM SHALL return a production-year histogram for the resolved
  snapshot, capped at 30 years with a `">30 yrs"` overflow + `"Unknown"`.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"bucket": str, "count": int}, ...] }` returned in chronological
      order — oldest individual year first up to `snapshot_year`, then
      `">30 yrs"` last, then `"Unknown"`.
    - Bucketing: for `snapshot_year = Y`, individual 1-year buckets cover
      years `Y-30 .. Y` (31 buckets, labels are the 4-digit year as a
      string, e.g. `"2015"`); rows with `GAMYBOS_METAI < Y - 30` collapse
      into the literal `">30 yrs"` bucket; rows with NULL collapse into
      `"Unknown"`. Buckets with `count == 0` ARE STILL INCLUDED so the
      client can render a stable bar chart.
    - Integration test against a fixture spanning ≥3 in-range years, ≥1
      `>30 yrs` row, and ≥1 NULL asserts each `count` and the order is
      preserved.

- **REQ-2**: WHEN a client calls
  `GET /api/v1/vehicles/stats/by-first-lt-reg-year`, THE SYSTEM SHALL return
  a histogram of first-LT-registration year (`EXTRACT(YEAR FROM
  PIRM_REG_DATA_LT)`), capped at 30 years with `">30 yrs"` + `"Unknown"`.
  - **Acceptance**:
    - Response shape and bucketing rules identical to REQ-1, but computed
      against `EXTRACT(YEAR FROM PIRM_REG_DATA_LT)` instead of
      `GAMYBOS_METAI`. NULL `PIRM_REG_DATA_LT` collapses into `"Unknown"`.
    - This endpoint is DISTINCT from REQ-1 — REQ-1 captures manufacturing
      waves, REQ-2 captures LT-import waves; both are computed and returned.
    - Integration test asserts a fixture row with `GAMYBOS_METAI = 2010`
      and `PIRM_REG_DATA_LT = '2024-03-15'` lands in the `"2010"` bucket
      for REQ-1 and the `"2024"` bucket for REQ-2.

- **REQ-3**: WHEN a client calls `GET /api/v1/vehicles/stats/by-mileage`, THE
  SYSTEM SHALL return per-bin counts using the FIXED 6-bin schema +
  `"Unknown"`.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"bucket": str, "count": int}, ...] }` returned in the FIXED order
      `["<50k", "50-100k", "100-200k", "200-300k", "300-500k", ">500k",
      "Unknown"]`.
    - Bucket boundaries (km): `<50k` = `RIDA < 50000`; `50-100k` =
      `50000 ≤ RIDA < 100000`; `100-200k` = `100000 ≤ RIDA < 100000`-style
      half-open ranges through `>500k` = `RIDA ≥ 500000`; `"Unknown"` =
      `RIDA IS NULL`. Buckets with `count == 0` are still included.
    - Integration test against a fixture with at least one row per bucket
      asserts each `count` and that order is preserved.

- **REQ-4**: WHEN a client calls
  `GET /api/v1/vehicles/stats/age-mileage-matrix`, THE SYSTEM SHALL return a
  flat list of 42 `{age_bucket, mileage_bucket, count}` cells covering the
  Cartesian product of REQ-6 age buckets (excluding `"unknown"`) × REQ-3
  mileage buckets (excluding `"Unknown"`), PLUS the union row/column for
  unknown values.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"age_bucket": str, "mileage_bucket": str, "count": int}, ...] }`.
    - The response contains exactly 42 cells for the 7 age buckets × 6
      mileage buckets defined in pre-resolved decisions 1 and 2 — INCLUDING
      the `"unknown"` age row and `"Unknown"` mileage column to keep the
      matrix rectangular at 7 × 6 = 42. Cells with `count == 0` are
      included so the client can render a stable matrix.
    - Order is stable: outer loop = age bucket in REQ-6 fixed order, inner
      loop = mileage bucket in REQ-3 fixed order.
    - Integration test against a fixture asserts the cell count is exactly
      42, the (age, mileage) tuples cover the full Cartesian product
      exactly once, and the sum of all `count`s equals the fixture row
      count.

- **REQ-5**: WHEN a client calls `GET /api/v1/vehicles/stats/by-body-type`,
  THE SYSTEM SHALL return per-`KEB_PAVADINIMAS` counts: top 8 distinct
  values + a rolled-up `"Other"` bucket + `"Unknown"` for NULL.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"bucket": str, "count": int}, ...] }`. The first up-to-8 entries
      are the top 8 by `count` desc using the actual `KEB_PAVADINIMAS`
      string (Lithuanian — pass-through; no translation in v1); a 9th
      entry `{"bucket": "Other", "count": int}` rolls up the long tail
      (omit when no rows fall outside top 8); a final entry `{"bucket":
      "Unknown", "count": int}` accounts for NULL `keb_pavadinimas_id`
      (omit when zero).
    - Integration test against a fixture with ≥9 distinct body types
      asserts: exactly 8 named buckets + 1 `"Other"` bucket present, and
      `"Other"` sums all rows beyond the top 8.

- **REQ-6**: WHEN a client calls
  `GET /api/v1/vehicles/stats/avg-mileage-by-age`, THE SYSTEM SHALL return
  the mean `RIDA` grouped by the SAME 7 age buckets defined in
  `fleet-overview-dashboard` REQ-6.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"age_bucket": str, "avg_rida_km": float | null, "count_with_rida":
      int}, ...] }` returned in the FIXED REQ-6 order
      `["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]`.
    - `avg_rida_km` is computed only over rows with non-NULL `RIDA` within
      each age bucket; `count_with_rida` is the number of rows that
      contributed to the mean. When `count_with_rida == 0`, `avg_rida_km`
      is `null`. Buckets with no rows are still included.
    - Integration test against a fixture asserts the per-bucket mean
      matches a Python-computed reference.

- **REQ-7**: WHEN a client calls
  `GET /api/v1/vehicles/stats/high-mileage-segments`, THE SYSTEM SHALL
  return the top 20 (`MARKE`, `KOMERCINIS_PAV`) combinations ranked by the
  count of vehicles with `RIDA > 200000`, descending.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"marke": str, "komercinis_pav": str, "count_high_mileage": int,
      "avg_rida_km": float, "avg_age_years": float | null}, ...] }`
      sorted by `count_high_mileage` desc, tie-broken by `marke` asc then
      `komercinis_pav` asc, and capped at 20 items.
    - The aggregate is computed over rows where `RIDA > 200000`;
      `avg_rida_km` and `avg_age_years` are means within that filtered
      subset (`avg_age_years` is `null` when every contributing row's
      `vehicle_age_years` is NULL).
    - `Nuasmeninta` rows are passed through (no filtering) — they may
      legitimately appear as `marke = "Nuasmeninta"`.
    - Integration test against a fixture asserts ranking, the 20-item cap,
      tie-break order, and that rows with `RIDA ≤ 200000` are excluded.

- **REQ-8**: WHEN any of the seven stats endpoints is called against an
  empty DB without an explicit `snapshot_date`, THE SYSTEM SHALL return
  `404 {"detail": "no snapshots ingested yet"}`.
  - **Acceptance**:
    - Behaviour matches `/snapshots/latest` and the existing
      `fleet-overview-dashboard` REQ-7 contract — the client treats 404
      from `/snapshots/latest` as the empty-state signal and DOES NOT fan
      out the seven stats fetches.
    - Integration test exercises this for each of the seven endpoints.

### Frontend — Vehicle Age & Mileage route

- **REQ-9**: WHEN an authenticated user navigates to `/age-mileage`, THE
  SYSTEM SHALL render the Vehicle Age & Mileage dashboard from a new
  TanStack Router file at
  `frontend/src/routes/_layout/age-mileage.tsx`.
  - **Acceptance**:
    - Sidebar gains a new entry `Age & Mileage` linking to `/age-mileage`,
      placed beneath the existing `Fleet Overview` entry.
    - `npm run lint`, `tsc -b`, `knip`, and `vitest` all pass.
    - The route file is re-emitted into `routeTree.gen.ts` by the TanStack
      Router plugin.

- **REQ-10**: WHEN the Age & Mileage page mounts, THE SYSTEM SHALL fetch
  `/snapshots/latest` first; on 404 it renders the empty state and DOES NOT
  fan out the seven stats fetches.
  - **Acceptance**:
    - Empty-state DOM contains the byte-exact string `No vehicle data has
      been imported yet. Contact your administrator.`
    - No network request to `/api/v1/vehicles/stats/by-production-year`,
      `/by-first-lt-reg-year`, `/by-mileage`, `/age-mileage-matrix`,
      `/by-body-type`, `/avg-mileage-by-age`, or `/high-mileage-segments`
      is observed when `/snapshots/latest` returns 404 (assert via mocked
      `fetch` / msw).
    - Vitest test mocks `/snapshots/latest` to 404 and asserts both
      conditions byte-exactly.

- **REQ-11**: WHEN `/snapshots/latest` returns 200, THE SYSTEM SHALL fan
  out seven react-query queries (one per stats endpoint) in parallel and
  render the seven widgets.
  - **Acceptance**:
    - Header strip text: `Vehicle age and mileage — data as of <YYYY-MM-DD>`
      where the date comes from `/snapshots/latest`. Asserted byte-exact.
    - Seven widgets render in a responsive grid:
      - Widget 1: production-year bar chart (Recharts `<BarChart>`),
        `data-testid="prod-year-chart"`.
      - Widget 2: first-LT-reg-year bar chart (Recharts `<BarChart>`),
        `data-testid="first-lt-reg-chart"`.
      - Widget 3: mileage-distribution bar chart (Recharts `<BarChart>`),
        `data-testid="mileage-chart"`.
      - Widget 4: age × mileage matrix (Chakra `Grid`, NOT Recharts),
        `data-testid="age-mileage-matrix"`. Renders exactly 7 rows × 6
        cols (=42 cells) reading from REQ-4. Per-cell color scale is a
        single-hue ramp keyed off the response's max `count`. Each cell
        exposes `data-age-bucket` and `data-mileage-bucket` so tests can
        assert wiring.
      - Widget 5: body-type bar chart (Recharts `<BarChart>`),
        `data-testid="body-type-chart"`. Renders top 8 + Other (+
        Unknown when present).
      - Widget 6: average-mileage-by-age line chart (Recharts
        `<LineChart>`), `data-testid="avg-mileage-line"`. X axis = REQ-6
        age buckets in fixed order; Y axis = `avg_rida_km`.
      - Widget 7: high-mileage segments table reusing `<DataTable>` from
        `frontend/src/components/DataTable/`. Columns (in order):
        `MARKE`, `KOMERCINIS_PAV`, `count_high_mileage`, `avg_rida` (km,
        rounded to integer), `avg_age` (years, 1 decimal). Initial sort:
        `count_high_mileage` desc.
    - Each widget is a separate component under
      `frontend/src/components/AgeMileage/` with a unit test asserting the
      expected primitive (`<BarChart>` / `<LineChart>` / `<DataTable>` /
      Chakra `Grid` for the matrix) and that it consumes the matching
      response shape from REQ-1..REQ-7.

- **REQ-12**: WHEN any of the seven stats fetches is pending, THE SYSTEM
  SHALL render a single Chakra `<Spinner>` with
  `aria-label="Loading age and mileage data"` in place of the widget grid.
  - **Acceptance**:
    - The byte-exact aria-label `Loading age and mileage data` appears on
      the spinner.
    - The header strip ("Vehicle age and mileage — data as of …") still
      renders (gated only on `/snapshots/latest`).
    - Vitest test mounts the page with mocked-pending stats fetches and
      asserts the spinner + aria-label.

- **REQ-13**: WHEN any of the seven stats fetches fails, THE SYSTEM SHALL
  render a Chakra `<Alert>` with the byte-exact text
  `Failed to load age and mileage data.` and a Retry button that re-fires
  all seven queries.
  - **Acceptance**:
    - Alert DOM contains the byte-exact string.
    - Retry click invokes `queryClient.invalidateQueries({ queryKey:
      ['vehicles', 'stats'] })` (or equivalent), causing all seven stats
      queries to refetch. Retry button reuses the styling of the
      `<DataTable>` retry button for consistency with
      `fleet-overview-dashboard` REQ-12.
    - Vitest test asserts both conditions.

### Tests

- **REQ-14**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  age-and-mileage stats-endpoint test matrix.
  - **Acceptance**:
    - 7 integration tests (one per endpoint) ingest a hand-crafted fixture
      (≤30 rows) covering: ≥3 in-range production years + ≥1 `>30 yrs` +
      ≥1 NULL; ≥1 row per mileage bin (including `>500k` and NULL); ≥9
      distinct `KEB_PAVADINIMAS` values to exercise the top-8 + Other
      rule; ≥1 row per of the 7 age buckets to exercise REQ-4 and REQ-6;
      ≥21 rows with `RIDA > 200000` spanning ≥21 distinct (`MARKE`,
      `KOMERCINIS_PAV`) combinations to exercise REQ-7's 20-cap.
    - 7 empty-DB tests (one per endpoint) assert
      `404 {"detail": "no snapshots ingested yet"}`.
    - The fixture lives at
      `backend/tests/vehicles/fixtures/sample-age-mileage.csv` and is
      loaded via the existing testcontainer fixture pattern
      (`Base.metadata.create_all`, NOT alembic), matching
      `fleet-overview-dashboard` REQ-13.

- **REQ-15**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the
  Age & Mileage page test matrix.
  - **Acceptance**:
    - One unit test per widget asserts the expected primitive renders
      with the response shape from the matching backend REQ.
    - Integration test
      `frontend/src/routes/_layout/-age-mileage-flow.test.tsx` (the `-`
      prefix is mandatory in `routes/_layout/` so TanStack Router does
      NOT treat it as a route) mocks all seven stats fetches +
      `/snapshots/latest`, mounts the page, and asserts header + each
      widget's `data-testid` is present in the DOM.
    - Empty-state test mocks `/snapshots/latest` to 404 and asserts the
      byte-exact empty-state copy + that no `/stats/*` request was made.
    - Loading-state test asserts the byte-exact `Loading age and mileage
      data` aria-label on the spinner.
    - Error-state test asserts the byte-exact `Failed to load age and
      mileage data.` and that Retry re-invokes the seven fetches.
    - Matrix-structure test asserts the `data-testid="age-mileage-matrix"`
      grid contains exactly 42 cells, each with `data-age-bucket` and
      `data-mileage-bucket` attributes whose values cover the full
      Cartesian product of REQ-6 age buckets × REQ-3 mileage buckets
      exactly once.

### Browser-probe (qa-engineer, ADR-0020)

- **REQ-16**: WHEN the qa-engineer runs the ADR-0020 browser-probe for
  this spec, THE SYSTEM SHALL be exercised in TWO passes (populated +
  empty) and findings appended to `notes.md`.
  - **Acceptance**:
    - Pass 1 (populated): the probe first runs `cd backend && uv run
      python -m app.modules.vehicles.cli ingest --csv
      tests/fixtures/sample-50.csv --snapshot-date 2026-01-01` (or an
      equivalent fixture covering all 42 matrix cells), then `make
      backend-dev` + `make frontend-dev`, signs in with the seeded
      admin, navigates to `/age-mileage`, captures console + network +
      DOM snapshot, and asserts: header strip text matches the byte-
      exact pattern, all seven `data-testid`s are present, the
      `age-mileage-matrix` grid contains 42 cells, no console errors,
      and all seven `/api/v1/vehicles/stats/*` requests for this spec
      returned 200.
    - Pass 2 (empty): truncate `vehicle_snapshots` + `import_log` (or
      use a fresh testcontainer DB), navigate to `/age-mileage`,
      assert the byte-exact empty-state copy is visible and that NO
      `/stats/*` requests were issued.
    - Findings (screenshots + network log + console log) appended to
      `docs/specs/dashboard-age-mileage/notes.md`.

## Non-goals

- **Per-vehicle predictive maintenance / parts-demand prediction** — that
  is **AI-1 Parts Demand Estimation**. This spec delivers only the
  descriptive cohort dimensions AI-1 will read from.
- **Multi-snapshot trend lines / YoY change indicators** — deferred to
  `delta-tracker` (separate spec) for the same reason as
  `fleet-overview-dashboard`: ≥4 well-spaced snapshots needed to compute.
- **Filters** (brand, model, region, fuel, owner, year range, mileage
  range) — QB-1 Dynamic Query Builder.
- **Drill-down from a heatmap cell or table row** to per-vehicle detail —
  separate spec.
- **CSV / PDF export** of any widget — separate spec.
- **Choropleth maps** of age or mileage by region — separate spec; needs
  Leaflet + LT geo boundaries.
- **i18n / Lithuanian translations** — locked to EN-only for v1.
- **Redis caching for the seven stats endpoints** — deferred for the same
  reason as `fleet-overview-dashboard`: no measured latency justifying it.
- **Materialized views** for any of the seven aggregates — same rationale.
- **New chart libraries** — Recharts only; the heatmap is intentionally
  chart-lib-free.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001,
  ADR-0005). Module shape per ADR-0003 — code lands in
  `backend/app/modules/vehicles/{routes,schemas,services}.py`.
- **Auth**: every stats endpoint requires `current_active_user` (ADR-0007,
  ADR-0014, ADR-0019).
- **Frontend stack**: React 18 + Vite + TS + TanStack Router + Chakra UI
  v3 + react-query + Recharts (existing dep — DO NOT add a new charting
  library; the heatmap uses Chakra `Grid`).
- **Performance**: each stats endpoint MUST execute as a single `GROUP BY`
  query against `vehicle_snapshots` using the existing indexes from
  `data-ingestion-tp` REQ-2. Target wall-time at 2.4M rows: <1s p95 on
  local Postgres for REQ-1..REQ-6; REQ-7 may run up to 1.5s p95 due to
  the (`MARKE`, `KOMERCINIS_PAV`) group-by cardinality.
- **Snapshot-default**: every endpoint reuses
  `services.resolve_snapshot_date` per `data-ingestion-tp` REQ-11. 404
  propagates as the empty-state signal.
- **Empty-DB**: the page MUST render against an empty DB.
- **Frozen UI strings** (assert byte-exact in tests):
  - `No vehicle data has been imported yet. Contact your administrator.`
  - `Loading age and mileage data` (aria-label)
  - `Failed to load age and mileage data.`
  - `Vehicle age and mileage — data as of {YYYY-MM-DD}`
  - Sidebar label: `Age & Mileage`
  - Heatmap test id: `age-mileage-matrix`
- **Fixed bucket schemas** (do not redefine in code):
  - Age buckets — REQ-6 of `fleet-overview-dashboard` (verbatim).
  - Mileage bins — pre-resolved decision 2 above.
  - Production-year + first-LT-reg-year cap — pre-resolved decisions 4–5.
- **Gate**: `make check` (backend + frontend) MUST be green before any
  task flips to ✅. Browser-probe (REQ-16) is qa-engineer's responsibility
  per ADR-0020 and is NOT a `/loop` gate (per ADR-0002).
- **No new dependencies** — no `package.json` / `pyproject.toml` additions.
- **No filters in v1** — `/age-mileage` accepts NO query params.

## Open questions

All resolved 2026-04-27. No outstanding questions; the seven endpoints'
bucket schemas, the heatmap implementation choice (CSS-grid over Recharts
ScatterChart), the high-mileage threshold, the body-type top-8-plus-Other
rollup, and the empty-state contract are all fixed by the brief and the
matching pre-resolved decisions.

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DB-5 — Vehicle Age & Mileage backlog entry (P0)
- `docs/features.md` § AI-1 — downstream consumer (Parts Demand
  Estimation, P0)
- `docs/findings.md` — frozen 69-column TP schema; this spec reads
  `GAMYBOS_METAI`, `RIDA`, `PIRM_REG_DATA_LT`, `KEB_PAVADINIMAS`, `MARKE`,
  `KOMERCINIS_PAV` and the materialized `vehicle_age_years`
- `docs/specs/data-ingestion-tp/spec.md` — REQ-1 (`vehicle_age_years`
  derived column), REQ-2 (indexes), REQ-11 (snapshot-default +
  `/snapshots/latest`)
- `docs/specs/fleet-overview-dashboard/spec.md` — REQ-6 (the 7 age
  buckets reused verbatim), REQ-7 (404 empty-state contract), REQ-12
  (`<DataTable>` retry-button styling), REQ-15 (two-pass browser-probe
  pattern)
- `docs/specs/table-foundation/spec.md` — `<DataTable>` primitive reused
  by REQ-11 widget 7
- `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005`
  (uv), `0006` (gate aggregation), `0007` (auth), `0012` (TanStack
  Router), `0014` (Argon2), `0019` (pwdlib), `0020` (browser-probe)

## Change log

- 2026-04-27 — initial draft (16 REQs, 0 open questions). Seven backend
  stats endpoints (`/stats/by-production-year`, `/by-first-lt-reg-year`,
  `/by-mileage`, `/age-mileage-matrix`, `/by-body-type`,
  `/avg-mileage-by-age`, `/high-mileage-segments`) plus a new Vehicle Age
  & Mileage React route at `/age-mileage` with seven widgets (3 Recharts
  bars, 1 CSS-grid heatmap, 1 Recharts bar with Other rollup, 1 Recharts
  line, 1 `<DataTable>`-backed segment table). Reuses
  `fleet-overview-dashboard`'s 7 age buckets verbatim, the snapshot-
  default + 404 empty-state contract, and the two-pass qa-engineer
  browser-probe pattern. AI-1 (Parts Demand Estimation) link called out
  in Background as the downstream consumer — only descriptive cohort
  dimensions are in scope here; predictive logic and the maintenance-
  schedule data source remain AI-1's concern.

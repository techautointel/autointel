# Design: Fuel & Emissions Dashboard

> Realizes [spec.md](./spec.md). Written by `planner` agent. Re-planned 2026-04-27 after spec consolidation refinement (16 → 15 REQs, 7 → 6 owned backend endpoints).

## Approach

Six aggregate-stats endpoints land inside the existing
`backend/app/modules/vehicles/` module (`stats.py` helper + `routes.py`
handlers + `schemas.py` response models), each implemented as a single
`GROUP BY` against `vehicle_snapshots` joined to its lookup tables. The
endpoints reuse the snapshot-default contract
(`services.resolve_snapshot_date`), the `current_active_user` dependency,
and the empty-DB-404 pattern already cemented by the 6 stats endpoints
shipped by `fleet-overview-dashboard` T01–T03 and the 2 stats endpoints
shipped by `fleet-overview-emissions-widgets`. The 7th widget on this
dashboard (Emission standard distribution) does NOT define a new
endpoint; it consumes the sibling-owned
`/api/v1/vehicles/stats/by-emission-standard` endpoint via the shared
`dashboardStatsByEmissionStandardQueryOptions` factory in
`frontend/src/lib/dashboard.ts`. No new module, no new auth surface, no
new dependencies (Recharts already bundled).

The CO₂ fallback rule (`COALESCE(co2_kiekis_wltp, co2_kiekis)`) is the
load-bearing primitive shared by REQ-3 (CO₂ histogram), REQ-4 (avg-CO₂
by county), and REQ-6 (total-CO₂ proxy). It is encoded **once** as a
private SQL-expression builder helper in `stats.py`
(`_per_row_co2_expr()`) and reused verbatim across all three endpoints.
The 23 fixed CO₂ histogram bins are produced via a single `CASE`
expression that returns the bin label directly (no Python-side
post-processing), then padded to the full 23-bucket fixed order in the
helper before the route layer wraps it in the response envelope.
Similarly, REQ-5 (Euro × Fuel cross-tab) reuses the canonical
`derive_emission_standard` SQL helper from `fleet-overview-emissions-widgets`'s
`stats.py` (the same `CASE WHEN` pattern that powers
`/stats/by-emission-standard`) to guarantee byte-exact label parity, and
the helper pads the cross-tab so every fuel code emits all 8 Euro
buckets even when zero-count.

The frontend adds a new route file at
`frontend/src/routes/_layout/fuel-emissions.tsx` that mirrors the proven
shell from `routes/_layout/index.tsx`: gate on `/snapshots/latest` →
404 yields the byte-exact empty-state (no fan-out); 200 fans out **7**
`useQuery` calls (6 owned + 1 sibling-imported) sharing the
`dashboardStatsQueryKeyPrefix` so the existing Retry button can
invalidate all of them with a single call. New
`*QueryOptions()` factories for the 6 owned endpoints are added to the
existing `frontend/src/lib/dashboard.ts` (NOT a new file — the sibling
spec is the established home for the dashboard-family fetchers and the
pattern is proven). Six new chart components and one indicator-card
component live under `frontend/src/components/FuelEmissions/`. The
frozen `Total fleet CO₂ proxy` disclaimer string is hoisted into a
module-level `const` referenced by both the indicator-card component
and its unit test so drift is caught at gate-time.

The Sidebar gets one new entry `Fuel & Emissions` linking to
`/fuel-emissions`, inserted directly under the existing `Fleet Overview`
entry. The link target is a brand-new route — no retargeting of an
existing placeholder.

## Inter-spec dependency (load-bearing)

This spec **depends on `fleet-overview-emissions-widgets` shipping
FIRST**. The dependency is hard, not advisory. Three concrete artefacts
must exist in the repo before T01 of this spec can run:

1. **`derive_powertrain(row)` helper** in
   `backend/app/modules/vehicles/services.py`. Imported by REQ-2's
   `stats_ev_adoption_by_year` helper (the per-row counters use the
   same precedence as the canonical rule, even though this spec's
   chart reports column-level rather than precedence-resolved counts).
   This spec **MUST NOT** redefine the helper.

2. **`/api/v1/vehicles/stats/by-emission-standard` endpoint** mounted
   under `backend/app/modules/vehicles/routes.py` and backed by an
   `derive_emission_standard` SQL `CASE WHEN` expression (or
   equivalent helper) in `backend/app/modules/vehicles/stats.py`.
   This spec's REQ-5 (`/stats/euro-by-fuel`) **MUST IMPORT** that
   same SQL builder so the 8-bucket Euro labels are byte-exact across
   the dashboard family. This spec does **NOT** redefine the
   `/by-emission-standard` route.

3. **`dashboardStatsByEmissionStandardQueryOptions` factory** (or the
   equivalent `useByEmissionStandardQuery` wrapper hook) exported from
   `frontend/src/lib/dashboard.ts`. Imported verbatim by widget #3
   (the Emission standard distribution chart). This spec **MUST NOT**
   define a duplicate fetcher under
   `frontend/src/components/FuelEmissions/` or anywhere else.

There is **no stub fallback**. If any of the three artefacts is
missing at task-pickup time, the implementer must surface the gap to
the orchestrator and pause the loop — they MUST NOT inline a local
implementation. The order of `/loop` execution is therefore:

```
fleet-overview-emissions-widgets   →   THIS spec (dashboard-fuel-emissions)
```

This ordering also resolves the file-level merge-conflict risk on the
shared hot-spot files
`backend/app/modules/vehicles/{stats.py, routes.py, schemas.py}` and
`frontend/src/lib/dashboard.ts` — see Risks.

## Architecture

```mermaid
flowchart LR
    A[React<br/>routes/_layout/fuel-emissions.tsx] -->|GET /snapshots/latest| B[FastAPI<br/>vehicles.routes]
    B --> C[vehicles.services<br/>resolve_snapshot_date]
    C --> D[(Postgres<br/>vehicle_snapshots<br/>+ import_log)]
    A -->|404 → empty state| A
    A -->|200 → fan-out 7| E[7 react-query queries]
    E -->|GET /stats/by-fuel-detail| B
    E -->|GET /stats/ev-adoption-by-year| B
    E -->|GET /stats/co2-distribution| B
    E -->|GET /stats/co2-by-county| B
    E -->|GET /stats/euro-by-fuel| B
    E -->|GET /stats/co2-total| B
    E -->|GET /stats/by-emission-standard<br/>SIBLING-OWNED| B
    B --> F[vehicles.stats helpers<br/>stats_by_fuel_detail<br/>stats_ev_adoption_by_year<br/>stats_co2_distribution<br/>stats_co2_by_county<br/>stats_euro_by_fuel<br/>stats_co2_total<br/>+ shared _per_row_co2_expr]
    F --> D
    F -.imports.-> G[derive_emission_standard<br/>derive_powertrain<br/>SIBLING-OWNED]
    E --> H[Recharts<br/>BarChart × 4 + LineChart × 1<br/>+ horizontal BarChart × 1<br/>+ stacked BarChart × 1<br/>+ Indicator Card × 1]
    H --> A
```

## File plan

### Create

- `backend/app/modules/vehicles/stats.py` — **extend** with 6 new helpers
  (`stats_by_fuel_detail`, `stats_ev_adoption_by_year`,
  `stats_co2_distribution`, `stats_co2_by_county`, `stats_euro_by_fuel`,
  `stats_co2_total`) plus the private `_per_row_co2_expr()` SQL builder.
  File already exists from `fleet-overview-dashboard`; this is an extend,
  not a create. (Listed under Modify too — keeping here for visibility on
  the new helper surface.)
- `backend/tests/vehicles/test_fuel_emissions_stats.py` — integration
  tests for the 6 new endpoints (populated + empty-DB matrices).
- `backend/tests/vehicles/fixtures/sample-fuel-emissions.csv` — ~12-row
  hand-crafted fixture spanning all dimensions per REQ-14 acceptance.
- `frontend/src/components/FuelEmissions/TotalCo2Card.tsx` — indicator
  card for REQ-6 / widget #1 of the page header strip.
- `frontend/src/components/FuelEmissions/FuelDetailChart.tsx` — widget #1
  Recharts `<BarChart>`.
- `frontend/src/components/FuelEmissions/EvAdoptionChart.tsx` — widget #2
  Recharts `<LineChart>` with two series.
- `frontend/src/components/FuelEmissions/EmissionStandardChart.tsx` —
  widget #3. **Imports the sibling-owned query hook from
  `frontend/src/lib/dashboard.ts`. No new fetcher, no new query options.**
  Fixed 8-bucket order, byte-exact labels.
- `frontend/src/components/FuelEmissions/Co2DistributionChart.tsx` —
  widget #4 Recharts `<BarChart>` with 23 fixed bins.
- `frontend/src/components/FuelEmissions/Co2ByCountyChart.tsx` — widget
  #5 horizontal `<BarChart>` (`layout="vertical"`).
- `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx` — widget #6
  stacked `<BarChart>`. **Stack labels (Euro 1..6, Other, Unknown)
  byte-exact per the canonical sibling scheme.**
- `frontend/src/components/FuelEmissions/TotalCo2Card.test.tsx`
- `frontend/src/components/FuelEmissions/FuelDetailChart.test.tsx`
- `frontend/src/components/FuelEmissions/EvAdoptionChart.test.tsx`
- `frontend/src/components/FuelEmissions/EmissionStandardChart.test.tsx`
- `frontend/src/components/FuelEmissions/Co2DistributionChart.test.tsx`
- `frontend/src/components/FuelEmissions/Co2ByCountyChart.test.tsx`
- `frontend/src/components/FuelEmissions/EuroByFuelChart.test.tsx`
- `frontend/src/routes/_layout/fuel-emissions.tsx` — new TanStack Router
  file route at `/fuel-emissions`.
- `frontend/src/routes/_layout/-fuel-emissions.test.tsx` — vitest unit
  tests for the route shell (loading / error / empty / populated +
  header byte-exact + total-CO₂ card byte-exact). The `-` prefix is
  **mandatory** inside `routes/_layout/` so TanStack Router does NOT
  treat the test file as a route.
- `frontend/src/routes/_layout/-fuel-emissions-flow.test.tsx` —
  end-to-end-shaped vitest integration test mounting the dashboard with
  all 7 fetches (6 owned + 1 sibling) mocked happy-path.
- `docs/specs/dashboard-fuel-emissions/notes.md` — implementer +
  reviewer + qa-engineer working notes; opens with the inter-spec
  dependency reminder.

### Modify

- `backend/app/modules/vehicles/stats.py` — extend with 6 helpers (see
  Create note above).
- `backend/app/modules/vehicles/routes.py` — add 6 `GET /stats/*` route
  handlers + their auth guards. Each handler accepts an optional
  `snapshot_date=YYYY-MM-DD` query param and delegates to a stats
  helper. **Parallel-edit hot spot with
  `fleet-overview-emissions-widgets` — that spec ships first; this spec
  appends.**
- `backend/app/modules/vehicles/schemas.py` — add 6 response models
  (`StatsByFuelDetail`, `StatsEvAdoptionByYear`, `StatsCo2Distribution`,
  `StatsCo2ByCounty`, `StatsEuroByFuel`, `StatsCo2Total`) + their item
  rows. **Parallel-edit hot spot — append, do not reorder existing
  schemas.**
- `frontend/src/lib/dashboard.ts` — extend with 6 new
  `*QueryOptions()` factories (one per owned endpoint) + 6 typed
  response interfaces. Reuse the existing
  `dashboardStatsQueryKeyPrefix`. **Parallel-edit hot spot — append,
  do not modify the sibling-owned `dashboardStatsByEmissionStandardQueryOptions`.**
- `frontend/src/lib/dashboard.test.ts` — extend with 6 new helper tests
  (200 / 401 / network-error matrix per the existing pattern).
- `frontend/src/components/Common/Sidebar.tsx` — insert one new nav
  entry `Fuel & Emissions` linking to `/fuel-emissions`, directly under
  the existing `Fleet Overview` entry.
- `frontend/src/components/Common/Sidebar.test.tsx` — update the
  expected nav-entry list and order (insert one entry).
- `frontend/src/routeTree.gen.ts` — auto-regenerated by TanStack Router
  when the new route file lands; do NOT hand-edit.

### Out of scope (do NOT touch)

- `backend/app/modules/vehicles/models.py` — schema is shipped + frozen.
- `backend/alembic/` — no migration in this spec.
- `pyproject.toml` / `package.json` — no dep adds.
- `backend/app/core/` — no cross-cutting changes.
- The sibling-owned `derive_powertrain(row)` and
  `derive_emission_standard` helpers in
  `backend/app/modules/vehicles/services.py` /
  `backend/app/modules/vehicles/stats.py` — **import only, do NOT
  modify**.
- The sibling-owned `dashboardStatsByPowertrainQueryOptions` and
  `dashboardStatsByEmissionStandardQueryOptions` factories in
  `frontend/src/lib/dashboard.ts` — **import only, do NOT modify**.
- The existing `/api/v1/vehicles/stats/by-emission-standard` route — owned
  by the sibling spec, consumed here.
- The existing 5 `frontend/src/components/FleetOverview/*` charts and
  the 2 sibling-spec `FleetOverview/{PowertrainChart,EmissionStandardChart}.tsx`
  charts — separate dashboard, separate component scope.

## Data model

No new database tables or migrations. The 6 owned stats endpoints read
existing columns only: `degalai_id`, `tersalu_lygis_id`, `apskritis_id`,
`elektrine_tp`, `hibridines_tp_kategorija`, `pirm_reg_data_lt`,
`co2_kiekis`, `co2_kiekis_wltp`, `dae_statusas_id` (all already loaded
by `data-ingestion-tp`).

### Backend response shapes (Pydantic, `model_config = ConfigDict(from_attributes=True)`)

```python
# REQ-1
class FuelDetailItem(BaseModel):
    degalai_code: str               # "Unknown" sentinel for NULL FK
    degalai_description_en: str | None
    count: int

class StatsByFuelDetail(BaseModel):
    snapshot_date: date
    items: list[FuelDetailItem]    # sorted desc by count

# REQ-2
class EvAdoptionItem(BaseModel):
    year: int
    bev_count: int
    hybrid_count: int

class StatsEvAdoptionByYear(BaseModel):
    snapshot_date: date
    items: list[EvAdoptionItem]    # sorted asc by year, leading-zero years suppressed

# REQ-3
class Co2BinItem(BaseModel):
    bin_label: str                 # e.g. "0–19", "400+", "Unknown"
    bin_lower: int | None          # null for "Unknown"
    bin_upper: int | None          # null for "Unknown" and "400+"
    count: int

class StatsCo2Distribution(BaseModel):
    snapshot_date: date
    items: list[Co2BinItem]        # ALWAYS 23 items in fixed order

# REQ-4
class Co2ByCountyItem(BaseModel):
    apskritis_code: str            # "Unknown" sentinel for NULL FK
    apskritis_description_en: str | None
    avg_co2_g_per_km: float | None # null when no eligible rows
    vehicle_count: int             # excludes Unknown-CO₂ rows

class StatsCo2ByCounty(BaseModel):
    snapshot_date: date
    items: list[Co2ByCountyItem]   # sorted desc by avg, nulls last

# REQ-5
class EuroByFuelItem(BaseModel):
    emission_standard: str         # one of "Euro 1".."Euro 6", "Other", "Unknown" — byte-exact sibling scheme
    degalai_code: str              # one fuel code per row, "Unknown" sentinel for NULL FK
    count: int                     # 0-counts STILL emitted

class StatsEuroByFuel(BaseModel):
    snapshot_date: date
    items: list[EuroByFuelItem]    # for each fuel code, all 8 Euro buckets emitted in fixed order

# REQ-6
class StatsCo2Total(BaseModel):
    snapshot_date: date
    total_co2_g_per_km: int        # SUM of per-row CO₂ across active+covered rows
    total_co2_tonnes_per_km: float # rounded to 2 dp
    active_vehicle_count: int      # all dae_statusas == "T"
    covered_vehicle_count: int     # active AND non-null per-row CO₂
```

### Frontend types (`lib/dashboard.ts` extend)

TypeScript interfaces transpiled from backend Pydantic shapes verbatim
(snake_case preserved, same convention as the existing 6 stats types).
Each new `*QueryOptions()` factory pins `staleTime: 30_000`, retries on
non-401 errors, and uses the existing `dashboardStatsQueryKeyPrefix`
for invalidation parity with the Retry button. Widget #3 (Emission
standard distribution) does NOT add a new factory — it reuses
`dashboardStatsByEmissionStandardQueryOptions` already exported by the
sibling spec.

## API contract

All routes mounted at `/api/v1/vehicles/stats/*`. All require
`current_active_user`. **6 routes owned by this spec**; the 7th
(`/by-emission-standard`) is owned by the sibling spec and consumed
here on the frontend.

| Method | Path | Request | Response (200) | 404 body | Auth |
|---|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/by-fuel-detail` | `?snapshot_date=YYYY-MM-DD` (optional) | `StatsByFuelDetail` | `{"detail": "no snapshots ingested yet"}` | session cookie |
| GET | `/api/v1/vehicles/stats/ev-adoption-by-year` | same | `StatsEvAdoptionByYear` | same | same |
| GET | `/api/v1/vehicles/stats/co2-distribution` | same | `StatsCo2Distribution` | same | same |
| GET | `/api/v1/vehicles/stats/co2-by-county` | same | `StatsCo2ByCounty` | same | same |
| GET | `/api/v1/vehicles/stats/euro-by-fuel` | same | `StatsEuroByFuel` | same | same |
| GET | `/api/v1/vehicles/stats/co2-total` | same | `StatsCo2Total` | same | same |
| GET | `/api/v1/vehicles/stats/by-emission-standard` | same | sibling-owned | sibling-owned | sibling-owned |

The 404 body is identical to the existing endpoints — fires only when
no `snapshot_date` was supplied AND no successful snapshot exists.
When `snapshot_date` IS supplied but the snapshot has 0 rows, the
endpoint returns 200 with zero-count items per the established pattern.

OpenAPI delta is auto-generated; the dashboard frontend deliberately
uses `lib/dashboard.ts` (hand-rolled fetch) NOT the generated client.
`make generate-client` MAY still be run to keep the generated `client/`
in sync.

## Test strategy

### Backend (`make check-backend`)

- **Unit** — none required separately. The 6 helpers are thin wrappers
  over SQLAlchemy `select(...).group_by(...)` with shared
  `_per_row_co2_expr()`; pure-function correctness gets inline coverage
  from the integration tests below.
- **Integration** (`backend/tests/vehicles/test_fuel_emissions_stats.py`):
  - **Fixture seeding helper** — loads `sample-fuel-emissions.csv` via
    `services.stream_ingest` against the `async_db_session`
    testcontainer (existing pattern). Fixture spans ≥3 fuels (incl.
    BEV + Hybrid), ≥3 Euro classes, CO₂ values across ≥3 histogram
    bins + at least one row with both `CO2_KIEKIS_WLTP` and `CO2_KIEKIS`
    NULL (Unknown bucket) + ≥1 row using NEDC fallback only, ≥2
    counties, ≥1 active + ≥1 deregistered, ≥3 distinct registration
    years inside the 15-year window leading to `2026-01-01`.
  - **6 populated tests** — one per owned endpoint. Mount FastAPI via
    the existing test-client fixture; authenticate via the existing
    test-user seeding helper; assert response shape + bucket counts.
    Covers REQ-1..REQ-6.
  - **6 empty-DB tests** — same harness without seeding the CSV;
    assert each endpoint returns 404 with the byte-exact
    `"no snapshots ingested yet"` body. Covers REQ-7.
  - **Fixed-bucket order assertions** — REQ-3 requires the 23 fixed
    CO₂ bins in stable order INCLUDING zero-count buckets; REQ-5
    requires every fuel code emit all 8 Euro buckets in fixed order
    INCLUDING zero-count combinations. Both are byte-exact list
    comparisons.
  - **CO₂ fallback test** — explicit assertion that a row with WLTP
    NULL but NEDC non-null is bucketed by NEDC; a row with both NULL
    bucketed as `Unknown`.
  - **Total CO₂ test** — assert both the integer sum and the tonnes
    conversion within ±0.01 (REQ-6).
  - **Note**: `/by-emission-standard` is NOT in this matrix — owned
    by the sibling spec.

### Frontend (`make check-frontend`)

- **Per-chart / per-component unit tests**
  (`components/FuelEmissions/*.test.tsx`) — 7 tests, one per chart /
  card. Each mounts the component with hand-crafted data and asserts:
  - The Recharts primitive (`<BarChart>` / `<LineChart>` / etc.) is
    rendered (`container.querySelector(".recharts-surface")`,
    `.recharts-bar-rectangle`, `.recharts-line-curve`, etc.).
  - Data flows through (e.g. "23 bars rendered for 23-bin input",
    "8 stack layers for 8-bucket Euro input", "10 bars for 10
    counties").
  - **Widget #3 (`EmissionStandardChart.test.tsx`)** additionally
    asserts: (a) the import path of the query hook points at
    `frontend/src/lib/dashboard.ts` (NOT a local fetcher), (b) the 8
    Euro bucket labels in the rendered DOM are byte-exact
    `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`, `Euro 6`,
    `Other`, `Unknown`, (c) the underlying fetch URL is
    `/api/v1/vehicles/stats/by-emission-standard`.
  - **Widget #6 (`EuroByFuelChart.test.tsx`)** additionally asserts
    the 8 frozen Euro stack-key labels byte-exact in the same fixed
    order.
  - **Widget #1 (`TotalCo2Card.test.tsx`)** additionally asserts the
    byte-exact disclaimer string and the byte-exact card title and
    coverage subtext.
- **`lib/dashboard.test.ts` extension** — 6 new helper tests (one per
  added factory): 200 → typed payload, 401 → `AuthUnauthorizedError`,
  network error → `AuthNetworkError`, 404 (where applicable) → typed
  empty sentinel.
- **Route shell unit tests**
  (`routes/_layout/-fuel-emissions.test.tsx`):
  - **Loading**: `/snapshots/latest` pending → assert
    `getByLabelText("Loading dashboard data")`.
  - **Empty**: `/snapshots/latest` 404 → assert
    `getByText("No vehicle data has been imported yet. Contact your administrator.")`
    AND `vi.spyOn(global, "fetch")` was NOT called for any
    `/api/v1/vehicles/stats/*` URL (including the sibling-owned
    `/by-emission-standard`).
  - **Error**: `/snapshots/latest` 200 + at least one `/stats/*` 500
    → assert `getByText("Failed to load dashboard data.")`; clicking
    Retry calls
    `queryClient.invalidateQueries({queryKey: dashboardStatsQueryKeyPrefix})`.
  - **Header byte-exact**: `/snapshots/latest` 200 →
    `getByText("Fuel & emissions — data as of 2026-01-01")`.
  - **Total CO₂ card byte-exact**: assert the title `Total fleet CO₂
    proxy`, the value `{x.xx} t/km`, the disclaimer (frozen string),
    and the coverage subtext.
- **Integration test**
  (`routes/_layout/-fuel-emissions-flow.test.tsx`):
  - Mount `/fuel-emissions` inside a TanStack Router `RouterProvider`
    with all 7 fetches mocked happy-path:
    - `/snapshots/latest` → `{snapshot_date: "2026-01-01", ...}`.
    - 6 owned `/stats/*` endpoints → realistic-shaped payloads.
    - sibling-owned `/stats/by-emission-standard` → 8-bucket payload
      `[{emission_standard: "Euro 1", count: …}, …, {emission_standard:
      "Unknown", count: …}]` byte-exact.
  - Assert ALL of: header byte-exact, total-CO₂ card present, all 6
    chart containers present (query by `data-testid` on each chart
    wrapper), no spinner, no error alert.
  - Separate test for empty-state path: `/snapshots/latest` 404 →
    empty-state copy in DOM AND no `/stats/*` request issued.

### E2E (qa-engineer browser-probe per ADR-0020)

NOT a `/loop` gate. Two-pass per the spec's Browser-probe REQ:

1. **Pass 1 — populated**: ingest `tests/fixtures/sample-50.csv` (the
   shared fixture seeded by `fleet-overview-dashboard` T09; create
   inline if absent via `head -n 51 src/data/Atviri_TP_parko_duomenys.csv`),
   navigate to `/fuel-emissions`, assert header byte-exact + indicator
   card + 6 Recharts SVGs + no console errors + all 7 `/stats/*`
   requests returned 200 (the 6 owned + the sibling-owned
   `/by-emission-standard`).
2. **Pass 2 — empty**: truncate `vehicle_snapshots` + `import_log`,
   navigate to `/fuel-emissions`, assert byte-exact empty-state copy
   AND no `/stats/*` request issued (including the sibling-owned one).

Findings (screenshots + network log + console log) appended to
`docs/specs/dashboard-fuel-emissions/notes.md`.

## Risks & rollback

- **Risk: file-level merge conflict with `fleet-overview-emissions-widgets`**
  on `backend/app/modules/vehicles/{stats.py, routes.py, schemas.py}`
  and `frontend/src/lib/dashboard.ts`. Both specs append handlers,
  helpers, schemas, and query-options factories to the same files.
  This is no longer about endpoint label drift (resolved by the spec
  refinement that consolidated `/by-emission-standard` ownership) — it
  is now purely a Git-level conflict risk during parallel `/loop`
  execution. **Mitigation**: hard ordering — `fleet-overview-emissions-widgets`
  ships **first**, this spec appends. T01 of this spec opens
  `notes.md` with a 5-line dependency-check block; before each backend
  task that touches `stats.py`/`routes.py`/`schemas.py`, the
  implementer greps for the sibling-owned exports
  (`stats_by_emission_standard`, `derive_emission_standard`,
  `derive_powertrain`, `dashboardStatsByEmissionStandardQueryOptions`)
  and halts if absent.
- **Risk: 23 fixed CO₂ bins ordering drift**. REQ-3 requires the 23
  bins (`0–19`, `20–39`, …, `380–399`, `400+`, `Unknown`) returned in
  byte-exact stable order INCLUDING empty bins (count = 0).
  **Mitigation**: the helper builds the full label list as a
  module-level `tuple` constant
  (`CO2_BIN_LABELS: tuple[str, ...] = (...)`) referenced by both the
  helper (which left-joins SQL output against this list to pad zero
  buckets) and the integration test (which asserts
  `[item["bin_label"] for item in body["items"]] == list(CO2_BIN_LABELS)`).
  Drift impossible without changing the constant, which fails the
  test.
- **Risk: `/by-emission-standard` consumer divergence**. Widget #3
  must consume the sibling-owned hook AND no second fetcher may
  exist under `frontend/src/components/FuelEmissions/`. **Mitigation**:
  REQ-11 acceptance includes a code-level lint/grep test
  (in `EmissionStandardChart.test.tsx` or a colocated `.test.ts`
  helper) that asserts no `fetch(.*by-emission-standard)` literal
  exists under `frontend/src/components/FuelEmissions/`. The chart
  component imports the hook by name and a TS type error will surface
  if the sibling spec hasn't shipped.
- **Risk: CO₂ fallback rule misapplied**. `COALESCE(co2_kiekis_wltp,
  co2_kiekis)` must be applied **once**, in SQL, by the
  `_per_row_co2_expr()` helper. Frontend NEVER recomputes.
  **Mitigation**: the 3 helpers that use CO₂ all import the same
  builder; integration tests assert the NEDC-fallback row and the
  both-NULL row are bucketed correctly.
- **Risk: EV-adoption window suppression rule**. REQ-2 requires
  leading zero-years (older than first non-zero) to be suppressed but
  mid-window zero-years preserved. **Mitigation**: helper assembles
  the 15-year list, then trims from the left while
  `bev_count == 0 AND hybrid_count == 0`. Integration test pins a
  fixture with a known leading zero-year and a known mid-window
  zero-year and asserts both behaviours.
- **Risk: frozen UI string drift** (Total CO₂ disclaimer, header,
  card title, etc.). **Mitigation**: hoist all frozen strings into
  module-level `const`s in
  `frontend/src/routes/_layout/fuel-emissions.tsx` and
  `frontend/src/components/FuelEmissions/TotalCo2Card.tsx`; vitest
  assertions use `getByText` with the exact literal (NOT a regex).
- **Risk: stats endpoint perf regression**. Postgres `GROUP BY` over
  2.4M rows is <1s with the existing indexes from `data-ingestion-tp`
  REQ-2 per the spec's perf target. **Mitigation**: integration tests
  log query duration; if any single query exceeds 500ms locally,
  surface in `notes.md` rather than silently adding caching (the
  spec forbids caching in v1).
- **Rollback**: `git revert <commit>` is safe end-to-end. No alembic
  down-migration needed (no schema change). Disabling the dashboard
  reverts the route file + sidebar entry; the 6 stats endpoints can
  be left in place (orphaned) or revert-deleted with the route
  restoration. The sibling-owned `/by-emission-standard` is
  unaffected.

## Dependencies

Upstream specs that must be done first (HARD ordering):

- `docs/specs/data-ingestion-tp/spec.md` — schema + indexes + CLI
  ingest + `/snapshots/latest` + `services.resolve_snapshot_date`
  (shipped).
- `docs/specs/auth-1-frontend-login/spec.md` — `current_active_user`
  guard + 401 client wiring (shipped).
- `docs/specs/settings-foundation/spec.md` — `lib/*.ts`
  hand-rolled-fetch pattern (shipped).
- `docs/specs/table-foundation/spec.md` — `<DataTable>` retry button
  styling reused for the error-state Retry button (shipped).
- `docs/specs/fleet-overview-dashboard/spec.md` — established
  `lib/dashboard.ts`, `dashboardStatsQueryKeyPrefix`, frozen UI
  strings, the 6 baseline stats endpoints, and the sidebar `Fleet
  Overview` entry directly above which this spec inserts (shipped).
- **`docs/specs/fleet-overview-emissions-widgets/spec.md` —
  load-bearing. Ships THREE concrete artefacts that this spec
  depends on:**
  1. `derive_powertrain(row)` in
     `backend/app/modules/vehicles/services.py`.
  2. `/api/v1/vehicles/stats/by-emission-standard` route +
     `derive_emission_standard` SQL builder in
     `backend/app/modules/vehicles/{routes.py, stats.py}`.
  3. `dashboardStatsByEmissionStandardQueryOptions` (or
     `useByEmissionStandardQuery`) in
     `frontend/src/lib/dashboard.ts`.
  **No stub fallback. Halt and surface if missing.**

## Decisions recorded

No new ADRs. The spec reuses existing decisions only:
- ADR-0001 (FastAPI), 0003 (modular monolith), 0005 (uv), 0006 (gate
  aggregation), 0007 (auth), 0011 (observability), 0012 (TanStack
  Router), 0014 (Argon2), 0020 (browser-probe).

## Change log

- 2026-04-27 — initial design (16 REQs, 7 backend endpoints, 15 tasks).
- 2026-04-27 — re-planned after spec consolidation. Endpoint count
  reduced 7 → 6 (the duplicate `/by-emission-standard` removed). REQ
  count reduced 16 → 15. Widget #3 retained but reduced to a thin
  "wire up the sibling hook" frontend task. Inter-spec dependency
  promoted to its own design subsection at the top with three
  explicitly-named artefacts and a hard `no stub fallback` rule. File
  plan updated to reflect that no new fetcher is added under
  `components/FuelEmissions/` for widget #3 and that
  `lib/dashboard.ts` is **extended** (not created) — the sibling spec
  ships first and owns the file. Risk wording for the parallel-edit
  hot spot updated: this is now a file-level merge-conflict risk, not
  a label-drift risk.

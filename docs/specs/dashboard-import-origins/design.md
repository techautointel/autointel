# Design: Import Origins Dashboard

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Extend the existing `backend/app/modules/vehicles/{routes,schemas,services}.py`
module with **6 new aggregate-stats endpoints** and add a new TanStack Router
React route at `/import-origins` plus 6 widget components under
`frontend/src/components/ImportOrigins/`. The dashboard mirrors the
`fleet-overview-dashboard` and `dashboard-age-mileage` scaffolding contracts
verbatim: the route fetches `/snapshots/latest` first, renders the byte-exact
empty-state copy on 404, and only fans out the 6 stats fetches on 200. Every
endpoint reuses `services.resolve_snapshot_date` for snapshot defaulting,
requires `current_active_user`, and returns
`404 {"detail": "no snapshots ingested yet"}` on empty-DB-without-explicit-date.
The 4-bucket bloc rule (Domestic / EU / Non-EU / Unknown) is encoded as a
module-level constant `EU_MEMBER_ISO3` (26 codes — LTU excluded since it
becomes Domestic) in `services.py`. The 10×10 origin × county heatmap reuses
the same Chakra `Grid` cell-rendering approach proven in
`dashboard-age-mileage`'s `<AgeMileageMatrix>` (NOT Recharts), keeping the
heatmap chart-lib-free. No new dependencies, no Redis caching, no migrations.

## Architecture

```mermaid
flowchart LR
    Client[Browser /import-origins] -->|GET /snapshots/latest| Snap[FastAPI /snapshots/latest]
    Snap -->|404| Empty[Empty state copy]
    Snap -->|200 + snapshot_date| FanOut{Fan-out: 6 react-query fetches}
    FanOut -->|by-origin| R1[/stats/by-origin/]
    FanOut -->|origin-by-year| R2[/stats/origin-by-year/]
    FanOut -->|origin-by-county| R3[/stats/origin-by-county/]
    FanOut -->|brand-by-origin| R4[/stats/brand-by-origin/]
    FanOut -->|avg-age-by-origin| R5[/stats/avg-age-by-origin/]
    FanOut -->|origin-bloc-breakdown| R6[/stats/origin-bloc-breakdown/]
    R1 --> Svc[services.py: GROUP BY queries]
    R2 --> Svc
    R3 --> Svc
    R4 --> Svc
    R5 --> Svc
    R6 --> Svc
    Svc -->|single GROUP BY each| DB[(vehicle_snapshots)]
    R1 --> Grid[Widget grid]
    R2 --> Grid
    R3 --> Grid
    R4 --> Grid
    R5 --> Grid
    R6 --> Grid
    Grid --> Bar[OriginBar - Recharts BarChart]
    Grid --> Area[OriginByYearArea - Recharts stacked AreaChart]
    Grid --> Heat[OriginCountyMatrix - Chakra Grid]
    Grid --> BBO[BrandByOriginBar - Recharts horizontal stacked BarChart]
    Grid --> Avg[AvgAgeByOriginBar - Recharts BarChart]
    Grid --> Donut[OriginBlocDonut - Recharts PieChart]
```

### Bloc-rule decision tree (REQ-6)

```mermaid
flowchart TD
    Row[Vehicle row] --> Q1{KILMES_SALIS NULL or empty?}
    Q1 -->|Yes| Unknown[Unknown bucket]
    Q1 -->|No| Q2{Code == LTU?}
    Q2 -->|Yes| Domestic[Domestic bucket]
    Q2 -->|No| Q3{Code in EU_MEMBER_ISO3 26-set?}
    Q3 -->|Yes| EU[EU bucket]
    Q3 -->|No| NonEU[Non-EU bucket]
```

## File plan

### Create (backend)

- `backend/app/modules/vehicles/services.py` — extend with `EU_MEMBER_ISO3`
  module-level constant (26 ISO-3 codes, excluding LTU), top-N cap constants
  (`TOP_N_ORIGIN_BAR = 15`, `TOP_N_ORIGIN_HEATMAP = 10`,
  `TOP_N_ORIGIN_AREA = 5`, `TOP_N_BRAND = 10`, `ORIGIN_BY_YEAR_WINDOW = 20`),
  and 6 service functions: `stats_by_origin`, `stats_origin_by_year`,
  `stats_origin_by_county`, `stats_brand_by_origin`,
  `stats_avg_age_by_origin`, `stats_origin_bloc_breakdown`.
- `backend/app/modules/vehicles/schemas.py` — add Pydantic models:
  `OriginStatItem`, `StatsByOrigin`, `OriginByYearItem`, `StatsOriginByYear`,
  `OriginByCountyItem`, `OriginByCountyCounty`, `StatsOriginByCounty`,
  `BrandByOriginItem`, `StatsBrandByOrigin`, `AvgAgeByOriginItem`,
  `StatsAvgAgeByOrigin`, `BlocBreakdownItem`, `StatsOriginBlocBreakdown`.
- `backend/app/modules/vehicles/routes.py` — mount 6 new GET endpoints under
  the existing `/api/v1/vehicles` prefix (auth + optional `snapshot_date`
  param + 404 on empty + explicit-date returns 200 with zeros — pattern
  established by T01–T03 of `fleet-overview-dashboard`).
- `backend/tests/vehicles/test_stats_origins.py` (new) — 6 populated +
  6 empty-DB integration tests (one per endpoint).
- `backend/tests/vehicles/test_eu_member_iso3.py` (new) — unit test asserting
  the constant has exactly 26 entries, excludes LTU, and contains the 26
  expected codes (well-known stable set).
- `backend/tests/vehicles/fixtures/sample-origins.csv` (new) — ~20-row
  hand-crafted CSV spanning ≥17 distinct `KILMES_SALIS` codes, ≥1 LTU,
  ≥1 EU, ≥1 Non-EU, ≥1 NULL, ≥2 years of `PIRM_REG_DATA_LT`, ≥2 counties,
  ≥3 brands, mix of `vehicle_age_years` including ≥1 NULL.

### Create (frontend)

- `frontend/src/lib/importOrigins.ts` — fetch helpers + react-query option
  factories + TS interfaces for the 6 endpoints. Mirrors the existing
  `frontend/src/lib/dashboard.ts` pattern (`AuthUnauthorizedError` /
  `AuthNetworkError` / `DashboardEmptyError`), exports
  `importOriginsQueryKeyPrefix = ["vehicles", "stats", "import-origins"] as const`.
- `frontend/src/lib/importOrigins.test.ts` — vitest unit tests for fetch +
  error mapping per helper.
- `frontend/src/routes/_layout/import-origins.tsx` — dashboard route component.
- `frontend/src/routes/_layout/-import-origins.test.tsx` — empty-state /
  loading / error / header / Retry button vitest.
- `frontend/src/routes/_layout/-import-origins-flow.test.tsx` — integration
  flow vitest (all 7 fetches mocked happy-path; assert header + bloc donut +
  5 widgets present + `data-testid="charts-grid"`).
- `frontend/src/components/ImportOrigins/OriginBar.tsx` (Recharts BarChart,
  top-15 + Other).
- `frontend/src/components/ImportOrigins/OriginBar.test.tsx`.
- `frontend/src/components/ImportOrigins/OriginByYearArea.tsx` (Recharts
  stacked AreaChart, top-5 + Other × 21 years).
- `frontend/src/components/ImportOrigins/OriginByYearArea.test.tsx`.
- `frontend/src/components/ImportOrigins/OriginCountyMatrix.tsx` (Chakra
  `Grid`, 10 origins × ≤10 counties = ≤100 cells, `data-testid="origin-county-matrix"`).
- `frontend/src/components/ImportOrigins/OriginCountyMatrix.test.tsx`
  — assert exactly 10 rows × 10 cols when fixture supplies 10 counties.
- `frontend/src/components/ImportOrigins/BrandByOriginBar.tsx` (Recharts
  horizontal stacked BarChart, top-10 brands × top-5 origins + Other).
- `frontend/src/components/ImportOrigins/BrandByOriginBar.test.tsx`.
- `frontend/src/components/ImportOrigins/AvgAgeByOriginBar.tsx` (Recharts
  BarChart, top-10 origins by count, value = avg age).
- `frontend/src/components/ImportOrigins/AvgAgeByOriginBar.test.tsx`.
- `frontend/src/components/ImportOrigins/OriginBlocDonut.tsx` (Recharts
  PieChart innerRadius>0, fixed 4-slice order Domestic / EU / Non-EU /
  Unknown).
- `frontend/src/components/ImportOrigins/OriginBlocDonut.test.tsx`.

### Modify

- `frontend/src/components/Common/Sidebar.tsx` — add `Import Origins` entry
  linking to `/import-origins`. Existing entries unchanged.
- `frontend/src/components/Common/Sidebar.test.tsx` (if exists) — update
  asserted nav-item count + assert new entry text + target.
- `frontend/src/routeTree.gen.ts` — auto-regenerated by TanStack Router
  plugin (do not hand-edit; gets re-emitted on `npm run dev` /
  `npm run build`).
- `docs/specs/dashboard-import-origins/notes.md` — appended by qa-engineer
  with two-pass browser-probe findings (REQ-15).

## Data model

No new SQL tables, columns, indexes, or migrations. All 6 endpoints read
existing `vehicle_snapshots` columns (`KILMES_SALIS`, `MARKE` via
`marke_id`, `APSKRITIS` via `apskritis_id`, `PIRM_REG_DATA_LT`,
`vehicle_age_years`).

### Pydantic response shapes (snake_case across the boundary)

```py
# REQ-1
class OriginStatItem(BaseModel):
    kilmes_salis_code: str
    count: int
class StatsByOrigin(BaseModel):
    snapshot_date: date
    items: list[OriginStatItem]

# REQ-2
class OriginByYearItem(BaseModel):
    year: int
    counts: dict[str, int]  # keys: top-5 codes + "Other"
class StatsOriginByYear(BaseModel):
    snapshot_date: date
    top_origins: list[str]
    items: list[OriginByYearItem]

# REQ-3
class OriginByCountyCounty(BaseModel):
    apskritis_code: str
    apskritis_description_en: str | None
class OriginByCountyItem(BaseModel):
    apskritis_code: str
    kilmes_salis_code: str
    count: int
class StatsOriginByCounty(BaseModel):
    snapshot_date: date
    top_origins: list[str]
    counties: list[OriginByCountyCounty]
    items: list[OriginByCountyItem]

# REQ-4
class BrandByOriginItem(BaseModel):
    marke_code: str
    total: int
    counts: dict[str, int]  # keys: top-5 codes + "Other"
class StatsBrandByOrigin(BaseModel):
    snapshot_date: date
    top_origins: list[str]
    items: list[BrandByOriginItem]

# REQ-5
class AvgAgeByOriginItem(BaseModel):
    kilmes_salis_code: str
    count: int
    avg_age_years: float | None
class StatsAvgAgeByOrigin(BaseModel):
    snapshot_date: date
    items: list[AvgAgeByOriginItem]

# REQ-6
class BlocBreakdownItem(BaseModel):
    bloc: Literal["Domestic", "EU", "Non-EU", "Unknown"]
    count: int
class StatsOriginBlocBreakdown(BaseModel):
    snapshot_date: date
    items: list[BlocBreakdownItem]  # always 4 entries in fixed order
```

### Module constants (services.py)

```py
EU_MEMBER_ISO3: frozenset[str] = frozenset({
    "AUT", "BEL", "BGR", "HRV", "CYP", "CZE", "DNK", "EST", "FIN",
    "FRA", "DEU", "GRC", "HUN", "IRL", "ITA", "LVA", "LUX", "MLT",
    "NLD", "POL", "PRT", "ROU", "SVK", "SVN", "ESP", "SWE",
})  # 26 codes — LTU excluded (handled as Domestic).

TOP_N_ORIGIN_BAR = 15        # REQ-1
TOP_N_ORIGIN_HEATMAP = 10    # REQ-3
TOP_N_ORIGIN_AREA = 5        # REQ-2
TOP_N_BRAND = 10             # REQ-4
ORIGIN_BY_YEAR_WINDOW = 20   # REQ-2 — 21-year inclusive window
```

## API contract

| Method | Path | Query | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/by-origin` | `snapshot_date?` | `StatsByOrigin` | `current_active_user` |
| GET | `/api/v1/vehicles/stats/origin-by-year` | `snapshot_date?` | `StatsOriginByYear` | `current_active_user` |
| GET | `/api/v1/vehicles/stats/origin-by-county` | `snapshot_date?` | `StatsOriginByCounty` | `current_active_user` |
| GET | `/api/v1/vehicles/stats/brand-by-origin` | `snapshot_date?` | `StatsBrandByOrigin` | `current_active_user` |
| GET | `/api/v1/vehicles/stats/avg-age-by-origin` | `snapshot_date?` | `StatsAvgAgeByOrigin` | `current_active_user` |
| GET | `/api/v1/vehicles/stats/origin-bloc-breakdown` | `snapshot_date?` | `StatsOriginBlocBreakdown` | `current_active_user` |

Empty-DB-without-explicit-date returns
`404 {"detail": "no snapshots ingested yet"}` for all 6 (REQ-7). Explicit
`snapshot_date` always returns 200 (with empty / zero-count items if no rows
match). OpenAPI delta auto-regenerated; the frontend client is hand-rolled
under `frontend/src/lib/importOrigins.ts` (matching the existing
`lib/dashboard.ts` convention rather than `make generate-client`).

## Test strategy

- **Backend unit**: `test_eu_member_iso3.py` asserts the constant size,
  LTU exclusion, and exact content (the EU member-state list is a stable,
  well-known set; pinning it prevents accidental drift).
- **Backend integration**: `test_stats_origins.py` ingests
  `sample-origins.csv` via the existing testcontainer pattern
  (`Base.metadata.create_all`, NOT alembic) and asserts each endpoint's
  response shape, top-N split, "Other" rollup, fixed slice order (REQ-6),
  and per-cell counts. 6 empty-DB tests assert
  `404 {"detail": "no snapshots ingested yet"}`.
- **Frontend unit**: 6 component tests (one per widget) assert each renders
  the expected primitive (`.recharts-surface`, `.recharts-bar-rectangle`,
  `.recharts-pie-sector`, `.recharts-area-curve`, or 10×10 Chakra-Grid cells
  for the matrix).
- **Frontend integration**: `-import-origins-flow.test.tsx` mounts the
  route inside a `RouterProvider` with all 7 fetches mocked and asserts
  header byte-exact + bloc donut 4 slices + 5 chart containers visible
  + no spinner + no error.
- **Frontend state**: `-import-origins.test.tsx` covers empty / loading /
  error / Retry click → `invalidateQueries({queryKey: ["vehicles",
  "stats", "import-origins"]})` paths with byte-exact frozen UI strings.
- **E2E (qa-engineer per ADR-0020)**: two-pass browser-probe (populated +
  empty), findings appended to `notes.md`. Not a `/loop` gate.

## Risks & rollback

- **Risk**: `KILMES_SALIS` may lack an index → REQ-1/REQ-6 GROUP BY slow at
  2.4M rows.
  - **Mitigation**: spec REQ-3 of constraints permits raising it as a
    `data-ingestion-tp` follow-up rather than adding the index inside this
    spec. Implementer SHOULD `EXPLAIN ANALYZE` against the populated
    fixture during T11–T12 and surface the finding to `notes.md` if p95
    exceeds 1s.
- **Risk**: 21 × 6 stacked-area key-set drift (REQ-2) — if the implementer
  forgets to pad zero-count years, Recharts emits broken stacks.
  - **Mitigation**: integration test asserts the stable key set across
    every year bucket.
- **Risk**: bloc bucket assignment race against NULL vs. empty-string
  `KILMES_SALIS`.
  - **Mitigation**: SQL uses `WHERE kilmes_salis IS NULL OR kilmes_salis = ''`
    for the Unknown branch (CASE expression encoded in `services.py`).
- **Risk**: 10×10 heatmap cells from `<OriginCountyMatrix>` could grow
  beyond viewport at smaller widths.
  - **Mitigation**: reuse the existing `<AgeMileageMatrix>` Chakra `Grid`
    layout (`overflow-x: auto` wrapper) — already proven in
    `dashboard-age-mileage`.
- **Rollback**: `git revert` is safe — no migrations, no schema changes,
  no destructive ops. Sidebar revert is one-line.

## Dependencies

Upstream specs that must be done first (all already shipped):
- `docs/specs/data-ingestion-tp/spec.md` — provides
  `vehicle_snapshots` schema, `vehicle_age_years`,
  `services.resolve_snapshot_date`, `/snapshots/latest`.
- `docs/specs/fleet-overview-dashboard/spec.md` — provides the
  scaffolding template (snapshot-default, 404 empty-state, frozen UI
  string approach, `Sidebar.tsx`, `lib/dashboard.ts` patterns).
- `docs/specs/dashboard-age-mileage/spec.md` — provides the Chakra-Grid
  matrix component pattern reused for `<OriginCountyMatrix>`.

## Decisions recorded

No new ADR. Existing ADR-0001 (FastAPI), ADR-0003 (modular monolith),
ADR-0005 (uv), ADR-0006 (gate aggregation), ADR-0007 (auth), ADR-0014
(Argon2), ADR-0020 (browser-probe) all apply unchanged.

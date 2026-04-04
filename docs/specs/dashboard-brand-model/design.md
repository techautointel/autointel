# Design: Brand & Model Dashboard

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Eight new endpoints land inside the existing `app/modules/vehicles/` module
(2 lookup, 5 filter-aware aggregates, 1 cursor-paginated `/search`) without
introducing new modules or new auth surface. They reuse
`services.resolve_snapshot_date` (the empty-DB-404 contract from
`data-ingestion-tp` REQ-11), the lookup-table joins already established by
`stats.py` (`Apskritis`, `Degalai`, `ValdTipas`, `DaeStatusas`), and the
cursor `Page[T]` envelope from `app/core/pagination.py`. A single shared
**filter-clause builder** (`stats._apply_brand_model_filters`) decorates a
`select(VehicleSnapshot)` with WHERE clauses for the 7 filter dimensions —
each of the 6 filter-aware endpoints (5 aggregates + `/search`) calls this
helper after pinning `snapshot_date`, so SQL drift between endpoints is
impossible. A single shared **filter-input model** (`BrandModelFilters`,
Pydantic) parses + validates the 7 query params via FastAPI `Depends(...)`
and is the lone 422 boundary (year inversion / list-too-long / bad status /
prefix-too-long). Backward compatibility for the existing
`/stats/by-fuel` (shipped by `fleet-overview-dashboard`) is preserved by
making `applied_filters` an OPTIONAL field with default `{}` on the
existing `StatsByFuel` schema — no rename, no new path.

The frontend ships a new TanStack Router route at
`frontend/src/routes/_layout/brand-model.tsx` whose `validateSearch` declares
a typed search schema with all 7 filter dimensions plus pagination
(`cursor`, `page_size`, `sort`). All filter state lives in the URL — there
is no `useState` for filters. A new `lib/brand-model.ts` mirrors
`lib/dashboard.ts`'s hand-rolled-fetch + `queryOptions` pattern (eight new
factories — two lookup + five aggregate + one search), each accepting the
filter object and including it in the queryKey so react-query auto-invalidates
on URL change. A new `useBrandModelFilters()` hook reads + writes the
typed search params via `useNavigate({ search })`, exposes a
`resetFilters()` helper, and powers a sidebar-style filter panel.
Six widgets under `frontend/src/components/BrandModel/` consume the eight
queries: `BrandsChart` (Recharts horizontal bar), `ModelsChart`,
`YearChart`, `RegionChart`, `FuelChart` (Recharts vertical bars), and
`ResultsTable` (reuses the `<DataTable>` primitive). The sidebar gets one
new entry (`Brand & Model` → `/brand-model`) appended below `Fleet
Overview`. The `<DataTable>` primitive's existing cursor-pagination wiring
matches the `/search` contract — no new pagination abstraction.

A two-pass qa-engineer browser-probe (REQ-17, ADR-0020) closes the loop:
populated pass exercises filter selection + URL sync + chart/table
rendering; empty pass asserts the byte-exact empty-state copy + zero
fan-out queries.

## Architecture

```mermaid
flowchart LR
    URL[URL search params<br/>?brand=BMW&year_from=2015&...] -->|TanStack typed search| Hook[useBrandModelFilters]
    Hook -->|filters object| Keys[react-query<br/>queryKey: brand-model.*]
    Keys --> Q1[useQuery /stats/top-brands]
    Keys --> Q2[useQuery /stats/top-models]
    Keys --> Q3[useQuery /stats/by-year]
    Keys --> Q4[useQuery /stats/by-region]
    Keys --> Q5[useQuery /stats/by-fuel]
    Keys --> Q6[useQuery /search Page]
    Keys --> Q7[useQuery /brands prefix]
    Keys --> Q8[useQuery /models brand+prefix]
    Q1 & Q2 & Q3 & Q4 & Q5 & Q6 & Q7 & Q8 -->|HTTP GET| API[FastAPI vehicles.routes]
    API --> Filt[BrandModelFilters<br/>422 boundary]
    Filt --> Svc[stats.* helpers<br/>+ services.search_vehicles<br/>+ services.list_brands/models]
    Svc -->|_apply_brand_model_filters| SQL[(Postgres<br/>vehicle_snapshots<br/>+ lookup tables)]
    Svc --> API
    API --> Q1
    Q1 --> W1[BrandsChart bar]
    Q2 --> W2[ModelsChart bar]
    Q3 --> W3[YearChart 31-bucket bar]
    Q4 --> W4[RegionChart bar]
    Q5 --> W5[FuelChart bar]
    Q6 --> W6[ResultsTable<br/>DataTable primitive]
    Q7 --> AC1[Brand autocomplete]
    Q8 --> AC2[Model autocomplete<br/>disabled until brand]
    W1 & W2 & W3 & W4 & W5 & W6 & AC1 & AC2 --> Page[Brand & Model route]
```

## Filter-to-index coverage matrix

Lifted from spec § Constraints — restated here so implementers can verify
each new query plan picks an existing index. **No new compound indexes
ship in v1**; deferred until measurement justifies (spec decision 7 +
REQ Constraints § Performance).

| Filter dimension | Existing index that covers it | Source spec |
|---|---|---|
| `snapshot_date` (always present) | `(snapshot_date)` | data-ingestion-tp REQ-2 |
| `region` (`apskritis`) | `(snapshot_date, apskritis_id)` | data-ingestion-tp REQ-2 |
| `fuel` (`degalai`) | `(snapshot_date, degalai_id)` | data-ingestion-tp REQ-2 |
| `owner_type` (`vald_tipas`) | `(snapshot_date, vald_tipas_id)` | data-ingestion-tp REQ-2 |
| `year_from` / `year_to` (`gamybos_metai`) | `(gamybos_metai)` | data-ingestion-tp REQ-2 |
| `brand` (`marke` text) | None — sequential filter post snapshot prefilter | (decision 7) |
| `model` (`komercinis_pav` text) | None — same as brand; UX always pairs with brand | (decision 7) |
| `status` (`dae_statusas`) | None — only 2 distinct values; planner picks cheapest path | (decision 7) |

Target: p95 ≤500 ms for any single-filter query, ≤1 s for any 7-filter
combination at 2.4M rows. If real-world measurement contradicts the
assumption, follow up with a separate spec adding compound indexes
(likely `(snapshot_date, marke)` and `(snapshot_date, marke,
komercinis_pav)`).

## File plan

Files this feature will create or modify. Grouped by module.

### Create

#### Backend
- `backend/app/modules/vehicles/filters.py` — `BrandModelFilters` Pydantic
  model (the 422 boundary) + `_apply_brand_model_filters(stmt, filters)`
  helper that decorates a `select(VehicleSnapshot)` with the 7 WHERE
  clauses (text equality on `marke`/`komercinis_pav`, `gamybos_metai`
  range, lookup-FK joins on apskritis / degalai / vald_tipas /
  dae_statusas). One file so the filter contract is in one place; both
  `stats.py` and `services.py` import from here.
- `backend/tests/vehicles/test_brand_model_filters.py` — unit tests for
  `BrandModelFilters` validators (year inversion, list >200, bad status,
  prefix length, limit caps).
- `backend/tests/vehicles/test_brands_models.py` — integration tests for
  `GET /vehicles/brands` (REQ-1) + `GET /vehicles/models` (REQ-2) —
  populated, empty-DB-404, prefix filter, brand-required, sort order.
- `backend/tests/vehicles/test_brand_model_stats.py` — integration tests
  for the 5 filter-aware aggregates (REQ-3..REQ-7) — populated, empty-DB-404,
  filter-AND combinations, Top-N + Other bucket, fixed 31-bucket year
  layout, `/by-fuel` no-filter regression, `applied_filters` echo.
- `backend/tests/vehicles/test_brand_model_search.py` — integration tests
  for `GET /vehicles/search` (REQ-8) — populated, filter narrowing, sort
  whitelist, cursor round-trip, page-size cap, empty-DB-404.
- `backend/tests/vehicles/fixtures/sample-brand-model.csv` — ~15-row
  fixture covering ≥3 brands × ≥2 models each, ≥3 counties, ≥3 fuels,
  both owner types, both statuses, ≥2 distinct years inside the 30-year
  window plus ≥1 row >30 yrs old (per REQ-18 acceptance). Reuse
  `sample-stats.csv` only if its coverage matches; otherwise add this new
  fixture (the spec leans toward a new one).

#### Frontend
- `frontend/src/lib/brand-model.ts` — eight `*QueryOptions(filters)`
  factories + TS interfaces matching the 8 backend response shapes verbatim
  (snake_case preserved across the boundary, same convention as
  `lib/dashboard.ts`); `BrandModelFilters` TS type that the route's
  search-schema validator emits and that every queryKey carries; shared
  `dashboardEmptyError` re-import for empty-DB sentinel.
- `frontend/src/lib/brand-model.test.ts` — vitest unit tests for each
  query factory (200 → typed payload, 401 → `AuthUnauthorizedError`,
  404 → `DashboardEmptyError`, network error → `AuthNetworkError`,
  multi-value param serialisation: `?brand=BMW&brand=AUDI`).
- `frontend/src/hooks/useBrandModelFilters.ts` — typed accessor over
  TanStack Router's search params; exposes `{filters, setFilter,
  resetFilters}` and writes via `useNavigate({ search })`. Pagination
  fields (`cursor`, `page_size`, `sort`) are read alongside but reset
  separately by `resetFilters()`.
- `frontend/src/hooks/useBrandModelFilters.test.tsx` — vitest unit tests
  asserting URL writes round-trip through TanStack Router's search schema.
- `frontend/src/components/BrandModel/FilterPanel.tsx` — sidebar-style
  filter form (8 inputs: brand multi-select autocomplete, model
  multi-select autocomplete (disabled until brand), year_from / year_to
  numeric, region multi-select, fuel multi-select, owner_type multi-select,
  status select). Renders `Reset filters` button.
- `frontend/src/components/BrandModel/FilterPanel.test.tsx` — vitest unit
  tests for filter-input → URL writes, model-disabled-until-brand,
  reset-clears-filters.
- `frontend/src/components/BrandModel/BrandsChart.tsx` — Recharts
  horizontal `<BarChart>` for top-20 brands + `Other` (REQ-3 / REQ-12).
- `frontend/src/components/BrandModel/ModelsChart.tsx` — Recharts vertical
  `<BarChart>` for top-15 (brand, model) pairs + `Other` (REQ-4).
- `frontend/src/components/BrandModel/YearChart.tsx` — Recharts vertical
  `<BarChart>` for the fixed 31-bucket year layout (REQ-5).
- `frontend/src/components/BrandModel/RegionChart.tsx` — Recharts vertical
  `<BarChart>` per-`apskritis` (REQ-6).
- `frontend/src/components/BrandModel/FuelChart.tsx` — Recharts vertical
  `<BarChart>` per-`degalai`, filter-aware (REQ-7). Visually distinct from
  Fleet Overview's no-filter `FuelChart` because it consumes the new
  `applied_filters`-bearing payload; shipped under `BrandModel/` to keep
  the file plan flat.
- `frontend/src/components/BrandModel/ResultsTable.tsx` — wraps the
  existing `<DataTable>` primitive; the 7 columns map 1:1 to
  `VehicleSearchRow` (REQ-8); cursor-pagination state read from the route
  search schema. Renders empty-result copy when `total === 0` (REQ-16).
- `frontend/src/components/BrandModel/{BrandsChart,ModelsChart,YearChart,RegionChart,FuelChart,ResultsTable}.test.tsx`
  — one vitest file per widget asserting the correct Recharts primitive
  (or `<DataTable>`) renders with the expected number of bars/rows.
- `frontend/src/routes/_layout/brand-model.tsx` — TanStack Router route
  with typed search schema; mounts the FilterPanel + 6-widget grid; gates
  on `/snapshots/latest` (404 → empty state, no fan-out per REQ-11);
  renders header `Brand & Model — data as of {snapshot_date}`.
- `frontend/src/routes/_layout/-brand-model.test.tsx` — `-` prefix
  mandatory inside `routes/_layout/` per TanStack Router file-based
  discovery convention. vitest unit tests for loading / error / empty /
  populated / empty-result states + frozen-string byte-exact assertions.
- `frontend/src/routes/_layout/-brand-model-flow.test.tsx` — integration
  test covering URL→fan-out→render → filter update → URL re-write →
  re-fetch (REQ-19).

#### Spec workspace
- `docs/specs/dashboard-brand-model/notes.md` — implementer / reviewer /
  qa-engineer working notes (browser-probe findings appended here per
  REQ-17).

### Modify

#### Backend
- `backend/app/modules/vehicles/routes.py` — add 8 new route handlers
  (`/brands`, `/models`, `/stats/top-brands`, `/stats/top-models`,
  `/stats/by-year`, `/stats/by-region`, **extend** existing
  `/stats/by-fuel`, `/search`). Each route delegates the filter parse
  to `Depends(BrandModelFilters)`, resolves the snapshot via
  `services.resolve_snapshot_date`, and dispatches to a `stats.*` /
  `services.*` helper.
- `backend/app/modules/vehicles/stats.py` — add `stats_top_brands`,
  `stats_top_models`, `stats_by_year`, `stats_by_region`,
  **extend** `stats_by_fuel` to accept an optional `filters: BrandModelFilters`
  parameter (default `None` preserves existing fleet-overview behaviour).
- `backend/app/modules/vehicles/services.py` — add `list_brands`,
  `list_models`, `search_vehicles` query helpers. Each is a single
  `select(...)` against `vehicle_snapshots` joined to its lookup table
  (one round-trip).
- `backend/app/modules/vehicles/schemas.py` — add response models:
  `BrandLookupRow`, `BrandLookupResponse`, `ModelLookupRow`,
  `ModelLookupResponse`, `TopBrandItem`, `StatsTopBrands`,
  `TopModelItem`, `StatsTopModels`, `YearBucketItem`, `StatsByYear`,
  `RegionStatItem` (or reuse `CountyStatItem`'s shape with a
  filter-aware envelope), `StatsByRegion`, `VehicleSearchRow`. **Extend**
  `StatsByFuel` with optional `applied_filters: dict[str, Any] = {}` —
  default empty dict preserves byte-equivalence for the no-filter path
  (Fleet Overview tests continue to pass; REQ-7 acceptance).

#### Frontend
- `frontend/src/components/Common/Sidebar.tsx` — append a new
  `{ label: "Brand & Model", icon: <existing icon>, to: "/brand-model" }`
  entry below the existing `"Fleet Overview"` entry; existing entries are
  unchanged. The current `Sidebar.tsx` already declares an unused
  `Brands & Models` entry pointing at `/brands` — implementer MUST audit
  whether to repurpose that entry (relink + rename) or add a new one.
  Default plan: **rename + relink the existing `Brands & Models` entry to
  `Brand & Model` → `/brand-model`** (one-line label + path change). T11
  Description spells this out.
- `frontend/src/components/Common/Sidebar.test.tsx` — update assertion if
  it asserts the old `Brands & Models` label / `/brands` path.
- `frontend/src/routeTree.gen.ts` — auto-generated by TanStack Router
  CLI when the new route file is added. Implementer runs `npm run build`
  (or the dev server) to regenerate; **never hand-edit**.

### Out of scope (do NOT touch)

- `backend/app/modules/vehicles/models.py` — schema is frozen at revision
  `a278cfc66b69`. No new columns, no new tables.
- `backend/alembic/` — no migration in this spec (REQ Constraints §
  no new compound indexes).
- `pyproject.toml` / `package.json` — no dep adds (Recharts + Chakra
  already shipped).
- `backend/app/core/` — no cross-cutting changes.
- Existing Fleet Overview routes (`/stats/total`, `/stats/by-category`,
  `/stats/by-owner-type`, `/stats/by-county`, `/stats/by-age`) — unchanged.
- `routes/_layout/index.tsx` (Fleet Overview) — unchanged.
- `lib/dashboard.ts` — unchanged (the new `lib/brand-model.ts` re-imports
  the shared error classes).

## Data model

No new database tables, columns, or migrations. The 8 endpoints read
existing tables only.

### Backend response shapes (Pydantic; all ship with `model_config = ConfigDict(from_attributes=True)`)

```python
# Filter input — single Pydantic model used by all 6 filter-aware endpoints
# via FastAPI Depends(...). The lone 422 boundary.
class BrandModelFilters(BaseModel):
    snapshot_date: date | None = None
    brand: list[str] = Field(default_factory=list, max_length=200)
    model: list[str] = Field(default_factory=list, max_length=200)
    year_from: int | None = None
    year_to: int | None = None
    region: list[str] = Field(default_factory=list, max_length=200)
    fuel: list[str] = Field(default_factory=list, max_length=200)
    owner_type: list[str] = Field(default_factory=list, max_length=200)
    status: Literal["T", "N"] | None = None

    @model_validator(mode="after")
    def _year_range(self) -> "BrandModelFilters":
        if self.year_from is not None and self.year_to is not None and self.year_from > self.year_to:
            raise ValueError("year_from must be <= year_to")
        return self

# Lookup endpoints (REQ-1 / REQ-2)
class BrandLookupRow(BaseModel):
    brand: str
    count: int

class BrandLookupResponse(BaseModel):
    snapshot_date: date
    items: list[BrandLookupRow]

class ModelLookupRow(BaseModel):
    brand: str
    model: str
    count: int

class ModelLookupResponse(BaseModel):
    snapshot_date: date
    items: list[ModelLookupRow]

# Filter-aware aggregates (REQ-3..REQ-7) — all carry applied_filters echo
class TopBrandItem(BaseModel):
    brand: str       # "Other" sentinel for the rolled-up bucket
    count: int

class StatsTopBrands(BaseModel):
    snapshot_date: date
    items: list[TopBrandItem]                  # ≤21 entries (top-20 + Other)
    applied_filters: dict[str, Any] = Field(default_factory=dict)

class TopModelItem(BaseModel):
    brand: str
    model: str
    count: int

class StatsTopModels(BaseModel):
    snapshot_date: date
    items: list[TopModelItem]                  # ≤16 entries (top-15 + Other)
    applied_filters: dict[str, Any] = Field(default_factory=dict)

class YearBucketItem(BaseModel):
    year_bucket: str    # "2024" | ... | ">30 yrs"
    count: int

class StatsByYear(BaseModel):
    snapshot_date: date
    items: list[YearBucketItem]                # ALWAYS exactly 31 entries
    applied_filters: dict[str, Any] = Field(default_factory=dict)

class RegionStatItem(BaseModel):
    apskritis_code: str
    apskritis_description_en: str | None
    count: int

class StatsByRegion(BaseModel):
    snapshot_date: date
    items: list[RegionStatItem]
    applied_filters: dict[str, Any] = Field(default_factory=dict)

# StatsByFuel — EXISTING schema, gain optional applied_filters field
# (default {} preserves Fleet Overview byte-equivalence)
class StatsByFuel(BaseModel):  # ← MODIFIED, not new
    snapshot_date: date
    items: list[FuelStatItem]
    applied_filters: dict[str, Any] = Field(default_factory=dict)   # NEW

# Search (REQ-8) — uses existing Page[T] envelope from app/core/pagination
class VehicleSearchRow(BaseModel):
    snapshot_date: date
    marke: str
    komercinis_pav: str | None
    gamybos_metai: int | None
    degalai_code: str | None
    apskritis_code: str | None
    rida: int | None
    dae_statusas_code: str | None
```

### Frontend types (`lib/brand-model.ts` mirrors backend)

TypeScript interfaces transpiled from Pydantic shapes verbatim
(snake_case preserved). `BrandModelFilters` TS type doubles as the
TanStack Router search-schema output. Each `*QueryOptions(filters)`
factory pins `staleTime: 30_000`, disables retry-on-401 (matches
`lib/dashboard.ts`), and serializes multi-value lists as repeated query
keys (`?brand=BMW&brand=AUDI`) via `URLSearchParams.append`.

## API contract

All routes mounted at `/api/v1/vehicles/*`. All require `current_active_user`.

| Method | Path | Request | Response (200) | 404 body | Auth |
|---|---|---|---|---|---|
| GET | `/api/v1/vehicles/brands` | `?prefix=<str>&limit=<int>&snapshot_date=YYYY-MM-DD` (all optional) | `BrandLookupResponse` | `{"detail": "no snapshots ingested yet"}` | session cookie |
| GET | `/api/v1/vehicles/models` | `?brand=<str>&prefix=<str>&limit=<int>&snapshot_date=...` (`brand` REQUIRED, repeatable) | `ModelLookupResponse` | same | same |
| GET | `/api/v1/vehicles/stats/top-brands` | standard filter query string | `StatsTopBrands` | same | same |
| GET | `/api/v1/vehicles/stats/top-models` | standard filter query string | `StatsTopModels` | same | same |
| GET | `/api/v1/vehicles/stats/by-year` | standard filter query string | `StatsByYear` | same | same |
| GET | `/api/v1/vehicles/stats/by-region` | standard filter query string | `StatsByRegion` | same | same |
| GET | `/api/v1/vehicles/stats/by-fuel` | standard filter query string (EXTENDS existing) | `StatsByFuel` (now with optional `applied_filters`) | same | same |
| GET | `/api/v1/vehicles/search` | standard filter + `?cursor&page_size&sort` | `Page[VehicleSearchRow]` | same | same |

Standard filter query string (REQ-3..REQ-8): `brand` (multi),
`model` (multi), `year_from`, `year_to`, `region` (multi), `fuel` (multi),
`owner_type` (multi), `status` (T|N), `snapshot_date`. AND-combined.
422 from `BrandModelFilters` on year inversion, list >200, bad status,
prefix >40 chars, `/brands` `limit` >500, `/models` `limit` >1000.

OpenAPI delta is auto-generated; the frontend uses `lib/brand-model.ts`
(hand-rolled fetch) NOT the generated client — same carve-out precedent
as `lib/dashboard.ts`. `make generate-client` MAY still be run to keep
`client/` in sync but the dashboard does NOT import from it.

## Test strategy

### Backend (`make check-backend`)

- **Unit** (`backend/tests/vehicles/test_brand_model_filters.py`):
  - 5 explicit 422 cases per REQ-9: year inversion, list >200,
    `status="X"`, `prefix` >40 chars, `limit` >500 / >1000.
  - Happy-path validator pass for the 7-dimension typical filter object.
- **Integration: lookups** (`test_brands_models.py`):
  - `/brands` populated → ≥1 brand from fixture appears with correct count.
  - `/brands?prefix=B` → only brands starting with `B`.
  - `/brands` empty-DB → 404 byte-exact body.
  - `/models?brand=<X>` → only models for brand X.
  - `/models` without `brand` → 422.
  - `/models` empty-DB → 404 byte-exact.
- **Integration: filter-aware aggregates** (`test_brand_model_stats.py`):
  - One populated test per endpoint (REQ-3..REQ-7) asserting filter
    combinations narrow the response.
  - One empty-DB-404 test per endpoint.
  - REQ-3 `Other` bucket: assert presence when >20 brands, omission
    when ≤20.
  - REQ-5 fixed-31-bucket order assert by byte-exact list comparison.
  - REQ-7 backward-compat regression: `/stats/by-fuel` with NO filters
    returns a body byte-equivalent (modulo `applied_filters: {}` key) to
    the Fleet Overview fixture's expected payload.
- **Integration: search** (`test_brand_model_search.py`):
  - Without filters → all fixture rows returned within page bounds.
  - With `brand=<X>` → only `MARKE = X` rows.
  - `sort=gamybos_metai` → ascending year order.
  - Cursor next-page round-trip.
  - `page_size=200` → 422 (cap is 50 per spec REQ-8).
  - `total: 0` happy path with filter that excludes everything.
  - Empty-DB → 404 byte-exact.

### Frontend (`make check-frontend`)

- **Per-widget unit tests** (`components/BrandModel/*.test.tsx`) — each
  mounts the widget with hand-crafted data; asserts the correct Recharts
  primitive (or `<DataTable>`) rendered with the expected count of bars
  / rows. Recharts class-name selectors mirror Fleet Overview's pattern.
- **`useBrandModelFilters.test.tsx`** — round-trips a filter through the
  TanStack Router search schema; asserts URL ↔ filter object symmetry.
- **`FilterPanel.test.tsx`** — multi-select brand → URL update + 6 widget
  refetches; model autocomplete disabled until brand selected; reset
  button clears all filter params.
- **Route unit tests** (`routes/_layout/-brand-model.test.tsx`):
  - Loading state — `Loading brand & model data` aria-label byte-exact.
  - Empty state — `/snapshots/latest` 404; assert byte-exact empty copy
    + zero `/stats/*` / `/search` / `/brands` / `/models` fetches.
  - Empty result — `/search` `total: 0`; assert byte-exact
    `No vehicles match the selected filters.` copy.
  - Header byte-exact: `Brand & Model — data as of 2026-01-01`.
  - Error state — one widget query 500; assert byte-exact
    `Failed to load brand & model data.` + Retry invokes
    `queryClient.invalidateQueries`.
- **Integration test** (`-brand-model-flow.test.tsx`) — mount route,
  mock all 9 fetches happy-path (`/snapshots/latest` + 8 widget
  endpoints), assert header + 6 widgets render; simulate brand
  multi-select → assert URL updates + 6 widget queries re-fire.

### E2E (qa-engineer browser-probe per ADR-0020 / REQ-17)

NOT a `/loop` gate. Two passes:

1. **Populated** — ingest `tests/fixtures/sample-50.csv` via
   `cd backend && uv run python -m app.modules.vehicles.cli ingest --csv
   tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`; navigate to
   `/brand-model`; select ≥1 brand via autocomplete; verify URL updates;
   verify all 6 widget requests return 200; click `Reset filters`;
   verify URL clears.
2. **Empty** — truncate `vehicle_snapshots` + `import_log` (or fresh
   testcontainer); navigate to `/brand-model`; assert byte-exact
   empty-state copy; assert NO `/stats/*` / `/search` / `/brands` /
   `/models` requests.

Findings (screenshots + network + console) appended to
`docs/specs/dashboard-brand-model/notes.md`.

## Risks & rollback

- **Risk: filter-clause builder drift between aggregates + `/search`**.
  6 endpoints share the same WHERE-clause shape; if one diverges, the
  results table can disagree with the chart bars. **Mitigation**:
  single source of truth — `_apply_brand_model_filters(stmt, filters)`
  in `filters.py` is the ONLY place that constructs filter SQL.
  `test_brand_model_filters.py` covers it directly; integration tests
  verify each endpoint's payload aligns.
- **Risk: `/stats/by-fuel` backward-compat regression for Fleet
  Overview**. The existing endpoint ships under
  `fleet-overview-dashboard` REQ-3 and is exercised by its tests +
  qa-probe. **Mitigation**: spec REQ-7 makes `applied_filters` an
  OPTIONAL field with default `{}`, so existing tests asserting exact
  shape continue to pass (the front-end ignores unknown keys via
  react-query's default JSON handling). T03 Description spells out the
  no-filter regression test explicitly.
- **Risk: text-column filter perf at 2.4M rows**. `brand` / `model` /
  `status` have NO targeted index. **Mitigation**: spec decision 7
  predicts the `(snapshot_date)` index drives the plan; the
  prefiltered row set is small enough that Postgres filters the
  remainder in memory. Integration tests log query duration; if any
  query >500 ms locally, surface in `notes.md` rather than silently
  adding indexes (spec forbids new compound indexes in v1).
- **Risk: TanStack Router typed-search schema regressions**. Adding a
  typed search schema regenerates `routeTree.gen.ts`; if implementer
  hand-edits this file, the next codegen run will overwrite. **Mitigation**:
  T11 Description bans hand-editing; CI gate (`make check-frontend`'s
  knip + tsc) catches schema drift.
- **Risk: 14+ frozen UI strings drift**. **Mitigation**: hoist all 9
  byte-frozen strings (header pattern, empty state, empty result,
  loading aria, error, `Other`, `Other (N values combined)` tooltip,
  filter labels, reset button, row-count badge) into module-level
  `const`s in `routes/_layout/brand-model.tsx` referenced by tests;
  vitest assertions use `getByText` with the exact literal.
- **Risk: model autocomplete disabled-until-brand UX trap**. **Mitigation**:
  REQ-14 explicit; FilterPanel.test.tsx asserts the disabled state +
  no `/models` request fires while disabled.
- **Risk: cursor-pagination + URL-sync interplay**. Pagination state lives
  in URL alongside filter state; changing a filter MUST reset cursor /
  page_size to defaults (otherwise the table page index becomes
  meaningless). **Mitigation**: `useBrandModelFilters` hook resets
  `cursor` / `page_size` / `sort` whenever a non-pagination filter
  field changes; FilterPanel.test.tsx asserts.
- **Rollback**: `git revert <commit>` is safe end-to-end. No alembic
  down-migration needed. The 8 new endpoints can be left orphaned (no
  route consumer in production) or revert-deleted with the route file.
  The one-line `applied_filters` extension on `StatsByFuel` is also
  revert-safe (existing tests do not assert it).

## Dependencies

Upstream specs that must be done first:

- `docs/specs/data-ingestion-tp/spec.md` — schema + indexes +
  `services.resolve_snapshot_date` + cursor `Page[T]` envelope (shipped).
- `docs/specs/auth-1-frontend-login/spec.md` — `current_active_user`
  guard + 401 client wiring (shipped).
- `docs/specs/settings-foundation/spec.md` — `lib/*.ts` hand-rolled-fetch
  pattern (shipped).
- `docs/specs/table-foundation/spec.md` — `<DataTable>` cursor
  pagination (shipped).
- `docs/specs/fleet-overview-dashboard/spec.md` — empty-DB-404 contract,
  frozen-strings convention, two-pass browser-probe pattern, existing
  `/stats/by-fuel` endpoint extended in REQ-7 (shipped).

## Decisions recorded

No new ADRs. The spec reuses existing decisions only:
- ADR-0001 (FastAPI), 0003 (modular monolith), 0005 (uv), 0006 (gate
  aggregation), 0007 (auth), 0011 (observability), 0012 (TanStack
  Router), 0014 (Argon2), 0020 (browser-probe).

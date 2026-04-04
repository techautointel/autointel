# Tasks: Brand & Model Dashboard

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
  `make check-frontend`. T15 (integration flow test) requires both.
- **TDD**: every implementer task starts by writing a failing test, then
  the minimum code to make it green. Tests live next to the boundary
  files listed in each task.
- **Frozen UI strings** (assert byte-exact, NO regex): see spec
  § Background § Frozen UI strings — 9 strings total. T11 hoists them
  into module-level `const`s.

---

## T01 — Backend: filter input model + shared filter-clause builder + fixture

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/filters.py` (new)
  - `backend/tests/vehicles/test_brand_model_filters.py` (new)
  - `backend/tests/vehicles/fixtures/sample-brand-model.csv` (new — ~15
    rows covering ≥3 brands × ≥2 models each, ≥3 counties, ≥3 fuels,
    both owner types, both statuses, ≥2 distinct years inside the
    30-year window plus ≥1 row >30 yrs old, per REQ-18 acceptance)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brand_model_filters.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Hand-craft `sample-brand-model.csv` first (preserves the publisher's
    69-column header from `src/data/Atviri_TP_parko_duomenys.csv`; rows
    chosen for downstream filter coverage).
  - Write failing tests for `BrandModelFilters` (REQ-1 happy-path +
    REQ-9 422 matrix):
    - Happy-path: a 7-dimension typical filter object validates +
      round-trips.
    - `year_from > year_to` → `ValueError` (FastAPI maps to 422).
    - Any list (`brand` / `model` / `region` / `fuel` / `owner_type`)
      with >200 entries → 422.
    - `status="X"` → 422 (Literal["T", "N"] enforces).
    - Lookup-prefix length validators are exercised here in unit form
      (the model itself doesn't own `prefix` / `limit` — those are
      lookup-endpoint local query params, validated in T02 instead).
  - Implement `BrandModelFilters` Pydantic v2 model in `filters.py`
    matching the design § Data model shape exactly.
  - Implement `_apply_brand_model_filters(stmt, filters)` helper that
    decorates a `select(VehicleSnapshot)` with the 7 WHERE clauses
    (text equality on `marke`/`komercinis_pav`, `gamybos_metai` range,
    lookup-FK joins on `apskritis` / `degalai` / `vald_tipas` /
    `dae_statusas`). Helper is a pure stmt-transformation, NO
    DB/network at import time.
  - Establishes the filter contract that T02–T08 reuse.

## T02 — Backend: `/brands` + `/models` lookup endpoints (REQ-1, REQ-2)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (extend — new
    `list_brands` / `list_models` query helpers)
  - `backend/app/modules/vehicles/schemas.py` (extend — new
    `BrandLookupRow` / `BrandLookupResponse` / `ModelLookupRow` /
    `ModelLookupResponse`)
  - `backend/app/modules/vehicles/routes.py` (extend — mount 2 routes)
  - `backend/tests/vehicles/test_brands_models.py` (new)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brands_models.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests:
    - `/brands` populated → at least one brand from `sample-brand-model.csv`
      appears with the correct count; sorted by `brand` ASC
      (case-insensitive).
    - `/brands?prefix=B` → only brands starting with `B` (case-insensitive
      `ILIKE 'B%'`).
    - `/brands` `prefix` >40 chars → 422.
    - `/brands` `limit` >500 → 422.
    - `/brands` empty-DB → 404 with byte-exact body
      `{"detail": "no snapshots ingested yet"}`.
    - `/models?brand=BMW` → only models for brand `BMW` in the fixture.
    - `/models` without `brand` → 422.
    - `/models?brand=BMW&brand=AUDI` → models for both brands; sorted
      by `(brand ASC, model ASC)`.
    - `/models` `limit` >1000 → 422.
    - `/models` empty-DB → 404 byte-exact.
    - Auth: unauthenticated → 401 (mirrors `/snapshots/latest`).
  - Implement `list_brands(session, snapshot_date, prefix, limit)` and
    `list_models(session, snapshot_date, brands, prefix, limit)` in
    `services.py` — each is ONE `select(...).group_by(...)` returning
    `(value, count)` tuples.
  - Add the four schemas to `schemas.py`.
  - Mount `GET /vehicles/brands` and `GET /vehicles/models` in `routes.py`.
    Reuse the empty-DB-404 pattern from existing `/stats/total`. The
    `prefix` / `limit` validators live as `Query(...)` constraints on
    the route handler signature (`Query(..., max_length=40)`,
    `Query(..., le=500)` etc.).
  - Lookup endpoints do NOT consume `BrandModelFilters` — they accept
    only `prefix`, `limit`, `snapshot_date`, plus (for `/models`) the
    repeatable `brand` query param.

## T03 — Backend: `/stats/by-fuel` extension + `applied_filters` field (REQ-7 + backward-compat)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/schemas.py` (extend `StatsByFuel`)
  - `backend/app/modules/vehicles/stats.py` (extend `stats_by_fuel`)
  - `backend/app/modules/vehicles/routes.py` (extend the existing
    `/stats/by-fuel` route handler signature)
  - `backend/tests/vehicles/test_brand_model_stats.py` (new)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brand_model_stats.py -v`
  AND `cd backend && uv run pytest backend/tests/vehicles/test_stats.py -v`
  (Fleet Overview regression) BOTH green AND `make check-backend` green.
- **Description**:
  - Sequenced FIRST among the filter-aware aggregates so the
    backward-compat regression is locked down before the new endpoints
    pile on. Establishes the filter-aware route shape that T04–T07
    follow.
  - Write failing tests:
    - **Backward-compat regression** (REQ-7): `/stats/by-fuel` with NO
      filters returns a body byte-equivalent to the Fleet Overview
      fixture's expected payload, modulo the new `applied_filters: {}`
      key. Exact-shape assertion against `sample-stats.csv`-style
      payload.
    - **Filter-aware**: `/stats/by-fuel?fuel=Dyzelinas` reduces the
      response to a single-item list with `degalai_code == "Dyzelinas"`.
    - **`applied_filters` echo**: filtered call returns
      `applied_filters: {"fuel": ["Dyzelinas"], ...}` with the resolved
      `snapshot_date`.
    - **422 cases** (one per from REQ-9 matrix at the route level):
      year inversion, list >200, bad status — 422 BEFORE SQL runs.
    - Empty-DB → 404 byte-exact.
  - Extend `StatsByFuel` Pydantic schema with
    `applied_filters: dict[str, Any] = Field(default_factory=dict)`.
  - Extend `stats_by_fuel(session, snapshot_date, filters=None)` to
    accept an optional `filters: BrandModelFilters` param; when `None`
    (Fleet Overview path), behaviour is unchanged.
  - Extend the route handler to take `Depends(BrandModelFilters)` and
    pass the filter object through; build `applied_filters` echo from
    `filters.model_dump(exclude_none=True)` plus the resolved
    `snapshot_date`.
  - Verify `make check-backend` runs green — Fleet Overview's existing
    test_stats.py MUST still pass.

## T04 — Backend: `/stats/top-brands` + `/stats/top-models` (REQ-3, REQ-4)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/schemas.py` (extend — `TopBrandItem`
    / `StatsTopBrands` / `TopModelItem` / `StatsTopModels`)
  - `backend/app/modules/vehicles/stats.py` (extend — `stats_top_brands`
    / `stats_top_models`)
  - `backend/app/modules/vehicles/routes.py` (extend — mount 2 routes)
  - `backend/tests/vehicles/test_brand_model_stats.py` (extend)
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brand_model_stats.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests:
    - `/stats/top-brands` populated (no filters) → fixture brands sorted
      by count desc; assert ≤21 items; assert order.
    - `Other` bucket OMITTED when ≤20 distinct brands match (the
      fixture intentionally has <20 brands, so `Other` MUST be absent
      in the no-filter case).
    - `Other` bucket PRESENT when >20 brands match — synthesise via a
      hand-crafted larger fixture inline OR by ingesting 21 distinct
      brands into the test DB; assert the 21st row is
      `{"brand": "Other", "count": <sum>}`.
    - `applied_filters` echo present and filter-aware.
    - `/stats/top-models` populated (no filters) → top-15 (brand, model)
      pairs sorted desc.
    - With `brand=BMW` filter, `/stats/top-models` items are constrained
      to BMW.
    - Empty-DB → 404 byte-exact for both endpoints.
  - Implement `stats_top_brands(session, snapshot_date, filters)` in
    `stats.py`: single SELECT with `GROUP BY marke ORDER BY count DESC
    LIMIT 21`; if ≥21 rows, the last row's count is replaced by the
    SUM of all rows beyond rank 20 (one extra round-trip OR a window
    function — implementer's choice; document the chosen approach in
    notes.md).
  - Implement `stats_top_models(session, snapshot_date, filters)`:
    same shape but `GROUP BY marke, komercinis_pav LIMIT 16` and the
    `Other` row uses both `marke="Other"` and `komercinis_pav="Other"`.
  - Mount the 2 routes in `routes.py` reusing the
    `Depends(BrandModelFilters)` + empty-DB-404 pattern from T03.

## T05 — Backend: `/stats/by-year` (REQ-5, fixed 31-bucket)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/schemas.py` (extend — `YearBucketItem`
    / `StatsByYear`)
  - `backend/app/modules/vehicles/stats.py` (extend — `stats_by_year`)
  - `backend/app/modules/vehicles/routes.py` (extend — mount 1 route)
  - `backend/tests/vehicles/test_brand_model_stats.py` (extend)
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brand_model_stats.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests:
    - Populated → response items list is ALWAYS exactly 31 entries in
      the fixed order: 30 individual years from
      `[snapshot_year-29 .. snapshot_year]` (most-recent first) plus
      a final `">30 yrs"` bucket. Byte-exact list comparison on
      `[item["year_bucket"] for item in body["items"]]`.
    - Buckets with `count == 0` ARE INCLUDED.
    - NULL `gamybos_metai` rows AND rows with year < `snapshot_year-29`
      both go to the `">30 yrs"` bucket; assert via the >30-yr-old
      fixture row.
    - Adding `brand=<X>` filter narrows counts but preserves the 31
      buckets.
    - Empty-DB → 404 byte-exact.
  - Implement `stats_by_year(session, snapshot_date, filters)`: SQL
    `CASE` on `gamybos_metai` to project the 31 bucket labels, then
    `GROUP BY year_bucket`. Pad zero-count buckets in the helper
    (mirrors the Fleet Overview `stats_by_age` 7-bucket padding pattern).
  - Mount the route in `routes.py` reusing the standard pattern.

## T06 — Backend: `/stats/by-region` (REQ-6, filter-aware)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/schemas.py` (extend — `RegionStatItem`
    / `StatsByRegion`)
  - `backend/app/modules/vehicles/stats.py` (extend — `stats_by_region`)
  - `backend/app/modules/vehicles/routes.py` (extend — mount 1 route)
  - `backend/tests/vehicles/test_brand_model_stats.py` (extend)
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brand_model_stats.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests:
    - Populated (no filters) → per-`apskritis` counts sorted by `count`
      desc; lookup-join shape `apskritis_code` + `apskritis_description_en`
      + `count`. NULL FK rows collapse into `"Unknown"` (when N>0).
    - `region=KAU` reduces the response to a single-item list with
      `apskritis_code == "KAU"`.
    - Combining with another filter (`region=KAU&fuel=Dyzelinas`)
      AND-combines correctly.
    - `applied_filters` echo present.
    - Empty-DB → 404 byte-exact.
  - Implement `stats_by_region(session, snapshot_date, filters)` —
    mirrors the existing `stats_by_county` shape (lookup join +
    `Unknown`-bucket rule) but applies the `BrandModelFilters` WHERE
    clauses first via `_apply_brand_model_filters(stmt, filters)`.
  - Mount the route.

## T07 — Backend: `/search` cursor-paginated endpoint (REQ-8)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/schemas.py` (extend — `VehicleSearchRow`)
  - `backend/app/modules/vehicles/services.py` (extend —
    `search_vehicles` query helper)
  - `backend/app/modules/vehicles/routes.py` (extend — mount 1 route)
  - `backend/tests/vehicles/test_brand_model_search.py` (new)
- **Depends**: T04, T05, T06
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brand_model_search.py -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing tests:
    - Populated (no filters) → every fixture row returned within page
      bounds; response shape is `Page[VehicleSearchRow]`.
    - `brand=<X>` → only rows where `MARKE = X`.
    - `sort=gamybos_metai` → ascending year order.
    - `sort=-gamybos_metai` → descending year.
    - Cursor next-page round-trip: page 1 → cursor → page 2 has no
      overlap.
    - `page_size=200` → 422 (cap is 50 per spec REQ-8).
    - `page_size=50` → 200 with up to 50 rows.
    - Sort whitelist enforced: `sort=marke` OK, `sort=description_en`
      → 422.
    - Filter that excludes everything → 200 with `items: []` and
      `total: 0` (NOT 404).
    - Empty-DB → 404 byte-exact.
  - Implement `search_vehicles(session, snapshot_date, filters, query)`:
    `select(VehicleSnapshot, ...lookup joins...)` decorated by
    `_apply_brand_model_filters` + `paginate_query` (existing helper
    from `app/core/pagination.py`) with sort whitelist
    `{marke, komercinis_pav, gamybos_metai, rida}` and filter
    whitelist EMPTY (filters are owned by `BrandModelFilters`, NOT
    `TableQuery.filters`).
  - The route uses `Depends(table_query(allowed_sort_columns={...},
    allowed_filter_columns=set()))` PLUS `Depends(BrandModelFilters)`.
    Override the default `page_size` cap to 50 by validating the value
    in the route handler (or building a custom `TableQuery` subclass
    with `page_size: int = Field(default=25, le=50)`); spell out the
    chosen approach in the description below.
    - **Implementer choice**: subclass `TableQuery` with the tighter
      cap to keep the existing `app/core/pagination.py` shape stable.
      Document in the route docstring.
  - Add `VehicleSearchRow` schema; the 7 fields map to the spec's 7
    result-table columns.
  - Mount the route reusing the standard empty-DB-404 pattern.

## T08 — Frontend: `lib/brand-model.ts` API client + types

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/lib/brand-model.ts` (new)
  - `frontend/src/lib/brand-model.test.ts` (new)
- **Depends**: T07
- **Accept**: `cd frontend && npx vitest run src/lib/brand-model.test.ts`
  green AND `make check-frontend` green.
- **Description**:
  - Mirror the structure of `lib/dashboard.ts`: hand-rolled `fetch` with
    `credentials: "include"`, 401 → `AuthUnauthorizedError`, 404 →
    `DashboardEmptyError`, network errors → `AuthNetworkError`
    (re-imported from `lib/auth` and `lib/dashboard`).
  - Export 8 `*QueryOptions(filters)` factories (one per backend
    endpoint). Each pins `staleTime: 30_000` and disables retry-on-401.
  - Each factory's `queryKey` includes a stable serialisation of the
    filter object (e.g. `["vehicles", "brand-model", "top-brands",
    serialiseFilters(filters)]`) so react-query auto-invalidates when
    filters change.
  - Multi-value lists (`brand`, `model`, `region`, `fuel`,
    `owner_type`) MUST serialise as repeated query keys
    (`?brand=BMW&brand=AUDI`) via `URLSearchParams.append`.
  - Export TS interfaces matching the 8 backend Pydantic shapes
    verbatim (snake_case preserved).
  - Export `BrandModelFilters` TS type (the filter object) — used by
    every queryFn AND by the route's typed search schema.
  - Export `brandModelQueryKeyPrefix = ["vehicles", "brand-model"] as
    const` so the error-state Retry button can invalidate the whole
    family.
  - Write failing tests for each factory using `vi.spyOn(global,
    "fetch")`:
    - 200 → typed payload returned.
    - 401 → throws `AuthUnauthorizedError`.
    - 404 → throws `DashboardEmptyError`.
    - Network error → throws `AuthNetworkError`.
    - Multi-value param: filter `{brand: ["BMW", "AUDI"]}` → assert
      the constructed URL is `...?brand=BMW&brand=AUDI` (NOT
      `?brand=BMW%2CAUDI` and NOT `?brand[]=...`).

## T09 — Frontend: `useBrandModelFilters` hook + URL search schema

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/hooks/useBrandModelFilters.ts` (new)
  - `frontend/src/hooks/useBrandModelFilters.test.tsx` (new)
- **Depends**: T08
- **Accept**: `cd frontend && npx vitest run src/hooks/useBrandModelFilters.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Write failing tests:
    - Round-trip: setting `{brand: ["BMW"]}` updates the URL to
      `?brand=BMW`; reading from URL returns the same object.
    - Multi-value: `{brand: ["BMW", "AUDI"]}` round-trips through
      `?brand=BMW&brand=AUDI`.
    - Numeric: `{year_from: 2015}` round-trips through `?year_from=2015`
      (NOT a string).
    - `resetFilters()` clears all 7 filter fields AND resets pagination
      (`cursor`, `page_size`, `sort`) to defaults.
    - Setting a non-pagination filter resets `cursor` to undefined
      (mitigates the cursor/URL-sync trap from design § Risks).
  - Implement the hook:
    - `useSearch({ from: '/_layout/brand-model' })` → reads typed search.
    - `useNavigate({ from: '/_layout/brand-model' })` → writes search via
      `navigate({ search: (prev) => ({...prev, ...patch}) })`.
    - Return `{filters, setFilter, resetFilters}` — `setFilter` accepts
      a partial filter patch.
  - The TanStack Router search-schema validator lives in T11
    (`brand-model.tsx` route file); this hook depends on the route
    file at type level. Define the `BrandModelSearch` TS type alongside
    the hook so T11 can import it.

## T10 — Frontend: 6 widget components (chart × 5 + ResultsTable)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/BrandModel/BrandsChart.tsx` (new)
  - `frontend/src/components/BrandModel/ModelsChart.tsx` (new)
  - `frontend/src/components/BrandModel/YearChart.tsx` (new)
  - `frontend/src/components/BrandModel/RegionChart.tsx` (new)
  - `frontend/src/components/BrandModel/FuelChart.tsx` (new)
  - `frontend/src/components/BrandModel/ResultsTable.tsx` (new)
  - `frontend/src/components/BrandModel/BrandsChart.test.tsx` (new)
  - `frontend/src/components/BrandModel/ModelsChart.test.tsx` (new)
  - `frontend/src/components/BrandModel/YearChart.test.tsx` (new)
  - `frontend/src/components/BrandModel/RegionChart.test.tsx` (new)
  - `frontend/src/components/BrandModel/FuelChart.test.tsx` (new)
  - `frontend/src/components/BrandModel/ResultsTable.test.tsx` (new)
- **Depends**: T08
- **Accept**: `cd frontend && npx vitest run src/components/BrandModel/`
  green AND `make check-frontend` green.
- **Description**:
  - Per-chart pattern (each ~30 LOC):
    - Accept a typed `data` prop matching the corresponding API shape
      (e.g. `StatsTopBrands` for `BrandsChart`).
    - Transform API shape → Recharts `[{name, value}, ...]` via a
      single `.map(...)` inside the component.
    - `BrandsChart` renders Recharts horizontal `<BarChart>`
      (REQ-12 acceptance — "horizontal bars for top-brands").
    - `ModelsChart`, `YearChart`, `RegionChart`, `FuelChart` render
      vertical `<BarChart>`.
    - `Other` buckets in `BrandsChart` + `ModelsChart` get a greyer
      fill (`fill="#9CA3AF"` or similar) and the tooltip shows
      `Other ({n} values combined)` with `n` = the count of distinct
      values rolled up. Hoist that tooltip string as a frozen const.
    - Wrap in `<ResponsiveContainer width="100%" height={...}>`.
  - Per-chart test (~20 LOC each): mount with hand-crafted data;
    assert `container.querySelectorAll(".recharts-bar-rectangle")`
    returns the expected count; assert `Other` bar visually distinct
    when present.
  - `ResultsTable.tsx`: wraps the existing `<DataTable>` primitive
    (`@/components/DataTable`); 7 columns map 1:1 to `VehicleSearchRow`.
    Cursor-pagination state is read from URL via
    `useBrandModelFilters` (T09); pagination changes navigate the URL
    cursor field.
  - `ResultsTable.test.tsx`: mount with hand-crafted `Page<VehicleSearchRow>`;
    assert all 7 columns render; assert 25 rows render by default; assert
    `total === 0` → empty-result copy `No vehicles match the selected
    filters.` (byte-exact).
  - This task can run in parallel with T11 if the implementer treats
    each widget as independent (the route in T11 imports from this
    barrel). Sequence T10 first to keep dependencies clean.

## T11 — Frontend: route `/brand-model` shell (header + filter panel + 6-widget grid + frozen strings)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/brand-model.tsx` (new)
  - `frontend/src/routes/_layout/-brand-model.test.tsx` (new)
  - `frontend/src/components/BrandModel/FilterPanel.tsx` (new)
  - `frontend/src/components/BrandModel/FilterPanel.test.tsx` (new)
  - `frontend/src/routeTree.gen.ts` (auto-regenerated; **do NOT
    hand-edit** — running the dev server / `npm run build` regenerates)
- **Depends**: T09, T10
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-brand-model.test.tsx
  src/components/BrandModel/FilterPanel.test.tsx` green AND
  `make check-frontend` green.
- **Description**:
  - Hoist the 9 frozen UI strings into module-level `const`s at the
    top of `brand-model.tsx`:
    ```ts
    const HEADER_PATTERN = (date: string) => `Brand & Model — data as of ${date}`
    const SIDEBAR_LABEL = "Brand & Model"   // referenced by T12
    const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
    const EMPTY_RESULT_COPY = "No vehicles match the selected filters."
    const LOADING_ARIA_LABEL = "Loading brand & model data"
    const ERROR_COPY = "Failed to load brand & model data."
    const RESET_BUTTON_LABEL = "Reset filters"
    const FILTER_LABELS = { brand: "Brand", model: "Model", year_from: "Year from",
      year_to: "Year to", region: "Region", fuel: "Fuel",
      owner_type: "Owner type", status: "Status" } as const
    const ROW_COUNT_PATTERN = (n: number) => n === 1 ? "1 vehicle matches" : `${n} vehicles match`
    ```
  - Write failing tests in `-brand-model.test.tsx`:
    - **Loading**: mock all 9 fetches pending → assert
      `getByLabelText("Loading brand & model data")` is in the DOM.
    - **Empty**: mock `/snapshots/latest` 404 → assert
      `getByText(EMPTY_STATE_COPY)` AND `vi.spyOn(global, "fetch")`
      was NOT called for any `/api/v1/vehicles/{stats,search,brands,models}/*`
      URL.
    - **Error**: mock `/snapshots/latest` 200 + at least one
      `/stats/*` 500 → assert `getByText(ERROR_COPY)` AND clicking
      Retry calls `queryClient.invalidateQueries({queryKey:
      brandModelQueryKeyPrefix})`.
    - **Empty result**: mock `/snapshots/latest` 200 + `/search`
      `total: 0` → assert `getByText(EMPTY_RESULT_COPY)`; assert charts
      still render (zero-count bars).
    - **Header byte-exact**: mock happy-path → assert
      `getByText("Brand & Model — data as of 2026-01-01")`.
    - **Filter labels byte-exact**: assert all 8 filter labels are in
      the DOM via `getByText`.
  - Write failing tests in `FilterPanel.test.tsx`:
    - Selecting a brand updates the URL to `?brand=<X>` (asserted via
      `useNavigate` spy or actual TanStack Router test setup).
    - Model autocomplete is `disabled` until at least one brand is
      selected; tooltip / `aria-disabled` reason matches the spec.
    - No `/models` request fires while the model autocomplete is
      disabled (assert via `vi.spyOn(global, "fetch")`).
    - `Reset filters` button click clears all filter params (URL
      becomes the route's default — `cursor` / `page_size` / `sort`
      revert to defaults too).
    - Brand autocomplete debounces input by 250 ms (use the existing
      `useDebouncedValue` hook from Fleet Overview).
  - Implement the FilterPanel component — sidebar-style form, 8 inputs
    (brand multi-select autocomplete, model multi-select autocomplete
    (disabled until brand), year_from / year_to numeric, region
    multi-select, fuel multi-select, owner_type multi-select, status
    select). Powered by Chakra UI v3 primitives only — NO new deps.
  - Implement the route component:
    - Declare typed `validateSearch` returning `BrandModelSearch` (the
      shape from T09).
    - Gate on `useQuery(latestSnapshotQueryOptions())`. 404 → empty
      state; pending → spinner; 200 → continue.
    - Fan out 6 widget queries (top-brands, top-models, by-year,
      by-region, by-fuel, search) in parallel, each parameterised by
      the current `useBrandModelFilters().filters`.
    - Render: header strip + FilterPanel (left/sidebar) + 6-widget grid
      (right). Use Chakra `<SimpleGrid>` for chart layout; ResultsTable
      gets a full-width row.
    - Per-widget loading: Chakra `<Spinner>` with the byte-exact aria
      label.
    - Per-widget error: Chakra `<Alert>` with the byte-exact `ERROR_COPY`
      + a Retry button scoped to that widget's `queryKey`.
  - The file MUST be a valid TanStack Router `createFileRoute(
    "/_layout/brand-model")` module. Run `npm run build` to regenerate
    `routeTree.gen.ts`; commit the regenerated file alongside the route.

## T12 — Frontend: sidebar entry (audit + relink existing entry OR add new)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx`
  - `frontend/src/components/Common/Sidebar.test.tsx` (extend if it
    asserts the old `Brands & Models` label / `/brands` path; create if
    missing)
- **Depends**: T11
- **Accept**: `cd frontend && npx vitest run src/components/Common/`
  green AND `make check-frontend` green.
- **Description**:
  - Audit the current `Sidebar.tsx` (already declares an unused
    `{ label: "Brands & Models", icon: FiTruck, to: "/brands" }`
    entry pointing at a non-existent `/brands` route).
  - Default plan: **rename + relink that entry** to
    `{ label: "Brand & Model", icon: FiTruck, to: "/brand-model" }`
    (one-line label + path change). The position below `Fleet Overview`
    is preserved (it's already #2 in the array).
  - If `Sidebar.test.tsx` exists and asserts the old label / path,
    update assertions FIRST (failing test), THEN change the source.
  - If `Sidebar.test.tsx` does NOT exist, create a minimal one
    asserting: (a) link targeting `/brand-model` shows the byte-exact
    label `"Brand & Model"`, (b) link targeting `/` shows
    `"Fleet Overview"` (regression guard for T11 of fleet-overview).
  - Do NOT change any other nav label, target, or icon.

## T13 — Frontend: integration flow test (URL ↔ widgets ↔ filters)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/-brand-model-flow.test.tsx` (new — `-`
    prefix mandatory)
- **Depends**: T12
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-brand-model-flow.test.tsx`
  green AND `make check-frontend` green AND `make check-backend` green
  (no backend regression).
- **Description**:
  - Mount the route inside a TanStack Router `RouterProvider` (same
    setup pattern as the existing `_layout` integration tests) with
    all 9 fetches mocked happy-path:
    - `/snapshots/latest` → `{snapshot_date: "2026-01-01", row_count:
      15, imported_at: "2026-01-01T00:00:00Z"}`.
    - `/brands`, `/models`, 5 `/stats/*`, `/search` → realistic-shaped
      payloads (≥3 buckets per dimension, ≥5 search rows).
  - Assert in a single populated-path test:
    - Header byte-exact: `Brand & Model — data as of 2026-01-01`.
    - All 6 widget containers present (query by `data-testid` on each
      wrapper, e.g. `data-testid="widget-top-brands"`).
    - All 8 filter labels rendered.
    - No spinner (`queryByLabelText("Loading brand & model data")`
      returns null).
    - No error alert.
  - Add a URL-sync test: simulate selecting `BMW` via the brand
    multi-select; assert URL updates to `?brand=BMW`; assert the 6
    widget queries re-fire (track `vi.spyOn(global, "fetch")` call
    count or queryKey-based assertion).
  - Add a `Reset filters` test: with `?brand=BMW&fuel=Dyzelinas` in the
    URL, click `Reset filters`; assert the URL is back to the route
    default; assert the 6 widget queries re-fire with the unfiltered
    keys.
  - Add the empty-state regression test: `/snapshots/latest` 404 →
    empty-state copy + zero `/api/v1/vehicles/*` fetches.

## T14 — qa-engineer browser-probe (two-pass: populated + empty)

- **Status**: ✅ done (Pass 1 PASS; Pass 2 deferred to T13 integration coverage per project memory `feedback_qa_engineer_dev_db.md`)
- **Boundary**:
  - `docs/specs/dashboard-brand-model/notes.md` (append findings)
  - `backend/tests/fixtures/sample-50.csv` (created in
    fleet-overview-dashboard T09 — reuse if present; create inline if
    absent via `head -n 51 src/data/Atviri_TP_parko_duomenys.csv >
    backend/tests/fixtures/sample-50.csv`)
- **Depends**: T13
- **Accept**: `notes.md` updated with both passes' screenshots + network
  log + console log; manual verification via `make backend-dev` +
  `make frontend-dev` confirms both passes pass acceptance per REQ-17.
- **Description**:
  - This is a qa-engineer (not implementer) task per ADR-0020. Browser
    probe runs MANUALLY against the live dev stack — NOT via the
    autonomous `/loop` gate.
  - **Pass 1 — populated**:
    - Run `cd backend && uv run python -m app.modules.vehicles.cli
      ingest --csv tests/fixtures/sample-50.csv --snapshot-date
      2026-01-01` (creates the fixture inline if absent).
    - `make backend-dev` + `make frontend-dev` (background processes).
    - Sign in via the seeded admin (`AUTH_ADMIN_SEED_PASSWORD` from
      `.env`).
    - Navigate to `/brand-model`. Capture: console log, network log,
      DOM screenshot.
    - Exercise: (a) the brand autocomplete (select ≥1 brand from the
      fixture), (b) verify the URL updates to `?brand=<X>`,
      (c) verify all 6 widget requests return 200,
      (d) click `Reset filters` and verify the URL clears,
      (e) verify browser back/forward restores prior filter state,
      (f) verify model autocomplete is disabled until a brand is
      selected.
    - Assert byte-exact: header text matches
      `Brand & Model — data as of 2026-01-01`.
    - Assert: 5 Recharts SVGs are present (query `.recharts-surface`).
    - Assert: results table renders with the expected columns.
    - Assert: no console errors.
  - **Pass 2 — empty**:
    - Truncate `vehicle_snapshots` + `import_log` (or use a fresh
      testcontainer DB).
    - Reload `/brand-model`. Capture: console log, network log, DOM
      screenshot.
    - Assert byte-exact: `No vehicle data has been imported yet.
      Contact your administrator.` is visible.
    - Assert: NO request to any `/api/v1/vehicles/{stats,search,brands,models}/*`
      URL was issued (only `/snapshots/latest` returning 404).
    - Assert: sidebar shows `Brand & Model` for the `/brand-model` link.
  - Append findings (screenshots, network log excerpts, console log
    excerpts, both pass/fail outcomes) to `notes.md` under a
    `## REQ-17 browser-probe findings` section.

## T15 — End-to-end integration test covering all REQs

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/test_brand_model_e2e.py` (new — top-level
    backend integration test that exercises all 8 endpoints back-to-back
    against `sample-brand-model.csv`)
- **Depends**: T14
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brand_model_e2e.py -v`
  green AND `make check` green.
- **Description**:
  - Final guardrail asserting all 19 REQs are wired together correctly.
    The earlier per-feature test files (`test_brand_model_filters.py`,
    `test_brands_models.py`, `test_brand_model_stats.py`,
    `test_brand_model_search.py`) cover REQ-1..REQ-9 + REQ-18 in
    isolation; this test covers the cross-cutting interactions:
    - Ingest `sample-brand-model.csv`.
    - Authenticated GET on `/brands` → seed a known brand.
    - GET on `/models?brand=<seeded>` → returns models for that brand.
    - GET on `/stats/top-brands?brand=<seeded>` → constrained to seeded
      brand; `applied_filters` echoes correctly.
    - GET on `/stats/top-models?brand=<seeded>` → models constrained.
    - GET on `/stats/by-year?brand=<seeded>` → 31 buckets, narrowed.
    - GET on `/stats/by-region?brand=<seeded>&region=KAU` → single
      county returned.
    - GET on `/stats/by-fuel?brand=<seeded>&fuel=<X>` → single fuel
      returned; backward-compat regression: same call WITHOUT filters
      returns the no-filter shape (REQ-7).
    - GET on `/search?brand=<seeded>&sort=gamybos_metai&page_size=5`
      → page-1 returns ≤5 rows constrained to seeded brand, sorted.
    - GET on `/search` with cursor → page-2 round-trips correctly.
    - GET on every endpoint with no fixture (empty DB) → 404 byte-exact.
  - Plus REQ-9 cross-endpoint matrix: every 422 case fired against
    every filter-aware endpoint:
    - `year_from > year_to` → 422.
    - 201-element `brand` list → 422.
    - `status=X` → 422.
    - `prefix` >40 chars → 422 on `/brands`, `/models`.
    - `limit` >500 → 422 on `/brands`; `>1000` → 422 on `/models`.
    - `page_size=200` on `/search` → 422.
  - Run `make check` (both backend + frontend) and verify zero
    regressions across the entire codebase.

---

## Tdesign-1 — Apply design-review fixes (iteration 1)

- **Status**: 🔄 in-progress
- **Boundary**:
  - `frontend/src/components/BrandModel/ResultsTable.tsx` + `.test.tsx`
  - `frontend/src/components/BrandModel/BrandsChart.tsx` + `.test.tsx`
  - `frontend/src/components/BrandModel/ModelsChart.tsx` + `.test.tsx`
  - `frontend/src/components/BrandModel/YearChart.tsx` + `.test.tsx`
  - `frontend/src/components/BrandModel/RegionChart.tsx` + `.test.tsx`
  - `frontend/src/components/BrandModel/FuelChart.tsx` + `.test.tsx`
  - `frontend/src/routes/_layout/brand-model.tsx`
- **Depends**: T15
- **Accept**: `make check-frontend` green AND a re-run of design-reviewer no longer flags the same items.
- **Description**: Apply the 7 fixes from `docs/specs/dashboard-brand-model/design-review.md` (iteration 1). Do NOT refactor beyond them. Backend interpretation choices (apply at implementer judgment, document in notes.md):
  1. **Row-count badge** in `ResultsTable.tsx` rendering `${total.toLocaleString("en-US")} ${total === 1 ? "vehicle matches" : "vehicles match"}` (matches spec frozen string `ROW_COUNT_PATTERN` from T11).
  2. **Pagination controls** in `ResultsTable.tsx` — Prev/Next + "Showing X-Y of N" status. Wire to TanStack Router via the `cursor` (page-index) URL search param. Reuse `<DataTable>` pagination if practical, otherwise inline.
  3. **Rotated X-axis labels** — switch the 4 bottom-row charts (ModelsChart, YearChart, RegionChart, FuelChart) to horizontal-bar layout (`<BarChart layout="vertical">` with `<YAxis dataKey="..." type="category" width={120}>`) OR promote YearChart to a full-width hero row in `brand-model.tsx`. Implementer's judgment — go with whichever produces fewer follow-ups.
  4. **`gray.400` → `ui.text.muted`** in `BrandsChart.tsx:43` and `ModelsChart.tsx:29` — including the doc comments at lines 11 and 7 respectively.
  5. **Right-align** Year + Mileage columns in `ResultsTable.tsx` with `textAlign="right"` and `style={{ fontVariantNumeric: "tabular-nums" }}`.
  6. **Custom Recharts tooltip** in `BrandsChart.tsx` and `ModelsChart.tsx`. **Pragmatic interpretation of Fix 6b**: backend doesn't ship `distinct_count`. Use the wire `count` and amend the frozen tooltip string to `"Other ({n} vehicles combined): {n}"` to be honest about what `n` is. The spec `OTHER_TOOLTIP_PATTERN` had `n values combined` which was ambiguous; update the const to `"Other ({n} vehicles combined): {n}"`. Apply `Intl.NumberFormat("en-US")` to all numeric tooltip outputs (no raw integers).
  7. **Welcome line** — investigate whether the `Welcome, admin@example.com` text is rendered by `brand-model.tsx` directly OR by the shared `_layout.tsx`. If local, remove from `brand-model.tsx`. If in shared layout, **leave it alone and document as human follow-up** (removing it would affect Fleet Overview, Fuel & Emissions, and other dashboards — out of scope for this spec's design review).

  Update tests where they assert visual contracts (e.g. row-count badge text, pagination controls, tooltip text, right-alignment style). Keep all existing byte-exact label/title/testid assertions intact.

---

## Tcleanup-1 — Wire `stringifySearch: qss.encode` + `parseSearch: qss.decode` on the production router

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/main.tsx`
- **Depends**: T11
- **Accept**:
  - `cd frontend && npm run build` produces a clean bundle (regenerates `routeTree.gen.ts`).
  - `make check-frontend` green.
  - Manual sanity: read `main.tsx` to verify both `parseSearch: qss.parse` (or `qss.decode`) and `stringifySearch: qss.stringify` (or `qss.encode`) are wired into the `createRouter(...)` call.
- **Description**: T11 surfaced that TanStack Router 1.19's `stringifySearch` is router-level only (not per-route). Without `qss.encode` wiring on the production router, FilterPanel writes produce JSON-encoded array params (`?brand=%5B%22BMW%22%5D`) that the `lib/brand-model.ts` fetcher and the backend's repeated-query-key parser cannot read back. T11's tests pass because the test harness wires qss locally. T13 integration test and T14 browser-probe will fail in production until this is fixed. Edit `main.tsx`'s `createRouter({...})` call to add `parseSearch: qss.parse` and `stringifySearch: qss.stringify`. Import `qss` from `@tanstack/react-router` (or wherever T09's hook imports it from).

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

### T13 notes

- See `notes.md` § T13 notes for the canonical write-up.

### T14 notes

- (empty)

### T15 notes

- See `notes.md` § T15 notes for the canonical write-up.

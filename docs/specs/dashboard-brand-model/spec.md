# Spec: Brand & Model Dashboard

> **Slug:** `dashboard-brand-model`  **Priority:** P0  **Source:** `docs/features.md` § DB-2

## Background

The second consumer dashboard, after Fleet Overview (`fleet-overview-dashboard`),
and the surface that satisfies the **DB-2 contract obligation**: drill into
specific makes / models with built-in filter controls. Where Fleet Overview
answers "how big is my market?", Brand & Model answers "how big is *my segment*
of the market?" — e.g. *"how many BMW 3 series, year 2015-2020, are
registered in Kaunas?"* (the canonical example in `features.md` § DB-2).

This dashboard reads the same `vehicle_snapshots` schema shipped by
`data-ingestion-tp`. It mirrors Fleet Overview's contract for snapshot
defaulting, empty-DB 404, and frozen UI strings; it diverges by introducing
filter-aware aggregate endpoints, two filter-lookup endpoints (brands,
models), a paginated `search` endpoint backing the results table, and
URL-synced filter state via TanStack Router search params.

### Relation to QB-1 (generic query builder) — boundary

Both DB-2 and QB-1 (`features.md` § QB-1, P1) involve "filter-and-explore"
behaviour over the registry. They are NOT the same:

* **DB-2 (this spec, P0)** ships a *fixed-schema* dashboard: 6 specific
  widgets driven by a *closed set* of 7 filter dimensions
  (`brand`, `model`, `year_from`/`to`, `region`, `fuel`, `owner_type`,
  `status`). Backend endpoints are purpose-built for these widgets.
* **QB-1 (P1, post-MVP)** would expose an open-ended filter builder over
  the full 69-column schema with user-composable result tables / charts.
  It implies a generic filter-AST → SQL layer and a per-column UI metadata
  registry, neither of which this spec ships.

DB-2's filter-aware aggregate endpoints (`/stats/*?brand=...`) are the
de-facto foundation QB-1 would later generalize, but DB-2 does NOT build
that abstraction. New filter dimensions outside the 7 in this spec are
out of scope and belong to QB-1 or follow-up specs.

### Pre-resolved business decisions (do NOT re-litigate)

1. **UI primary language: EN only** for v1, mirrors Fleet Overview. No i18n.
2. **Chart cardinality cap: Top-N + Other.** `MARKE` has ~140 distinct
   values and `KOMERCINIS_PAV` has 3000+; bar charts always render Top-N
   (20 brands, 15 models) plus a single `"Other"` bucket aggregating the
   rest. Lookup endpoints (`/brands`, `/models`) return the FULL list for
   autocomplete (cap 5000) — autocomplete UX is not Top-N constrained.
3. **`Nuasmeninta` records pass through verbatim.** Same rule as
   `data-ingestion-tp` decision 2 / Fleet Overview decision 3. The
   `Nuasmeninta` make appears in the Top-brands chart if its count
   qualifies; consumers can filter it out via the standard `brand` filter.
4. **Snapshot-default + empty-DB 404 contract is uniform.** Every endpoint
   reuses `services.resolve_snapshot_date` (per `data-ingestion-tp`
   REQ-11) and emits `404 {"detail": "no snapshots ingested yet"}` when
   no successful import exists AND no explicit `snapshot_date` was
   supplied. The 404 body is **byte-exact-equal** to
   `/snapshots/latest` and the Fleet Overview stats endpoints, so the
   frontend's existing 404-detection path works unchanged.
5. **GET, not POST, for `/search` and filter-aware aggregates.** All
   filter dimensions are simple scalars (`year_from`, `year_to`,
   `status`) or short multi-value lists (≤7 dimensions, max ~50 values
   each in realistic UX). Worst-case URL is well under the 8 KB budget
   typical reverse proxies enforce. GET preserves browser-native back /
   forward / share / copy-link, which is the entire point of URL-synced
   filters. No filter dimension carries a free-text payload large
   enough to justify POST. (Re-evaluate only if a future filter accepts
   a multi-thousand-value list — none planned in v1.)
6. **Pagination on `/search` is cursor-based**, reusing
   `app/core/pagination.py`'s existing cursor pattern (already battle-
   tested by `data-ingestion-tp` REQ-8). Page size cap is 50 rows
   (smaller than the default 100 — search results render in a
   `<DataTable>` with rich columns; 50 keeps row height tractable).
7. **No new compound indexes in v1.** Every filter combination must hit
   the existing indexes from `data-ingestion-tp` REQ-2:
   `(snapshot_date)`, `(snapshot_date, kategorija_klase_id)`,
   `(snapshot_date, apskritis_id)`, `(snapshot_date, degalai_id)`,
   `(snapshot_date, vald_tipas_id)`, `(gamybos_metai)`,
   `(pirm_reg_data_lt)`. See **Constraints** for the per-filter index
   coverage matrix. Brand / model / status filters are NOT indexed in
   `data-ingestion-tp` REQ-2 — they are expected to be selective enough
   when combined with `snapshot_date` that the existing
   `(snapshot_date)` index drives the plan and Postgres filters the
   remainder in memory. New compound indexes are deferred until
   measurements demonstrate real latency.
8. **Auth: every endpoint requires `current_active_user`** (ADR-0007).
9. **Sidebar entry**: add a new "Brand & Model" sidebar item below
   "Fleet Overview"; link target `/brand-model`. No reorder of the
   existing entry.
10. **No multi-snapshot trends in v1.** Same rationale as Fleet Overview
    decision 5 — defer to `delta-tracker` once ≥4 snapshots exist.
11. **No choropleth maps; no AI insights.** Both deferred to separate specs.

### Pre-resolved technical scaffolding (already shipped)

* Backend: FastAPI + SQLAlchemy 2.x async + Postgres 16; `vehicles` module
  at `backend/app/modules/vehicles/` with the existing `routes.py` /
  `services.py` / `stats.py` / `schemas.py` shape; `services.resolve_snapshot_date`
  helper from `data-ingestion-tp` REQ-11; `app/core/pagination.py`
  cursor + `Page[T]` envelope.
* Frontend: React 18 + Vite + TS + TanStack Router (search-param schema
  support per ADR-0012) + Chakra UI v3 + react-query + Recharts (already
  a dep — no new charting lib); `<DataTable>` primitive at
  `frontend/src/components/DataTable/`; existing sidebar layout at
  `frontend/src/components/Common/`.

### Frozen UI strings (assert byte-exact in tests)

* Page header: `Brand & Model — data as of {snapshot_date}` where
  `{snapshot_date}` is ISO `YYYY-MM-DD`.
* Sidebar label: `Brand & Model`.
* Empty state (no snapshots): `No vehicle data has been imported yet. Contact your administrator.`
  (byte-exact-equal to Fleet Overview, so the shared empty-state
  component / copy can be hoisted later if desired.)
* Empty result set (filters return zero rows): `No vehicles match the selected filters.`
* Loading aria-label: `Loading brand & model data`.
* Error: `Failed to load brand & model data.`
* Top-N + Other bucket label on charts: `Other`.
* "Other" tooltip (charts): `Other ({n} values combined)` where `{n}` is
  the count of distinct values rolled into the bucket.
* Filter panel labels (byte-exact): `Brand`, `Model`, `Year from`,
  `Year to`, `Region`, `Fuel`, `Owner type`, `Status`.
* Reset button: `Reset filters`.
* Row count badge: `{n} vehicles match` (singular `1 vehicle matches`).

### Browser-probe caveat (ADR-0020)

Same two-pass approach as Fleet Overview. The qa-engineer probe MUST:

1. **Pass 1 (populated)** — ingest the existing 50-row CLI fixture
   (`tests/fixtures/sample-50.csv`, snapshot-date `2026-01-01`), drive
   the dashboard with a filter combination that hits ≥1 row, and
   capture: charts render, results table populates, URL search params
   reflect the filter state.
2. **Pass 2 (empty)** — truncate `vehicle_snapshots` + `import_log` (or
   use a fresh testcontainer DB), navigate to `/brand-model`, assert
   the byte-exact empty-state copy is visible and that NO `/stats/*`
   or `/search` requests fire.

## Summary

Add 8 new endpoints to the `vehicles` module (4 filter-aware aggregates,
2 filter-lookup endpoints, 1 paginated search endpoint, 1 filter-aware
year-distribution aggregate) and a new React route at `/brand-model`
that renders 6 widgets (5 Recharts bar charts + a paginated
`<DataTable>`) under a sidebar-style filter panel. All filter state
lives in URL search params via TanStack Router's type-safe search
schema. Empty-DB and zero-result states render friendly messages; the
header strip mirrors Fleet Overview's "data as of" pattern.

## Requirements (EARS-lite)

### Backend — filter-lookup endpoints

All endpoints below: live under
`backend/app/modules/vehicles/routes.py`; require `current_active_user`;
accept optional `snapshot_date=YYYY-MM-DD` defaulting via
`services.resolve_snapshot_date`; emit
`404 {"detail": "no snapshots ingested yet"}` per the uniform empty-DB
contract.

* **REQ-1**: WHEN a client calls
  `GET /api/v1/vehicles/brands?prefix=<str>&limit=<int>`, THE SYSTEM
  SHALL return the alphabetically-sorted distinct list of `MARKE`
  values present in the resolved snapshot, optionally prefix-filtered
  for autocomplete.
  * **Acceptance**:
    * Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"brand": str, "count": int}, ...] }`,
      sorted by `brand` ASC (case-insensitive).
    * `prefix` is matched case-insensitively (`ILIKE prefix || '%'`) and
      MUST be empty or 1–40 chars (422 otherwise).
    * `limit` defaults to 50, max 500 (422 otherwise). The full list
      (≤500 typical for ~140 distinct brands) is returnable in one call.
    * `count` is the number of rows in the resolved snapshot whose
      `MARKE` equals this brand (used by the autocomplete to surface
      "BMW (84,231)").
    * Integration test against the 50-row fixture asserts at least one
      brand from the fixture appears with the correct count, and that
      `prefix=B` filters out brands not starting with `B`.

* **REQ-2**: WHEN a client calls
  `GET /api/v1/vehicles/models?brand=<str>&prefix=<str>&limit=<int>`,
  THE SYSTEM SHALL return the distinct list of `KOMERCINIS_PAV` values
  for the supplied brand(s), prefix-filtered for autocomplete.
  * **Acceptance**:
    * `brand` is REQUIRED, repeatable
      (`?brand=BMW&brand=AUDI`); 422 if absent.
    * Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"brand": str, "model": str, "count": int}, ...] }`,
      sorted by `(brand ASC, model ASC)` (case-insensitive).
    * `prefix` and `limit` follow REQ-1's rules; `limit` defaults 50,
      max 1000 (models are ~3000 distinct in total, so a per-brand
      autocomplete is well-bounded).
    * Integration test asserts that requesting `brand=<X>` returns ONLY
      models registered under brand `X` in the fixture.

### Backend — filter-aware aggregate endpoints

The five filter-aware aggregates share the same query-string contract:

| Param | Type | Repeats | Notes |
|---|---|---|---|
| `snapshot_date` | date | no | Defaults to latest. |
| `brand` | str | yes | Multi-select; AND with all other filters; `MARKE IN (...)`. |
| `model` | str | yes | Multi-select; `KOMERCINIS_PAV IN (...)`. Allowed even without `brand`. |
| `year_from` | int | no | Inclusive `GAMYBOS_METAI >= year_from`. |
| `year_to` | int | no | Inclusive `GAMYBOS_METAI <= year_to`. |
| `region` | str | yes | Multi-select; `apskritis.code IN (...)`. |
| `fuel` | str | yes | Multi-select; `degalai.code IN (...)`. |
| `owner_type` | str | yes | Multi-select; `vald_tipas.code IN (...)`. |
| `status` | str | no | Single value `T` / `N`; `dae_statusas.code = status`. |

All filters are AND-combined. Each list filter accepts up to 200
values; >200 returns 422. `year_from > year_to` returns 422.

* **REQ-3**: WHEN a client calls
  `GET /api/v1/vehicles/stats/top-brands` with the standard filter
  query string, THE SYSTEM SHALL return the top-20 brands by count plus
  an `"Other"` bucket.
  * **Acceptance**:
    * Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"brand": str, "count": int}, ...], "applied_filters": {<echo>} }`.
    * `items` has at most 21 entries: top 20 by `count` desc, plus a
      final `{"brand": "Other", "count": <sum of remainder>}` row when
      `>20` distinct brands match. The `Other` bucket is OMITTED when
      ≤20 brands match.
    * `applied_filters` echoes the resolved filters (with default
      `snapshot_date`) so the client can render filter chips.
    * Integration test against fixture asserts the count match and
      ordering; second test asserts `Other` is omitted when fixture has
      ≤20 brands.

* **REQ-4**: WHEN a client calls
  `GET /api/v1/vehicles/stats/top-models` with the standard filter
  query string, THE SYSTEM SHALL return the top-15 (brand, model) pairs
  by count plus an `"Other"` bucket.
  * **Acceptance**:
    * Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"brand": str, "model": str, "count": int}, ...], "applied_filters": {<echo>} }`.
    * Items have at most 16 entries: top 15 by `count` desc, plus a
      final `{"brand": "Other", "model": "Other", "count": <sum>}` when
      `>15` distinct (brand, model) pairs match. Otherwise the bucket
      is omitted.
    * Test asserts that without a `brand` filter, items can span
      multiple brands; with `brand=BMW` items are constrained to BMW.

* **REQ-5**: WHEN a client calls
  `GET /api/v1/vehicles/stats/by-year` with the standard filter query
  string, THE SYSTEM SHALL return per-`GAMYBOS_METAI` counts, grouped
  into a fixed 31-bucket layout.
  * **Acceptance**:
    * Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"year_bucket": str, "count": int}, ...], "applied_filters": {<echo>} }`.
    * Items are ALWAYS exactly 31 entries in fixed order: the 30
      individual years `[snapshot_year-29 .. snapshot_year]`
      (most-recent first) plus a final `">30 yrs"` bucket aggregating
      everything older. Buckets with `count == 0` are STILL returned so
      the client renders a stable bar chart.
    * Bucket label format: 4-digit ISO year (e.g. `"2024"`) for the 30
      individual years; `">30 yrs"` for the catch-all. NULL
      `GAMYBOS_METAI` rows go to the `">30 yrs"` bucket (consistent
      with "we don't know its age, treat as old").
    * Integration test against fixture spanning multiple year buckets
      asserts each `count` matches and the order is the fixed 31.

* **REQ-6**: WHEN a client calls
  `GET /api/v1/vehicles/stats/by-region` with the standard filter
  query string, THE SYSTEM SHALL return per-`APSKRITIS` counts.
  * **Acceptance**:
    * Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"apskritis_code": str, "apskritis_description_en": str | null, "count": int}, ...], "applied_filters": {<echo>} }`,
      sorted by `count` desc.
    * Behaviour mirrors fleet-overview-dashboard REQ-5 for the
      lookup-join + `Unknown`-bucket rule, but every filter from the
      standard filter query string is applied first.
    * Integration test asserts that adding `region=KAU` reduces the
      response to a single-item list with `apskritis_code == "KAU"`.

* **REQ-7**: WHEN a client calls
  `GET /api/v1/vehicles/stats/by-fuel` with the standard filter query
  string, THE SYSTEM SHALL return per-`DEGALAI` counts respecting the
  filter set.
  * **Acceptance**:
    * Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"degalai_code": str, "degalai_description_en": str | null, "count": int}, ...], "applied_filters": {<echo>} }`,
      sorted by `count` desc.
    * Note: fleet-overview-dashboard already ships
      `GET /api/v1/vehicles/stats/by-fuel` as a NO-filter aggregate.
      This spec EXTENDS the same path to accept the standard filter
      query string. When no filters are supplied the response is
      byte-equivalent to the existing endpoint (modulo the
      `applied_filters` envelope key). REQ-7's acceptance includes a
      regression test asserting backward compatibility for the
      no-filter path. **Backward-compatibility note**: the existing
      response model `StatsByFuel` will gain an OPTIONAL
      `applied_filters` field (default `{}`) so existing tests that
      assert exact-shape continue to pass; the front-end ignores
      unknown keys via react-query's default JSON handling.
    * Integration test asserts adding `fuel=Dyzelinas` reduces the
      response to a single-item list with `degalai_code ==
      "Dyzelinas"`.

### Backend — paginated search endpoint

* **REQ-8**: WHEN a client calls
  `GET /api/v1/vehicles/search` with the standard filter query string
  plus the standard cursor-pagination params (`cursor`, `page_size`,
  `sort`), THE SYSTEM SHALL return a `Page[VehicleSearchRow]` of
  matching rows from `vehicle_snapshots` for the resolved snapshot.
  * **Acceptance**:
    * Response model is `Page[VehicleSearchRow]` (uses
      `app/core/pagination.py`'s `Page[T]` envelope, cursor-based per
      `data-ingestion-tp` REQ-8 pattern).
    * `VehicleSearchRow` shape:
      `{ "snapshot_date": "YYYY-MM-DD", "marke": str, "komercinis_pav": str | null, "gamybos_metai": int | null, "degalai_code": str | null, "apskritis_code": str | null, "rida": int | null, "dae_statusas_code": str | null }`.
      Lookup-table FKs are joined and projected as `*_code` strings
      (consistent with the Top-N aggregates). The 7 columns map 1:1 to
      the 7 result-table columns specified in the dashboard widget
      list.
    * Default page size is 25; max page size is **50**; sort whitelist:
      `{marke, komercinis_pav, gamybos_metai, rida}`; default sort is
      `marke ASC, komercinis_pav ASC`. Filter whitelist on the
      `TableQuery` dependency is empty — filters are explicit query
      params owned by this route, NOT the generic `filter[...]`
      mechanism, so they cannot be confused with `TableQuery` filters.
    * Empty-DB-404 contract identical to the aggregates: 404 only when
      no successful import exists yet AND no explicit `snapshot_date`
      was supplied. Filters that produce zero matches return 200 with
      `items: []` and a `total` of 0.
    * Integration test against fixture asserts: (a) without filters,
      every fixture row is returned within page bounds; (b) with
      `brand=<X>`, only rows matching `MARKE = X` are returned;
      (c) sort `gamybos_metai` orders by year ascending; (d) cursor
      next-page round-trips correctly.

### Backend — uniform filter validation

* **REQ-9**: WHEN any of the 5 filter-aware aggregate endpoints (REQ-3
  through REQ-7) or `/search` (REQ-8) receives an invalid filter, THE
  SYSTEM SHALL return 422 with a Pydantic-style detail body and SHALL
  NOT execute SQL.
  * **Acceptance**:
    * `year_from > year_to` → 422.
    * Any list filter with >200 values → 422.
    * `status` not in `{T, N}` → 422.
    * `prefix` >40 chars on `/brands` or `/models` → 422.
    * `limit` >500 on `/brands`, >1000 on `/models` → 422.
    * Unknown query keys are IGNORED (FastAPI default) — they are not
      a validation failure (forward-compatibility for the frontend).
    * Integration tests exercise each of the 5 422 cases above.

### Frontend — Brand & Model route

* **REQ-10**: WHEN an authenticated user navigates to `/brand-model`,
  THE SYSTEM SHALL render the Brand & Model dashboard at the new
  TanStack Router route and add a `Brand & Model` entry to the
  sidebar component.
  * **Acceptance**:
    * Route lives at `frontend/src/routes/_layout/brand-model.tsx` (or
      whatever the layout path generates per ADR-0012's file-based
      router; `routeTree.gen.ts` is regenerated, not hand-edited).
    * Sidebar entry `Brand & Model` is appended below the existing
      `Fleet Overview` entry; existing entries are unchanged.
    * `make check-frontend` (eslint + prettier --check + tsc + knip +
      vitest) passes.

* **REQ-11**: WHEN the Brand & Model route mounts, THE SYSTEM SHALL
  fetch `/snapshots/latest` first; on 404 it renders the empty state
  and DOES NOT fan out the widget queries.
  * **Acceptance**:
    * Empty-state DOM contains the byte-exact string
      `No vehicle data has been imported yet. Contact your administrator.`
    * No request to any `/api/v1/vehicles/{stats,search,brands,models}`
      path is observed when `/snapshots/latest` returns 404 (assert
      via mocked `fetch` / msw).
    * Vitest test mocks `/snapshots/latest` to 404 and asserts both
      conditions byte-exactly.

* **REQ-12**: WHEN `/snapshots/latest` returns 200, THE SYSTEM SHALL
  fan out 6 react-query queries (one per widget) in parallel, all
  parameterised by the current URL filter state, and render the
  dashboard layout.
  * **Acceptance**:
    * Header strip text:
      `Brand & Model — data as of <YYYY-MM-DD>` where the date comes
      from `/snapshots/latest`. Asserted byte-exact in vitest.
    * The 6 widgets are wired to the 6 backend endpoints REQ-3 .. REQ-8:
      Top brands → REQ-3, Top models → REQ-4, Year-range → REQ-5,
      Regional → REQ-6, Fuel mix → REQ-7, Results table → REQ-8.
    * Charts render via Recharts `<BarChart>` with horizontal bars for
      `top-brands`; vertical bars for the other four. `"Other"`
      buckets in `top-brands` and `top-models` are visually
      distinguished (greyer fill) and tooltipped with
      `Other ({n} values combined)`.
    * The results table is a `<DataTable>` instance (reuses the
      existing primitive at `frontend/src/components/DataTable/`) with
      the 7 columns specified in REQ-8 and cursor-pagination wired to
      the route's pagination URL params.
    * Each widget is a separate component under
      `frontend/src/components/BrandModel/` and has a unit test
      asserting it renders the correct Recharts primitive (or
      `<DataTable>`) with the expected data wired in.

* **REQ-13**: WHEN the user changes any filter control, THE SYSTEM
  SHALL update the URL search params via TanStack Router's typed
  search schema, and the 6 widget queries SHALL re-fetch.
  * **Acceptance**:
    * The TanStack Router route declares a typed search schema
      (Zod / Valibot or hand-rolled per the existing project
      convention) with the keys
      `{brand?: string[], model?: string[], year_from?: number, year_to?: number, region?: string[], fuel?: string[], owner_type?: string[], status?: 'T'|'N', cursor?: string, page_size?: number, sort?: string}`.
    * Multi-value params serialise as repeated keys
      (`?brand=BMW&brand=AUDI`), matching the backend contract in
      REQ-3..REQ-8.
    * Vitest test mounts the dashboard, simulates selecting a brand
      via the multi-select autocomplete, asserts the URL updates, and
      asserts the 6 widget queries re-fire with the new query string.
    * `Reset filters` button clears all filter params (preserves
      pagination defaults). Tested via vitest.
    * Browser back/forward restores the prior filter state (verified
      in the qa-engineer browser-probe pass, REQ-17).

* **REQ-14**: WHEN the user types in the brand or model autocomplete
  input, THE SYSTEM SHALL debounce by 250 ms and call the matching
  filter-lookup endpoint (REQ-1 / REQ-2). Model autocomplete is
  DISABLED until at least one brand is selected.
  * **Acceptance**:
    * Debounce uses the existing `useDebouncedValue` hook (already
      shipped per Fleet Overview spec).
    * The model autocomplete input is `disabled` (Chakra `disabled`
      prop) until `brand` array is non-empty; tooltip /
      `aria-disabled` reason: `Select a brand first`.
    * Vitest test asserts the disabled state, asserts no `/models`
      request fires while disabled, and asserts the prefix arg is
      passed correctly after enabling.

* **REQ-15**: WHEN any of the 6 widget fetches is pending, THE SYSTEM
  SHALL render a single Chakra `<Spinner>` per-widget with
  `aria-label="Loading brand & model data"` in place of that widget's
  body. WHEN any widget fetch fails, THE SYSTEM SHALL render a Chakra
  `<Alert>` per widget with the byte-exact text
  `Failed to load brand & model data.` and a Retry button reusing the
  `<DataTable>` retry styling, scoped to that widget.
  * **Acceptance**:
    * The byte-exact aria-label `Loading brand & model data` appears
      on each widget spinner.
    * Alert DOM contains the byte-exact `Failed to load brand & model data.`
    * Retry button click invokes `queryClient.invalidateQueries`
      scoped to that widget's queryKey.
    * Vitest tests for both the loading and error variants.

* **REQ-16**: WHEN `/search` returns `total == 0`, THE SYSTEM SHALL
  replace the `<DataTable>` body with the byte-exact empty-result copy
  `No vehicles match the selected filters.` and the surrounding charts
  SHALL still render with their (also-zeroed) data.
  * **Acceptance**:
    * Empty-result DOM contains the byte-exact string
      `No vehicles match the selected filters.`.
    * Charts render with all-zero buckets where applicable (the
      year-bucket chart still shows the fixed 31 buckets per REQ-5).
    * Vitest test mocks `/search` to return `{items: [], total: 0}`
      and asserts both conditions.

### Browser-probe (qa-engineer, ADR-0020)

* **REQ-17**: WHEN the qa-engineer runs the ADR-0020 browser-probe for
  this spec, THE SYSTEM SHALL be exercised in TWO passes (populated +
  empty) and findings appended to
  `docs/specs/dashboard-brand-model/notes.md`.
  * **Acceptance**:
    * Pass 1 (populated): the probe first runs
      `cd backend && uv run python -m app.modules.vehicles.cli ingest --csv tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`,
      then `make backend-dev` + `make frontend-dev`, signs in with
      the seeded admin, navigates to `/brand-model`, exercises:
      (a) the brand autocomplete (selects ≥1 brand), (b) verifies the
      URL updates, (c) verifies all 6 widget requests return 200,
      (d) clicks `Reset filters` and verifies the URL clears.
    * Pass 2 (empty): truncate `vehicle_snapshots` + `import_log` (or
      use a fresh testcontainer DB), navigate to `/brand-model`,
      assert the byte-exact empty-state copy is visible and that no
      `/stats/*`, `/search`, `/brands`, or `/models` request was
      issued.
    * Findings (screenshots + network log + console log) appended to
      `docs/specs/dashboard-brand-model/notes.md`.

### Tests

* **REQ-18**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass
  the brand-model endpoint test matrix.
  * **Acceptance**:
    * Per endpoint (REQ-1..REQ-8): one happy-path integration test
      with the existing 50-row fixture asserting filter combinations
      reduce the result set as expected.
    * Per endpoint: one empty-DB test asserting
      `404 {"detail": "no snapshots ingested yet"}`.
    * REQ-9 validation matrix: 5 explicit 422 tests
      (year inversion / list >200 / bad status / long prefix / large
      limit).
    * One regression test on `/stats/by-fuel` no-filter path asserting
      backward-compat with fleet-overview-dashboard REQ-3.
    * Fixture path: reuse
      `backend/tests/vehicles/fixtures/sample-stats.csv` if its
      coverage matches; otherwise add a new ≤20-row fixture
      `sample-brand-model.csv` covering ≥3 brands × ≥2 models each, ≥3
      counties, ≥3 fuels, both owner types, both statuses, ≥2 distinct
      years across the 30-year window plus ≥1 row >30 yrs old.

* **REQ-19**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass
  the Brand & Model test matrix.
  * **Acceptance**:
    * One unit test per widget component asserting the correct
      Recharts primitive (or `<DataTable>`) renders with mocked data.
    * Integration test
      `frontend/src/routes/_layout/-brand-model-flow.test.tsx`
      (the `-` prefix is mandatory in `routes/_layout/` so TanStack
      Router does NOT treat it as a route — same convention as Fleet
      Overview's REQ-14) mocks all backend endpoints + `/snapshots/latest`,
      mounts the dashboard with default filters, and asserts header +
      6 widgets render.
    * URL-sync test asserts that selecting a brand multi-select option
      updates the URL with `?brand=<X>` and re-fires the 6 widget
      queries.
    * Empty-state test mocks `/snapshots/latest` to 404 and asserts
      the byte-exact empty-state copy + that no widget fetch was made.
    * Empty-result test mocks `/search` to `total: 0` and asserts the
      byte-exact `No vehicles match the selected filters.` copy.
    * Loading-state test asserts the byte-exact
      `Loading brand & model data` aria-label.
    * Error-state test asserts the byte-exact
      `Failed to load brand & model data.` and that Retry re-invokes
      the per-widget query.

## Non-goals

* **QB-1 generic query builder.** No filter-AST, no per-column UI
  metadata registry, no user-composable result tables. Strictly the 7
  filter dimensions in this spec. Defer to QB-1 (P1, post-MVP).
* **Filter dimensions outside the 7 listed.** No mileage range, no
  body type, no emission standard, no production-country filter, no
  free-text search. Each is a follow-up.
* **Multi-snapshot trend lines / YoY indicators.** Defer to
  `delta-tracker` (same rationale as Fleet Overview).
* **Choropleth maps of LT counties / municipalities.** Separate spec
  (Leaflet + LT geo boundaries).
* **AI-generated insights / natural-language summaries** of the filter
  result. Belongs to AI-2 (`features.md` § AI-2).
* **CSV / PDF / Excel export of the results table.** Separate spec.
* **Per-vehicle detail view** (`/brand-model/<id>`). Per
  `data-ingestion-tp` non-goal — there is no stable per-vehicle PK.
* **Saved filter presets / shareable named queries beyond URL share.**
  Separate UX spec.
* **Drill-down from a chart bar into the filtered subset** (e.g.,
  click a brand bar → set `brand` filter). Defer to a follow-up UX
  pass; v1 ships filter controls only.
* **Server-side caching (Redis) for the new endpoints.** Same
  rationale as Fleet Overview decision 9 — measure first.
* **i18n / Lithuanian translations.** Locked to EN-only in v1.
* **New compound indexes.** Defer until measurements demonstrate need.

## Constraints

* **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16
  (ADR-0001, ADR-0005). Module shape per ADR-0003 — code lands in
  `backend/app/modules/vehicles/{routes,schemas,services,stats}.py`.
  No new module is introduced; the existing `vehicles` module gains
  endpoints + helpers.
* **Auth**: every new endpoint requires `current_active_user`
  (ADR-0007, ADR-0014).
* **Frontend stack**: React 18 + Vite + TS + TanStack Router (typed
  search schema per ADR-0012) + Chakra UI v3 + react-query + Recharts
  (existing dep — DO NOT add a new charting library).
* **No new dependencies**: zero `pyproject.toml` / `package.json`
  additions. The autocomplete uses the existing Chakra primitive set;
  the table is the existing `<DataTable>`.
* **Frozen UI strings** (assert byte-exact in tests): listed in
  Background § Frozen UI strings.
* **Snapshot-default + empty-DB-404 contract** is uniform with
  `data-ingestion-tp` REQ-11 and Fleet Overview REQ-7. Body string
  `{"detail": "no snapshots ingested yet"}` is byte-exact-shared.
* **Pagination**: `/search` reuses `app/core/pagination.py`'s
  cursor-based `Page[T]` + `TableQuery`. Cap is 50 (lower than the
  default 100); attempts to exceed return 422 from the cap validator.
* **Performance & index coverage** (no new compound indexes in v1 —
  defer until measurement justifies). Existing `data-ingestion-tp`
  REQ-2 indexes that cover this spec's filter combinations:

  | Filter dimension | Existing index that covers it |
  |---|---|
  | `snapshot_date` (always present) | `(snapshot_date)` |
  | `region` (`apskritis`) | `(snapshot_date, apskritis_id)` |
  | `fuel` (`degalai`) | `(snapshot_date, degalai_id)` |
  | `owner_type` (`vald_tipas`) | `(snapshot_date, vald_tipas_id)` |
  | `year_from`/`year_to` (`gamybos_metai`) | `(gamybos_metai)` |

  Filters with NO targeted index, expected to be filtered in-memory
  after the snapshot/index-driven prefilter narrows the row set
  sufficiently:

  | Filter dimension | Coverage approach |
  |---|---|
  | `brand` (`marke` text) | Sequential filter post snapshot prefilter. Selectivity in fixture / 2.4M-row snapshot is high (~140 distinct brands) so the prefiltered row set is small. |
  | `model` (`komercinis_pav` text) | Same — selectivity is even higher (~3000+ distinct models). Always combined with `brand` in normal UX. |
  | `status` (`dae_statusas`) | Only 2 distinct values; planner picks the cheaper path naturally. |

  Target: p95 ≤500 ms on 2.4M rows for any single-filter query and
  ≤1 s for any 7-filter combination. If real-world measurement
  contradicts this assumption, follow up with a separate spec adding
  compound indexes (likely
  `(snapshot_date, marke)` and `(snapshot_date, marke, komercinis_pav)`).
* **GET-only contract** for filter endpoints. URLs MUST stay under 4 KB
  in worst-case (200-value list × 8 dimensions × ~10 chars each ≈
  16 KB worst-theoretical, but realistic UX caps at ~5–20 values per
  dimension which sits well under 1 KB). The 200-value-per-list cap in
  REQ-9 enforces the upper bound.
* **Gate**: `make check` (backend + frontend) MUST be green before any
  task flips to ✅. Browser-probe (REQ-17) is qa-engineer per ADR-0020
  and is NOT a `/loop` gate (per ADR-0002).
* **Empty-DB**: dashboard MUST render against an empty DB (the same
  invariant Fleet Overview asserts).

## Open questions

All resolved 2026-04-27 against the schema (`docs/findings.md`),
features backlog (`docs/features.md` § DB-2 / § QB-1), and the
established patterns in `data-ingestion-tp` and
`fleet-overview-dashboard`.

## References

* `docs/scope.md` — contract scope (frozen)
* `docs/features.md` § DB-2 (P0) — Brand & Model backlog entry
* `docs/features.md` § QB-1 (P1) — generic query builder boundary
* `docs/findings.md` — frozen 69-column TP schema; columns referenced
  by this spec: `MARKE`, `KOMERCINIS_PAV`, `GAMYBOS_METAI`, `DEGALAI`,
  `APSKRITIS`, `VALD_TIPAS`, `DAE_STATUSAS`, `RIDA`
* `docs/specs/data-ingestion-tp/spec.md` — REQ-2 (existing indexes),
  REQ-8 (cursor-pagination contract), REQ-11
  (`resolve_snapshot_date` + `/snapshots/latest`)
* `docs/specs/fleet-overview-dashboard/spec.md` — empty-DB-404
  contract, frozen-strings convention, two-pass browser-probe pattern
* `frontend/src/components/DataTable/` — primitive reused for the
  results table (REQ-8, REQ-12)
* `frontend/src/components/Common/` — sidebar layout extended in
  REQ-10
* `backend/app/core/pagination.py` — cursor `Page[T]` envelope reused
  by REQ-8
* `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005`
  (uv), `0006` (gate aggregation), `0007` (auth), `0012`
  (TanStack Router), `0014` (Argon2), `0020` (browser-probe)

## Change log

* 2026-04-27 — initial draft (19 REQs, 0 open questions). 8 backend
  endpoints (2 lookup + 5 filter-aware aggregates + 1 paginated
  search), Brand & Model React route at `/brand-model` with 6 widgets
  (5 Recharts + `<DataTable>`), URL-synced filter state via TanStack
  Router typed search schema, byte-exact frozen UI strings,
  empty-DB / empty-result graceful rendering, two-pass qa-engineer
  browser-probe. All major business / scaffolding decisions
  pre-resolved per the `/spec` brief; QB-1 boundary documented in
  Background; per-filter index coverage matrix documented in
  Constraints.

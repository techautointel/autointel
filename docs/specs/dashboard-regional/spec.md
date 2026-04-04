# Spec: Regional Distribution Dashboard

> **Slug:** `dashboard-regional`  **Priority:** P0  **Source:** `docs/features.md` § DB-3

## Background

Second user-facing analytics surface in the platform: a **Regional
Distribution** dashboard answering geographic Level-1 product questions
("where is my market?") for the Lithuanian vehicle fleet. It complements
`fleet-overview-dashboard` (single-page totals across the whole country) by
slicing the same `vehicle_snapshots` data along the **county (`APSKRITIS`,
10 buckets)** and **municipality (`SAVIVALDYBE`, 60 buckets)** axes, with a
UI-level granularity toggle.

This is the **second consumer of the `data-ingestion-tp` schema** and reuses
all the conventions already locked in by `fleet-overview-dashboard`
(snapshot-default, 404-empty-state, byte-exact UI strings, Recharts only for
non-map widgets, `current_active_user` auth, EN-only).

### Data this dashboard reads

The same `vehicle_snapshots` schema (77 cols, 13 lookup tables, indexes from
`data-ingestion-tp` REQ-2) used by `fleet-overview-dashboard`. Specifically:
`APSKRITIS` (10 LT counties), `SAVIVALDYBE` (60 LT municipalities), `MARKE`
(make), `VALD_TIPAS` (Fizinis vs Juridinis), and the materialized
`vehicle_age_years` derived column (`data-ingestion-tp` REQ-1).

### Pre-resolved business decisions (do NOT re-litigate)

1. **EN-only**, no i18n. Hardcoded English strings throughout.
2. **Default granularity:** **county** (`APSKRITIS`, 10 buckets). The
   municipality (`SAVIVALDYBE`, 60 buckets) view is reachable via a UI toggle
   and the URL search param `?granularity=municipality`.
3. **Drill-down behaviour:** clicking a region in any chart (bar **or map**)
   sets URL search param `?region=<code>` and filters all OTHER widgets on
   the dashboard to that region. Clearing the filter returns to the
   all-regions view.
4. **Urban-classification table is hardcoded** in
   `backend/app/modules/vehicles/services.py` as a **5-entry** `frozenset`
   named `URBAN_MUNICIPALITIES` containing exactly these 5 city-municipalities
   (verbatim, in this order):
   `Vilniaus m. sav.`, `Kauno m. sav.`, `Klaipėdos m. sav.`,
   `Šiaulių m. sav.`, `Panevėžio m. sav.` → urban; everything else → rural.
   No new lookup table; no DB migration. The canonical content is
   re-stated under Constraints.
5. **Snapshot-default + 404 empty-state** matches `fleet-overview-dashboard`.
6. **Auth:** `current_active_user` on every endpoint (ADR-0007).
7. **Charting:** **Recharts** for the bar / donut / ranking widgets;
   **Leaflet + react-leaflet** for the choropleth map widget (locked in
   2026-04-27 — see Change log).
8. **Sidebar entry:** new entry **"Regional Distribution"** below the
   existing "Fleet Overview" entry, target route `/regional`. The legacy
   placeholder entry **"Regions" → `/regions`** is REMOVED in the same
   task; after this spec ships, the new `/regional` entry is the only
   regional sidebar link (see Constraints + REQ-7).
9. **Municipality bar chart layout:** with 60 buckets, the by-region bar
   chart MUST use a **horizontal layout** (regions on Y axis) inside a
   **scrollable container** (max-height ~600px, overflow-y auto). The
   10-county view uses a vertical bar layout. This is a UI-level switch on
   the same chart component.
10. **Top brands:** "Top 10 by count", computed server-side per region.
11. **`Nuasmeninta` records:** pass-through, same as
    `fleet-overview-dashboard` business decision 3. They will appear in
    by-region counts and in the top-brands chart as a `Nuasmeninta` brand
    bucket — that is intended.
12. **Choropleth map (v1):** Leaflet + react-leaflet + OpenStreetMap raster
    tiles + vendored LT GeoJSON files. The map IS a v1 deliverable
    (REQ-17..REQ-19). Dependency additions human-approved 2026-04-27.

### Pre-resolved technical scaffolding (already shipped)

- Backend module shape per ADR-0003 — `backend/app/modules/vehicles/`.
- `services.resolve_snapshot_date` helper from `data-ingestion-tp` REQ-11.
- Frontend: React 18 + Vite + TS + TanStack Router + Chakra UI v3 +
  react-query + Recharts. `<DataTable>` retry-button styling reused.
- Auth dependency `current_active_user` per `fleet-overview-dashboard`
  precedent.

### Frozen UI strings (assert byte-exact in tests)

- Page header pattern: `Regional distribution — data as of {snapshot_date}`
  (ISO `YYYY-MM-DD`).
- Granularity toggle labels: `County` and `Municipality`.
- Empty state: `No vehicle data has been imported yet. Contact your administrator.`
  (reused from `fleet-overview-dashboard`)
- Loading aria-label: `Loading regional distribution data`
- Error: `Failed to load regional distribution data.`
- Region-filter chip: `Filtered to: {region_code} — Clear`
- Urban/rural donut legend: `Urban` and `Rural`.
- Owner-type ranking title: `Corporate fleet concentration (% legal-entity owners)`
- Avg age ranking title: `Average vehicle age (years)`
- Top-brands chart title pattern: `Top 10 brands in {region_code}`
- **OSM tile attribution (byte-exact, rendered as HTML inside the Leaflet
  attribution control):**
  `© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors`
- **Map data credit (byte-exact, rendered as a small caption below the map,
  in addition to the OSM tile attribution):**
  `Map data © AlgimantasZilinskas/Lithuania-GeoJSON (CC BY 4.0)`

### Browser-probe caveat (ADR-0020)

DB is currently empty. The qa-engineer browser-probe MUST run in TWO passes
identical in shape to `fleet-overview-dashboard` REQ-15:

- **Pass 1 (populated):** ingest the existing `tests/fixtures/sample-50.csv`
  fixture via the CLI, navigate to `/regional`, exercise the granularity
  toggle, the drill-down click (on both the bar chart AND the map), capture
  screenshots / console / network. Map-specific assertions: see REQ-19.
- **Pass 2 (empty):** truncate snapshots, navigate to `/regional`, assert the
  byte-exact empty-state copy and that NO `/stats/region/*` requests fire.

## Summary

Add 3 aggregate-statistic endpoints to `backend/app/modules/vehicles/` and a
new Regional Distribution React route at `/regional`. The dashboard renders a
header strip with the latest-snapshot date, a granularity toggle
(County / Municipality), an optional region-filter chip, and **6 widgets**:
a Leaflet choropleth map of LT counties or municipalities, vehicle count by
region (bar, layout adapts to granularity), top brands per selected region,
urban-vs-rural donut, corporate-concentration ranking, average-age ranking.
Drill-down click on the map polygon OR a bar sets `?region=<code>` and
filters all widgets.

## Requirements (EARS-lite)

### Backend — aggregate stats endpoints

All endpoints below:

- live under `backend/app/modules/vehicles/routes.py` and follow the existing
  module shape (ADR-0003);
- require `current_active_user` auth;
- accept an optional `snapshot_date=YYYY-MM-DD` query param and default to
  the latest snapshot via `services.resolve_snapshot_date`
  (`data-ingestion-tp` REQ-11);
- return `404 {"detail": "no snapshots ingested yet"}` when no snapshot
  exists AND no explicit `snapshot_date` was provided;
- compute the aggregate via a single SQL `GROUP BY` query against
  `vehicle_snapshots` (no materialized views, no Redis caching in v1 —
  same rationale as `fleet-overview-dashboard`);
- include `snapshot_date` in the response body.

- **REQ-1**: WHEN a client calls
  `GET /api/v1/vehicles/stats/regional/by-region?granularity=county`,
  THE SYSTEM SHALL return per-`APSKRITIS` counts sorted desc.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "granularity": "county",
      "items": [{"region_code": str, "region_description_en": str | null,
      "count": int}, ...] }`, sorted by `count` desc.
    - At most 10 region buckets + an `Unknown` bucket only when rows have
      NULL `apskritis_id`.
    - Integration test against the fixture asserts every county code in
      the fixture appears with the correct count.

- **REQ-2**: WHEN a client calls
  `GET /api/v1/vehicles/stats/regional/by-region?granularity=municipality`,
  THE SYSTEM SHALL return per-`SAVIVALDYBE` counts sorted desc.
  - **Acceptance**:
    - Response shape identical to REQ-1 with `"granularity":
      "municipality"`. `region_code` is the LT municipality name as stored
      in the lookup table (e.g. `Vilniaus m. sav.`).
    - At most 60 buckets + an `Unknown` bucket only when present.
    - Integration test asserts every municipality in the fixture appears.
    - Invalid `granularity` values return `422` (FastAPI/pydantic literal
      validation; allowed values are `county` and `municipality`).

- **REQ-3**: WHEN a client calls
  `GET /api/v1/vehicles/stats/region/{region_code}/brands`,
  THE SYSTEM SHALL return the top 10 `MARKE` values within that region by
  count desc, with the granularity inferred from `region_code`'s presence in
  the `apskritis` vs `savivaldybe` lookup tables.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "region_code": str,
      "granularity": "county"|"municipality",
      "items": [{"marke": str, "count": int}, ...] }`, sorted by `count`
      desc, ≤10 items.
    - Unknown `region_code` (not present in either lookup) returns
      `404 {"detail": "region not found"}`.
    - Ambiguous `region_code` (somehow present in both lookups) is treated
      as a county; document this precedence in the docstring.
    - `Nuasmeninta` rows are included as a `Nuasmeninta` brand bucket if
      they fall in the top 10 — pass-through, no special handling.
    - Integration test against the fixture asserts the top-brand list for
      a known county.

- **REQ-4**: WHEN a client calls
  `GET /api/v1/vehicles/stats/region/{region_code}/composition`,
  THE SYSTEM SHALL return the urban/rural split, owner-type split, and
  average vehicle age for that region.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "region_code": str,
      "granularity": "county"|"municipality",
      "urban_rural": {"urban": int, "rural": int},
      "owner_type": {"fizinis": int, "juridinis": int, "unknown": int},
      "avg_vehicle_age_years": float | null }`.
    - **Urban** = vehicles whose holder municipality is a member of the
      5-entry `URBAN_MUNICIPALITIES` frozenset (decision 4 + Constraints);
      **rural** = everything else. For a county region, urban = sum across
      the urban municipalities that fall inside that county.
    - `avg_vehicle_age_years` is `AVG(vehicle_age_years)` over rows with
      non-NULL `vehicle_age_years`; returns `null` if no such rows exist.
    - `unknown` owner-type bucket appears only when rows with NULL
      `vald_tipas_id` exist.
    - Integration test asserts urban/rural counts for at least 1 urban and
      1 rural region in the fixture.
    - Unit test on `URBAN_MUNICIPALITIES` asserts
      `len(URBAN_MUNICIPALITIES) == 5` AND that membership matches the
      canonical 5-entry list verbatim (no off-by-one drift, no extra or
      missing entries).

- **REQ-5**: WHEN a client calls
  `GET /api/v1/vehicles/stats/regional/composition?granularity=county|municipality`,
  THE SYSTEM SHALL return the corporate-concentration percentage and average
  vehicle age for **every** region in one query, supporting the two ranking
  bar charts without N+1 fan-out.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "granularity": "county"|"municipality",
      "items": [{"region_code": str, "region_description_en": str | null,
      "total": int, "juridinis": int,
      "juridinis_pct": float, "avg_vehicle_age_years": float | null}, ...] }`.
    - `juridinis_pct = juridinis / total` rounded to 4 decimals
      (0.0–1.0). When `total == 0`, `juridinis_pct = 0.0`.
    - Items are returned in `region_code` ascending order; the client
      sorts client-side for the ranking display.
    - Single SQL `GROUP BY region_code` with conditional aggregates
      (`SUM(CASE WHEN ... THEN 1 ELSE 0 END)` and
      `AVG(vehicle_age_years)`).
    - Integration test asserts the `juridinis_pct` math for ≥2 regions.

- **REQ-6**: WHEN any of the 4 stats endpoints in REQ-1..REQ-5 is called
  against an empty DB without an explicit `snapshot_date`, THE SYSTEM SHALL
  return `404 {"detail": "no snapshots ingested yet"}`.
  - **Acceptance**:
    - Behaviour matches `fleet-overview-dashboard` REQ-7. The frontend
      uses `/snapshots/latest` (already shipped) as the empty-state
      gate and DOES NOT fan out the regional fetches on 404.
    - One empty-DB integration test per endpoint.

### Frontend — Regional Distribution route

- **REQ-7**: WHEN an authenticated user navigates to `/regional`, THE
  SYSTEM SHALL render the Regional Distribution dashboard at
  `frontend/src/routes/_layout/regional.tsx`, with a sidebar entry labelled
  `Regional Distribution` linking to `/regional`, AND the legacy placeholder
  sidebar entry `Regions → /regions` MUST be removed in the same task.
  - **Acceptance**:
    - New route file `frontend/src/routes/_layout/regional.tsx` exists and
      is registered by TanStack Router (`routeTree.gen.ts` regenerated).
    - Sidebar adds a new entry **"Regional Distribution"** below
      **"Fleet Overview"** linking to `/regional`. The "Fleet Overview"
      entry and its `/` target are unchanged.
    - The previous `Regions → /regions` placeholder sidebar entry is
      REMOVED (the file no longer contains a link to `/regions`). The new
      `Regional Distribution → /regional` entry is the only regional
      sidebar link after this spec ships.
    - Any sidebar-content unit test asserts BOTH the presence of
      `/regional` AND the absence of `/regions` in the sidebar markup.
    - `make check-frontend` passes (eslint + prettier --check + tsc + knip
      + vitest).

- **REQ-8**: WHEN the Regional Distribution route mounts, THE SYSTEM SHALL
  fetch `/snapshots/latest` first; on 404 it renders the empty state and
  DOES NOT fan out the regional stats fetches.
  - **Acceptance**:
    - Empty-state DOM contains the byte-exact string
      `No vehicle data has been imported yet. Contact your administrator.`
    - No network request to `/api/v1/vehicles/stats/regional/by-region*` or
      `/api/v1/vehicles/stats/region/*` is observed when
      `/snapshots/latest` returns 404 (assert via mocked fetch / msw).

- **REQ-9**: WHEN `/snapshots/latest` returns 200, THE SYSTEM SHALL fan
  out parallel react-query queries for the by-region count
  (REQ-1 or REQ-2 by current granularity) and the by-region composition
  (REQ-5), and render the page layout: header strip, granularity toggle,
  filter chip (when active), and the **6 widgets** (choropleth map, count
  bar, urban/rural donut, corporate-concentration ranking, avg-age ranking,
  top-brands).
  - **Acceptance**:
    - Header strip text byte-exact:
      `Regional distribution — data as of <YYYY-MM-DD>`.
    - Granularity toggle uses the byte-exact labels `County` and
      `Municipality`. The active value is reflected in the URL search
      param `?granularity=county|municipality`. Default is `county` when
      param is absent.
    - All 5 non-map widgets are separate components under
      `frontend/src/components/RegionalDistribution/`, each with a unit
      test asserting the correct Recharts primitive and data wiring.
    - The choropleth map component lives under
      `frontend/src/components/Regional/` (see REQ-17) and shares the
      same by-region count data feed as the bar chart.

- **REQ-10**: WHEN the user toggles granularity from `county` (10 buckets,
  vertical bar) to `municipality` (60 buckets, horizontal bar), THE SYSTEM
  SHALL update the URL search param, refetch the by-region count + the
  composition endpoint with the new granularity, re-layout the by-region
  chart, AND swap the choropleth map's GeoJSON layer + data binding.
  - **Acceptance**:
    - The by-region chart component receives `granularity` as a prop and
      switches Recharts layout from vertical (10 buckets) to horizontal
      (60 buckets) inside a scrollable container with `max-height: 600px;
      overflow-y: auto`.
    - URL search param `?granularity=` updates without a full page reload.
    - The choropleth map (REQ-17) swaps from `lt-counties.geojson` to
      `lt-municipalities.geojson` (or vice-versa) and rebinds counts from
      the by-region endpoint accordingly.
    - Vitest test mounts the page with `?granularity=municipality`,
      asserts the horizontal-layout class/data attribute on the chart,
      and asserts the network calls hit the municipality endpoints.

- **REQ-11**: WHEN the user clicks a region bar in any chart OR a region
  polygon on the choropleth map, THE SYSTEM SHALL set URL search param
  `?region=<code>`, render a filter chip
  `Filtered to: {region_code} — Clear`, fetch the top-brands and per-region
  composition endpoints for that region, and visually highlight the
  selected bar / polygon.
  - **Acceptance**:
    - URL search param `?region=<code>` is set on click; clicking the
      `Clear` link in the chip removes the param and unselects.
    - The top-brands widget title becomes byte-exact
      `Top 10 brands in {region_code}` and renders the Recharts bar chart
      from REQ-3's response.
    - The urban/rural donut, when a region is selected, shows that
      region's `urban_rural` split from REQ-4. When no region is selected,
      it shows the country-wide split (sum across all regions from REQ-5).
    - Vitest test simulates a bar click and asserts URL state, chip text,
      and the top-brands fetch URL.

- **REQ-12**: WHEN any of the regional fetches is pending, THE SYSTEM
  SHALL render a single Chakra `<Spinner>` with byte-exact aria-label
  `Loading regional distribution data` in place of the widget grid; the
  header strip and toggle still render.
  - **Acceptance**:
    - Vitest test mounts with mocked-pending fetches and asserts the
      spinner + byte-exact aria-label.

- **REQ-13**: WHEN any of the regional fetches fails, THE SYSTEM SHALL
  render a Chakra `<Alert>` with byte-exact text
  `Failed to load regional distribution data.` and a Retry button that
  re-fires the failed queries (reusing the `<DataTable>` retry-button
  styling).
  - **Acceptance**:
    - Vitest test asserts the byte-exact alert copy and that Retry
      invokes `queryClient.invalidateQueries({ queryKey: ['vehicles',
      'regional'] })` (or equivalent), causing the failed queries to
      refetch.

### Tests

- **REQ-14**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  regional-stats endpoint test matrix.
  - **Acceptance**:
    - Integration tests (one per endpoint REQ-1..REQ-5) ingest a
      hand-crafted fixture spanning ≥2 counties, ≥3 municipalities (≥1
      urban, ≥2 rural), ≥3 brands, both owner types, and ≥3 distinct
      `vehicle_age_years` values.
    - Empty-DB tests (one per endpoint) assert
      `404 {"detail": "no snapshots ingested yet"}`.
    - The fixture lives at
      `backend/tests/vehicles/fixtures/sample-regional.csv` (≤15 rows)
      and is loaded via the existing testcontainer fixture pattern
      (`Base.metadata.create_all`, NOT alembic). May reuse / extend
      `sample-stats.csv` if rows align.

- **REQ-15**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the
  Regional Distribution test matrix.
  - **Acceptance**:
    - One unit test per widget component asserts the expected Recharts
      primitive and data-shape.
    - Integration test
      `frontend/src/routes/_layout/-regional-flow.test.tsx` (the `-`
      prefix is mandatory in `routes/_layout/` so TanStack Router does
      NOT treat it as a route) mocks all regional fetches +
      `/snapshots/latest`, mounts the dashboard, and asserts header +
      toggle + all 6 widgets + drill-down click flow + granularity-toggle
      flow.
    - Empty-state test mocks `/snapshots/latest` to 404 and asserts
      byte-exact empty-state copy + no `/stats/regional/by-region*` or
      `/stats/region/*` request was made.
    - Loading-state test asserts the byte-exact
      `Loading regional distribution data` aria-label.
    - Error-state test asserts the byte-exact
      `Failed to load regional distribution data.` and Retry behaviour.
    - Sidebar-content test asserts that the sidebar markup contains a
      link to `/regional` AND does NOT contain any link to `/regions`
      (the legacy placeholder is gone).

### Browser-probe (qa-engineer, ADR-0020)

- **REQ-16**: WHEN the qa-engineer runs the ADR-0020 browser-probe for this
  spec, THE SYSTEM SHALL be exercised in TWO passes (populated + empty) and
  findings appended to `docs/specs/dashboard-regional/notes.md`.
  - **Acceptance**:
    - Pass 1 (populated): ingest the existing `sample-50.csv` fixture via
      the CLI, run `make backend-dev` + `make frontend-dev`, sign in,
      navigate to `/regional`, capture: header strip, county-granularity
      bar chart, toggle to municipality (assert horizontal layout +
      scroll container), click a region bar (assert URL `?region=<code>`
      + chip + top-brands chart), click a region polygon on the map
      (same drill-down outcome), Clear the chip, no console errors,
      all regional `/api/v1/vehicles/stats/*` requests returned 200.
      **Map-specific assertions (in addition to the above):**
      - Map container element renders with non-zero width/height.
      - Leaflet emits at least one `<path>` (county) or `<svg>` element
        with the choropleth fill, i.e. polygon paths are present in the
        DOM (Leaflet uses SVG by default; canvas would be a regression).
      - At least one OSM tile network request to
        `https://*.tile.openstreetmap.org/*` returned `200`.
      - The OSM attribution string and the Map data credit are visible
        in the DOM, byte-exact (see Frozen UI strings).
      - **No** browser console errors or warnings originating from
        `leaflet` or `react-leaflet`.
    - Pass 2 (empty): truncate `vehicle_snapshots` + `import_log` (or use
      a fresh testcontainer DB), navigate to `/regional`, assert the
      byte-exact empty-state copy and that NO `/stats/regional/by-region*` or
      `/stats/region/*` requests were issued. Map MUST NOT mount in
      Pass 2 (because the empty-state branch short-circuits before any
      widget renders).
    - Findings (screenshots + network + console) appended to
      `docs/specs/dashboard-regional/notes.md`.

### Choropleth map (Leaflet, v1)

- **REQ-17**: WHEN the Regional Distribution route mounts with
  `/snapshots/latest` returning 200, THE SYSTEM SHALL render a
  `<RegionalMap>` component at `frontend/src/components/Regional/RegionalMap.tsx`
  that displays a Leaflet map of Lithuania with a choropleth layer fed by
  the by-region endpoint (REQ-1 or REQ-2 depending on granularity).
  - **Acceptance**:
    - File exists at `frontend/src/components/Regional/RegionalMap.tsx`
      and is imported by `frontend/src/routes/_layout/regional.tsx`.
    - The component composes react-leaflet primitives `MapContainer`,
      `TileLayer`, and `GeoJSON` (no other react-leaflet primitives in
      v1; no clustering plugins, no marker plugins).
    - `TileLayer` `url` prop is byte-exact
      `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png` and
      `attribution` prop is byte-exact
      `© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors`.
    - `GeoJSON` `data` prop is the vendored `lt-counties.geojson` when
      granularity is `county` and `lt-municipalities.geojson` when
      granularity is `municipality` (imported via Vite's asset pipeline
      from `frontend/src/assets/geo/`, see REQ-18).
    - Each polygon's fill colour is determined by the count returned
      from the by-region endpoint, joined to the GeoJSON `Feature` by a
      stable property (e.g. `feature.properties.code` or `name` — the
      planner picks the join key based on the chosen GeoJSON source's
      schema and documents it in `design.md`).
    - Clicking a polygon sets URL search param `?region=<code>`,
      identical to the bar-chart drill-down (REQ-11). The selected
      polygon receives a visually distinct stroke / weight.
    - A small caption below the map renders byte-exact
      `Map data © AlgimantasZilinskas/Lithuania-GeoJSON (CC BY 4.0)`.
    - **Vitest test:** mock react-leaflet's `MapContainer`, `TileLayer`,
      and `GeoJSON` (jsdom does NOT render Leaflet tiles or SVG paths
      meaningfully); assert that
      (a) `TileLayer` is rendered with the byte-exact `url` and
      `attribution` props,
      (b) `GeoJSON` is rendered with the correct `data` prop for the
      current granularity,
      (c) `GeoJSON` receives an `onEachFeature` (or equivalent) handler
      and that simulating a click invokes the drill-down (URL update),
      (d) the byte-exact map-data credit caption is present in the DOM.

- **REQ-18**: WHEN the Regional Distribution dashboard ships, THE SYSTEM
  SHALL include vendored LT GeoJSON files at the repo paths below, each
  parseable as a valid `FeatureCollection` and ≤200 KB on disk.
  - **Acceptance**:
    - File `frontend/src/assets/geo/lt-counties.geojson` exists,
      file size ≤200 KB, parses as a GeoJSON `FeatureCollection`, and
      contains exactly 10 features (one per LT county).
    - File `frontend/src/assets/geo/lt-municipalities.geojson` exists,
      file size ≤200 KB (topology-simplified if necessary to fit),
      parses as a GeoJSON `FeatureCollection`, and contains exactly 60
      features (one per LT municipality).
    - Each feature's properties include a stable identifier that joins
      to the `region_code` returned by REQ-1 / REQ-2 (county code OR
      `SAVIVALDYBE` name as stored in the lookup table). The exact
      property name is documented in `design.md`.
    - Source: **AlgimantasZilinskas/Lithuania-GeoJSON** (CC BY 4.0,
      GitHub-hosted; primary recommendation). If a polygon-mismatch or
      naming issue forces a fallback, Natural Earth's Lithuania subset
      is the secondary choice — public domain but coarser geometry,
      which the implementer must call out in `design.md` and reflect in
      the map-data credit caption.
    - Files are committed to the repo (NOT fetched at runtime) and
      imported via Vite's asset pipeline; no runtime network call to
      GitHub or any geoportal.
    - Implementer task: surface the source-and-vendor work as an
      explicit step in `tasks.md` (file size verification, license
      attribution, FeatureCollection validation).

- **REQ-19**: WHEN the qa-engineer browser-probe Pass 1 runs (REQ-16),
  the choropleth map MUST satisfy the map-specific assertions: SVG path
  elements are present, OSM tile requests succeed (HTTP 200), no
  Leaflet/react-leaflet console errors, and both attributions are
  visible. (Restated here for symmetry with REQ-17/REQ-18; the canonical
  acceptance bullets live under REQ-16 Pass 1.)
  - **Acceptance**:
    - As specified under REQ-16 Pass 1 "Map-specific assertions".

## Non-goals

- **Map plugins beyond `MapContainer` / `TileLayer` / `GeoJSON`** — no
  marker clustering, no heatmaps, no draw plugins, no leaflet.markercluster,
  no `react-leaflet-cluster`. The bundle-size budget (see Constraints)
  forbids them in v1.
- **Non-OSM tile providers** — Mapbox, MapTiler, Stadia, etc. all require
  API keys or paid tiers; explicitly out of v1.
- **Runtime fetching of GeoJSON** — the polygons are vendored at build
  time per REQ-18.
- **AI-generated insights / natural-language regional summaries** — that's
  AI-2 (`ai-insights`).
- **Full filter UI from DB-2** (brand, model, year, fuel) — DB-2 / QB-1.
  This dashboard's only filter is the region drill-down chip.
- **CSV / PDF export** of regional tables — separate spec.
- **Multi-snapshot regional trend lines / YoY** — `delta-tracker`, same
  rationale as `fleet-overview-dashboard`.
- **Materialized urban-classification table** in the DB. The 5 urban
  municipalities are hardcoded in `services.py` per business decision 4.
- **Custom urban-classification overrides** by user / admin — out of scope.
- **i18n / Lithuanian translations** — locked to EN-only for v1.
- **Redis caching for the regional stats endpoints** — deferred. Same
  rationale as `fleet-overview-dashboard`: Postgres `GROUP BY` over 2.4M
  rows with the existing indexes from `data-ingestion-tp` REQ-2 is <1s; no
  measured latency justifies caching yet.
- **Materialized views** — same rationale.
- **Drill-down deeper than a single region selection** (e.g. county →
  municipality cascade) — out of scope for v1; the toggle is independent
  of the region filter.
- **react-leaflet 5.x upgrade** — 5.x requires React 19; we are on 18.2.
  Pin to `react-leaflet ^4.2.1` and DO NOT bump.
- **A `/regions` route** — there is no `/regions` route in the frontend
  after this spec. The legacy placeholder sidebar entry that pointed at
  `/regions` is removed; only `/regional` exists.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001,
  ADR-0005). Module shape per ADR-0003 — code lands in
  `backend/app/modules/vehicles/{routes,schemas,services}.py`.
- **Auth**: every stats endpoint requires `current_active_user` (ADR-0007,
  ADR-0014).
- **Frontend stack**: React 18 + Vite + TS + TanStack Router + Chakra UI v3
  + react-query + Recharts + **Leaflet + react-leaflet** (the map deps are
  human-approved; see callout below). DO NOT add a new charting library
  beyond Recharts. DO NOT add map plugins beyond the three react-leaflet
  primitives listed in REQ-17.

> **Human-approved 2026-04-27** — the following frontend dependency
> additions are authorised for this spec only and constitute the entire
> map-related dep delta. The planner MUST NOT add other map libraries.
>
> - `leaflet ^1.9.4` (runtime; ~42 KB gzipped JS + ~14 KB gzipped CSS)
> - `react-leaflet ^4.2.1` (runtime; ~5 KB gzipped; peer-dep React 18 —
>   compatible with our React 18.2; **DO NOT** bump to 5.x, which requires
>   React 19)
> - `@types/leaflet ^1.9` (devDependency; types only)
>
> Combined bundle-size impact on the `/regional` route: **~60 KB gzipped
> added**. This is a frozen budget — no additional map plugins or
> alternate map libraries may be added without a follow-up spec / refine.

- **Performance**: each stats endpoint MUST execute as a single `GROUP BY`
  query against `vehicle_snapshots` using existing indexes from
  `data-ingestion-tp` REQ-2. Target wall-time at 2.4M rows: <1s p95 on
  local Postgres, matching `fleet-overview-dashboard`.
- **Snapshot-default**: every endpoint reuses
  `services.resolve_snapshot_date` per `data-ingestion-tp` REQ-11.
- **Empty-DB**: dashboard MUST render against an empty DB (and the map
  MUST NOT mount in the empty-state branch).
- **Frozen UI strings** — see "Frozen UI strings" subsection above.
  Every byte-exact string is asserted in vitest tests, including the
  OSM attribution and the Map data credit.
- **Gate**: `make check` MUST be green before any task flips to ✅.
  Browser-probe (REQ-16, REQ-19) is run by qa-engineer per ADR-0020 and is
  NOT a `/loop` gate (per ADR-0002).
- **URL contract**: route is `/regional`. Search params: `granularity`
  (`county` | `municipality`, default `county`) and optional
  `region` (the selected region code).
- **Hardcoded urban classification (canonical, frozen):** lives only in
  `backend/app/modules/vehicles/services.py` as a module-level **5-entry**
  `frozenset` named `URBAN_MUNICIPALITIES`. Canonical content (verbatim,
  exactly these 5 strings — no more, no fewer):
  1. `Vilniaus m. sav.`
  2. `Kauno m. sav.`
  3. `Klaipėdos m. sav.`
  4. `Šiaulių m. sav.`
  5. `Panevėžio m. sav.`

  A unit test MUST assert `len(URBAN_MUNICIPALITIES) == 5` AND assert
  membership matches this canonical list verbatim (set-equality check —
  no off-by-one drift, no extra or missing entries). REQ-4 acceptance
  re-states this assertion.
- **Sidebar contract (frozen):** there is no `/regions` route in the
  frontend after this spec — only `/regional`. The legacy `Regions →
  /regions` placeholder is removed in the same task that adds the new
  `Regional Distribution → /regional` entry, to avoid a transient state
  where both exist. Any sidebar-content test asserts the presence of
  `/regional` AND the absence of `/regions`.
- **Map tile provider (frozen):** OpenStreetMap raster tiles via
  `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`. No API key. No
  paid tier. Attribution string asserted byte-exact in the vitest test
  for `<RegionalMap>` and in the qa-engineer Pass 1 DOM check.
- **GeoJSON vendoring (frozen):** files at
  `frontend/src/assets/geo/lt-counties.geojson` and
  `frontend/src/assets/geo/lt-municipalities.geojson`, committed to the
  repo, imported via Vite asset pipeline, ≤200 KB each, valid
  `FeatureCollection`, exactly 10 / 60 features respectively. Primary
  source recommendation: AlgimantasZilinskas/Lithuania-GeoJSON
  (CC BY 4.0). Fallback: Natural Earth subset (public domain, coarser).
- **Vitest map testing strategy (frozen):** mock react-leaflet's
  `MapContainer`, `TileLayer`, and `GeoJSON` because jsdom does not
  meaningfully render Leaflet tiles or SVG paths. Assert prop-wiring and
  click-handler invocation, not visual output. Visual assertions belong
  to the qa-engineer browser-probe (REQ-16, REQ-19).

## Open questions

_(none — all questions resolved 2026-04-27; see Pre-resolved decisions
and Constraints.)_

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DB-3 — Regional Distribution backlog entry (P0)
- `docs/findings.md` — frozen 69-column TP schema, esp. `APSKRITIS`,
  `SAVIVALDYBE`, `MARKE`, `VALD_TIPAS`, `vehicle_age_years`
- `docs/specs/fleet-overview-dashboard/spec.md` — sibling spec; this spec
  inherits its conventions for snapshot-default, 404 empty-state,
  byte-exact UI strings, Recharts, Chakra Spinner/Alert, retry button
  styling, and qa-engineer browser-probe shape
- `docs/specs/data-ingestion-tp/spec.md` — REQ-1 (`vehicle_age_years`),
  REQ-2 (indexes), REQ-11 (snapshot-default), REQ-13 (identity columns)
- `docs/specs/table-foundation/spec.md` — `<DataTable>` retry-button
  styling reused in REQ-13
- `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005` (uv),
  `0006` (gate aggregation), `0007` (auth), `0012` (TanStack Router),
  `0014` (Argon2), `0020` (browser-probe)
- `CLAUDE.md` § "Autonomous loop safety" — human-gated rules for
  dependency additions (the Leaflet trio was approved per this rule on
  2026-04-27)
- Leaflet docs: https://leafletjs.com/
- react-leaflet docs (v4): https://react-leaflet.js.org/
- OSM tile usage policy: https://operations.osmfoundation.org/policies/tiles/
- AlgimantasZilinskas/Lithuania-GeoJSON:
  https://github.com/AlgimantasZilinskas/Lithuania-GeoJSON

## Change log

- 2026-04-27 — initial draft. 16 REQs covering both granularities (county
  default, municipality toggle), 5 widgets (by-region bar with
  layout-switch, top-brands per region, urban/rural donut, corporate
  concentration ranking, avg-age ranking), drill-down via URL
  `?region=<code>`, snapshot-default + 404 empty-state inherited from
  `fleet-overview-dashboard`, byte-exact frozen UI strings, two-pass
  qa-engineer browser-probe. 2 open questions held: Leaflet A/B
  (HUMAN-GATED dependency decision; spec body defaults to Option A so
  `/plan` can proceed) and the conditional GeoJSON-source question that
  only matters under Option B.
- 2026-04-27 — Option B selected; A/B decision block resolved. Added
  REQ-17 (`<RegionalMap>` component, react-leaflet primitives, OSM
  tiles, click-drill-down, vitest mocking strategy), REQ-18 (vendored
  GeoJSON files at `frontend/src/assets/geo/`, ≤200 KB each, primary
  source `AlgimantasZilinskas/Lithuania-GeoJSON` CC BY 4.0, Natural
  Earth fallback), REQ-19 (browser-probe map-specific assertions,
  cross-referenced from REQ-16 Pass 1). Promoted choropleth from
  deferred non-goal to v1 deliverable; widget count is now 6. Pinned
  deps (`leaflet ^1.9.4`, `react-leaflet ^4.2.1`, `@types/leaflet ^1.9`)
  in a Human-approved callout under Constraints with a frozen ~60 KB
  gzipped bundle-size budget. Froze OSM tile URL + byte-exact OSM
  attribution + byte-exact Map data credit caption as UI strings. Froze
  vitest mocking strategy for react-leaflet primitives. Updated
  REQ-9/REQ-10/REQ-11/REQ-15/REQ-16 to reference the map widget. Open
  Questions section is now empty; both prior questions resolved into
  Pre-resolved decision 12 + Constraints.
- 2026-04-27 — canonicalised URBAN_MUNICIPALITIES to 5 entries verbatim;
  explicit removal of legacy /regions placeholder sidebar entry.

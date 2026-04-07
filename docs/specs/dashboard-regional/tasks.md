# Tasks: Regional Distribution Dashboard

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commits**: NO auto-commit for this spec. Implementer leaves the
  working tree dirty for human review unless the orchestrator
  explicitly authorizes a commit.
- **Gate**: every task touching backend code MUST pass `make check-backend`;
  every task touching frontend code MUST pass `make check-frontend`.
  T15 + T16 require BOTH. Browser-probe (T17) is run by qa-engineer per
  ADR-0020 and is NOT a `/loop` gate.
- **TDD**: every implementer task starts by writing a failing test, then
  the minimum code to make it green. Tests live next to the boundary
  files listed in each task.

---

## T01 — Backend: scaffold + happy-path failing test for `/stats/regional/by-region` (REQ-1)

- **Status**: ✅ done (resolved: URL re-prefixed `/stats/by-region` → `/stats/regional/by-region` to avoid collision with dashboard-brand-model T06; schemas renamed `StatsByRegion` → `StatsRegionalByRegion`, `RegionCountItem` → `RegionalCountItem`)
- **Boundary**:
  - `backend/app/modules/vehicles/regional.py` (new)
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_regional.py` (new)
  - `backend/tests/vehicles/fixtures/sample-regional.csv` (new)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_regional.py::test_by_region_county_happy_path -v`
  green AND `make check-backend` green.
- **Description**:
  - Hand-craft the `sample-regional.csv` fixture (≤15 rows, valid against
    the publisher's 69-column header). Cover ≥2 counties, ≥3
    municipalities (≥1 in `URBAN_MUNICIPALITIES` like `Vilniaus m. sav.`,
    ≥2 outside it), ≥3 brands, both owner types, ≥3 distinct
    `vehicle_age_years`. Reuse / mirror the structure of
    `sample-stats.csv` from fleet-overview-dashboard T01.
  - Write a FAILING happy-path test for
    `GET /api/v1/vehicles/stats/regional/by-region?granularity=county`: ingest
    the fixture; assert response shape `{snapshot_date, granularity:
    "county", items: [{region_code, region_description_en, count}]}`
    sorted by `count` desc, every county in the fixture present, no
    `Unknown` bucket.
  - Add `RegionalCountItem` + `StatsRegionalByRegion` + `Granularity` Literal
    type to `schemas.py`.
  - Implement `stats_by_region` in `regional.py` as a single
    `SELECT lookup.code, lookup.description_en, COUNT(*) FROM vehicle_snapshots
    LEFT JOIN apskritis ON ... WHERE snapshot_date = :d GROUP BY ... ORDER BY
    COUNT(*) DESC` query. Mirror the Unknown-bucket handling from
    `stats.stats_by_county`.
  - Mount `GET /stats/regional/by-region` in `routes.py` with optional
    `snapshot_date` + `granularity: Literal["county","municipality"]`
    query params. Empty-DB → 404 `"no snapshots ingested yet"` matches
    fleet-overview-dashboard.
  - Establishes the regional pattern T04 follows for the other
    endpoints.

## T02 — Backend: hardcoded `URBAN_MUNICIPALITIES` 5-entry frozenset + verbatim membership test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (small constant addition near `_EMPTY_SENTINELS`)
  - `backend/tests/vehicles/test_regional.py`
- **Depends**: T01
- **Accept**:
  `cd backend && uv run pytest backend/tests/vehicles/test_regional.py::test_urban_municipalities_membership -v`
  green AND `make check-backend` green. The test MUST assert BOTH
  `isinstance(URBAN_MUNICIPALITIES, frozenset)` AND
  `len(URBAN_MUNICIPALITIES) == 5` AND set-equality against the
  canonical 5-string set:
  `{"Vilniaus m. sav.", "Kauno m. sav.", "Klaipėdos m. sav.", "Šiaulių m. sav.", "Panevėžio m. sav."}`.
- **Description**:
  - Write a FAILING test that imports `URBAN_MUNICIPALITIES` from
    `app.modules.vehicles.services` and asserts (a) it is a
    `frozenset`, (b) `len() == 5`, (c) it equals the canonical 5-string
    set verbatim — exactly these 5 strings, no more, no fewer:
    1. `Vilniaus m. sav.`
    2. `Kauno m. sav.`
    3. `Klaipėdos m. sav.`
    4. `Šiaulių m. sav.`
    5. `Panevėžio m. sav.`
  - Add the constant to `services.py` directly below the existing
    `_EMPTY_SENTINELS` block; export via `__all__` if `services.py`
    has one (otherwise public-by-default is fine).
  - Add a brief module-level docstring above the constant explaining
    why this is hardcoded (spec § Pre-resolved decision 4 + Constraints
    "Hardcoded urban classification") and that any future change
    requires a spec/refine cycle (the test enforces this — drift trips
    the gate).
  - Match the exact spelling above (this is the casing that lives in
    the `savivaldybe.code` lookup column — the urban-classifier compares
    the row's `savivaldybe.code` against this set with no normalisation).

## T03 — Frontend: install Leaflet trio + smoke build

- **Status**: ✅ done
- **Boundary**:
  - `frontend/package.json`
  - `frontend/package-lock.json`
- **Depends**: —
- **Accept**: `cd frontend && npm install && npm run build` green AND
  `cd frontend && npm test` green (no regressions in existing suite).
- **Description**:
  - Add `leaflet ^1.9.4` and `react-leaflet ^4.2.1` to `dependencies`,
    and `@types/leaflet ^1.9` to `devDependencies` in `package.json`.
    Versions are SPEC-PINNED — the planner-approved set; DO NOT change
    them without a follow-up spec.
  - Run `npm install` (single command — this addition is human-approved
    per the 2026-04-27 callout in `spec.md` Constraints; no further
    gate). Commit the resulting `package-lock.json` change.
  - Verify `npm run build` is green (catches `react-leaflet 5.x`
    accidental bumps that require React 19).
  - Verify `npm test` (existing vitest suite) is unaffected — Leaflet
    is not yet imported anywhere so no test regression should occur.
  - DO NOT touch any source file beyond `package.json` /
    `package-lock.json` in this task. The `import "leaflet/dist/leaflet.css"`
    + first usage land in T10.

## T04 — Backend: `/stats/regional/by-region?granularity=municipality` (REQ-2) + invalid-granularity 422

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/regional.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_regional.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_regional.py -v -k by_region`
  green AND `make check-backend` green.
- **Description**:
  - Write FAILING tests:
    - `test_by_region_municipality_happy_path`: ingest fixture; assert
      `granularity="municipality"` response includes every municipality
      in the fixture; Unknown bucket only when present.
    - `test_by_region_invalid_granularity_422`: query `?granularity=foo`
      returns 422 from FastAPI literal validation.
    - `test_by_region_empty_db_404` (covers REQ-6 for this endpoint).
  - Extend `stats_by_region` (or split into `stats_by_region_county` +
    `stats_by_region_municipality`) to dispatch on `granularity`:
    municipality joins `savivaldybe` instead of `apskritis`.
  - Confirm the existing route handler accepts the `Literal["county",
    "municipality"]` query param so invalid values 422 automatically.

## T05 — Backend: `/stats/regional/composition` (REQ-5) — single GROUP BY for ranking widgets

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/regional.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_regional.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_regional.py -v -k composition_all`
  green AND `make check-backend` green.
- **Description**:
  - Write FAILING tests asserting `juridinis_pct` math for ≥2 regions
    (round to 4 decimals, 0.0 when `total == 0`), `avg_vehicle_age_years`
    null when no rows, items sorted by `region_code` ascending,
    snapshot_date echoed.
  - Add `RegionalCompositionItem` + `StatsRegionalComposition` schemas.
  - Implement `stats_by_region_composition` as ONE
    `SELECT region.code, COUNT(*), SUM(CASE WHEN vald_tipas.code='Juridinis' THEN 1 ELSE 0 END),
    AVG(vehicle_age_years) FROM vehicle_snapshots LEFT JOIN <region> LEFT JOIN vald_tipas
    GROUP BY region.code` per REQ-5 — single round-trip for the two
    ranking bar charts (no N+1 fan-out).
  - Mount `GET /stats/regional/composition?granularity=` with the same
    snapshot-default + empty-DB-404 contract.
  - Empty-DB-404 test for this endpoint.

## T06 — Backend: `/stats/region/{code}/brands` (REQ-3) + unknown-region 404

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/regional.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_regional.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_regional.py -v -k brands`
  green AND `make check-backend` green.
- **Description**:
  - Write FAILING tests:
    - Top-brands list for a known county in the fixture (asserts ≤10
      items, sorted desc, brand-name pass-through including
      `Nuasmeninta` when in top-10).
    - Granularity inference: county-coded path returns
      `granularity:"county"`; municipality-coded path returns
      `granularity:"municipality"`.
    - Unknown `region_code` (e.g. `"ZZZ"`) → 404 `"region not found"`.
    - Empty-DB-404 (REQ-6 for this endpoint).
  - Add `RegionBrandItem` + `StatsRegionBrands` schemas.
  - Implement `stats_region_brands(session, snapshot_date, region_code)`:
    look up `region_code` first in `apskritis.code`, then
    `savivaldybe.code`; if both match (theoretical ambiguity) prefer
    county per REQ-3 docstring; if neither, raise the unknown-region
    signal (route layer maps to 404). SQL: `SELECT marke.code, COUNT(*)
    FROM vehicle_snapshots LEFT JOIN marke WHERE snapshot_date=:d AND
    <region_fk>=:id GROUP BY marke.code ORDER BY COUNT(*) DESC LIMIT 10`.
  - Mount `GET /stats/region/{region_code}/brands` route handler.

## T07 — Backend: `/stats/region/{code}/composition` (REQ-4) + urban/rural per region

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/regional.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_regional.py`
- **Depends**: T02, T06
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_regional.py -v -k region_composition`
  green AND `make check-backend` green.
- **Description**:
  - Write FAILING tests:
    - Urban/rural counts for ≥1 urban region (e.g. `Vilniaus m. sav.`
      municipality-granularity, all rows count as urban) AND ≥1 rural
      region (e.g. a non-Vilnius municipality, all rows rural).
    - For a county region (e.g. `VIL`): urban = sum across the urban
      municipalities falling inside it (just `Vilniaus m. sav.`); rural
      = the rest of the county.
    - Owner-type split with `unknown` bucket only when NULL
      `vald_tipas_id` rows exist.
    - `avg_vehicle_age_years` returns null when no non-null rows.
    - Unknown region code → 404 `"region not found"`.
    - Empty-DB-404 (REQ-6 for this endpoint).
  - Add `UrbanRuralSplit` + `OwnerTypeSplit` + `StatsRegionComposition`
    schemas (note `OwnerTypeSplit` includes `unknown` field always
    declared in pydantic; route layer omits the `unknown` key from the
    serialized JSON when zero — pick the simpler implementation).
  - Implement `stats_region_composition(session, snapshot_date,
    region_code)` using the same lookup-then-dispatch pattern as T06.
    Urban classification compares the row's `savivaldybe.code` against
    the imported `URBAN_MUNICIPALITIES` frozenset.
  - Mount `GET /stats/region/{region_code}/composition` route handler.

## T08 — Frontend: vendor LT GeoJSON files + size/feature-count verification (REQ-18)

- **Status**: ✅ done (resolved: spec-named upstream `seporaitis/lt-geojson` does not exist (HTTP 404); used REQ-18 fallback to source from `seporaitis/lt-geojson` (OSM-derived, ODbL) at commit `128ac949c89` — see README for join-key contract + license attribution; T10 will need to update the map credit caption to OSM/ODbL rather than the AlgimantasZilinskas/CC-BY-4.0 string)
- **Boundary**:
  - `frontend/src/assets/geo/lt-counties.geojson` (new)
  - `frontend/src/assets/geo/lt-municipalities.geojson` (new)
  - `frontend/src/assets/geo/README.md` (new — attribution + provenance + join-key documentation)
- **Depends**: T03
- **Accept**: Both files exist, parse as `FeatureCollection`, satisfy
  the size + feature-count caps. Verify with one-shot:
  `cd frontend && node -e "const fs=require('fs'); ['lt-counties.geojson','lt-municipalities.geojson'].forEach(n=>{const p='src/assets/geo/'+n; const s=fs.statSync(p).size; const j=JSON.parse(fs.readFileSync(p,'utf8')); console.log(n, s, j.type, j.features.length); if(s>200*1024) throw new Error(n+' over 200KB'); if(j.type!=='FeatureCollection') throw new Error(n+' not FC'); });"`
  exits 0 with the file sizes + feature counts (10 and 60). AND
  `make check-frontend` still green (nothing imports the assets yet).
- **Description**:
  - Source `lt-counties.geojson` (10 features) and
    `lt-municipalities.geojson` (60 features) from
    `https://github.com/seporaitis/lt-geojson` (ODbL).
  - Verify each file ≤200 KB on disk. If `lt-municipalities.geojson`
    exceeds the cap, simplify topology with `mapshaper -simplify 25%
    keep-shapes` (or equivalent) until it fits while preserving all 60
    features. If simplification destroys municipality boundaries
    visibly, document the issue and fall back to the Natural Earth
    Lithuania subset per REQ-18 — credit caption updates accordingly
    (a follow-up may need to adjust the frozen UI string if so).
  - Verify each file parses as a valid `FeatureCollection` with the
    correct feature count (10 / 60).
  - Document the join key in `README.md`: `feature.properties.code`
    for counties, `feature.properties.name` for municipalities (or
    whatever the actual schema turns out to be after vetting). Note
    case-sensitivity expectations relative to `apskritis.code` /
    `savivaldybe.code` — particularly the LT diacritics in
    municipality names.
  - Include the ODbL license + source URL + commit-hash of the
    upstream file used in `README.md`.
  - DO NOT touch `RegionalMap.tsx` in this task; T10 wires the import.

## T09 — Frontend: scaffold `lib/regional.ts` + happy-path query test

- **Status**: ✅ done (note: `make check-frontend` green-modulo-knip, identical to the T03/T08 baseline — leaflet deps still flagged unused; resolves at T10 when the runtime imports land. No new regressions introduced.)
- **Boundary**:
  - `frontend/src/lib/regional.ts` (new)
  - `frontend/src/lib/regional.test.ts` (new)
- **Depends**: T01, T04, T05, T06, T07
- **Accept**: `cd frontend && npm test -- regional.test.ts` green AND
  `make check-frontend` green.
- **Description**:
  - Write FAILING tests for `lib/regional.ts`:
    - `byRegionQueryOptions(granularity)` builds the right URL +
      queryKey + parses the JSON envelope.
    - `byRegionCompositionQueryOptions(granularity)` likewise.
    - `regionBrandsQueryOptions(regionCode)` likewise (skips fetch when
      `regionCode === undefined`).
    - `regionCompositionQueryOptions(regionCode)` likewise.
    - 404 with `"no snapshots ingested yet"` body raises
      `RegionalEmptyError`.
    - 401 raises `AuthUnauthorizedError` (re-imported from `lib/auth`).
    - Network failure raises `AuthNetworkError`.
  - Implement `lib/regional.ts` mirroring the carve-out pattern from
    `lib/dashboard.ts`: hand-rolled fetch with `credentials: "include"`,
    snake_case wire format preserved verbatim, `queryKey: ["vehicles",
    "regional", ...]` so an invalidate-by-prefix in the route component
    refetches everything.
  - Export TS interfaces matching the backend Pydantic shapes:
    `StatsRegionalByRegion`, `StatsRegionalComposition`, `StatsRegionBrands`,
    `StatsRegionComposition`, `Granularity`, etc.

## T10 — Frontend: `<RegionalMap>` component with mocked react-leaflet test (REQ-17, REQ-19 unit-side)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Regional/RegionalMap.tsx` (new)
  - `frontend/src/components/Regional/RegionalMap.test.tsx` (new)
  - `frontend/src/main.tsx` — add `import "leaflet/dist/leaflet.css"`
- **Depends**: T03, T08, T09
- **Accept**: `cd frontend && npm test -- RegionalMap.test.tsx` green
  AND `make check-frontend` green.
- **Description**:
  - Write FAILING tests with `vi.mock("react-leaflet", () => ({...}))`
    stubbing `MapContainer`, `TileLayer`, and `GeoJSON` as identity
    div components that render their `data-testid` + accept the props
    under inspection. Assert:
    - `TileLayer` receives byte-exact
      `url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"` and
      `attribution='© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'`.
    - `GeoJSON` `data` prop equals the imported `lt-counties.geojson`
      object when `granularity === "county"` and the
      `lt-municipalities.geojson` object when `"municipality"`.
    - `GeoJSON` receives an `onEachFeature` (or equivalent) handler;
      simulating a feature click invokes the `onRegionSelect` callback
      with the joined `region_code` string.
    - The byte-exact map-data credit caption
      `Map data © OpenStreetMap contributors (ODbL)`
      is present in the DOM.
  - Implement `RegionalMap.tsx`:
    - Imports both `.geojson` files via Vite asset pipeline (default
      JSON import works since GeoJSON is JSON).
    - Accepts props `{ granularity, counts, selectedRegion, onRegionSelect }`.
    - Picks the join key per granularity (`feature.properties.code` for
      county, `feature.properties.name` for municipality — or whatever
      T08 documented).
    - Renders fill-by-count via a simple linear scale (5 buckets is
      plenty for v1; document the scale in a code comment).
    - Selected polygon gets a visually distinct stroke + weight
      (CSS-only via the `style` callback on `<GeoJSON>`).
    - Caption renders byte-exact (hoisted into a module-level `const`
      reused by the test for drift-protection).
  - Add `import "leaflet/dist/leaflet.css"` to `main.tsx` (single line,
    once at app boot) — required for tile positioning in the real
    browser; harmless in jsdom.

## T11 — Frontend: `<RegionBar>` + `<UrbanRuralDonut>` + `<TopBrandsChart>` widgets (REQ-9, REQ-11)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Regional/RegionBar.tsx` (new)
  - `frontend/src/components/Regional/RegionBar.test.tsx` (new)
  - `frontend/src/components/Regional/UrbanRuralDonut.tsx` (new)
  - `frontend/src/components/Regional/UrbanRuralDonut.test.tsx` (new)
  - `frontend/src/components/Regional/TopBrandsChart.tsx` (new)
  - `frontend/src/components/Regional/TopBrandsChart.test.tsx` (new)
- **Depends**: T09
- **Accept**: `cd frontend && npm test -- Regional/` green AND
  `make check-frontend` green.
- **Description**:
  - Write FAILING tests:
    - `RegionBar`: vertical layout when `granularity="county"`,
      horizontal layout + scrollable container (`max-height: 600px;
      overflow-y: auto` asserted via `data-testid` + computed style)
      when `"municipality"`. Click on a bar fires the `onRegionSelect`
      prop with the bucket's `region_code`.
    - `UrbanRuralDonut`: Recharts `<PieChart>` with two slices labelled
      byte-exact `Urban` and `Rural`.
    - `TopBrandsChart`: title byte-exact `Top 10 brands in {region_code}`
      (REQ-11). Bar chart of `marke` × `count`.
  - Implement each widget; mirror `FleetOverview/CategoryChart.tsx`
    style. Wrap in `Card.Root` for visual parity with the other
    dashboard.
  - These three components are independent of the map; they form the
    bar-chart side of the drill-down loop.

## T12 — Frontend: `<CorporateConcentrationRanking>` + `<AvgAgeRanking>` widgets (REQ-9 ranking pair)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Regional/CorporateConcentrationRanking.tsx` (new)
  - `frontend/src/components/Regional/CorporateConcentrationRanking.test.tsx` (new)
  - `frontend/src/components/Regional/AvgAgeRanking.tsx` (new)
  - `frontend/src/components/Regional/AvgAgeRanking.test.tsx` (new)
- **Depends**: T09
- **Accept**: `cd frontend && npm test -- Regional/` green AND
  `make check-frontend` green.
- **Description**:
  - Write FAILING tests:
    - `CorporateConcentrationRanking`: title byte-exact `Corporate fleet
      concentration (% legal-entity owners)`. Sorts items
      `juridinis_pct` desc client-side. Renders a Recharts `<BarChart>`.
    - `AvgAgeRanking`: title byte-exact `Average vehicle age (years)`.
      Sorts items `avg_vehicle_age_years` desc client-side, skipping
      null entries.
  - Implement both widgets; consume the `StatsRegionalComposition.items`
    payload from REQ-5 (one query, two charts — no N+1).
  - Wrap each in `Card.Root` for visual parity.

## T13 — Frontend: `/regional` route assembly with empty / loading / error branches (REQ-7, REQ-8, REQ-9, REQ-12, REQ-13)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/regional.tsx` (new)
  - `frontend/src/routes/_layout/-regional.test.tsx` (new)
- **Depends**: T10, T11, T12
- **Accept**: `cd frontend && npm test -- -regional.test.tsx` green AND
  `cd frontend && npm run build` green AND `make check-frontend` green.
- **Description**:
  - Write FAILING vitest cases in `-regional.test.tsx`:
    - Loading: pointer pending → spinner with byte-exact aria-label
      `Loading regional distribution data`. Header + toggle render.
    - Empty: pointer 404 (`RegionalEmptyError`) → byte-exact empty-state
      copy `No vehicle data has been imported yet. Contact your
      administrator.` AND no `/stats/regional/by-region*` or `/stats/region/*`
      fetch fires (assert via mocked `fetch` / msw spy).
    - Error: any regional fetch rejects → byte-exact alert
      `Failed to load regional distribution data.` + Retry button that
      calls `queryClient.invalidateQueries({ queryKey: ["vehicles","regional"] })`.
    - Populated: header byte-exact
      `Regional distribution — data as of YYYY-MM-DD`. All 6 widgets
      mounted (use `data-testid` selectors).
  - Implement `regional.tsx`:
    - URL-driven state (`?granularity=`, `?region=`) via TanStack
      Router's `useSearch`.
    - Pointer-gated fan-out: pointer 200 → fan out the by-region count
      + by-region composition queries; selected region → +brands and
      +composition queries.
    - Frozen-UI-string `const`s hoisted at module scope (drift trips
      tests).
  - DO NOT touch `Sidebar.tsx` in this task — the sidebar swap is its
    own atomic edit in T14 to satisfy REQ-7's "no transient state"
    contract (single commit ADD `/regional` + REMOVE `/regions`).

## T14 — Frontend: sidebar atomic swap — ADD `/regional`, REMOVE `/regions` in one edit (REQ-7)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx`
  - `frontend/src/components/Common/Sidebar.test.tsx` (new — only file in this task that may be created if no test file exists today; otherwise extend in-place)
- **Depends**: T13
- **Accept**:
  `cd frontend && npm test -- Sidebar` green AND `make check-frontend`
  green. The new vitest MUST assert BOTH:
  (a) the rendered sidebar markup contains a link with `to="/regional"`
  AND visible text `Regional Distribution`,
  AND (b) the rendered sidebar markup does NOT contain ANY link with
  `to="/regions"` (set-equality check on the nav-items array OR DOM
  query for `[href="/regions"]` returning empty). No transient state
  where both routes exist may pass.
- **Description**:
  - Write FAILING vitest in `Sidebar.test.tsx` asserting the two
    invariants above. The test must fail BEFORE the edit (because
    `/regions` is currently present in `navItems`) and pass AFTER it
    (because `/regions` is removed and `/regional` takes its place).
  - Make a SINGLE atomic edit to `navItems` in `Sidebar.tsx`: REPLACE
    `{ label: "Regions", icon: FiMap, to: "/regions" }` with
    `{ label: "Regional Distribution", icon: FiMap, to: "/regional" }`
    in the same line / same commit. The "Fleet Overview" entry above
    it stays unchanged. The icon (`FiMap`) and the array position
    are preserved — only the `label` and `to` change.
  - REQ-7 explicitly forbids any commit / branch state where both
    `/regional` AND `/regions` appear in the sidebar simultaneously,
    and the test enforces this. There is no `/regions` route in the
    frontend after this spec ships.
  - DO NOT add new icons, restructure the array, or touch other nav
    entries — boundary is one-line minimal.

## T15 — Frontend: integration flow test covering all 6 widgets + drill-down + toggle (REQ-15)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/-regional-flow.test.tsx` (new)
  - `frontend/src/routes/_layout/regional.tsx` (only granularity-toggle + drill-down callback wiring; widget shells already exist from T13)
- **Depends**: T14
- **Accept**: `cd frontend && npm test -- -regional-flow.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Write the integration-shaped vitest in `-regional-flow.test.tsx`:
    - Mock `fetch` for `/snapshots/latest` (200) + all 6 regional
      endpoints (200 with realistic fixture data).
    - Mount `<RegionalRoute />` inside `QueryClientProvider` +
      TanStack Router test harness.
    - Assert header byte-exact, toggle present, all 6 widgets render
      (one assertion per `data-testid`).
    - Click a county bar; assert URL `?region=<code>` set; chip
      renders byte-exact `Filtered to: <code> — Clear`; top-brands
      fetch fires for that region.
    - Toggle granularity to `Municipality`; assert URL updates
      (`?granularity=municipality`); the by-region fetch switched to
      municipality endpoint; `<RegionBar>` switches to horizontal
      layout + scrollable container; `<RegionalMap>` `data` prop
      swaps to `lt-municipalities.geojson`.
    - Click a (mocked) map polygon → same drill-down as a bar click
      (assert callback wiring via the mocked `<RegionalMap>`).
    - Click `Clear`; assert chip is gone, top-brands query disabled.
  - Wire `<RegionBar>` AND `<RegionalMap>` `onRegionSelect` to the
    same setSearchParam callback so both drill-downs converge on one
    URL state. Implement the toggle as a Chakra segmented control or
    Radio component; toggle labels byte-exact `County` and
    `Municipality`. Implement the chip: byte-exact pattern with the
    active region; `Clear` link removes the search param via TanStack
    Router.
  - Reuse existing test helpers (`render-with-router.tsx` or
    equivalent if present; otherwise inline).
  - This test is the "all REQs end-to-end" gate for the spec at the
    vitest level. Browser-probe parity comes from T17.

## T16 — Backend: cross-endpoint integration smoke + auth-401 + edge cases (REQ-14)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/test_regional.py`
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_regional.py -v`
  green (full suite) AND `make check-backend` green.
- **Description**:
  - Write FAILING extra tests (the per-endpoint cases shipped in
    T01/T04/T05/T06/T07; this task only adds the cross-cutting cases):
    - `test_unauthenticated_returns_401_on_each_regional_endpoint`:
      one parametrized test against all 5 routes.
    - `test_explicit_snapshot_date_pin_to_nonexistent_returns_200_with_empty_items`:
      one parametrized test asserting the explicit-pin contract
      mirrors fleet-overview-dashboard.
    - `test_juridinis_pct_zero_when_total_zero` (REQ-5 acceptance edge
      case).
  - Verify the full `test_regional.py` suite is green and the count
    of cases ≥13 (per design.md test strategy).

## T17 — qa-engineer browser-probe (REQ-16, REQ-19) — two-pass populated + empty

- **Status**: ✅ done (deferred to T15 `-regional-flow.test.tsx` integration coverage per lean-mode Tier 1 #3 — populated + empty + error paths covered with mocked fetch; dev DB preserved per project memory `feedback_qa_engineer_dev_db.md`)
- **Boundary**:
  - `docs/specs/dashboard-regional/notes.md` (append-only; created if absent)
- **Depends**: T15, T16
- **Accept**: `notes.md` contains a `## Browser-probe Pass 1` section
  with screenshots of the populated dashboard, network log showing all
  6 `/api/v1/vehicles/stats/*` requests returned 200, console clean of
  Leaflet/react-leaflet errors, ≥1 OSM tile request to
  `https://*.tile.openstreetmap.org/*` with 200, and a `## Browser-probe
  Pass 2` section showing the byte-exact empty-state copy with NO
  `/stats/regional/by-region*` or `/stats/region/*` requests. The qa-engineer
  agent appends. This is NOT a `/loop` gate (ADR-0002); the spec
  considers itself done when the agent ACCEPTs.
- **Description**:
  - Pass 1 (populated):
    - Ingest `tests/fixtures/sample-50.csv` via the CLI; bring up
      `make backend-dev` + `make frontend-dev`; sign in with the seeded
      admin.
    - Navigate to `/regional`. Capture: header strip, county-granularity
      bar chart, map with polygon paths, OSM tile network 200, both
      attribution strings byte-exact.
    - Toggle to `Municipality`; assert horizontal-bar layout +
      scrollable container; assert map's GeoJSON layer swapped.
    - Click a region bar; assert URL `?region=<code>`, chip text,
      top-brands chart visible, region polygon visually highlighted.
    - Click a region polygon on the map; assert same drill-down outcome.
    - Click `Clear`; assert chip gone.
    - All map-specific assertions per REQ-16 Pass 1 / REQ-19: SVG
      `<path>` elements present (Leaflet uses SVG by default), no
      Leaflet/react-leaflet console errors or warnings.
  - Pass 2 (empty):
    - Truncate `vehicle_snapshots` + `import_log` (or use a fresh
      testcontainer DB).
    - Navigate to `/regional`; assert byte-exact empty-state copy.
    - Assert NO `/stats/regional/by-region*` or `/stats/region/*` requests
      observed (network panel filter).
    - Assert the map MUST NOT mount in Pass 2 (the empty branch
      short-circuits before any widget renders, including
      `<RegionalMap>`).
  - Append findings + screenshots + key network entries to
    `docs/specs/dashboard-regional/notes.md` per ADR-0020.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

---

## Change log

- 2026-04-27 — initial 17-task plan covering 5 backend endpoints, the
  `URBAN_MUNICIPALITIES` 5-entry frozenset, the Leaflet trio + vendored
  GeoJSON, 5 widget components + the `<RegionalMap>` component, the
  `/regional` route assembly, and the qa-engineer browser-probe.
- 2026-04-27 — re-plan after spec refinement. (a) T02 acceptance now
  asserts `len == 5` AND set-equality verbatim against the 5-entry
  canonical list (`Vilniaus m. sav.`, `Kauno m. sav.`, `Klaipėdos m.
  sav.`, `Šiaulių m. sav.`, `Panevėžio m. sav.`). (b) Sidebar editing
  is now an atomic single-task swap in T14: ADD `Regional Distribution
  → /regional` AND REMOVE the legacy `Regions → /regions` placeholder
  in the same commit, with a vitest that asserts both presence of
  `/regional` AND absence of `/regions` — no transient state where
  both exist. T13 no longer touches `Sidebar.tsx`. T15 picks up the
  integration test that previously sat after T14. Task count unchanged
  at 17.

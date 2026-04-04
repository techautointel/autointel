# Design: Regional Distribution Dashboard

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Five new aggregate-stats endpoints land inside the existing
`backend/app/modules/vehicles/` module (router + a new `regional.py`
helper module + schemas), each implemented as a single `GROUP BY`
against `vehicle_snapshots` joined to its lookup table (`apskritis` /
`savivaldybe` / `marke` / `vald_tipas`). Every new route reuses the
snapshot-default contract (`services.resolve_snapshot_date`), the
`current_active_user` auth guard, and the empty-DB-404 contract that
were cemented by `fleet-overview-dashboard` T01–T03 — no new module, no
new auth surface, no DB migration. The hardcoded **5-entry
urban-municipality `frozenset`** lives at the top of `services.py` next
to the existing sentinel constants; treating urban classification as a
constant (per spec decision #4) avoids a 14th lookup table for a 5-row
enum.

The frontend adds a fresh route at `frontend/src/routes/_layout/regional.tsx`
plus a `lib/regional.ts` query layer that mirrors `lib/dashboard.ts`'s
hand-rolled-fetch pattern (401 → `AuthUnauthorizedError`; network →
`AuthNetworkError`; empty-DB 404 → `RegionalEmptyError`). The dashboard
gates all fan-out on `/snapshots/latest`. URL-driven state (`?granularity=`,
`?region=`) is the single source of truth — toggling granularity swaps
both the by-region count Recharts chart layout (vertical for 10 buckets,
horizontal-scrollable for 60) AND the choropleth map's GeoJSON layer.
The `<RegionalMap>` component composes only `MapContainer` / `TileLayer` /
`GeoJSON` from `react-leaflet 4.x` (locked — 5.x requires React 19);
its vitest test mocks all three primitives because jsdom does not
meaningfully render Leaflet tiles or SVG paths. Vendored GeoJSON files
ship under `frontend/src/assets/geo/` (`lt-counties.geojson`, 10 features;
`lt-municipalities.geojson`, 60 features) imported via Vite's asset
pipeline and join to the by-region payload via a stable
`feature.properties` key (planner picks `code` for counties and `name`
for municipalities to match how `region_code` is emitted by REQ-1 / REQ-2 —
exact key documented in REQ-18 acceptance below). Sidebar editing is
atomic: the new `Regional Distribution → /regional` entry REPLACES the
legacy `Regions → /regions` placeholder in a single task — no transient
state where both exist. The frozen UI strings (header, toggle, empty,
loading, error, chip + the two map credits) are hoisted into module-level
`const`s the component AND its tests both import — drift trips the gate.

## Architecture

```mermaid
flowchart LR
    A[React<br/>routes/_layout/regional.tsx] -->|GET /snapshots/latest| B[FastAPI<br/>vehicles.routes]
    B --> C[vehicles.services<br/>resolve_snapshot_date]
    C --> D[(Postgres<br/>vehicle_snapshots<br/>+ apskritis<br/>+ savivaldybe<br/>+ marke<br/>+ vald_tipas)]

    A -->|404 → empty state, no fan-out| A
    A -->|granularity ?county| E1[react-query:<br/>by-region count<br/>+ by-region composition]
    A -->|granularity ?municipality| E2[react-query:<br/>by-region count<br/>+ by-region composition]
    A -->|region ?selected| E3[react-query:<br/>region brands<br/>+ region composition]

    E1 -->|GET /stats/regional/by-region?granularity=county| B
    E2 -->|GET /stats/regional/by-region?granularity=municipality| B
    E1 -->|GET /stats/regional/composition?granularity=county| B
    E2 -->|GET /stats/regional/composition?granularity=municipality| B
    E3 -->|GET /stats/region/{code}/brands| B
    E3 -->|GET /stats/region/{code}/composition| B

    B --> F[vehicles.regional<br/>stats_by_region<br/>stats_by_region_composition<br/>stats_region_brands<br/>stats_region_composition]
    F -->|URBAN_MUNICIPALITIES frozenset<br/>from services.py| F
    F --> D

    E1 --> G1[Recharts BarChart<br/>vertical, 10 buckets]
    E2 --> G2[Recharts BarChart<br/>horizontal,<br/>scrollable max-h 600]
    E1 --> M1[RegionalMap<br/>GeoJSON: lt-counties.geojson]
    E2 --> M2[RegionalMap<br/>GeoJSON: lt-municipalities.geojson]
    M1 -->|click polygon| H[setSearchParam ?region=code]
    G1 -->|click bar| H
    H --> E3
    E3 --> I[TopBrands BarChart<br/>+ UrbanRural Donut<br/>+ Composition Cards]
    G1 --> A
    G2 --> A
    M1 --> A
    M2 --> A
    I --> A
```

## File plan

### Create — backend

- `backend/app/modules/vehicles/regional.py` — new module-internal helper
  module for the 4 new stats SQL helpers (`stats_by_region`,
  `stats_by_region_composition`, `stats_region_brands`,
  `stats_region_composition`). Mirrors the `stats.py` split the
  fleet-overview-dashboard introduced — keeps `services.py` slim and
  groups regional-only SQL in one place.
- `backend/tests/vehicles/test_regional.py` — integration tests for
  the 5 endpoints (populated + empty-DB matrices), reusing the existing
  testcontainer + `Base.metadata.create_all` pattern.
- `backend/tests/vehicles/fixtures/sample-regional.csv` — ≤15-row
  hand-crafted fixture spanning ≥2 counties, ≥3 municipalities (≥1 urban
  match + ≥2 rural), ≥3 brands, both owner types, and ≥3 distinct
  `vehicle_age_years` values per REQ-14.

### Create — frontend

- `frontend/src/lib/regional.ts` — react-query `queryOptions` factories +
  TS types + `RegionalEmptyError` sentinel. Mirrors `lib/dashboard.ts`.
- `frontend/src/lib/regional.test.ts` — unit tests for the query layer
  (URL build, 404 → `RegionalEmptyError`, 401, network failure).
- `frontend/src/assets/geo/lt-counties.geojson` — vendored, 10 features,
  ≤200 KB, source `AlgimantasZilinskas/Lithuania-GeoJSON` (CC BY 4.0).
- `frontend/src/assets/geo/lt-municipalities.geojson` — vendored, 60
  features, ≤200 KB (topology-simplified if necessary), same source.
- `frontend/src/assets/geo/README.md` — short attribution + simplification
  notes file (NOT user-facing docs; lives next to the data so the source
  + license is auditable in the repo).
- `frontend/src/components/Regional/RegionBar.tsx` — Recharts `<BarChart>`
  for the by-region counts. Props: `data`, `granularity`,
  `onRegionSelect`. Switches between vertical (county, 10 buckets) and
  horizontal-scrollable (municipality, 60 buckets, `max-h: 600px;
  overflow-y: auto`).
- `frontend/src/components/Regional/RegionBar.test.tsx`
- `frontend/src/components/Regional/UrbanRuralDonut.tsx` — Recharts
  `<PieChart>` with two slices labelled byte-exact `Urban` / `Rural`.
- `frontend/src/components/Regional/UrbanRuralDonut.test.tsx`
- `frontend/src/components/Regional/CorporateConcentrationRanking.tsx` —
  Recharts `<BarChart>` ranking regions by `juridinis_pct`, title
  byte-exact `Corporate fleet concentration (% legal-entity owners)`.
- `frontend/src/components/Regional/CorporateConcentrationRanking.test.tsx`
- `frontend/src/components/Regional/AvgAgeRanking.tsx` — Recharts
  `<BarChart>` ranking regions by `avg_vehicle_age_years`, title
  byte-exact `Average vehicle age (years)`.
- `frontend/src/components/Regional/AvgAgeRanking.test.tsx`
- `frontend/src/components/Regional/TopBrandsChart.tsx` — Recharts
  `<BarChart>` of the top-10 brands for the selected region; title
  pattern byte-exact `Top 10 brands in {region_code}`.
- `frontend/src/components/Regional/TopBrandsChart.test.tsx`
- `frontend/src/components/Regional/RegionalMap.tsx` — composes
  `MapContainer` / `TileLayer` / `GeoJSON`; OSM tile URL + attribution
  byte-frozen; renders the byte-frozen map-data credit caption below
  the map.
- `frontend/src/components/Regional/RegionalMap.test.tsx` — vitest
  mocks `react-leaflet`'s three primitives via
  `vi.mock("react-leaflet", () => ({...}))`; asserts prop wiring +
  click-handler invocation.
- `frontend/src/routes/_layout/regional.tsx` — the dashboard route.
  Owns the URL state (`?granularity=`, `?region=`), the empty/loading/
  error branching, and the 6-widget layout.
- `frontend/src/routes/_layout/-regional.test.tsx` — unit-shaped vitest
  for the route component (loading / error / empty / populated branches +
  granularity-toggle + drill-down click flow). The `-` prefix is
  mandatory inside `routes/_layout/` so TanStack Router does NOT treat
  the test file as a route.
- `frontend/src/routes/_layout/-regional-flow.test.tsx` — integration-shaped
  vitest test that mocks all regional fetches + `/snapshots/latest`,
  mounts the dashboard, and asserts header + toggle + all 6 widgets +
  drill-down + granularity toggle (REQ-15).

### Modify — backend

- `backend/app/modules/vehicles/services.py` — add the 5-entry
  `URBAN_MUNICIPALITIES: frozenset[str]` constant near the existing
  `_EMPTY_SENTINELS` constant. Exported via `__all__` so `regional.py`
  can import it.
- `backend/app/modules/vehicles/routes.py` — add 5 `GET /stats/*`
  handlers (REQ-1..REQ-5). Each accepts optional `snapshot_date`,
  resolves via `services.resolve_snapshot_date`, raises 404 with the
  byte-exact `"no snapshots ingested yet"` body when empty-DB without
  pin, and delegates to a `regional.py` helper.
- `backend/app/modules/vehicles/schemas.py` — add 5 response envelopes
  (`StatsRegionalByRegion`, `StatsRegionalComposition`, `StatsRegionBrands`,
  `StatsRegionComposition`) plus their item rows + the
  `Granularity = Literal["county", "municipality"]` type alias.

### Modify — frontend

- `frontend/package.json` — add `leaflet ^1.9.4` + `react-leaflet ^4.2.1`
  to `dependencies`, `@types/leaflet ^1.9` to `devDependencies`. Human
  pre-approved 2026-04-27 — no further gate. The implementer runs
  `npm install` as part of the dependency-install task.
- `frontend/src/main.tsx` (or the route file itself) — `import "leaflet/dist/leaflet.css"`
  exactly once at app startup. Without this import Leaflet's tile
  positioning breaks visually but tests still pass (jsdom mock).
- `frontend/src/components/Common/Sidebar.tsx` — REPLACE the existing
  `{ label: "Regions", icon: FiMap, to: "/regions" }` placeholder entry
  with `{ label: "Regional Distribution", icon: FiMap, to: "/regional" }`.
  This is a single atomic edit — `/regions` is REMOVED and `/regional`
  is ADDED in the same task. Spec REQ-7 forbids any transient state
  where both routes appear in the sidebar. The "Fleet Overview" entry
  and its `/` target are unchanged.
- `frontend/vite.config.ts` — verify `.geojson` is in Vite's default
  `assetsInclude` (it is, since GeoJSON files are JSON and Vite serves
  JSON by default; if not, add `assetsInclude: ['**/*.geojson']`). No
  edit expected; called out only so the implementer verifies during the
  vendoring task.

## Data model

No DB migration. The 4 new SQL helpers operate against the existing
`vehicle_snapshots` columns (`apskritis_id`, `savivaldybe_id`,
`marke_id`, `vald_tipas_id`, `vehicle_age_years`) joined to their
existing lookup tables. The hardcoded urban classifier is a Python
constant — exactly 5 entries (canonical, frozen by spec decision #4
+ Constraints):

```python
URBAN_MUNICIPALITIES: frozenset[str] = frozenset({
    "Vilniaus m. sav.",
    "Kauno m. sav.",
    "Klaipėdos m. sav.",
    "Šiaulių m. sav.",
    "Panevėžio m. sav.",
})
```

A unit test asserts `len(URBAN_MUNICIPALITIES) == 5` AND set-equality
against this verbatim 5-string set, so any future drift (extra entry,
missing entry, casing change) trips the gate immediately. The exact
spelling above is the canonical form per spec § Constraints
"Hardcoded urban classification" subsection — match the casing in the
`savivaldybe.code` lookup column.

The Pydantic types are introduced in `schemas.py`:

```python
Granularity = Literal["county", "municipality"]


class RegionalCountItem(BaseModel):
    region_code: str
    region_description_en: str | None
    count: int


class StatsRegionalByRegion(BaseModel):
    snapshot_date: date
    granularity: Granularity
    items: list[RegionalCountItem]


class RegionalCompositionItem(BaseModel):
    region_code: str
    region_description_en: str | None
    total: int
    juridinis: int
    juridinis_pct: float        # 0.0..1.0, 4-decimal rounded
    avg_vehicle_age_years: float | None


class StatsRegionalComposition(BaseModel):
    snapshot_date: date
    granularity: Granularity
    items: list[RegionalCompositionItem]


class RegionBrandItem(BaseModel):
    marke: str
    count: int


class StatsRegionBrands(BaseModel):
    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionBrandItem]


class UrbanRuralSplit(BaseModel):
    urban: int
    rural: int


class OwnerTypeSplit(BaseModel):
    fizinis: int
    juridinis: int
    unknown: int                # included only when > 0


class StatsRegionComposition(BaseModel):
    snapshot_date: date
    region_code: str
    granularity: Granularity
    urban_rural: UrbanRuralSplit
    owner_type: OwnerTypeSplit
    avg_vehicle_age_years: float | None
```

`StatsRegionalByRegion` items are returned by `count desc` (REQ-1, REQ-2).
`StatsRegionalComposition` items are returned in `region_code` ascending
(REQ-5; client sorts client-side for the ranking displays). The frontend
types in `lib/regional.ts` mirror these verbatim (snake_case preserved
across the boundary, same convention as `lib/dashboard.ts`).

## API contract

| Method | Path                                                                | Request                                                          | Response                       | Auth                  |
|--------|---------------------------------------------------------------------|------------------------------------------------------------------|--------------------------------|-----------------------|
| GET    | `/api/v1/vehicles/stats/regional/by-region`                                  | `?granularity=county\|municipality` `&snapshot_date=YYYY-MM-DD?` | `StatsRegionalByRegion`                | `current_active_user` |
| GET    | `/api/v1/vehicles/stats/regional/composition`                      | `?granularity=county\|municipality` `&snapshot_date=YYYY-MM-DD?` | `StatsRegionalComposition`     | `current_active_user` |
| GET    | `/api/v1/vehicles/stats/region/{region_code}/brands`                | `&snapshot_date=YYYY-MM-DD?`                                     | `StatsRegionBrands`            | `current_active_user` |
| GET    | `/api/v1/vehicles/stats/region/{region_code}/composition`           | `&snapshot_date=YYYY-MM-DD?`                                     | `StatsRegionComposition`       | `current_active_user` |

Empty-DB-404 contract: every route raises
`HTTPException(404, "no snapshots ingested yet")` when
`resolve_snapshot_date(session, explicit) is None` AND no explicit
`snapshot_date` was supplied (matches `fleet-overview-dashboard` REQ-7
verbatim). Path-level `region_code` not present in either lookup →
`404 {"detail": "region not found"}` (REQ-3 / REQ-4 acceptance). Invalid
`granularity` → 422 from FastAPI/pydantic literal validation.

Granularity inference for the per-region routes: the `region_code` is
looked up first in `apskritis.code`, then `savivaldybe.code`. If only
one lookup matches, that's the granularity. If both match (theoretical
ambiguity), county wins — documented in the route docstring per REQ-3.
Neither matches → 404.

OpenAPI delta is auto-regenerated; the frontend client is regenerated
via `make generate-client`. The carve-out in `lib/regional.ts` does
NOT use the generated client (matches the precedent set by
`lib/dashboard.ts`).

## GeoJSON join keys

REQ-18 requires a stable property on each `Feature` that joins to the
`region_code` from REQ-1 / REQ-2. Source `AlgimantasZilinskas/Lithuania-GeoJSON`
schema:

- `lt-counties.geojson` features carry `properties.code` (3-letter
  county code, e.g. `"VIL"`, `"KAU"`) — joins directly to
  `apskritis.code`. **Documented join key: `feature.properties.code`.**
- `lt-municipalities.geojson` features carry `properties.name` (LT
  municipality name as stored, e.g. `"Vilniaus m. sav."`) — joins
  directly to `savivaldybe.code`. **Documented join key:
  `feature.properties.name`.**

If the implementer's source-vetting task (T08) discovers the upstream
schema differs (possible — the repo has had revisions), the join key
is recorded in `frontend/src/assets/geo/README.md` and the
`<RegionalMap>` component picks the property by granularity. Test
asserts the join produces non-zero matches for the `sample-50.csv`
fixture during the qa-engineer browser-probe (REQ-16).

## Bundle-size budget

Frozen at ~60 KB gzipped for the Leaflet trio on the `/regional` route
(spec § Constraints, Human-approved callout):

| Asset                       | gzipped | notes                                                      |
|-----------------------------|---------|------------------------------------------------------------|
| `leaflet` runtime JS        | ~42 KB  | tree-shaken — only `Map`/`TileLayer`/`GeoJSON` paths in v1 |
| `leaflet/dist/leaflet.css`  | ~14 KB  | imported once at app boot                                  |
| `react-leaflet`             | ~5 KB   | thin wrapper, peer-deps React 18 (locked)                  |
| `lt-counties.geojson`       | ≤60 KB  | 10 features; size cap ≤200 KB raw on disk                  |
| `lt-municipalities.geojson` | ≤200 KB | 60 features; topology-simplified if needed                 |

Any future map-plugin addition (clustering, heatmaps, draw, marker
plugins) requires a follow-up `/spec` to re-baseline the budget. The
qa-engineer browser-probe Pass 1 records the actual transferred bytes
for the regional route as a sanity check.

## Test strategy

- **Unit (backend)**:
  - `test_urban_municipalities_membership` — assert
    `len(URBAN_MUNICIPALITIES) == 5` AND set-equality against the
    canonical 5-string set verbatim (catches accidental edits — extra
    entry, missing entry, casing drift).
  - `test_regional_helpers` — direct tests of `stats_by_region`,
    `stats_by_region_composition`, `stats_region_brands`,
    `stats_region_composition` against `sample-regional.csv` ingested
    via the testcontainer + `Base.metadata.create_all` pattern.
- **Integration (backend)**: 5 happy-path tests (one per endpoint, REQ-1
  to REQ-5) + 5 empty-DB-404 tests (REQ-6) + 1 unauthenticated-401 test
  + 1 invalid-granularity-422 test + 1 unknown-region-code-404 test.
  Total ~13 cases in `test_regional.py`.
- **Frontend unit**: one vitest per widget component asserting the
  expected Recharts primitive (or, for `RegionalMap.test.tsx`, the
  three mocked react-leaflet primitives and their props), the
  byte-exact title, and the click-handler wiring.
- **Frontend integration**: `-regional-flow.test.tsx` mocks all 6
  endpoints + `/snapshots/latest`; mounts the route; asserts the
  6 widgets render, the granularity toggle flips both the bar-chart
  layout AND the GeoJSON `data` prop, the drill-down click sets
  `?region=`, and the loading / error / empty branches each fire
  with the byte-exact frozen UI string.
- **Frontend sidebar**: a vitest assertion in the route test (or a
  dedicated `Sidebar.test.tsx` extension) confirms BOTH the presence of
  the `/regional` link AND the absence of any `/regions` link in the
  rendered sidebar markup, guarding the REQ-7 "no transient state"
  contract at the unit level.
- **E2E (browser-probe, qa-engineer, ADR-0020)**: two-pass run per
  REQ-16, including the map-specific assertions (SVG paths present,
  OSM tile 200, no leaflet console errors, both attributions visible).
  Findings appended to `docs/specs/dashboard-regional/notes.md`. NOT a
  `/loop` gate.

## Risks & rollback

- **Risk**: react-leaflet 4.x → 5.x silent bump breaks React 18.
  - **Mitigation**: pinned to `^4.2.1` in `package.json`; explicit
    non-goal in spec; `npm-deprecation` warnings would surface in `npm
    install` output. T03 includes a smoke check that `npm run build`
    passes after install.
- **Risk**: Vendored municipalities GeoJSON exceeds 200 KB.
  - **Mitigation**: T08 explicitly verifies the file size and runs
    `mapshaper -simplify 25%` (or equivalent topology simplification)
    if needed. Falls back to Natural Earth subset (public domain,
    coarser) per REQ-18 — credit caption changes accordingly.
- **Risk**: Municipality `region_code` casing / diacritics mismatch
  between `savivaldybe.code` and GeoJSON `properties.name` (e.g.
  `"VILNIAUS M. SAV."` vs `"Vilniaus m. sav."`).
  - **Mitigation**: T10 (RegionalMap component) test asserts a non-empty
    join for the fixture; if the join fails, the implementer documents
    a normalisation function in `RegionalMap.tsx` and updates the
    GeoJSON README. SQL-side comparison stays case-sensitive.
- **Risk**: 60-bucket horizontal bar chart visual tail-cutoff.
  - **Mitigation**: `max-height: 600px; overflow-y: auto` per REQ-10
    acceptance; vitest test asserts the data attribute / class.
- **Risk**: Browser-probe map assertions fail in jsdom-only test
  pre-flights (missing canvas, missing window.matchMedia).
  - **Mitigation**: vitest mocks the three react-leaflet primitives so
    no real Leaflet code runs in unit tests. SVG / tile-200 assertions
    are reserved for the qa-engineer browser-probe pass (real Chromium
    via Playwright MCP, ADR-0020).
- **Risk**: OSM tile usage policy breach if `/regional` is hammered.
  - **Mitigation**: dashboard is auth-gated (`current_active_user`);
    expected per-user request volume is well under the OSM Foundation's
    "tens of millions of tiles per day" public threshold. Documented
    in `notes.md` for future reference; no code-level rate limit in v1.
- **Rollback**: `git revert <commit-range>` is safe — no DB migration.
  Removing the 3 frontend deps (`npm uninstall leaflet react-leaflet
  @types/leaflet`) and dropping the `frontend/src/assets/geo/` dir
  fully unwinds the map. The sidebar replacement (T14) is a single
  edit to revert. Backend rollback is `git revert` only.

## Dependencies

- `docs/specs/dashboard-regional/spec.md` — this design realizes it.
- `docs/specs/data-ingestion-tp/spec.md` — REQ-1
  (`vehicle_age_years` materialized column), REQ-2 (indexes), REQ-11
  (`resolve_snapshot_date` snapshot-default), REQ-13 (identity columns).
- `docs/specs/fleet-overview-dashboard/spec.md` — convention donor for
  snapshot-default, 404 empty-state, byte-exact UI strings, Chakra
  Spinner/Alert + Retry button styling, qa-engineer browser-probe
  shape.
- `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005`
  (uv), `0006` (gate aggregation), `0007` (auth), `0012` (TanStack
  Router), `0014` (Argon2), `0020` (browser-probe).

## Decisions recorded

No new ADR for this spec — Leaflet selection was a one-off human
approval captured in the spec body's "Human-approved 2026-04-27"
callout (Constraints), not promoted to ADR because it does not affect
≥2 features (per CLAUDE.md ADR threshold). If a follow-up dashboard
also needs map widgets, an ADR will be raised at that point to
generalize the choice.

# Design: Regional Drill-Down Micro-Dashboard

> Realizes [spec.md](./spec.md). Written by `planner` agent, 2026-04-29.

## Approach

This spec extends — never modifies — the existing Regional Distribution dashboard
(`/regional`). The chosen approach is **6 new sibling helpers + 6 new sibling routes
+ 1 panel container component** that all reuse proven patterns from
`dashboard-regional`:

- **Backend.** Each new endpoint mounts under `/api/v1/vehicles/stats/region/{code}/{aspect}`
  alongside the existing `…/brands` and `…/composition` routes. Helpers live in
  `backend/app/modules/vehicles/regional.py` (the module already housing region-scoped
  helpers); each helper performs a single SQL `GROUP BY` (or scalar aggregate) against
  `vehicle_snapshots`, scoped via the same `apskritis_id` / `savivaldybe` granularity-
  inference dance used by `stats_region_brands` and `stats_region_composition`. The
  inference helper is extracted into a small shared `_resolve_region(...)` utility so
  the 6 new helpers don't duplicate the county-then-municipality lookup. The
  `origin-mix` helper (REQ-6) calls the Wave 1 `_classify_origin_bloc()` helper from
  `services.py` rather than inlining a `CASE WHEN`. The `ev-adoption` helper (REQ-3)
  reuses the EV predicate (`elektrine_tp.code == 'T'`) already wired into the global
  `stats_ev_adoption_by_year` helper.
- **Frontend.** A new `<RegionDrillDownPanel>` container fans out 6 `useQuery` calls
  (one per endpoint via factories added to `lib/regional.ts`) and renders 6 widgets
  in a single-column `<VStack>` per ADR-0027. The panel mounts directly below the
  existing `SimpleGrid` of main widgets in `routes/_layout/regional.tsx`, gated on
  `selectedRegion !== undefined && isRealRegion(selectedRegion)`. Auto-scroll into
  view fires once per *selection-change* via a `useEffect` keyed on the previous
  region (tracked in a ref). Toggle behaviour (re-click to clear) lives in the
  existing `onRegionSelect` handler, which becomes idempotent against the current
  selection. The granularity-aware re-query is automatic — the 6 query factories key
  on `(code, granularity)` so a granularity flip invalidates the cache by key change,
  not by manual eviction. An `unknown region` 404 from any of the 6 queries triggers
  a unified clear-and-collapse effect (drops `?region=` and surfaces the panel-error
  banner only if the panel is still mounted on the next render).
- **Heatmap reuse decision.** The brand-axis `<AgeMileageHeatmapPerBrand>` shipped by
  `polish-brand-model` is **NOT reused** here. The brand variant requires a brand
  filter and renders one heatmap *per brand*; the region-scoped variant has no brand
  axis and the data shape (`items: [{age_bucket, mileage_bucket, count}]`) is the
  same flat 2-axis matrix the `dashboard-age-mileage` component already consumes.
  Shipping a small dedicated `<RegionAgeMileageHeatmap>` (~80 LOC, mostly a Chakra
  `Grid` with cells coloured by `count`) is cleaner than threading a region-scoped
  prop through the brand component's existing API.

## Architecture

```mermaid
flowchart LR
    Client[regional.tsx route] -->|6 parallel useQuery| QF[lib/regional.ts<br/>6 new query factories]
    QF -->|GET /stats/region/{code}/...| RT[routes.py<br/>6 new handlers]
    RT -->|resolve_snapshot_date| SVC[services.py]
    RT -->|6 helpers| RG[regional.py<br/>6 new helpers + _resolve_region]
    RG -->|SQL GROUP BY| DB[(vehicle_snapshots<br/>+ apskritis lookup)]
    SVC -->|_classify_origin_bloc| RG
    RT -->|UnknownRegionError → 404 unknown region| Client
    Client -->|isRealRegion + region selected| Panel[RegionDrillDownPanel<br/>6 widgets, VStack ADR-0027]
    Panel --> W1[RegionAgeMileageHeatmap]
    Panel --> W2[RegionFuelMixChart]
    Panel --> W3[RegionEvAdoptionChart]
    Panel --> W4[RegionTopModelsChart]
    Panel --> W5[RegionAvgAgeKpi]
    Panel --> W6[RegionOriginMixDonut]
```

## File plan

### Create — backend

- `backend/app/modules/vehicles/regional.py` — **extend** with 6 new helpers
  (`stats_region_age_mileage`, `stats_region_fuel_mix`, `stats_region_ev_adoption`,
  `stats_region_top_models`, `stats_region_avg_age`, `stats_region_origin_mix`)
  and a private `_resolve_region(session, snapshot_date, region_code) -> tuple[granularity, county_id|savivaldybe]`
  helper extracted from the existing `stats_region_brands` lookup-then-dispatch
  prologue. The 2 existing helpers (`stats_region_brands`,
  `stats_region_composition`) refactor to call `_resolve_region` so all 8
  region-scoped helpers share the same inference contract.
- `backend/tests/vehicles/test_routes_region_age_mileage.py` — new file (TDD-red
  test first, REQ-1).
- `backend/tests/vehicles/test_routes_region_fuel_mix.py` — REQ-2.
- `backend/tests/vehicles/test_routes_region_ev_adoption.py` — REQ-3.
- `backend/tests/vehicles/test_routes_region_top_models.py` — REQ-4.
- `backend/tests/vehicles/test_routes_region_avg_age.py` — REQ-5.
- `backend/tests/vehicles/test_routes_region_origin_mix.py` — REQ-6 (Wave 1 dep).
- `backend/tests/vehicles/test_routes_region_drilldown_smoke.py` — cross-endpoint
  smoke (REQ-7 + 6 endpoints fan-out parity).

### Create — frontend

- `frontend/src/components/Regional/RegionAgeMileageHeatmap.tsx` — new heatmap
  widget (Chakra `Grid` cells; no brand axis).
- `frontend/src/components/Regional/RegionAgeMileageHeatmap.test.tsx` — co-located
  test.
- `frontend/src/components/Regional/RegionFuelMixChart.tsx` + `.test.tsx`.
- `frontend/src/components/Regional/RegionEvAdoptionChart.tsx` + `.test.tsx`.
- `frontend/src/components/Regional/RegionTopModelsChart.tsx` + `.test.tsx`.
- `frontend/src/components/Regional/RegionAvgAgeKpi.tsx` + `.test.tsx`.
- `frontend/src/components/Regional/RegionOriginMixDonut.tsx` + `.test.tsx`.
- `frontend/src/components/Regional/RegionDrillDownPanel.tsx` — container.
- `frontend/src/components/Regional/RegionDrillDownPanel.test.tsx` — panel-level
  test (mount/unmount, error banner, scroll spy).

### Modify — backend

- `backend/app/modules/vehicles/routes.py` — append 6 new `@router.get(...)`
  handlers below the existing `…/composition` handler. Each route resolves
  `snapshot_date`, calls the matching helper inside a `try/except UnknownRegionError`,
  maps the exception to `HTTPException(404, detail="unknown region")`. Empty-DB
  → `HTTPException(404, detail="no snapshots ingested yet")` precedes the
  region-resolution call.
- `backend/app/modules/vehicles/schemas.py` — add 6 new Pydantic response models
  (`StatsRegionAgeMileage`, `StatsRegionFuelMix`, `StatsRegionEvAdoption`,
  `StatsRegionTopModels`, `StatsRegionAvgAge`, `StatsRegionOriginMix`) plus their
  per-row item models. Snake_case wire-format preserved.

> **404-string note.** The existing `stats_region_brands` /
> `stats_region_composition` routes ship `{"detail": "region not found"}`.
> The spec for *this* feature mandates byte-exact `{"detail": "unknown region"}`
> for the 6 new endpoints (decision 6, REQ-1..6 acceptance bullets). The
> implementer ships the new endpoints with `"unknown region"` exactly as
> specified. The 2 existing endpoints are NOT changed (non-goal). The
> drift in error strings between the 2 old endpoints and the 6 new ones
> is intentional per the spec; flagged as a known minor inconsistency in
> Risks below.

### Modify — frontend

- `frontend/src/lib/regional.ts` — append 6 new query-option factories
  (`regionAgeMileageQueryOptions`, `regionFuelMixQueryOptions`,
  `regionEvAdoptionQueryOptions`, `regionTopModelsQueryOptions`,
  `regionAvgAgeQueryOptions`, `regionOriginMixQueryOptions`) plus matching
  TypeScript response interfaces. Each factory keys under
  `[...regionalQueryKeyPrefix, "region", code, "drill-down", aspect, granularity]`
  so cache hits don't bleed across granularities. Each factory throws
  `RegionalEmptyError` on empty-DB 404 (existing pattern). A new module-level
  constant `REGION_DRILL_DOWN_KEY = ["vehicles", "regional", "drill-down"]`
  is exported for the panel's prefix-invalidate Retry handler.
- `frontend/src/routes/_layout/regional.tsx` — mount `<RegionDrillDownPanel
  code={selectedRegion} granularity={granularity} onUnknownRegion={onClearRegion} />`
  directly below the existing main `SimpleGrid`. Gate on
  `widgetsEnabled && selectedRegion !== undefined && isRealRegion(selectedRegion)`.
  Adjust `onRegionSelect` to be a toggle: if the click target equals
  `search.region`, call `onClearRegion()` instead.
- `frontend/src/routes/_layout/-regional-flow.test.tsx` — extend with the
  drill-down scenario (REQ-18).

## Data model

### New backend Pydantic schemas

```python
class RegionAgeMileageCell(BaseModel):
    age_bucket: str
    mileage_bucket: str
    count: int

class StatsRegionAgeMileage(BaseModel):
    snapshot_date: date
    region_code: str
    granularity: Granularity  # existing Literal["county", "municipality"]
    items: list[RegionAgeMileageCell]

class RegionFuelMixItem(BaseModel):
    fuel_category: str
    count: int

class StatsRegionFuelMix(BaseModel):
    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionFuelMixItem]

class RegionEvAdoptionItem(BaseModel):
    year: int
    ev_pct: float       # 0.0..1.0, 4-dp
    ev_count: int
    total: int

class StatsRegionEvAdoption(BaseModel):
    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionEvAdoptionItem]   # exactly 10 entries

class RegionTopModelItem(BaseModel):
    marke: str
    komercinis_pav: str
    count: int

class StatsRegionTopModels(BaseModel):
    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionTopModelItem]   # ≤ 10

class StatsRegionAvgAge(BaseModel):
    snapshot_date: date
    region_code: str
    region_name: str | None
    granularity: Granularity
    avg_age_years: float | None  # rounded to 1 dp
    count: int

class RegionOriginMixItem(BaseModel):
    bucket: Literal["Domestic", "EU", "Non-EU", "Unknown"]
    count: int

class StatsRegionOriginMix(BaseModel):
    snapshot_date: date
    region_code: str
    granularity: Granularity
    items: list[RegionOriginMixItem]   # exactly 4 entries, fixed order
```

### New frontend types

The TypeScript interfaces in `frontend/src/lib/regional.ts` mirror the Python
schemas verbatim (snake_case preserved across the boundary, same convention as
the existing `StatsRegionBrands` / `StatsRegionComposition`).

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/region/{code}/age-mileage` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsRegionAgeMileage` | session cookie |
| GET | `/api/v1/vehicles/stats/region/{code}/fuel-mix` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsRegionFuelMix` | session cookie |
| GET | `/api/v1/vehicles/stats/region/{code}/ev-adoption` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsRegionEvAdoption` | session cookie |
| GET | `/api/v1/vehicles/stats/region/{code}/top-models` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsRegionTopModels` | session cookie |
| GET | `/api/v1/vehicles/stats/region/{code}/avg-age` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsRegionAvgAge` | session cookie |
| GET | `/api/v1/vehicles/stats/region/{code}/origin-mix` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsRegionOriginMix` | session cookie |

**Error shapes** (byte-exact for both decisions 6 and REQ-1..6 acceptance):

- 404 empty-DB: `{"detail": "no snapshots ingested yet"}`
- 404 unknown-region: `{"detail": "unknown region"}` (note: differs from existing
  `…/brands` and `…/composition`'s `"region not found"` — see "404-string note" above).
- 401: standard fastapi-users `{"detail": "Unauthorized"}` (auth dep).

OpenAPI delta auto-generates; frontend client regenerates via `make generate-client`
(though the hand-rolled `lib/regional.ts` factories mean the generator is not on
the critical path).

## Test strategy

### Backend (pytest, async test client)

- **Per-endpoint integration tests** (one file per endpoint, T01–T06):
  - **Happy path**: seed fixture (small `VehicleSnapshot` set covering the
    region), assert envelope shape + sort order + every byte-exact field.
  - **Empty-DB 404**: assert `404 {"detail": "no snapshots ingested yet"}`
    byte-exact. Reuse the empty-DB fixture pattern from
    `tests/vehicles/test_routes_*.py` (latest snapshot fixture absent).
  - **Unknown region 404**: hit the endpoint with `code="ZZZ"` against a
    populated snapshot, assert `404 {"detail": "unknown region"}` byte-exact.
  - **Granularity inference**: assert that a county code (e.g. `"VIL"`)
    surfaces `"granularity": "county"` and a municipality string
    (e.g. `"Vilniaus m. sav."`) surfaces `"granularity": "municipality"`.
  - **Auth**: 401 without session cookie (one assertion per file is enough;
    every endpoint shares the same `current_active_user` dep).
- **Cross-endpoint smoke** (T07): single fixture set, fire all 6 endpoints
  with the same `code` and `snapshot_date`, assert all return 200 with
  matching `snapshot_date`, `region_code`, `granularity` triples — proves
  the 6 helpers share the same `_resolve_region` contract.
- **REQ-6 origin-mix Wave 1 cross-check** (inside T06): assert that
  `stats_region_origin_mix` and `stats_origin_bloc_breakdown` (Wave 1)
  return THE SAME 4 buckets in THE SAME order for the global "all regions"
  union — proves the spec decision 7 single-helper contract.

### Frontend (vitest + jsdom, react-query, `renderWithProviders`)

- **6 widget unit tests** (T09–T14, ~20 LOC each): mount the widget with
  hand-crafted `data`, assert the byte-exact title (Frozen UI strings) +
  the expected Recharts primitive (`BarChart`, `LineChart`, `PieChart`) or
  Chakra `Grid` (heatmap) is present in the DOM.
- **Panel container test** (T15): mounts `<RegionDrillDownPanel>` standalone
  with `vi.spyOn(globalThis, "fetch")` returning the 6 fixtures; asserts
  all 6 widgets render in a single-column VStack (`data-testid` count + DOM
  order); asserts `Drill-down: {region_name}` byte-exact header; asserts
  `scrollIntoView` was called once with `{behavior: "smooth", block: "start"}`;
  asserts that one mock rejecting surfaces the byte-exact
  `Failed to load drill-down data.` banner with a Retry button.
- **Route mount + URL state + granularity re-query** (T16): extends
  `frontend/src/routes/_layout/-regional.test.tsx` (or its sibling) with
  three scenarios:
  1. Mount `?region=VIL` → panel present + 6 fetches fired.
  2. Mount without `?region=` → panel absent + zero drill-down fetches.
  3. Toggle granularity while a region is selected → 6 fetches re-issue
     keyed on the new granularity.
- **Integration flow** (T17): `frontend/src/routes/_layout/-regional-flow.test.tsx`
  is extended with: select region → assert all 6 widgets mount; toggle
  granularity → if the test mocks an `unknown region` 404 on one of the 6,
  assert panel unmounts + `?region=` removed from the URL; re-click same
  county → assert panel toggles off.

### Auto-scroll mechanism

Implemented as `useEffect` keyed on `regionCode` with a `useRef` holding the
previous code. On `prev !== current && current !== undefined`, call
`panelRef.current?.scrollIntoView({behavior: "smooth", block: "start"})`. Then
update the previous-ref. This fires exactly once per selection-change (not on
re-render and not on granularity flip while the same code is selected). Test
spy on `Element.prototype.scrollIntoView` (jsdom doesn't implement it natively
— a vi.fn polyfill is installed in `beforeEach`).

### E2E

Not in scope. The qa-engineer agent runs Playwright manually via the browser-probe
flow per ADR-0020; not a `/loop` gate per ADR-0002.

## Risks & rollback

- **Risk**: panel mount/unmount + auto-scroll + granularity-aware re-query is
  the most complex frontend logic in this spec. Three separate behaviours
  intersect on a single component.
  - **Mitigation**: each behaviour gets its own dedicated test in T15 / T16 /
    T17 with explicit fail-mode assertions. The auto-scroll test spies on
    `scrollIntoView` to catch double-fires; the granularity test mocks an
    `unknown region` 404 to catch missed cleanup; the toggle test simulates
    two consecutive clicks to catch idempotence regressions.
- **Risk**: Wave 1 `polish-data-quality` not landing before this spec's REQ-6
  task starts → test fixture for `_classify_origin_bloc()` doesn't exist.
  - **Mitigation**: T06 carries a hard `Depends` on Wave 1 in `tasks.md`; the
    /loop orchestrator will block T06 from starting until Wave 1's matching
    helper task is ✅. T01..T05 + T07..T17 do NOT depend on Wave 1 and CAN
    proceed in parallel.
- **Risk**: 404-string drift between the 2 existing region-scoped endpoints
  (`"region not found"`) and the 6 new ones (`"unknown region"`).
  - **Mitigation**: spec decision 6 makes the new string authoritative; the
    drift is documented in the design (above) and the 2 existing endpoints
    are explicitly out-of-scope per "Non-goals". A follow-up spec can
    reconcile them.
- **Risk**: 6 parallel fan-out queries on every selection-change blow past
  the <1s p95 budget for the regional dashboard.
  - **Mitigation**: each helper is a single `GROUP BY` (or scalar aggregate)
    with no joins beyond the existing indexed FKs. Spec constraint pins the
    ≤1s p95 target; the implementer benchmarks against the 2.4M-row
    dataset before flipping the cross-endpoint smoke task to ✅.
- **Risk**: `<AgeMileageHeatmapPerBrand>` reuse temptation introduces a
  coupling between this spec and `polish-brand-model`.
  - **Mitigation**: planner pins reuse-NO in this design (§ Approach). The
    new `<RegionAgeMileageHeatmap>` is region-scoped, ~80 LOC, and shares
    nothing structural with the brand-axis variant.
- **Rollback**: `git revert <commit-range>` is safe. No new alembic migrations
  (existing indexes from `data-ingestion-tp` REQ-2 cover all 6 new aggregate
  queries). The 6 new query-option factories in `lib/regional.ts` are pure
  additions — removing them does not affect the 4 existing factories.

## Dependencies

Upstream specs that MUST be done first:
- `docs/specs/polish-data-quality/spec.md` — REQ-4 ships `_classify_origin_bloc()`
  SQL helper consumed by THIS spec's REQ-6. Hard `Depends` on T06 in
  `tasks.md`. Wave 1 task → Wave 2 task.

Upstream specs already shipped (no blocker):
- `docs/specs/dashboard-regional/spec.md` — host route + 2 existing region-scoped
  endpoints + `isRealRegion` helper.
- `docs/specs/dashboard-age-mileage/spec.md` — bucket constants for REQ-1.
- `docs/specs/data-ingestion-tp/spec.md` — REQ-2 indexes; REQ-11
  `resolve_snapshot_date`.
- `docs/specs/dashboard-fuel-emissions/spec.md` — EV predicate reused by REQ-3.
- `docs/specs/table-foundation/spec.md` — `<DataTable>` retry-button styling
  reused in REQ-15.

Sibling specs (NOT a blocker):
- `docs/specs/polish-brand-model/spec.md` — REQ-4 ships
  `<AgeMileageHeatmapPerBrand>`. Planner decision: NOT REUSED here (see
  Approach § Heatmap reuse decision).

## Decisions recorded

- **ADR-0025** — Domestic-bucket rule. Consumed by REQ-6 via the Wave 1
  `_classify_origin_bloc()` helper.
- **ADR-0027** — Single-graph-per-row. Pinned by REQ-14 (panel is
  full-width VStack).
- **ADR-0021** — Chakra UI v3 + theme tokens. Constraint on every widget.
- **ADR-0020** — Browser-probe is qa-engineer scope, not `/loop` gate.
- **ADR-0002** — `/loop` gates limited to `make check`.

## Change log

- 2026-04-29 — initial design from approved spec.md (18 REQs, 0 open
  questions). 18 ordered tasks. Hard Wave 1 dependency on
  `polish-data-quality` for T06 only.

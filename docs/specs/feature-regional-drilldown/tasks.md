# Tasks: Regional Drill-Down Micro-Dashboard

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Backend: `/stats/region/{code}/age-mileage` (REQ-1)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/regional.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_routes_region_age_mileage.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_routes_region_age_mileage.py -v` — all green
- **Description**:
  - **Write failing test FIRST (TDD-red)**: REQ-1 happy path — seed a small
    `VehicleSnapshot` fixture for county `"VIL"` covering the 7×6 age×mileage
    matrix; assert envelope shape `{snapshot_date, region_code, granularity,
    items: [{age_bucket, mileage_bucket, count}, ...]}`; assert items exclude
    zero-count cells; assert byte-exact `age_bucket` / `mileage_bucket`
    label set matches `dashboard-age-mileage` decisions 1+2.
  - Add empty-DB-404 test asserting byte-exact `{"detail": "no snapshots ingested yet"}`.
  - Add unknown-region-404 test (`code="ZZZ"`) asserting byte-exact
    `{"detail": "unknown region"}` (note: differs intentionally from the
    existing `…/brands` and `…/composition` `"region not found"` — see
    design.md "404-string note").
  - Extract a private `_resolve_region(session, snapshot_date, region_code)`
    helper out of the existing `stats_region_brands` lookup-then-dispatch
    prologue. The 2 existing helpers may be refactored to call it; doing so
    is in-boundary IFF no behavioural change. The new helper raises
    `UnknownRegionError` (existing class) on no-match.
  - Implement `regional.stats_region_age_mileage(session, snapshot_date, region_code)`
    as a single SQL `GROUP BY (age_bucket_expr, mileage_bucket_expr)` over
    rows scoped by the resolved region. Reuse the existing age/mileage
    bucket SQL expressions from `app.modules.vehicles.stats` (do NOT duplicate).
  - Add the new Pydantic schemas `RegionAgeMileageCell` + `StatsRegionAgeMileage`
    to `schemas.py`.
  - Mount the new route in `routes.py` directly below the existing
    `…/composition` handler. Auth dep: `current_active_user`. Catch
    `UnknownRegionError` and map to 404 with byte-exact `"unknown region"`.
  - DO NOT touch any other endpoint or test file in this task.

## T02 — Backend: `/stats/region/{code}/fuel-mix` (REQ-2)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/regional.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_routes_region_fuel_mix.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_routes_region_fuel_mix.py -v` — all green
- **Description**:
  - **Write failing test FIRST**: REQ-2 happy path — seed fixture for
    county `"VIL"` covering `Petrol` / `Diesel` / `Electric` / `Hybrid` rows;
    assert envelope `{snapshot_date, region_code, granularity, items:
    [{fuel_category, count}, ...]}` sorted by `count` desc; assert per-row
    envelope matches `/stats/by-fuel`'s `(fuel_category, count)` shape
    verbatim (so the existing fuel-mix chart can reuse it).
  - Add empty-DB-404 + unknown-region-404 tests (same byte-exact bodies
    as T01).
  - Implement `regional.stats_region_fuel_mix(...)` as a single
    `GROUP BY fuel_category` over region-scoped rows. Reuse `_resolve_region`
    from T01.
  - Add `RegionFuelMixItem` + `StatsRegionFuelMix` schemas.
  - Mount route below T01's. DO NOT touch T01's tests/files beyond
    importing the shared helper.

## T03 — Backend: `/stats/region/{code}/ev-adoption` (REQ-3)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/regional.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_routes_region_ev_adoption.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_routes_region_ev_adoption.py -v` — all green
- **Description**:
  - **Write failing test FIRST**: REQ-3 happy path — seed fixture for
    county `"VIL"` with rows spanning the trailing 10 years ending at the
    snapshot's calendar year; assert envelope
    `{snapshot_date, region_code, granularity, items: [{year, ev_pct,
    ev_count, total}, ...]}` sorted ascending by `year` with EXACTLY 10
    entries (zero-row years zero-filled with `total=0`, `ev_count=0`,
    `ev_pct=0.0`); assert `ev_pct` is rounded to 4 dp; assert
    `ev_pct = ev_count / total` (or 0.0 when `total == 0`).
  - Add empty-DB-404 + unknown-region-404 tests.
  - Implement `regional.stats_region_ev_adoption(...)` reusing the EV
    predicate (`elektrine_tp.code == 'T'`) already wired in
    `stats.stats_ev_adoption_by_year` — extract a small private
    `_ev_count_expr()` helper from there if it's not already a reusable
    constant, otherwise inline the same predicate. DO NOT duplicate the
    predicate logic by introducing a new variant.
  - Add `RegionEvAdoptionItem` + `StatsRegionEvAdoption` schemas.
  - Window math: `[snapshot_year - 9, snapshot_year]` inclusive — 10
    buckets, year-padded in Python after the SQL.

## T04 — Backend: `/stats/region/{code}/top-models` (REQ-4)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/regional.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_routes_region_top_models.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_routes_region_top_models.py -v` — all green
- **Description**:
  - **Write failing test FIRST**: REQ-4 happy path — seed fixture for
    county `"VIL"` covering ≥ 11 distinct `(MARKE, KOMERCINIS_PAV)` pairs;
    assert envelope `{snapshot_date, region_code, granularity, items:
    [{marke, komercinis_pav, count}, ...]}` sorted desc by `count`,
    EXACTLY 10 entries (the 11th is dropped); assert `Nuasmeninta` rows
    pass through (one fixture row marked `Nuasmeninta` and asserted
    present in items if it ranks ≤ 10).
  - Add empty-DB-404 + unknown-region-404 tests.
  - Implement `regional.stats_region_top_models(...)` as a single
    `GROUP BY (marke, komercinis_pav)` LIMIT 10.
  - Add `RegionTopModelItem` + `StatsRegionTopModels` schemas.

## T05 — Backend: `/stats/region/{code}/avg-age` (REQ-5)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/regional.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_routes_region_avg_age.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_routes_region_avg_age.py -v` — all green
- **Description**:
  - **Write failing test FIRST**: REQ-5 happy path — assert envelope
    `{snapshot_date, region_code, region_name, granularity, avg_age_years,
    count}` where `avg_age_years` is rounded to 1 dp, `region_name` is
    `region_description_en` for a county code (e.g. `"VIL"` →
    `"Vilnius County"`) and the raw `SAVIVALDYBE` string for a municipality.
  - Assert NULL-only edge: when every row has NULL `vehicle_age_years`,
    `avg_age_years` is `null` and `count` still reports the total row
    count.
  - Add empty-DB-404 + unknown-region-404 tests.
  - Implement `regional.stats_region_avg_age(...)` as a single
    `SELECT AVG(vehicle_age_years), COUNT(*)` scoped to the region. The
    `region_name` resolution piggybacks on `_resolve_region` — extend the
    helper to also return the `region_description_en` value alongside the
    granularity (or add a tiny secondary lookup; implementer's call as
    long as it's a single round-trip).
  - Add `StatsRegionAvgAge` schema (no per-item type — single-figure response).

## T06 — Backend: `/stats/region/{code}/origin-mix` (REQ-6) — **BLOCKED on Wave 1**

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/regional.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_routes_region_origin_mix.py`
- **Depends**: T01, **`polish-data-quality` Wave 1 task that ships `_classify_origin_bloc()`** (hard cross-spec dependency per spec REQ-6 + Constraints "Single source of truth for Domestic")
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_routes_region_origin_mix.py -v` — all green
- **Description**:
  - **Write failing test FIRST**: REQ-6 happy path — seed fixture for
    county `"VIL"` with rows covering all 4 buckets (LTU,
    EU-member ISO3 like `DEU`, Non-EU like `USA`, NULL `KILMES_SALIS`);
    assert envelope `{snapshot_date, region_code, granularity, items:
    [{bucket, count}, ...]}` with EXACTLY 4 items in fixed order
    `Domestic / EU / Non-EU / Unknown` (zero-filled when empty).
  - Add empty-DB-404 + unknown-region-404 tests.
  - **Cross-helper parity assertion** (REQ-6 acceptance + spec decision 7):
    add a test that asserts `regional.stats_region_origin_mix` and
    `services.stats_origin_bloc_breakdown` (Wave 1) return THE SAME 4
    bucket counts when the region scope is unioned to "all rows" — proves
    they share the single `_classify_origin_bloc()` helper.
  - Implement `regional.stats_region_origin_mix(...)` calling
    `services._classify_origin_bloc()` (Wave 1 export) inside the
    `GROUP BY` — DO NOT inline a CASE WHEN.
  - Add `RegionOriginMixItem` + `StatsRegionOriginMix` schemas. The
    `bucket` field is a `Literal["Domestic", "EU", "Non-EU", "Unknown"]`.

## T07 — Backend: cross-endpoint smoke test

- **Status**: ⬜ pending
- **Boundary**: `backend/tests/vehicles/test_routes_region_drilldown_smoke.py`
- **Depends**: T01, T02, T03, T04, T05, T06
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_routes_region_drilldown_smoke.py -v` — all green
- **Description**:
  - Single shared fixture set (county `"VIL"` AND municipality
    `"Vilniaus m. sav."`) hit by all 6 endpoints in one test function.
  - Assert all 6 return 200 with matching `(snapshot_date, region_code,
    granularity)` triples — proves shared `_resolve_region` contract.
  - Assert all 6 return 404 byte-exact `{"detail": "unknown region"}`
    against `code="ZZZ"` (parametrized).
  - Assert all 6 return 404 byte-exact `{"detail": "no snapshots ingested
    yet"}` against an empty DB (parametrized).
  - DO NOT add new helpers/routes; this task is test-only.

## T08 — Frontend: 6 new query-option factories in `lib/regional.ts`

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/lib/regional.ts`, `frontend/src/lib/regional.test.ts`
- **Depends**: T01, T02, T03, T04, T05, T06 (so the 6 backend endpoints exist before the client wires up to them — but T08 may start as soon as T01..T06 are merged; the hard dep is "all 6 endpoints exist")
- **Accept**: `cd frontend && npm test -- src/lib/regional.test.ts` — all green
- **Description**:
  - **Write failing test FIRST**: extend `lib/regional.test.ts` (or create
    if absent) to assert each of the 6 new factories returns a
    `queryOptions` shape with the expected `queryKey` (incl. `code` AND
    `granularity`), URL, and `enabled` semantics.
  - Add 6 new TypeScript interfaces mirroring the Python schemas verbatim
    (`StatsRegionAgeMileage`, `StatsRegionFuelMix`,
    `StatsRegionEvAdoption`, `StatsRegionTopModels`, `StatsRegionAvgAge`,
    `StatsRegionOriginMix`) plus per-row item interfaces.
  - Add 6 new factories: `regionAgeMileageQueryOptions`,
    `regionFuelMixQueryOptions`, `regionEvAdoptionQueryOptions`,
    `regionTopModelsQueryOptions`, `regionAvgAgeQueryOptions`,
    `regionOriginMixQueryOptions`. Each accepts
    `(code: string | undefined, granularity: Granularity)` and:
    - Keys under
      `[...regionalQueryKeyPrefix, "drill-down", aspect, code, granularity]`
      so a granularity flip surfaces a fresh cache miss.
    - Sets `enabled: code !== undefined`.
    - Throws `RegionalEmptyError` on 404 (existing `fetchJson` helper).
  - Export a new `REGION_DRILL_DOWN_KEY = ["vehicles", "regional",
    "drill-down"]` constant for the panel's prefix-invalidate Retry handler.
  - DO NOT touch the existing 4 factories.

## T09 — Frontend: `<RegionAgeMileageHeatmap>` widget (REQ-1 widget side)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Regional/RegionAgeMileageHeatmap.tsx`, `frontend/src/components/Regional/RegionAgeMileageHeatmap.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- src/components/Regional/RegionAgeMileageHeatmap.test.tsx` — all green
- **Description**:
  - **Write failing test FIRST**: ~20 LOC test mounting the widget with
    a hand-crafted `data: StatsRegionAgeMileage` covering 3-4 cells;
    assert byte-exact title `Age × mileage`; assert a Chakra `Grid`
    primitive is in the DOM with the expected number of cells (7×6=42
    standard cells + an `Unknown` row when present).
  - **Heatmap reuse decision** (per design.md): NEW dedicated component,
    NOT a wrap of `<AgeMileageHeatmapPerBrand>` from `polish-brand-model`.
    The region-scoped variant has no brand axis.
  - Render a Chakra `Grid` cell-matrix (same approach as
    `dashboard-age-mileage`'s heatmap). Cells coloured via theme tokens
    (`system.token.var("colors.ui.primary")` opacity-scaled by count).
    `Card.Root` wrapper with `cursor="default"`.
  - Missing cells (zero-count) render as 0 (frontend zero-fills the
    matrix; backend omits zero cells per REQ-1 acceptance).
  - Numeric values: `Intl.NumberFormat("en-US")` + `tabular-nums`.

## T10 — Frontend: `<RegionFuelMixChart>` widget (REQ-2 widget side)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Regional/RegionFuelMixChart.tsx`, `frontend/src/components/Regional/RegionFuelMixChart.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- src/components/Regional/RegionFuelMixChart.test.tsx` — all green
- **Description**:
  - **Write failing test FIRST**: assert byte-exact title
    `Fuel category distribution`; assert a Recharts `BarChart` with bars
    keyed on `fuel_category`.
  - `Card.Root` + `Card.Body` wrapper, theme tokens only, no hex.
  - Tooltip values formatted via `Intl.NumberFormat("en-US")`.

## T11 — Frontend: `<RegionEvAdoptionChart>` widget (REQ-3 widget side)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Regional/RegionEvAdoptionChart.tsx`, `frontend/src/components/Regional/RegionEvAdoptionChart.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- src/components/Regional/RegionEvAdoptionChart.test.tsx` — all green
- **Description**:
  - **Write failing test FIRST**: assert byte-exact title
    `EV adoption (last 10 years)`; assert a Recharts `LineChart` with
    exactly 10 x-axis ticks (one per year).
  - Y-axis: `ev_pct` formatted as percentage (`Intl.NumberFormat` with
    `style: "percent"`).
  - `Card.Root` + theme tokens.

## T12 — Frontend: `<RegionTopModelsChart>` widget (REQ-4 widget side)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Regional/RegionTopModelsChart.tsx`, `frontend/src/components/Regional/RegionTopModelsChart.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- src/components/Regional/RegionTopModelsChart.test.tsx` — all green
- **Description**:
  - **Write failing test FIRST**: assert byte-exact title `Top 10 models`;
    assert a horizontal Recharts `BarChart` (long `MARKE + KOMERCINIS_PAV`
    labels read better horizontally — same precedent as
    `<TopBrandsChart>`).
  - Y-axis labels show `{marke} {komercinis_pav}` concatenation.
  - `Card.Root` + theme tokens.

## T13 — Frontend: `<RegionAvgAgeKpi>` widget (REQ-5 widget side)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Regional/RegionAvgAgeKpi.tsx`, `frontend/src/components/Regional/RegionAvgAgeKpi.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- src/components/Regional/RegionAvgAgeKpi.test.tsx` — all green
- **Description**:
  - **Write failing test FIRST**: assert byte-exact label
    `Average vehicle age (years)`; assert the rendered numeric value
    matches `Intl.NumberFormat("en-US", { maximumFractionDigits: 1 })`
    formatting; assert the sample-size caption renders the formatted
    `count`; assert NULL `avg_age_years` renders an em-dash placeholder
    (or "—") instead of "null".
  - **REQ-14 compliance**: KPI tile is wrapped in `Card.Root` (NOT a raw
    `<Box>`) so the panel's VStack stays uniform.
  - Numeric values use `tabular-nums` inline style per CLAUDE.md
    hot-rule (c).

## T14 — Frontend: `<RegionOriginMixDonut>` widget (REQ-6 widget side)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Regional/RegionOriginMixDonut.tsx`, `frontend/src/components/Regional/RegionOriginMixDonut.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- src/components/Regional/RegionOriginMixDonut.test.tsx` — all green
- **Description**:
  - **Write failing test FIRST**: assert byte-exact title `Origin mix`;
    assert a Recharts `PieChart` with EXACTLY 4 slices in fixed
    `Domestic / EU / Non-EU / Unknown` order; assert zero-count buckets
    still produce a slice (rendered as a hairline / absent area is OK
    but the pie data array still has 4 entries).
  - `Card.Root` + theme tokens. Slice colours from theme tokens (no hex).

## T15 — Frontend: `<RegionDrillDownPanel>` container

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Regional/RegionDrillDownPanel.tsx`, `frontend/src/components/Regional/RegionDrillDownPanel.test.tsx`
- **Depends**: T09, T10, T11, T12, T13, T14
- **Accept**: `cd frontend && npm test -- src/components/Regional/RegionDrillDownPanel.test.tsx` — all green
- **Description**:
  - **Write failing test FIRST**: assert the panel mounts the 6 widgets
    in DOM order inside a single-column `VStack` with each widget's
    `Card.Root` at `width="100%"` (REQ-14); assert byte-exact title
    `Drill-down: {region_name}` (with both county-name and
    municipality-name fixtures); assert REQ-9 fallback (when
    `region_name` is `null`, header falls back to `region_code`); assert
    auto-scroll spy fires once with `{behavior: "smooth", block: "start"}`
    on first mount and DOES NOT fire on rerender (REQ-12); assert error
    banner with byte-exact `Failed to load drill-down data.` + Retry
    button when one of 6 mocks rejects (REQ-15).
  - Props: `{ code: string; granularity: Granularity; onUnknownRegion: () => void }`.
  - Fan out the 6 queries via the T08 factories. All 6 share react-query's
    parallel-execution behaviour (no waterfall).
  - Auto-scroll mechanism: `useRef<HTMLDivElement>` + `useRef<string | undefined>`
    holding previous code; `useEffect` keyed on `code` calls
    `panelRef.current?.scrollIntoView({behavior: "smooth", block: "start"})`
    only when `prev !== current`.
  - On any 404 with `detail === "unknown region"`, call
    `props.onUnknownRegion()` inside an effect (NOT during render — avoid
    React 18 double-effect crash).
  - Retry button invokes
    `queryClient.invalidateQueries({ queryKey: REGION_DRILL_DOWN_KEY })`
    (or equivalent shared prefix per T08), refetching all 6 in one shot.
  - Loading state: aria-label `Loading drill-down data` (Frozen UI string).
  - `data-testid="region-drill-down-panel"` on the outer `Card.Root` so
    REQ-10's "zero DOM presence" test in T16 can assert null absence.

## T16 — Frontend: route mount + URL state + granularity-aware re-query + toggle

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/routes/_layout/regional.tsx`, `frontend/src/routes/_layout/-regional.test.tsx`
- **Depends**: T15
- **Accept**: `cd frontend && npm test -- src/routes/_layout/-regional.test.tsx` — all green
- **Description**:
  - **Write failing test FIRST**: extend `-regional.test.tsx` with three
    scenarios:
    1. Mount `?region=VIL&granularity=county` → assert
       `getByTestId("region-drill-down-panel")` present + 6 fetches fired.
    2. Mount without `?region=` → assert
       `queryByTestId("region-drill-down-panel")` is `null` AND zero
       drill-down fetches fired (REQ-10).
    3. Mount `?region=VIL&granularity=county`, simulate granularity
       toggle to `municipality`, assert all 6 fetches re-issue keyed on
       the new granularity (REQ-11).
  - Mount `<RegionDrillDownPanel code={selectedRegion}
    granularity={granularity} onUnknownRegion={onClearRegion} />`
    directly below the existing main `SimpleGrid`. Gate on
    `widgetsEnabled && selectedRegion !== undefined &&
    isRealRegion(selectedRegion)`.
  - **Toggle behaviour (REQ-13)**: rewrite `onRegionSelect` so that
    re-clicking the currently-selected code clears the selection. The
    `RegionalMap` and `RegionBar` `onClick` handlers are unchanged at
    their call sites — the toggle logic lives in `onRegionSelect`.
  - DO NOT touch the integration flow test in this task — that is T17.

## T17 — Frontend: integration flow test (REQ-18)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/routes/_layout/-regional-flow.test.tsx`
- **Depends**: T16
- **Accept**: `cd frontend && npm test -- src/routes/_layout/-regional-flow.test.tsx` — all green
- **Description**:
  - Extend the existing flow test with a drill-down scenario block:
    1. Mock all 6 new endpoints alongside the existing pointer + 4 region
       endpoints.
    2. Click a county bar → assert all 6 widgets render (one
       `data-testid` assertion per widget) AND `Drill-down: {region_name}`
       header is byte-exact.
    3. Toggle granularity → mock one of the 6 new endpoints to return
       `404 {"detail": "unknown region"}` → assert panel unmounts AND
       `?region=` is removed from the URL (REQ-11).
    4. Click the same county bar twice in succession → assert panel
       mounts after click 1 and unmounts after click 2 (REQ-13).
  - Existing scenarios in the flow test continue to pass (no regression
    on the 5 scenarios already there).

## T18 — Final gate: full `make check` parity

- **Status**: ⬜ pending
- **Boundary**: (gate-only — no source edits unless a check fails; if so, only the failing file may be touched)
- **Depends**: T01, T02, T03, T04, T05, T06, T07, T08, T09, T10, T11, T12, T13, T14, T15, T16, T17
- **Accept**: `make check` — backend AND frontend gates green
- **Description**:
  - Run `make check-backend` and `make check-frontend` end-to-end.
  - Surface any vulture / knip / mypy / deptry / eslint / prettier
    findings introduced by the 17 prior tasks; correct them within the
    smallest possible boundary (e.g. an unused export → remove the
    export; a deptry false-positive → add the package to the ignore list
    with a pinned reason).
  - DO NOT introduce any new functionality in this task.
  - Exit only when the full `make check` returns 0 across BOTH gates.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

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

- (empty)

### T14 notes

- (empty)

### T15 notes

- (empty)

### T16 notes

- (empty)

### T17 notes

- (empty)

### T18 notes

- (empty)

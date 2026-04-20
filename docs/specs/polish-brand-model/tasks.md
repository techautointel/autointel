# Tasks: Polish — Brand & Model Dashboard (Wave 2)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

**Hard prerequisite**: `docs/specs/polish-data-quality` must be ✅ before any task here
starts (Wave 1 → Wave 2 ordering per spec § Dependencies).

---

## T01 — scaffold + write failing test for `<UnknownToggle>` happy path

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Common/UnknownToggle.test.tsx`
- **Depends**: —
- **Accept**: `cd frontend && npm test -- UnknownToggle.test.tsx` — test exists, fails RED with "module not found" for the component under test
- **Description**:
  - Write failing RTL test (TDD) covering: (a) renders the controlled `<Switch>`; (b)
    the `label` prop renders byte-exact via `getByLabelText`; (c) clicking the switch
    calls `onChange(true)` then `onChange(false)`; (d) `helpText` renders when supplied
    and is absent when omitted; (e) initial `checked={false}` renders the off-state
    visual.
  - Test imports from `@/components/Common/UnknownToggle` (file does not yet exist —
    expected RED).
  - Do NOT implement the component yet (T02).

## T02 — implement `<UnknownToggle>` shared component

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/Common/UnknownToggle.tsx`, `frontend/src/components/Common/UnknownToggle.test.tsx`
- **Depends**: T01
- **Accept**: `cd frontend && npm test -- UnknownToggle.test.tsx` GREEN; `cd frontend && npx tsc --noEmit` clean
- **Description**:
  - Implement the controlled component per design.md § "Cross-spec coordination" props
    contract: props are `label: string`, `checked: boolean`, `onChange: (next: boolean)
    => void`, `helpText?: string`.
  - Use Chakra v3 `<Switch>` + `<chakra.label>` polymorph (mirror `FilterModal.tsx`'s
    `ChakraLabel` pattern). Theme tokens only — no hex.
  - Component owns NO state; URL persistence is the parent's responsibility.
  - File path is **frozen** at `frontend/src/components/Common/UnknownToggle.tsx` —
    sibling `polish-fuel-emissions` imports from this exact path.
  - Update T01's test to GREEN by adjusting any test-only fixtures, not the contract.

## T03 — backward-compat regression suite for filter-widening

- **Status**: ⬜ pending
- **Boundary**: `backend/tests/vehicles/test_polish_brand_model_filter_widening.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_polish_brand_model_filter_widening.py -v` — all tests fail RED with "field not present" / "predicate not applied" until T04 lands; suite asserts the pre-existing legacy contracts still hold byte-exact
- **Description**:
  - Pure regression suite written **before** the widening (TDD-red). Pin the existing
    contract:
    - GET `/stats/top-brands?marke=BMW` returns the same shape today (legacy single-axis
      caller — backward compat).
    - GET `/stats/by-fuel` with NO new params returns byte-identical body to today.
    - GET `/stats/top-brands?include_unknown=false` (default) excludes
      `MARKE='Nuasmeninta'` rows — fail RED until T04 implements the predicate.
    - GET `/stats/top-brands?include_unknown=true` includes them.
    - GET `/stats/top-brands?gamybos_metai_gte=2010&gamybos_metai_lte=2020` AND-composes
      with brand filter.
    - GET `/stats/top-brands?gamybos_metai_gte=1899` returns 422 (range bound).
  - Use the existing pytest fixtures from `backend/tests/vehicles/conftest.py` to seed
    the snapshot with at least one `Nuasmeninta` row so the include_unknown branch
    flips the count.

## T04 — extend `BrandModelFilters` + `_apply_brand_model_filters`

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/filters.py`, `backend/tests/vehicles/test_polish_brand_model_filter_widening.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_polish_brand_model_filter_widening.py -v` GREEN; `cd backend && uv run pytest backend/tests/vehicles/test_filters.py backend/tests/vehicles/test_stats_top_brands.py backend/tests/vehicles/test_stats_top_models.py backend/tests/vehicles/test_stats_by_year.py backend/tests/vehicles/test_stats_by_region.py backend/tests/vehicles/test_stats_by_fuel_filtered.py backend/tests/vehicles/test_search.py -v` ALL still GREEN (no regressions); `make check-backend` GREEN
- **Description**:
  - Extend `BrandModelFilters` Pydantic model additively per design.md § "Data model":
    add `include_unknown: bool = False`, `kategorija_klase_code: list[str]`,
    `kilmes_salis: list[str]`, `gamybos_metai_gte/lte: int | None` (range-validated
    1900..2100), `rida_gte/lte: int | None` (`ge=0`).
  - Extend `_apply_brand_model_filters` with matching predicates: direct columns for
    `kilmes_salis` / year range / mileage range; FK-keyed EXISTS for
    `kategorija_klase_code`; AND-append `MARKE != 'Nuasmeninta'` when
    `include_unknown=False`.
  - Do NOT touch `routes.py` — FastAPI auto-resolves the new query params via the
    `Annotated[BrandModelFilters, Query()]` dependency already declared on every brand-
    model handler.
  - Run the existing 6 brand-model endpoint test suites alongside the new regression
    suite — they MUST stay green (additive widening).
  - **Test impact**: zero updates expected to existing test files; if any assert against
    `applied_filters: {}` byte-exactly with a fresh field, capture the diff in this
    task's commit message.

## T05 — RED test for `/stats/age-mileage-heatmap` (REQ-7a)

- **Status**: ⬜ pending
- **Boundary**: `backend/tests/vehicles/test_stats_age_mileage_heatmap.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_age_mileage_heatmap.py -v` — every test fails RED with 404 / route-not-found
- **Description**:
  - Cover: (a) empty DB → 404 byte-exact `{"detail": "no snapshots ingested yet"}`;
    (b) populated snapshot, `?brand=BMW` → returns 42 cells in fixed (7×6) order
    matching DB-5 buckets; (c) no `?brand` → global aggregate (still 42 cells); (d)
    `include_unknown=false` excludes `Nuasmeninta`; (e) `applied_filters` echo present
    when filters are supplied; absent (`{}`) when not.
  - Reuse axis labels from `dashboard-age-mileage` to keep the bucket set consistent
    (import constants if exposed; otherwise re-declare with a pin comment).

## T06 — implement `/stats/age-mileage-heatmap`

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/stats.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_stats_age_mileage_heatmap.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_age_mileage_heatmap.py -v` GREEN; `make check-backend` GREEN
- **Description**:
  - Add `stats_age_mileage_heatmap_per_brand(session, snapshot_date, *, brand=None,
    filters=None)` to `stats.py` — one SQL query: `GROUP BY (age_bucket,
    mileage_bucket)`, pad to 42 cells in fixed order in Python.
  - Append `HeatmapCellItem` + `StatsAgeMileageHeatmapPerBrand` schemas.
  - Append the `GET /stats/age-mileage-heatmap` route to `routes.py` mirroring the
    `/stats/by-year` envelope (snapshot-defaulting + 404 + `Annotated[BrandModelFilters,
    Query()]` + `applied_filters` echo).
  - **Append-only diff hygiene** — add new code at the END of each file; do not
    re-order existing imports or routes.

## T07 — RED + GREEN for `/stats/county-by-top-models` (REQ-7b)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/stats.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_stats_county_by_top_models.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_county_by_top_models.py -v` GREEN; `make check-backend` GREEN
- **Description**:
  - Write failing RED test first (TDD): empty DB 404; populated snapshot returns rows
    keyed by `(komercinis_pav, marke, apskritis_code)` for the global top-10 models ×
    15 county codes; rows where `MARKE` is NULL/empty/`Nuasmeninta` (modulo
    `include_unknown`) are excluded; `applied_filters` echo behaviour mirrors T06.
  - Implement helper `stats_county_by_top_models(session, snapshot_date, *,
    filters=None)` in two SQL passes (top-10 models CTE, then crosstab over apskritis).
  - Append schemas (`CountyByTopModelItem` + `StatsCountyByTopModels`) and the new GET
    route.

## T08 — RED + GREEN for `/stats/avg-mileage-by-reg-year` (REQ-7c)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/stats.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_stats_avg_mileage_by_reg_year.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_avg_mileage_by_reg_year.py -v` GREEN; `make check-backend` GREEN
- **Description**:
  - RED test first: empty DB 404; populated snapshot returns 30 entries asc by
    `reg_year` for the trailing 30-year window `[snapshot_year - 29 .. snapshot_year]`;
    each item has `{reg_year, avg_rida_km, count_with_rida}`; `avg_rida_km` is `null`
    when `count_with_rida == 0`; `Nuasmeninta` exclusion respects `include_unknown`.
  - Implement helper `stats_avg_mileage_by_reg_year(session, snapshot_date, *,
    filters=None)`: derive `reg_year` from `EXTRACT(YEAR FROM PIRM_REG_DATA_LT)` (or
    use `vehicle_age_years` from Wave 1 — clarified by polish-data-quality contract);
    aggregate `AVG(rida)` filtering `rida IS NOT NULL` for the average and counting
    only non-null `rida` rows for `count_with_rida`. Pad missing years to 0/null.
  - Append schemas + GET route.

## T09 — RED + GREEN for `/stats/brand-fuel-mix-over-time` (REQ-7d)

- **Status**: ⬜ pending
- **Boundary**: `backend/app/modules/vehicles/stats.py`, `backend/app/modules/vehicles/routes.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_stats_brand_fuel_mix_over_time.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_brand_fuel_mix_over_time.py -v` GREEN; `make check-backend` GREEN
- **Description**:
  - RED test first: empty DB 404; populated snapshot with `?brand=BMW` returns 20-year
    × N-fuel rows where each year's `share` slices sum to 1.0 ± 1e-6 (assert via
    `pytest.approx`); no `?brand` → global aggregate; `Nuasmeninta` exclusion respects
    `include_unknown`.
  - Implement helper `stats_brand_fuel_mix_over_time(session, snapshot_date, *,
    brand=None, filters=None)`: window `[snapshot_year - 19 .. snapshot_year]`; one
    SQL query GROUP BY `(reg_year, fuel_category)` then post-process per-year totals
    in Python so shares are server-computed.
  - Append schemas + GET route.

## T10 — `Nuasmeninta` exclusion regression suite (REQ-6)

- **Status**: ⬜ pending
- **Boundary**: `backend/tests/vehicles/test_brand_model_unknown_toggle.py`
- **Depends**: T04, T06, T07, T08, T09
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_brand_model_unknown_toggle.py -v` GREEN
- **Description**:
  - Cross-endpoint regression: for each of the 10 endpoints (6 existing + 4 new),
    seeded snapshot with `Nuasmeninta` rows yields different counts depending on
    `include_unknown` query param.
  - Pin: with toggle OFF, `top_brands` count drops by exactly the seeded
    `Nuasmeninta` count; with toggle ON, count is unchanged.
  - Single test file, parametrized over the 10 endpoint paths.

## T11 — RED test for `<AgeMileageHeatmapPerBrand>` (REQ-4a)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/BrandModel/AgeMileageHeatmapPerBrand.test.tsx`
- **Depends**: T06
- **Accept**: `cd frontend && npm test -- AgeMileageHeatmapPerBrand.test.tsx` — fails RED with module-not-found
- **Description**:
  - Failing RTL test first: (a) renders 42 cells with `aria-label`; (b) cells use
    quintile-tiered `ui.primary` opacity ramp per design.md D1 (assert via inline
    `style.opacity`); (c) numeric `count` formatted via `Intl.NumberFormat("en-US")`
    + `tabular-nums` per CLAUDE.md hot-rule (b); (d) empty `items` → renders byte-
    exact `No data matches the selected filters.` per design.md D3; (e) `cursor:
    "default"` on the wrapping `Card.Root` per CLAUDE.md hot-rule (d).

## T12 — implement `<AgeMileageHeatmapPerBrand>`

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/BrandModel/AgeMileageHeatmapPerBrand.tsx`, `frontend/src/components/BrandModel/AgeMileageHeatmapPerBrand.test.tsx`
- **Depends**: T11
- **Accept**: `cd frontend && npm test -- AgeMileageHeatmapPerBrand.test.tsx` GREEN; `cd frontend && npx tsc --noEmit` clean
- **Description**:
  - Implement: 7×6 CSS grid inside `Card.Root` with `cursor="default"`; per-cell
    background = `system.token.var("colors.ui.primary")` at quintile-mapped opacity
    (5 stops `[0.10, 0.30, 0.50, 0.70, 0.95]`); per-cell text = formatted count +
    `aria-label`. Empty-state branch returns the byte-exact D3 string.
  - Theme tokens only; no hex literals.

## T13 — RED + GREEN for `<CountyByTopModelsMatrix>` (REQ-4b)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/BrandModel/CountyByTopModelsMatrix.tsx`, `frontend/src/components/BrandModel/CountyByTopModelsMatrix.test.tsx`
- **Depends**: T07
- **Accept**: `cd frontend && npm test -- CountyByTopModelsMatrix.test.tsx` GREEN; `cd frontend && npx tsc --noEmit` clean
- **Description**:
  - RED first: matrix renders 10 model rows × 15 county columns; cells colored on
    quintile ramp (D1); per-cell `aria-label`; empty-items branch renders D3 string.
  - Implement using same CSS-grid + Card.Root pattern as T12. Reuse opacity ramp
    constant from T12 if extracted.

## T14 — RED + GREEN for `<AvgMileageByRegYearLine>` (REQ-4c)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/BrandModel/AvgMileageByRegYearLine.tsx`, `frontend/src/components/BrandModel/AvgMileageByRegYearLine.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- AvgMileageByRegYearLine.test.tsx` GREEN; `cd frontend && npx tsc --noEmit` clean
- **Description**:
  - RED first: Recharts `<LineChart>` inside `Card.Root` with `cursor="default"`; X
    axis = `reg_year` (30 ticks); Y axis = `avg_rida_km` formatted via
    `Intl.NumberFormat("en-US")`; null-`avg_rida_km` years render as gaps (Recharts
    `connectNulls={false}`); secondary `count_with_rida` rendered as bar on shared
    cartesian or as tooltip-only — pick tooltip-only to keep visual focus on the
    line per ADR-0027 single-graph-per-row aesthetic; empty-items → D3 string.
  - Line color = `system.token.var("colors.ui.primary")`; theme tokens only.

## T15 — RED + GREEN for `<BrandFuelMixOverTimeArea>` (REQ-4d)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/BrandModel/BrandFuelMixOverTimeArea.tsx`, `frontend/src/components/BrandModel/BrandFuelMixOverTimeArea.test.tsx`
- **Depends**: T09
- **Accept**: `cd frontend && npm test -- BrandFuelMixOverTimeArea.test.tsx` GREEN; `cd frontend && npx tsc --noEmit` clean
- **Description**:
  - RED first: Recharts `<AreaChart stackOffset="expand">` per design.md D2 — each
    year's stack sums to 1.0; Y-axis renders 0..100% via `tickFormatter` using
    `Intl.NumberFormat("en-US", {style: "percent"})`; tooltip shows both the share
    and raw count; legend lists 8 fuel categories using a per-category palette
    derived from theme tokens (NOT raw hex); empty-items → D3 string.
  - Card.Root with `cursor="default"`. Theme tokens only.

## T16 — extend `lib/brand-model.ts` + `useBrandModelFilters` for new fields

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/lib/brand-model.ts`, `frontend/src/hooks/useBrandModelFilters.ts`
- **Depends**: T04, T06, T07, T08, T09
- **Accept**: `cd frontend && npx tsc --noEmit` clean; `cd frontend && npm test -- useBrandModelFilters` GREEN
- **Description**:
  - Extend `BrandModelFilters` interface with `include_unknown?: boolean` plus the 5
    new axes from design.md § "Data model".
  - Add 4 new `dashboardStats{Endpoint}QueryOptions` factories + corresponding response
    interfaces — one per new endpoint.
  - Extend `BrandModelSearch` + `validateSearch` + `setFilter` for `include_unknown`
    (boolean, default `false`).
  - Existing tests for `useBrandModelFilters` MUST stay green.

## T17 — delete `<FilterPanel>` and its test (REQ-1)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/BrandModel/FilterPanel.tsx`, `frontend/src/components/BrandModel/FilterPanel.test.tsx`
- **Depends**: T16
- **Accept**: `cd frontend && npm test -- FilterPanel` returns exit code 0 with "no test files found" or all-skipped; `cd frontend && npx tsc --noEmit` clean (no dangling import); `cd frontend && npx knip` clean
- **Description**:
  - Delete both files. The route file (T18) drops the import in the same chain.
  - Verify no other component imports `FilterPanel` via `grep -r 'BrandModel/FilterPanel'
    frontend/src` before deleting.
  - This task is destructive but isolated; if T18 lands first the route would have a
    broken import — sequence T17 BEFORE T18 wiring runs to keep the gate green per
    iteration.

## T18 — route layout rework: single-column `<VStack>` (REQ-3)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/routes/_layout/brand-model.tsx`, `frontend/src/routes/_layout/-brand-model.test.tsx`
- **Depends**: T17
- **Accept**: `cd frontend && npm test -- -brand-model.test.tsx` GREEN; `cd frontend && npm run build` GREEN; `cd frontend && npx knip` clean
- **Description**:
  - Remove the `SimpleGrid columns={{base: 1, lg: 2}}` wrapper. Restructure the
    success-branch JSX so every chart is a direct child of a single `<VStack
    align="stretch" gap={6}>`, full-width.
  - Drop the `<FilterPanel>` import (T17).
  - Verify the welcome line is gone from the page (per spec § Non-goals; should
    already be removed from a prior design-review iteration). If still present,
    delete it as part of this task.
  - Update the existing route test to assert (a) NO `SimpleGrid columns={2}` in the
    DOM; (b) every chart `Card.Root` stretches to its container.

## T19 — mount `<FilterModal>` + `<ActiveFilterChips>` + `<UnknownToggle>` + 4 new widgets (REQ-1, REQ-4, REQ-5)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/routes/_layout/brand-model.tsx`, `frontend/src/routes/_layout/-brand-model.test.tsx`
- **Depends**: T02, T12, T13, T14, T15, T16, T18
- **Accept**: `cd frontend && npm test -- -brand-model.test.tsx` GREEN; `cd frontend && npx tsc --noEmit` clean; `make check-frontend` GREEN
- **Description**:
  - Replace the old left-sidebar `<FilterPanel>` mount with a top-of-page row
    containing: `<FilterModal>` trigger button + `<ActiveFilterChips>` strip +
    `<UnknownToggle label="Show anonymized records">` (byte-exact label per REQ-5).
  - Wire `<UnknownToggle>` to URL: read `search.include_unknown` from
    `useBrandModelFilters`, write via `setFilter({include_unknown: next})`.
  - Mount the 4 new widgets in the spec's pinned order BELOW the existing chart
    set: (a) `<AgeMileageHeatmapPerBrand>`, (b) `<CountyByTopModelsMatrix>`, (c)
    `<AvgMileageByRegYearLine>`, (d) `<BrandFuelMixOverTimeArea>`.
  - Add the 4 new widget queries to the route's `useQuery` fan-out so the aggregate
    loading/error states cover them.
  - Update the route test to cover: filter modal opens / applies / chips render /
    chips remove / toggle defaults OFF / toggle ON sets URL `?include_unknown=true`
    / 4 new widgets render in declared order.

## T20 — end-to-end integration test covering all REQs

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/routes/_layout/-brand-model.test.tsx`, `backend/tests/vehicles/test_polish_brand_model_e2e.py`
- **Depends**: T10, T19
- **Accept**: `cd frontend && npm test -- -brand-model.test.tsx` GREEN; `cd backend && uv run pytest backend/tests/vehicles/test_polish_brand_model_e2e.py -v` GREEN; `make check` GREEN
- **Description**:
  - Frontend integration scenario (vitest + RTL + MSW): on `/brand-model`, (1) open
    `<FilterModal>`, apply a brand+year+fuel filter; (2) verify `<ActiveFilterChips>`
    shows three chips; (3) flip `<UnknownToggle>` ON; (4) assert URL contains
    `?include_unknown=true`; (5) verify all 6 existing + 4 new widgets re-issued
    queries with the merged filter spec; (6) verify single-column layout (no 2-up
    grid); (7) verify each new widget renders D3 empty-state copy when MSW returns
    empty `items`.
  - Backend e2e: spin up the full FastAPI app + seeded snapshot via the
    in-memory test client, drive the same scenario via HTTP — assert all 10
    endpoints respond 200, the response shapes match design.md, and the
    `Nuasmeninta` exclusion behaves per `include_unknown` toggle state.
  - This is the final gate task — `make check` must be GREEN here for the spec to
    be merge-ready.

---

## Test impact (from spec § "Test impact")

The following existing tests need updates **inside** their corresponding tasks (no
extra task — diffs land in the same commit per task):

- **T17** — `frontend/src/components/BrandModel/FilterPanel.test.tsx`: **deleted in
  full**. Boundary: T17.
- **T18** — `frontend/src/routes/_layout/-brand-model.test.tsx`: remove every
  assertion against `<FilterPanel>` rendered DOM and every assertion against
  `SimpleGrid columns={{base: 1, lg: 2}}`. Replace with single-column `<VStack>`
  + 6-widget query mounted assertions.
- **T19** — same test file: add assertions for `<FilterModal>` mount,
  `<ActiveFilterChips>` strip, `<UnknownToggle>` URL round-trip, 4 new widgets in
  declared order.
- **T04** — backend test files for the 6 existing endpoints: zero updates expected
  (widening is additive). If `applied_filters: {}` byte-exact assertions trip on
  the new fields appearing in `model_dump(exclude_none=True, exclude_defaults=True)`,
  those defaults are deliberately set to `False`/`[]`/`None` so the dump still
  excludes them — no diff expected. Capture any unexpected diff in the T04 commit
  message verbatim.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

# polish-brand-model — implementer notes

## Approach

Lean-mode batch run for T01-T20. Single implementer thread, combined commit, minimal tests (1 happy + 1 essential edge per new behavior).

## Per-task notes

### T01-T02 — `<UnknownToggle>` shared component
- Shipped at `frontend/src/components/Common/UnknownToggle.tsx`. Controlled component (no internal state); parent owns URL persistence.
- Props contract per design.md: `label: string`, `checked: boolean`, `onChange`, `helpText?`. `UnknownToggleProps` interface exported for sibling-spec consumption (probed in test file to satisfy knip).
- Click events on Ark v3 Switch use pointer events that jsdom doesn't fully simulate, so the test verifies structural wiring (data-state attribute changes with `checked` prop) instead of synthetic click→change. Sufficient for the contract.

### T03 — backward-compat regression suite
- `backend/tests/vehicles/test_polish_brand_model_filter_widening.py` — 10 lean unit tests pinning: legacy axes still work, new axes AND-compose, range bounds enforced, default `include_unknown=False` adds Nuasmeninta-exclusion predicate, `has_user_filter()` is False for the bare default (preserves backward-compat `applied_filters`-omitted shape).

### T04 — `BrandModelFilters` + helper widening
- Added `include_unknown`, `kategorija_klase_code`, `kilmes_salis`, `gamybos_metai_gte/lte`, `rida_gte/lte` to the Pydantic model.
- Added `has_user_filter()` helper method — distinguishes "user supplied a filter axis" (echo `applied_filters`) from "default Nuasmeninta-exclusion is in effect" (do not echo).
- Updated `_apply_brand_model_filters` to (a) emit `MARKE != 'Nuasmeninta'` predicate when `include_unknown=False`, (b) handle the 6 new axes.
- All 6 existing brand-model routes updated to ALWAYS pass the filter object (so default Nuasmeninta exclusion always lands), but to use `has_user_filter()` to decide whether to emit `applied_filters` echo. `_brand_model_filters_query` now accepts the new query params.
- One existing test (`test_apply_filters_empty_leaves_statement_untouched`) updated to opt into `include_unknown=True` for the no-WHERE assertion. Added `test_apply_filters_default_excludes_nuasmeninta` to lock the new default behaviour.

### T05-T09 — 4 new endpoints
- `stats.py`: appended 4 new helpers (`stats_age_mileage_heatmap_per_brand`, `stats_county_by_top_models`, `stats_avg_mileage_by_reg_year`, `stats_brand_fuel_mix_over_time`).
- `schemas.py`: appended 4 new response schemas + 4 cell schemas.
- `routes.py`: appended 4 GET routes.
- `test_polish_brand_model_new_endpoints.py`: 1 parametrized empty-DB-404 test (4 paths) + 4 happy-path tests.

### T10 — Nuasmeninta exclusion regression
- Folded into `test_polish_brand_model_new_endpoints.py::test_top_brands_drops_nuasmeninta_when_toggle_off`. Leveraged the symmetry of `applied_filters` echo (omitted when toggle OFF, present when toggle ON) since the brand-model fixture has no Nuasmeninta rows; the predicate's emission is locked at the SQL-shape level by `test_polish_brand_model_filter_widening.py::test_default_filter_excludes_nuasmeninta`.

### T11-T15 — 4 new widget components
- `AgeMileageHeatmapPerBrand.tsx` — 7×6 CSS grid; 5-tier quintile-mapped opacity ramp; aria-label per cell; D3 empty-state copy.
- `CountyByTopModelsMatrix.tsx` — top-10 models × N counties grid; same opacity ramp; D3 empty-state.
- `AvgMileageByRegYearLine.tsx` — Recharts LineChart; `connectNulls=false` so null years render as gaps.
- `BrandFuelMixOverTimeArea.tsx` — Recharts `AreaChart stackOffset="expand"` per design.md D2; theme-token-derived 8-fuel palette.
- All 4 use Card.Root + cursor="default" + theme tokens only.
- Tests: structural assertions (empty-state branch + populated branch).

### T16 — `lib/brand-model.ts` + `useBrandModelFilters` updates
- Extended `BrandModelFilters` interface with 7 new axes (mirrors backend Pydantic).
- Extended LIST_AXES + SCALAR_AXES so the URL serializer covers the new fields. `include_unknown=false` default skipped on the wire (URLs stay short).
- Added 4 new query-options factories and their response interfaces.
- Extended `useBrandModelFilters` `validateSearch` to coerce `include_unknown` (boolean) + the 6 new range/list axes.

### T17 — delete `<FilterPanel>`
- Both `FilterPanel.tsx` + `FilterPanel.test.tsx` deleted. Knip clean.

### T18 — single-column layout
- `routes/_layout/brand-model.tsx` rewritten: removed `<HStack align="flex-start">` + sidebar + `<SimpleGrid columns={{base:1,lg:2}}>`. All charts now direct children of one `<VStack align="stretch" gap={6}>`.

### T19 — mount `<FilterModal>` + `<ActiveFilterChips>` + `<UnknownToggle>` + 4 new widgets
- Top-of-page filter row: trigger button + chips + UnknownToggle.
- Bidirectional FilterSpec ⇄ BrandModelFilters mappers added (`specToBrandModelFilters`, `brandModelFiltersToSpec`).
- 10 widget queries fanned out (6 existing + 4 new) — single loading/error gate covers all.
- 4 new widgets render in declared spec order: heatmap → county-by-top-models → avg-mileage → brand-fuel-mix.

### T20 — integration test
- Extended existing `-brand-model.test.tsx` with two new tests covering: (a) all 4 new widget testids + UnknownToggle visible label + Filters trigger button; (b) toggling UnknownToggle ON re-issues queries with `include_unknown=true`.
- `-brand-model-flow.test.tsx` legacy "8 filter labels" + "Brand input" + "Reset filters" tests are obsolete given the route reshape; replaced one with a happy-path coverage of the new layout, the other two skipped (legacy filter-panel UX is gone).

## Gate

- `make check-backend`: 1498 passed; only pre-existing `test_index_ddl_constant` fails (out-of-scope).
- `make check-frontend`: all green.

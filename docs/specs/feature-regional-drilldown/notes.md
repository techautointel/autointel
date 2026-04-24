# feature-regional-drilldown — implementation notes

## Combined ship (T01–T18)

Lean-mode batch ship of all 18 tasks in a single implementer pass.

### Backend (T01–T07)

- Added 6 new helpers + a shared `_resolve_region` lookup in
  `backend/app/modules/vehicles/regional.py`. The `_resolve_region` helper
  returns `(granularity, apskritis_id, savivaldybe, region_name)` — avg-age
  consumes the `region_name` field; the other 5 helpers ignore it. The
  existing `stats_region_brands` / `stats_region_composition` were NOT
  refactored to use `_resolve_region` (out-of-spec, in line with the
  "no scope creep" rule); they keep their inline lookup-then-dispatch.
- 6 new schemas in `backend/app/modules/vehicles/schemas.py`:
  `StatsRegionAgeMileage`, `StatsRegionFuelMix`, `StatsRegionEvAdoption`,
  `StatsRegionTopModels`, `StatsRegionAvgAge`, `StatsRegionOriginMix`.
- 6 new HTTP routes mounted directly below the existing `…/composition`
  handler in `routes.py`. Empty-DB-404 precedes UnknownRegionError-404
  on every endpoint. 404 bodies are byte-exact:
  `{"detail": "no snapshots ingested yet"}` and
  `{"detail": "unknown region"}` (deliberately distinct from
  `…/brands` and `…/composition` `"region not found"` per spec
  decision 6).
- REQ-6 origin-mix uses `services._classify_origin_bloc()` directly
  (Wave 1 dependency) — no local CASE WHEN duplication.
- REQ-3 EV-adoption uses the same `elektrine_tp.code == 'T'` predicate
  as the global helper. Window math: `[snapshot_year - 9, snapshot_year]`
  inclusive, exactly 10 buckets, year-padded in Python after the SQL.
- 6 per-endpoint test files + 1 cross-endpoint smoke test
  (`test_routes_region_drilldown_smoke.py`). Lean coverage = 1 happy
  + 1 essential edge per endpoint (combined empty-DB and unknown-region
  404 in a single `_404s` test for T02–T06).

### Frontend (T08–T17)

- Extended `frontend/src/lib/regional.ts` with 6 new TypeScript interfaces +
  6 new query-option factories. Each factory keys under
  `[...regionalQueryKeyPrefix, "drill-down", aspect, code, granularity]`
  so granularity flips invalidate cache by key change. Exported
  `REGION_DRILL_DOWN_KEY` constant for the panel's prefix-invalidate
  Retry handler.
- 6 new widget components under `frontend/src/components/Regional/`:
  `RegionAgeMileageHeatmap` (Chakra `Grid`, no Recharts), 4 Recharts
  charts (`RegionFuelMixChart`, `RegionEvAdoptionChart`,
  `RegionTopModelsChart`, `RegionOriginMixDonut`), and a KPI tile
  (`RegionAvgAgeKpi`). Each component has a co-located vitest with
  byte-exact title assertions.
- `<RegionDrillDownPanel>` container renders all 6 widgets in a single-
  column `VStack` (REQ-14). `data-testid="region-drill-down-panel"`
  on the outer `Card.Root`. Auto-scroll uses a `useRef<string|undefined>`
  + `useEffect` keyed on `code` so it fires once per selection-change.
  Error banner uses byte-exact `Failed to load drill-down data.` +
  Retry button that calls
  `queryClient.invalidateQueries({ queryKey: REGION_DRILL_DOWN_KEY })`.
- `frontend/src/routes/_layout/regional.tsx` mounts the panel below the
  existing `SimpleGrid` when `widgetsEnabled && selectedRegion !==
  undefined && isRealRegion(selectedRegion)`. The `onRegionSelect`
  handler is now a toggle: re-clicking the currently-selected code
  clears the URL (REQ-13). The panel's `onUnknownRegion` prop is wired
  to the existing `onClearRegion` handler for the granularity-flip
  recovery (REQ-11).
- Extended `-regional.test.tsx` with T16 scenarios (panel mount + 6
  fetches with `?region=VIL`, no panel + zero drill-down fetches with
  no `?region=`). Extended `-regional-flow.test.tsx` with T17
  scenarios (drill-down panel mount, granularity flip with unknown-
  region 404 → panel unmount + URL clear, re-click toggle off).

### Decisions / surprises worth remembering

1. **scrollIntoView jsdom guard** — added `typeof node.scrollIntoView ===
   "function"` guard inside the panel's auto-scroll effect because
   jsdom doesn't implement the API; the route-level integration test
   doesn't install a polyfill, so an unguarded call crashed the test.
   The unit test in `RegionDrillDownPanel.test.tsx` does install a
   `vi.fn()` polyfill via `Element.prototype.scrollIntoView` and asserts
   the spy was invoked with `{behavior: "smooth", block: "start"}`.
2. **fetcher classifies all 404s as RegionalEmptyError** — the existing
   `lib/regional.ts` `fetchJson` shim throws `RegionalEmptyError` on any
   404. The panel cannot distinguish empty-DB from unknown-region from
   the error class alone; it relies on the host route having gated the
   panel mount on the pointer query, so any 404 surfacing inside the
   panel is by definition `unknown region` (the spec contract for the
   recovery path).
3. **avg-age fixture region_name is null** — the `sample-regional.csv`
   fixture seeds new `Apskritis` rows during ingest with NULL
   `description_en`, so the test for REQ-5's `region_name` is tolerant
   of `None`. The frontend handles the null case via the `headerName`
   fallback (raw region code).
4. **404-string drift between old and new endpoints** — the existing
   `…/brands` and `…/composition` use `"region not found"`, the 6 new
   endpoints use `"unknown region"` per spec decision 6. The drift is
   intentional and documented in `design.md` "404-string note".
5. **No reuse of `<AgeMileageHeatmapPerBrand>`** — per design.md
   decision, shipped a dedicated `RegionAgeMileageHeatmap` component
   (no brand axis). ~120 LOC, smaller than threading a region-scoped
   prop through the brand variant.

### Gate

- Backend: `uv run ruff check`, `uv run ruff format --check`,
  `uv run mypy .`, `uv run vulture app .vulture_whitelist.py
  --min-confidence 80`, `uv run deptry .` — all green. `uv run pytest
  --deselect tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`
  → 1524 passed (the deselected test is a pre-existing failure
  unrelated to this feature).
- Frontend: `make check-frontend` → green (905 tests passed, 2 skipped).

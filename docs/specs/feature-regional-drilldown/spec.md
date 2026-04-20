# Spec: Regional Drill-Down Micro-Dashboard

> **Slug:** `feature-regional-drilldown`  **Priority:** P1  **Source:** user feedback 2026-04-29 § item 5.1 against `docs/features.md#db-3-regional-distribution`

## Summary

Wave 2 NEW-FEATURE that extends the Regional Distribution dashboard
(`/regional`, shipped via `dashboard-regional`) with a **regional micro-dashboard**
that appears below the main chart row whenever a region is selected. Today selecting
a region only re-skins the existing top-brands widget and highlights the map
polygon. User feedback (5.1) asks for *more slicing per that region on various
parameters, so more graphs and data on that*. This spec adds 6 new region-scoped
backend endpoints under `/api/v1/vehicles/stats/region/{code}/...` and a
`<RegionDrillDownPanel>` React widget container that mounts beneath the existing
chart row, fetches the 6 endpoints in parallel, and renders 6 widgets in
single-column full-width layout per ADR-0027.

Primary users: any analyst (fleet, parts trader, planner) who wants county- or
municipality-level fleet detail without leaving the geographic view.

## Background

- The existing `dashboard-regional` already wires URL state for region
  selection (`?region=<code>`) and granularity (`?granularity=county|municipality`),
  along with two region-scoped endpoints that this spec extends but does not
  modify: `/stats/region/{code}/brands` (REQ-3) and
  `/stats/region/{code}/composition` (REQ-4).
- Wave 1 `polish-data-quality` is a hard prerequisite — the new
  `/stats/region/{code}/origin-mix` endpoint applies the ADR-0025 4-bucket
  Domestic / EU / Non-EU / Unknown rule and therefore depends on the
  `_classify_origin_bloc()` SQL helper landing in Wave 1.
- ADR-0027 (single-graph-per-row) is already in force for the rest of the
  Regional dashboard; the drill-down panel inherits that contract.

### Pre-resolved business decisions (do NOT re-litigate)

1. **Endpoint pattern**: `/api/v1/vehicles/stats/region/{code}/{aspect}` for
   all 6 new endpoints — extends the existing `region/{code}/...` family.
2. **Panel position**: directly below the existing main chart row, full-width,
   inside the same `Container` as the rest of the dashboard.
3. **Panel title**: byte-exact `Drill-down: {region_name}`.
4. **Auto-scroll**: smooth (`behavior: "smooth"`) `scrollIntoView` on region
   selection — fires once per selection-change, not on rerender.
5. **Toggle behaviour**: re-clicking the same region clears the selection and
   collapses the panel (parity with the chip's Clear action).
6. **404 contract**: identical to existing `stats_region_brands` —
   `{"detail": "unknown region"}` for an unknown `code` and
   `{"detail": "no snapshots ingested yet"}` for an empty DB. Both bodies are
   byte-exact and asserted in tests.
7. **Origin mix uses Wave 1 Domestic rule** — the new
   `/stats/region/{code}/origin-mix` calls the same `_classify_origin_bloc()`
   helper introduced by `polish-data-quality` REQ-4. Bucket order is fixed as
   `Domestic / EU / Non-EU / Unknown` (envelope mirrors
   `stats_origin_bloc_breakdown`).
8. **EV-adoption window**: trailing 10 years ending at the resolved
   snapshot's calendar year (consistent with existing dashboard convention).
9. **Top-models limit**: 10 (consistent with `polish-brand-model`).
10. **Granularity-aware behaviour**: when the user toggles the dashboard
    granularity (`county` ↔ `municipality`) while a region is selected, the
    panel re-queries with the current `?region=<code>`. If that code is
    invalid at the new granularity (i.e. the endpoints return 404
    `unknown region`), the panel collapses gracefully and the chip is
    cleared — same UX as Clear.
11. **Age × mileage bucket constants**: reuse the 7 age × 6 mileage buckets
    (and `Unknown` overflow) defined in `dashboard-age-mileage` business
    decisions 1 + 2. DO NOT redefine.
12. **Fuel-mix shape**: same response envelope as the global `/stats/by-fuel`
    endpoint, so the existing fuel-mix chart component can be reused.
13. **Auth**: every new endpoint requires `current_active_user`
    (ADR-0007 / ADR-0014 / ADR-0019), inheriting the project default.
14. **EN-only.** Hardcoded English strings; byte-exact assertions in tests.

### Frozen UI strings (assert byte-exact in tests)

- Panel title: `Drill-down: {region_name}`
  (`region_name` is `region_description_en` for counties, the raw
  `SAVIVALDYBE` string for municipalities — same source as the existing
  ranking widgets.)
- Panel error / retry: `Failed to load drill-down data.` (Retry button reuses
  the `<DataTable>` styling already adopted by `dashboard-regional` REQ-13.)
- Panel loading aria-label: `Loading drill-down data`
- KPI tile label: `Average vehicle age (years)`
- Origin-mix donut title: `Origin mix`
- Fuel-mix bar title: `Fuel category distribution`
- EV-adoption line title: `EV adoption (last 10 years)`
- Top-models bar title: `Top 10 models`
- Age × mileage heatmap title: `Age × mileage`

## Requirements (EARS-lite)

### Backend — 6 new region-scoped endpoints

All endpoints below:

- live under `backend/app/modules/vehicles/regional.py` (helpers) and
  `backend/app/modules/vehicles/routes.py` (HTTP layer), per ADR-0003;
- require `current_active_user` auth;
- accept an optional `snapshot_date=YYYY-MM-DD` query param and default to
  the latest snapshot via `services.resolve_snapshot_date`
  (`data-ingestion-tp` REQ-11);
- compute the aggregate via a single SQL `GROUP BY` (or scalar-aggregate)
  query against `vehicle_snapshots`, scoped to the region resolved from
  `code`;
- return `404 {"detail": "unknown region"}` when `code` does not match a
  county code OR a municipality name in the lookup tables (mirrors existing
  `stats_region_brands`);
- return `404 {"detail": "no snapshots ingested yet"}` when no snapshot
  exists AND no explicit `snapshot_date` was provided;
- include `snapshot_date`, `region_code`, and `granularity`
  (`"county" | "municipality"`) in the response body, mirroring the
  existing region-scoped envelope.

- **REQ-1**: WHEN a client calls
  `GET /api/v1/vehicles/stats/region/{code}/age-mileage`, THE SYSTEM SHALL
  return the 7 × 6 age-by-mileage matrix scoped to the region (plus
  `Unknown` overflow rows for NULL `vehicle_age_years` / NULL `RIDA`).
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "region_code": str,
      "granularity": "county"|"municipality",
      "items": [{"age_bucket": str, "mileage_bucket": str, "count": int}, ...] }`.
    - `age_bucket` and `mileage_bucket` use the exact label sets and
      boundaries pinned in `dashboard-age-mileage` decisions 1 + 2
      (7 age × 6 mileage = 42 standard cells + `Unknown` rows where applicable).
    - Cells with zero rows are OMITTED (not zero-filled) — the frontend
      maps the missing cells to a 0 cell at render time.
    - Empty-DB returns `404 {"detail": "no snapshots ingested yet"}`.
    - Unknown `code` returns `404 {"detail": "unknown region"}`.

- **REQ-2**: WHEN a client calls
  `GET /api/v1/vehicles/stats/region/{code}/fuel-mix`, THE SYSTEM SHALL
  return the per-fuel-category distribution scoped to the region.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "region_code": str,
      "granularity": "county"|"municipality",
      "items": [{"fuel_category": str, "count": int}, ...] }`,
      sorted by `count` desc.
    - The per-row envelope (`fuel_category`, `count`) matches the global
      `/stats/by-fuel` endpoint so the existing fuel-mix chart component
      reuses its data shape verbatim.
    - Empty-DB and unknown-region 404s match the contract above.

- **REQ-3**: WHEN a client calls
  `GET /api/v1/vehicles/stats/region/{code}/ev-adoption`, THE SYSTEM SHALL
  return EV-adoption percentage by registration year for the trailing 10
  years ending at the resolved snapshot's calendar year, scoped to the region.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "region_code": str,
      "granularity": "county"|"municipality",
      "items": [{"year": int, "ev_pct": float, "ev_count": int,
      "total": int}, ...] }`, sorted by `year` ascending.
    - `year` is `EXTRACT(YEAR FROM PIRM_REG_DATA_LT)` and the window is
      `[snapshot_year - 9, snapshot_year]` inclusive — exactly 10 buckets
      (years with zero rows still appear with `total = 0`,
      `ev_count = 0`, `ev_pct = 0.0`).
    - `ev_pct = ev_count / total` rounded to 4 decimals (0.0–1.0). When
      `total == 0`, `ev_pct = 0.0`.
    - "EV" classification predicate matches the existing global
      EV-adoption chart contract (`ELEKTRINE_TP = 'T'`); the planner
      MUST cross-reference and reuse the helper that already drives the
      Fuel & Emissions dashboard's EV-adoption widget rather than
      duplicating predicate logic.
    - Empty-DB and unknown-region 404s match the contract above.

- **REQ-4**: WHEN a client calls
  `GET /api/v1/vehicles/stats/region/{code}/top-models`, THE SYSTEM SHALL
  return the top-10 `MARKE + KOMERCINIS_PAV` pairs by count desc, scoped to
  the region.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "region_code": str,
      "granularity": "county"|"municipality",
      "items": [{"marke": str, "komercinis_pav": str, "count": int}, ...] }`,
      sorted by `count` desc, ≤ 10 items.
    - `Nuasmeninta` rows are passed through (matching `dashboard-regional`
      REQ-3 decision and the platform-wide policy); they may appear in the
      top-10 as a `Nuasmeninta` brand bucket with no special handling.
    - Empty-DB and unknown-region 404s match the contract above.

- **REQ-5**: WHEN a client calls
  `GET /api/v1/vehicles/stats/region/{code}/avg-age`, THE SYSTEM SHALL
  return the single-figure average vehicle age for the region.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "region_code": str,
      "region_name": str | null,
      "granularity": "county"|"municipality",
      "avg_age_years": float | null, "count": int }`.
    - `avg_age_years = AVG(vehicle_age_years)` over rows with non-NULL
      `vehicle_age_years`, **rounded to 1 decimal place** server-side.
      Returns `null` if no such rows exist for the region.
    - `count` is the total number of region rows (regardless of
      `vehicle_age_years` NULL-ness) so the KPI tile can render a sample-
      size caption.
    - `region_name` is `region_description_en` for a county code and the
      raw `SAVIVALDYBE` string for a municipality (matches existing
      ranking-widget contract).
    - Empty-DB and unknown-region 404s match the contract above.

- **REQ-6**: WHEN a client calls
  `GET /api/v1/vehicles/stats/region/{code}/origin-mix`, THE SYSTEM SHALL
  return the 4-bucket Domestic / EU / Non-EU / Unknown breakdown for the
  region using the `polish-data-quality` `_classify_origin_bloc()` SQL
  helper (Wave 1 dependency).
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "region_code": str,
      "granularity": "county"|"municipality",
      "items": [{"bucket": "Domestic"|"EU"|"Non-EU"|"Unknown",
      "count": int}, ...] }` in fixed `Domestic / EU / Non-EU / Unknown`
      order — buckets with zero counts are still returned (zero-filled)
      so the donut renders all 4 slices consistently.
    - Bucket classification reuses the same SQL CASE branch that
      `stats_origin_bloc_breakdown` calls (no duplicated logic) — the
      planner MUST verify both endpoints share a single helper.
    - Empty-DB and unknown-region 404s match the contract above.

- **REQ-7**: WHEN any of the 6 new endpoints (REQ-1..REQ-6) is called
  against an empty DB without an explicit `snapshot_date`, THE SYSTEM SHALL
  return `404 {"detail": "no snapshots ingested yet"}`.
  - **Acceptance**:
    - One empty-DB integration test per endpoint, asserting byte-exact body.
    - The frontend uses `/snapshots/latest` (already shipped) as the
      empty-state gate and DOES NOT fan out drill-down fetches on 404 —
      same pattern as `dashboard-regional` REQ-8.

### Frontend — drill-down panel + supporting infra

- **REQ-8**: WHEN a region is selected on `/regional` (URL has
  `?region=<code>` AND the code resolves to a real region per the existing
  `isRealRegion` helper in `lib/regional.ts`), THE SYSTEM SHALL render
  `<RegionDrillDownPanel>` directly below the existing main chart row,
  populated with 6 widgets fetched in parallel from REQ-1..REQ-6.
  - **Acceptance**:
    - New file `frontend/src/components/Regional/RegionDrillDownPanel.tsx`
      composes the 6 widgets (one of which is the avg-age KPI tile).
    - Panel mounts inside the same `Container` as the rest of the
      dashboard (no portal); placement is below the existing `SimpleGrid`
      that holds the 6 main widgets.
    - The 6 region-scoped queries fan out in parallel via react-query
      (one query option per endpoint, factories in `lib/regional.ts`).
    - Vitest mounts the route with `?region=VIL`, asserts the panel is
      present, and asserts each of the 6 widgets renders with the
      expected Recharts (or Chakra Grid for heatmap) primitive.

- **REQ-9**: The `<RegionDrillDownPanel>` title SHALL be byte-exact
  `Drill-down: {region_name}`, where `region_name` is resolved server-side
  via REQ-5's `region_name` field.
  - **Acceptance**:
    - Vitest asserts byte-exact textContent of the panel header against
      both a county-name and a municipality-name fixture.
    - When REQ-5's `region_name` is `null` (e.g. data corruption), the
      panel falls back to the raw `region_code` so the header is never
      blank.

- **REQ-10**: WHEN no region is selected (no `?region=<code>` in URL OR
  the code does not resolve to a real region), THE SYSTEM SHALL NOT render
  `<RegionDrillDownPanel>` at all (zero DOM presence — not a hidden node).
  - **Acceptance**:
    - Vitest mounts the route without `?region` and asserts
      `queryByTestId("region-drill-down-panel")` is `null`.
    - No `/api/v1/vehicles/stats/region/{code}/{age-mileage,fuel-mix,
      ev-adoption,top-models,avg-age,origin-mix}` request fires when the
      panel is absent.

- **REQ-11**: WHEN the user changes the granularity toggle from
  `county` ↔ `municipality` while a region is selected, THE SYSTEM SHALL
  re-issue the 6 drill-down queries against the current `?region=<code>`.
  If any query returns `404 {"detail": "unknown region"}` the panel SHALL
  collapse, clear `?region=` from the URL, and remove the chip — same UX
  as the user clicking Clear.
  - **Acceptance**:
    - Vitest test mounts with `?granularity=county&region=VIL`, simulates
      a granularity toggle to `municipality`, mocks one of the 6
      endpoints to return 404 `unknown region`, and asserts the panel
      unmounts AND `?region=` is removed from the URL.
    - When the code DOES resolve at the new granularity (no 404), the
      panel re-renders with the new data and stays mounted.

- **REQ-12**: WHEN `<RegionDrillDownPanel>` mounts (region selection
  transitions from absent → present), THE SYSTEM SHALL smoothly auto-
  scroll the panel into view via
  `element.scrollIntoView({ behavior: "smooth", block: "start" })`.
  - **Acceptance**:
    - The scroll fires once per selection-change, NOT on every rerender
      (use a ref + previous-region effect dep — the planner picks the
      exact mechanism and documents in `design.md`).
    - Vitest asserts `scrollIntoView` was invoked with the correct
      argument shape via a spy.

- **REQ-13**: WHEN the user re-clicks the currently-selected region (on
  the bar chart OR the map polygon), THE SYSTEM SHALL clear the selection
  (toggle behaviour) — `?region=` is removed and the panel collapses.
  - **Acceptance**:
    - Vitest simulates two consecutive clicks on the same county bar and
      asserts the panel mounts after the first click and unmounts after
      the second.
    - Behaviour is identical to clicking the chip's Clear link.

- **REQ-14**: The 6 widgets in `<RegionDrillDownPanel>` SHALL render in a
  single-column full-width `VStack` per ADR-0027 (one widget per row,
  `width="100%"`).
  - **Acceptance**:
    - No `SimpleGrid columns={2}` (or equivalent multi-column layout)
      wraps any of the 6 drill-down widgets.
    - Each widget's `Card.Root` stretches to container width on a
      desktop ≥1280 px viewport.
    - The avg-age KPI tile is also wrapped in `Card.Root` (single big
      number + caption); it is NOT a special-case raw `<Box>`.

- **REQ-15**: WHEN any of the 6 region-scoped queries fails, THE SYSTEM
  SHALL render a single error/retry banner inside `<RegionDrillDownPanel>`
  with byte-exact copy `Failed to load drill-down data.`; the rest of the
  Regional Distribution dashboard (header, toggle, main chart row, chip)
  SHALL continue rendering normally.
  - **Acceptance**:
    - The error banner reuses the `<DataTable>` retry-button styling, same
      as `dashboard-regional` REQ-13.
    - Retry click invokes `queryClient.invalidateQueries({ queryKey:
      ['vehicles', 'regional', 'drill-down', code] })` (or equivalent
      shared prefix), refetching all 6 queries in one shot.
    - Vitest test mounts with one of the 6 mocks rejecting, asserts the
      byte-exact alert copy + that the OTHER widgets on the page (e.g.
      `<RegionalMap>`, `<RegionBar>`) are still rendered without error.

- **REQ-16**: New query-option factories for the 6 endpoints SHALL be
  added to `frontend/src/lib/regional.ts` (alongside the existing
  `regionBrandsQueryOptions` / `regionCompositionQueryOptions`).
  - **Acceptance**:
    - 6 new factories: `regionAgeMileageQueryOptions`,
      `regionFuelMixQueryOptions`, `regionEvAdoptionQueryOptions`,
      `regionTopModelsQueryOptions`, `regionAvgAgeQueryOptions`,
      `regionOriginMixQueryOptions`.
    - Each factory keys under the existing `regionalQueryKeyPrefix` with
      a stable suffix that includes `code` AND `granularity` so cache
      hits don't bleed across granularities.
    - Each factory throws / surfaces `RegionalEmptyError` on the empty-DB
      404, mirroring the existing factories.

- **REQ-17**: Each of the 6 drill-down widget components SHALL have a
  co-located unit test (~20 LOC each) under
  `frontend/src/components/Regional/` mounting the widget with hand-
  crafted data and asserting the expected Recharts (or Chakra Grid for
  heatmap) primitive + data wiring.
  - **Acceptance**:
    - 6 new test files under `frontend/src/components/Regional/`.
    - Each test asserts the byte-exact widget title from the Frozen UI
      strings list above.

- **REQ-18**: The integration flow test
  `frontend/src/routes/_layout/-regional-flow.test.tsx` SHALL be extended
  with a drill-down scenario: select a region → assert all 6 widgets
  render → toggle granularity → assert panel updates (or collapses on
  unknown region) → click the same region again → assert panel unmounts.
  - **Acceptance**:
    - Existing scenarios in `-regional-flow.test.tsx` continue to pass
      (no regression).
    - New scenarios mock all 6 new endpoints, assert the 6 widgets are
      mounted, simulate granularity toggle + re-click, and assert the
      panel-unmount behaviour from REQ-11 + REQ-13.

## Non-goals

- **Modifying the existing 5 region-scoped endpoints** shipped by
  `dashboard-regional` (`/stats/region/{code}/brands`,
  `/stats/region/{code}/composition`) — they remain unchanged; the new
  6 endpoints sit alongside.
- **Map heatmap shading** (e.g. choropleth coloring by EV adoption rate or
  avg age). The map remains a count-driven choropleth per `dashboard-regional`
  REQ-17.
- **Drill-down sharing via permalink** beyond what is already encoded in URL
  state (`?region=` + `?granularity=` already make the page shareable).
- **Filter integration with global filters** (status, brand, year, fuel,
  etc.) — that is `global-filters` Wave 3.
- **CSV / PDF export** of the drill-down panel — separate spec.
- **Multi-region comparison** (selecting two regions to diff) — out of scope.
- **Cascading drill-down** (county → municipality cascade inside the panel)
  — the existing granularity toggle is the only granularity mechanism.
- **Mobile-responsive layout** for the panel — desktop-only per CLAUDE.md.
- **i18n / Lithuanian translations** — locked to EN-only for v1, parity
  with `dashboard-regional`.
- **Materialized views or Redis caching** for the 6 new endpoints — same
  rationale as `dashboard-regional`: Postgres `GROUP BY` over 2.4M rows
  with existing indexes is <1s; no measured latency justifies caching.
- **Adding new DB indexes** — the 6 new endpoints reuse the existing
  `data-ingestion-tp` REQ-2 index set (`apskritis_id`, `savivaldybe`,
  `marke`, `komercinis_pav`, `vehicle_age_years`, `rida`,
  `pirm_reg_data_lt`, `degalai`, `elektrine_tp`, `kilmes_salis`,
  `pirm_reg_data`). If a measured regression beyond the <1s p95 budget
  surfaces, the planner MUST flag the index as a follow-up
  human-gated migration, NOT auto-add.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001,
  ADR-0005). Backend code lives in
  `backend/app/modules/vehicles/{routes,schemas,regional}.py` per ADR-0003.
  Helpers extend `regional.py` (the existing module already housing
  region-scoped helpers).
- **Auth**: every new endpoint requires `current_active_user` (ADR-0007,
  ADR-0014, ADR-0019).
- **Frontend stack**: React 18 + Vite + TS + TanStack Router + Chakra UI
  v3 + react-query + Recharts. NO new dependencies are added by this
  spec — the heatmap is a Chakra `Grid` cell-matrix (same approach as
  `dashboard-age-mileage` decision 6); the line / bar / donut charts are
  Recharts.
- **ADR-0027 layout**: panel is single-column full-width VStack — one
  widget per row.
- **Performance**: each endpoint MUST execute as a single `GROUP BY` (or
  scalar-aggregate) query against `vehicle_snapshots` using existing
  indexes. Target: <1s p95 at 2.4M rows on local Postgres, matching
  `dashboard-regional`. The drill-down adds 6 parallel queries per
  selection-change; the dashboard fan-out budget remains under 1s p95
  total because the queries run in parallel.
- **Snapshot-default**: every endpoint reuses
  `services.resolve_snapshot_date` per `data-ingestion-tp` REQ-11.
- **Empty-DB**: dashboard MUST render against an empty DB (the
  drill-down panel never mounts in the empty-state branch because
  `/snapshots/latest` 404s short-circuit the page before any region
  selection is possible).
- **Frozen UI strings** — see "Frozen UI strings" subsection above.
  Every byte-exact string is asserted in vitest tests.
- **Theme tokens only** (CLAUDE.md): Chakra theme tokens (no hardcoded
  hex; chart colors via `system.token.var("colors.ui.primary")`); avg-
  age KPI uses `Intl.NumberFormat("en-US")` + `tabular-nums`;
  `cursor="default"` on chart cards; no `ui.text.muted` on body text.
- **Heatmap component reuse**: the planner MUST evaluate whether the
  Age × Mileage heatmap component shipped by `polish-brand-model` REQ-4
  (`AgeMileageHeatmapPerBrand.tsx`) can be reused directly with a
  region-scoped data shape. If yes, reuse; if not (e.g. the data shape
  diverges, or the brand-axis assumption is hardwired), ship a region-
  scoped variant `RegionAgeMileageHeatmap.tsx`. The decision is
  documented in `design.md`.
- **URL contract**: route remains `/regional`; search params (unchanged
  from `dashboard-regional`) drive panel visibility. No new search params
  are introduced by this spec.
- **Gate**: `make check` MUST be green before any task flips to ✅.
  Browser-probe (qa-engineer per ADR-0020) is run by the qa-engineer agent
  but is NOT a `/loop` gate (per ADR-0002).
- **Single source of truth for Domestic**: REQ-6 reuses the
  `_classify_origin_bloc()` SQL helper from `polish-data-quality` REQ-4.
  The drill-down endpoint MUST NOT duplicate the CASE expression locally.

## Dependencies

- **Wave 1 hard prerequisite**: `polish-data-quality` (REQ-4 ships
  `_classify_origin_bloc()`). REQ-6 of this spec cannot land until
  `polish-data-quality` lands.
- **Sibling Wave 2 reference**: `polish-brand-model` (REQ-4 ships
  `AgeMileageHeatmapPerBrand.tsx`) — REQ-1 widget MAY reuse, see
  Constraints note.
- **ADR-0027** (single-graph-per-row) — REQ-14.
- **ADR-0025** (Domestic-bucket rule) — REQ-6.
- **`dashboard-regional`** — host dashboard; this spec extends it without
  modifying its existing 19 REQs.
- **`dashboard-age-mileage`** — REQ-1 reuses bucket constants (decisions
  1 + 2 in that spec).
- **`data-ingestion-tp`** — REQ-2 indexes; REQ-11 `resolve_snapshot_date`.

## Open questions

_(none — all questions resolved 2026-04-29 by the pre-resolved decisions
list and constraints above. The heatmap-component-reuse choice is
captured as a planner decision under Constraints, not an open question;
either path is acceptable by the spec.)_

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DB-3 — Regional Distribution backlog entry
- `docs/findings.md` — 69-column TP schema, esp. `APSKRITIS`,
  `SAVIVALDYBE`, `MARKE`, `KOMERCINIS_PAV`, `DEGALAI`, `ELEKTRINE_TP`,
  `KILMES_SALIS`, `PIRM_REG_DATA`, `PIRM_REG_DATA_LT`, `vehicle_age_years`
- `docs/specs/dashboard-regional/spec.md` — host dashboard (this spec
  extends it; no modifications)
- `docs/specs/polish-data-quality/spec.md` — Wave 1 dependency for
  REQ-6's Domestic rule
- `docs/specs/polish-brand-model/spec.md` — sibling spec; REQ-4 ships
  the brand-axis age-mileage heatmap component evaluated for reuse here
- `docs/specs/dashboard-age-mileage/spec.md` — bucket constants for REQ-1
- `docs/specs/data-ingestion-tp/spec.md` — REQ-2 (indexes), REQ-11
  (snapshot-default)
- `docs/specs/table-foundation/spec.md` — `<DataTable>` retry-button
  styling reused in REQ-15
- `backend/app/modules/vehicles/regional.py` — existing region-scoped
  helpers (REQ-3, REQ-4 in `dashboard-regional`)
- `backend/app/modules/vehicles/services.py` — `resolve_snapshot_date`,
  `EU_MEMBER_ISO3`, urban-classification frozenset, and (post-Wave 1)
  `_classify_origin_bloc()`
- `frontend/src/routes/_layout/regional.tsx` — host route
- `frontend/src/components/Regional/*.tsx` — sibling widget components
- `frontend/src/lib/regional.ts` — shared query factories
- `docs/decisions/0025-redefine-domestic-bucket-using-registration-date-signals.md`
- `docs/decisions/0027-*.md` — single-graph-per-row layout
- `docs/decisions/0021-*.md` — Chakra UI v3 + theme tokens
- `docs/decisions/0022-*.md` — design-reviewer agent

## Change log

- 2026-04-29 — initial spec; encodes user feedback 2026-04-29 § 5.1 as
  18 REQs (6 backend endpoints + 12 frontend / panel / test
  requirements), 14 pinned decisions, 0 open questions. Hard dependency
  on Wave 1 `polish-data-quality` for the Domestic-bucket rule used by
  REQ-6.

# Spec: Fleet Overview — Powertrain & Emission-Standard Widgets

> **Slug:** `fleet-overview-emissions-widgets`  **Priority:** P1 (v1.x add-on)  **Source:** `docs/features.md` § DB-1 (Fleet Overview, P0) — feature follow-up; `docs/features.md` § DB-4 (Fuel & Emissions, future) provides the analytical motivation but this is an in-place additive enhancement to the existing DB-1 dashboard, NOT a standalone DB-4 dashboard.

## Background

The Fleet Overview dashboard shipped via `fleet-overview-dashboard` (DB-1) and is
currently live at `/` with **5 widgets**: totals card + 5 Recharts charts
(`by-category`, `by-fuel`, `by-owner-type`, `by-county`, `by-age`). All
backend stats endpoints follow the `services.resolve_snapshot_date` snapshot-default
contract and return `404 {"detail": "no snapshots ingested yet"}` when the DB
is empty (see `fleet-overview-dashboard` REQ-7).

This v1.x add-on extends that dashboard with **2 additional Recharts widgets**
that surface fleet-wide environmental signal already present in the source CSV
(see `docs/findings.md` rows 31, 33, 34, 47):

1. **Powertrain mix** — derived enum (ICE / Hybrid / BEV / Unknown) computed
   from `DEGALAI` + `ELEKTRINE_TP` + `HIBRIDINES_TP_KATEGORIJA`. Renders as a
   Recharts donut with up to 4 slices.
2. **Emission standard distribution** — `TERSALU_LYGIS` bucketed into Euro 1
   .. Euro 6 + Other + Unknown (8 fixed buckets). Renders as a Recharts bar
   chart sorted in **fixed Euro-level order** (Euro 1, Euro 2, …, Euro 6,
   Other, Unknown) — analogous to the existing `by-age` chart's
   fixed-bucket-order contract.

After this spec ships, the Fleet Overview will have **7 widgets total**, which
is the agreed soft cap for this page (further breakdowns belong to future
dedicated dashboards under DB-4 / DB-2 / DB-3).

### Authoritative across the dashboard family

The endpoints defined here are the **authoritative source** of Euro-standard
distribution and powertrain derivation for the entire dashboard family. The
in-flight `dashboard-fuel-emissions` spec (DB-4) **reuses
`/api/v1/vehicles/stats/by-emission-standard` directly** instead of defining a
duplicate endpoint, and imports the canonical `derive_powertrain(row)` helper
from `backend/app/modules/vehicles/services.py` instead of re-deriving the
rule. The 8-bucket scheme and label set (`Euro 1`..`Euro 6`, `Other`,
`Unknown`) and the powertrain enum (`BEV`, `Hybrid`, `ICE`, `Unknown`) are
therefore **stable, cross-dashboard contracts** — see Constraints for the
co-ordination rule.

### Why these 2 first

- They consume CSV columns that are **already loaded** by `data-ingestion-tp`
  (no schema change, no new lookup table needed beyond what already exists for
  `degalai`).
- They satisfy two of the three DB-4 contractual bullets (powertrain
  distribution + emission-standard distribution) inside the existing
  Fleet Overview surface, without committing to the full DB-4 dashboard
  (CO₂ analysis + EV adoption time-series are explicitly deferred — see
  Non-goals).
- Both are stateless `GROUP BY` aggregates — same shape as the 6 endpoints
  already shipped by DB-1.

### Pre-resolved decisions (do NOT re-litigate)

Mirrors the `fleet-overview-dashboard` decision block.

1. **Powertrain derivation rule** (computed in SQL, NOT a stored derived
   column — kept in the service layer so we can iterate without a migration).
   The rule lives ONCE as `derive_powertrain(row)` in
   `backend/app/modules/vehicles/services.py` and is the canonical
   implementation imported by `dashboard-fuel-emissions`:
   - `if ELEKTRINE_TP = 'Y' → 'BEV'`
   - `elif HIBRIDINES_TP_KATEGORIJA IS NOT NULL AND HIBRIDINES_TP_KATEGORIJA <> '' → 'Hybrid'`
   - `elif DEGALAI IS NOT NULL AND DEGALAI <> '' AND DEGALAI <> '--' → 'ICE'`
   - `else → 'Unknown'`
   - The four bucket labels are emitted by the backend as the byte-exact
     strings `BEV`, `Hybrid`, `ICE`, `Unknown` (asserted in tests).
2. **Emission-standard bucketing rule** (also SQL-side, no derived column).
   The rule lives ONCE in `backend/app/modules/vehicles/services.py` (as a SQL
   `CASE WHEN` expression OR an equivalent per-row Python helper at the
   planner's discretion) and is the canonical implementation reused by
   `dashboard-fuel-emissions`:
   - `TERSALU_LYGIS` is a free-text column whose values include patterns like
     `EURO6 AP`, `EURO 6`, `EURO 5`, `EURO4`, etc. Bucketing matches the
     numeric Euro level via case-insensitive `^EURO\s*([1-6])` (optional
     whitespace, any suffix permitted — e.g., `EURO6 AP`, `EURO 6 AG`,
     `euro4` all map to their Euro N bucket).
   - **8 buckets emitted in this fixed order**: `Euro 1`, `Euro 2`, `Euro 3`,
     `Euro 4`, `Euro 5`, `Euro 6`, `Other`, `Unknown`.
     - `Euro N` (N ∈ 1..6): `TERSALU_LYGIS` matches the regex above. Display
       label uses ASCII space + mixed case: `Euro 1`, NOT `EURO1`. **Note**:
       Euro 6 sub-classes (`EURO6 AP`, `EURO6 AG`, `EURO6 AJ`, …) ALL collapse
       into the single `Euro 6` bucket — the previous `Euro 6+` label is
       retired.
     - `Other`: `TERSALU_LYGIS` is non-empty and not `--` but does NOT match
       any Euro 1..Euro 6 pattern (older national standards, vendor tags,
       exotic codes). Display label: byte-exact `Other`.
     - `Unknown`: `TERSALU_LYGIS IS NULL OR TRIM(TERSALU_LYGIS) = '' OR
       TRIM(TERSALU_LYGIS) = '--'`. Display label: byte-exact `Unknown`.
3. **Reuse `services.resolve_snapshot_date`** — both endpoints accept an
   optional `snapshot_date=YYYY-MM-DD` and default to the latest successful
   snapshot, identical to the 6 existing stats endpoints.
4. **Reuse the 404 empty-state contract** from `fleet-overview-dashboard`
   REQ-7: when no snapshot exists and no explicit `snapshot_date` is provided,
   return `404 {"detail": "no snapshots ingested yet"}`. The frontend gates on
   `/snapshots/latest` exactly like REQ-9 of `fleet-overview-dashboard` —
   these 2 new queries are added to the existing fan-out, NOT a parallel
   pointer.
5. **Auth**: every endpoint requires `current_active_user` (per ADR-0007 /
   ADR-0014 / ADR-0019), same as the 6 existing endpoints.
6. **EN-only.** No i18n. Hardcoded English chart titles + tooltip labels.
7. **Recharts already installed** — no new deps. `Donut` is just `<PieChart>`
   with an inner radius (no separate component).
8. **No Redis caching, no materialized views in v1** — single `GROUP BY` per
   endpoint against `vehicle_snapshots` using existing indexes from
   `data-ingestion-tp` REQ-2. Same rationale as the 6 existing endpoints.
9. **Render in the existing chart grid, NOT a new page.** The 2 new charts
   slot into the `<SimpleGrid data-testid="charts-grid">` in
   `frontend/src/routes/_layout/index.tsx` after the 5 existing charts.
   Sidebar unchanged. Route `/` unchanged. No new TanStack route.
10. **Soft cap**: 7 widgets max on Fleet Overview. This spec brings the page
    from 5 → 7 widgets and CLOSES the cap; further widgets need a new
    dashboard, not another in-place addition.

## Summary

Add **2 aggregate-statistic endpoints** to `backend/app/modules/vehicles/`
(`/stats/by-powertrain`, `/stats/by-emission-standard`) and **2 Recharts
chart components** under `frontend/src/components/FleetOverview/`
(`PowertrainChart`, `EmissionStandardChart`). Wire them into the existing
`/_layout/index.tsx` fan-out and grid. Reuse all existing patterns: snapshot
resolver, 404 empty-state, `current_active_user`, `dashboardStatsQueryKeyPrefix`
react-query prefix, single-spinner loading, single-alert error with shared
Retry, frozen UI strings. The
`/api/v1/vehicles/stats/by-emission-standard` endpoint and the
`derive_powertrain(row)` helper are the **authoritative implementations** for
the dashboard family and are reused by `dashboard-fuel-emissions`.

## Requirements (EARS-lite)

### Backend — 2 new aggregate-statistic endpoints

Both endpoints follow the conventions established by `fleet-overview-dashboard`
REQ-1 .. REQ-7 (auth, snapshot resolver, 404, single `GROUP BY`,
`snapshot_date` in response body).

- **REQ-1**: WHEN a client calls
  `GET /api/v1/vehicles/stats/by-powertrain`, THE SYSTEM SHALL return per-
  derived-powertrain counts in the FIXED order `["BEV", "Hybrid", "ICE",
  "Unknown"]`.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"powertrain": str,
      "count": int}, ...] }`.
    - `powertrain` ∈ `{"BEV", "Hybrid", "ICE", "Unknown"}` byte-exact.
    - Items returned in the FIXED order above; buckets with `count == 0` are
      STILL included so the donut renders 4 stable slices (mirrors
      `fleet-overview-dashboard` REQ-6's stable-bucket rule).
    - Derivation matches Pre-resolved decision 1 (BEV → Hybrid → ICE →
      Unknown precedence), implemented by the canonical
      `derive_powertrain(row)` helper in `services.py`.
    - Integration test against a hand-crafted ~10-row fixture spanning all 4
      buckets asserts each `count` matches and the order is preserved.

- **REQ-2**: WHEN a client calls
  `GET /api/v1/vehicles/stats/by-emission-standard`, THE SYSTEM SHALL return
  per-Euro-level counts in the FIXED 8-bucket order `["Euro 1", "Euro 2",
  "Euro 3", "Euro 4", "Euro 5", "Euro 6", "Other", "Unknown"]`.
  - **Acceptance**:
    - Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"emission_standard": str,
      "count": int}, ...] }`.
    - `emission_standard` ∈ `{"Euro 1", "Euro 2", "Euro 3", "Euro 4",
      "Euro 5", "Euro 6", "Other", "Unknown"}` byte-exact (regular ASCII
      space; mixed case).
    - Items returned in the FIXED 8-bucket order above; buckets with
      `count == 0` are STILL included so the bar chart renders **8 stable
      bars** (mirrors `stats_by_age`'s contract from `fleet-overview-dashboard`
      REQ-6).
    - Bucketing matches Pre-resolved decision 2 (case-insensitive
      `^EURO\s*([1-6])` match; Euro 6 sub-classes ALL collapse into `Euro 6`;
      non-empty non-Euro values collapse into `Other`; NULL / empty / `--`
      collapse into `Unknown`).
    - Integration test against a hand-crafted fixture covering **all 8
      buckets** (including at least one `EURO6 AP` row to validate the
      Euro 6 collapse, one non-Euro vendor tag like `STAGE V` or similar to
      validate `Other`, and one NULL/empty row to validate `Unknown`) asserts
      each `count` matches and the order is preserved. The test ALSO verifies
      that buckets with `count == 0` are returned in-place with `count: 0`,
      matching the `stats_by_age` shape.

- **REQ-3**: WHEN either of the 2 new stats endpoints is called against an
  empty DB without an explicit `snapshot_date`, THE SYSTEM SHALL return
  `404 {"detail": "no snapshots ingested yet"}`.
  - **Acceptance**:
    - Behaviour matches `fleet-overview-dashboard` REQ-7 — uses the shared
      `services.resolve_snapshot_date` helper.
    - Integration test exercises the 404 for each of the 2 endpoints.

- **REQ-4**: WHEN either of the 2 new stats endpoints is called by an
  unauthenticated client, THE SYSTEM SHALL return `401`.
  - **Acceptance**:
    - Both routes wired through the `current_active_user` dependency, same as
      the 6 existing stats endpoints.
    - Integration test exercises the 401 for each of the 2 endpoints.

### Frontend — 2 new Recharts chart components + grid wiring

- **REQ-5**: WHEN the Fleet Overview dashboard mounts and `/snapshots/latest`
  returns 200, THE SYSTEM SHALL fan out **8** parallel react-query stats
  fetches (the 6 existing + the 2 new).
  - **Acceptance**:
    - Two new query-options factories live in
      `frontend/src/lib/dashboard.ts` (or sibling): `dashboardStatsByPowertrainQueryOptions`
      and `dashboardStatsByEmissionStandardQueryOptions`. Both reuse
      `dashboardStatsQueryKeyPrefix` so the existing Retry button (which
      invalidates that prefix) re-fires them too without code changes.
    - Both queries are gated behind `enabled: statsEnabled` (the same
      `pointerQuery.data !== undefined && !pointerQuery.isError` flag the 6
      existing queries use), so a `/snapshots/latest` 404 STILL prevents
      these 2 new fetches from firing — preserving REQ-9 of
      `fleet-overview-dashboard`.
    - Vitest test mocks `/snapshots/latest` to 404 and asserts that NEITHER
      `/api/v1/vehicles/stats/by-powertrain` nor
      `/api/v1/vehicles/stats/by-emission-standard` is fetched.

- **REQ-6**: WHEN both new stats fetches resolve, THE SYSTEM SHALL render the
  2 new charts as the 6th and 7th tiles of the existing
  `<SimpleGrid data-testid="charts-grid">`.
  - **Acceptance**:
    - `PowertrainChart` lives at
      `frontend/src/components/FleetOverview/PowertrainChart.tsx` and renders
      a Recharts `<PieChart>` with a `<Pie>` configured as a donut
      (`innerRadius` > 0). Up to 4 slices: `BEV`, `Hybrid`, `ICE`, `Unknown`.
      Slices with `count == 0` are filtered OUT visually (donuts look bad
      with empty wedges) but the underlying data array still has length 4 —
      the filter is a `.filter(d => d.value > 0)` immediately before the
      `<Pie data={…} />` prop. `data-testid="chart-powertrain"` on the
      `Card.Root`.
    - `EmissionStandardChart` lives at
      `frontend/src/components/FleetOverview/EmissionStandardChart.tsx` and
      renders a Recharts `<BarChart>`. **All 8 bars** rendered in the FIXED
      Euro-level order from REQ-2, including zero-count bars (mirrors
      `AgeChart`'s contract for visual stability).
      `data-testid="chart-emission-standard"`.
    - Both new charts use the same `Card.Root` + `Card.Header` /
      `Card.Title` + `Card.Body` skeleton as the existing 5 charts (see
      `frontend/src/components/FleetOverview/FuelChart.tsx` for the canonical
      shape).
    - One unit test per chart asserts the expected Recharts primitive
      (`<PieChart>` for Powertrain, `<BarChart>` for Emission Standard) and
      that the data array has the expected length (4 / **8**) in expected
      order.

- **REQ-7**: WHEN any of the 2 new stats fetches is pending, THE SYSTEM SHALL
  participate in the existing single-spinner loading branch.
  - **Acceptance**:
    - The two new queries are appended to the existing `statsQueries` tuple
      in `routes/_layout/index.tsx` so the existing
      `statsQueries.some((q) => q.isPending && q.fetchStatus !== "idle")`
      check covers them. NO new spinner appears.
    - Vitest test mocks the new endpoints as pending while the other 6 are
      resolved and asserts the byte-exact `Loading dashboard data` aria-label
      is still the only loading indicator.

- **REQ-8**: WHEN any of the 2 new stats fetches errors, THE SYSTEM SHALL
  participate in the existing single-alert error branch and the existing
  Retry button SHALL re-fire all 8 stats queries.
  - **Acceptance**:
    - The two new queries are appended to `statsQueries`, so the existing
      `statsQueries.some((q) => q.isError)` predicate already covers them.
    - The existing Retry handler
      (`queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })`)
      re-fires the 2 new queries via prefix-match (REQ-5 keys them under
      `dashboardStatsQueryKeyPrefix`), with NO change to the Retry handler.
    - Vitest test mocks the powertrain endpoint as 500, asserts the
      byte-exact `Failed to load dashboard data.` alert, clicks Retry, and
      asserts the powertrain endpoint is re-fetched.

### Tests

- **REQ-9**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the new
  stats-endpoint test matrix.
  - **Acceptance**:
    - 2 integration tests (one per endpoint) ingest a hand-crafted ~14-row
      fixture spanning all 4 powertrain buckets AND all **8**
      emission-standard buckets and assert the aggregates match.
    - 2 empty-DB tests assert `404 {"detail": "no snapshots ingested yet"}`.
    - 2 unauthenticated tests assert `401`.
    - Fixture lives at
      `backend/tests/vehicles/fixtures/sample-emissions.csv` (≤14 rows) and
      is loaded via the existing testcontainer fixture pattern
      (`Base.metadata.create_all`, NOT alembic) — same convention as
      `fleet-overview-dashboard` REQ-13.

- **REQ-10**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the new
  chart test matrix.
  - **Acceptance**:
    - One unit test per new chart asserts the expected Recharts primitive
      and data shape (length 4 for powertrain, length **8** for emission
      standard).
    - The existing route-level integration test
      `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` is updated
      to mock the 2 new endpoints alongside the existing 6 and to assert
      both new chart `data-testid`s (`chart-powertrain`,
      `chart-emission-standard`) appear in the rendered DOM.
    - The existing empty-state test is updated to assert that the 2 new
      endpoints are ALSO not fetched on `/snapshots/latest` 404.
    - The existing loading-state and error-state tests continue to pass
      with the 2 new queries appended to the fan-out.

### Browser-probe (qa-engineer, ADR-0020)

- **REQ-11**: WHEN the qa-engineer runs the ADR-0020 browser-probe for this
  spec, THE SYSTEM SHALL be exercised in TWO passes (populated + empty) and
  findings appended to `docs/specs/fleet-overview-emissions-widgets/notes.md`.
  - **Acceptance**:
    - Pass 1 (populated): probe ingests the existing
      `tests/fixtures/sample-50.csv` via
      `cd backend && uv run python -m app.modules.vehicles.cli ingest
      --csv tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`, runs
      `make backend-dev` + `make frontend-dev`, signs in with the seeded
      admin, navigates to `/`, and asserts:
      (a) all 7 chart `data-testid`s are present in the DOM
      (`chart-category`, `chart-fuel`, `chart-owner-type`, `chart-county`,
      `chart-age`, `chart-powertrain`, `chart-emission-standard`);
      (b) both `/api/v1/vehicles/stats/by-powertrain` and
      `/api/v1/vehicles/stats/by-emission-standard` returned 200;
      (c) no console errors;
      (d) the powertrain donut shows ≥1 visible slice and the emission
      bar chart shows the **8 bars** in the fixed Euro-level order.
    - Pass 2 (empty): truncate `vehicle_snapshots` + `import_log` (or use a
      fresh testcontainer DB), navigate to `/`, assert the byte-exact
      empty-state copy from `fleet-overview-dashboard` REQ-9 is still the
      only thing rendered (no chart `data-testid`s present), and assert
      NEITHER of the 2 new `/stats/*` endpoints was called.
    - Findings (screenshots + network log + console log) appended to
      `docs/specs/fleet-overview-emissions-widgets/notes.md`.

## Frozen UI strings (assert byte-exact in tests)

Two new chart titles are introduced. All four byte-exact strings from
`fleet-overview-dashboard` (empty-state, loading aria-label, error copy,
header pattern) are reused unchanged.

- Powertrain chart card title: `Powertrain mix`
- Emission-standard chart card title: `Emission standards`
- Powertrain bucket labels (already enumerated in REQ-1): `BEV`, `Hybrid`,
  `ICE`, `Unknown`
- Emission-standard bucket labels (already enumerated in REQ-2, **8
  byte-exact strings**): `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`,
  `Euro 6`, `Other`, `Unknown`

## Non-goals

- **CO₂ emissions analysis** (`CO2_KIEKIS`, `CO2_KIEKIS_WLTP`,
  `CO2_SUMAZEJIMAS_*`) — separate spec under DB-4 once we commit to the
  full Fuel & Emissions dashboard.
- **EV adoption time-series / trend lines** — needs multi-snapshot data;
  deferred to `delta-tracker` once ≥4 snapshots exist (same gate as DB-1's
  YoY indicators).
- **Drill-down** by powertrain or emission standard into per-make / per-region
  breakdowns — DB-2 / DB-3.
- **Filters** (e.g., "show emission standards for diesel only") — QB-1.
- **Materialized views or Redis caching** for the 2 new endpoints — same
  rationale as `fleet-overview-dashboard`'s decision 9; database-direct in
  v1.
- **A new dedicated DB-4 dashboard** — explicitly out of scope; this spec is
  an additive enhancement to DB-1 only. Once the 7-widget cap on Fleet
  Overview is full, future powertrain / emissions breakdowns belong on a new
  page.
- **Exposing the derived `powertrain` enum as a stored column or new lookup
  table** — kept service-layer / SQL-derived per Pre-resolved decision 1.
- **i18n / Lithuanian translations** — locked to EN-only.
- **New TanStack route, new sidebar entry** — render in-place in
  `routes/_layout/index.tsx`.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001,
  ADR-0005). Module shape per ADR-0003 — code lands in
  `backend/app/modules/vehicles/{routes,schemas,services}.py`.
- **Auth**: both endpoints require `current_active_user` (ADR-0007, ADR-0014,
  ADR-0019).
- **Frontend stack**: React 18 + Vite + TS + TanStack Router + Chakra UI v3 +
  react-query + Recharts (existing dep — DO NOT add a new charting library).
- **Performance**: each endpoint MUST execute as a single `GROUP BY` query
  against `vehicle_snapshots`. Target wall-time at 2.4M rows: <1s p95 on
  local Postgres. No materialized views, no Redis caching in v1.
- **Snapshot-default**: both endpoints reuse `services.resolve_snapshot_date`.
  404 propagates to the frontend as the empty-state signal via the existing
  `/snapshots/latest` pointer (NOT a parallel pointer).
- **Empty-DB**: dashboard MUST continue to render against an empty DB with
  the existing byte-exact empty-state copy.
- **No new dependencies**: no `package.json` / `pyproject.toml` additions.
- **Frozen UI strings**: 2 new card titles (`Powertrain mix`, `Emission
  standards`) plus the 4 inherited strings from `fleet-overview-dashboard`
  plus the **8** byte-exact emission-standard bucket labels and the 4
  byte-exact powertrain bucket labels. All asserted byte-exact in tests.
- **Authoritative bucketing rule**: the case-insensitive `^EURO\s*([1-6])`
  regex / normalisation lives ONCE in
  `backend/app/modules/vehicles/services.py` (as a SQL `CASE WHEN` or an
  equivalent per-row Python helper) and is the single source of truth for
  Euro-standard bucketing across the backend.
- **Authoritative powertrain helper**: the `derive_powertrain(row)` helper in
  `backend/app/modules/vehicles/services.py` is the canonical implementation
  across the dashboard family. `dashboard-fuel-emissions` imports this helper
  rather than re-deriving the rule.
- **Cross-dashboard stability** — `/api/v1/vehicles/stats/by-emission-standard`
  is consumed by ≥2 dashboards (Fleet Overview here + Fuel & Emissions via
  `dashboard-fuel-emissions`). **DO NOT change the bucket boundaries, the
  fixed 8-bucket order, or the byte-exact display labels without a
  coordinated `/refine` of every consuming spec.** The same coordination rule
  applies to the `derive_powertrain(row)` helper's enum (`BEV`, `Hybrid`,
  `ICE`, `Unknown`).
- **Gate**: `make check` (backend + frontend) MUST be green before any task
  flips to ✅. Browser-probe (REQ-11) is run by qa-engineer per ADR-0020 and
  is NOT a `/loop` gate (per ADR-0002).
- **No filters in v1**: `/` accepts NO query params.
- **Soft cap**: 7 widgets max on this dashboard — this spec closes the cap.

## Open questions

None. All decisions pre-resolved by the `/spec` brief and the 2026-04-27
refine; bucket scheme is now aligned with `dashboard-fuel-emissions`.

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DB-1 (Fleet Overview, P0) — parent feature; § DB-4
  (Fuel & Emissions, future) — analytical motivation for these 2 widgets
- `docs/findings.md` — frozen 69-column TP schema; specifically rows 31
  (`DEGALAI`), 33 (`ELEKTRINE_TP`), 34 (`HIBRIDINES_TP_KATEGORIJA`), 47
  (`TERSALU_LYGIS`)
- `docs/specs/fleet-overview-dashboard/spec.md` — parent spec; mirrors the
  REQ structure, snapshot-default contract (REQ-1..7), 404 empty-state
  contract (REQ-7, REQ-9), single-spinner loading (REQ-11), shared Retry
  (REQ-12), browser-probe two-pass shape (REQ-15)
- `docs/specs/dashboard-fuel-emissions/spec.md` — downstream consumer of
  `/api/v1/vehicles/stats/by-emission-standard` and of the
  `derive_powertrain(row)` helper; bucket scheme MUST stay synchronised with
  this spec
- `docs/specs/data-ingestion-tp/spec.md` — REQ-2 (indexes), REQ-11
  (snapshot-default + `/snapshots/latest`)
- `frontend/src/components/FleetOverview/FuelChart.tsx` — canonical
  `Card.Root` + Recharts skeleton reused by the 2 new charts
- `frontend/src/components/FleetOverview/AgeChart.tsx` — canonical
  fixed-bucket-order pattern reused by `EmissionStandardChart`
- `frontend/src/routes/_layout/index.tsx` — existing dashboard route extended
  in-place (REQ-5, REQ-6, REQ-7, REQ-8)
- `frontend/src/lib/dashboard.ts` — `dashboardStatsQueryKeyPrefix` reused so
  the existing Retry covers the 2 new queries via prefix-match
- `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005` (uv),
  `0006` (gate aggregation), `0007` (auth), `0014` (Argon2), `0019`
  (fastapi-users + pwdlib), `0020` (browser-probe)

## Change log

- 2026-04-27 — initial draft. 11 REQs covering 2 backend endpoints
  (`/stats/by-powertrain`, `/stats/by-emission-standard`), 2 Recharts chart
  components (`PowertrainChart` donut, `EmissionStandardChart` bar in
  fixed Euro-level order), in-place wiring into the existing 5-chart grid
  (no new route, no new sidebar entry), backend + frontend test matrices,
  and a two-pass qa-engineer browser-probe. All decisions pre-resolved per
  the `/spec` brief; open questions section is empty.
- 2026-04-27 — refine. **Bucket scheme expanded from 7 → 8** to align with
  the parallel `dashboard-fuel-emissions` (DB-4) spec: `Euro 6+` retired in
  favour of separate `Euro 6` + new `Other` buckets; final fixed order is
  `Euro 1, Euro 2, Euro 3, Euro 4, Euro 5, Euro 6, Other, Unknown`.
  `Other` added to the byte-exact frozen UI strings. REQ-2, REQ-6, REQ-9,
  REQ-10, REQ-11 updated to assert 8 buckets / 8 bars / 8 byte-exact labels
  and to require the fixture to cover all 8 buckets including a non-Euro
  vendor tag for `Other`. **Endpoint designated authoritative** across the
  dashboard family: new Background subsection plus Constraints bullets pin
  the regex normalisation, the 8-bucket fixed order, the
  `derive_powertrain(row)` helper as canonical, and the cross-dashboard
  stability rule (no bucket / label changes without coordinated refine of
  consumers). References updated to point at
  `docs/specs/dashboard-fuel-emissions/spec.md` as a downstream consumer.

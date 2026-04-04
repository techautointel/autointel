# Spec: Import Origins Dashboard

> **Slug:** `dashboard-import-origins`  **Priority:** P0  **Source:** `docs/features.md` § DB-6

## Background

The fourth pre-built dashboard surface, answering the contract question
**"Where do Lithuania's vehicles come from?"**. It analyses
`KILMES_SALIS` — the ISO 3-letter country code that registration documents
identify as the basis for the vehicle's import into Lithuania (e.g. `DEU`,
`USA`, `JPN`).

> **`KILMES_SALIS` semantic note.** Per `docs/findings.md` row 65, the field
> is the *foreign country whose registration documents formed the basis for
> the LT registration*. It is therefore a **proxy for import origin**, not a
> manufacturing-country field. A VW Golf manufactured in Germany but
> previously registered in the Netherlands would carry `KILMES_SALIS = NLD`.
> True manufacturing-country analysis would require a separate
> `GAMINTOJO_PAV`-derived heuristic (out of scope — see Non-goals).

This dashboard is the **fourth consumer** of the `data-ingestion-tp` schema
(after Fleet Overview, Vehicle Age & Mileage, and Brand & Model Analysis), and
follows the same scaffolding contract: snapshot-default endpoints, 404
empty-state, EN-only UI, Recharts only, no new dependencies.

### Data this dashboard reads

The dashboard reads `vehicle_snapshots` and joins through these existing
lookup tables / materialized columns from `data-ingestion-tp`:

- `KILMES_SALIS` — ISO-3 country code (~50 distinct values; nullable)
- `MARKE` — make (joined via `marke_id`)
- `APSKRITIS` — county (joined via `apskritis_id`, ≤10 LT counties)
- `PIRM_REG_DATA_LT` — date of first registration in Lithuania (used for
  trend-by-year analysis)
- `vehicle_age_years` — materialized at ingest per `data-ingestion-tp` REQ-1

No new ingest fields needed. No new indexes anticipated beyond those already
shipped in `data-ingestion-tp` REQ-2; if `EXPLAIN ANALYZE` shows a missing
index on `kilmes_salis`, the implementer raises it as a follow-up rather than
adding it inside this spec.

### Pre-resolved business decisions (do NOT re-litigate)

1. **UI primary language: EN only.** No i18n. Hardcoded English strings.
2. **Snapshot-default + 404 empty-state:** matches `fleet-overview-dashboard`
   exactly. Every endpoint reuses `services.resolve_snapshot_date`. Frontend
   fetches `/snapshots/latest` first; on 404 renders the empty state and does
   NOT fan out the 6 stats fetches.
3. **Auth:** every endpoint requires `current_active_user` (ADR-0007).
4. **Charting:** Recharts only. The 10×10 origin × county heatmap (REQ-3)
   uses a Chakra `Grid`-based SVG/cell layout (same approach as
   `dashboard-age-mileage`'s age-mileage matrix) — NOT a chart-lib heatmap.
5. **Top-N rules** (frozen — encoded in endpoint contracts):
   - **Top 15 + "Other"** for the country bar (REQ-1, ~50 distinct codes).
   - **Top 10** for origin × county heatmap (REQ-3), brand × origin
     correlation (REQ-4), and avg-age-by-origin (REQ-5).
   - **Top 5 + "Other"** for stacked area (REQ-2 — readability cap; 5 series
     is the visual ceiling for stacked area charts).
   - **20-year window** for the stacked area (REQ-2): rows where
     `EXTRACT(YEAR FROM PIRM_REG_DATA_LT) >= EXTRACT(YEAR FROM CURRENT_DATE) - 20`.
6. **NULL / empty `KILMES_SALIS` handling — explicit four-bucket rule** for
   the bloc-breakdown card (REQ-6):
   - `LTU` → **Domestic**
   - One of the 27 EU member-state ISO-3 codes (frozen list in the
     Constraints section below; LTU is excluded since it's already
     Domestic) → **EU**
   - NULL or empty string → **Unknown** (separate fourth slice — does NOT
     roll into Non-EU)
   - Everything else → **Non-EU**
7. **Sidebar entry:** add a new sidebar link **"Import Origins"** pointing at
   the new route `/import-origins`. Existing entries unchanged.
8. **No filters in v1** — overview-style; filtering belongs to QB-1.
9. **No Redis caching in v1** — same rationale as `fleet-overview-dashboard`
   (Postgres `GROUP BY` is <1s with existing indexes).
10. **No new dependencies** — Recharts and Chakra v3 already ship.

### Frozen UI strings (assert byte-exact in tests)

- Empty state: `No vehicle data has been imported yet. Contact your administrator.`
- Loading aria-label: `Loading import-origins dashboard`
- Error: `Failed to load import-origins data.`
- Header: `Vehicle import origins — data as of {YYYY-MM-DD}`
- Bloc card slice labels: `Domestic`, `EU`, `Non-EU`, `Unknown`
- "Other" bucket label: `Other`

### Browser-probe caveat

Per ADR-0020 the qa-engineer browser-probe MUST run in **two passes**
(populated + empty), exactly mirroring `fleet-overview-dashboard` REQ-15.
Populated pass first ingests the existing
`backend/tests/fixtures/sample-50.csv` (or the dashboard-specific fixture
written under REQ-13).

## Summary

Add 6 new aggregate-statistic endpoints under
`backend/app/modules/vehicles/routes.py` and a new Import Origins React route
at `/import-origins`. The dashboard renders a header strip, a 4-slice bloc
card, and 5 charts (top-15 country bar, stacked area, 10×10 heatmap, brand ×
origin stacked horizontal bar, avg-age bar). It gracefully renders against an
empty DB by showing a friendly empty state.

## Requirements (EARS-lite)

### Backend — aggregate stats endpoints

All endpoints below:

- live under `backend/app/modules/vehicles/routes.py` and follow ADR-0003;
- require `current_active_user` (ADR-0007);
- accept an optional `snapshot_date=YYYY-MM-DD` query param and default to
  the latest successfully-ingested snapshot via the shared
  `services.resolve_snapshot_date` helper (`data-ingestion-tp` REQ-11);
- return `404 {"detail": "no snapshots ingested yet"}` when no snapshot
  exists AND no explicit `snapshot_date` was provided;
- compute the aggregate via a single SQL `GROUP BY` query against
  `vehicle_snapshots` (no materialized views in v1);
- include `snapshot_date` in the response body.

- **REQ-1**: WHEN a client calls `GET /api/v1/vehicles/stats/by-origin`,
  THE SYSTEM SHALL return the top-15 `KILMES_SALIS` codes plus an `Other`
  bucket and a `Unknown` bucket (when present).
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"kilmes_salis_code": str, "count": int}, ...] }`. The first ≤15
      items are real ISO-3 codes sorted by `count` desc; the 16th item (if
      any rows beyond top-15 exist) is `{"kilmes_salis_code": "Other",
      "count": int}`; an `Unknown` item is appended at the END only when
      rows with NULL/empty `KILMES_SALIS` exist.
    - Integration test against a fixture spanning ≥17 distinct origins
      asserts the top-15 + Other split sums to fixture size.

- **REQ-2**: WHEN a client calls `GET /api/v1/vehicles/stats/origin-by-year`,
  THE SYSTEM SHALL return a year × origin matrix for the top-5 origins over
  the last 20 years of `PIRM_REG_DATA_LT`.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "top_origins":
      [str, ...], "items": [{"year": int, "counts": {origin_code: int,
      ..., "Other": int}}, ...] }`. `top_origins` lists the 5 globally
      top origin codes by total count over the 20-year window;
      `items` contains one entry per year in the window (years with zero
      rows still appear with all zero counts so the stacked area renders
      stably).
    - The window is `EXTRACT(YEAR FROM CURRENT_DATE) - 20` through
      `EXTRACT(YEAR FROM CURRENT_DATE)` inclusive (21 years). Rows with
      NULL `PIRM_REG_DATA_LT` are excluded.
    - Each year's `counts` object has the same key set:
      the 5 top-origin codes plus `"Other"`. `Other` aggregates everything
      outside the top-5 (including NULL/empty `KILMES_SALIS`).
    - Integration test asserts the stable key set across all year buckets
      and that per-year totals match the fixture.

- **REQ-3**: WHEN a client calls
  `GET /api/v1/vehicles/stats/origin-by-county`, THE SYSTEM SHALL return a
  100-cell origin × county matrix (top-10 origins × ≤10 counties).
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "top_origins":
      [str, ...], "counties": [{"apskritis_code": str,
      "apskritis_description_en": str | null}, ...], "items":
      [{"apskritis_code": str, "kilmes_salis_code": str, "count": int},
      ...] }`. `top_origins` has up to 10 codes; `counties` has all
      `APSKRITIS` codes present in the snapshot (≤10).
    - `items` contains one row per (county, top-origin) pair where
      `count > 0`. Cells with `count == 0` MAY be omitted; the frontend
      treats absence as zero.
    - Origins outside the top-10 are excluded from `items` (no `Other`
      column in the heatmap; this is a deliberate readability choice).
    - Integration test asserts every (county, top-origin) cell in the
      fixture appears with the expected count.

- **REQ-4**: WHEN a client calls
  `GET /api/v1/vehicles/stats/brand-by-origin`, THE SYSTEM SHALL return a
  per-brand origin breakdown for the top-10 brands × top-5 origins.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "top_origins":
      [str, ...], "items": [{"marke_code": str, "total": int,
      "counts": {origin_code: int, ..., "Other": int}}, ...] }`. The
      ≤10 items are sorted by `total` desc; `top_origins` has up to 5
      codes (globally top across the snapshot).
    - Each item's `counts` object has the same key set: the 5 top origin
      codes plus `"Other"` (which aggregates everything else, including
      NULL/empty `KILMES_SALIS`). The values sum to `total`.
    - Brands where `MARKE` is `Nuasmeninta` are pass-through (consistent
      with `fleet-overview-dashboard` decision 3) — they may legitimately
      appear in the top-10.
    - Integration test asserts the stable key set and per-brand sums.

- **REQ-5**: WHEN a client calls
  `GET /api/v1/vehicles/stats/avg-age-by-origin`, THE SYSTEM SHALL return
  the mean `vehicle_age_years` for the top-10 origins by row count.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"kilmes_salis_code": str, "count": int, "avg_age_years": float},
      ...] }`. The ≤10 items are the same set selected by REQ-1's top-10
      rule (top by count, NOT top by avg-age — to keep the cross-chart
      narrative consistent), sorted by `count` desc.
    - `avg_age_years` is `AVG(vehicle_age_years)` rounded to 1 decimal
      place; rows where `vehicle_age_years IS NULL` are excluded from the
      mean (but counted in `count`).
    - Origins where every row has NULL `vehicle_age_years` return
      `avg_age_years: null`.
    - Integration test asserts the values against a hand-computed fixture
      mean.

- **REQ-6**: WHEN a client calls
  `GET /api/v1/vehicles/stats/origin-bloc-breakdown`, THE SYSTEM SHALL
  return the four-bucket Domestic / EU / Non-EU / Unknown counts.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"bloc": "Domestic", "count": int}, {"bloc": "EU", "count": int},
      {"bloc": "Non-EU", "count": int}, {"bloc": "Unknown", "count":
      int}] }`. All FOUR buckets are ALWAYS present in this fixed order,
      even when count is 0.
    - Bucket assignment follows the rule frozen in business decision 6:
      `LTU` → Domestic; one of the 27 EU member-state ISO-3 codes (see
      Constraints) → EU; NULL or empty string `KILMES_SALIS` → Unknown;
      everything else → Non-EU.
    - The EU member-state ISO-3 list is encoded as a module-level
      constant `EU_MEMBER_ISO3` in `backend/app/modules/vehicles/services.py`.
    - Integration test against a fixture covering all four buckets
      asserts each count and the fixed slice order.

- **REQ-7**: WHEN any of the 6 stats endpoints (REQ-1..REQ-6) is called
  against an empty DB without an explicit `snapshot_date`, THE SYSTEM SHALL
  return `404 {"detail": "no snapshots ingested yet"}`.
  - **Acceptance**:
    - Behaviour matches `fleet-overview-dashboard` REQ-7. The frontend
      treats 404 from `/snapshots/latest` as the empty-state signal and
      DOES NOT fan out the 6 stats fetches.
    - 6 empty-DB integration tests (one per endpoint) assert this.

### Frontend — Import Origins route

- **REQ-8**: WHEN an authenticated user navigates to `/import-origins`,
  THE SYSTEM SHALL render the Import Origins dashboard.
  - **Acceptance**:
    - New route file `frontend/src/routes/_layout/import-origins.tsx`
      registered with TanStack Router; `routeTree.gen.ts` regenerated.
    - Sidebar gains a new entry **"Import Origins"** linking to
      `/import-origins`. Existing sidebar entries unchanged.
    - `make check-frontend` passes (eslint, prettier --check, tsc, knip,
      vitest).

- **REQ-9**: WHEN the Import Origins route mounts, THE SYSTEM SHALL fetch
  `/snapshots/latest` first; on 404 it renders the empty state and DOES
  NOT fan out the 6 stats fetches.
  - **Acceptance**:
    - Empty-state DOM contains the byte-exact string
      `No vehicle data has been imported yet. Contact your administrator.`
    - No request to `/api/v1/vehicles/stats/{by-origin,origin-by-year,
      origin-by-county,brand-by-origin,avg-age-by-origin,origin-bloc-breakdown}`
      is observed when `/snapshots/latest` returns 404.
    - Vitest test asserts both conditions.

- **REQ-10**: WHEN `/snapshots/latest` returns 200, THE SYSTEM SHALL fan
  out 6 react-query queries (one per stats endpoint) in parallel and
  render the dashboard layout.
  - **Acceptance**:
    - Header strip text: byte-exact
      `Vehicle import origins — data as of <YYYY-MM-DD>`.
    - Bloc breakdown card renders as a Recharts `<PieChart>` (donut shape)
      with the 4 fixed slices in the order Domestic, EU, Non-EU, Unknown.
      Slice labels are byte-exact `Domestic` / `EU` / `Non-EU` / `Unknown`.
    - 5 chart components render in a responsive grid:
      `OriginBar` (Recharts `<BarChart>`, top-15 + Other),
      `OriginByYearArea` (Recharts `<AreaChart>` stacked, top-5 + Other),
      `OriginByCountyHeatmap` (Chakra `<Grid>` SVG/cell — NOT Recharts),
      `BrandByOriginBar` (Recharts `<BarChart>` horizontal stacked,
      top-10 brands × top-5 origins + Other),
      `AvgAgeByOriginBar` (Recharts `<BarChart>`, top-10).
    - Each component lives under
      `frontend/src/components/ImportOrigins/` and has a unit test
      asserting it renders the expected primitive with the expected data
      shape.

- **REQ-11**: WHEN any of the 6 stats fetches is pending, THE SYSTEM
  SHALL render a single Chakra `<Spinner>` with byte-exact
  `aria-label="Loading import-origins dashboard"` in place of the chart
  grid.
  - **Acceptance**:
    - Vitest test mounts the dashboard with mocked-pending stats fetches
      and asserts the byte-exact aria-label.
    - The header strip still renders (gated only on `/snapshots/latest`).

- **REQ-12**: WHEN any of the 6 stats fetches fails, THE SYSTEM SHALL
  render a Chakra `<Alert>` with byte-exact text
  `Failed to load import-origins data.` and a Retry button that re-fires
  all queries.
  - **Acceptance**:
    - Retry button click invokes
      `queryClient.invalidateQueries({ queryKey: ['vehicles', 'stats',
      'import-origins'] })` (or equivalent), causing all 6 queries to
      refetch. The retry button reuses `<DataTable>` retry-button styling
      (consistent with `fleet-overview-dashboard` REQ-12).
    - Vitest test asserts both conditions.

### Tests

- **REQ-13**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  import-origins endpoint test matrix.
  - **Acceptance**:
    - 6 integration tests (one per endpoint REQ-1..REQ-6) ingest a
      hand-crafted ≤20-row fixture spanning all dimensions:
      ≥17 distinct `KILMES_SALIS` codes (so REQ-1's "Other" bucket is
      exercised), ≥1 LTU + ≥1 EU + ≥1 Non-EU + ≥1 NULL row (for REQ-6),
      ≥2 years of `PIRM_REG_DATA_LT` (REQ-2), ≥2 counties (REQ-3),
      ≥3 brands (REQ-4), and a mix of `vehicle_age_years` including ≥1
      NULL (REQ-5).
    - 6 empty-DB tests (one per endpoint) assert
      `404 {"detail": "no snapshots ingested yet"}`.
    - Fixture lives at
      `backend/tests/vehicles/fixtures/sample-origins.csv` and is loaded
      via the existing testcontainer pattern (`Base.metadata.create_all`,
      NOT alembic).

- **REQ-14**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the
  Import Origins test matrix.
  - **Acceptance**:
    - One unit test per chart component asserts it renders the expected
      primitive with the expected data shape (5 Recharts components +
      1 Chakra-Grid heatmap = 6 component tests; the bloc donut is part
      of the integration test below).
    - Integration test
      `frontend/src/routes/_layout/-import-origins-flow.test.tsx`
      (`-` prefix mandatory so TanStack Router does NOT treat it as a
      route) mocks all 6 stats fetches + `/snapshots/latest`, mounts the
      dashboard, and asserts header + bloc donut + each chart renders.
    - Empty-state, loading-state, and error-state tests assert the
      byte-exact frozen UI strings (REQ-9, REQ-11, REQ-12).

### Browser-probe (qa-engineer, ADR-0020)

- **REQ-15**: WHEN the qa-engineer runs the ADR-0020 browser-probe for
  this spec, THE SYSTEM SHALL be exercised in TWO passes (populated +
  empty) and findings appended to `notes.md`.
  - **Acceptance**:
    - Pass 1 (populated): probe ingests the sample fixture via
      `cd backend && uv run python -m app.modules.vehicles.cli ingest
      --csv tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`,
      runs `make backend-dev` + `make frontend-dev`, signs in, navigates
      to `/import-origins`, captures console + network + DOM snapshot,
      and asserts: byte-exact header, bloc donut shows 4 slices,
      Recharts SVGs present for the 5 charts, no console errors, all 6
      `/api/v1/vehicles/stats/*` requests returned 200.
    - Pass 2 (empty): truncate `vehicle_snapshots` + `import_log`,
      navigate to `/import-origins`, assert the byte-exact empty-state
      copy is visible and that NO `/stats/*` requests were issued.
    - Findings (screenshots + network log + console log) appended to
      `docs/specs/dashboard-import-origins/notes.md`.

## Non-goals

- **Multi-snapshot trend across snapshots / YoY of origin shares** — same
  rationale as `fleet-overview-dashboard`; deferred to `delta-tracker`.
  REQ-2's "origin-by-year" uses `PIRM_REG_DATA_LT` *within a single
  snapshot* (a vintage cross-section), NOT a multi-snapshot trend.
- **Manufacturing-country analysis** — `KILMES_SALIS` is a re-registration
  proxy, not a manufacturing field. A true manufacturing-country dashboard
  would need a `GAMINTOJO_PAV`-derived heuristic (mapping manufacturer
  legal-entity strings to plant countries). Out of scope; needs its own
  spec + data source.
- **Filters** (brand, county, fuel, year range) on this dashboard —
  belongs to QB-1.
- **Choropleth map** of origin-of-import flows or LT counties — separate
  spec; needs Leaflet + LT/world geo boundaries.
- **CSV / PDF export** — separate spec.
- **i18n / Lithuanian translations** — locked to EN-only for v1.
- **Redis caching** for the 6 stats endpoints — same rationale as
  `fleet-overview-dashboard`; deferred until measured latency justifies it.
- **Materialized views** for origin aggregates — same rationale.
- **Drill-down into specific origin × brand × model** — belongs to QB-1.
- **Sub-bucketing Unknown into Non-EU** — explicitly rejected per business
  decision 6; Unknown is its own slice.
- **New charting library** — Recharts only; no new `package.json` entries.
- **New backend dependency** — pure SQL + existing SQLAlchemy.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001,
  ADR-0005). Module shape per ADR-0003 — code lands in
  `backend/app/modules/vehicles/{routes,schemas,services}.py`.
- **Auth**: every stats endpoint requires `current_active_user` (ADR-0007,
  ADR-0014).
- **Frontend stack**: React 18 + Vite + TS + TanStack Router + Chakra UI
  v3 + react-query + Recharts (existing deps — DO NOT add a new charting
  library).
- **Performance**: each stats endpoint MUST execute as a single (or at
  most one CTE-wrapped) `GROUP BY` query against `vehicle_snapshots`.
  Target wall-time at 2.4M rows: <1s p95 on local Postgres. No
  materialized views, no Redis caching in v1. If `EXPLAIN ANALYZE` shows a
  missing index on `kilmes_salis`, raise it as a follow-up rather than
  adding one inside this spec.
- **Snapshot-default**: every endpoint reuses
  `services.resolve_snapshot_date` (`data-ingestion-tp` REQ-11).
- **Empty-DB**: dashboard MUST render against an empty DB.
- **Frozen UI strings** (assert byte-exact in tests):
  - `No vehicle data has been imported yet. Contact your administrator.`
  - `Loading import-origins dashboard` (aria-label)
  - `Failed to load import-origins data.`
  - `Vehicle import origins — data as of {YYYY-MM-DD}`
  - Bloc slice labels: `Domestic`, `EU`, `Non-EU`, `Unknown`
  - Other-bucket label: `Other`
- **EU member-state ISO-3 list** (encoded as `EU_MEMBER_ISO3` constant in
  `backend/app/modules/vehicles/services.py`; LTU is excluded — it goes
  into the Domestic bucket):
  `AUT, BEL, BGR, HRV, CYP, CZE, DNK, EST, FIN, FRA, DEU, GRC, HUN, IRL,
  ITA, LVA, LUX, MLT, NLD, POL, PRT, ROU, SVK, SVN, ESP, SWE` plus
  Lithuania (LTU) — the constant therefore contains 26 codes for the
  EU-bloc check (LTU handled as Domestic separately). Total EU member
  states = 27 (26 EU constant entries + LTU as Domestic).
- **Top-N rules** (frozen): top 15 + Other for REQ-1; top 10 for REQ-3,
  REQ-4, REQ-5; top 5 + Other for REQ-2; 20-year window for REQ-2.
- **Gate**: `make check` (backend + frontend) MUST be green before any
  task flips to ✅. Browser-probe (REQ-15) is run by qa-engineer per
  ADR-0020 and is NOT a `/loop` gate (per ADR-0002).
- **No filters in v1**: `/import-origins` accepts NO query params.
- **No new dependencies**: no `package.json` / `pyproject.toml` additions.

## Open questions

All resolved 2026-04-27.

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DB-6 — Import Origins backlog entry (P0)
- `docs/findings.md` — `KILMES_SALIS` (row 65), `MARKE` (row 1),
  `APSKRITIS` (row 69), `PIRM_REG_DATA_LT` (row 61)
- `docs/specs/fleet-overview-dashboard/spec.md` — scaffolding template
  (snapshot-default, 404 empty-state, frozen UI strings, two-pass probe)
- `docs/specs/data-ingestion-tp/spec.md` — REQ-1 (`vehicle_age_years`),
  REQ-2 (indexes), REQ-11 (snapshot-default + `/snapshots/latest`)
- `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005`
  (uv), `0006` (gate aggregation), `0007` (auth), `0014` (Argon2),
  `0020` (browser-probe)

## Change log

- 2026-04-27 — initial draft (15 REQs, 0 open questions). 6 backend
  stats endpoints (`/stats/by-origin`, `/stats/origin-by-year`,
  `/stats/origin-by-county`, `/stats/brand-by-origin`,
  `/stats/avg-age-by-origin`, `/stats/origin-bloc-breakdown`) and a new
  Import Origins React route at `/import-origins` with sidebar entry.
  Pre-resolved decisions from the `/spec` brief locked in: 4-bucket bloc
  rule (Domestic / EU / Non-EU / Unknown — Unknown is its own slice),
  top-N caps (15 / 10 / 5), 20-year window for stacked area, EU
  member-state ISO-3 list frozen in Constraints, Chakra-Grid heatmap
  (not Recharts), Recharts-only otherwise, EN-only, no new deps,
  two-pass browser-probe.

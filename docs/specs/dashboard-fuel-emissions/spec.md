# Spec: Fuel & Emissions Dashboard

> **Slug:** `dashboard-fuel-emissions`  **Priority:** P0  **Source:** `docs/features.md` § DB-4

## Background

Second deep-dive dashboard surface in the platform: a single-page **Fuel &
Emissions** dashboard answering Level-2 product questions about powertrain
composition and environmental impact of the Lithuanian vehicle fleet. It is
the **deep-dive counterpart** to the powertrain / emissions teaser tiles
that ship inline on the Fleet Overview dashboard via the parallel
`fleet-overview-emissions-widgets` spec — Fleet Overview answers *"how big
is my market?"* with one or two compact tiles, while this dashboard answers
*"what is my fleet running on, and what are its emissions characteristics?"*
across **seven** dedicated widgets with full breakdowns (no top-N
truncation, full Euro-class ladder, CO₂ histogram with fixed bins, county
× CO₂ matrix). It satisfies contractual feature **DB-4 (Fuel & Emissions)**.

### Inter-spec dependency (load-bearing)

This spec **depends on `fleet-overview-emissions-widgets` shipping FIRST**.
The ordering constraint is hard, not advisory:

1. The emission-standard distribution widget (#3 below) reuses the
   `GET /api/v1/vehicles/stats/by-emission-standard` endpoint owned by
   `fleet-overview-emissions-widgets`. This spec does NOT define that
   endpoint; it consumes it. The frontend imports the existing
   `useByEmissionStandardQuery` hook (or the equivalent
   `dashboardStatsByEmissionStandardQueryOptions`) from the shared
   `frontend/src/lib/dashboard.ts` module that the sibling spec ships.
2. The powertrain-derivation helper used by the EV / hybrid adoption
   widget (#2) and any cross-tab logic imports the canonical
   `derive_powertrain(row)` helper from the sibling spec's
   `backend/app/modules/vehicles/services.py`. This spec does **NOT**
   define its own powertrain helper.
3. The 8-bucket Euro scheme used by widget #6 (Euro × Fuel cross-tab)
   matches the sibling spec's bucket labels byte-exact (see REQ-6 below).

There is no stub fallback. If `fleet-overview-emissions-widgets` is not
merged at planning time for this spec, the planner halts and surfaces the
ordering constraint to the orchestrator.

### Why this exists alongside `fleet-overview-emissions-widgets`

| Concern                       | `fleet-overview-emissions-widgets`         | this spec (`dashboard-fuel-emissions`) |
|-------------------------------|--------------------------------------------|----------------------------------------|
| Surface                       | Tile(s) embedded in Fleet Overview at `/`  | Standalone page at `/fuel-emissions`   |
| Depth                         | Teaser — collapsed top-N, no histograms    | Deep dive — 7 widgets, full breakdowns |
| Powertrain derivation rule    | Authoritative source                       | Imports `derive_powertrain` verbatim   |
| Emission-standard endpoint    | Authoritative source                       | Consumes — does not redefine           |
| CO₂ rule                      | n/a (sibling does not touch CO₂)           | This spec is the source                |
| New backend endpoints         | 2 (per its own spec)                       | **6** (one per widget except #3)       |
| Sidebar entry                 | None (lives on Fleet Overview)             | New entry "Fuel & Emissions"           |

### Data this dashboard reads

The dashboard reads the existing `vehicle_snapshots` schema shipped by
`data-ingestion-tp` (77 cols, 13 lookup tables, indexes from `data-ingestion-tp`
REQ-2). It uses the lookup-joined columns for `DEGALAI`, `TERSALU_LYGIS`,
`APSKRITIS`, the boolean `ELEKTRINE_TP`, the nullable
`HIBRIDINES_TP_KATEGORIJA`, the integer year extracted from
`PIRM_REG_DATA_LT`, and CO₂ columns `CO2_KIEKIS_WLTP` (preferred) and
`CO2_KIEKIS` (NEDC fallback) — all per `docs/findings.md`.

## Pre-resolved decisions (do NOT re-litigate)

1. **CO₂ fallback rule (per row)**: use `CO2_KIEKIS_WLTP` if non-null;
   else `CO2_KIEKIS` (NEDC); else bucket the row as `Unknown`. Encoded
   identically on backend (SQL `COALESCE`) and frontend (no client-side
   recomputation — backend is authoritative).
2. **Powertrain derivation**: imported verbatim from
   `fleet-overview-emissions-widgets`'s
   `backend/app/modules/vehicles/services.py` as `derive_powertrain(row)`.
   This spec does NOT define its own helper. If the sibling spec refines
   the rule later, this spec inherits the change automatically (see
   Change log).
3. **CO₂ histogram bin width**: fixed **20 g/km** bins from 0 to 400, plus a
   `400+` overflow bucket and an `Unknown` bucket. Total **21 + 1 + 1 = 23**
   fixed buckets in stable order: `0–19`, `20–39`, …, `380–399`, `400+`,
   `Unknown`. Empty buckets are still returned (count = 0) so the chart is
   stable.
4. **EV / hybrid adoption window**: last **15 years** of
   `PIRM_REG_DATA_LT` (i.e. the 15 calendar years ending at the snapshot
   year, inclusive). Years where BOTH the BEV and Hybrid counts are zero
   AND the year is *leading* (older than the first non-zero year) are
   suppressed; gaps in the middle are kept.
5. **Avg CO₂ by county**: arithmetic mean of the per-row CO₂ value (after
   the WLTP/NEDC fallback) grouped by `APSKRITIS`. Rows whose CO₂ falls
   into the `Unknown` bucket are excluded from the mean (numerator and
   denominator). All 10 LT counties are returned; counties with zero
   eligible rows return `avg_co2_g_per_km = null`.
6. **New backend endpoints** under `backend/app/modules/vehicles/routes.py`,
   one per widget except widget #3 which is reused from the sibling spec
   (**6 total** new in this spec):
   - `/api/v1/vehicles/stats/by-fuel-detail`
   - `/api/v1/vehicles/stats/ev-adoption-by-year`
   - `/api/v1/vehicles/stats/co2-distribution`
   - `/api/v1/vehicles/stats/co2-by-county`
   - `/api/v1/vehicles/stats/euro-by-fuel`
   - `/api/v1/vehicles/stats/co2-total`

   Note: `/api/v1/vehicles/stats/by-emission-standard` is **NOT** in this
   list. It is owned by `fleet-overview-emissions-widgets` and consumed
   by widget #3 of this dashboard via the shared react-query hook.
7. **Snapshot-default + 404 empty-state**: identical contract to
   `fleet-overview-dashboard` REQ-7 / REQ-9 — every endpoint accepts
   `?snapshot_date=YYYY-MM-DD`, defaults via shared
   `services.resolve_snapshot_date`, and returns
   `404 {"detail": "no snapshots ingested yet"}` when no snapshot exists
   and none was provided.
8. **Auth**: every endpoint requires `current_active_user` (ADR-0007).
9. **UI primary language**: **EN only** for v1 (matches Fleet Overview).
10. **Charting**: **Recharts only** — already a dep. No new charting
    libraries. No new backend or frontend dependencies.
11. **Sidebar entry**: new entry **"Fuel & Emissions"** linking to
    `/fuel-emissions`. Inserted directly under the existing "Fleet Overview"
    entry. The route file lives at
    `frontend/src/routes/_layout/fuel-emissions.tsx`.
12. **Browser-probe**: ADR-0020 two-pass (populated + empty), same shape as
    `fleet-overview-dashboard` REQ-15.
13. **Total fleet CO₂ proxy** is explicitly labelled as a *per-km* proxy —
    we do NOT have annual mileage and therefore cannot compute actual
    annual emitted CO₂. The card carries a frozen disclaimer string
    (see Frozen UI strings) and is the headline indicator on the page.
14. **Euro bucket scheme (8-bucket, byte-exact)**: any Euro labelling in
    this spec — including widget #6's row axis — uses the canonical
    sibling-owned scheme: `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`,
    `Euro 5`, `Euro 6`, `Other`, `Unknown` (regular ASCII space; NOT
    `EURO1..6` / `Euro 6+`). The same regex normalisation rule applies
    (case-insensitive `^EURO\s*([1-6])` match; sub-classes like
    `EURO6 AP` collapse into `Euro 6`; non-matching non-null codes go to
    `Other`; NULL `tersalu_lygis_id` rows go to `Unknown`).

## Summary

Add **6 aggregate-statistic endpoints** to `backend/app/modules/vehicles/`
and a new **Fuel & Emissions** React route at `/fuel-emissions`. The
dashboard renders a header strip with the latest-snapshot date, the
"Total fleet CO₂ proxy" indicator card, and six Recharts charts arranged
in a responsive grid (full fuel breakdown, EV/hybrid adoption multi-line,
emission-standard distribution **(consuming the sibling-owned endpoint)**,
CO₂ histogram, avg CO₂ × county horizontal bar, Euro × fuel stacked bar).
Empty-DB and error states match the Fleet Overview contract byte-for-byte.

## Requirements (EARS-lite)

### Backend — aggregate stats endpoints

All endpoints below follow the same contract as `fleet-overview-dashboard`
REQ-1..REQ-7:

- live under `backend/app/modules/vehicles/routes.py` per ADR-0003;
- require `current_active_user` per ADR-0007;
- accept optional `snapshot_date=YYYY-MM-DD`, defaulting via shared
  `services.resolve_snapshot_date`;
- return `404 {"detail": "no snapshots ingested yet"}` when no snapshot
  exists AND no explicit `snapshot_date` was provided;
- compute via a single SQL query against `vehicle_snapshots` (no
  materialized views; no Redis cache in v1);
- include `snapshot_date` in the response body.

> **Note on the emission-standard distribution endpoint** (widget #3):
> Reuses `GET /api/v1/vehicles/stats/by-emission-standard` from
> `fleet-overview-emissions-widgets` — this spec does NOT redefine the
> endpoint. The frontend hook used by widget #3 is the same one shipped
> by the sibling spec; see REQ-11 below.

- **REQ-1**: WHEN a client calls `GET /api/v1/vehicles/stats/by-fuel-detail`,
  THE SYSTEM SHALL return per-`DEGALAI` counts for ALL distinct fuel codes
  (no top-N truncation).
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"degalai_code": str, "degalai_description_en": str | null,
      "count": int}, ...] }`, sorted by `count` desc.
    - Every distinct `degalai_code` present in the snapshot appears
      exactly once. Rows with NULL `degalai_id` collapse into a single
      `{"degalai_code": "Unknown", ...}` entry only if such rows exist.
    - Integration test against the fixture asserts every fuel code in the
      fixture appears with the correct count and the counts sum to fixture
      size.

- **REQ-2**: WHEN a client calls `GET /api/v1/vehicles/stats/ev-adoption-by-year`,
  THE SYSTEM SHALL return per-year BEV and Hybrid registration counts for
  the last 15 years of `PIRM_REG_DATA_LT`.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"year": int, "bev_count": int, "hybrid_count": int}, ...] }`,
      sorted by `year` asc.
    - `bev_count` counts rows with `ELEKTRINE_TP = 'Y'`; `hybrid_count`
      counts rows with non-null `HIBRIDINES_TP_KATEGORIJA`. The two sets
      are NOT mutually exclusive (a row can be counted in both); this
      matches the powertrain-rule precedence (BEV > Hybrid) but the chart
      reports raw column-level counts so each line tells its own story.
    - Year is `EXTRACT(YEAR FROM PIRM_REG_DATA_LT)`; rows with NULL
      `PIRM_REG_DATA_LT` are excluded.
    - Window: years `(snapshot_year - 14) .. snapshot_year` inclusive
      (15 years). Leading years where BOTH counts are zero are suppressed;
      mid-window zero years are kept.
    - Integration test asserts the fixture's known year-by-year counts.

- ~~**REQ-3** (deprecated 2026-04-27): `/api/v1/vehicles/stats/by-emission-standard`
  is no longer owned by this spec. The endpoint is defined in
  `fleet-overview-emissions-widgets` REQ-2 and consumed by widget #3 of
  this dashboard. See REQ-11 for the consumer contract.~~

- **REQ-3**: WHEN a client calls `GET /api/v1/vehicles/stats/co2-distribution`,
  THE SYSTEM SHALL return CO₂ histogram counts in fixed 20 g/km bins.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"bin_label": str, "bin_lower": int | null, "bin_upper": int | null,
      "count": int}, ...] }`, returned in the FIXED order
      `["0–19", "20–39", "40–59", ..., "380–399", "400+", "Unknown"]`
      (23 entries: 20 standard bins + `400+` + `Unknown`).
    - Per-row CO₂ uses the fallback rule: `COALESCE(co2_kiekis_wltp,
      co2_kiekis)`. Rows where both are NULL bucket as `Unknown`
      (`bin_lower` and `bin_upper` are `null`).
    - Empty bins are still returned (count = 0).
    - Integration test against a fixture spanning ≥3 bins + `400+` +
      `Unknown` asserts every count and the order.

- **REQ-4**: WHEN a client calls `GET /api/v1/vehicles/stats/co2-by-county`,
  THE SYSTEM SHALL return mean CO₂ per `APSKRITIS` for the 10 LT counties.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"apskritis_code": str, "apskritis_description_en": str | null,
      "avg_co2_g_per_km": float | null, "vehicle_count": int}, ...] }`,
      sorted by `avg_co2_g_per_km` desc with `null` values sorted last.
    - Per-row CO₂ uses the same fallback as REQ-3. Rows whose CO₂ is
      NULL after the fallback are EXCLUDED from both the numerator and
      `vehicle_count` (denominator).
    - All distinct `apskritis_code` values present in the snapshot appear;
      counties with zero eligible rows return `avg_co2_g_per_km = null`
      and `vehicle_count = 0`. Rows with NULL `apskritis_id` collapse
      into a single `Unknown` entry only if such rows exist.
    - Integration test asserts the fixture's per-county means within
      ±0.01 g/km tolerance.

- **REQ-5**: WHEN a client calls `GET /api/v1/vehicles/stats/euro-by-fuel`,
  THE SYSTEM SHALL return per-(`TERSALU_LYGIS` × `DEGALAI`) counts.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"emission_standard": str, "degalai_code": str, "count": int},
      ...] }`. Empty rows are still returned in the fixed 8-bucket Euro
      order even when a (Euro × Fuel) combination has zero rows in the
      snapshot — i.e. for every fuel code present, the response includes
      8 entries (one per Euro bucket) even if some are zero. Cells with
      `count == 0` MUST be present.
    - The `emission_standard` axis uses the canonical 8-bucket sibling
      scheme **byte-exact**: `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`,
      `Euro 5`, `Euro 6`, `Other`, `Unknown` (regular ASCII space; NOT
      `EURO1..EURO6`, NOT `Euro 6+`). The same regex normalisation rule
      from Pre-resolved decision §14 applies (case-insensitive
      `^EURO\s*([1-6])`; non-matching non-null → `Other`; NULL → `Unknown`).
    - The `degalai_code` axis uses the bucketing rule from REQ-1
      (`Unknown` collapses NULL `degalai_id`).
    - Integration test asserts the fixture's Euro × fuel matrix AND that
      a fuel code with zero rows in (e.g.) `Euro 1` still emits an
      `{"emission_standard": "Euro 1", "degalai_code": "<that fuel>",
      "count": 0}` entry.

- **REQ-6**: WHEN a client calls `GET /api/v1/vehicles/stats/co2-total`,
  THE SYSTEM SHALL return the per-km CO₂ proxy summed over active vehicles.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD",
      "total_co2_g_per_km": int, "total_co2_tonnes_per_km": float,
      "active_vehicle_count": int, "covered_vehicle_count": int }`.
    - `total_co2_g_per_km = SUM(COALESCE(co2_kiekis_wltp, co2_kiekis))`
      restricted to rows with `dae_statusas` code `T` (active) AND a
      non-null per-row CO₂. `total_co2_tonnes_per_km =
      total_co2_g_per_km / 1_000_000` (g → tonnes), rounded to 2 dp.
    - `active_vehicle_count` is the count of all active rows;
      `covered_vehicle_count` is the count of active rows with non-null
      per-row CO₂ (denominator clarity for the "% of active fleet
      covered" subtext on the card).
    - Integration test asserts both the integer sum and the tonnes
      conversion within ±0.01.

- **REQ-7**: WHEN any of the **6** stats endpoints owned by this spec is
  called against an empty DB (no snapshots ingested) without an explicit
  `snapshot_date`, THE SYSTEM SHALL return
  `404 {"detail": "no snapshots ingested yet"}`.
  - **Acceptance**:
    - Behaviour matches `fleet-overview-dashboard` REQ-7 — the client
      treats `404` from `/snapshots/latest` as the empty-state signal and
      DOES NOT fan out the stats fetches (including the sibling-owned
      `/by-emission-standard`).
    - Integration test exercises this for each of the 6 endpoints owned
      by this spec.

### Frontend — Fuel & Emissions route

- **REQ-8**: WHEN an authenticated user navigates to `/fuel-emissions`,
  THE SYSTEM SHALL render the Fuel & Emissions dashboard at the new route
  file `frontend/src/routes/_layout/fuel-emissions.tsx`.
  - **Acceptance**:
    - A new sidebar entry **"Fuel & Emissions"** linking to
      `/fuel-emissions` is inserted directly below the existing
      "Fleet Overview" entry.
    - `npm run lint`, `npm run typecheck` (via `tsc -b`), `knip`, and
      `vitest` all pass.

- **REQ-9**: WHEN the Fuel & Emissions page mounts, THE SYSTEM SHALL
  fetch `/snapshots/latest` first; on 404 it renders the byte-exact
  empty-state copy and DOES NOT fan out the stats fetches.
  - **Acceptance**:
    - Empty-state DOM contains the byte-exact string
      `No vehicle data has been imported yet. Contact your administrator.`
      (reused from `fleet-overview-dashboard`).
    - No request to `/api/v1/vehicles/stats/*` is observed when
      `/snapshots/latest` returns 404 (assert via mocked `fetch` / msw).
      This includes the sibling-owned `/by-emission-standard` endpoint.

- **REQ-10**: WHEN `/snapshots/latest` returns 200, THE SYSTEM SHALL
  fan out 7 react-query queries (6 owned by this spec + 1 reused from
  `fleet-overview-emissions-widgets`) in parallel and render the dashboard
  layout.
  - **Acceptance**:
    - Header strip text: `Fuel & emissions — data as of <YYYY-MM-DD>`
      where the date comes from `/snapshots/latest`. Asserted byte-exact.
    - The headline **"Total fleet CO₂ proxy"** indicator card displays
      `total_co2_tonnes_per_km` formatted as `{value} t/km` with two
      decimal places, plus the byte-exact disclaimer (see Frozen UI
      strings) and a `covered_vehicle_count / active_vehicle_count`
      coverage subtext.
    - Six Recharts charts render in a responsive grid in this order:
      1. Fuel-type distribution — `<BarChart>`, all fuel codes (REQ-1).
      2. EV / hybrid adoption by year — `<LineChart>` with TWO `<Line>`
         series (BEV, Hybrid) (REQ-2).
      3. **Emission standard distribution — `<BarChart>` in the fixed
         8-bucket sibling-owned Euro order. Data sourced via the shared
         `useByEmissionStandardQuery` hook (or
         `dashboardStatsByEmissionStandardQueryOptions`) imported from
         `frontend/src/lib/dashboard.ts`; this dashboard does NOT
         duplicate the fetcher.** (See REQ-11.)
      4. CO₂ distribution histogram — `<BarChart>` with 22 fixed bins
         (20 standard 20-g/km bins `0–19`..`380–399`, the `400+`
         overflow bucket, and `Unknown`) (REQ-3).
      5. Avg CO₂ by county — horizontal `<BarChart>`
         (`layout="vertical"`), 10 counties (REQ-4).
      6. Euro × fuel — stacked `<BarChart>` (REQ-5). The Euro stack
         labels MUST match the canonical 8-bucket scheme byte-exact:
         `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`, `Euro 6`,
         `Other`, `Unknown`.
    - Each chart is a separate component under
      `frontend/src/components/FuelEmissions/` and has a unit test
      asserting the correct Recharts primitive and the expected data
      wired in.

- **REQ-11**: WHEN widget #3 (Emission standard distribution) mounts on
  `/fuel-emissions`, THE SYSTEM SHALL consume the sibling-owned
  `/api/v1/vehicles/stats/by-emission-standard` endpoint via the shared
  react-query hook from `frontend/src/lib/dashboard.ts` and SHALL NOT
  duplicate the fetcher.
  - **Acceptance**:
    - The chart component imports
      `dashboardStatsByEmissionStandardQueryOptions` (or the
      `useByEmissionStandardQuery` wrapper) from the existing
      `frontend/src/lib/dashboard.ts` module shipped by
      `fleet-overview-emissions-widgets`. No new query-options factory
      and no new fetcher are introduced under
      `frontend/src/components/FuelEmissions/` for this widget.
    - The query reuses `dashboardStatsQueryKeyPrefix`, so a Retry click
      on this dashboard re-fires this query along with the other 6 via
      prefix-match.
    - The chart renders the 8 byte-exact bucket labels in the fixed
      sibling order: `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`,
      `Euro 6`, `Other`, `Unknown`. Vitest test asserts the labels and
      that the underlying fetch URL is `/api/v1/vehicles/stats/by-emission-standard`.
    - A code-level lint/knip check (or an explicit grep-test in the
      Vitest suite) asserts that no second definition of this fetcher
      exists under `frontend/src/components/FuelEmissions/` or any
      other `FuelEmissions`-scoped file.

- **REQ-12**: WHEN any of the 7 stats fetches is pending, THE SYSTEM
  SHALL render a single Chakra `<Spinner>` with the byte-exact
  `aria-label="Loading dashboard data"` in place of the chart grid.
  - **Acceptance**:
    - Reuses the byte-exact aria-label from `fleet-overview-dashboard`.
    - Header strip still renders (gated only on `/snapshots/latest`).

- **REQ-13**: WHEN any of the 7 stats fetches fails, THE SYSTEM SHALL
  render a Chakra `<Alert>` with the byte-exact text
  `Failed to load dashboard data.` and a Retry button that re-fires all
  queries.
  - **Acceptance**:
    - Reuses the byte-exact alert string from `fleet-overview-dashboard`.
    - Retry click invalidates the `dashboardStatsQueryKeyPrefix` query
      key tree, causing all 7 stats queries (including the sibling-owned
      one) to refetch. Retry button reuses the `<DataTable>` retry-button
      styling for consistency.

### Tests

- **REQ-14**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  fuel-and-emissions stats-endpoint test matrix.
  - **Acceptance**:
    - 6 integration tests (one per endpoint owned by this spec) ingest a
      hand-crafted ~12-row fixture spanning all dimensions (≥3 fuels
      including BEV + Hybrid, ≥3 Euro classes, CO₂ values across ≥3
      histogram bins + at least one `Unknown`, ≥2 counties, ≥1 active
      + ≥1 deregistered, ≥3 distinct registration years inside the
      15-year window) and assert the aggregate matches.
    - 6 empty-DB tests (one per endpoint owned by this spec) assert
      `404 {"detail": "no snapshots ingested yet"}`.
    - The fixture lives at
      `backend/tests/vehicles/fixtures/sample-fuel-emissions.csv` (≤12
      rows) and is loaded via the existing testcontainer fixture pattern
      (`Base.metadata.create_all`, NOT alembic).
    - Tests for `/api/v1/vehicles/stats/by-emission-standard` are NOT in
      this matrix — they belong to `fleet-overview-emissions-widgets`'s
      backend test suite.

- **REQ-15**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the
  Fuel & Emissions test matrix.
  - **Acceptance**:
    - One unit test per chart component asserts it renders the expected
      Recharts primitive with the expected data shape. The widget #3
      test additionally asserts the import path of the query hook
      points at `frontend/src/lib/dashboard.ts` (not a local fetcher).
    - Integration test
      `frontend/src/routes/_layout/-fuel-emissions-flow.test.tsx` (the
      `-` prefix is mandatory in `routes/_layout/` so TanStack Router
      does NOT treat it as a route) mocks all 7 stats fetches +
      `/snapshots/latest`, mounts the dashboard, and asserts header
      + total-CO₂ card + each chart renders. The mock for
      `/api/v1/vehicles/stats/by-emission-standard` returns the
      8-bucket sibling-owned payload byte-exact.
    - Empty-state, loading-state, and error-state tests mirror the
      `fleet-overview-dashboard` REQ-14 byte-exact assertions.

### Browser-probe (qa-engineer, ADR-0020)

- **REQ-16**: ~~Replaced~~ — see numbering note. (Browser-probe REQ kept
  at the bottom for stability; see immediately below.)

- **Browser-probe REQ**: WHEN the qa-engineer runs the ADR-0020
  browser-probe for this spec, THE SYSTEM SHALL be exercised in TWO
  passes (populated + empty) and findings appended to `notes.md`.
  - **Acceptance**:
    - Pass 1 (populated): the probe first ingests a tiny fixture via
      `cd backend && uv run python -m app.modules.vehicles.cli ingest
      --csv tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`,
      then `make backend-dev` + `make frontend-dev`, signs in with the
      seeded admin, navigates to `/fuel-emissions`, captures console +
      network + DOM snapshot, and asserts: header strip text matches
      the byte-exact pattern, the "Total fleet CO₂ proxy" card and all
      6 Recharts SVGs are present in the DOM, no console errors, all 7
      `/api/v1/vehicles/stats/*` requests returned 200 (the 6 owned by
      this spec + the 1 sibling-owned `/by-emission-standard`).
    - Pass 2 (empty): truncate `vehicle_snapshots` + `import_log` (or
      use a fresh testcontainer DB), navigate to `/fuel-emissions`,
      assert the byte-exact empty-state copy is visible and that NO
      `/stats/*` requests were issued (including the sibling-owned one).
    - Findings (screenshots + network log + console log) appended to
      `docs/specs/dashboard-fuel-emissions/notes.md`.

> **Note on REQ count and numbering**: this refinement removes the
> previous REQ-3 (`/by-emission-standard`) entirely. The total REQ count
> drops from 16 to 15. To preserve a stable, contiguous numbering for the
> planner / implementer, REQ-4..REQ-16 in the prior version are renumbered
> here as REQ-3..REQ-15. The Browser-probe REQ is kept above as the final
> requirement (no number — it is the only browser-probe item in this spec
> and the planner can label it `BP-1` or similar at task-decomposition
> time).

## Frozen UI strings (assert byte-exact in tests)

- Page header: `Fuel & emissions — data as of {YYYY-MM-DD}`
- Sidebar entry: `Fuel & Emissions`
- Total CO₂ proxy card title: `Total fleet CO₂ proxy`
- Total CO₂ proxy card value format: `{value} t/km` (two decimal places)
- Total CO₂ proxy card disclaimer (byte-exact, single line):
  `Per-km proxy only — sum of catalogue CO₂ across active vehicles. Not actual emitted CO₂; we do not have annual mileage data.`
- Total CO₂ proxy card coverage subtext format:
  `Based on {covered_vehicle_count} of {active_vehicle_count} active vehicles with catalogue CO₂.`
- Chart titles (byte-exact):
  - `Fuel type distribution`
  - `EV and hybrid adoption by year`
  - `Emission standard distribution`
  - `CO₂ distribution`
  - `Average CO₂ by county`
  - `Euro standard by fuel type`
- **Euro bucket labels (canonical sibling-owned 8-bucket scheme; used by
  widget #3 via the shared hook AND by widget #6's stack labels)**,
  byte-exact: `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`, `Euro 6`,
  `Other`, `Unknown` (regular ASCII space; NOT `EURO1..EURO6`).
- Empty state (reused from `fleet-overview-dashboard`):
  `No vehicle data has been imported yet. Contact your administrator.`
- Loading aria-label (reused): `Loading dashboard data`
- Error alert (reused): `Failed to load dashboard data.`

## Non-goals

- **Per-vehicle annual emitted CO₂** — we do not have annual mileage data
  and therefore cannot compute actual emitted CO₂. The card on this
  dashboard is explicitly a *per-km* proxy and carries the disclaimer
  above. A future spec can pick this up if/when an annual-mileage data
  source is integrated (currently unscheduled).
- **Trend across snapshots** (year-over-year emissions deltas, EV
  adoption deltas) — deferred to `delta-tracker`, same rationale as
  `fleet-overview-dashboard` (multi-snapshot data not yet accumulated).
- **AI insights / natural-language summaries** of fuel and emissions
  trends — deferred to `AI-2` (Market Insights). This dashboard is
  pure visualisation.
- **Filters** (by fuel, by Euro class, by region, by year range) —
  belong to QB-1 / DB-2.
- **Choropleth maps** of avg-CO₂-by-county — separate spec; needs
  Leaflet + LT geo boundaries.
- **CSV / PDF export** of any widget — separate spec.
- **i18n / Lithuanian translations** — locked to EN-only for v1.
- **Redis caching for the stats endpoints** — deferred (same
  justification as `fleet-overview-dashboard`: Postgres `GROUP BY` over
  2.4M rows with existing indexes is fast enough; revisit only on
  measured latency).
- **Materialized views for stats** — same rationale as caching.
- **Drill-down into individual vehicles** from any chart — DB-2 / QB-1.
- **Redefining the `/api/v1/vehicles/stats/by-emission-standard` endpoint
  or the `derive_powertrain` helper** — both are owned by
  `fleet-overview-emissions-widgets`. This spec consumes them.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001,
  ADR-0005). Module shape per ADR-0003 — code lands in
  `backend/app/modules/vehicles/{routes,schemas,services}.py`.
- **Auth**: every stats endpoint requires `current_active_user`
  (ADR-0007, ADR-0014).
- **Frontend stack**: React 18 + Vite + TS + TanStack Router + Chakra UI
  v3 + react-query + Recharts (existing dep — DO NOT add a new charting
  library).
- **Performance**: each of the **6** stats endpoints owned by this spec
  MUST execute as a single SQL query against `vehicle_snapshots` using
  existing indexes from `data-ingestion-tp` REQ-2. Target wall-time at
  2.4M rows: <1s p95 on local Postgres. No materialized views, no Redis
  caching in v1.
- **Snapshot-default**: every endpoint reuses
  `services.resolve_snapshot_date` per `data-ingestion-tp` REQ-11.
- **Empty-DB**: dashboard MUST render against an empty DB.
- **Gate**: `make check` (backend + frontend) MUST be green before any
  task flips to ✅. Browser-probe is run by qa-engineer per ADR-0020 and
  is NOT a `/loop` gate (per ADR-0002).
- **No new dependencies**: no `package.json` / `pyproject.toml`
  additions.
- **Inter-spec dependency (load-bearing)**: `fleet-overview-emissions-widgets`
  MUST have shipped before this spec is implemented. Specifically:
  (a) backend `derive_powertrain(row)` helper in
  `backend/app/modules/vehicles/services.py` MUST exist and be imported
  verbatim — this spec defines no powertrain helper of its own;
  (b) the `/api/v1/vehicles/stats/by-emission-standard` endpoint and its
  8-bucket scheme MUST be live;
  (c) the frontend
  `dashboardStatsByEmissionStandardQueryOptions` factory (or
  `useByEmissionStandardQuery` hook) in `frontend/src/lib/dashboard.ts`
  MUST be importable.
  No stub fallback is permitted.

## Open questions

None. All decisions resolved 2026-04-27 (incl. the consolidation that
removed the duplicate `/by-emission-standard` endpoint and pinned the
8-bucket Euro scheme to the sibling-owned scheme).

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DB-4 — Fuel & Emissions backlog entry (P0)
- `docs/findings.md` — frozen 69-column TP schema; specifically
  `DEGALAI`, `ELEKTRINE_TP`, `HIBRIDINES_TP_KATEGORIJA`, `TERSALU_LYGIS`,
  `CO2_KIEKIS`, `CO2_KIEKIS_WLTP`, `PIRM_REG_DATA_LT`, `APSKRITIS`,
  `DAE_STATUSAS`
- `docs/specs/fleet-overview-dashboard/spec.md` — sibling P0 dashboard;
  template for header strip, empty-state, loading/error contracts,
  snapshot-default behaviour, two-pass browser-probe
- **`docs/specs/fleet-overview-emissions-widgets/spec.md` —
  load-bearing dependency. Authoritative source for both
  (a) the `/api/v1/vehicles/stats/by-emission-standard` endpoint
  consumed by widget #3, and (b) the `derive_powertrain(row)` helper
  imported by this spec's services. This spec MUST NOT redefine
  either.**
- `docs/specs/data-ingestion-tp/spec.md` — REQ-2 (indexes), REQ-11
  (snapshot-default), REQ-13 (identity columns)
- `docs/specs/table-foundation/spec.md` — `<DataTable>` retry-button
  styling reused for the error-state Retry button
- `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005`
  (uv), `0006` (gate aggregation), `0007` (auth), `0014` (Argon2),
  `0020` (browser-probe)

## Change log

- 2026-04-27 — initial draft (16 REQs, 0 open questions). 7 backend
  stats endpoints + Fuel & Emissions React route at `/fuel-emissions`
  with new sidebar entry, 1 indicator card + 6 Recharts charts, frozen
  UI strings (incl. per-km CO₂ proxy disclaimer), empty-DB graceful
  rendering, two-pass qa-engineer browser-probe. CO₂ fallback rule and
  powertrain derivation explicitly encoded to remove ambiguity vs the
  parallel `fleet-overview-emissions-widgets` spec; that sibling spec
  remains the authoritative source for the powertrain rule and is
  noted as a soft dependency in References + Constraints.
- 2026-04-27 — consolidation refinement. Removed the duplicate
  `/api/v1/vehicles/stats/by-emission-standard` endpoint REQ
  (previously REQ-3) — the endpoint is now exclusively owned by
  `fleet-overview-emissions-widgets` and consumed by widget #3 of this
  dashboard via the shared `frontend/src/lib/dashboard.ts` query hook.
  REQ count drops from 16 to 15; backend endpoints owned by this spec
  drop from 7 to 6. Strengthened the powertrain reuse: `derive_powertrain`
  is imported verbatim from the sibling spec, no local helper. Pinned
  widget #6 (Euro × Fuel) row labels to the sibling's canonical
  8-bucket scheme byte-exact: `Euro 1, Euro 2, Euro 3, Euro 4, Euro 5,
  Euro 6, Other, Unknown` (replacing the previous `EURO1..EURO6 /
  Other / Unknown` mix). Added an empty-row guarantee for widget #6:
  every fuel code emits all 8 Euro entries, including zero-count
  combinations. Added explicit "Inter-spec dependency" subsection
  pinning the implementation order — `fleet-overview-emissions-widgets`
  ships first, no stub fallback. Background, Summary, Constraints, and
  Non-goals updated to reflect 6 endpoints. References upgraded
  `fleet-overview-emissions-widgets` from "soft" to "load-bearing".
  Open questions remain empty.

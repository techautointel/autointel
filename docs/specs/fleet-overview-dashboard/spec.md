# Spec: Fleet Overview Dashboard

> **Slug:** `fleet-overview-dashboard`  **Priority:** P0  **Source:** `docs/features.md` § DB-1

## Background

The first user-facing surface in the platform: a single-page **Fleet Overview**
dashboard answering Level-1 product questions ("how big is my market?") for the
Lithuanian vehicle fleet. This is the **first consumer of the
`data-ingestion-tp` schema** (just shipped) and reuses the existing
`<DataTable>` retry-button styling for consistency. It satisfies contractual
milestone **M3 (Fleet Dashboard live, due 2025-03-31)** per `project.md` §9.

> **YoY-indicator deferral note:** M3's YoY-change indicators are deferred to
> `delta-tracker` (separate spec) — they require multi-snapshot data the
> platform doesn't yet have (only Jan + Mar 2026 snapshots so far, not far
> enough apart to compute year-over-year). The contractual obligation is
> preserved; only the timing shifts. A follow-up spec will pick these up once
> ≥4 snapshots have accumulated.

### Data this dashboard reads

The dashboard reads the just-shipped `vehicle_snapshots` schema (77 cols, 13
lookup tables, indexes from `data-ingestion-tp` REQ-2, currently EMPTY DB at
revision `a278cfc66b69`). It uses the materialized `vehicle_age_years` derived
column (computed at ingest from `GAMYBOS_METAI` per `data-ingestion-tp` REQ-1)
and the snapshot-default contract from `data-ingestion-tp` REQ-11.

### Pre-resolved business decisions (do NOT re-litigate)

1. **UI primary language: EN only** for v1. No i18n scaffolding. Hardcoded
   English strings throughout. Lithuanian secondary is post-MVP.
2. **Default geo granularity:** **County** (`APSKRITIS`, 10 buckets) is the
   default for charts on this dashboard (60 municipalities would be
   unreadable). Municipality-level drill-down is deferred to DB-3.
3. **`Nuasmeninta` records:** pass-through. Aggregate counts include them; no
   special UI handling. The `Nuasmeninta` make bar (~107k rows / 4.5%) WILL
   appear in any make-distribution chart added later — that's intended.
4. **Vehicle age semantics:** use the materialized `vehicle_age_years` column
   (computed from `GAMYBOS_METAI` per `data-ingestion-tp` REQ-1 decision 1).
   NOT `years_on_lt_roads` (separate dimension).
5. **Snapshot-default:** dashboard ALWAYS shows the latest snapshot. No
   multi-snapshot toggle in v1. Multi-snapshot trend lines are deferred to
   `delta-tracker`.
6. **Empty-DB handling:** when `/snapshots/latest` returns 404, render a
   friendly empty state. The dashboard MUST render against an empty DB.
7. **No filters in v1:** this is the OVERVIEW. Filtering belongs to DB-2 / QB-1.
8. **Sidebar label:** the existing "Home" sidebar entry is renamed to
   **Fleet Overview**. The link target stays at `/` (the dashboard replaces
   the placeholder there); only the label changes.
9. **No Redis caching in v1:** Postgres handles `GROUP BY` over 2.4M rows in
   <1s with the existing indexes from `data-ingestion-tp` REQ-2. We have NOT
   measured p95 latency that justifies a cache layer. A future spec can add
   Redis caching IF measurements show real latency; v1 is database-direct.

### Pre-resolved technical scaffolding (already shipped)

- Backend: FastAPI + SQLAlchemy 2.x async + Postgres 16; `app/core/pagination.py`
  for any paged sub-resource.
- Frontend: React 18 + Vite + TS + TanStack Router + Chakra UI v3 + react-query;
  `<DataTable>` primitive at `frontend/src/components/DataTable/`; `lib/auth.ts`,
  `lib/settings.ts` patterns; `useDebouncedValue` hook.
- Read API foundations from `data-ingestion-tp`:
  `GET /api/v1/vehicles/snapshots`, `/snapshots/latest`, `/lookups/{table}`.
- Charting: **Recharts** is already a dep (knip ignored it for that reason).
  No new charting library in v1. Choropleth maps (Leaflet) are a separate
  later spec.

### Frozen UI strings (assert byte-exact in tests)

- Empty state: `No vehicle data has been imported yet. Contact your administrator.`
- Loading aria-label: `Loading dashboard data`
- Error: `Failed to load dashboard data.`
- Header pattern: `Lithuanian vehicle fleet — data as of {snapshot_date}`
  where `{snapshot_date}` is ISO `YYYY-MM-DD`.

### Browser-probe caveat

The DB is currently empty (T12 benchmark rolled back). Per ADR-0020 the
qa-engineer browser-probe MUST first ingest a tiny fixture via the CLI
(`python -m app.modules.vehicles.cli ingest --csv tests/fixtures/sample-50.csv
--snapshot-date 2026-01-01`) so the probe captures a populated dashboard
screenshot, then runs a second probe pass against the empty state to verify
the friendly empty-state copy.

## Summary

Add 6 aggregate-statistic endpoints to `backend/app/modules/vehicles/` and a
new Fleet Overview React route at `/` that replaces the placeholder
`routes/_layout/index.tsx`. The dashboard renders a header strip with the
latest-snapshot date, a totals card (active / deregistered / total), and five
small Recharts charts (by category, fuel, owner type, county, age bucket). It
gracefully renders against an empty DB by showing a friendly empty state.

## Requirements (EARS-lite)

### Backend — aggregate stats endpoints

All endpoints below:

- live under `backend/app/modules/vehicles/routes.py` and follow the existing
  module shape (ADR-0003);
- require `current_active_user` auth (per ADR-0007);
- accept an optional `snapshot_date=YYYY-MM-DD` query param and default to the
  latest successfully-ingested snapshot via the shared
  `services.resolve_snapshot_date` helper (`data-ingestion-tp` REQ-11);
- return `404 {"detail": "no snapshots ingested yet"}` when no snapshot exists
  AND no explicit `snapshot_date` was provided (matches `/snapshots/latest`);
- compute the aggregate via a single SQL `GROUP BY` query against
  `vehicle_snapshots` (no materialized views in v1; revisit only if
  measurements justify caching);
- include `snapshot_date` in the response body so the client can render the
  "data as of YYYY-MM-DD" header.

- **REQ-1**: WHEN a client calls `GET /api/v1/vehicles/stats/total`, THE SYSTEM
  SHALL return active / deregistered / total counts for the resolved snapshot.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "total_active": int,
      "total_deregistered": int, "total": int }`.
    - `total_active` counts rows with `dae_statusas` code `T`;
      `total_deregistered` counts rows with code `N`; `total` is the sum.
    - Integration test against a hand-crafted ~10-row fixture asserts the
      three integers match the fixture's split.

- **REQ-2**: WHEN a client calls `GET /api/v1/vehicles/stats/by-category`,
  THE SYSTEM SHALL return per-`KATEGORIJA_KLASE` counts sorted desc.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"kategorija_klase_code": str, "kategorija_klase_description_en":
      str | null, "count": int}, ...] }`, sorted by `count` desc.
    - Buckets join through the `kategorija_klase` lookup table; rows with
      NULL `kategorija_klase_id` collapse into a single
      `{"kategorija_klase_code": "Unknown", ...}` entry only if such rows
      exist.
    - Integration test against the fixture asserts every present
      category code appears exactly once and the counts sum to fixture size.

- **REQ-3**: WHEN a client calls `GET /api/v1/vehicles/stats/by-fuel`,
  THE SYSTEM SHALL return per-`DEGALAI` counts sorted desc.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"degalai_code": str, "degalai_description_en": str | null,
      "count": int}, ...] }`, sorted by `count` desc.
    - Same `Unknown`-bucket rule as REQ-2.
    - Integration test asserts known codes (e.g. `Dyzelinas`, `Benzinas`)
      appear with the fixture's counts.

- **REQ-4**: WHEN a client calls `GET /api/v1/vehicles/stats/by-owner-type`,
  THE SYSTEM SHALL return per-`VALD_TIPAS` counts.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"vald_tipas_code": str, "count": int}, ...] }`.
    - Returns at most 2 items in normal data (`Fizinis`, `Juridinis`) plus
      an `Unknown` bucket only when present.
    - Integration test asserts the Fizinis vs Juridinis split.

- **REQ-5**: WHEN a client calls `GET /api/v1/vehicles/stats/by-county`,
  THE SYSTEM SHALL return per-`APSKRITIS` counts for the 10 LT counties.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"apskritis_code": str, "apskritis_description_en": str | null,
      "count": int}, ...] }`, sorted by `count` desc.
    - All distinct `apskritis_code` values present in the snapshot are
      returned (≤10 LT counties + an `Unknown` bucket only when rows have
      NULL `apskritis_id`).
    - Integration test asserts every county code in the fixture appears.

- **REQ-6**: WHEN a client calls `GET /api/v1/vehicles/stats/by-age`, THE
  SYSTEM SHALL return age-bucket counts computed from `vehicle_age_years`.
  - **Acceptance**:
    - Response shape: `{ "snapshot_date": "YYYY-MM-DD", "items":
      [{"age_bucket": str, "count": int}, ...] }`, returned in the FIXED
      order `["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]`.
    - Bucket boundaries (inclusive): `<3 yrs` = `vehicle_age_years < 3`;
      `3-5` = `3..5`; `6-10` = `6..10`; `11-15` = `11..15`;
      `16-20` = `16..20`; `>20` = `vehicle_age_years > 20`;
      `unknown` = `vehicle_age_years IS NULL`.
    - Buckets with `count == 0` are STILL included in the response so the
      client can render a stable 7-bar chart.
    - Integration test against a fixture spanning all 7 buckets asserts each
      `count` matches and the order is preserved.

- **REQ-7**: WHEN any of the 6 stats endpoints is called against an empty DB
  (no snapshots ingested) without an explicit `snapshot_date`, THE SYSTEM
  SHALL return `404 {"detail": "no snapshots ingested yet"}`.
  - **Acceptance**:
    - Behaviour matches `GET /api/v1/vehicles/snapshots/latest` per
      `data-ingestion-tp` REQ-11 — the client treats 404 from `/snapshots/latest`
      as the empty-state signal and DOES NOT fan out the 6 stats fetches.
    - Integration test exercises this for each of the 6 endpoints.

### Frontend — Fleet Overview route

- **REQ-8**: WHEN an authenticated user navigates to `/`, THE SYSTEM SHALL
  render the Fleet Overview dashboard, replacing the existing placeholder at
  `frontend/src/routes/_layout/index.tsx`.
  - **Acceptance**:
    - The placeholder content currently in `routes/_layout/index.tsx` is
      removed; the route file now renders the new dashboard.
    - Sidebar entry pointing to `/` is renamed to **Fleet Overview** (the
      previous "Home" label is replaced; the link target `/` is unchanged).
    - `npm run lint`, `npm run typecheck` (via `tsc -b`), `knip`, and
      `vitest` all pass.

- **REQ-9**: WHEN the Fleet Overview mounts, THE SYSTEM SHALL fetch
  `/snapshots/latest` first; on 404 it renders the empty state and DOES NOT
  fan out the 6 stats fetches.
  - **Acceptance**:
    - Empty-state DOM contains the byte-exact string
      `No vehicle data has been imported yet. Contact your administrator.`
    - No network request to `/api/v1/vehicles/stats/*` is observed when
      `/snapshots/latest` returns 404 (assert via mocked `fetch` / msw).
    - Vitest test mocks `/snapshots/latest` to 404 and asserts both
      conditions byte-exactly.

- **REQ-10**: WHEN `/snapshots/latest` returns 200, THE SYSTEM SHALL fan out
  6 react-query queries (one per stats endpoint) in parallel and render the
  dashboard layout.
  - **Acceptance**:
    - Header strip text: `Lithuanian vehicle fleet — data as of <YYYY-MM-DD>`
      where the date comes from `/snapshots/latest`. Asserted byte-exact in
      a vitest test.
    - Totals card displays `total_active` as the prominent number with
      `total_deregistered` and `total` as smaller / muted secondary lines.
    - Five Recharts charts render in a responsive grid:
      `by-category` (bar, top 10), `by-fuel` (bar, all),
      `by-owner-type` (pie, 2 slices), `by-county` (bar, all 10 counties),
      `by-age` (bar, 7 fixed buckets in REQ-6 order).
    - Each chart is a separate component under
      `frontend/src/components/FleetOverview/` and has a unit test asserting
      it renders the correct Recharts primitive (`<BarChart>` / `<PieChart>`)
      with the expected data wired in.

- **REQ-11**: WHEN any of the 6 stats fetches is pending, THE SYSTEM SHALL
  render a single Chakra `<Spinner>` with `aria-label="Loading dashboard data"`
  in place of the chart grid.
  - **Acceptance**:
    - The byte-exact aria-label `Loading dashboard data` appears on the spinner.
    - The header strip ("Lithuanian vehicle fleet — data as of …") still
      renders (it's gated only on `/snapshots/latest`, not the 6 stats).
    - Vitest test mounts the dashboard with mocked-pending stats fetches and
      asserts the spinner + aria-label.

- **REQ-12**: WHEN any of the 6 stats fetches fails, THE SYSTEM SHALL render a
  Chakra `<Alert>` with the byte-exact text `Failed to load dashboard data.`
  and a Retry button that re-fires all queries.
  - **Acceptance**:
    - Alert DOM contains the byte-exact string `Failed to load dashboard data.`
    - Retry button click invokes
      `queryClient.invalidateQueries({ queryKey: ['vehicles', 'stats'] })`
      (or equivalent), causing all 6 stats queries to refetch. The retry
      button reuses the styling of the `<DataTable>` retry button for
      consistency.
    - Vitest test asserts both conditions.

### Tests

- **REQ-13**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the stats-
  endpoint test matrix.
  - **Acceptance**:
    - 6 integration tests (one per endpoint) ingest a hand-crafted ~10-row
      fixture spanning all dimensions (≥2 categories, ≥2 fuels, both owner
      types, ≥2 counties, ≥4 age buckets, ≥1 active + ≥1 deregistered) and
      assert the aggregate matches.
    - 6 empty-DB tests (one per endpoint) assert `404 {"detail": "no snapshots
      ingested yet"}`.
    - The fixture lives at `backend/tests/vehicles/fixtures/sample-stats.csv`
      (≤10 rows) and is loaded via the existing testcontainer fixture pattern
      (`Base.metadata.create_all`, NOT alembic).

- **REQ-14**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the
  Fleet Overview test matrix.
  - **Acceptance**:
    - One unit test per chart component asserts it renders the expected
      Recharts primitive with the expected data shape.
    - Integration test
      `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` (the `-`
      prefix is mandatory in `routes/_layout/` so TanStack Router does NOT
      treat it as a route) mocks all 6 stats fetches + `/snapshots/latest`,
      mounts the dashboard, and asserts header + total card + each chart
      renders.
    - Empty-state test mocks `/snapshots/latest` to 404 and asserts the
      byte-exact empty-state copy + that no `/stats/*` request was made.
    - Loading-state test asserts the byte-exact `Loading dashboard data`
      aria-label on the spinner.
    - Error-state test asserts the byte-exact `Failed to load dashboard data.`
      and that Retry re-invokes the fetches.

### Browser-probe (qa-engineer, ADR-0020)

- **REQ-15**: WHEN the qa-engineer runs the ADR-0020 browser-probe for this
  spec, THE SYSTEM SHALL be exercised in TWO passes (populated + empty) and
  findings appended to `notes.md`.
  - **Acceptance**:
    - Pass 1 (populated): the probe first runs
      `cd backend && uv run python -m app.modules.vehicles.cli ingest
      --csv tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`, then
      `make backend-dev` + `make frontend-dev`, signs in with the seeded
      admin, navigates to `/`, captures console + network + DOM snapshot,
      and asserts: header strip text matches the byte-exact pattern,
      Recharts SVGs are present in the DOM, no console errors, all 6
      `/api/v1/vehicles/stats/*` requests returned 200.
    - Pass 2 (empty): truncate `vehicle_snapshots` + `import_log` (or use a
      fresh testcontainer DB), navigate to `/`, assert the byte-exact
      empty-state copy is visible and that NO `/stats/*` requests were
      issued.
    - Findings (screenshots + network log + console log) appended to
      `docs/specs/fleet-overview-dashboard/notes.md`.

## Non-goals

- **Filters** (brand, model, year, region, fuel, owner type) — DB-2 + QB-1.
- **Multi-snapshot trend lines / YoY indicators** — `delta-tracker`.
  `project.md` §6 Feature 1 acceptance mentions YoY but those indicators
  require ≥2 well-spaced snapshots to compute (we currently have only Jan +
  Mar 2026). Confirmed deferred to `delta-tracker` once ≥4 snapshots have
  accumulated; the M3 contractual obligation is preserved, only the timing
  shifts. Will be flagged in the M3 demo notes.
- **Choropleth maps** of LT counties / municipalities — separate spec; needs
  Leaflet + LT geo boundaries (`project.md` §11).
- **CSV / PDF export** — separate spec.
- **Drill-down to per-county or per-municipality detail views** — DB-3.
- **Municipality-level (`SAVIVALDYBE`) defaults on this dashboard** — county is
  the default per business decision 2; municipality drill-down is deferred.
- **i18n / Lithuanian translations** — locked to EN-only for v1.
- **Redis caching for the 6 stats endpoints** — deferred. We have NOT seen p95
  latency that justifies caching; Postgres handles `GROUP BY` over 2.4M rows
  in <1s with the existing indexes from `data-ingestion-tp` REQ-2. A future
  spec can add a Redis cache layer IF measurements demonstrate real latency,
  but v1 is database-direct.
- **Materialized views for stats** — same rationale as caching; deferred.
- **Make / model distribution charts on this dashboard** — DB-2.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001, ADR-0005).
  Module shape per ADR-0003 — code lands in
  `backend/app/modules/vehicles/{routes,schemas,services}.py`.
- **Auth**: every stats endpoint requires `current_active_user` (ADR-0007,
  ADR-0014).
- **Frontend stack**: React 18 + Vite + TS + TanStack Router + Chakra UI v3 +
  react-query + Recharts (existing dep — DO NOT add a new charting library).
- **Performance**: each stats endpoint MUST execute as a single `GROUP BY`
  query against `vehicle_snapshots` using the existing indexes from
  `data-ingestion-tp` REQ-2. Target wall-time at 2.4M rows: <1s p95 on local
  Postgres. No materialized views, no Redis caching in v1.
- **Snapshot-default**: every endpoint reuses `services.resolve_snapshot_date`
  per `data-ingestion-tp` REQ-11. 404 propagates to the frontend as the
  empty-state signal.
- **Empty-DB**: dashboard MUST render against an empty DB (the current state
  of the deployed schema at revision `a278cfc66b69`).
- **Frozen UI strings** (assert byte-exact in tests):
  - `No vehicle data has been imported yet. Contact your administrator.`
  - `Loading dashboard data` (aria-label)
  - `Failed to load dashboard data.`
  - `Lithuanian vehicle fleet — data as of {YYYY-MM-DD}`
- **Gate**: `make check` (backend + frontend) MUST be green before any task
  flips to ✅. Browser-probe (REQ-15) is run by qa-engineer per ADR-0020 and
  is NOT a `/loop` gate (per ADR-0002).
- **No filters in v1**: keep the URL clean — `/` accepts NO query params.
- **No new dependencies**: no `package.json` / `pyproject.toml` additions
  (Recharts already shipped; Chakra `Spinner` / `Alert` already used elsewhere).

## Open questions

All resolved 2026-04-26.

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DB-1 — Fleet Overview backlog entry (P0)
- `docs/findings.md` — frozen 69-column TP schema (lookup-grade columns
  `KATEGORIJA_KLASE`, `DEGALAI`, `VALD_TIPAS`, `APSKRITIS`, `DAE_STATUSAS`)
- `docs/specs/data-ingestion-tp/spec.md` — REQ-1 (`vehicle_age_years`),
  REQ-2 (indexes), REQ-11 (snapshot-default + `/snapshots/latest`), REQ-13
  (identity columns)
- `docs/specs/table-foundation/spec.md` — `<DataTable>` retry-button styling
  reused for the error-state Retry button (REQ-12)
- `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005` (uv),
  `0006` (gate aggregation), `0007` (auth), `0014` (Argon2), `0020`
  (browser-probe)
- `project.md` §6 Feature 1 — Fleet Overview contract acceptance
- `project.md` §9 — milestone M3 (Fleet Dashboard live, 2025-03-31)
- `project.md` §11 — future Leaflet integration for choropleth maps

## Change log

- 2026-04-25 — initial draft (15 REQs, 3 open questions). 6 backend stats
  endpoints + Fleet Overview React route at `/` replacing the placeholder,
  with frozen UI strings, empty-DB graceful rendering, and a two-pass
  qa-engineer browser-probe. All major business / scaffolding decisions
  pre-resolved per the `/spec` brief.
- 2026-04-26 — refined: locked in defaults for all 3 open questions.
  (1) YoY-indicator deferral confirmed and called out explicitly in the
  Background section (deferred to `delta-tracker` once ≥4 snapshots exist;
  M3 obligation preserved). (2) Sidebar label confirmed as "Fleet Overview"
  (REQ-8 acceptance now states the link target `/` is unchanged; only the
  label changes). (3) Redis caching deferred with justification —
  database-direct in v1; Postgres `GROUP BY` over 2.4M rows is <1s with
  existing indexes; revisit only on measured latency. Open questions
  section is now empty. REQ count unchanged at 15.

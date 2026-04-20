# Spec: Fleet Overview — Trends Widgets

> **Slug:** `feature-fleet-overview-trends`  **Priority:** P0  **Source:** `docs/features.md` § DB-1 (Wave 2 follow-up)

## Background

Wave-2 follow-up to `fleet-overview-dashboard`. The Fleet Overview route at
`/` currently renders a header strip, a 3-card totals row, and seven small
Recharts charts. User feedback (2026-04-29) introduced two new top-of-page
widgets that surface *trend* and *KPI-breakdown* signals the existing
distribution charts don't expose:

1. **Monthly new-registrations line chart** (feedback item 1.2) — for each
   month over a trailing window, count rows whose
   `PIRM_REG_DATA_LT` (date of first registration in Lithuania, schema
   field 61 per `docs/findings.md`) falls inside that month. This answers
   "is the LT register growing or stalling?". Renders as a Recharts
   `<LineChart>` (single line, X = month, Y = count).
2. **Top brands KPI breakdown** (feedback item 1.3) — top-10 vehicle makes
   in the snapshot by row count, rendered as a horizontal bar chart with
   the count formatted via `Intl.NumberFormat("en-US")`. Answers
   "which 10 brands account for most of the LT fleet?".

Both widgets render in their own full-width row ABOVE the existing chart
grid (per ADR-0027 — single graph per row). The 3-card totals strip stays
the topmost block; the two new widgets sit between the totals strip and
the existing 7-chart grid.

This spec adds 1 new backend endpoint (`/stats/registrations-by-month`),
**reuses** the existing `/stats/top-brands` endpoint shipped by
`dashboard-brand-model` REQ-3 (with `limit=10`), and extends the Fleet
Overview route's fan-out by 2 queries (the dashboard now drives 7 stats
queries → 9 stats queries; counting the snapshot pointer the total is
10).

### Pre-resolved decisions (do NOT re-litigate)

1. **Trailing window length: 24 months.** Broader trend visibility than
   12 months without overwhelming the X-axis; `MMM YYYY` labels stay
   legible at this density.
2. **Top-brands limit on Fleet Overview: 10.** KPI density beats Brand &
   Model's 20-row detail view at the dashboard level.
3. **Reuse `/stats/top-brands` from `dashboard-brand-model` REQ-3** with
   `?limit=10`. No new endpoint. The existing endpoint already accepts
   the standard filter query string with no filters supplied; this spec
   adds an OPTIONAL `limit` query param that overrides the default
   top-20 cap. `limit` is bounded `1..20` (422 otherwise). The existing
   contract (Top-N + `Other` rollup) is preserved; with `limit=10` and
   typical LT data (≥140 distinct brands) the response will include a
   final `{"brand": "Other", ...}` row, which the Fleet Overview KPI
   widget renders as a greyer bar — same visual rule as Brand & Model.
4. **Layout: 2 full-width rows ABOVE the existing chart grid** (per
   ADR-0027). No insertion BETWEEN existing charts; the 7-chart grid is
   untouched.
5. **Frozen UI strings reuse Fleet Overview's vocabulary**: same loading
   aria-label (`Loading dashboard data`), same error copy
   (`Failed to load dashboard data.`), same empty-state copy
   (`No vehicle data has been imported yet. Contact your administrator.`).
   No new frozen strings introduced — the new widgets fold into the
   existing state machine.
6. **EN-only labels** (consistent with Fleet Overview decision 1).
7. **Snapshot-default + empty-DB-404 contract** identical to every other
   stats endpoint: `404 {"detail": "no snapshots ingested yet"}`
   byte-exact when no snapshot ingested AND no explicit `snapshot_date`
   supplied. Reuses `services.resolve_snapshot_date`
   (`data-ingestion-tp` REQ-11).
8. **No filters in v1** (Fleet Overview decision 7 stands; this is
   pre-`global-filters`). The widgets show the full snapshot.
9. **No drill-down from the line chart** — clicking a month does
   nothing. No date-range picker UI; the window is fixed at trailing 24
   months.
10. **Auth: every endpoint requires `current_active_user`** (ADR-0007).

### Pre-resolved technical scaffolding (already shipped)

* Backend: `vehicles` module at `backend/app/modules/vehicles/`
  (`routes.py`, `services.py`, `stats.py`, `schemas.py`); existing
  `services.resolve_snapshot_date`; existing
  `/stats/top-brands` endpoint (`dashboard-brand-model` REQ-3) with
  `Other` rollup, `applied_filters` envelope, and snapshot-default
  contract.
* Backend models: `vehicle_snapshots.pirm_reg_data_lt` is already an
  ingested `Date` column (no migration needed for REQ-1). Verified
  against `backend/app/modules/vehicles/models.py`.
* Frontend: existing route shell at
  `frontend/src/routes/_layout/index.tsx`; existing
  `frontend/src/lib/dashboard.ts` containing the
  `dashboardSnapshotPointerQueryOptions` + 7 stats `*QueryOptions()`
  factories; existing `<TopBrandsChart>` styling pattern at
  `frontend/src/components/BrandModel/TopBrandsChart.tsx` (Recharts
  horizontal bar, theme tokens, `Intl.NumberFormat("en-US")`).
* Recharts is already a dep — `<LineChart>`, `<XAxis>`, `<YAxis>`,
  `<CartesianGrid>`, `<Tooltip>`, `<Line>`, `<ResponsiveContainer>` are
  all already imported elsewhere.

## Summary

Add 1 new aggregate endpoint
(`GET /api/v1/vehicles/stats/registrations-by-month`), extend the
existing `/stats/top-brands` endpoint with an OPTIONAL `limit` query
param (1..20, default unchanged at 20 for backward compat), and add 2
new Recharts widgets to the Fleet Overview route at `/`. The two new
widgets fold into the existing state machine — any pending stats query
shows the single shared spinner, any error shows the shared retry alert.

## Requirements (EARS-lite)

### Backend

* **REQ-1**: WHEN a client calls
  `GET /api/v1/vehicles/stats/registrations-by-month`, THE SYSTEM SHALL
  return 24 contiguous monthly buckets ending at the resolved
  snapshot's month, each carrying a count of rows whose
  `PIRM_REG_DATA_LT` falls inside that month.
  * **Acceptance**:
    * Response shape:
      `{ "snapshot_date": "YYYY-MM-DD", "items": [{"month": "YYYY-MM", "count": int}, ...] }`.
    * `items` has EXACTLY 24 entries, ordered chronologically ASC. The
      24th (last) entry's `month` equals
      `<snapshot_date.year>-<snapshot_date.month>` (formatted `YYYY-MM`,
      zero-padded). The 1st entry is the month 23 calendar months
      earlier.
    * Months with zero registrations in the snapshot return
      `{"month": "YYYY-MM", "count": 0}` (zero-fill — no gaps).
    * Rows where `PIRM_REG_DATA_LT IS NULL` are EXCLUDED from all
      buckets; rows where `PIRM_REG_DATA_LT` falls outside the trailing
      24-month window are also excluded.
    * Reuses `services.resolve_snapshot_date` for snapshot defaulting
      and the standard 404 contract (REQ-3).
    * Integration test against a hand-crafted fixture with rows in
      ≥3 distinct months (including 1 with zero registrations within
      the window, and ≥1 row outside the window that must be excluded)
      asserts the 24-bucket layout, the chronological order, and the
      correct counts including zero-fill.

* **REQ-2**: WHEN a client calls
  `GET /api/v1/vehicles/stats/top-brands?limit=<N>`, THE SYSTEM SHALL
  accept the optional `limit` query param and return the top-N brands
  by count plus an `"Other"` bucket (when `>N` distinct brands match).
  * **Acceptance**:
    * `limit` is OPTIONAL; default behaviour is unchanged (top-20 +
      `Other`) — existing callers (`dashboard-brand-model`) see no
      change.
    * `limit` accepts integers in `[1, 20]`; values outside this range
      return 422 with a Pydantic-style detail body.
    * When `limit=10` is supplied, `items` has at most 11 entries: top
      10 by `count` desc (tiebreak: `brand` ASC, case-insensitive), plus
      a final `{"brand": "Other", "count": <sum of remainder>}` row
      when `>10` distinct brands match. The `Other` bucket is OMITTED
      when `≤limit` distinct brands match.
    * The existing `applied_filters` envelope key is preserved.
    * NULL / empty `MARKE` rows continue to be excluded (existing
      behaviour from `dashboard-brand-model` REQ-3).
    * Integration test asserts:
      (a) calling with no `limit` returns the existing top-20 contract
      byte-equivalent to today (regression);
      (b) calling with `limit=10` returns ≤11 entries with the `Other`
      bucket present when fixture has >10 brands;
      (c) calling with `limit=0` or `limit=21` returns 422.

* **REQ-3**: WHEN either endpoint (REQ-1's new
  `/stats/registrations-by-month` or REQ-2's extended
  `/stats/top-brands`) is called against an empty DB without an
  explicit `snapshot_date`, THE SYSTEM SHALL return
  `404 {"detail": "no snapshots ingested yet"}` byte-exact.
  * **Acceptance**:
    * Behaviour matches `/snapshots/latest` per `data-ingestion-tp`
      REQ-11 — the response body is BYTE-EXACT-EQUAL across all stats
      endpoints, so the frontend's existing 404-detection path
      (`DashboardEmptyError` in `lib/dashboard.ts`) works unchanged.
    * Integration test exercises this for each endpoint (1 test per
      endpoint).

### Frontend — Fleet Overview route extension

* **REQ-4**: WHEN an authenticated user navigates to `/` and
  `/snapshots/latest` returns 200, THE SYSTEM SHALL render
  `<MonthlyRegistrationsChart>` AND `<TopBrandsKPI>` between the
  3-card totals strip and the existing 7-chart grid, each in its own
  full-width row per ADR-0027.
  * **Acceptance**:
    * Two new components ship under
      `frontend/src/components/FleetOverview/`:
      * `MonthlyRegistrationsChart.tsx` — Recharts `<LineChart>`
        wrapped in `<ResponsiveContainer>`, X-axis = `month`
        formatted as `MMM YYYY` (e.g. `Apr 2024`; locale `en-US`),
        Y-axis = `count`, single line stroked with the theme token
        `system.token.var("colors.ui.primary")`. Wrapped in
        `Card.Root` with `cursor="default"` (chart is non-clickable
        per CLAUDE.md UI rules). Tooltip shows
        `<month> · <count> new registrations` with `count` formatted
        via `Intl.NumberFormat("en-US")` and tabular-nums applied on
        the value text.
      * `TopBrandsKPI.tsx` — Recharts horizontal bar chart (top 10 +
        optional `Other` row), styled to match the
        `BrandModel/TopBrandsChart.tsx` pattern (theme tokens, no hex
        literals, `Intl.NumberFormat("en-US")` for counts,
        tabular-nums on count labels). The `Other` bar (when present)
        is filled with a greyer shade — same visual rule as Brand &
        Model. Wrapped in `Card.Root` with `cursor="default"`.
    * Layout in `routes/_layout/index.tsx` (success branch only):
      1. 3-card totals `<SimpleGrid>` (existing — unchanged).
      2. `<MonthlyRegistrationsChart>` — full-width, on its own row.
      3. `<TopBrandsKPI>` — full-width, on its own row.
      4. Existing 7-chart `<VStack data-testid="charts-grid">` — unchanged.
    * Both new widgets use ONLY Chakra components and theme tokens; no
      raw HTML elements where a Chakra equivalent exists; no hardcoded
      hex colors; no inline pixel values bypassing the theme (per
      CLAUDE.md UI rules).
    * Vitest unit tests for each new component assert the expected
      Recharts primitive (`<LineChart>` for monthly,
      horizontal `<BarChart>` for top-brands) renders with mocked data
      and that count labels are formatted via `Intl.NumberFormat`.

* **REQ-5**: WHEN the Fleet Overview route mounts, THE SYSTEM SHALL fan
  out the existing 7 stats queries PLUS the 2 new queries (monthly
  registrations + top-brands KPI) in parallel, gated by the snapshot
  pointer per the existing pattern.
  * **Acceptance**:
    * `frontend/src/lib/dashboard.ts` gains TWO new `*QueryOptions()`
      factories matching the existing pattern:
      `dashboardStatsRegistrationsByMonthQueryOptions()` and
      `dashboardStatsTopBrandsKpiQueryOptions()`. Both use
      `dashboardStatsQueryKeyPrefix` (`["vehicles", "stats", ...]`) so
      the existing Retry button's
      `queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })`
      invalidates them too — no Retry-button code change.
    * `dashboardStatsTopBrandsKpiQueryOptions()` calls
      `/api/v1/vehicles/stats/top-brands?limit=10` (no other filters);
      its queryKey distinguishes it from any future
      filter-aware top-brands fetch (e.g.
      `["vehicles", "stats", "top-brands", { limit: 10 }]`).
    * Both new queries are `enabled` only when the pointer query has
      resolved successfully (same `statsEnabled` predicate the existing
      7 queries use).
    * Both new queries participate in the shared loading + error state
      machine: any of the now-9 stats queries pending → shared
      `<Spinner aria-label="Loading dashboard data">`; any error →
      shared `<Alert>Failed to load dashboard data.</Alert>` + Retry.
      No per-widget partial rendering.
    * The `statsQueries` tuple in `index.tsx` grows from 8 entries (the
      pointer + 7 stats — note: the existing route counts 8 in the
      `statsQueries` array per the file: total + 7 distribution
      charts) to 10 entries (8 existing + 2 new). The discriminated
      branch ordering (empty / pointer-error / loading / stats-error /
      success) is preserved.

* **REQ-6**: WHEN any of the now-9 stats fetches fails, THE SYSTEM
  SHALL surface the existing error / retry UI; no per-widget partial
  rendering.
  * **Acceptance**:
    * Existing Fleet Overview REQ-12 contract is preserved unchanged:
      Alert with byte-exact `Failed to load dashboard data.` + Retry
      button that invalidates `dashboardStatsQueryKeyPrefix`,
      causing all 9 stats queries (existing 7 + 2 new) to refetch in
      one shot via prefix-match.
    * Vitest test mocks `/stats/registrations-by-month` to fail and
      asserts the shared error UI renders (NOT a per-widget message).
    * Vitest test mocks `/stats/top-brands` to fail and asserts the
      same.

### Tests

* **REQ-7**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  new endpoint test matrix.
  * **Acceptance**:
    * 1 happy-path integration test for
      `/stats/registrations-by-month` (REQ-1) using a fixture with
      rows spanning ≥3 distinct months inside the window plus ≥1 row
      outside.
    * 1 empty-DB test for `/stats/registrations-by-month` asserting
      `404 {"detail": "no snapshots ingested yet"}` byte-exact.
    * 1 happy-path integration test for `/stats/top-brands?limit=10`
      (REQ-2) asserting ≤11 entries with `Other` rollup present when
      fixture has >10 brands.
    * 1 regression test for `/stats/top-brands` with NO `limit` param
      asserting backward compat with `dashboard-brand-model` REQ-3
      (top-20 + `Other`).
    * 1 validation test asserting `limit=0` and `limit=21` each return
      422.
    * Fixture path: reuse
      `backend/tests/vehicles/fixtures/sample-stats.csv` if the
      monthly-window coverage matches; otherwise add or extend a
      ≤20-row fixture spanning ≥3 distinct months in the trailing
      24-month window relative to the fixture's snapshot date plus
      ≥1 row outside the window plus ≥11 distinct brands (so the
      `Other` rollup at `limit=10` is exercised). The exact fixture
      decision is delegated to the planner.

* **REQ-8**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the
  Fleet Overview trends-widget test matrix.
  * **Acceptance**:
    * 1 unit test for `<MonthlyRegistrationsChart>` asserting it
      renders a Recharts `<LineChart>` with the mocked 24-bucket data
      and that the X-axis labels are formatted as `MMM YYYY`
      (e.g. `Apr 2024`).
    * 1 unit test for `<TopBrandsKPI>` asserting it renders a Recharts
      horizontal `<BarChart>` with the mocked 11-row data (top-10 +
      `Other`) and that count labels are formatted via
      `Intl.NumberFormat("en-US")` (e.g. `1,234`).
    * Integration flow test
      `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx`
      (existing file from `fleet-overview-dashboard` REQ-14) is
      EXTENDED with mocks for the 2 new endpoints
      (`/stats/registrations-by-month` and
      `/stats/top-brands?limit=10`) and asserts both new widgets
      render in the success branch.
    * Existing empty-state test (`/snapshots/latest` 404) is extended
      to assert NO request is made to the 2 new endpoints either
      (the pointer-gating contract holds for them too).
    * Existing error-state test is extended to assert the shared
      retry path also re-fires the 2 new queries.

## Non-goals

* **No filter integration.** This spec is pre-`global-filters`; the
  widgets show the full snapshot. The line chart and KPI bar chart do
  NOT respond to any filter UI.
* **No drill-down.** Clicking a month on the line chart or a brand bar
  on the KPI does nothing; both widgets are display-only.
* **No date-range picker.** The window is fixed at trailing 24 months
  relative to the resolved snapshot's month.
* **No new aggregate beyond the two widgets.** No "monthly
  deregistrations" companion line, no "top models" KPI alongside top
  brands. Each is a separate follow-up if requested.
* **No multi-snapshot trend lines.** The line chart is a *single
  snapshot*'s view of `PIRM_REG_DATA_LT` over the trailing 24 months —
  it is NOT a multi-snapshot delta. Multi-snapshot trends remain
  deferred to `delta-tracker` (Fleet Overview decision 5).
* **No CSV / PDF export of the new widgets.**
* **No Redis caching for the new endpoints.** Same rationale as Fleet
  Overview decision 9 — measure first.
* **No new compound indexes** for `pirm_reg_data_lt`. The existing
  `(pirm_reg_data_lt)` index from `data-ingestion-tp` REQ-2 is
  expected to drive a fast `WHERE pirm_reg_data_lt BETWEEN ... AND ...
  GROUP BY date_trunc('month', pirm_reg_data_lt)` plan; revisit only
  if measurement contradicts.
* **No locale variants** beyond `en-US`. `MMM YYYY` and number
  formatting are both `en-US`.
* **No mobile-responsive variants.** Project is desktop-only per
  CLAUDE.md; no breakpoint tweaks below `md`.

## Constraints

* **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 (ADR-0001,
  ADR-0005). Module shape per ADR-0003 — code lands in
  `backend/app/modules/vehicles/{routes,schemas,services,stats}.py`.
  No new module is introduced.
* **Auth**: every new and modified endpoint requires
  `current_active_user` (ADR-0007).
* **Frontend stack**: React 18 + Vite + TS + TanStack Router + Chakra
  UI v3 + react-query + Recharts (existing dep — DO NOT add a new
  charting library).
* **No new dependencies**: zero `pyproject.toml` / `package.json`
  additions. The 24-bucket month enumeration is generated server-side
  in Python (`datetime` + `dateutil.relativedelta` if already a dep,
  or a hand-rolled month-iterator otherwise — planner picks). The
  client-side `MMM YYYY` label is generated via the existing
  `Intl.DateTimeFormat("en-US", { month: "short", year: "numeric" })`
  (no extra date library).
* **Frozen UI strings reuse Fleet Overview's vocabulary** — no new
  frozen copy added by this spec. Tooltip / label text in the two new
  components is descriptive and not byte-asserted (the planner picks
  exact wording when implementing the components, e.g. tooltip
  `<month> · <count> new registrations`).
* **Backward compat**: `/stats/top-brands` without `limit` MUST behave
  byte-equivalent to today (`dashboard-brand-model` REQ-3 unchanged
  for existing callers). REQ-7's regression test enforces this.
* **Snapshot-default + empty-DB-404 contract**: uniform with every
  other stats endpoint (REQ-3). Body string
  `{"detail": "no snapshots ingested yet"}` is byte-exact-shared.
* **Performance**: each endpoint MUST execute as a single SQL query
  against `vehicle_snapshots`. The monthly endpoint groups by
  `date_trunc('month', pirm_reg_data_lt)` over the trailing-24-month
  window; relies on the existing `(pirm_reg_data_lt)` index from
  `data-ingestion-tp` REQ-2. Target: <500 ms p95 on 2.4M rows local
  Postgres. No materialized views, no Redis caching in v1.
* **Empty-DB**: the dashboard MUST continue to render against an empty
  DB. The 2 new queries MUST be gated by the snapshot pointer just
  like the existing 7.
* **Layout**: ADR-0027 — single graph per row, full-width. The 2 new
  widgets each occupy their own row. The existing 7-chart grid (which
  uses a 2-column `SimpleGrid` for the smaller charts) is OUTSIDE the
  scope of this spec and untouched.
* **UI rules** (from CLAUDE.md):
  * `Intl.NumberFormat("en-US")` + `style={{ fontVariantNumeric: "tabular-nums" }}`
    on every numeric cell;
  * decorative `opacity` on react-icons via inline `style` (not
    Chakra's `opacity` prop);
  * `cursor="default"` on chart cards (charts are non-clickable);
  * NEVER use `ui.text.muted` for body text (decorative-only);
  * theme tokens for chart colors via
    `system.token.var("colors.ui.primary")` — NO hex literals.
* **Gate**: `make check` (backend + frontend) MUST be green before any
  task flips to ✅.

## Open questions

All resolved 2026-04-29 against the established Fleet Overview pattern,
the schema (`docs/findings.md` field 61 `PIRM_REG_DATA_LT`), and the
existing `/stats/top-brands` endpoint shipped by
`dashboard-brand-model` REQ-3.

## References

* `docs/scope.md` — contract scope (frozen)
* `docs/features.md` § DB-1 — Fleet Overview backlog entry (P0)
* `docs/findings.md` — frozen 69-column TP schema; columns referenced
  by this spec: `PIRM_REG_DATA_LT` (field 61), `MARKE` (field 1)
* `docs/specs/fleet-overview-dashboard/spec.md` — frozen UI strings,
  empty-DB-404 contract, snapshot-pointer fan-out pattern, state
  machine
* `docs/specs/dashboard-brand-model/spec.md` — REQ-3 existing
  `/stats/top-brands` endpoint extended in REQ-2 of this spec
* `docs/specs/data-ingestion-tp/spec.md` — REQ-2 (existing
  `(pirm_reg_data_lt)` index), REQ-11
  (`resolve_snapshot_date` + `/snapshots/latest`)
* `frontend/src/routes/_layout/index.tsx` — Fleet Overview route shell
  to extend
* `frontend/src/lib/dashboard.ts` — existing `*QueryOptions()`
  factories + `dashboardStatsQueryKeyPrefix` to extend
* `frontend/src/components/FleetOverview/` — existing chart components
  for pattern reference
* `frontend/src/components/BrandModel/TopBrandsChart.tsx` — styling
  pattern to mirror for the new `<TopBrandsKPI>` component
* `backend/app/modules/vehicles/stats.py` — endpoint pattern
* `backend/app/modules/vehicles/models.py` — `pirm_reg_data_lt`
  column
* `docs/decisions/0001` (FastAPI), `0003` (modular monolith), `0005`
  (uv), `0006` (gate aggregation), `0007` (auth), `0021` (Chakra UI
  v3), `0027` (single graph per row)

## Change log

* 2026-04-29 — initial draft (8 REQs, 0 open questions). 1 new
  backend endpoint (`/stats/registrations-by-month`, 24-bucket
  trailing-window line chart data), 1 backward-compat extension to
  `/stats/top-brands` (optional `limit` param, range 1..20), 2 new
  Recharts components (`<MonthlyRegistrationsChart>` line chart +
  `<TopBrandsKPI>` horizontal bar) injected between the 3-card totals
  strip and the existing 7-chart grid per ADR-0027, fold into the
  existing snapshot-pointer-gated state machine with no new frozen UI
  strings. All major business / scaffolding decisions pre-resolved
  per the `/spec` brief.

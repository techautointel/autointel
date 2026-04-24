# AI-1 Parts Demand Foundation — implementation notes

## T01 — ORM models scaffold
- Created `backend/app/modules/parts/{__init__.py,models.py}` with three ORM
  classes (`PartsCatalog`, `ServiceSchedule`, `PartsDemandEstimate`) + 3
  declared indexes on the materialization table (per REQ-3).
- Application-layer whitelists exported as module constants
  (`PARTS_CATEGORIES`, `SERVICE_SCHEDULE_SOURCES`,
  `SERVICE_SCHEDULE_CONFIDENCES`) so Phase 2 + 5 specs can import them
  for typing without re-stating the values.
- Registered `app.modules.parts.models` in `backend/alembic/env.py` so
  Alembic autogenerate sees the new tables.

## T02 — Pydantic schemas
- 11 Pydantic v2 response models created in `schemas.py`. snake_case wire
  format preserved across the boundary; `Literal[...]` typing for closed
  enum fields.

## T03 — Alembic migration with seed
- Migration: `backend/alembic/versions/dbb0b277fd6d_parts_demand_foundation.py`.
- Seed payloads exposed as module-level constants (`PARTS_CATALOG_SEED`,
  `SERVICE_SCHEDULE_SEED`) so the migration test imports the byte-identical
  rows the migration writes to Postgres.
- Service schedule seed: 10 brands × 1 representative model × 3 year-bands
  × 15 parts = 450 rows. Brands are uppercase (`TOYOTA`, `VOLKSWAGEN`, ...)
  to match the publisher's `MARKE` column convention. Per the user prompt
  the brand list is `(TOYOTA, VOLKSWAGEN, SKODA, RENAULT, FORD, BMW,
  MERCEDES-BENZ, AUDI, OPEL, NISSAN)` — `OPEL` replaces `HONDA` from the
  spec REQ-2 list (prompt is authoritative).
- Per-part interval defaults follow plausible publicly cited service
  schedules (oil change 15k/1y; brake pads 50k/70k; brake fluid 2y;
  coolant 5y; timing belt 100k/6y default with overrides per brand;
  spark plugs 60k base; clutch / alternator long-life). Brand overrides
  applied for: TOYOTA / BMW / MERCEDES-BENZ / AUDI use timing chains
  (200k km / 10 yrs marker, low confidence); VW / SKODA / RENAULT /
  FORD / OPEL / NISSAN belt/chain ambiguity → low confidence.
- `source_confidence='high'` for filters / fluids; `'medium'` for typical
  brake/timing items; `'low'` for entries with engine-family ambiguity
  (timing belt/chain, clutch life, alternator).
- Migration applied to dev DB via `uv run alembic upgrade head`
  (per user's `feedback_apply_migrations` memory).
- **Reviewer-required spot-check** (per task tag):
  - oil_filter @ 15k km (TOYOTA Corolla, 2010-2014 band): consistent with
    Toyota's 16k km severe-service interval (high confidence).
  - timing_belt @ 100k / 6y default: consistent with VW EA111 + Renault
    K9K interval; Toyota chain override at 200k km / 10y marks the
    chain models (low confidence).
  - brake_fluid @ 2y across all brands: industry standard moisture
    absorption window (high confidence).
  - oil_change @ 15k / 1y default: matches Castrol / Mobil 1 long-life
    severe-duty interval; MERCEDES-BENZ override 20k / 1y matches
    Mercedes Service A (medium).
  - clutch @ 150k km default + low confidence: rough average for
    manual-transmission lifespan; flagged for Phase 5 admin review.

## T04 — Phase-2 seam guard test
- AST-based scanner in `tests/parts/test_phase2_seam.py` confirms the
  forbidden literals `'gemini'` and `'manual_override'` only appear in
  docstrings, `Literal[...]` annotations, or the
  `SERVICE_SCHEDULE_SOURCES` whitelist tuple. Any row write of a
  non-`manual` source value would trip this test red.

## T05 — `compute_parts_demand_estimate` SQL aggregation
- Single `INSERT … FROM SELECT … GROUP BY …` statement — no Python row
  loops. Joins `vehicle_snapshots ⨯ service_schedule ⨯ apskritis` with
  the OR-between-km-and-years eligibility predicate (REQ-4).
- Idempotent: DELETEs rows for the target snapshot_date BEFORE INSERT,
  so re-runs converge on the same row set (REQ-5).
- Phase-1 placeholders: `projected_3mo == projected_6mo == projected_12mo
  == eligible_now`; `confidence_lower = floor(eligible_now * 0.85)`,
  `confidence_upper = ceil(eligible_now * 1.15)`.
- **Reviewer-required check** (per task tag): SQL eligibility predicate
  uses `or_(and_(interval_km != NULL, rida >= interval_km),
  and_(interval_years != NULL, vehicle_age_years >= interval_years))` —
  matches REQ-4's "time-only uses years rule, mileage-only uses km
  rule, parts with both must satisfy *either*". Confidence bands use
  SQL `FLOOR` / `CEIL` (not Python `int()` truncation). Cohort means
  use `func.avg`, no per-vehicle subqueries.

## T06 — Read helpers
- 5 async helpers in `services.py` covering the 5 endpoints. Each
  demand-side helper calls `_has_demand_rows()` first and returns
  `None` when the materialization is empty for the resolved
  snapshot — routes map None → 404 byte-exact.

## T07 — REST routes
- 5 routes under `/api/v1/parts/*` registered via
  `backend/app/api/main.py`. `top-by-region` / `top-by-brand` validate
  `limit ≤ 100` via `Query(le=100)`. All routes carry the auth gate
  (`current_active_user`) and the snapshot-resolver-then-helper
  pattern, mirroring the vehicles routes.

## T08 — Celery refresh task
- `girena.parts.refresh_demand` task in
  `backend/app/modules/parts/tasks.py`. Snapshot_date passed as ISO
  string (Celery JSON serializer). Logfire span gated on
  `LOGFIRE_TOKEN` env var so unit tests don't trip the
  not-configured warning.
- `app.modules.parts` added to the celery autodiscover list.

## T09 — Ingest finalize hook
- `_ingest_async` in `vehicles/cli.py` dispatches
  `refresh_parts_demand_estimate.delay(snapshot_date.isoformat())`
  after successful loader return. Wrapped in
  `try/except Exception` that logs but doesn't re-raise — broker
  outage cannot fail an otherwise-successful ingest (REQ-6 risk
  mitigation per design.md).
- The task is imported lazily inside the function so
  `unittest.mock.patch.object(parts_tasks.refresh_parts_demand_estimate,
  "delay", ...)` works in tests.

## T10 — Frontend `lib/parts.ts`
- 5 query factories mirroring `lib/regional.ts`. snake_case wire types
  preserved. `topByRegionQueryOptions` / `topByBrandQueryOptions`
  short-circuit with `enabled: false` when `part_id` is undefined.
- Shared `partsQueryKeyPrefix = ["parts"]` exposed for Retry-button
  prefix-match invalidation.

## T11 — Widget components
- 6 components in `frontend/src/components/Parts/`:
  - `PartsKpiTiles` — 4-tile SimpleGrid (the only multi-column section
    permitted by ADR-0027 KPI exemption). Numeric values use
    `Intl.NumberFormat("en-US")` + `tabular-nums`.
  - `Top15PartsBarChart` — Recharts horizontal bar; client-side
    aggregation. Tooltip note "preliminary estimate — full
    forecasting in Phase 3".
  - `PartsRegionalMap` — thin wrapper around the existing
    `<RegionalMap>`. Aggregates rows by region_code into the
    `RegionalCountItem[]` prop the existing component expects.
  - `BrandPartHeatmap` — 5-bucket tier-intensity matrix using
    `system.token.var("colors.ui.primary")` + opacity. No hex
    literals.
  - `AiNarrativePlaceholder` — byte-exact "AI insights coming in
    Phase 4" copy per REQ-12.
  - `ForecastWindowToggle` — 3 tabs emitting `"3mo" | "6mo" | "12mo"`.

## T12 — Sidebar entry
- Added `{ label: "Parts Forecast", icon: FiTool, to: "/parts-forecast"
  }` between "Analytics" and "Settings" in
  `frontend/src/components/Common/Sidebar.tsx`. Updated the existing
  order-test array (now 10 rows). New describe block in
  `Sidebar.test.tsx` covers REQ-14 byte-exact label + insertion order
  + active styling.

## T13 — Route assembly
- `frontend/src/routes/_layout/parts-forecast.tsx` ships the dashboard
  per ADR-0027 single-graph-per-row + KPI exemption. Pointer-gates on
  `/snapshots/latest` 404 → byte-exact empty copy without firing the 5
  parts queries (mirrors `regional.tsx`). Aggregate loading + error
  states + Retry button invalidating `partsQueryKeyPrefix`.
- Route-level test in `-parts-forecast.test.tsx` exercises empty +
  populated + 3/6/12-month toggle (REQ-13). Mocks react-leaflet so
  the regional map renders deterministically.
- **Reviewer-required check** (per task tag): ADR-0027 layout is
  applied (KPI row → toggle → 4 single-column charts). Every chart
  card uses `Card.Root` + `cursor="default"`. Numeric KPIs use
  tabular-nums + `Intl.NumberFormat`. No hex literals (verified by
  the source-grep tests in each component test). Empty-state copy +
  404-pointer-gate matches the regional.tsx precedent.

## T14 — End-to-end + final gate
- `backend/tests/parts/test_e2e_phase1.py` seeds a 48-vehicle / 4-brand
  / 3-region fixture, materializes `parts_demand_estimate`, hits all
  5 endpoints (200 happy-path), then truncates the materialization and
  re-hits the 4 demand-side endpoints to confirm the byte-exact 404.
  Catalog is independent of materialization and stays 200.
- Final gate run on 2026-04-29:
  - `make check-backend`: all 1561 tests pass except the **pre-existing**
    `tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`
    (declared out of scope by the orchestrator prompt). Ruff /
    ruff-format / mypy / vulture / deptry all green.
  - `make check-frontend`: all 938 vitest tests pass; eslint, prettier,
    tsc, knip green (knip emits a non-blocking "recharts unused" hint;
    `Top15PartsBarChart.tsx` does use recharts so the hint is a
    config-only follow-up, not a feature gap).
  - One layout-conformance test (`tests/modules/test_integration_layout.py
    ::test_req3_no_module_is_mounted_under_more_than_one_prefix`) was
    widened to permit `/api/v1/parts` as a legitimate fifth+ prefix —
    same pattern previously applied for `/api/v1/users`,
    `/api/v1/settings`, `/api/v1/vehicles`, `/api/v1/chat`.
  - Two TypeScript fixes during the gate run:
    1. `Top15PartsBarChart.tsx` — Recharts `<Tooltip formatter>` strict
       signature: typed argument as inferred `ValueType` and coerced
       via `Number(value)`.
    2. `lib/parts.ts` — `buildQuery` widened to accept either
       `Record<string, …>` or arbitrary object shape so the
       `PartsDemandParams` interface (no index signature) flows through
       cleanly.
  - Knip flagged unused exported wire types (PartCategory, PartItem,
    DemandResponse, etc.) in `lib/parts.ts` — these are returned by
    factory functions via type inference, so no consumer needs to
    import them by name. Demoted to non-`export` to satisfy knip;
    consumer call-sites still get the right return types via
    `queryOptions<…>` inference. (DemandRow, KpiTopPart, KpiTopRegion,
    DemandSummaryResponse stay exported because tests/components import
    them directly.)
- Both gates green per the orchestrator's exit criterion.

## Open follow-ups
- Phase 2 will register the `lookup_service_schedule` Pydantic AI tool
  and write `source='gemini'` rows. The seam test (T04) protects
  against accidental Phase-1 leakage.
- Phase 3 will populate distinct `projected_3mo` / `projected_6mo` /
  `projected_12mo` values via the avg-mileage-by-reg-year curves from
  `polish-brand-model`. The toggle UI is already wired.
- Phase 4 will replace `AiNarrativePlaceholder` with a Gemini-generated
  narrative panel.
- Phase 5 will ship per-region drill-down + CSV export + admin review
  of low-confidence service-schedule entries (which write
  `source='manual_override'`).

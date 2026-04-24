# Design: AI-1 Parts Demand — Foundation (Phase 1 of 5)

> Realizes [spec.md](./spec.md). Written by `planner` agent, 2026-04-29.

## Approach

This spec is **Phase 1 of 5** for AI-1 (see ADR-0029) — it ships the parts-forecast
dashboard end-to-end against a manually seeded `service_schedule` catalog with
**zero LLM calls**. Phase 2 (Gemini lookup, separate spec) appends `source="gemini"`
rows into the same `service_schedule` table without re-architecture.

The chosen approach is **a new bounded context `backend/app/modules/parts/`** per
ADR-0003 + ADR-0017, with the standard `models / schemas / services / routes / tasks`
shape. Three new tables (`parts_catalog`, `service_schedule`, `parts_demand_estimate`)
ship in **one** Alembic migration that also data-seeds `parts_catalog` (15 rows) +
`service_schedule` (~450 rows). The migration is HUMAN-GATED per CLAUDE.md autonomous-
loop policy — orchestrator surfaces `alembic upgrade head` and does not auto-apply,
unless the user has the `feedback_apply_migrations` memory enabled.

A single deterministic SQL aggregation function (`compute_parts_demand_estimate`) fans
the `(snapshot_date, marke, komercinis_pav, region_code, part_id)` grid via
`vehicle_snapshots ⨯ service_schedule ⨯ parts_catalog` and is materialized by the
Celery task `refresh_parts_demand_estimate(snapshot_date)`. The task is wired
**after** the existing CLI ingest's success path (`stream_ingest` finalize step) via
`.delay()` — there is no existing Celery chain to attach to today, so a thin hook
in `app.modules.vehicles.cli` (or services finalize) dispatches the refresh after
`import_log.status='succeeded'` is committed. This keeps the contract from spec
REQ-6 ("trigger AFTER finalize"). Five FastAPI endpoints under `/api/v1/parts/`
read the materialization with snapshot-date defaulting via the canonical
`vehicles.services.resolve_snapshot_date` helper (data-ingestion-tp REQ-11) and the
byte-exact 404 `{"detail": "no snapshots ingested yet"}` empty-state contract.

The frontend mounts at `frontend/src/routes/_layout/parts-forecast.tsx` (TanStack
Router file-based, ADR-0012) with a typed query module `frontend/src/lib/parts.ts`
mirroring `lib/regional.ts`. Layout follows ADR-0027 single-graph-per-row + the KPI-
exemption: KPI row → top-15 bars → regional map → brand×part heatmap → AI narrative
placeholder, each in its own full-width `Card.Root`. The Lithuania map widget from
`feature-regional-drilldown` (`<RegionalMap>`) **is reused** with a thin adapter
prop (the existing component already accepts a per-region count map keyed on
county code). The 3/6/12-month toggle is wired but renders identical values in
Phase 1 (the SQL sets all three projection columns equal to `eligible_now`).

**Reuse of established patterns:**
- **Snapshot-pointer pattern** — every read endpoint calls
  `vehicles.services.resolve_snapshot_date(session, snapshot_date)` and 404s with
  byte-exact `"no snapshots ingested yet"` when none exist (data-ingestion-tp REQ-11).
- **`Card.Root` + theme tokens + tabular-nums** — every chart card matches the
  CLAUDE.md hard rules.
- **`<RegionalMap>` component** — region count map for REQ-12 widget #3 (decision
  #7 from spec).
- **ChartCard / Recharts wrapper** — top-15 bar chart and brand×part heatmap follow
  the same Recharts-in-`Card.Root` shape used by the regional / brand-model dashboards.
- **`lib/regional.ts` query factory shape** — `lib/parts.ts` mirrors it: hand-rolled
  `fetch` with `credentials: "include"`, shared `DashboardEmptyError` + `AuthUnauthorizedError`
  + `AuthNetworkError` sentinel re-imports.

## Architecture

```mermaid
flowchart LR
    CLI[vehicles CLI ingest] -->|on success| RT[refresh_parts_demand_estimate.delay]
    RT --> TASK[parts/tasks.py<br/>Celery worker]
    TASK -->|compute_parts_demand_estimate| SVC[parts/services.py]
    SVC -->|SQL JOIN GROUP BY| DB[(parts_demand_estimate<br/>vehicle_snapshots<br/>service_schedule<br/>parts_catalog)]
    Client[/parts-forecast route/] -->|5 useQuery| QF[lib/parts.ts]
    QF -->|GET /api/v1/parts/*| RTE[parts/routes.py]
    RTE -->|resolve_snapshot_date| VSV[vehicles.services]
    RTE --> DB
    Client --> KPI[KpiTiles]
    Client --> BAR[Top15PartsBar]
    Client --> MAP[RegionalMap reuse]
    Client --> HM[BrandPartHeatmap]
    Client --> AIN[AiNarrativePlaceholder]
```

## File plan

### Create — backend

- `backend/app/modules/parts/__init__.py` — empty package marker.
- `backend/app/modules/parts/models.py` — `PartsCatalog`, `ServiceSchedule`,
  `PartsDemandEstimate` ORM classes bound to `Base`.
- `backend/app/modules/parts/schemas.py` — Pydantic response shapes for the 5
  endpoints (`PartItem`, `PartsCatalogResponse`, `DemandRow`, `DemandResponse`,
  `TopByRegionItem`, `TopByRegionResponse`, `TopByBrandItem`, `TopByBrandResponse`,
  `KpiTopPart`, `KpiTopRegion`, `DemandSummaryResponse`).
- `backend/app/modules/parts/services.py` — `compute_parts_demand_estimate`
  (single SQL/SQLAlchemy aggregation) + read helpers used by routes
  (`list_catalog`, `list_demand`, `top_by_region`, `top_by_brand`, `demand_summary`).
- `backend/app/modules/parts/routes.py` — 5 routes under prefix `/parts` tag `parts`.
- `backend/app/modules/parts/tasks.py` — `refresh_parts_demand_estimate(snapshot_date)`
  Celery task. Logfire span recording row count + wall-time per ADR-0011.
- `backend/alembic/versions/<rev>_parts_demand_foundation.py` — single Alembic
  migration creating the 3 tables, indexes, and bulk-INSERTing the
  `parts_catalog` (15) + `service_schedule` (~450) seed rows. Downgrade DELETEs
  seed rows + DROPs all 3 tables in reverse FK order.
- `backend/tests/parts/__init__.py`.
- `backend/tests/parts/test_models_and_seed.py` — Alembic upgrade/downgrade/upgrade
  determinism + seed row-count assertions (REQ-1, REQ-2 acceptance).
- `backend/tests/parts/test_compute_demand.py` — `compute_parts_demand_estimate`
  determinism + cohort aggregate correctness on a hand-seeded fixture (REQ-4).
- `backend/tests/parts/test_refresh_task.py` — Celery task idempotency
  (REQ-5).
- `backend/tests/parts/test_ingest_chain_hook.py` — ingest finalize triggers
  the refresh task (REQ-6).
- `backend/tests/parts/test_routes_catalog.py` — REQ-7 happy path + 15-item
  guarantee.
- `backend/tests/parts/test_routes_demand.py` — REQ-8 happy path + filter
  combinations + empty-DB-404.
- `backend/tests/parts/test_routes_top_by_region.py` — REQ-9 happy + empty.
- `backend/tests/parts/test_routes_top_by_brand.py` — REQ-10 happy + empty.
- `backend/tests/parts/test_routes_summary.py` — REQ-11 happy + empty.

### Create — frontend

- `frontend/src/lib/parts.ts` — query factories + types for the 5 endpoints,
  shared error sentinels, snake_case wire types.
- `frontend/src/components/Parts/PartsKpiTiles.tsx` + `.test.tsx`.
- `frontend/src/components/Parts/Top15PartsBarChart.tsx` + `.test.tsx`.
- `frontend/src/components/Parts/PartsRegionalMap.tsx` + `.test.tsx` —
  thin wrapper around the existing `<RegionalMap>` that maps
  `parts_demand_estimate.eligible_now` per region into the count map prop.
- `frontend/src/components/Parts/BrandPartHeatmap.tsx` + `.test.tsx`.
- `frontend/src/components/Parts/AiNarrativePlaceholder.tsx` + `.test.tsx` —
  Phase-4 placeholder card.
- `frontend/src/components/Parts/ForecastWindowToggle.tsx` + `.test.tsx` —
  3/6/12-month tab toggle (controlled component; emits selected window key).
- `frontend/src/routes/_layout/parts-forecast.tsx` — assembled route.
- `frontend/src/routes/_layout/parts-forecast.test.tsx` — route-level
  integration test mocking all 5 endpoints (REQ-17 acceptance).

### Modify — backend

- `backend/app/api/main.py` — register `parts_router`.
- `backend/app/core/celery.py` — add `app.modules.parts` to the
  `autodiscover_tasks([...])` list so `refresh_parts_demand_estimate` is
  registered at worker boot.
- `backend/app/modules/vehicles/cli.py` — at the `_ingest_async` success
  branch, dispatch `refresh_parts_demand_estimate.delay(snapshot_date)` after
  the loader returns successfully (per REQ-6). The `.delay()` call is wrapped
  in a `try/except` that logs but does not re-raise so a broker outage cannot
  fail an otherwise-successful ingest.

### Modify — frontend

- `frontend/src/components/Common/Sidebar.tsx` — add a new `NavItem`
  `{ label: "Parts Forecast", icon: FiTool, to: "/parts-forecast" }` to the
  `navItems` array. Insertion point: directly below `"Analytics"` and above
  `"Settings"` (per spec REQ-14 "sits among the other dashboard entries").
- `frontend/src/components/Common/Sidebar.test.tsx` — assert the new entry
  renders with the `FiTool` icon and routes to `/parts-forecast`.
- `frontend/src/routeTree.gen.ts` — auto-generated by TanStack Router; will
  pick up the new route file. (Implementer should NOT hand-edit; running
  the dev build regenerates.)

## Data model

### `parts_catalog` (15 seeded rows)

| Column | Type | Constraint | Notes |
|---|---|---|---|
| `id` | `Integer` | PK | Auto-incrementing surrogate; FK target. |
| `code` | `Text` | unique, not null | Lowercase snake_case (`oil_filter`, `timing_belt`). |
| `name_en` | `Text` | not null | Human label. |
| `category` | `Text` | not null, app-whitelist `{'consumable', 'wear'}` | No PG ENUM. |
| `display_order` | `Integer` | unique, not null, 1..15 | Stable across upgrade cycles. |

### `service_schedule` (~450 seeded rows)

| Column | Type | Constraint | Notes |
|---|---|---|---|
| `marke` | `Text` | PK part 1 | |
| `komercinis_pav` | `Text` | PK part 2 | |
| `year_band_start` | `Integer` | PK part 3 | Inclusive. |
| `year_band_end` | `Integer` | PK part 4 | Inclusive. |
| `part_id` | `Integer` | PK part 5, FK → `parts_catalog.id` | |
| `interval_km` | `Integer` | nullable | NULL when time-only. |
| `interval_years` | `Integer` | nullable | NULL when km-only. |
| `source_confidence` | `Text` | not null, app-whitelist `{'high','medium','low'}` | |
| `source` | `Text` | not null, app-whitelist `{'manual','gemini','manual_override'}`, default `'manual'` | Phase 2 seam — Phase 1 only writes `'manual'`. |

ORM class docstring records the precedence rule
`manual_override > manual > gemini` for Phase 2 + 5 to consult.

### `parts_demand_estimate` (materialized per ingest)

| Column | Type | Constraint | Notes |
|---|---|---|---|
| `snapshot_date` | `Date` | PK part 1 | |
| `marke` | `Text` | PK part 2 | |
| `komercinis_pav` | `Text` | PK part 3 | |
| `region_code` | `Text` | PK part 4 | `apskritis.code` (e.g. `'VIL'`). |
| `part_id` | `Integer` | PK part 5, FK → `parts_catalog.id` | |
| `eligible_now` | `Integer` | not null | |
| `projected_3mo` | `Integer` | not null | Phase 1 = `eligible_now`. |
| `projected_6mo` | `Integer` | not null | Phase 1 = `eligible_now`. |
| `projected_12mo` | `Integer` | not null | Phase 1 = `eligible_now`. |
| `mean_age_years` | `Float` | nullable | NULL when cohort empty. |
| `mean_mileage_km` | `Float` | nullable | NULL when cohort empty. |
| `confidence_lower` | `Integer` | not null | `floor(eligible_now * 0.85)`. |
| `confidence_upper` | `Integer` | not null | `ceil(eligible_now * 1.15)`. |

Indexes: `(snapshot_date, part_id)`, `(snapshot_date, region_code, part_id)`,
`(snapshot_date, marke, part_id)`. No additional speculative indexes.

### Eligibility SQL (REQ-4 pinned form)

The `compute_parts_demand_estimate(snapshot_date)` aggregation is a single
SQLAlchemy 2.x async statement of the form:

```sql
INSERT INTO parts_demand_estimate (snapshot_date, marke, komercinis_pav,
    region_code, part_id, eligible_now, projected_3mo, projected_6mo,
    projected_12mo, mean_age_years, mean_mileage_km, confidence_lower,
    confidence_upper)
SELECT
    :snapshot_date AS snapshot_date,
    vs.marke,
    vs.komercinis_pav,
    a.code AS region_code,
    ss.part_id,
    COUNT(*) AS eligible_now,
    COUNT(*) AS projected_3mo,    -- Phase-1 placeholder (Decision #4)
    COUNT(*) AS projected_6mo,    -- Phase-1 placeholder
    COUNT(*) AS projected_12mo,   -- Phase-1 placeholder
    AVG(vs.vehicle_age_years) AS mean_age_years,
    AVG(vs.rida) AS mean_mileage_km,
    FLOOR(COUNT(*) * 0.85) AS confidence_lower,
    CEIL(COUNT(*) * 1.15) AS confidence_upper
FROM vehicle_snapshots vs
JOIN service_schedule ss
    ON ss.marke = vs.marke
    AND ss.komercinis_pav = vs.komercinis_pav
    AND vs.gamybos_metai BETWEEN ss.year_band_start AND ss.year_band_end
JOIN apskritis a ON a.id = vs.apskritis_id
WHERE vs.snapshot_date = :snapshot_date
  AND (
       (ss.interval_km IS NOT NULL AND vs.rida >= ss.interval_km)
    OR (ss.interval_years IS NOT NULL AND vs.vehicle_age_years >= ss.interval_years)
  )
GROUP BY vs.marke, vs.komercinis_pav, a.code, ss.part_id;
```

The OR / AND semantics from REQ-4: time-only parts use the years rule (km is
NULL → first branch is false); mileage-only parts use the km rule (years is
NULL → second branch is false); parts with both must satisfy *either* (OR
between the two branches).

### `total_vehicles_overdue` aggregation (REQ-11)

Defined as the count of distinct
`(marke, komercinis_pav, region_code)` tuples in `parts_demand_estimate` for
the resolved `snapshot_date` that have at least one row with `eligible_now > 0`,
multiplied by the average eligible-vehicle count per tuple — but for Phase 1
we **simplify** to:
`SELECT SUM(eligible_now) FROM parts_demand_estimate WHERE snapshot_date = :d AND part_id = (any single part_id with max sum)`
is **wrong** because it double-counts vehicles eligible for multiple parts.

Phase 1 pin: `total_vehicles_overdue` is computed as
`SELECT COUNT(DISTINCT (vs.id-tuple)) FROM vehicle_snapshots vs JOIN service_schedule ss [eligibility predicate] WHERE vs.snapshot_date = :d` —
re-running the same join as `compute_parts_demand_estimate` but counting
distinct vehicle row hashes. This avoids double-counting and is documented in
the helper's docstring. (`vehicle_snapshots.row_hash` is the closest thing
to a per-vehicle identity per `data-ingestion-tp` decision #4.)

## API contract

| Method | Path | Query params | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/parts/catalog` | — | `PartsCatalogResponse` | session |
| GET | `/api/v1/parts/demand` | `snapshot_date?`, `part_id?`, `region?`, `brand?` | `DemandResponse` | session |
| GET | `/api/v1/parts/demand/top-by-region` | `part_id` (req), `snapshot_date?`, `limit?<=100` | `TopByRegionResponse` | session |
| GET | `/api/v1/parts/demand/top-by-brand` | `part_id` (req), `snapshot_date?`, `region?`, `limit?<=100` | `TopByBrandResponse` | session |
| GET | `/api/v1/parts/demand/summary` | `snapshot_date?` | `DemandSummaryResponse` | session |

All snapshot-defaulted endpoints emit byte-exact `{"detail": "no snapshots
ingested yet"}` 404 when `parts_demand_estimate` is empty for the resolved
date (REQ-8 keys empty-check on `parts_demand_estimate` row presence, not
`import_log` emptiness).

OpenAPI delta is auto-generated; frontend client regenerated via
`make generate-client`.

## Test strategy

Per CLAUDE.md lean-mode protocol:

- **Unit (backend pytest)**:
  - `compute_parts_demand_estimate` against a hand-seeded ≥10-vehicle / ≥3-brand
    / ≥2-region fixture. Asserts cohort counts, mean aggregates, confidence
    bands, determinism (re-run produces byte-identical rows). REQ-4.
  - `refresh_parts_demand_estimate` Celery task idempotency (run twice → same
    row count + values). REQ-5.
  - Migration deterministic seed: `upgrade head → downgrade -1 → upgrade head`
    yields identical `parts_catalog` + `service_schedule` row contents. REQ-1, REQ-2.
- **Integration (backend pytest)**:
  - Per-endpoint happy + empty-DB-404 (10 tests; REQ-7 catalog is the
    exception — its empty test asserts 15-item seed). REQ-7..REQ-11, REQ-16.
  - Ingest-chain hook test: triggering ingest fires `.delay()` for the refresh
    task, asserted by patching `refresh_parts_demand_estimate.delay`. REQ-6.
- **Frontend (vitest)**:
  - 5 component tests (1 per widget) — `PartsKpiTiles`, `Top15PartsBarChart`,
    `PartsRegionalMap`, `BrandPartHeatmap`, `AiNarrativePlaceholder`.
  - 1 route-level integration test mounting `/parts-forecast` with all 5
    endpoints mocked. REQ-17.
  - Sidebar test asserting the new `Parts Forecast` link with `FiTool` icon.
    REQ-14.
- **No browser-probe / Playwright** per CLAUDE.md desktop-only + lean-mode
  + ADR-0002.

## Risks & rollback

- **Risk: manual seed quality drives every demand number on the dashboard.**
  - Mitigation: implementer cross-references at least 2 public sources per
    `(brand, year-band, part)` entry. Low-confidence entries get
    `source_confidence='low'` so Phase 5 admin review can revisit. Reviewer
    spot-checks ≥5 entries against publicly cited service schedules per
    REQ-2 acceptance.
- **Risk: Celery hook attaches to a CLI-only ingest path today (no existing
  Celery chain to `link` to).**
  - Mitigation: `app.modules.vehicles.cli._ingest_async` calls
    `refresh_parts_demand_estimate.delay(snapshot_date)` after `stream_ingest`
    returns. Wrapped in a `try/except` that logs but does not re-raise so a
    broker outage cannot fail the ingest. When DL-2 / a future spec wraps
    ingest in a Celery task, the hook upgrades to `chain` / `link` cleanly —
    same target task signature.
- **Risk: `parts_demand_estimate` materialization size** at 2.4M vehicles
  × 15 parts × N regions × M (brand, model) tuples could be large.
  - Mitigation: the GROUP BY collapses to one row per
    `(snapshot_date, marke, komercinis_pav, region_code, part_id)` — at top-10
    brands × ~50 distinct models × 10 counties × 15 parts ≈ 75k rows per
    snapshot. The 3 indexes specified cover all read paths. ADR-0029's "open
    question" on storage envelope is resolved here: row count is bounded by
    seed cardinality, not vehicle count.
- **Risk: Alembic migration is data-bearing — downgrade must DELETE seed
  rows AND drop tables.**
  - Mitigation: downgrade orders DROP TABLE statements after the
    `op.execute(DELETE FROM ...)` for each seed table; DROP TABLE drops the
    rows transitively, but the explicit DELETE makes the intent auditable
    and the test `upgrade → downgrade → upgrade` passes regardless of
    downgrade order. Reviewer spot-checks the migration body.
- **Risk: `RegionalMap` reuse may surface a prop-shape mismatch.** The
  existing component takes a `counts: Record<region_code, number>` map.
  - Mitigation: `PartsRegionalMap` wraps `<RegionalMap>` and constructs the
    counts map from `parts_demand_estimate` rows filtered by `part_id` (or
    summed across all parts for the headline view). If the existing
    component's prop API is incompatible (e.g. requires `RegionalCountItem[]`
    not `Record`), the wrapper adapts. No `<RegionalMap>` modifications are
    in scope — it is a hard reuse.
- **Risk: Frontend client regen via `make generate-client` adds 5 new
  TypeScript types.**
  - Mitigation: `lib/parts.ts` uses snake_case wire types (per
    `lib/regional.ts` precedent) so the generated client is consulted only
    for path/method discovery, not type shape. No drift risk.
- **Rollback**: `git revert <commit>` for each task. Migration rollback is
  `alembic downgrade -1` (HUMAN-GATED). Frontend route disappears with
  the file delete + sidebar entry revert; no orphan state.

## Dependencies

Upstream specs that must be done first:
- `docs/specs/data-ingestion-tp/spec.md` — `vehicle_snapshots`, `import_log`,
  `apskritis` lookup, `resolve_snapshot_date` helper, `latest snapshot 404`
  contract.
- `docs/specs/vehicle-age-fallback/spec.md` — `vehicle_age_years` column
  consumed by the eligibility predicate.
- `docs/specs/feature-regional-drilldown/spec.md` — `<RegionalMap>` widget +
  county GeoJSON + `RegionalCountItem` shape.

## Decisions recorded

- `docs/decisions/0029-parts-demand-estimation-architecture.md` — pinned
  hybrid LLM-as-knowledge-base + deterministic-projection pattern this spec
  is Phase 1 of.
- `docs/decisions/0024-ai-agent-stack.md` — Pydantic AI + Vertex AI Gemini
  stack (Phase 2 will register `lookup_service_schedule` here; Phase 1
  doesn't touch it).
- `docs/decisions/0027-single-graph-per-row-full-width-on-all-dashboards.md`
  — layout convention enforced by REQ-12.
- `docs/decisions/0011-observability.md` — Logfire span on the Celery refresh
  task per REQ-5.
- `docs/decisions/0003-modular-monolith-layout.md`,
  `docs/decisions/0017-modular-monolith-layout-refinement.md` — module
  shape for `backend/app/modules/parts/`.

# Spec: AI-1 Parts Demand — Foundation (Phase 1 of 5)

> **Slug:** `ai-1-parts-demand-foundation`  **Priority:** P0  **Source:** `docs/features.md` § AI-1 (line 147)

## Background

`docs/features.md` AI-1 is a P0 contract feature: estimate which vehicles in
the fleet are likely to need specific parts replacement, grouped by region
and by brand/model. ADR-0029 pinned the architecture: Gemini supplies
service-schedule knowledge through a structured tool (`lookup_service_schedule`),
the demand signal is computed deterministically in SQL against a Celery-refreshed
materialization (`parts_demand_estimate`), and Gemini reappears only for
human-facing narrative. The LLM is never on the dashboard render path.

This spec is **Phase 1 of 5** in the AI-1 delivery plan. Phase 1 ships the
dashboard end-to-end against a **manually seeded** `service_schedule` catalog
— zero Gemini calls, zero LLM cost. The goal is to prove the architecture
and ship a usable dashboard before the Phase 2 LLM seam turns on. Splitting
this way means:

- The DB shape, Celery refresh chain, dashboard layout, and frontend wiring
  are validated against deterministic data.
- Phase 2 (separate spec, later) replaces the manual seed with Gemini-powered
  lookups by INSERTing rows with `source="gemini"` into the same
  `service_schedule` table — schema-compatible append, no re-architecture.
- Phase 3 ships real annual-km projection + real confidence bands.
- Phase 4 ships the Gemini narrative panel.
- Phase 5 ships per-region drill-down, CSV export, AI-chat shortcut, and
  admin review for low-confidence entries.

### Phase boundaries (do not re-open)

| Phase | Scope (high level) | This spec? |
|---|---|---|
| **1 — Foundation** | DB schema (3 tables) + manual `service_schedule` seed (~450 rows) + 5 REST endpoints + Celery refresh task + `/parts-forecast` route w/ 4 widgets + sidebar entry | **YES** |
| 2 — Gemini lookup | `lookup_service_schedule` Pydantic AI tool, multi-temperature ensembling, cost guardrails | NO |
| 3 — Real projection | Annual-km cohort estimation, real CI bands, real 3/6/12mo forecasts | NO |
| 4 — AI narrative | Gemini-summarized dashboard panel | NO |
| 5 — Polish | Drill-down, CSV export, chat shortcut, admin review | NO |

Phase 1 is independently demoable as a real feature: a parts-trader can open
the dashboard, see KPIs / a parts-by-demand bar chart / a regional map / a
brand×part heatmap, and get plausible numbers — they're just computed against
a hand-curated schedule, not Gemini's knowledge base.

### Pre-resolved decisions (do not re-open)

These come from ADR-0029 and the user's invocation prompt; the planner / implementer
must NOT debate them.

1. **Phase 1 has zero LLM calls** — fully deterministic. Phase 2 introduces Gemini.
2. **Celery refresh is the materialization mode.** The dashboard reads
   `parts_demand_estimate` directly. No on-demand SQL recompute.
3. **Year-band granularity for `service_schedule`** is 5 years, encoded as
   `(year_band_start, year_band_end)` columns. **Inclusive on both sides.**
4. **Phase 1 projection** is `eligible_now` repeated for `projected_3mo` /
   `projected_6mo` / `projected_12mo` — placeholder columns. The UI shows the
   3/6/12-month toggle but the data is identical. Phase 3 ships real projection.
5. **Confidence bands are placeholder ±15%.** UI band rendering is the
   production code; the data is a stand-in. Phase 3 ships the real CI.
6. **`source="manual"` rows are immutable from Phase 2 onwards.** Phase 2's
   Gemini-derived rows go in with `source="gemini"`. Manual overrides
   (Phase 5 admin feature) use `source="manual_override"`. The UPSERT logic
   respects priority `manual_override > manual > gemini` — Phase 1 only writes
   `source="manual"` rows but the schema and any helper code MUST encode the
   precedence so Phase 2 can rely on it.
7. **Reuse the regional map widget** from `feature-regional-drilldown` if
   compatible; otherwise build a new one (planner judgment in `design.md`).

### Architectural placement

Per ADR-0003 (modular monolith) and ADR-0017 (per-context layout) the code
lands in a new bounded context `backend/app/modules/parts/` with the standard
`routes.py` / `models.py` / `schemas.py` / `services.py` shape, plus a
`tasks.py` for the Celery refresh task. Frontend lives at
`frontend/src/routes/_layout/parts-forecast.tsx` per the TanStack Router
convention (ADR-0012) with a `frontend/src/lib/parts.ts` typed-query module
mirroring the pattern used by other dashboards.

## Summary

Ship the AI-1 Parts Demand dashboard end-to-end against a hand-curated
service-schedule catalog: three new Postgres tables (`parts_catalog`,
`service_schedule`, `parts_demand_estimate`), an Alembic data migration that
seeds 15 parts and ≥400 service-schedule entries covering the top-10
Lithuanian-fleet brands, a Celery task that refreshes
`parts_demand_estimate` after each ingest finalize, five REST endpoints
under `/api/v1/parts/`, and a new `/parts-forecast` route with KPI tiles, a
top-15 parts demand bar chart, a regional demand map, a brand×part heatmap,
and a placeholder AI narrative panel. No LLM calls in Phase 1; the
`service_schedule.source` enum has the seam Phase 2 will plug into.

## Requirements (EARS-lite)

### Database & seed

- **REQ-1**: WHEN the Alembic migration introduced by this spec is applied,
  THE SYSTEM SHALL create the `parts_catalog` table seeded with exactly 15
  rows.
  - **Acceptance**:
    - Columns: `id` (PK, int), `code` (Text, unique, lowercase
      snake_case e.g. `oil_filter`), `name_en` (Text), `category`
      (Text, value in `{'consumable', 'wear'}`), `display_order` (int 1..15,
      unique).
    - 10 consumables seeded: oil filter, air filter, cabin filter, oil
      change service, brake pads front, brake pads rear, brake fluid,
      coolant, spark plugs, wiper blades.
    - 5 wear items seeded: timing belt, clutch, alternator, water pump,
      brake discs front.
    - `display_order` is `1..15` and stable across upgrade/downgrade/upgrade
      cycles (i.e. the seed values are deterministic, not driven by insertion
      order).

- **REQ-2**: WHEN the same Alembic migration is applied, THE SYSTEM SHALL
  create the `service_schedule` table and seed it with ≥400 rows where
  `source = 'manual'`.
  - **Acceptance**:
    - Columns: `marke` (Text), `komercinis_pav` (Text), `year_band_start`
      (int), `year_band_end` (int), `part_id` (int FK → `parts_catalog.id`),
      `interval_km` (int, nullable when the part is time-based only),
      `interval_years` (int, nullable when the part is mileage-based only),
      `source_confidence` (Text, value in `{'high','medium','low'}`),
      `source` (Text, value in `{'manual','gemini','manual_override'}`).
    - Composite PK on `(marke, komercinis_pav, year_band_start,
      year_band_end, part_id)`.
    - The seed covers the top-10 brands by Lithuanian fleet share
      (Toyota, VW, Skoda, Renault, Ford, BMW, Mercedes, Audi, Honda, Nissan)
      × ≥3 distinct year-bands per (brand, model) × all 15 parts. Total seed
      rows ≥ 400.
    - `(year_band_start, year_band_end)` are **inclusive on both sides**.
      The implementer is expected to use 5-year bands (e.g.
      `(2010, 2014)`, `(2015, 2019)`, `(2020, 2024)`) but the schema does
      not enforce a fixed band width.
    - Seeded `interval_km` / `interval_years` values are plausible per
      publicly available service schedules (e.g. timing belt 80k–120k km,
      oil change ~15k km, brake pads ~50k km). Implementer hand-curates;
      reviewer spot-checks ≥5 entries against publicly cited schedules.
    - Migration is reversible: `alembic downgrade -1` DELETEs the seeded
      rows and DROPs the table; `alembic upgrade head && alembic
      downgrade -1 && alembic upgrade head` produces the same final row
      count and the same row contents (deterministic seed).

- **REQ-3**: WHEN the same Alembic migration is applied, THE SYSTEM SHALL
  create the `parts_demand_estimate` table sized for one row per
  `(snapshot_date, marke, komercinis_pav, region_code, part_id)` tuple.
  - **Acceptance**:
    - Columns: `snapshot_date` (date), `marke` (Text), `komercinis_pav`
      (Text), `region_code` (Text — the existing `APSKRITIS` code,
      e.g. `'VIL'`), `part_id` (int FK → `parts_catalog.id`),
      `eligible_now` (int), `projected_3mo` (int), `projected_6mo` (int),
      `projected_12mo` (int), `mean_age_years` (float, nullable),
      `mean_mileage_km` (float, nullable), `confidence_lower` (int),
      `confidence_upper` (int).
    - PK is the 5-tuple `(snapshot_date, marke, komercinis_pav,
      region_code, part_id)`.
    - Indexes shipped: `(snapshot_date, part_id)`,
      `(snapshot_date, region_code, part_id)`,
      `(snapshot_date, marke, part_id)`. No additional speculative indexes.
    - The migration is **HUMAN-GATED** per CLAUDE.md autonomous-loop policy
      — orchestrator surfaces `alembic upgrade head` and does NOT auto-run it.

### Service layer & Celery refresh

- **REQ-4**: WHEN `compute_parts_demand_estimate(snapshot_date)` is invoked,
  THE SYSTEM SHALL emit one row per
  `(snapshot_date, marke, komercinis_pav, region_code, part_id)` tuple via a
  deterministic SQL aggregation joining `vehicle_snapshots` × `service_schedule`
  × `parts_catalog`.
  - **Acceptance**:
    - Implementation is a pure SQL/SQLAlchemy aggregation — no Python loops
      over rows, no per-vehicle calls.
    - For Phase 1, `eligible_now` is computed from the deterministic rule:
      a vehicle is "eligible now" for a part when the latest mileage `RIDA`
      is ≥ the seeded `interval_km` for its `(marke, komercinis_pav,
      year_band)` AND the vehicle's `vehicle_age_years` is ≥ the seeded
      `interval_years`. Time-only parts use the years rule; mileage-only
      parts use the km rule; parts with both must satisfy either. (The
      planner pins the exact SQL in `design.md`.)
    - `projected_3mo`, `projected_6mo`, `projected_12mo` are SET equal to
      `eligible_now` in Phase 1 (placeholder; see Decision #4). The
      columns exist; the values are identical.
    - `confidence_lower = floor(eligible_now * 0.85)`,
      `confidence_upper = ceil(eligible_now * 1.15)` (placeholder ±15%; see
      Decision #5).
    - `mean_age_years` and `mean_mileage_km` are aggregates of the
      eligible-vehicle cohort per row; `NULL` when the cohort is empty.
    - The function is deterministic: re-running it for the same
      `snapshot_date` against an unchanged DB produces byte-identical row
      contents.

- **REQ-5**: WHEN the Celery task `refresh_parts_demand_estimate(snapshot_date)`
  runs, THE SYSTEM SHALL idempotently materialize the result of
  `compute_parts_demand_estimate(snapshot_date)` into `parts_demand_estimate`.
  - **Acceptance**:
    - The task DELETEs all `parts_demand_estimate` rows for the target
      `snapshot_date` before INSERTing — re-running for the same date
      produces the same row count and the same row values (idempotent).
    - The task emits a Logfire span recording total rows produced and wall-
      time duration (per ADR-0011).
    - Lives in `backend/app/modules/parts/tasks.py` and is registered with
      the Celery app the same way existing module tasks are.

- **REQ-6**: WHEN the `data-ingestion-tp` Celery chain finalizes a snapshot,
  THE SYSTEM SHALL trigger `refresh_parts_demand_estimate(snapshot_date)`
  for that snapshot.
  - **Acceptance**:
    - The hook attaches AFTER the existing finalize step (which marks
      `import_log.status='succeeded'` and runs the
      `soft_identity_collision_count` second pass per data-ingestion-tp
      REQ-13). Identifying the right hook point is a planner task; if no
      clean post-finalize hook exists, planner adds one in `design.md` and
      it ships as a task in `tasks.md`.
    - Trigger is via Celery `chain` / `link` (not direct `.delay()` from
      inside another task), so retries and failure isolation are handled
      by the broker.
    - A unit/integration test asserts that ingesting a fixture snapshot
      produces `parts_demand_estimate` rows for that snapshot's date
      after the chain completes.

### REST API

- **REQ-7**: WHEN a client calls `GET /api/v1/parts/catalog`, THE SYSTEM
  SHALL return the parts catalog ordered by `display_order` ASC.
  - **Acceptance**:
    - Response shape: `{"items": [{"id", "code", "name_en", "category",
      "display_order"}, ...]}` with exactly 15 items after the seed migration
      runs.
    - Response is the same regardless of any `parts_demand_estimate` state
      (catalog is independent of snapshots).

- **REQ-8**: WHEN a client calls `GET /api/v1/parts/demand` with optional
  query params `snapshot_date=YYYY-MM-DD&part_id=N&region=CCC&brand=NAME`,
  THE SYSTEM SHALL return matching `parts_demand_estimate` rows.
  - **Acceptance**:
    - When `snapshot_date` is omitted, the latest snapshot is used (per
      `data-ingestion-tp` REQ-11 latest-default contract).
    - When the latest snapshot has no `parts_demand_estimate` rows
      (unrefreshed) OR `import_log` is empty, the endpoint returns 404 with
      body byte-exact `{"detail": "no snapshots ingested yet"}`. **The empty
      check is keyed on `parts_demand_estimate` row presence for the
      resolved `snapshot_date`, not just `import_log` emptiness.**
    - Response body for the non-empty case is `{"snapshot_date":
      "<YYYY-MM-DD>", "items": [<row>, ...]}` where each row contains all
      `parts_demand_estimate` columns plus the joined `parts_catalog.code`
      and `parts_catalog.name_en` for convenience.
    - Filter params combine as AND when multiple are provided.

- **REQ-9**: WHEN a client calls `GET /api/v1/parts/demand/top-by-region`
  with required query param `part_id=N` and optional `snapshot_date`,
  THE SYSTEM SHALL return the top-N regions for that part by total demand desc.
  - **Acceptance**:
    - Default top-N is 10; configurable via `limit=` query param (max 100).
    - Response shape: `{"snapshot_date": "...", "part_id": N, "items":
      [{"region_code", "region_name", "eligible_now",
      "projected_3mo", "projected_6mo", "projected_12mo",
      "confidence_lower", "confidence_upper"}, ...]}`. `region_name` is
      resolved from the `apskritis` lookup table.
    - Empty / unrefreshed → 404 byte-exact `{"detail": "no snapshots
      ingested yet"}` (same contract as REQ-8).
    - Sorted by `eligible_now` desc.

- **REQ-10**: WHEN a client calls `GET /api/v1/parts/demand/top-by-brand`
  with required query param `part_id=N` and optional `snapshot_date` /
  `region` / `limit`, THE SYSTEM SHALL return the top-N
  `(marke, komercinis_pav)` pairs for that part by total demand desc.
  - **Acceptance**:
    - Default top-N is 10; configurable via `limit=` query param (max 100).
    - When `region` is provided, results are filtered to that region first,
      then top-N within it.
    - Response shape: `{"snapshot_date": "...", "part_id": N, "region":
      "<CCC|null>", "items": [{"marke", "komercinis_pav", "eligible_now",
      "projected_3mo", "projected_6mo", "projected_12mo",
      "confidence_lower", "confidence_upper"}, ...]}`.
    - Empty / unrefreshed → 404 byte-exact `{"detail": "no snapshots
      ingested yet"}`.
    - Sorted by `eligible_now` desc.

- **REQ-11**: WHEN a client calls `GET /api/v1/parts/demand/summary` with
  optional `snapshot_date`, THE SYSTEM SHALL return KPI tile data for the
  dashboard.
  - **Acceptance**:
    - Response shape: `{"snapshot_date": "...", "total_fleet_count": <int>,
      "total_vehicles_overdue": <int>, "top_part": {"part_id", "code",
      "name_en", "count"}, "top_region": {"region_code", "region_name",
      "count"}}`.
    - `total_fleet_count` is the row count of `vehicle_snapshots` for the
      resolved `snapshot_date`.
    - `total_vehicles_overdue` is the count of distinct vehicles
      (per `(snapshot_date, marke, komercinis_pav, region_code)` grouping
      rolled up to a vehicle estimate) eligible for ≥1 part — planner pins
      the exact aggregation in `design.md`.
    - `top_part` is the part with the maximum sum of `eligible_now` across
      the snapshot. `top_region` is the region with the maximum sum of
      `eligible_now`.
    - Empty / unrefreshed → 404 byte-exact `{"detail": "no snapshots
      ingested yet"}`.

### Frontend

- **REQ-12**: WHEN a user navigates to `/parts-forecast`, THE SYSTEM SHALL
  render the Phase-1 dashboard with one graph per row at full container
  width (per ADR-0027) plus the KPI row.
  - **Acceptance**:
    - Layout from top to bottom: (1) KPI row of 4 tiles
      (Total fleet · Vehicles overdue · Top demand part · Top demand region),
      (2) Top 15 parts by demand — horizontal bar chart, ordered desc, each
      bar shows the demand range (CI band) as a secondary visual element,
      (3) Demand by region — Lithuania choropleth or bubble map (reuse the
      `feature-regional-drilldown` map widget if compatible per Decision #7;
      otherwise build a new one — planner judgment), (4) Demand by brand ×
      part — heatmap matrix (top-15 parts × top-10 brands), color-tier
      intensity per cell, (5) AI narrative panel — Phase-4 placeholder card
      reading "AI insights coming in Phase 4".
    - The KPI row is the only multi-column section per ADR-0027 Exemption #1
      (KPI tiles); items 2, 3, 4, 5 are single-column full-width rows.
    - All numeric values use `Intl.NumberFormat("en-US")` +
      `style={{ fontVariantNumeric: "tabular-nums" }}` per CLAUDE.md.
    - All chart colors come from theme tokens via
      `system.token.var("colors.ui.primary")` — no hex literals (CLAUDE.md).
    - All cards wrap in `Card.Root` with `cursor="default"` (charts are
      non-clickable).
    - Confidence bands render with a tooltip "preliminary estimate — full
      forecasting in Phase 3" so the user understands they are
      placeholders.

- **REQ-13**: WHEN the user toggles between 3-month / 6-month / 12-month
  forecast windows on the `/parts-forecast` route, THE SYSTEM SHALL update
  the chart values accordingly.
  - **Acceptance**:
    - The toggle is wired (clicking switches the active selection and
      re-renders with the relevant `projected_*` column).
    - In Phase 1, all three buckets return identical values (the SQL
      aggregation sets all three equal to `eligible_now` per REQ-4); the UI
      visibly reflects the same data across toggles. This is intentional —
      Phase 3 will populate the columns with distinct values and the toggle
      will start to differentiate.

- **REQ-14**: WHEN a user opens the application sidebar, THE SYSTEM SHALL
  expose a `Parts Forecast` link with the `FiTool` icon.
  - **Acceptance**:
    - The link is added in the existing sidebar component (planner pins
      the exact insertion point in `design.md`; `Parts Forecast` sits among
      the other dashboard entries).
    - Icon is `FiTool` from `react-icons/fi`.
    - Active-route highlight matches existing sidebar entries.

### Phase 2 seam

- **REQ-15**: WHEN Phase 2 lands the `lookup_service_schedule` Pydantic AI
  tool (separate spec), THE SYSTEM SHALL allow it to INSERT new
  `service_schedule` rows non-destructively alongside the Phase 1 manual seed.
  - **Acceptance**:
    - The `service_schedule.source` column accepts the
      `Literal["manual", "gemini", "manual_override"]` enum (Text + app-layer
      whitelist; same pattern as `vehicle_age_years_source` in
      `vehicle-age-fallback`). No Postgres ENUM type — application enforces
      the whitelist.
    - The composite PK `(marke, komercinis_pav, year_band_start,
      year_band_end, part_id)` does NOT include `source`, which means
      Phase 2 cannot INSERT a duplicate `(marke, model, band, part)` tuple
      with `source="gemini"` while a `source="manual"` row already exists
      for the same key. The Phase 2 spec will define the UPSERT precedence
      `manual_override > manual > gemini`. Phase 1's responsibility is
      to leave the schema shape correct — a docstring on `service_schedule`
      records the precedence rule for future implementers.
    - No code path in Phase 1 writes `source != 'manual'` rows; reviewer
      checks this.

### Tests

- **REQ-16**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  parts-demand backend test matrix.
  - **Acceptance**:
    - Per-endpoint happy-path test (×5 endpoints from REQ-7..REQ-11).
    - Per-endpoint empty-DB-404 test asserting body byte-exact
      `{"detail": "no snapshots ingested yet"}` (×5; REQ-7 catalog is
      independent of snapshots and is the exception — its empty-state test
      asserts the seed produces 15 items).
    - Celery idempotency test: running
      `refresh_parts_demand_estimate(snapshot_date)` twice produces
      identical `parts_demand_estimate` row count and identical row values.
    - Service-layer test: `compute_parts_demand_estimate(snapshot_date)`
      against a hand-seeded DB state (≥10 vehicles, ≥3 brands, ≥2 regions)
      produces the expected aggregate counts. Test pins the SQL determinism
      contract from REQ-4.
    - Migration test: `alembic upgrade head && alembic downgrade -1 &&
      alembic upgrade head` produces deterministic row contents in
      `parts_catalog` and `service_schedule` (no row drift across
      cycles).

- **REQ-17**: WHEN `make check-frontend` runs, THE SYSTEM SHALL pass the
  parts-forecast UI test matrix.
  - **Acceptance**:
    - One component test per widget (KPI row, top-15 bars, regional map,
      brand×part heatmap, AI narrative placeholder) — 5 component tests
      total.
    - One route-level integration test mounting `/parts-forecast` with all
      five backend endpoints mocked — asserts all five widgets render
      without error.
    - **No browser-probe / Playwright tests** (CLAUDE.md desktop-only +
      lean-mode; ADR-0002 — browser-level E2E is not a `/loop` gate).

## Non-goals

Phase 1 explicitly does **not** ship any of the following — each lives in a
later phase or a separate spec.

- **Phase 2 — Gemini service-schedule lookup.** The
  `lookup_service_schedule(marke, komercinis_pav, year_band)` Pydantic AI
  tool, multi-temperature ensembling (0.0 + 0.4 per ADR-0029-C), the
  cost-guardrail circuit breaker, and any `service_schedule.source="gemini"`
  rows are all Phase 2.
- **Phase 3 — Real mileage projection.** Annual-km cohort estimation
  (using the `polish-brand-model` avg-mileage-by-reg-year curves), forward-
  projection logic, real confidence bands. Phase 1 ships placeholder
  columns where `projected_3mo == projected_6mo == projected_12mo ==
  eligible_now` and `confidence_lower/upper = eligible_now ± 15%`.
- **Phase 4 — AI narrative panel.** Gemini-summarized dashboard insights.
  Phase 1 renders an empty "Phase 4" placeholder card.
- **Phase 5 — Polish.** Per-region drill-down panel, CSV export,
  "Ask AI about parts" chat shortcut, admin review of low-confidence
  service-schedule entries (which would write to `source="manual_override"`).
- **FilterModal integration.** Wave 3 `global-filters` will retrofit the
  canonical filter modal onto this dashboard; Phase 1's query param surface
  (`region`, `brand`, `model`, `part_id`) is named so that retrofit is
  byte-compatible — but the modal itself does not ship here.
- **Multi-snapshot trend comparison.** Requires multiple snapshots in DB;
  deferred until ingest history is several months long.
- **Per-vehicle endpoints.** AI-1 is fleet-wide aggregate-only; per-VIN
  drill-down is not in scope (and is blocked anyway by the no-stable-PK
  decision in `data-ingestion-tp` decision #4).
- **Mobile / responsive layouts.** CLAUDE.md is desktop-only.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16 + Alembic
  (ADR-0001, ADR-0005). Celery + Redis (ADR-0008, ADR-0009). React 18 +
  Vite + TypeScript + TanStack Router (ADR-0012) + Chakra UI v3
  (ADR-0021) + Recharts. No new dependencies; if planner finds they need
  one, that surfaces as a human-gated step.
- **Module placement**: backend code in `backend/app/modules/parts/` per
  ADR-0003 + ADR-0017; frontend route at
  `frontend/src/routes/_layout/parts-forecast.tsx` + typed query module at
  `frontend/src/lib/parts.ts`; tests at `backend/tests/parts/` and the
  frontend test files colocated next to the components per existing
  convention.
- **Migration safety**: `alembic upgrade head` is HUMAN-GATED per CLAUDE.md
  autonomous-loop policy. Migration must be reversible
  (`alembic downgrade -1`) and re-applicable (REQ-2, REQ-16).
- **Performance**: the Celery refresh task SHOULD complete in ≤5 minutes
  on the local 2.4M-row snapshot. This is a target, not a hard gate;
  reviewer flags >5min as a concern but it does not block ✅.
- **Snapshot defaulting**: every read endpoint defaults to the latest
  snapshot when `snapshot_date` is omitted, per `data-ingestion-tp` REQ-11.
  Empty / unrefreshed paths return 404 byte-exact `{"detail": "no
  snapshots ingested yet"}`.
- **Layout**: every chart row is one graph per row at full container width
  per ADR-0027. KPI tile rows are exempt.
- **UI tokens**: all colors via theme tokens, no hex literals; tabular-nums
  on numeric values; `Card.Root` wrapping every chart with `cursor="default"`
  (CLAUDE.md hard rules).
- **Phase 2 seam**: the `service_schedule.source` column MUST encode the
  `{'manual','gemini','manual_override'}` whitelist (REQ-15), and Phase 1
  MUST NOT write rows with `source != 'manual'`.
- **Gate**: `make check-backend` and `make check-frontend` (per touched
  side of each task's Boundary, ADR-0006) MUST be green before any task
  in `tasks.md` flips to ✅. No browser-probe / Playwright in this gate
  (ADR-0002).

## Open questions

- [ ] None at draft time. ADR-0029 resolved the upstream pattern; the
  user's invocation prompt resolved the seven Phase-1 decisions. The seed
  list itself (specific `interval_km` / `interval_years` values per
  brand × model × year-band × part) is implementer-curated from publicly
  cited service schedules — reviewer spot-checks ≥5 entries per REQ-2,
  but no question is open for the spec author.

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § AI-1 (line 147) — feature backlog source; resolved
  here for Phase 1
- `docs/findings.md` — frozen 69-column schema (rows 1 `MARKE`, 2
  `KOMERCINIS_PAV`, 31 `DEGALAI`, 57 `GAMYBOS_METAI`, 59 `RIDA`, 60
  `PIRM_REG_DATA`, 69 `APSKRITIS`)
- `docs/decisions/0029-parts-demand-estimation-architecture.md` — pinned
  hybrid LLM-as-knowledge-base + deterministic-projection pattern this spec
  is Phase 1 of
- `docs/decisions/0024-ai-agent-stack.md` — Pydantic AI + Vertex AI Gemini
  Pro plumbing (Phase 2 will register `lookup_service_schedule` here; Phase
  1 doesn't touch it)
- `docs/decisions/0027-single-graph-per-row-full-width-on-all-dashboards.md`
  — layout convention enforced by REQ-12
- `docs/decisions/0011-observability.md` — Logfire spans for Celery refresh
  per REQ-5
- `docs/decisions/0003-modular-monolith-layout.md`,
  `docs/decisions/0017-modular-monolith-layout-refinement.md` — module
  shape for `backend/app/modules/parts/`
- `docs/decisions/0008-background-jobs-celery.md`,
  `docs/decisions/0009-cache-redis.md` — Celery + Redis foundation
- `docs/decisions/0012-frontend-routing-tanstack.md` — `/parts-forecast`
  route placement
- `docs/decisions/0021-chakra-ui-v3.md` — UI primitives + theme tokens
- `docs/specs/data-ingestion-tp/spec.md` — REQ-11 latest-snapshot-default
  contract reused by REQ-7..REQ-11 here; the Celery finalize hook from
  REQ-6 attaches to this pipeline
- `docs/specs/vehicle-age-fallback/spec.md` — `vehicle_age_years` /
  `vehicle_age_years_source` derivation consumed by REQ-4's eligibility
  rule
- `docs/specs/polish-brand-model/spec.md` — avg-mileage-by-reg-year curves
  (used in **Phase 3** for projection, **NOT** Phase 1; referenced here so
  the planner doesn't accidentally pull it in early)
- `backend/app/modules/vehicles/models.py` — `VehicleSnapshot` ORM model
  joined by REQ-4

## Change log

- 2026-04-29 — initial draft (17 REQs, 0 open questions). Phase 1 of 5 for
  AI-1: ships the dashboard end-to-end against a manually seeded
  `service_schedule` catalog. Three new tables (`parts_catalog`,
  `service_schedule`, `parts_demand_estimate`), Alembic data migration with
  ≥400-row manual seed, Celery refresh task chained after `data-ingestion-tp`
  finalize, five REST endpoints under `/api/v1/parts/`, and the
  `/parts-forecast` route with KPI row + top-15 bars + regional map +
  brand×part heatmap + Phase-4 narrative placeholder. Zero LLM calls; the
  `service_schedule.source` enum encodes the Phase 2 seam. All seven user-
  pinned decisions from the invocation prompt captured in
  Background § "Pre-resolved decisions". Phase 2 (Gemini lookup), Phase 3
  (real projection), Phase 4 (AI narrative), and Phase 5 (polish) are
  explicitly out of scope.

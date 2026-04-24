# Tasks: AI-1 Parts Demand — Foundation (Phase 1 of 5)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Lean-mode protocol** (per CLAUDE.md memory): reviewer-skip on small / mechanical
  tasks; reviewer-required on T03 (450-row seed correctness) + T05 (eligibility
  SQL) + T13 (route assembly) + T14 (final integration). End-of-spec gate is
  `make check`.

---

## T01 — Scaffold module + ORM models + REQ-1 happy-path failing test

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/__init__.py`, `backend/app/modules/parts/models.py`, `backend/tests/parts/__init__.py`, `backend/tests/parts/test_models_and_seed.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_models_and_seed.py::test_parts_catalog_has_15_seeded_rows -v` — RED (fails because no migration yet); ORM imports succeed; `cd backend && uv run python -c "from app.modules.parts import models; print(models.PartsCatalog.__tablename__)"` prints `parts_catalog`.
- **Description**:
  - **Write failing test FIRST (TDD-red)**: `test_parts_catalog_has_15_seeded_rows` — assert `SELECT COUNT(*) FROM parts_catalog == 15` and `SELECT MIN(display_order), MAX(display_order) == (1, 15)`. Test will RED until T03 lands the migration.
  - Create the `parts` package directory + `__init__.py`.
  - Create `models.py` with three ORM classes bound to `app.core.db.Base`:
    - `PartsCatalog` — `id` (PK, autoincrement), `code` (Text unique), `name_en` (Text), `category` (Text app-whitelist `{'consumable','wear'}` via `Literal` typing), `display_order` (Integer unique).
    - `ServiceSchedule` — composite PK `(marke, komercinis_pav, year_band_start, year_band_end, part_id)`. Columns per design.md data model. `source` defaults to `'manual'`. Class docstring records the `manual_override > manual > gemini` precedence rule for Phase 2 + 5.
    - `PartsDemandEstimate` — composite PK `(snapshot_date, marke, komercinis_pav, region_code, part_id)`. Columns per design.md data model.
  - Add the 3 indexes on `PartsDemandEstimate` via `Index(...)` declarations in `models.py` so `Base.metadata.create_all` builds them for tests.
  - DO NOT touch any other module or write seed data here — that ships in T03.

## T02 — Pydantic schemas for the 5 endpoints

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/schemas.py`, `backend/tests/parts/test_schemas.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_schemas.py -v` — all green
- **Description**:
  - **Write failing test FIRST**: import each schema class and instantiate with example data per REQ-7..REQ-11 response shapes; assert `model_dump()` produces the expected snake_case keys (per the established convention from `lib/regional.ts`).
  - Create `schemas.py` with the 11 Pydantic v2 models from design.md § "File plan / schemas":
    - `PartItem`, `PartsCatalogResponse`
    - `DemandRow`, `DemandResponse` (joins `parts_catalog.code` + `name_en`)
    - `TopByRegionItem`, `TopByRegionResponse` (carries `region_name` from `apskritis.description_en`)
    - `TopByBrandItem`, `TopByBrandResponse`
    - `KpiTopPart`, `KpiTopRegion`, `DemandSummaryResponse`
  - All response envelopes follow `{snapshot_date: date, items: [...]}` shape where applicable; `DemandSummaryResponse` is flat (no items array).
  - Use `Literal` for closed enums (`category`, `source`, `source_confidence`).
  - DO NOT touch routes / services / models in this task.

## T03 — Alembic migration with `parts_catalog` (15) + `service_schedule` (~450) seed [REVIEWER REQUIRED]

- **Status**: ✅ done
- **Boundary**: `backend/alembic/versions/<rev>_parts_demand_foundation.py`, `backend/tests/parts/test_models_and_seed.py`
- **Depends**: T01
- **Accept**: HUMAN-GATED `alembic upgrade head` (orchestrator surfaces, may auto-apply per `feedback_apply_migrations` memory) followed by `cd backend && uv run pytest backend/tests/parts/test_models_and_seed.py -v` — all green. T01's `test_parts_catalog_has_15_seeded_rows` flips RED→GREEN.
- **Description**:
  - **Migration is HUMAN-GATED** per CLAUDE.md autonomous-loop policy + spec REQ-3 acceptance. Orchestrator MUST surface `cd backend && uv run alembic upgrade head` and `cd backend && uv run alembic downgrade -1` before running them; user's memory may auto-permit.
  - Generate revision via `cd backend && uv run alembic revision -m parts_demand_foundation`.
  - **Upgrade**: create the 3 tables + 3 indexes per design.md data model. Bulk-INSERT seed data via `op.bulk_insert(...)` in this order: `parts_catalog` (15 rows), then `service_schedule` (~450 rows). FK from `service_schedule.part_id` → `parts_catalog.id` is satisfied because `parts_catalog` is seeded first.
  - **Downgrade**: `op.execute("DELETE FROM service_schedule")` then `op.execute("DELETE FROM parts_catalog")` then `op.drop_index(...)` × 3 then `op.drop_table(parts_demand_estimate)` then `op.drop_table(service_schedule)` then `op.drop_table(parts_catalog)`.
  - **Determinism**: seed values are hardcoded in the migration body — `parts_catalog` rows use stable `display_order` 1..15, NOT `INSERT...RETURNING id ORDER BY ...`. `service_schedule.part_id` lookups in the migration body resolve via `op.get_bind().execute(select(parts_catalog.c.id).where(parts_catalog.c.code == 'oil_filter')).scalar_one()` style — no Python-dict round-trip that could vary on dict-order.
  - **`parts_catalog` exact 15 rows** (REQ-1 acceptance):
    - `display_order=1`, `code=oil_filter`, `name_en="Oil filter"`, `category=consumable`
    - `display_order=2`, `code=air_filter`, `name_en="Air filter"`, `category=consumable`
    - `display_order=3`, `code=cabin_filter`, `name_en="Cabin filter"`, `category=consumable`
    - `display_order=4`, `code=oil_change`, `name_en="Oil change service"`, `category=consumable`
    - `display_order=5`, `code=brake_pads_front`, `name_en="Brake pads (front)"`, `category=consumable`
    - `display_order=6`, `code=brake_pads_rear`, `name_en="Brake pads (rear)"`, `category=consumable`
    - `display_order=7`, `code=brake_fluid`, `name_en="Brake fluid"`, `category=consumable`
    - `display_order=8`, `code=coolant`, `name_en="Coolant"`, `category=consumable`
    - `display_order=9`, `code=spark_plugs`, `name_en="Spark plugs"`, `category=consumable`
    - `display_order=10`, `code=wiper_blades`, `name_en="Wiper blades"`, `category=consumable`
    - `display_order=11`, `code=timing_belt`, `name_en="Timing belt"`, `category=wear`
    - `display_order=12`, `code=clutch`, `name_en="Clutch"`, `category=wear`
    - `display_order=13`, `code=alternator`, `name_en="Alternator"`, `category=wear`
    - `display_order=14`, `code=water_pump`, `name_en="Water pump"`, `category=wear`
    - `display_order=15`, `code=brake_discs_front`, `name_en="Brake discs (front)"`, `category=wear`
  - **`service_schedule` ≥400 rows** (REQ-2 acceptance):
    - 10 brands × ≥3 year-bands × 15 parts ≥ 450 rows.
    - Brands: `Toyota`, `Volkswagen`, `Skoda`, `Renault`, `Ford`, `BMW`, `Mercedes-Benz`, `Audi`, `Honda`, `Nissan`. Use the actual `MARKE` strings as they appear in `vehicle_snapshots.marke` — implementer queries the DB or `docs/findings.md` to confirm exact spellings.
    - Models: pick 1 representative `KOMERCINIS_PAV` per brand from the publisher's data (e.g. Toyota `COROLLA`, VW `GOLF`, Skoda `OCTAVIA`, Renault `MEGANE`, Ford `FOCUS`, BMW `320`, Mercedes-Benz `C200`, Audi `A4`, Honda `CIVIC`, Nissan `QASHQAI`). One model per brand keeps the seed manageable; Phase 2 (Gemini) will broaden coverage.
    - Year-bands: `(2010, 2014)`, `(2015, 2019)`, `(2020, 2024)` — three bands per (brand, model) per the spec.
    - Plausible interval values per part (cross-check against ≥2 public service schedules — manufacturer manuals, MotorEasy, HaynesPro free-tier, e-myto.lt):
      - oil_filter: 15000 km / NULL
      - air_filter: 30000 km / NULL
      - cabin_filter: 30000 km / 2 years
      - oil_change: 15000 km / 1 year
      - brake_pads_front: 50000 km / NULL
      - brake_pads_rear: 70000 km / NULL
      - brake_fluid: NULL / 2 years
      - coolant: NULL / 5 years
      - spark_plugs: 60000 km / NULL (gasoline only — for diesel-leaning brands set higher or NULL with a comment)
      - wiper_blades: NULL / 1 year
      - timing_belt: 100000 km / 6 years (Toyota / Honda use chains for some models — use 200000 km / 10 years where chain is canonical)
      - clutch: 150000 km / NULL
      - alternator: 200000 km / NULL
      - water_pump: 120000 km / NULL
      - brake_discs_front: 100000 km / NULL
    - **Implementer should NOT blindly copy the table above for every brand**. Spot-vary values by brand reputation: e.g. BMW timing chain ≠ Toyota timing belt; diesel models have higher service intervals than gasoline. Mark uncertain entries with `source_confidence='low'`; mark cross-referenced entries with `'high'`; default `'medium'`.
    - All seed rows use `source='manual'` (REQ-15 — Phase 1 NEVER writes other source values).
  - **Reviewer required**: this task ships the dataset that drives every demand number on the dashboard. Reviewer spot-checks ≥5 random entries against publicly cited service schedules per REQ-2 acceptance + ≥1 entry per brand to catch obviously-wrong values.
  - Add migration determinism test in `test_models_and_seed.py`:
    - `test_alembic_upgrade_downgrade_upgrade_is_deterministic` — runs upgrade/downgrade/upgrade in a test alembic context and asserts row counts + `(code, name_en, category, display_order)` tuples in `parts_catalog` are identical across cycles.
  - DO NOT touch any code outside the migration file + its single test in this task.

## T04 — Empty `service_schedule.source != 'manual'` write-guard test (REQ-15 seam)

- **Status**: ✅ done
- **Boundary**: `backend/tests/parts/test_phase2_seam.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_phase2_seam.py -v` — all green
- **Description**:
  - **Write failing test FIRST**: `test_no_phase1_code_writes_non_manual_source` — assert that across `backend/app/modules/parts/**/*.py`, the literal strings `'gemini'` and `'manual_override'` only appear in (a) docstrings or (b) the `Literal[...]` type annotation in `models.py`/`schemas.py`. Use a simple `pathlib.Path.read_text()` scan + regex.
  - The test pins the spec's REQ-15 seam contract — Phase 1 leaves the schema shape correct but writes no non-`manual` rows.
  - DO NOT touch any production code in this task — purely a guard test.

## T05 — `compute_parts_demand_estimate` SQL aggregation [REVIEWER REQUIRED]

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/services.py`, `backend/tests/parts/test_compute_demand.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_compute_demand.py -v` — all green
- **Description**:
  - **Write failing test FIRST (TDD-red)**: `test_compute_demand_happy_path` — seed a fixture with ≥10 vehicles spanning ≥3 brands (Toyota / VW / Renault) × ≥2 regions (`VIL`, `KAU`), each with `gamybos_metai` placing them in a known year-band; some vehicles' `rida` ≥ `interval_km`, some not; some with `vehicle_age_years` ≥ `interval_years`. Assert resulting `parts_demand_estimate` row counts + `eligible_now` aggregates per `(marke, komercinis_pav, region_code, part_id)` group. Assert `confidence_lower = floor(eligible_now * 0.85)` and `confidence_upper = ceil(eligible_now * 1.15)`. Assert `projected_3mo == projected_6mo == projected_12mo == eligible_now`. Assert `mean_age_years` and `mean_mileage_km` match the cohort means.
  - **Determinism test**: `test_compute_demand_is_deterministic` — run the function twice on unchanged DB; assert row tuples are byte-identical (same row order via `ORDER BY` for comparison stability).
  - Implement `async def compute_parts_demand_estimate(session: AsyncSession, snapshot_date: date) -> int` returning the row count produced. Body is a single SQLAlchemy 2.x async statement (`insert().from_select()`) per the SQL form pinned in design.md. NO Python loops over rows.
  - Use SQLAlchemy core constructs (`select(...).join(...).where(...).group_by(...)`) so the statement is testable / mypy-friendly.
  - **Reviewer required**: the SQL eligibility predicate and the OR/AND semantics are load-bearing — every demand number comes through here. Reviewer verifies (a) the OR vs AND between `interval_km` and `interval_years` matches REQ-4 acceptance, (b) `confidence_lower/upper` use `FLOOR` / `CEIL` not Python `int()` truncation, (c) the function deletes existing rows for the target snapshot_date BEFORE INSERT (idempotency from REQ-5), (d) cohort means use SQL `AVG` not subquery roundtrips.
  - DO NOT touch routes / tasks / migration in this task.

## T06 — Read helpers in services.py for the 5 endpoints

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/services.py`, `backend/tests/parts/test_read_helpers.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_read_helpers.py -v` — all green
- **Description**:
  - **Write failing test FIRST**: per-helper happy-path tests (5 helpers).
  - Implement 5 async read helpers:
    - `list_catalog(session) -> PartsCatalogResponse` — ORDER BY `display_order` ASC; always returns 15 items after T03 seed.
    - `list_demand(session, snapshot_date, *, part_id=None, region=None, brand=None) -> DemandResponse` — JOIN `parts_demand_estimate` + `parts_catalog` for `code` + `name_en`; AND-combine filter params.
    - `top_by_region(session, snapshot_date, *, part_id, limit=10) -> TopByRegionResponse` — sum `eligible_now` GROUP BY `region_code`, JOIN `apskritis` for `description_en` → `region_name`. ORDER BY total DESC LIMIT `limit`.
    - `top_by_brand(session, snapshot_date, *, part_id, region=None, limit=10) -> TopByBrandResponse` — same shape, GROUP BY `(marke, komercinis_pav)`, optional `region` filter.
    - `demand_summary(session, snapshot_date) -> DemandSummaryResponse | None` — returns None when `parts_demand_estimate` is empty for `snapshot_date`. Computes:
      - `total_fleet_count` = `COUNT(*) FROM vehicle_snapshots WHERE snapshot_date = :d`
      - `total_vehicles_overdue` per design.md aggregation (distinct vehicles eligible for ≥1 part, computed via re-running the eligibility join with `COUNT(DISTINCT vs.row_hash)`)
      - `top_part` = `parts_catalog` row with max sum of `eligible_now`
      - `top_region` = `apskritis` row with max sum of `eligible_now`
  - Each helper that reads `parts_demand_estimate` MUST first check existence:
    `SELECT 1 FROM parts_demand_estimate WHERE snapshot_date = :d LIMIT 1` — return None when empty so routes can map to 404. (REQ-8 keys empty-check on `parts_demand_estimate` row presence, NOT `import_log` emptiness.)
  - DO NOT touch routes / tasks in this task.

## T07 — REST routes mounting the 5 endpoints

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/routes.py`, `backend/app/api/main.py`, `backend/tests/parts/test_routes_catalog.py`, `backend/tests/parts/test_routes_demand.py`, `backend/tests/parts/test_routes_top_by_region.py`, `backend/tests/parts/test_routes_top_by_brand.py`, `backend/tests/parts/test_routes_summary.py`
- **Depends**: T02, T06
- **Accept**: `cd backend && uv run pytest backend/tests/parts/ -v -k "test_routes_"` — all 10 tests green (5 happy + 5 empty-DB-404; catalog's empty test is the 15-item seed assertion)
- **Description**:
  - **Write failing tests FIRST**: 1 happy + 1 empty-DB-404 per endpoint = 10 tests. Empty-DB-404 asserts byte-exact `{"detail": "no snapshots ingested yet"}` (REQ-8..REQ-11 acceptance). Catalog's "empty" test asserts `len(items) == 15` since the seed makes catalog independent of snapshots (REQ-7 acceptance).
  - Create `routes.py` with `router = APIRouter(prefix="/parts", tags=["parts"])` + 5 GET handlers per the API contract table in design.md.
  - Each handler:
    - `Depends(current_active_user)` for auth gate (matches existing `vehicles` routes).
    - Calls `vehicles.services.resolve_snapshot_date(session, snapshot_date)` for snapshot defaulting.
    - Calls the matching `services.<helper>` function from T06.
    - Maps `None` returns to `HTTPException(404, "no snapshots ingested yet")` byte-exact.
    - Returns the typed Pydantic response model.
  - `top_by_region` / `top_by_brand` validate `limit <= 100` via `Query(le=100)`.
  - Register the router in `backend/app/api/main.py` next to the other module routers (`api_router.include_router(parts_router)`).
  - DO NOT touch tasks / Celery wiring in this task.

## T08 — Celery refresh task + autodiscovery wiring

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/tasks.py`, `backend/app/core/celery.py`, `backend/tests/parts/test_refresh_task.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_refresh_task.py -v` — all green; `cd backend && uv run python -c "from app.core.celery import celery_app; celery_app.loader.import_default_modules(); print('girena.parts.refresh_demand' in celery_app.tasks)"` prints `True`.
- **Description**:
  - **Write failing test FIRST**: `test_refresh_task_idempotency` — call the task twice for the same `snapshot_date` against a hand-seeded fixture; assert `parts_demand_estimate` row count + row tuples are byte-identical after both runs (REQ-5 acceptance).
  - Implement `tasks.py`:
    ```python
    @celery_app.task(name="girena.parts.refresh_demand")
    def refresh_parts_demand_estimate(snapshot_date: str) -> int:
        ...
    ```
    Body: open an async session via `async_session()`, await `compute_parts_demand_estimate(session, parsed_date)` (which itself DELETEs existing rows for the date BEFORE INSERT), commit, return row count.
    Wrap the whole body in a Logfire span recording `parts.refresh.duration_ms` and `parts.refresh.row_count` (per ADR-0011).
    Snapshot_date is passed as ISO string for JSON-serializability (Celery `task_serializer="json"` per `celery.py`); the task parses it on entry.
  - Modify `backend/app/core/celery.py` autodiscovery list:
    ```python
    celery_app.autodiscover_tasks([
        "app.modules.auth",
        "app.modules.ingestion",
        "app.modules.analytics",
        "app.modules.recommendations",
        "app.modules.parts",  # NEW
    ])
    ```
  - DO NOT modify the ingest CLI in this task — that's T09.

## T09 — Wire ingest finalize → refresh task hook (REQ-6)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/cli.py`, `backend/tests/parts/test_ingest_chain_hook.py`
- **Depends**: T08
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_ingest_chain_hook.py -v` — all green; `cd backend && uv run pytest backend/tests/vehicles/ -v` — no regressions in existing ingest tests.
- **Description**:
  - **Write failing test FIRST**: `test_ingest_finalize_dispatches_refresh_task` — patch `app.modules.parts.tasks.refresh_parts_demand_estimate.delay` with a `MagicMock`, run a tiny ingest fixture through the CLI's `_ingest_async`, assert `.delay()` was called once with the snapshot_date as ISO string AFTER `import_log.status='succeeded'` is committed.
  - Modify `_ingest_async` in `cli.py`:
    - After `await cli_module.stream_ingest(session, ...)` returns successfully, dispatch `refresh_parts_demand_estimate.delay(snapshot_date.isoformat())` inside a `try/except Exception` block. Log the exception via `_INGEST_LOGGER.warning("parts refresh dispatch failed: %s", exc)` but do NOT re-raise — a broker outage MUST NOT fail an otherwise-successful ingest.
    - Same handling for the `legacy=True` branch.
  - The `try/except` is documented in a comment quoting design.md "Risk: Celery hook attaches to a CLI-only ingest path".
  - Test seam: `cli.py` imports the task lazily (inside `_ingest_async`) so `unittest.mock.patch` can target the `parts.tasks` module directly.
  - DO NOT touch any other ingest behaviour, services.py, or tasks.py.

## T10 — Frontend `lib/parts.ts` query factories + types

- **Status**: ✅ done
- **Boundary**: `frontend/src/lib/parts.ts`, `frontend/src/lib/parts.test.ts`
- **Depends**: T07
- **Accept**: `cd frontend && npm test -- src/lib/parts.test.ts` — all green; `cd frontend && npx tsc --noEmit` — no errors.
- **Description**:
  - **Write failing test FIRST**: per-factory `queryKey` shape + URL composition tests; assert each factory respects `enabled: false` when required params are missing (e.g. `topByRegionQueryOptions(undefined)` does not fire).
  - Implement `parts.ts` mirroring `lib/regional.ts`:
    - Hand-rolled `fetch` with `credentials: "include"`.
    - Re-import shared sentinels: `AuthUnauthorizedError`, `AuthNetworkError`, `DashboardEmptyError` (alias re-exported as `PartsEmptyError`).
    - 5 typed `queryOptions(...)` factories:
      - `partsCatalogQueryOptions()`
      - `partsDemandQueryOptions(params)`
      - `topByRegionQueryOptions({ part_id, snapshot_date?, limit? })`
      - `topByBrandQueryOptions({ part_id, snapshot_date?, region?, limit? })`
      - `demandSummaryQueryOptions(snapshot_date?)`
    - snake_case wire types matching backend Pydantic verbatim (`PartItem`, `DemandRow`, `TopByRegionItem`, `TopByBrandItem`, `KpiTopPart`, `KpiTopRegion`, response envelopes).
    - 404 response with `{"detail": "no snapshots ingested yet"}` raises `PartsEmptyError`.
  - DO NOT touch components / route files in this task.

## T11 — Widget components (5 components)

- **Status**: ✅ done
- **Boundary**: `frontend/src/components/Parts/PartsKpiTiles.tsx`, `.test.tsx`, `frontend/src/components/Parts/Top15PartsBarChart.tsx`, `.test.tsx`, `frontend/src/components/Parts/PartsRegionalMap.tsx`, `.test.tsx`, `frontend/src/components/Parts/BrandPartHeatmap.tsx`, `.test.tsx`, `frontend/src/components/Parts/AiNarrativePlaceholder.tsx`, `.test.tsx`, `frontend/src/components/Parts/ForecastWindowToggle.tsx`, `.test.tsx`
- **Depends**: T10
- **Accept**: `cd frontend && npm test -- src/components/Parts/` — all 6 component test files green.
- **Description**:
  - **Write failing tests FIRST** (1 per component, TDD-red). Each test asserts (a) component renders given typical props without throwing, (b) frozen UI strings (chart titles, KPI labels) match, (c) numeric values use `Intl.NumberFormat("en-US")` + `style={{ fontVariantNumeric: "tabular-nums" }}` per CLAUDE.md, (d) chart colors come from `system.token.var("colors.ui.primary")` — no hex literals.
  - **`PartsKpiTiles`** — 4 KPI tiles in a `SimpleGrid` (the only multi-column row per ADR-0027 KPI exemption): Total fleet count · Vehicles overdue · Top demand part · Top demand region. Source: `DemandSummaryResponse`. `Card.Root` per tile with `cursor="default"`.
  - **`Top15PartsBarChart`** — Recharts horizontal bar chart, top 15 parts by `eligible_now` desc, each bar shows the `[confidence_lower, confidence_upper]` range as a secondary visual (semi-transparent overlay rect). Source: aggregated client-side from `partsDemandQueryOptions()` rows OR a server-side helper if added; planner's choice — the simplest path is client-side `reduce` over the demand response. Tooltip text "preliminary estimate — full forecasting in Phase 3" per spec REQ-12 acceptance.
  - **`PartsRegionalMap`** — thin wrapper around `<RegionalMap>` from `feature-regional-drilldown`. Builds the `counts: Record<string, number>` map from `parts_demand_estimate` rows summed by `region_code` for the selected `part_id` (or all parts if no filter). If `<RegionalMap>` prop API is incompatible (expects `RegionalCountItem[]`), the wrapper adapts; do NOT modify `<RegionalMap>` itself.
  - **`BrandPartHeatmap`** — Chakra `Grid` matrix, top-15 parts × top-10 brands, color intensity per cell = `eligible_now` value (5-bucket tier scale using `system.token.var("colors.ui.primary")` + opacity). `Card.Root` wrap, `cursor="default"`.
  - **`AiNarrativePlaceholder`** — `Card.Root` with byte-exact body text "AI insights coming in Phase 4" per spec REQ-12 acceptance. No data fetching.
  - **`ForecastWindowToggle`** — controlled tab component emitting `"3mo" | "6mo" | "12mo"`. Renders 3 tabs. In Phase 1 the consumer wires this but all three `projected_*` columns are equal (REQ-13 acceptance); the toggle still functions.
  - All cards: `Card.Root` + `cursor="default"` (charts are non-clickable).
  - DO NOT touch the route file or sidebar in this task.

## T12 — Sidebar entry: `Parts Forecast` with `FiTool` icon (REQ-14)

- **Status**: ✅ done
- **Boundary**: `frontend/src/components/Common/Sidebar.tsx`, `frontend/src/components/Common/Sidebar.test.tsx`
- **Depends**: —
- **Accept**: `cd frontend && npm test -- src/components/Common/Sidebar.test.tsx` — all green; `npx tsc --noEmit` clean.
- **Description**:
  - **Write failing test FIRST**: assert the sidebar renders a `Parts Forecast` link with the `FiTool` icon and `to="/parts-forecast"` href; assert insertion order is between `"Analytics"` and `"Settings"`.
  - Modify `Sidebar.tsx`'s `navItems` array:
    ```ts
    { label: "Parts Forecast", icon: FiTool, to: "/parts-forecast" },
    ```
    inserted between `Analytics` and `Settings`.
  - Add `FiTool` to the `react-icons/fi` import line.
  - Active-route highlight is automatic via the existing `currentPath === item.to` comparison.
  - DO NOT touch any other sidebar concern (AI button, logo block, etc.).

## T13 — Route assembly: `/parts-forecast` page [REVIEWER REQUIRED]

- **Status**: ✅ done
- **Boundary**: `frontend/src/routes/_layout/parts-forecast.tsx`, `frontend/src/routes/_layout/parts-forecast.test.tsx`
- **Depends**: T11, T12
- **Accept**: `cd frontend && npm test -- src/routes/_layout/parts-forecast.test.tsx` — all green; visiting `http://localhost:5173/parts-forecast` (manual smoke) renders all 5 widgets.
- **Description**:
  - **Write failing test FIRST**: route-level integration test mounting `/parts-forecast` with all 5 endpoints mocked. Assert: KPI tiles render the mocked counts; top-15 bar chart renders 15 bars; regional map renders (mocked react-leaflet primitives); brand×part heatmap renders the matrix; AI narrative placeholder renders the byte-exact "AI insights coming in Phase 4" copy. (REQ-17 acceptance.)
  - Implement `parts-forecast.tsx` per ADR-0027 single-graph-per-row + KPI-exemption layout:
    1. KPI row (`PartsKpiTiles` — only multi-column section)
    2. Forecast-window toggle (`ForecastWindowToggle`)
    3. Top 15 parts by demand bar chart (`Top15PartsBarChart`) — full-width
    4. Demand by region map (`PartsRegionalMap`) — full-width
    5. Demand by brand × part heatmap (`BrandPartHeatmap`) — full-width
    6. AI narrative placeholder (`AiNarrativePlaceholder`) — full-width
  - Pointer-gate via `/snapshots/latest` query (existing `lib/dashboard.ts` helper) — 404 yields the byte-exact empty-state copy WITHOUT firing the 5 `/api/v1/parts/*` queries (mirrors `routes/_layout/regional.tsx` shape).
  - Aggregate loading state: any pending widget query → single `Spinner` with `aria-label="Loading parts forecast data"`.
  - Aggregate error state: any failed widget query → byte-exact alert `Failed to load parts forecast data.` + Retry button. Retry invalidates a shared `partsQueryKeyPrefix` so all queries refetch in one shot.
  - Window toggle wires to a local `useState<"3mo" | "6mo" | "12mo">("3mo")`. Bar chart + heatmap consume the matching `projected_*` column from the demand response. (Phase 1: all three are equal.)
  - **Reviewer required**: route assembly is the integration point — reviewer verifies (a) ADR-0027 layout strictly applied, (b) Card.Root + cursor="default" on every chart card, (c) tabular-nums on every numeric KPI, (d) no hex color literals, (e) empty-state copy + 404-pointer-gate matches the regional.tsx precedent.
  - DO NOT touch widgets / sidebar / lib in this task.

## T14 — End-to-end integration test covering all REQs

- **Status**: ✅ done
- **Boundary**: `backend/tests/parts/test_e2e_phase1.py`, `frontend/src/routes/_layout/parts-forecast.test.tsx`
- **Depends**: T13
- **Accept**: `cd backend && uv run pytest backend/tests/parts/ -v` — all 14+ test files green; `cd frontend && npm test -- src/components/Parts src/routes/_layout/parts-forecast.test.tsx src/lib/parts.test.ts src/components/Common/Sidebar.test.tsx` — all green; `make check` — full backend + frontend gate green.
- **Description**:
  - **Write failing test FIRST**: `test_phase1_full_pipeline_e2e` — single backend integration test that:
    1. Seeds a 50-vehicle / 4-brand / 3-region fixture into `vehicle_snapshots` for `snapshot_date=2026-04-01`.
    2. Triggers `compute_parts_demand_estimate` (or invokes the Celery task body synchronously via `.apply()` to avoid broker dep).
    3. Hits all 5 endpoints with `httpx.AsyncClient`:
       - `GET /api/v1/parts/catalog` → 200, 15 items.
       - `GET /api/v1/parts/demand` → 200, items with `code` + `name_en` joined.
       - `GET /api/v1/parts/demand/top-by-region?part_id=1` → 200, sorted by `eligible_now` desc.
       - `GET /api/v1/parts/demand/top-by-brand?part_id=1` → 200, sorted by `eligible_now` desc.
       - `GET /api/v1/parts/demand/summary` → 200, all 4 KPI fields populated.
    4. Asserts the snapshot-default + 404 contracts: a 2nd test invocation with `parts_demand_estimate` truncated returns 404 byte-exact `{"detail": "no snapshots ingested yet"}` from each endpoint EXCEPT `/catalog`.
  - Augment the route-level frontend test from T13 to additionally exercise the 3/6/12-month toggle (REQ-13): assert clicking "6mo" and "12mo" tabs re-renders the bar chart with the corresponding `projected_*` column (which in Phase 1 is identical to `eligible_now`, but the wire-up must work).
  - **Final gate**: `make check` (full ruff + format + mypy + vulture + deptry + pytest backend; eslint + prettier + tsc + knip + vitest frontend) — green per CLAUDE.md gate contract. NO browser-probe per CLAUDE.md desktop-only + lean-mode + ADR-0002.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty — reviewer to spot-check ≥5 service_schedule entries against publicly cited service schedules per REQ-2 acceptance)

### T04 notes

- (empty)

### T05 notes

- (empty — reviewer to verify SQL eligibility predicate semantics per REQ-4 acceptance)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty)

### T09 notes

- (empty)

### T10 notes

- (empty)

### T11 notes

- (empty)

### T12 notes

- (empty)

### T13 notes

- (empty — reviewer to verify ADR-0027 layout + CLAUDE.md UI hard rules per REQ-12 acceptance)

### T14 notes

- (empty)

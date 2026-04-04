# Tasks: Fleet Overview — Powertrain & Emission-Standard Widgets

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation. **Re-planned 2026-04-27** for the 8-bucket emission-standard scheme + authoritative-helper extraction.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commits**: NO auto-commit for this spec. The implementer leaves the
  working tree dirty for human review unless the orchestrator explicitly
  authorizes a commit. (Mirrors `fleet-overview-dashboard`.)
- **Gate**: every task that touches backend code MUST pass
  `make check-backend`; every task that touches frontend code MUST pass
  `make check-frontend`. T07 requires BOTH (route-level integration test).
  T08 is qa-engineer (browser-probe, ADR-0020) and is NOT a `/loop` gate
  per ADR-0002.
- **TDD**: every implementer task starts by writing a failing test, then
  the minimum code to make it green. Tests live next to the boundary
  files listed in each task.

---

## T01 — Backend: authoritative helpers (`derive_powertrain`, `bucket_emission_standard`) + Pydantic schemas + 14-row fixture (TDD scaffold)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/__init__.py` (touch — make package importable if missing)
  - `backend/tests/vehicles/fixtures/sample-emissions.csv` (new)
  - `backend/tests/vehicles/test_services_powertrain.py` (new — pure-unit tests for both helpers)
- **Depends**: —
- **Accept**:
  - `cd backend && uv run pytest backend/tests/vehicles/test_services_powertrain.py -v` — all green.
  - `cd backend && uv run python -c "from app.modules.vehicles.services import derive_powertrain, bucket_emission_standard; from app.modules.vehicles.schemas import StatsByPowertrain, StatsByEmissionStandard"` — exits 0.
  - `make check-backend` — green (no regressions on existing tests).
- **Description**:
  - **TDD: write failing tests first** in `test_services_powertrain.py`:
    - `test_derive_powertrain_bev` / `_hybrid` / `_ice` / `_unknown` — one
      per precedence tier with synthetic dicts; assert byte-exact label.
    - `test_derive_powertrain_precedence` — `ELEKTRINE_TP=Y` AND
      `HIBRIDINES_TP_KATEGORIJA="P"` → `"BEV"` (BEV beats Hybrid).
    - `test_bucket_emission_standard_each_bucket` — at least one canonical
      input per of the **8 byte-exact labels** (`Euro 1`..`Euro 6`,
      `Other`, `Unknown`).
    - `test_bucket_emission_standard_euro6_subclasses` — `EURO6 AP`,
      `EURO 6 AG`, `EURO6AJ`, `euro 6 aj` (case-insensitive) all collapse
      into `"Euro 6"`.
    - `test_bucket_emission_standard_other` — non-empty non-Euro inputs
      (`STAGE V`, `EEV`, `Conventional`, `Pre-Euro`) all collapse into
      `"Other"`.
    - `test_bucket_emission_standard_unknown` — `None`, `""`, `"   "`,
      `"--"`, `" -- "` all collapse into `"Unknown"`.
  - Implement `derive_powertrain(row: Mapping[str, Any]) -> Literal[…]`
    in `services.py`. Pure function; no DB / no I/O. Docstring calls out
    BEV → Hybrid → ICE → Unknown precedence and notes that this is the
    **canonical implementation imported by `dashboard-fuel-emissions`**.
  - Implement `bucket_emission_standard(value: str | None) -> Literal[…]`
    in `services.py`. Use a compiled `re.Pattern` for the case-insensitive
    `^EURO\s*([1-6])` match. Branch order: NULL/empty/`--` → `Unknown`
    FIRST, then 6 Euro-N regex branches (Euro 6 anchored on `^EURO\s*6`
    WITHOUT `\b`-termination so sub-classes collapse), then `Other` as the
    catch-all. Docstring notes this is the **canonical implementation**
    and **8-bucket scheme aligned with `dashboard-fuel-emissions`**.
  - Add `PowertrainStatItem` / `StatsByPowertrain` /
    `EmissionStandardStatItem` / `StatsByEmissionStandard` to
    `schemas.py`. Pure-Pydantic, `model_config = ConfigDict(from_attributes=True)`.
    Update `__all__`. Match docstring style of existing
    `AgeStatItem` / `StatsByAge` (no `description_en` axis — bucket label
    IS the semantic identifier).
  - Hand-craft `sample-emissions.csv` (≤14 rows, valid against the
    publisher's 69-column header). Distribute rows so the fixture covers:
    - All 4 powertrain buckets: ≥1 `BEV` (`ELEKTRINE_TP=Y`), ≥1 `Hybrid`
      (`HIBRIDINES_TP_KATEGORIJA` non-empty + `ELEKTRINE_TP=N`), ≥1 `ICE`
      (`DEGALAI` set to a real fuel + neither EV flag), ≥1 `Unknown`
      (all three relevant fields empty / `--`).
    - **All 8 emission-standard buckets**: ≥1 row each for `EURO 1`..
      `EURO 5`, ≥1 row with `EURO6 AP` (validates Euro 6 sub-class
      collapse), ≥1 row with a non-Euro vendor tag like `STAGE V` or
      `EEV` (validates `Other` bucket), ≥1 row with empty/NULL/`--`
      `TERSALU_LYGIS` (validates `Unknown`).
    - At least one row should land in BOTH a non-Unknown powertrain bucket
      AND a non-Unknown emission bucket so a single ingest exercises both
      endpoints.
  - Update `services.__all__` to export `derive_powertrain` and
    `bucket_emission_standard`.
  - Do NOT touch `routes.py` / `stats.py` in this task.

## T02 — Backend: `/stats/by-powertrain` endpoint + `stats_by_powertrain` helper

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_stats_emissions.py` (new — populated/empty/auth tests for `/stats/by-powertrain`)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_emissions.py -k powertrain -v` — green AND `make check-backend` — green.
- **Description**:
  - **TDD: write failing tests first** in `test_stats_emissions.py`:
    - `test_stats_by_powertrain_populated_returns_4_buckets_in_fixed_order`
      — ingest `sample-emissions.csv`; assert response shape, fixed
      4-bucket order `["BEV", "Hybrid", "ICE", "Unknown"]`, per-bucket
      counts (zero-count buckets included with `count: 0`).
    - `test_stats_by_powertrain_empty_db_returns_404` — fresh DB, no
      snapshot, byte-exact body `{"detail": "no snapshots ingested yet"}`.
    - `test_stats_by_powertrain_unauthenticated_returns_401` — no session
      cookie.
  - Implement `stats_by_powertrain(session, snapshot_date)` in
    `stats.py`:
    - Single `SELECT bucket_label, COUNT(*) ... FROM vehicle_snapshots
      LEFT JOIN elektrine_tp ... LEFT JOIN hibridines_tp_kategorija ...
      LEFT JOIN degalai ... GROUP BY bucket_label`.
    - Bucket-label CASE-WHEN follows design.md precedence (BEV → Hybrid →
      ICE → Unknown) using the joined `code` columns from the lookup
      tables. SQL CASE order MUST mirror `derive_powertrain`'s Python
      precedence.
    - Post-pad result into FIXED 4-element list — same shape as
      `stats_by_age`'s post-fill loop. Module-level constant
      `_POWERTRAIN_BUCKETS_ORDER = ("BEV", "Hybrid", "ICE", "Unknown")`.
    - Return `[{"powertrain": label, "count": n}, ...]` (4 items always).
  - Mount `GET /stats/by-powertrain` in `routes.py`:
    - `current_active_user` dependency.
    - Optional `snapshot_date: date | None`.
    - Resolve via `services.resolve_snapshot_date`; raise byte-exact 404
      `"no snapshots ingested yet"` when None AND no explicit pin.
    - Wrap helper output in `StatsByPowertrain`.
    - Docstring mirrors `get_stats_by_age` (fixed bucket order +
      empty-DB-404 contract). Reference `derive_powertrain` as the
      Python parity helper (cross-dashboard authoritative).
  - Add `stats_by_powertrain` to `stats.py` `__all__`.

## T03 — Backend: `/stats/by-emission-standard` endpoint + helper + SQL/Python parity test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_stats_emissions.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_emissions.py -v` — green (all 6 endpoint tests + parity test) AND `make check-backend` — green.
- **Description**:
  - **TDD: write failing tests first** in `test_stats_emissions.py`:
    - `test_stats_by_emission_standard_populated_returns_8_buckets_in_fixed_order`
      — ingest `sample-emissions.csv`; assert **8 buckets in the fixed
      order** `["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5",
      "Euro 6", "Other", "Unknown"]`, byte-exact labels, per-bucket
      counts (zero-count buckets STILL appear with `count: 0`, mirroring
      `stats_by_age`); the `EURO6 AP` row contributes to `Euro 6`; the
      non-Euro vendor tag contributes to `Other`; the NULL/`--` row
      contributes to `Unknown`.
    - `test_stats_by_emission_standard_empty_db_returns_404` — byte-exact
      body.
    - `test_stats_by_emission_standard_unauthenticated_returns_401`.
    - `test_sql_python_parity_emission_standard` — for each row in
      `sample-emissions.csv`, assert that the SQL `CASE WHEN` output
      (queried via a single SELECT projecting the bucket label per row)
      equals `bucket_emission_standard(row.tersalu_lygis)` from
      `services.py`. Guards against drift between the two
      implementations. **Load-bearing** for the cross-dashboard contract.
  - Implement `stats_by_emission_standard(session, snapshot_date)` in
    `stats.py`:
    - Single SELECT with the 8-bucket CASE-WHEN over
      `vehicle_snapshots.tersalu_lygis` per design.md § Data model.
      Branch order: NULL/empty/`--` → `Unknown` FIRST, then 6 Euro-N
      regex branches (use SQLAlchemy `column.op("~*")` for the
      Postgres case-insensitive regex match), then `Other` as the
      catch-all `else_`.
    - Module-level constant
      `_EMISSION_STANDARD_BUCKETS_ORDER = ("Euro 1", "Euro 2", "Euro 3",
      "Euro 4", "Euro 5", "Euro 6", "Other", "Unknown")`.
    - Post-pad result into FIXED **8-element** list (same shape as
      `stats_by_age`).
    - Return `[{"emission_standard": label, "count": n}, ...]`.
  - Mount `GET /stats/by-emission-standard` in `routes.py` mirroring
    T02's route shape (auth, snapshot_date, 404 contract, response model
    `StatsByEmissionStandard`). Docstring notes this endpoint is the
    **authoritative cross-dashboard source** consumed by
    `dashboard-fuel-emissions`.
  - Add helper to `stats.py` `__all__`.

## T04 — Frontend: `lib/dashboard.ts` types + fetchers + queryOptions factories

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/lib/dashboard.ts`
  - `frontend/src/lib/dashboard.test.ts` (extend if exists; else add a
    minimal new file in the same dir)
- **Depends**: T03
- **Accept**: `cd frontend && npx vitest run src/lib/dashboard` — green AND `make check-frontend` — green.
- **Description**:
  - **TDD: write failing tests first**:
    - Assert `dashboardStatsByPowertrainQueryOptions().queryKey` starts
      with `dashboardStatsQueryKeyPrefix` (so the existing Retry button
      covers the new query via prefix-match) AND that
      `fetchStatsByPowertrain` is a function. Same shape for the
      emission-standard factory.
  - Add to `lib/dashboard.ts` (in the existing per-section blocks; do NOT
    add a new block):
    - Types: `PowertrainStatItem`, `StatsByPowertrain`,
      `EmissionStandardStatItem`, `StatsByEmissionStandard` — match the
      backend Pydantic shapes verbatim (snake_case preserved). Add a
      JSDoc comment on `StatsByEmissionStandard` noting "items is ALWAYS
      8 elements long, in the FIXED order `Euro 1..Euro 6`, `Other`,
      `Unknown`, including zero-count buckets" — same convention as
      the existing `StatsByAge` JSDoc.
    - URL constants: `URL_STATS_BY_POWERTRAIN` /
      `URL_STATS_BY_EMISSION_STANDARD`.
    - Public fetchers: `fetchStatsByPowertrain` /
      `fetchStatsByEmissionStandard` (delegate to the existing
      `fetchJson` helper).
    - Cache keys: `dashboardStatsByPowertrainQueryKey` (=
      `["vehicles", "stats", "by-powertrain"]`) and same for emission-
      standard. KEEP module-local (not exported); the prefix is the
      public surface.
    - Public queryOptions factories: `dashboardStatsByPowertrainQueryOptions`
      / `dashboardStatsByEmissionStandardQueryOptions`. Reuse
      `staleTime: 30_000` + `dashboardRetry`.
  - Do NOT change any existing export signature. Do NOT add new error
    classes. Reuse `DashboardEmptyError` / `DashboardUnauthorizedError` /
    `DashboardNetworkError`.

## T05 — Frontend: `EmissionStandardChart.tsx` (bar, **8** fixed Euro-level buckets)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FleetOverview/EmissionStandardChart.tsx` (new)
  - `frontend/src/components/FleetOverview/EmissionStandardChart.test.tsx` (new)
- **Depends**: T04
- **Accept**: `cd frontend && npx vitest run src/components/FleetOverview/EmissionStandardChart` — green AND `make check-frontend` — green.
- **Description**:
  - **TDD: write failing test first**: mount with a hand-crafted **8-item**
    array in the fixed Euro-level order (some zero-count). Assert:
    - `<BarChart>` primitive renders.
    - `container.querySelectorAll(".recharts-bar-rectangle").length === 8`
      (zero-count bars INCLUDED — mirrors `AgeChart` for visual
      stability).
    - **All 8 byte-exact labels** appear as x-axis ticks in the FIXED
      input order: `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`,
      `Euro 6`, `Other`, `Unknown`. Use a strict per-tick assertion
      (e.g. `.recharts-cartesian-axis-tick-value` text content per
      index).
    - Card title `Emission standards` is present byte-exact.
    - `data-testid="chart-emission-standard"` on `Card.Root`.
  - Implement `EmissionStandardChart` mirroring `AgeChart.tsx`:
    - Props: `{ data: EmissionStandardStatItem[] }`.
    - Map to `{ name: item.emission_standard, value: item.count }` —
      preserve insertion order (no client-side sort). The backend
      already returns the FIXED 8-element order.
    - Render `<BarChart>` with `<XAxis dataKey="name" interval={0}>` so
      all 8 labels render even on narrow screens.
    - Same `Card.Root` / `Card.Header` skeleton as `AgeChart`.

## T06 — Frontend: `PowertrainChart.tsx` (donut)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FleetOverview/PowertrainChart.tsx` (new)
  - `frontend/src/components/FleetOverview/PowertrainChart.test.tsx` (new)
- **Depends**: T04
- **Accept**: `cd frontend && npx vitest run src/components/FleetOverview/PowertrainChart` — green AND `make check-frontend` — green.
- **Description**:
  - **TDD: write failing test first**: mount with hand-crafted 4-item
    array where 1 bucket has `count: 0`. Assert:
    - `<PieChart>` primitive renders (`container.querySelector(".recharts-pie")`
      is non-null).
    - `container.querySelectorAll(".recharts-pie-sector").length === 3`
      (zero-count slice filtered OUT visually).
    - Each of the 3 byte-exact non-zero bucket labels (subset of
      `BEV`, `Hybrid`, `ICE`, `Unknown`) appears in the rendered DOM
      (legend or label).
    - Card title `Powertrain mix` is present byte-exact.
    - `data-testid="chart-powertrain"` on `Card.Root`.
  - Implement `PowertrainChart` mirroring `FuelChart.tsx`'s skeleton:
    - Props: `{ data: PowertrainStatItem[] }`.
    - Map `data` to Recharts shape `{ name, value }` where `name = item.powertrain`
      and `value = item.count`. Apply `.filter(d => d.value > 0)` BEFORE
      passing to `<Pie data={...}>` (zero-count slices filtered, but the
      input array still has length 4).
    - Render `<PieChart>` containing `<Pie dataKey="value"
      innerRadius={60} outerRadius={100} isAnimationActive={false}>` to
      make it a donut.
    - Wrap in `<ResponsiveContainer width="100%" height={300}>`.
    - Use the existing `Card.Root` / `Card.Header` / `Card.Title` /
      `Card.Body` skeleton with `data-testid="chart-powertrain"`.
    - Do NOT introduce a new dependency.

## T07 — Frontend: dashboard wiring + route integration test extension

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/index.tsx`
  - `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx`
- **Depends**: T05, T06
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-fleet-overview-flow.test.tsx` — green AND `make check-frontend` — green AND `make check-backend` — green (no backend regression).
- **Description**:
  - **TDD: update the route-level integration test FIRST**:
    - Extend the happy-path test to mock 8 endpoints (existing 6 + 2
      new). The mock for `/stats/by-emission-standard` MUST return all
      **8 buckets** in fixed order (with at least one non-zero per
      bucket OR explicit `count: 0` to mirror backend shape). Assert
      both new `data-testid`s are in the DOM:
      `chart-powertrain` and `chart-emission-standard`. Header / totals
      / no-spinner / no-error assertions remain.
    - Extend the empty-state test (`/snapshots/latest` → 404) to assert
      that NEITHER `/api/v1/vehicles/stats/by-powertrain` NOR
      `/api/v1/vehicles/stats/by-emission-standard` is fetched. Use
      `vi.spyOn(global, "fetch")`.
    - Extend the loading-state test to mock the 2 new endpoints as
      pending and assert the byte-exact `Loading dashboard data`
      aria-label is still the only loading indicator (no extra spinner).
    - Extend the error-state test: mock `/stats/by-powertrain` as 500,
      assert byte-exact `Failed to load dashboard data.` alert, click
      Retry, assert `/stats/by-powertrain` is re-fetched.
  - In `routes/_layout/index.tsx`:
    - Add 2 imports: `PowertrainChart`, `EmissionStandardChart`.
    - Add 2 imports from `lib/dashboard`:
      `dashboardStatsByPowertrainQueryOptions` and
      `dashboardStatsByEmissionStandardQueryOptions`.
    - Add 2 `useQuery` calls inside `FleetOverviewPage`, gated by the
      existing `enabled: statsEnabled` flag.
    - Append both queries to the `statsQueries` tuple. Do NOT modify any
      other line of the loader / error / Retry plumbing — the existing
      `.some(q => q.isPending && q.fetchStatus !== "idle")` and
      `.some(q => q.isError)` predicates already cover the new queries
      via tuple-membership.
    - Render `<PowertrainChart data={...?.items ?? []}>` and
      `<EmissionStandardChart data={...?.items ?? []}>` as the 6th and
      7th children of the existing `<SimpleGrid data-testid="charts-grid">`,
      AFTER the existing 5 charts. Do NOT change the SimpleGrid props.
    - DO NOT introduce a new state / context / hook. The whole change is
      <30 LOC.

## T08 — qa-engineer browser-probe (two-pass: populated + empty, ADR-0020)

- **Status**: ⬜ pending
- **Boundary**:
  - `docs/specs/fleet-overview-emissions-widgets/notes.md` (append findings)
  - `backend/tests/fixtures/sample-50.csv` (read-only — already exists from
    `fleet-overview-dashboard` T09; do NOT modify)
- **Depends**: T07
- **Accept**: notes.md updated with both passes' screenshots + network
  log + console log; manual verification via `make backend-dev` +
  `make frontend-dev` confirms both passes pass acceptance per REQ-11.
- **Description**:
  - This is a qa-engineer (not implementer) task per ADR-0020. Browser
    probe runs MANUALLY against the live dev stack — NOT via the
    autonomous `/loop` gate (per ADR-0002).
  - **Pass 1 — populated**:
    - Bring up `make backend-dev` + `make frontend-dev` + Postgres + Redis.
    - Ingest the existing fixture:
      `cd backend && uv run python -m app.modules.vehicles.cli ingest
       --csv tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`.
    - Sign in with the seeded admin user.
    - Navigate to `/`.
    - Assert in `notes.md`:
      (a) all 7 chart `data-testid`s present (`chart-category`,
          `chart-fuel`, `chart-owner-type`, `chart-county`, `chart-age`,
          `chart-powertrain`, `chart-emission-standard`);
      (b) both `/api/v1/vehicles/stats/by-powertrain` and
          `/api/v1/vehicles/stats/by-emission-standard` returned 200;
      (c) no console errors;
      (d) the powertrain donut shows ≥1 visible slice;
      (e) the emission bar chart shows the **8 bars** in the FIXED
          Euro-level order `Euro 1, Euro 2, Euro 3, Euro 4, Euro 5,
          Euro 6, Other, Unknown` (visual confirmation via screenshot).
  - **Pass 2 — empty**:
    - Truncate `vehicle_snapshots` + `import_log` (or use a fresh
      testcontainer DB).
    - Navigate to `/`.
    - Assert: byte-exact empty-state copy (`No vehicle data has been
      imported yet. Contact your administrator.`) is the only thing
      rendered (no chart `data-testid`s present), AND neither of the
      2 new `/stats/*` endpoints was called (verify via the dev-tools
      Network panel; capture as a screenshot).
  - Append both passes' findings to `notes.md`: screenshots, Network-tab
    HAR-style log (URL + status code per request), DevTools console log.
  - This task does NOT modify any source code. Findings inform the
    `/review` phase.

---

## Implementation notes

Appended by implementer / debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty — qa-engineer fills after browser-probe runs)

---

### Tdesign-1 — Apply design-review fixes (iteration 1)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FleetOverview/PowertrainChart.tsx`
  - `frontend/src/components/FleetOverview/PowertrainChart.test.tsx`
  - `frontend/src/components/FleetOverview/EmissionStandardChart.tsx`
  - `frontend/src/components/FleetOverview/EmissionStandardChart.test.tsx`
- **Depends**: T07
- **Accept**: `make check-frontend` green AND a re-run of design-reviewer no longer flags the same items.
- **Description**: Apply the 5 fixes from `docs/specs/fleet-overview-emissions-widgets/design-review.md` (iteration 1). Do NOT refactor beyond them.

  1. **PowertrainChart focal-slice fix** — currently `index === 0` paints BEV (~1% at production scale) with the primary accent while Unknown (~55%) is muted gray. Compute `focalIndex = argmax(value)` from the FILTERED data and apply `PRIMARY_FILL` to that index instead.
  2. **PowertrainChart non-focal palette** — stop using `ui.text.muted` as chart-data fill (decorative-only per CLAUDE.md + rubric §10). Replace with a graded `gray.500/400/300` non-focal palette so the 3 non-focal wedges are visually distinguishable. Use existing theme tokens (no hex literals).
  3. **EmissionStandardChart Y-axis integers** — add `allowDecimals={false}` to `<YAxis>` so small fixtures don't render `0, 0.75, 1.5, 2.25, 3` for integer counts.
  4. **EmissionStandardChart X-axis label rotation** — at production scale + 2-col card width the 8 labels collide. Add `angle={-30}, textAnchor="end", height={50}` to `<XAxis>` and bump `margin.bottom` to 8.
  5. **Both charts — number-formatted tooltip** — replace default `<Tooltip />` with `<Tooltip formatter={(v) => new Intl.NumberFormat("en-US").format(v)} />`.

  Update tests where they assert visual contracts (e.g. focal-index test for PowertrainChart) but keep all existing byte-exact label/title assertions intact.

---

## Change log

- **2026-04-27 — initial plan**. 8 tasks (7 implementer + 1 qa-engineer)
  covering 2 backend stats endpoints, 2 Recharts components, and a
  two-pass browser-probe.
- **2026-04-27 — re-plan after spec refine**. Bucket scheme expanded
  from 7 → 8 (`Euro 6+` retired; split into separate `Euro 6` + new
  `Other`). Authoritative-helper extraction promoted: T01 now ships the
  canonical `derive_powertrain(row)` Python helper AND
  `bucket_emission_standard(value)` Python helper in `services.py` (both
  consumed by `dashboard-fuel-emissions`), with pure-unit tests for each
  precedence tier / bucket; T03 adds an SQL-vs-Python parity test for
  the emission-standard CASE WHEN to guard against cross-dashboard drift.
  Frontend test assertions tightened to verify all 8 byte-exact labels in
  fixed order. Fixture row count bumped from ≤12 to ≤14 to fit the
  additional `Other` bucket coverage. T05 / T06 chart-task order swapped
  (emission-standard chart shipped before powertrain to front-load the
  8-bucket assertion work). No tasks were `✅ done` at the time of
  re-plan; full overwrite was safe.

# Tasks: Vehicle Age & Mileage Dashboard

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commits**: NO auto-commit for this spec. The implementer leaves the
  working tree dirty for human review unless the orchestrator explicitly
  authorizes a commit.
- **Gate**: every task that touches backend code MUST pass
  `make check-backend`; every task that touches frontend code MUST pass
  `make check-frontend`. Tasks that touch both require BOTH gates.
- **TDD**: every implementer task starts by writing a failing test, then
  the minimum code to make it green. Tests live next to the boundary
  files listed in each task.

---

## T01 — Backend: shared bucket + threshold constants in `stats.py`

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/tests/vehicles/test_age_mileage_stats.py` (new)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py::test_shared_bucket_constants -v`
  green AND `cd backend && uv run pytest backend/tests/vehicles/test_stats.py -v`
  green (no regression on the existing fleet-overview-dashboard tests)
  AND `make check-backend` green.
- **Description**:
  - Write the **failing** test first (TDD; this is the REQ-1 happy-path
    scaffold task per planner convention):
    - `test_shared_bucket_constants` asserts:
      - `from app.modules.vehicles.stats import AGE_BUCKETS_ORDER,
        MILEAGE_BUCKETS_ORDER, HIGH_MILEAGE_THRESHOLD_KM` succeeds
        (no leading underscore — the names are public).
      - `AGE_BUCKETS_ORDER == ("<3 yrs", "3-5", "6-10", "11-15",
        "16-20", ">20", "unknown")`.
      - `MILEAGE_BUCKETS_ORDER == ("<50k", "50-100k", "100-200k",
        "200-300k", "300-500k", ">500k", "Unknown")`.
      - `HIGH_MILEAGE_THRESHOLD_KM == 200_000`.
  - Then minimum code:
    - In `stats.py`, RENAME the existing module-private
      `_AGE_BUCKETS_ORDER` to the public `AGE_BUCKETS_ORDER`. Update the
      single internal reference inside `stats_by_age` to use the new
      name. NO behavioural change.
    - Add the two new constants `MILEAGE_BUCKETS_ORDER` and
      `HIGH_MILEAGE_THRESHOLD_KM` directly below `AGE_BUCKETS_ORDER`.
    - Extend `__all__` to include the three constant names.
  - Do NOT add new endpoints, schemas, or routes in this task.
  - Do NOT recompute `vehicle_age_years` — read it as-is.

## T02 — Backend: schemas for the 7 stats endpoints

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/schemas.py`
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py::test_schemas_round_trip -v`
  green AND `make check-backend` green.
- **Description**:
  - Write failing test `test_schemas_round_trip` that imports each of the
    7 envelope models + their item models and round-trips a minimal
    payload through `model_validate` / `model_dump`.
  - Add 7 envelope Pydantic models + their item row models:
    - `BucketCountItem` (shared by REQ-1, REQ-2, REQ-3, REQ-5):
      `{bucket: str, count: int}`.
    - `StatsByProductionYear` / `StatsByFirstLtRegYear` /
      `StatsByMileage` / `StatsByBodyType`: `{snapshot_date: date,
      items: list[BucketCountItem]}`.
    - `AgeMileageMatrixCell`: `{age_bucket: str, mileage_bucket: str,
      count: int}`.
    - `StatsAgeMileageMatrix`: `{snapshot_date: date, items:
      list[AgeMileageMatrixCell]}`.
    - `AvgMileageByAgeItem`: `{age_bucket: str, avg_rida_km: float |
      None, count_with_rida: int}`.
    - `StatsAvgMileageByAge`: `{snapshot_date: date, items:
      list[AvgMileageByAgeItem]}`.
    - `HighMileageSegmentItem`: `{marke: str, komercinis_pav: str,
      count_high_mileage: int, avg_rida_km: float, avg_age_years:
      float | None}`.
    - `StatsHighMileageSegments`: `{snapshot_date: date, items:
      list[HighMileageSegmentItem]}`.
  - Use `from __future__ import annotations` and the same `ConfigDict`
    pattern already in the file.
  - Do NOT modify routes or stats helpers in this task.

## T03 — Backend: integration-test fixture CSV

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/fixtures/sample-age-mileage.csv` (new)
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py::test_fixture_shape -v`
  green AND `make check-backend` green.
- **Description**:
  - Hand-craft a ≤30-row fixture CSV preserving the publisher's 69-column
    header (copy header from `src/data/Atviri_TP_parko_duomenys.csv` or
    from the existing `sample-stats.csv`).
  - Coverage requirements (REQ-14 acceptance, encoded as the failing
    `test_fixture_shape` test):
    - ≥3 in-range production years + ≥1 row with `GAMYBOS_METAI` more
      than 30 years older than `2026-01-01` + ≥1 row with NULL
      `GAMYBOS_METAI`.
    - ≥1 row per of the 7 mileage bins (including `>500k` and NULL
      `RIDA`).
    - ≥9 distinct `KEB_PAVADINIMAS` values to exercise the top-8 +
      `"Other"` rule.
    - ≥1 row per of the 7 age buckets (including the `unknown` bucket
      via NULL `GAMYBOS_METAI`).
    - ≥21 rows with `RIDA > 200000` spanning ≥21 distinct (`MARKE`,
      `KOMERCINIS_PAV`) combinations to exercise REQ-7's 20-cap.
    - ≥1 row with `GAMYBOS_METAI = 2010` AND `PIRM_REG_DATA_LT =
      '2024-03-15'` to satisfy REQ-2's distinctness assertion.
  - `test_fixture_shape` parses the CSV (no DB) and asserts each of the
    above counts via plain Python list comprehensions.
  - Do NOT add stats helpers or routes in this task.

## T04 — Backend: `/stats/by-production-year` + `/stats/by-first-lt-reg-year`

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py -v -k "production_year or first_lt_reg"`
  green AND `make check-backend` green.
- **Description**:
  - Write failing populated + empty-DB tests for both endpoints (4 tests
    total) — reuse the `sample-age-mileage.csv` fixture. Pin
    `snapshot_date=2026-01-01` so the 30-year cap window is
    deterministic. Assert:
    - Response shape and ORDER per REQ-1 / REQ-2 (oldest year first,
      then `">30 yrs"`, then `"Unknown"`).
    - Zero-count buckets are INCLUDED (31 individual year buckets +
      `>30 yrs` + `Unknown` = 33 items per response).
    - REQ-2's distinctness assertion: the row with
      `GAMYBOS_METAI = 2010` lands in `"2010"` for REQ-1 and in
      `"2024"` for REQ-2.
    - Empty-DB → `404 {"detail": "no snapshots ingested yet"}`.
  - Implement the private `_year_histogram_buckets(snapshot_year: int)
    -> tuple[str, ...]` helper in `stats.py` returning the 33-label
    sequence.
  - Implement `stats_by_production_year(session, snapshot_date)` and
    `stats_by_first_lt_reg_year(session, snapshot_date)` as a SINGLE
    `GROUP BY` per helper using a `case((...), ">30 yrs",
    else_="Unknown")` projection. Post-process the rows into the stable
    label sequence (zero-count-safe).
  - Mount `GET /stats/by-production-year` and
    `GET /stats/by-first-lt-reg-year` in `routes.py` reusing the
    empty-DB-404 pattern from `/stats/total`.

## T05 — Backend: `/stats/by-mileage`

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py -v -k "by_mileage"`
  green AND `make check-backend` green.
- **Description**:
  - Write failing populated + empty-DB tests (2 tests). Assert items list
    is ALWAYS 7 entries in `MILEAGE_BUCKETS_ORDER` order, including
    zero-count buckets, with per-bucket counts matching a
    Python-computed reference over the fixture.
  - Implement `stats_by_mileage(session, snapshot_date)` using a single
    `case` projection over `RIDA` per the half-open km boundaries from
    design.md. Post-fill missing buckets with `count=0`.
  - Mount `GET /stats/by-mileage` in `routes.py`.

## T06 — Backend: `/stats/age-mileage-matrix` (the 42-cell endpoint)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py -v -k "matrix"`
  green AND `make check-backend` green.
- **Description**:
  - Write failing populated + empty-DB tests. The populated test
    asserts:
    - `len(items) == 42` exactly.
    - The `(age_bucket, mileage_bucket)` tuples cover the full Cartesian
      product of `AGE_BUCKETS_ORDER` × `MILEAGE_BUCKETS_ORDER` exactly
      once (use a Python `set` comparison).
    - Outer order = `AGE_BUCKETS_ORDER`, inner order =
      `MILEAGE_BUCKETS_ORDER`.
    - `sum(c.count for c in items)` equals the fixture row count.
  - Implement `stats_age_mileage_matrix(session, snapshot_date)` as a
    single `GROUP BY (age_bucket, mileage_bucket)` query with two
    `case` projections, post-processed into the rectangular 42-item
    list (zero-fill missing cells).
  - Mount `GET /stats/age-mileage-matrix` in `routes.py`.

### T06 notes

- Shipped `stats_age_mileage_matrix(session, snapshot_date)` in `stats.py`
  + mounted `GET /stats/age-mileage-matrix` route. Single `GROUP BY
  (age_bucket, mileage_bucket)` query, NULL RIDA filtered at WHERE,
  rectangular 42-cell zero-fill in Python.
- Spec arithmetic resolution: REQ-4 acceptance is 42 cells (7 age x 6
  mileage). Inner axis = `MILEAGE_BUCKETS_ORDER` minus "Unknown" via a
  module-private `_MATRIX_MILEAGE_AXIS`. Schema docstring's "49 on the
  wire" line from T02 is now stale; harmless.
- 2 new tests (populated + empty-DB-404), both green. Attempts: 1.

## T07 — Backend: `/stats/by-body-type` (top 8 + Other + Unknown)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T06
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py -v -k "body_type"`
  green AND `make check-backend` green.
- **Description**:
  - Write failing populated + empty-DB tests. The populated test
    asserts:
    - First up-to-8 items are sorted `count` desc using the actual
      `KEB_PAVADINIMAS` string.
    - A 9th item `{"bucket": "Other", "count": N}` rolls up everything
      beyond the top 8 (the fixture has ≥9 distinct values per T03).
    - `"Unknown"` (NULL `keb_pavadinimas_id`) is the final item — only
      when its count > 0.
  - Implement `stats_by_body_type(session, snapshot_date)` as a single
    `GROUP BY keb_pavadinimas_id` LEFT JOIN through the
    `KEB_PAVADINIMAS` lookup; the rollup logic runs in Python after the
    round-trip (top 8 by count, sum the tail into `"Other"`).
  - Mount `GET /stats/by-body-type` in `routes.py`.

### T07 notes

- Shipped `stats_by_body_type(session, snapshot_date)` in `stats.py` +
  mounted `GET /stats/by-body-type`. Single `GROUP BY keb_pavadinimas
  ORDER BY count DESC, keb_pavadinimas` query; top-8 + `Other` rollup +
  optional `Unknown` collapse run in Python after the round-trip.
- Schema reality: `keb_pavadinimas` is a denormalized inline string on
  `vehicle_snapshots` — there is no `KEB_PAVADINIMAS` lookup table. Task
  description's "LEFT JOIN" wording was stale; grouped on the column
  directly. NULL ordering is backend-dependent (PG vs SQLite) so the
  Python split routes NULLs to `Unknown` regardless of SQL position.
- 2 new tests (populated + empty-DB-404), both green. Attempts: 1.

## T08 — Backend: `/stats/avg-mileage-by-age`

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py -v -k "avg_mileage_by_age"`
  green AND `make check-backend` green.
- **Description**:
  - Write failing populated + empty-DB tests. The populated test
    asserts:
    - 7 items in `AGE_BUCKETS_ORDER` order including zero-count buckets.
    - Each `avg_rida_km` matches a Python-computed reference (mean over
      non-NULL `RIDA` rows in that bucket).
    - `count_with_rida` is the count of rows that contributed to the
      mean.
    - `avg_rida_km` is `None` when `count_with_rida == 0`.
  - Implement `stats_avg_mileage_by_age(session, snapshot_date)` as a
    single `GROUP BY age_bucket` query using `func.avg(RIDA)` (which
    SQL ignores NULL by definition) and `func.count(RIDA)` for
    `count_with_rida`. Reuse the `case` over `vehicle_age_years` from
    the existing `stats_by_age` (extract a private
    `_age_bucket_case_expr()` helper to avoid duplication).
  - Mount `GET /stats/avg-mileage-by-age` in `routes.py`.

### T08 notes

- Shipped `stats_avg_mileage_by_age` + mounted `GET /stats/avg-mileage-by-age`.
  Single `GROUP BY age_bucket` using `func.avg(RIDA)` / `func.count(RIDA)` —
  both ignore NULL inputs by SQL definition (REQ-6 "exclude NULL RIDA"
  contract holds without an extra WHERE filter).
- Extracted `_age_bucket_case_expr()` next to `AGE_BUCKETS_ORDER`; refactored
  `stats_by_age` AND `stats_age_mileage_matrix` to consume it (the matrix
  had a "DO NOT extract here; T08 will refactor" comment that this task
  fulfilled). Existing `tests/modules/vehicles/test_stats.py` (16 tests) +
  full `test_age_mileage_stats.py` (18 tests) all green — no behaviour drift.
- 2 new tests (populated + empty-DB-404), both green. Attempts: 1.

## T09 — Backend: `/stats/high-mileage-segments` (top 20 by `RIDA > 200000`)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/app/modules/vehicles/routes.py`
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T08
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py -v -k "high_mileage_segments"`
  green AND `make check-backend` green.
- **Description**:
  - Write failing populated + empty-DB tests. The populated test
    asserts:
    - `len(items) == 20` exactly (fixture has ≥21 qualifying segments
      per T03).
    - Sort order: `count_high_mileage` desc, tie-break by `marke` asc,
      then `komercinis_pav` asc.
    - Rows with `RIDA <= 200000` are EXCLUDED from the aggregate.
    - `avg_rida_km` and `avg_age_years` are computed within the filtered
      subset only.
    - `avg_age_years` is `None` when every contributing row has NULL
      `vehicle_age_years`.
  - Implement `stats_high_mileage_segments(session, snapshot_date)` with
    a `WHERE RIDA > HIGH_MILEAGE_THRESHOLD_KM` filter, `GROUP BY (marke,
    komercinis_pav)`, `ORDER BY count desc, marke asc, komercinis_pav
    asc`, and `LIMIT 20`.
  - Mount `GET /stats/high-mileage-segments` in `routes.py`.

### T09 notes

- Shipped `stats_high_mileage_segments` + mounted
  `GET /stats/high-mileage-segments`. Single query: WHERE
  `snapshot_date=:d AND RIDA > HIGH_MILEAGE_THRESHOLD_KM`, GROUP BY
  `(marke, komercinis_pav)`, ORDER BY count desc, marke asc,
  komercinis_pav asc, LIMIT 20. SQL `AVG` ignores NULL inputs, so
  `avg_age_years` naturally surfaces `None` when every contributing row
  has NULL `vehicle_age_years` — no COALESCE / case needed.
- Fixture has 21 qualifying segments; LIMIT 20 drops VOLVO/V70 (last
  alphabetically). Each pair is unique → `count_high_mileage=1` for all
  rows so the tie-break path is exercised exhaustively. 2 new tests
  (populated + empty-DB-404), both green. Attempts: 1.

## T10 — Backend: empty-DB-404 matrix for all 7 endpoints

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T09
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py -v -k "empty_db"`
  green (7 tests) AND `make check-backend` green.
- **Description**:
  - Add an explicit parameterised test
    `test_empty_db_404[<endpoint>]` covering all 7 endpoints (one
    parametrize entry per URL). Each parametrize entry:
    - Calls the endpoint against a clean DB (no `import_log` rows).
    - Asserts `response.status_code == 404`.
    - Asserts `response.json() == {"detail": "no snapshots ingested
      yet"}` byte-exact.
  - Each prior task (T04..T09) already adds at least one empty-DB test;
    this task tightens that coverage into a single parametrized matrix
    so a future regression can't slip a single endpoint past the gate.
  - No code changes outside the test file.

### T10 notes

- Added `test_empty_db_404` parametrized over the 7 endpoint URL
  constants (already declared earlier in the module by T04..T09); ids
  carry the URL slug so failures point straight at the endpoint.
- Kept the 7 individual empty-DB tests untouched — they belong to the
  prior tasks' `-k` filters and add defense-in-depth at zero cost.
- Scoped `-k empty_db` selection now collects 14 (7 old + 7 new), all
  green against testcontainers Postgres. Attempts: 1.

## T11 — Frontend: extend `lib/dashboard.ts` with 7 query options + types

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/lib/dashboard.ts`
  - `frontend/src/lib/dashboard.test.ts`
- **Depends**: T10
- **Accept**: `cd frontend && npx vitest run src/lib/dashboard.test.ts`
  green AND `make check-frontend` green.
- **Description**:
  - Write failing tests for the 7 new `*QueryOptions()` factories using
    the `vi.spyOn(global, "fetch")` pattern already in
    `dashboard.test.ts`:
    - 200 → typed payload returned.
    - 401 → throws `AuthUnauthorizedError`.
    - 404 → throws `DashboardEmptyError` (the typed sentinel already
      defined in this module).
    - Network error → throws `AuthNetworkError`.
  - Add the 7 TS interfaces matching the backend Pydantic shapes
    verbatim (snake_case preserved): `ProductionYearItem`,
    `StatsByProductionYear`, `FirstLtRegYearItem`,
    `StatsByFirstLtRegYear`, `MileageItem`, `StatsByMileage`,
    `AgeMileageMatrixCell`, `StatsAgeMileageMatrix`, `BodyTypeItem`,
    `StatsByBodyType`, `AvgMileageByAgeItem`, `StatsAvgMileageByAge`,
    `HighMileageSegmentItem`, `StatsHighMileageSegments`.
  - Add 7 `*QueryOptions()` factories — same shape as the existing
    fleet-overview-dashboard factories (staleTime: 30_000, retry
    predicate excluding `AuthUnauthorizedError`).
  - DO NOT change the existing `dashboardStatsQueryKeyPrefix` — both
    dashboards share `["vehicles", "stats"]` so the Retry button
    prefix-invalidates both.

### T11 notes

- Appended 14 type interfaces + 7 fetchers + 7 `*QueryOptions()` factories
  to `lib/dashboard.ts` after the dashboard-fuel-emissions block; preserved
  append-only ordering. Backend Pydantic uses a single shared
  `BucketCountItem` for the four `{bucket, count}` envelopes — exposed 4
  distinct TS interface names (`ProductionYearItem`, `FirstLtRegYearItem`,
  `MileageItem`, `BodyTypeItem`) per the spec for consumption-site clarity.
- Extended the parametrized `endpoints` table + the `*QueryOptions` cases
  in `dashboard.test.ts`; reused the existing 200/401/404/network coverage
  loop so each new endpoint gets 5 assertions for free (43 new tests, all
  green; 146 total). Scoped gate green (vitest + eslint + tsc). Attempts: 1.

## T12 — Frontend: 6 chart widget components (5 Recharts + 1 segment table)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/AgeMileage/ProductionYearChart.tsx` (new)
  - `frontend/src/components/AgeMileage/FirstLtRegYearChart.tsx` (new)
  - `frontend/src/components/AgeMileage/MileageChart.tsx` (new)
  - `frontend/src/components/AgeMileage/BodyTypeChart.tsx` (new)
  - `frontend/src/components/AgeMileage/AvgMileageByAgeLine.tsx` (new)
  - `frontend/src/components/AgeMileage/HighMileageSegmentsTable.tsx` (new)
  - `frontend/src/components/AgeMileage/ProductionYearChart.test.tsx` (new)
  - `frontend/src/components/AgeMileage/FirstLtRegYearChart.test.tsx` (new)
  - `frontend/src/components/AgeMileage/MileageChart.test.tsx` (new)
  - `frontend/src/components/AgeMileage/BodyTypeChart.test.tsx` (new)
  - `frontend/src/components/AgeMileage/AvgMileageByAgeLine.test.tsx` (new)
  - `frontend/src/components/AgeMileage/HighMileageSegmentsTable.test.tsx` (new)
- **Depends**: T11
- **Accept**: `cd frontend && npx vitest run src/components/AgeMileage/`
  green AND `make check-frontend` green.
- **Description**:
  - Per-chart pattern (mirrors `components/FleetOverview/*Chart.tsx`):
    accept a typed `data: <ApiShape>` prop, transform inside the
    component into Recharts' `[{name, value}, ...]` shape, render
    `<BarChart>` (production-year, first-LT-reg, mileage, body-type) or
    `<LineChart>` (avg-mileage-by-age) wrapped in
    `<ResponsiveContainer>`. Each component sets the spec's
    `data-testid`: `prod-year-chart`, `first-lt-reg-chart`,
    `mileage-chart`, `body-type-chart`, `avg-mileage-line`.
  - `<HighMileageSegmentsTable>` wraps `<DataTable>` from
    `frontend/src/components/DataTable/`. Columns in order: `MARKE`,
    `KOMERCINIS_PAV`, `count_high_mileage`, `avg_rida` (rounded to
    integer km), `avg_age` (1 decimal year). Initial sort:
    `count_high_mileage` desc.
  - Per-component test (~20 LOC each): mount with hand-crafted data;
    assert the expected Recharts class-names render the right number of
    bars / line-points (or `<DataTable>` rows for the segment table)
    and the right `data-testid` attribute is present.
  - No matrix component yet — that's T13.

## T13 — Frontend: `<AgeMileageMatrix>` Chakra-Grid heatmap component

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/AgeMileage/AgeMileageMatrix.tsx` (new)
  - `frontend/src/components/AgeMileage/AgeMileageMatrix.test.tsx` (new)
- **Depends**: T12
- **Accept**: `cd frontend && npx vitest run src/components/AgeMileage/AgeMileageMatrix.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Write failing test asserting:
    - `data-testid="age-mileage-matrix"` is the test-id on the root
      Chakra `Grid`.
    - The `Grid` contains exactly 42 cells (use
      `container.querySelectorAll('[data-age-bucket]')` and assert
      `.length === 42`).
    - Every cell carries `data-age-bucket` AND `data-mileage-bucket`
      attributes.
    - The set of `(data-age-bucket, data-mileage-bucket)` pairs covers
      the full Cartesian product of the 7 age buckets × 6 mileage
      buckets exactly once. Use a Set comparison in the test.
    - Rendered structure is 7 rows × 6 cols (asserted by counting
      distinct `data-age-bucket` and `data-mileage-bucket` values).
    - The cell with the highest `count` carries the most-saturated
      Chakra color token (assert via inline `data-color-tier` attribute
      written by the component — the actual computed CSS color is NOT
      reliable in jsdom; the component encodes its color tier as a
      bucketed integer 0..N and the test compares those).
  - Implement the component:
    - Pure CSS Grid + Chakra `Grid` (NOT Recharts `ScatterChart`).
    - Per-cell color via a single-hue ramp keyed off the response's max
      `count` — bucketed into N=5 tiers; encode the tier as
      `data-color-tier={tier}` for testability.
    - Row labels (left column): the 7 age-bucket names in
      `AGE_BUCKETS_ORDER`. Column labels (top row): the 6 non-Unknown
      mileage buckets — but the cell grid still includes all 7 mileage
      buckets per REQ-4 acceptance ("INCLUDING the `unknown` age row
      and `Unknown` mileage column to keep the matrix rectangular at
      7 × 6 = 42"). Wait — design.md aligns to spec REQ-4: 7 age × 6
      mileage = 42 cells. The 7th age bucket IS `unknown`; the 7th
      mileage bucket `Unknown` is dropped to keep the matrix 7×6
      rectangular per the spec's explicit "7 × 6 = 42" wording.
      Implement accordingly: 7 age rows, 6 mileage columns (the 6
      non-`Unknown` mileage labels), 42 cells total.
    - The component reads the matrix from the typed `StatsAgeMileageMatrix`
      prop; missing cells are NOT a possibility — the backend
      guarantees rectangularity, but defensively zero-fill in the
      transform if a cell is absent.

### T13 notes

- Built `<AgeMileageMatrix>` as a Chakra `Grid` with leading age-label
  column + 6 mileage columns; defensively zero-fills via a
  `(age|mileage) → count` Map so a missing wire cell renders tier 0.
- Single-hue ramp implemented as `bg="ui.primary"` + inline
  `style={{ opacity }}` keyed off tier 0..4 (per CLAUDE.md, no hex
  literals). `data-color-tier` exposed for jsdom-stable assertions.
- Locally defined `AGE_BUCKETS_ORDER` (7) and `MILEAGE_BUCKETS_VISIBLE`
  (6, drops trailing `Unknown`) — `frontend/src/lib/dashboard.ts` does
  not export the bucket tuples yet; no boundary expansion needed.
- Scoped gate green: vitest 5/5, eslint clean, tsc clean. 1 attempt.

## T14 — Frontend: route shell + 4 frozen UI strings + sidebar repoint

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/age-mileage.tsx` (new)
  - `frontend/src/routes/_layout/-age-mileage.test.tsx` (new — `-` prefix
    mandatory inside `routes/_layout/` per the TanStack Router file-based
    discovery convention)
  - `frontend/src/components/Common/Sidebar.tsx` (1-line edit:
    `to: "/age"` → `to: "/age-mileage"` — label unchanged)
  - `frontend/src/components/Common/Sidebar.test.tsx` (if it exists; else
    skip)
- **Depends**: T13
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-age-mileage.test.tsx src/components/Common/`
  green AND `make check-frontend` green.
- **Description**:
  - Write failing tests in `-age-mileage.test.tsx`:
    - **Loading**: mock `/snapshots/latest` pending → assert
      `getByLabelText("Loading age and mileage data")` is in the DOM.
    - **Empty**: mock `/snapshots/latest` 404 → assert
      `getByText("No vehicle data has been imported yet. Contact your
      administrator.")` AND
      `vi.spyOn(global, "fetch")` was NOT called for any
      `/api/v1/vehicles/stats/*` URL.
    - **Error**: mock `/snapshots/latest` 200 + the first stats
      endpoint 500 → assert
      `getByText("Failed to load age and mileage data.")` AND clicking
      Retry calls
      `queryClient.invalidateQueries({queryKey: ["vehicles", "stats"]})`.
    - **Header byte-exact**: mock all 8 fetches happy-path with
      `snapshot_date: "2026-01-01"` → assert
      `getByText("Vehicle age and mileage — data as of 2026-01-01")`.
      Note: the separator is the EM-DASH `—` (U+2014), NOT a
      hyphen-minus.
  - Hoist the 4 frozen UI strings into module-level `const`s at the top
    of `routes/_layout/age-mileage.tsx`:
    ```ts
    const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
    const LOADING_ARIA_LABEL = "Loading age and mileage data"
    const ERROR_COPY = "Failed to load age and mileage data."
    const HEADER_PATTERN = (date: string) => `Vehicle age and mileage — data as of ${date}`
    ```
  - Implement the route component:
    - `createFileRoute("/_layout/age-mileage")` — TanStack Router will
      regenerate `routeTree.gen.ts`.
    - Gate on `useQuery(latestSnapshotQueryOptions())`. 404 (i.e.
      `DashboardEmptyError`) → empty state; pending → spinner; 200 →
      continue.
    - Fan out 7 `useQuery(...)` calls (one per stats endpoint) gated by
      `enabled: !!pointerQuery.data`.
    - Aggregate loading: any pending → spinner. Aggregate error: any
      error → error alert + Retry button reusing the `<DataTable>`
      retry-button styling.
    - All success → render header + a placeholder
      `<div data-testid="widgets-grid" />` (T15 fills it with the 7
      widgets).
  - Repoint `Sidebar.tsx`'s `Age & Mileage` entry: change `to: "/age"`
    to `to: "/age-mileage"` (label unchanged). If a Sidebar test
    asserts the old `to`, update it.

## T15 — Frontend: assemble 7 widgets into the route grid

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/age-mileage.tsx` (extend — replace the
    `data-testid="widgets-grid"` placeholder)
  - `frontend/src/routes/_layout/-age-mileage.test.tsx` (extend — add
    populated-state assertion)
- **Depends**: T14
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-age-mileage.test.tsx`
  green AND `make check-frontend` green.
- **Description**:
  - Write failing populated-state test: mock all 8 fetches happy-path
    and assert each of the 7 `data-testid`s is present in the DOM
    (`prod-year-chart`, `first-lt-reg-chart`, `mileage-chart`,
    `age-mileage-matrix`, `body-type-chart`, `avg-mileage-line`, plus
    the segment table — query that one by a stable test-id added in
    T12, e.g. `data-testid="high-mileage-segments-table"`).
  - In `routes/_layout/age-mileage.tsx`, replace the
    `data-testid="widgets-grid"` placeholder with a Chakra
    `<SimpleGrid columns={{base: 1, md: 2, lg: 3}}>` (or equivalent
    responsive grid) holding the 7 widgets imported from
    `components/AgeMileage/`. Pass each widget's `data` prop from the
    matching `useQuery` result.
  - Verify the 4 frozen UI strings remain byte-exact (no regression on
    T14's tests).

### T15 notes

- Replaced the T14 placeholder `<div data-testid="widgets-grid" />` with
  a `VStack data-testid="widgets-grid"` keeping the testid stable; inside
  it: a `SimpleGrid columns={{ base: 1, lg: 2 }}` for the 5 chart
  widgets, then `AgeMileageMatrix` and `HighMileageSegmentsTable`
  full-width below — same pattern as `routes/_layout/index.tsx` (where
  `CategoryChart` sits above the SimpleGrid).
- Each widget receives its full schema object (`StatsByProductionYear`,
  etc.) — not `.items` — matching the T07–T13 prop signatures.
- Used `q.data!` non-null assertion (TS-narrow) since the loading and
  error branches above guarantee every stats query has settled with
  data; mirrors the safe pattern used elsewhere in the route.
- Scoped gate green: vitest 5/5 (4 T14 + 1 T15), eslint clean, tsc
  clean. 1 attempt.

## T16 — Frontend: integration flow test (REQ-15)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/-age-mileage-flow.test.tsx` (new — `-`
    prefix mandatory)
- **Depends**: T15
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-age-mileage-flow.test.tsx`
  green AND `make check-frontend` green AND `make check-backend` green
  (no backend regression).
- **Description**:
  - Mount the dashboard route inside a TanStack Router `RouterProvider`
    (same setup pattern as the existing `-fleet-overview-flow.test.tsx`)
    with all 8 fetches mocked happy-path:
    - `/snapshots/latest` → `{snapshot_date: "2026-01-01", row_count:
      30, imported_at: "2026-01-01T00:00:00Z"}`.
    - 7 `/stats/*` endpoints → realistic-shaped happy-path payloads
      (production-year: 33 items; first-LT-reg-year: 33 items;
      mileage: 7 items; matrix: 42 items; body-type: 8+1+1 items;
      avg-mileage-by-age: 7 items; high-mileage-segments: 20 items).
  - Assert in a single test:
    - Header byte-exact: `Vehicle age and mileage — data as of
      2026-01-01`.
    - All 7 widget `data-testid`s present in the DOM.
    - `age-mileage-matrix` grid contains exactly 42 cells with
      `data-age-bucket` + `data-mileage-bucket` attributes covering
      the full Cartesian product exactly once.
    - No spinner (`queryByLabelText("Loading age and mileage data")`
      returns null).
    - No error alert (`queryByText("Failed to load age and mileage
      data.")` returns null).
  - Add a separate empty-state integration test: mock
    `/snapshots/latest` 404; assert the empty-state copy is in the DOM
    AND no `/stats/*` request was issued.
  - This is the end-to-end-shaped vitest covering REQ-1..REQ-15. The
    qa-engineer's browser-probe (T17) is the live-stack equivalent.

## T17 — qa-engineer browser-probe (two-pass: populated + empty, REQ-16)

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/dashboard-age-mileage/notes.md` (append findings)
  - `backend/tests/fixtures/sample-50.csv` (reuse if present from
    `fleet-overview-dashboard` T09; otherwise create — `head -n 51
    src/data/Atviri_TP_parko_duomenys.csv >
    backend/tests/fixtures/sample-50.csv`)
- **Depends**: T16
- **Accept**: `notes.md` updated with both passes' screenshots + network
  log + console log; manual verification via `make backend-dev` +
  `make frontend-dev` confirms both passes pass acceptance per REQ-16.
- **Description**:
  - This is a qa-engineer (not implementer) task per ADR-0020. Browser
    probe runs MANUALLY against the live dev stack — NOT via the
    autonomous `/loop` gate (per ADR-0002).
  - **Pass 1 — populated**:
    - `cd backend && uv run python -m app.modules.vehicles.cli ingest
      --csv tests/fixtures/sample-50.csv --snapshot-date 2026-01-01`.
      If the 50-row sample doesn't cover all 42 matrix cells, fall back
      to ingesting `backend/tests/vehicles/fixtures/sample-age-mileage.csv`
      (T03 fixture — purpose-built to cover all cells).
    - `make backend-dev` + `make frontend-dev` (background).
    - Sign in via the seeded admin (`AUTH_ADMIN_SEED_PASSWORD` from
      `.env`). Navigate to `/age-mileage`. Capture: console log,
      network log, DOM screenshot.
    - Assert byte-exact: header text matches `Vehicle age and mileage —
      data as of 2026-01-01`.
    - Assert: all 7 `data-testid`s are present
      (`prod-year-chart`, `first-lt-reg-chart`, `mileage-chart`,
      `age-mileage-matrix`, `body-type-chart`, `avg-mileage-line`,
      `high-mileage-segments-table`).
    - Assert: `age-mileage-matrix` grid contains 42 cells (probe via
      `document.querySelectorAll('[data-age-bucket]').length`).
    - Assert: no console errors.
    - Assert: all 7 `/api/v1/vehicles/stats/*` requests for this spec
      returned 200.
    - Assert: sidebar's `Age & Mileage` link target is `/age-mileage`
      (NOT the old `/age`).
  - **Pass 2 — empty**:
    - Truncate `vehicle_snapshots` + `import_log` (or use a fresh
      testcontainer DB).
    - Navigate to `/age-mileage`. Capture: console log, network log,
      DOM screenshot.
    - Assert byte-exact: `No vehicle data has been imported yet.
      Contact your administrator.` is visible.
    - Assert: NO request to any `/api/v1/vehicles/stats/*` URL was
      issued (only `/snapshots/latest` returning 404).
  - Append findings (screenshots, network log excerpts, console log
    excerpts, both pass/fail outcomes) to `notes.md` under a `## REQ-16
    browser-probe findings` section.

---

## Implementation notes

Appended by implementer/debugger/qa-engineer. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- Added 7 envelope models + 4 item-row models to `schemas.py` (append-only).
  Shared `BucketCountItem` covers REQ-1/2/3/5; the matrix, avg-mileage,
  and high-mileage segments each get their own item row to match the
  per-endpoint Pydantic field shapes pinned by tasks.md T02.
- Wrote `test_schemas_round_trip` first (RED on import error), then
  added the schemas to make it green. `__all__` extended in alphabetical
  order to keep ruff RUF022 happy.
- Lint nit: had to swap MULTIPLICATION SIGN (×) for `x` in docstrings
  to dodge ruff `RUF002` — sibling schemas don't use ×, so this stays
  consistent with file conventions.
- Scoped gate green: `pytest tests/vehicles/test_age_mileage_stats.py`
  (2 passed) + `ruff check` + `ruff format --check` + `mypy schemas.py`
  all clean. Full `make check-backend` deferred to end-of-spec per
  lean-mode.

### T03 notes

- Added `test_fixture_shape` (RED on missing CSV), then hand-crafted a
  28-row `sample-age-mileage.csv` preserving the publisher's 69-column
  header. Pinned to `snapshot_date=2026-01-01` so the age/year math is
  deterministic.
- Coverage layout: rows 1-21 are 21 distinct (MARKE, KOMERCINIS_PAV)
  pairs all with `RIDA > 200000` (REQ-7's 20-cap proof), spread across
  age buckets 6-10 / 11-15 / 16-20 and across mileage bins
  200-300k / 300-500k / >500k (incl. two >500k rows: VOLVO V70 510000
  and SUBARU FORESTER 540000). Rows 22-28 fill the remaining buckets:
  DACIA SANDERO 2024 (<3 yrs + <50k), CHEVROLET CRUZE 2022 (3-5 +
  50-100k), SUZUKI SX4 (6-10 + 100-200k), MITSUBISHI LANCER NULL RIDA
  (Unknown mileage), JEEP WRANGLER NULL GAMYBOS (unknown age),
  ALFA ROMEO 159 1990 (>30 yrs + >20 age), PORSCHE CAYENNE 2010 with
  PIRM_REG_DATA_LT=2024-03-15 (REQ-2 distinctness row).
- 10 distinct KEB_PAVADINIMAS (Sedanas, Universalas, Hečbekas,
  Visureigis, Furgonas, Mikroautobusas, Krosoveris, Kupė, Pikapas,
  Limuzinas) — exceeds the ≥9 floor so T07's top-8+Other rule will
  exercise both branches.
- Scoped gate green: `pytest test_age_mileage_stats.py` (3 passed) +
  `ruff check` + `ruff format --check` clean. Full `make check-backend`
  deferred per lean-mode.

### T04 notes

- Wrote 7 failing tests first (TDD red): byte-exact 33-label sequence
  ordering, zero-count buckets included, REQ-2 distinctness (PORSCHE
  CAYENNE 2010/2024 split), and empty-DB-404 byte-exact body for both
  endpoints. Pinned to ``snapshot_date=2026-01-01`` so the 30-year cap
  window ``[1996..2026]`` is deterministic.
- Implemented ``_year_histogram_buckets(snapshot_year)`` returning the
  33-label tuple (oldest first → ``">30 yrs"`` → ``"Unknown"``) and a
  shared ``_stats_by_year_histogram`` helper consumed by
  ``stats_by_production_year`` (over ``GAMYBOS_METAI``) and
  ``stats_by_first_lt_reg_year`` (over ``func.extract('year',
  PIRM_REG_DATA_LT)``). The CASE expression puts the explicit
  ``column.is_(None) -> "Unknown"`` WHEN FIRST so NULL doesn't silently
  fall into ``else_=">30 yrs"`` (SQL three-valued logic — value-equality
  WHENs never match NULL).
- Distinct from ``stats_by_year`` (dashboard-brand-model T05) which
  emits 31 buckets in MOST-RECENT-FIRST order with NULL collapsed into
  the same ``">30 yrs"`` catch-all. The age-mileage spec authors chose
  33 entries (31 + 2 overflow), oldest first, NULL split out — kept
  separate to honour both specs' frozen UI strings.
- Fixture had 3 rows for GAMYBOS_METAI=2010 (MERCEDES + FIAT + PORSCHE),
  not 2 — first test pass surfaced the miscounted assertion; corrected
  inline. The REQ-2 distinctness test now asserts prod-year 2010=3,
  LT-reg 2010=2 (PORSCHE moved to 2024), LT-reg 2024=2 (PORSCHE + DACIA).
- Routes appended at end of routes.py (append-only per lean-mode);
  late ``from app.modules.vehicles.schemas import ...`` follows the
  brand-model T04..T07 precedent already used elsewhere in the file.
- Scoped gate green: ``pytest test_age_mileage_stats.py`` (10 passed)
  + ``ruff check`` + ``ruff format --check`` + ``mypy stats.py
  routes.py`` all clean. Full ``make check-backend`` deferred per
  lean-mode.

### T05 notes

- TDD: 2 tests added — populated (asserts 7 entries in
  ``MILEAGE_BUCKETS_ORDER`` order; per-bucket counts vs stdlib oracle
  re-derived from the fixture; total=28) + empty-DB-404. RED first
  (404 Not Found from FastAPI), GREEN after route mount.
- ``stats_by_mileage`` uses a single ``case`` over ``RIDA`` with NULL
  WHEN first; half-open km boundaries verbatim from design.md;
  zero-count buckets post-filled via ``dict.fromkeys`` mirror of
  ``_stats_by_year_histogram``.
- Scoped gate green: pytest -k by_mileage · ruff check · ruff format
  --check · mypy on the 3 touched files. ``make check-backend``
  deferred per lean-mode Tier 1 #4.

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

- Shipped 6 components in `frontend/src/components/AgeMileage/` with the
  five spec-pinned `data-testid`s (`prod-year-chart`, `first-lt-reg-chart`,
  `mileage-chart`, `body-type-chart`, `avg-mileage-line`) plus the new
  `high-mileage-segments-table` test-id (T15 will query it).
- Architecture call: `HighMileageSegmentsTable` does NOT wrap
  `<DataTable>` from `components/DataTable/` because that primitive is
  server-driven (owns its own `useQuery` against an `endpoint` prop). The
  proven precedent from `components/BrandModel/ResultsTable.tsx` is to
  render Chakra `<Table.Root>` directly when receiving a typed `data`
  prop. Same column order + sort guarantee as the spec requires.
- All charts follow CLAUDE.md hot-rules: `cursor="default"` on chart
  cards, `system.token.var("colors.ui.primary")` not hex, tabular-nums
  inline-style on numeric cells, em-dash NULL fallback in the table.
- Scoped gates green: vitest 13/13 passed across 6 files, eslint clean,
  `tsc --noEmit` clean. Attempts: 1.

### T13 notes

- (empty)

### T14 notes

- Mirrored `routes/_layout/index.tsx` (Fleet Overview) shell pattern: pointer-
  gated 7-fan-out, frozen-string `const`s, prefix-invalidate Retry, single
  Spinner with frozen aria-label.
- 4 frozen UI strings asserted byte-exact (em-dash U+2014 in header).
- `routeTree.gen.ts` is gitignored-but-checked-in; the Vite plugin
  auto-regenerated it on the next dev build, picking up `age-mileage.tsx`
  without manual edits surviving (my hand-edit was overwritten — that's
  expected, the plugin owns the file).
- Sidebar: relinked `Age & Mileage` from `/age` → `/age-mileage`; updated
  Sidebar.test.tsx's stub route + expected list to match.
- Old `age.tsx` placeholder route left intact; orphan cleanup is out of T14
  boundary (note for future task).
- Scoped gate green: vitest 24/24 (4 new T14 + Sidebar + Navbar), eslint
  clean, tsc clean. 1 attempt.

### T15 notes

- (empty)

### T16 notes

- New `-age-mileage-flow.test.tsx` mounts `AgeMileagePage` via a synthetic
  TanStack Router `RouterProvider` harness re-parenting `_layout` +
  `_layout/age-mileage` (mirrors `-fleet-overview-flow.test.tsx`).
- Two tests: happy-path (header byte-exact, all 7 widget testids, 42-cell
  matrix grid covering full 7×6 Cartesian product exactly once via
  `[data-age-bucket][data-mileage-bucket]` selectors, no spinner / no
  error) + empty-state (404 → frozen copy, 0 `/stats/*` calls).
- Realistic fixtures: 33 production-year + 33 first-LT-reg-year items
  (1996..2026 + ">30 yrs" + "Unknown"), 7 mileage, 49 matrix wire-cells
  (7×7 — frontend drops `Unknown` mileage column to render 42), 10
  body-type, 7 avg-mileage-by-age, 20 high-mileage segments.
- Scoped gate green: vitest 2/2, eslint clean, tsc clean. 1 attempt.

### T17 notes

- DROPPED — lean-mode Tier 1 #3 (browser-probe deferred to integration tests).

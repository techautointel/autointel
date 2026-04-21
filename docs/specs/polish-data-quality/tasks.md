# Tasks: Polish — Data Quality (Wave 1 cross-cutting backend rework)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered.
> Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task
  (no scope creep). Boundaries are SCOPED to specific files / fixture
  paths — no `backend/app/**` glob.
- **Depends**: task-ids that must be ✅ before this one starts.
- **Accept**: concrete, runnable check that proves the task is done.
  Per the lean-mode protocol (user memory `feedback_lean_mode_protocol.md`),
  per-task acceptance is a scoped `pytest -k` or `vitest run` —
  end-of-spec gate is the full `make check`.
- **Commits**: NO auto-commit for this spec. Implementer leaves the
  working tree dirty for human review unless the orchestrator
  explicitly authorizes a commit.
- **Gate (end-of-spec)**: `make check-backend` AND `make check-frontend`
  must both be green before the last task flips to ✅.
- **TDD**: every implementer task starts by writing a failing test,
  then the minimum code to make it green. Tests live next to the
  boundary files listed in each task.

---

## T01 — Backend: scaffold + RED test for REQ-1 happy path (new fixture-shape contract)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/test_polish_data_quality.py` (new)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_polish_data_quality.py::test_production_year_buckets_on_derived_field -v`
  is RED (test exists, executes, asserts the new behavior — but the
  asserted behavior does NOT yet hold, so the test fails). After T04
  ships, this same command goes GREEN.
- **Description**:
  - This is the planner-convention "scaffold + write failing test for
    REQ-1 happy path" task. NO production code yet.
  - Create a NEW test module
    `backend/tests/vehicles/test_polish_data_quality.py`. Mirror the
    test-harness import pattern at the top of
    `backend/tests/vehicles/test_age_mileage_stats.py` (table-registering
    F401 imports + `SQLAlchemyUserDatabase` + `httpx.AsyncClient`).
  - Write ONE failing test:
    ```python
    async def test_production_year_buckets_on_derived_field(...):
        # Seed two synthetic rows on snapshot_date=2026-01-01:
        #   row A: GAMYBOS_METAI=1990, vehicle_age_years=5,
        #          vehicle_age_years_source='pirm_reg_data_lt'
        #          → must land in bucket "2021" (2026 - 5),
        #          NOT in "1990" or "Unknown" or ">30 yrs".
        #   row B: GAMYBOS_METAI=2020, vehicle_age_years=None,
        #          vehicle_age_years_source=None
        #          → must land in bucket "Unknown",
        #          NOT in "2020".
        # Assert the response items list still has 33 entries
        # (envelope unchanged per REQ-1) AND assert the two buckets
        # carry count=1 each AND the bucket "1990" carries count=0.
    ```
  - The test EXPECTS the new behavior. It WILL FAIL today because
    `stats_by_production_year` still buckets on raw `gamybos_metai`.
    That RED state is the contract the implementer hands to T04.
  - Do NOT modify `stats.py`, `services.py`, or any production code in
    this task.
  - The test file uses the existing `async_db_session` testcontainer
    fixture pattern; no new pytest fixtures required.

## T02 — Backend: refresh `sample-origins.csv` fixture for ADR-0025 buckets (REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/fixtures/sample-origins.csv`
  - `backend/tests/vehicles/test_polish_data_quality.py` (extend with
    the fixture-shape assertion)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_polish_data_quality.py::test_origins_fixture_covers_all_blocs -v`
  green.
- **Description**:
  - Write failing test `test_origins_fixture_covers_all_blocs` first
    (TDD): parses the CSV (no DB) and asserts all 4 ADR-0025 buckets
    have ≥1 row each via stdlib row inspection.
  - Refresh `sample-origins.csv`:
    - **Domestic** rows (≥1): `PIRM_REG_DATA_LT='2018-05-01'`,
      `PIRM_REG_DATA=''` (or `=PIRM_REG_DATA_LT`), `KILMES_SALIS=''`
      (or NULL). E.g. one Lithuanian-first-registered car with no
      foreign-origin signal.
    - **EU** rows (≥1): `KILMES_SALIS` ∈ `EU_MEMBER_ISO3` (e.g.
      `'DEU'`, `'FRA'`). The existing fixture already has these —
      preserve.
    - **Non-EU** rows (≥1): `KILMES_SALIS` set, NOT in
      `EU_MEMBER_ISO3`, NOT routed back to Domestic (e.g. `'USA'`,
      `'JPN'`). PLUS at least one `KILMES_SALIS='LTU'` row WITHOUT
      a matching `PIRM_REG_DATA_LT` so the LTU-passthrough rule
      (Decision 4) is exercised: it must land in Non-EU.
    - **Unknown** rows (≥1): both `PIRM_REG_DATA_LT` and
      `KILMES_SALIS` empty / NULL.
  - Preserve the publisher's 69-column header verbatim (copy from the
    existing CSV's first line).
  - Total row count is implementer's choice; aim for ≤30 rows so the
    fixture stays scannable. Bucket counts will become the new
    assertion targets in T05's test rewrites.
  - Do NOT touch any backend production code in this task.
  - **Test impact** sketch (the failing-test contract):
    ```python
    def test_origins_fixture_covers_all_blocs():
        rows = list(csv.DictReader(open(FIXTURE_PATH, encoding="utf-8-sig")))
        # 4 predicate counters using the ADR-0025 rule.
        domestic = sum(1 for r in rows
                       if r["PIRM_REG_DATA_LT"] and not r["KILMES_SALIS"]
                       and (not r["PIRM_REG_DATA"] or r["PIRM_REG_DATA"] == r["PIRM_REG_DATA_LT"]))
        eu = sum(1 for r in rows if r["KILMES_SALIS"] in EU_MEMBER_ISO3)
        # ... non_eu, unknown
        assert domestic >= 1
        assert eu >= 1
        assert non_eu >= 1
        assert unknown >= 1
        # Plus a row with KILMES_SALIS='LTU' must exist (Decision 4 edge):
        assert any(r["KILMES_SALIS"] == "LTU" for r in rows)
    ```

## T03 — Backend: refresh `sample-age-mileage.csv` for source-tier coverage (REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/fixtures/sample-age-mileage.csv`
  - `backend/tests/vehicles/test_polish_data_quality.py` (extend)
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_polish_data_quality.py::test_age_mileage_fixture_covers_source_tiers -v`
  green.
- **Description**:
  - Write failing test `test_age_mileage_fixture_covers_source_tiers`
    first: parses the CSV (no DB), simulates the 3-tier fallback in
    Python over each row's `(GAMYBOS_METAI, PIRM_REG_DATA,
    PIRM_REG_DATA_LT)` triplet (mirror of
    `services.compute_derived_columns`), and asserts the source-tier
    distribution covers all 3 branches.
  - Refresh `sample-age-mileage.csv`:
    - ≥1 row resolving to `vehicle_age_years_source = 'gamybos_metai'`
      (publisher gave a non-NULL `GAMYBOS_METAI`).
    - ≥1 row resolving to `'pirm_reg_data'` (NULL `GAMYBOS_METAI`,
      non-NULL `PIRM_REG_DATA`).
    - ≥1 row resolving to `'pirm_reg_data_lt'` (NULL `GAMYBOS_METAI`,
      NULL `PIRM_REG_DATA`, non-NULL `PIRM_REG_DATA_LT`).
    - PRESERVE the existing fixture's coverage of the other axes that
      `test_age_mileage_stats.py` depends on: top-8+Other body types,
      ≥21 high-mileage segments, all 7 mileage buckets, all 7 age
      buckets. Adding 2-3 source-tier rows is additive — re-derive
      the body-type / age / mileage distribution and update assertions
      in T07 if any drift surfaces.
  - Preserve the 69-column header verbatim.
  - Do NOT touch any backend production code in this task.
  - **Test impact** sketch:
    ```python
    def test_age_mileage_fixture_covers_source_tiers():
        rows = list(csv.DictReader(open(FIXTURE_PATH, encoding="utf-8-sig")))
        # Inline the 3-tier fallback rule:
        def source_for(row):
            if row["GAMYBOS_METAI"]:  return "gamybos_metai"
            if row["PIRM_REG_DATA"]:  return "pirm_reg_data"
            if row["PIRM_REG_DATA_LT"]: return "pirm_reg_data_lt"
            return None
        sources = [source_for(r) for r in rows]
        assert sources.count("gamybos_metai") >= 1
        assert sources.count("pirm_reg_data") >= 1
        assert sources.count("pirm_reg_data_lt") >= 1
    ```

## T04 — Backend: rewrite `stats_by_production_year` to GROUP BY derived expression (REQ-1)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py`
  - `backend/tests/vehicles/test_polish_data_quality.py` (extend with
    the populated + envelope + empty-DB tests)
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_polish_data_quality.py -v -k "production_year"`
  green (4 tests: the original RED from T01 now GREEN, plus 3 new:
  envelope-shape, distinctness, empty-DB-404).
- **Description**:
  - Extend the test module with 3 NEW tests (the T01 RED test stays
    in place but should now go GREEN):
    1. `test_production_year_envelope_shape_unchanged` — response has
       33 items in the same `[str(snapshot_year - 30), ...,
       str(snapshot_year), ">30 yrs", "Unknown"]` sequence (envelope
       byte-stable per REQ-1 acceptance).
    2. `test_production_year_distinctness` — a row with
       `vehicle_age_years=8` and the snapshot pinned to 2026-01-01
       lands in bucket `"2018"`, regardless of its raw
       `GAMYBOS_METAI`. This is the load-bearing assertion proving
       the helper buckets on the derived expression, not raw column.
    3. `test_production_year_empty_db_404` — byte-exact
       `{"detail": "no snapshots ingested yet"}` body when no
       successful imports exist.
  - Rewrite `stats_by_production_year` in `stats.py`:
    - Currently delegates to `_stats_by_year_histogram(...,
      year_column=VehicleSnapshot.gamybos_metai)`. Replace the
      `year_column` argument with a SQL expression that computes
      `snapshot_date.year - vehicle_age_years` AT THE SQL LEVEL
      (literal-int subtraction; SQLAlchemy syntax:
      `(literal(snapshot_date.year) - VehicleSnapshot.vehicle_age_years).label("derived_year")`,
      using `from sqlalchemy import literal` if needed).
    - The `_stats_by_year_histogram` shared helper STAYS UNCHANGED —
      it already accepts an arbitrary `year_column` SQL expression
      (sibling `stats_by_first_lt_reg_year` passes
      `func.extract('year', PIRM_REG_DATA_LT)`).
    - The `_year_histogram_buckets(snapshot_year)` 33-label sequence
      helper STAYS UNCHANGED — it returns the chronological
      `[Y-30..Y, ">30 yrs", "Unknown"]` tuple regardless of which
      column drives the bucketing.
    - NULL detection in the CASE expression (`year_column.is_(None) →
      "Unknown"` WHEN-FIRST) STAYS in the shared helper — the new
      derived expression returns NULL when `vehicle_age_years` is
      NULL (integer subtraction with a NULL operand → NULL under
      three-valued logic), so the existing path correctly routes
      NULL-tier rows to `"Unknown"`.
    - Update the function's docstring to reflect the new bucketing
      semantic (production-year now derived from
      `snapshot_date.year - vehicle_age_years`, ADR-0028).
  - Do NOT touch the sibling `stats_by_first_lt_reg_year` helper.
  - Do NOT touch `services.py` in this task — the Domestic CASE
    rewrite is T06.
  - Do NOT regenerate `routeTree.gen.ts`, OpenAPI client, or any
    other generated artifact (no shape change on the wire).

## T05 — Backend: refresh `test_stats_origins.py` for new fixture distribution (REQ-7)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/test_stats_origins.py`
- **Depends**: T02 (fixture refreshed; new bucket counts known)
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  all green (~30 tests).
- **Description**:
  - Re-derive the per-bucket counts for each of the 6 origin endpoints
    against the refreshed `sample-origins.csv` (T02). Update the
    integer assertions in the affected tests.
  - **Test impact** (per-endpoint summary — actual diff resolved at
    implementation time against the new fixture):
    - `stats_by_origin` (top-15 + Other + Unknown): row counts per
      ISO-3 code shift; the top-15 + tail + NULL split must be
      re-derived. The existing test shape (`OriginStatItem` envelope)
      stays valid.
    - `stats_origin_by_year`: the 21-year window's per-(year,
      origin) counts shift. Test shape stays valid.
    - `stats_origin_by_county`: the 10×10 heatmap cells shift.
      Test shape stays valid.
    - `stats_brand_by_origin`: per-brand top-5 + Other counts shift.
    - `stats_avg_age_by_origin`: AVG age per origin shifts because
      the fixture has new rows.
    - `stats_origin_bloc_breakdown`: the Domestic count is now
      non-zero (was permanently 0 against the old fixture). All 4
      bucket counts shift to match the new ADR-0025 rule. The
      response shape (4 entries fixed order Domestic/EU/Non-EU/Unknown)
      stays byte-stable.
  - **Critical**: any test that previously asserted
    `'LTU' → Domestic` semantics must be REWRITTEN to drive the new
    rule via `(PIRM_REG_DATA_LT, PIRM_REG_DATA, KILMES_SALIS)`
    triplets. Per Decision 4: a row with `KILMES_SALIS='LTU'` and
    no `PIRM_REG_DATA_LT` now lands in Non-EU, NOT Domestic. Add an
    explicit test asserting this (regression guard).
  - Do NOT modify any production code in this task — fixture
    refresh + helper rewrites belong to T02 + T06; this task is
    purely test-assertion alignment.
  - The 5 sibling origin endpoint tests (per REQ-5: those endpoints
    don't introduce bloc concepts) require integer-count updates
    only — their test shapes and contract assertions stay valid.

## T06 — Backend: rewrite Domestic CASE via `_classify_origin_bloc()` helper (REQ-4)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py`
  - `backend/tests/vehicles/test_polish_data_quality.py` (extend with
    bloc-breakdown tests)
- **Depends**: T05 (test_stats_origins.py is green against the
  refreshed fixture under the OLD CASE → confirms fixture refresh
  works in isolation BEFORE flipping the helper; reduces blast radius).
  Note: T05 will need a one-line tweak after T06 to swap the bloc
  breakdown assertion's expected counts to the NEW rule's
  distribution. Re-run T05's `pytest` after T06 to confirm green.
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_polish_data_quality.py -v -k "origin_bloc"`
  green (4 new tests: populated, LTU-passthrough, envelope-shape,
  empty-DB) AND `cd backend && uv run pytest backend/tests/vehicles/test_stats_origins.py -v`
  green (the bloc test in that file gets its expected-counts updated
  in this task too — fold the one-line update into the same task).
- **Description**:
  - Extend the polish-data-quality test module with 4 NEW tests:
    1. `test_origin_bloc_breakdown_domestic_nonzero` — populated
       fixture; assert Domestic count > 0 (regression guard against
       the pre-ADR-0025 zero-Domestic state per REQ-4 acceptance).
    2. `test_origin_bloc_breakdown_ltu_routes_to_non_eu` — a row
       with `KILMES_SALIS='LTU'` and no `PIRM_REG_DATA_LT` lands in
       `Non-EU`, NOT `Domestic` (Decision 4 edge).
    3. `test_origin_bloc_breakdown_envelope_unchanged` — exactly 4
       items in fixed order `Domestic / EU / Non-EU / Unknown`,
       byte-stable.
    4. `test_origin_bloc_breakdown_empty_db_404` — byte-exact
       `{"detail": "no snapshots ingested yet"}` body.
  - Rewrite the SQL CASE inside `services.py:stats_origin_bloc_breakdown`:
    - Extract a private module-level helper
      `_classify_origin_bloc()` that returns the 4-bucket SQLAlchemy
      `case(...)` expression. The helper is a pure SQL builder — it
      takes no arguments and references `VehicleSnapshot.*` columns
      directly. This keeps the rule defined in ONE place; future
      callers (Wave 2 specs) can reuse it.
    - The new CASE per ADR-0025:
      ```python
      def _classify_origin_bloc():
          """Single-source-of-truth 4-bucket bloc CASE expression (ADR-0025).

          Decision tree (top-down):
              Domestic: PIRM_REG_DATA_LT IS NOT NULL
                       AND (PIRM_REG_DATA IS NULL OR PIRM_REG_DATA = PIRM_REG_DATA_LT)
                       AND (KILMES_SALIS IS NULL OR KILMES_SALIS = '')
              EU:       KILMES_SALIS IN EU_MEMBER_ISO3
              Non-EU:   KILMES_SALIS IS NOT NULL AND KILMES_SALIS != ''
                       (covers bare 'LTU' passthrough per Decision 4)
              Unknown:  residual
          """
          return case(
              (
                  (VehicleSnapshot.pirm_reg_data_lt.is_not(None))
                  & (
                      (VehicleSnapshot.pirm_reg_data.is_(None))
                      | (VehicleSnapshot.pirm_reg_data == VehicleSnapshot.pirm_reg_data_lt)
                  )
                  & (
                      (VehicleSnapshot.kilmes_salis.is_(None))
                      | (VehicleSnapshot.kilmes_salis == "")
                  ),
                  "Domestic",
              ),
              (VehicleSnapshot.kilmes_salis.in_(EU_MEMBER_ISO3), "EU"),
              (
                  (VehicleSnapshot.kilmes_salis.is_not(None))
                  & (VehicleSnapshot.kilmes_salis != ""),
                  "Non-EU",
              ),
              else_="Unknown",
          ).label("bucket")
      ```
    - Replace the inline `bucket_expr` block in
      `stats_origin_bloc_breakdown` (currently lines ~3816-3825)
      with a single call to the new helper. The outer envelope,
      `_BLOC_ORDER` constant, and Python post-pad logic stay
      byte-identical.
    - Update the function docstring's "Bucket assignment" decision-
      tree section to reflect the new rule.
    - The stale comment on `EU_MEMBER_ISO3` ("LTU intentionally
      excluded — it's the Domestic bucket, not the EU bucket") may
      be edited within this task's boundary to read "LTU intentionally
      excluded — Domestic is now derived from registration-date
      signals per ADR-0025; LTU passthrough routes to Non-EU per
      Decision 4". The frozenset membership stays UNCHANGED.
  - Do NOT touch any of the 5 sibling origin helpers
    (`stats_by_origin`, `stats_origin_by_year`,
    `stats_origin_by_county`, `stats_brand_by_origin`,
    `stats_avg_age_by_origin`) — REQ-5 / Decision 2 keeps them
    raw-`KILMES_SALIS`. Touching them is out of boundary.
  - After T06 lands, update the bloc-breakdown assertion in
    `test_stats_origins.py` (one-line: expected count distribution)
    — this is allowed within T06's boundary because T06 explicitly
    lists `test_stats_origins.py` is OUT OF SCOPE for code edits but
    the count update is the natural consequence of the helper
    rewrite. If the implementer prefers to keep boundaries strict,
    they MAY split this into a sub-step; document the decision in
    notes.md.

## T07 — Backend: refresh `test_age_mileage_stats.py` for new bucket distribution (REQ-7)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/test_age_mileage_stats.py`
- **Depends**: T04 (production-year helper now derived) AND T03
  (fixture refreshed)
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_age_mileage_stats.py -v`
  all green (~18 tests).
- **Description**:
  - Re-derive the per-bucket counts for the production-year-related
    tests against the refreshed fixture AND the new derived bucketing
    rule.
  - **Test impact** (test family — actual diff resolved against the
    new fixture):
    - Tests in the `test_*production_year*` family that previously
      pinned `GAMYBOS_METAI=2010 → bucket "2010"`: rewrite to drive
      the bucketing through `vehicle_age_years` + `snapshot_date`
      arithmetic. The expected bucket per row becomes
      `str(2026 - vehicle_age_years_resolved)` where
      `vehicle_age_years_resolved` follows the 3-tier fallback rule.
    - The "REQ-2 distinctness" test (a row with
      `GAMYBOS_METAI=2010 AND PIRM_REG_DATA_LT='2024-03-15'` lands
      in `"2010"` for `/by-production-year` and `"2024"` for
      `/by-first-lt-reg-year`): the production-year side flips to
      whatever the derived expression produces. If the row's
      `vehicle_age_years` resolves via tier 1 (`gamybos_metai`) to
      `2026 - 2010 = 16`, the bucket is `"2010"`. If the row gets
      a NULL `gamybos_metai` and tier-3 picks
      `pirm_reg_data_lt = '2024-03-15'` then `vehicle_age_years
      = 2026 - 2024 = 2`, the bucket is `"2024"`. Pick the row
      shape that exercises the SAME distinctness pin (production-
      year ≠ first-LT-reg-year) under the new rule.
    - Tests on the unrelated 5 endpoints (`/by-mileage`,
      `/age-mileage-matrix`, `/by-body-type`, `/avg-mileage-by-age`,
      `/high-mileage-segments`, plus the still-valid
      `/by-first-lt-reg-year` for the matrix axes) require integer-
      count updates ONLY for the rows the T03 fixture refresh added
      / removed; their test shapes stay valid.
    - Tests on `/by-first-lt-reg-year` are entirely UNCHANGED — that
      helper buckets on `pirm_reg_data_lt` (out of scope per design.md).
  - Do NOT modify any production code in this task — pure test-
    assertion alignment.

## T08 — Backend: extend `VehicleRow` projection with derived production year + source (REQ-2)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/queries.py` (extend
    `_build_row_page_query` SELECT projection — 2 new columns)
  - `backend/app/modules/vehicles/routes.py` (extend the per-row dict
    projection inside `vehicles_query` route — 2 new fields, with
    `production_year_derived` computed inline)
  - `backend/app/modules/vehicles/schemas.py` (extend `VehicleRow`
    Pydantic model — 2 new fields)
  - `backend/tests/vehicles/test_polish_data_quality.py` (extend with
    3 row-projection tests)
- **Depends**: T07 (all backend regressions green; row-projection
  layering is purely additive on top)
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_polish_data_quality.py -v -k "row_projection"`
  green (3 new tests: source=gamybos_metai, source=pirm_reg_data_lt,
  null-tier).
- **Description**:
  - Extend the polish test module with 3 NEW tests:
    1. `test_row_projection_source_gamybos_metai` — seed a row whose
       3-tier fallback resolves to `'gamybos_metai'`; POST
       `/vehicles/query`; assert the response row carries
       `production_year_derived = snapshot_year - vehicle_age_years`
       AND `vehicle_age_years_source = 'gamybos_metai'` AND raw
       `gamybos_metai` is unchanged.
    2. `test_row_projection_source_pirm_reg_data_lt` — same with the
       tier-3 source.
    3. `test_row_projection_null_tier` — a row with NULL
       `vehicle_age_years` carries `production_year_derived = None`
       AND `vehicle_age_years_source = None` AND `gamybos_metai`
       value passthrough (whatever it was on the source row).
  - Extend `_build_row_page_query` in `queries.py`:
    - Add 2 columns to the `select(...)` projection:
      `VehicleSnapshot.vehicle_age_years.label("vehicle_age_years")`
      AND
      `VehicleSnapshot.vehicle_age_years_source.label("vehicle_age_years_source")`.
    - The 3 LEFT JOINs and WHERE clause stay UNCHANGED.
    - The sort / pagination block stays UNCHANGED.
  - Extend the route-layer dict projection in
    `routes.py:vehicles_query` (currently lines 1175-1196):
    - Compute `production_year_derived` inline:
      ```python
      production_year_derived = (
          (resolved.year - row.vehicle_age_years)
          if row.vehicle_age_years is not None
          else None
      )
      ```
      where `resolved` is the snapshot-date already in scope (the
      orchestrator returns `result["snapshot_date"]`).
    - Add 2 keys to the row dict:
      `"production_year_derived": production_year_derived` AND
      `"vehicle_age_years_source": row.vehicle_age_years_source`.
    - The 12 existing keys stay UNCHANGED.
  - Extend `VehicleRow` Pydantic model in `schemas.py`:
    - Add 2 fields after `dae_statusas_code`:
      ```python
      production_year_derived: int | None
      vehicle_age_years_source: str | None
      ```
    - Update the docstring to document the two new fields per ADR-0028.
  - Do NOT remove `gamybos_metai` from the row projection or schema
    (Decision 3).

## T09 — Frontend: extend `VehicleRow` TS type + table cell render + footer note (REQ-3)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/lib/fleet.ts` (extend `VehicleRow` TS interface)
  - `frontend/src/routes/_layout/fleet.explore.tsx` (replace 1 cell
    + add 1 footer note)
  - One frontend test file — pick the existing nearest one. Search
    order: `frontend/src/routes/_layout/-fleet.explore.test.tsx` →
    `frontend/src/components/FleetDatabase/*.test.tsx` →
    `frontend/src/lib/fleet.test.ts`. If none of those exist,
    create `frontend/src/routes/_layout/-fleet.explore.test.tsx`
    (the `-` prefix is mandatory inside `routes/_layout/` so
    TanStack Router doesn't treat the test as a route).
- **Depends**: T08 (backend wire shape ready)
- **Accept**: `cd frontend && npx vitest run <test-file-from-boundary>`
  green AND `cd frontend && npm run lint && npm run build` green.
- **Description**:
  - Write 4 failing vitest assertions first (TDD):
    1. Mount the table with a row carrying
       `vehicle_age_years_source: "gamybos_metai"`,
       `production_year_derived: 2018`. Assert
       `getByText("2018")` is in the DOM AND
       `queryByText("2018*")` is NOT.
    2. Mount with `vehicle_age_years_source: "pirm_reg_data"`,
       `production_year_derived: 2018`. Assert `getByText("2018*")`
       is in the DOM.
    3. Mount with `production_year_derived: null`. Assert the cell
       text is `"—"` (em-dash, U+2014).
    4. Mount with any populated row; assert
       `getByText("* estimated from first registration date when
       production year is missing in source data")` is in the DOM
       (footer note byte-exact, frozen string).
  - Extend `VehicleRow` in `frontend/src/lib/fleet.ts`:
    ```ts
    export interface VehicleRow {
      // ...existing 12 fields unchanged, including gamybos_metai...
      production_year_derived: number | null
      vehicle_age_years_source: string | null
    }
    ```
  - In `frontend/src/routes/_layout/fleet.explore.tsx`:
    - Hoist the frozen footer string into a module-level `const`:
      ```ts
      const PRODUCTION_YEAR_FOOTER_NOTE =
        "* estimated from first registration date when production year is missing in source data"
      ```
    - Replace the cell render at line ~295 (the current
      `<Table.Cell>` containing `formatInt(row.gamybos_metai)`)
      with the new logic. The cell now reads:
      ```tsx
      <Table.Cell
        color="ui.text.primary"
        style={{ fontVariantNumeric: "tabular-nums" }}
      >
        {row.production_year_derived === null
          ? "—"
          : row.vehicle_age_years_source === "gamybos_metai"
            ? formatInt(row.production_year_derived)
            : `${formatInt(row.production_year_derived)}*`}
      </Table.Cell>
      ```
      The column header text (`GAMYBOS_METAI`) stays UNCHANGED to
      avoid header-text drift on the v1 table — the asterisk is
      surfaced at the cell level. (Future polish-fleet-database
      may rename the column.)
    - Add a `<Text>` footer note BELOW the existing pagination row
      (or between the `<Table.Root>` close tag and the pagination
      `<HStack>`):
      ```tsx
      <Text fontSize="sm" color="ui.text.secondary" px={4} pt={2}>
        {PRODUCTION_YEAR_FOOTER_NOTE}
      </Text>
      ```
      Theme tokens only (Chakra v3 + `ui.text.secondary` per
      ADR-0021 / CLAUDE.md rule a). Asterisk is the literal `*`
      character (Unicode `U+002A`), not a glyph.
  - Do NOT regenerate the OpenAPI client. The `fleet.ts` file is the
    hand-rolled mirror per the established convention.
  - Do NOT add mobile-responsive breakpoints (CLAUDE.md hard rule:
    desktop-only).

## T10 — End-to-end integration test covering REQ-1..REQ-7 + final gate

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/vehicles/test_polish_data_quality.py` (extend with
    one final integration test)
- **Depends**: T09
- **Accept**:
  - `cd backend && uv run pytest backend/tests/vehicles/test_polish_data_quality.py -v`
    green (the final integration test passes alongside all earlier
    tests in the module).
  - `make check-backend` green (full backend gate per lean-mode
    end-of-spec rule).
  - `make check-frontend` green (full frontend gate).
- **Description**:
  - Add ONE final integration test
    `test_polish_data_quality_end_to_end` that exercises every REQ
    in a single run against the seeded fixtures. Test body:
    1. Seed BOTH refreshed fixtures (`sample-origins.csv` for the
       bloc test, `sample-age-mileage.csv` for the row-projection +
       production-year tests). Use 2 distinct snapshot dates so the
       assertions are scoped cleanly.
    2. Hit `GET /api/v1/vehicles/stats/by-production-year` against
       the age-mileage snapshot. Assert (REQ-1):
       - 33 items in the byte-stable sequence.
       - Bucket distribution matches a Python-computed reference
         using `snapshot_year - vehicle_age_years` per row.
       - The "Unknown" bucket count equals the count of NULL
         `vehicle_age_years` rows (~3% of fixture).
    3. Hit `POST /api/v1/vehicles/query` against the age-mileage
       snapshot with no filters. Assert (REQ-2):
       - Every row carries the new `production_year_derived` and
         `vehicle_age_years_source` fields.
       - Raw `gamybos_metai` is unchanged in name, type, and value.
       - At least one row has `vehicle_age_years_source ==
         'gamybos_metai'`, at least one has `'pirm_reg_data_lt'`,
         and at least one has `null` (covering Decision 3 and the
         3-tier fallback).
    4. Hit `GET /api/v1/vehicles/stats/origin-bloc-breakdown`
       against the origins snapshot. Assert (REQ-4):
       - 4 items in fixed order `Domestic / EU / Non-EU / Unknown`.
       - Domestic count > 0 (regression guard).
       - The LTU-passthrough row is NOT counted in Domestic
         (Decision 4).
    5. Empty-DB-404 (REQ-1, REQ-4 acceptance + Decision 5) — already
       covered by T04 + T06's individual tests; this final test
       does NOT need to repeat them. Reference them in a comment.
    6. REQ-5 (other origin endpoints stay raw-`KILMES_SALIS`) —
       covered by T05's regression sweep against the refreshed
       fixture; this final test does NOT need to re-hit those 5
       endpoints. Reference T05 in a comment.
    7. REQ-6 (fixture refresh) — covered by T02 + T03's fixture-shape
       assertions. Reference them in a comment.
    8. REQ-7 (regression) — covered by `make check-backend` at the
       end-of-spec gate. The assertion `make check-backend` green is
       the final REQ-7 contract.
  - The frontend REQ-3 contract is asserted by T09's vitest tests;
    the end-of-spec `make check-frontend` gate confirms the regression
    sweep.
  - After the test passes locally, the implementer runs the full
    end-of-spec gate: `make check-backend && make check-frontend`.
    Both must be green; lean-mode protocol says per-task scoped
    `pytest -k` runs are sufficient for in-spec iteration but the
    last task drops back to the full gate.
  - On end-of-spec gate failure, file findings into
    `docs/specs/polish-data-quality/notes.md` for review and
    iterate from the failing task.

---

## Implementation notes

Appended by implementer / debugger / qa-engineer. One section per task.

### T01 notes

- **Attempt 1**: passed.
- Created `backend/tests/vehicles/test_polish_data_quality.py` with the
  REQ-1 RED test `test_production_year_buckets_on_derived_field`. Mirrored
  the import + login + httpx harness from `test_age_mileage_stats.py`
  verbatim (F401 model imports, `SQLAlchemyUserDatabase` user seed,
  `ASGITransport` AsyncClient, dependency-override `get_db` +
  `login_rate_limiter`).
- Seeded 2 `VehicleSnapshot` rows directly via the ORM (no fixture CSV
  ingestion — production code is untouched on T01) plus 1 succeeded
  `ImportLog` so `resolve_snapshot_date` returns the pinned
  `2026-01-01`. Row A: `gamybos_metai=1990, vehicle_age_years=5,
  vehicle_age_years_source='pirm_reg_data_lt'` (expected bucket
  `"2021"` under ADR-0028, expected `"1990"` under the OLD rule).
  Row B: `gamybos_metai=2020, vehicle_age_years=None, source=None`
  (expected `"Unknown"` under ADR-0028, expected `"2020"` under the
  OLD rule). Test asserts envelope shape (33 items, byte-stable
  sequence) + bucket counts under the NEW rule + zero counts under
  the OLD rule.
- **RED state confirmed**: test executes past login + seed + HTTP call
  + envelope-shape assertion, then fails on
  `assert by_bucket["2021"] == 1` (got 0). That's the exact failure
  T04 will fix when it rewrites `stats_by_production_year` to bucket
  on `(snapshot_year - vehicle_age_years)`. Pytest output:
  `1 failed in 3.98s` — `AssertionError: Row A (vehicle_age_years=5,
  source='pirm_reg_data_lt') must land in bucket '2021' under
  ADR-0028; got count 0 — assert 0 == 1`.
- **Note**: the Accept command in tasks.md cites
  `cd backend && uv run pytest backend/tests/...`. From `cd backend`
  the relative path is `tests/...` (the doubled `backend/backend/`
  prefix returns "file or directory not found"). Ran the test as
  `cd backend && uv run pytest tests/vehicles/test_polish_data_quality.py::...`
  — same effective scope. Future tasks: same path adjustment applies
  (planner should consider rewriting all Accept commands without
  the leading `backend/` segment, but that's a tasks.md polish, not
  in-scope for T01).
- No production code touched. Boundary held (only the new test file).
- No commit per spec convention ("NO auto-commit for this spec —
  implementer leaves the working tree dirty for human review").

### T02 notes

- **Attempt 1**: passed.
- Wrote failing fixture-shape test `test_origins_fixture_covers_all_blocs`
  first (RED): pure-Python mirror of the ADR-0025 4-bucket CASE
  (`_classify_origin_bloc_py`) iterates the CSV via `csv.DictReader` (no
  DB) and asserts ≥1 row in each of `Domestic / EU / Non-EU / Unknown`,
  ≥1 LTU row exists, every LTU row classifies into Non-EU, ≥1 LTU row
  has empty `PIRM_REG_DATA_LT` (the actual passthrough shape Decision 4
  is meant to exercise), 69-column header preserved, and ≤30 rows
  total. RED state confirmed: pre-refresh fixture distribution was
  `{Domestic: 0, EU: 10, Non-EU: 9, Unknown: 1}` → first assertion
  trips on Domestic≥1.
- Refreshed `sample-origins.csv`: kept all 20 existing rows (their
  EU/Non-EU/Unknown classifications are stable under ADR-0025) and
  appended 3 new rows: `RENAULT,CLIO` (Domestic — `PIRM_REG_DATA`
  empty, `PIRM_REG_DATA_LT=2017-08-15`, `KILMES_SALIS=''`),
  `TOYOTA,COROLLA` (Domestic — `PIRM_REG_DATA == PIRM_REG_DATA_LT
  = 2021-09-20`, `KILMES_SALIS=''`), `NISSAN,QASHQAI` (LTU
  passthrough — `KILMES_SALIS=LTU`, `PIRM_REG_DATA_LT=''`,
  `PIRM_REG_DATA=2018-04-15`). Final distribution: Domestic=2, EU=10,
  Non-EU=10, Unknown=1, total 23 rows (well under the ≤30 ceiling).
  Note: existing row 2 `AUDI,A4` already has `KILMES_SALIS=LTU` AND a
  `PIRM_REG_DATA_LT` — it lands in Non-EU because `KILMES_SALIS != ''`
  fails the Domestic predicate. The new `NISSAN,QASHQAI` row exercises
  the **passthrough** edge proper (LTU + no LT-side reg date), which
  is what Decision 4 hinges on.
- 69-column publisher header preserved verbatim (copied byte-for-byte
  from the existing fixture's first line). All 23 data rows verified
  at 69 columns each via awk.
- Ruff auto-fixed import ordering (moved `from app.modules.vehicles.services
  import EU_MEMBER_ISO3` into the existing `app.*` import block) and
  reformatted whitespace. No manual reverts — the auto-fix is the
  canonical layout.
- Boundary held: only `backend/tests/vehicles/fixtures/sample-origins.csv`
  and `backend/tests/vehicles/test_polish_data_quality.py` modified. No
  production code touched.
- T01's RED test (`test_production_year_buckets_on_derived_field`)
  remains RED as expected — that's T04's job to flip. Confirmed by
  running the full module: 1 passed (T02), 1 failed (T01 RED).
- **Side effect**: `backend/tests/vehicles/test_stats_origins.py`
  is now broken because its assertions are pinned to the OLD 20-row
  fixture distribution (and to `LTU → Domestic` semantics under the
  pre-ADR-0025 rule). T05 explicitly owns the rewrite — out of
  boundary for T02. Per lean-mode protocol I only ran the per-task
  scoped pytest, so this test_stats_origins.py drift is expected and
  documented for the T05 implementer.
- Per lean-mode + spec convention ("NO auto-commit for this spec"),
  no commit created — working tree left dirty for human review.

### T03 notes

- **Attempt 1**: passed.
- Wrote failing test `test_age_mileage_fixture_covers_source_tiers` first
  (TDD RED): pure-Python mirror of the 3-tier `vehicle_age_years` fallback
  ladder (`_vehicle_age_years_source_py`) iterates the CSV via
  `csv.DictReader` (no DB) and asserts ≥1 row in each of `gamybos_metai
  / pirm_reg_data / pirm_reg_data_lt`, plus 69-column header preserved
  and ≤30 row scannability ceiling. RED state confirmed: pre-refresh
  fixture distribution was `{gamybos_metai: 27, pirm_reg_data: 1,
  pirm_reg_data_lt: 0, None: 0}` → assertion trips on
  `pirm_reg_data_lt >= 1`. The existing `pirm_reg_data` tier coverage
  is already provided by row 27 (JEEP WRANGLER: NULL `GAMYBOS_METAI` +
  populated `PIRM_REG_DATA = 2013-04-12` + populated `PIRM_REG_DATA_LT
  = 2013-05-01`).
- Refreshed `sample-age-mileage.csv`: appended **one** new row,
  `LADA,NIVA` — body type `Visureigis` (existing top-N body type, not a
  new distinct value), `GAMYBOS_METAI=''`, `PIRM_REG_DATA=''`,
  `PIRM_REG_DATA_LT=2018-08-15`, `RIDA=''` (NULL),
  `KILMES_SALIS=''`. This row alone covers the missing
  `pirm_reg_data_lt` tier; combined with JEEP WRANGLER (existing tier-2
  row) + 27 existing tier-1 rows, all 3 source-tier branches are now
  exercised. Final distribution: `{gamybos_metai: 27, pirm_reg_data: 1,
  pirm_reg_data_lt: 1, None: 0}`, total 29 rows (≤30 scannability cap).
- 69-column publisher header preserved verbatim. All 29 data rows
  verified at 69 columns each via `awk -F','`.
- **Drift minimization choices** (to keep T07's surface small):
  * **NULL `RIDA`** on the new row → `non-NULL RIDA` count stays at 27
    (preserves `test_stats_avg_mileage_by_age_populated_returns_7_buckets_with_avg`'s
    hardcoded `assert sum(count_with_rida) == 27` on
    `test_age_mileage_stats.py:1273`).
  * **Existing body type** `Visureigis` (not a new distinct value) →
    no churn in the top-8 distinct-body-type axis (currently 10
    distinct → still 10).
  * **Sub-200k RIDA** (NULL is fine) → row does NOT enter
    `/stats/high-mileage-segments`; the hardcoded `_EXPECTED_TOP_20`
    sequence on `test_age_mileage_stats.py:1328-1349` stays
    byte-stable. Confirmed: `test_stats_high_mileage_segments_*`
    tests still pass.
  * **Empty `KILMES_SALIS`** → no impact on `test_stats_origins.py`
    (different fixture file `sample-origins.csv`); nothing to
    document there.
- **T07 drift surface enumeration** (run `cd backend && uv run pytest
  tests/vehicles/test_age_mileage_stats.py -v` to reproduce). Exactly
  **3** test failures, all hardcoded-`28` sum assertions that need to
  flip to `29`:
  1. `test_stats_by_mileage_populated_returns_7_buckets_in_order`
     line 886 `assert sum(item["count"] for item in items) == 28` →
     should be `29` (LADA NIVA NULL RIDA → "Unknown" bucket +1).
  2. `test_stats_by_body_type_populated_returns_top8_plus_other`
     line 1116 `assert sum(item["count"] for item in items) == 28`
     → should be `29` (LADA NIVA `Visureigis` body type +1).
  3. `test_stats_by_production_year_zero_count_buckets_included`
     line 630 `assert by_bucket["Unknown"] == 1` → should be `2`
     (LADA NIVA NULL `GAMYBOS_METAI` → "Unknown" production-year
     bucket under the OLD raw-`gamybos_metai` rule still in force
     until T04 ships). Note: this assertion will flip again under
     ADR-0028's derived rule once T04 lands — LADA NIVA's
     `vehicle_age_years` derives via tier 3 to `2026 - 2018 = 8`,
     so under the NEW rule it lands in `"2018"` bucket, NOT
     `"Unknown"`. T07 needs to align this assertion with the rule
     in force at the time it runs (post-T04).
- **T07 drift surface DID grow but only minimally** — exactly the 3
  hardcoded-count assertions above. The fixture-shape test
  (`test_fixture_shape` at `test_age_mileage_stats.py:261`) re-reads
  the CSV on each run so it auto-adapts and still passes. Other oracle-
  driven tests (matrix sum, mileage oracle, body-type oracle) re-derive
  expected counts from the fixture and still pass.
- **`test_age_mileage_fixture_covers_source_tiers`** (the new T03
  test) passes; T01's intended-RED test
  (`test_production_year_buckets_on_derived_field`) remains RED as
  designed (T04's job to flip).
- Boundary held: only
  `backend/tests/vehicles/fixtures/sample-age-mileage.csv` and
  `backend/tests/vehicles/test_polish_data_quality.py` modified. No
  production code touched.
- Per lean-mode + spec convention ("NO auto-commit for this spec"),
  no commit created — working tree left dirty for human review.

### T04 notes

- **Attempt 1**: passed.
- Rewrote `stats_by_production_year` in
  `backend/app/modules/vehicles/stats.py` to GROUP BY the derived
  expression `literal(snapshot_date.year) - VehicleSnapshot.vehicle_age_years`
  instead of raw `gamybos_metai`. Used a function-local
  `from sqlalchemy import literal` (mirrors the existing import shape
  used elsewhere in this file at lines 812 / 1256 / 1396 / 1962 — keeps
  the module's top-level import block lean). The shared
  `_stats_by_year_histogram` helper and the 33-label
  `_year_histogram_buckets` sequence stayed UNCHANGED — they already
  accept arbitrary year-column SQL expressions (sibling
  `stats_by_first_lt_reg_year` passes
  `func.extract('year', PIRM_REG_DATA_LT)` through the same path).
  NULL detection in the shared CASE stayed put — integer subtraction
  with NULL operand returns NULL under three-valued logic, so the
  existing `year_column.is_(None) → "Unknown"` first-WHEN routes
  NULL-tier rows correctly without any helper change.
- Updated the function's docstring to reflect the new ADR-0028
  bucketing semantic (production-year derived from
  `snapshot_year - vehicle_age_years`), including the SQL three-
  valued-logic note for NULL handling.
- Added 3 new tests to
  `backend/tests/vehicles/test_polish_data_quality.py` per the task
  contract:
  1. `test_production_year_envelope_shape_unchanged` — 33-item byte-
     stable sequence, snapshot_date echoed, every count is `int`.
  2. `test_production_year_distinctness` — load-bearing pin: a row
     with `gamybos_metai=2010` AND `vehicle_age_years=8` (snapshot
     pinned to 2026-01-01) lands in `"2018"` (= 2026 - 8), with
     `"2010"` (raw column's bucket) staying empty. Proves the helper
     buckets on the derived expression, not raw column.
  3. `test_production_year_empty_db_404` — byte-exact
     `{"detail": "no snapshots ingested yet"}` body when no
     successful imports exist (verifies the 404-vs-200 contract at
     the route layer is unperturbed by the helper rewrite).
- **Test fix folded in (in-boundary)**: the T01 RED test
  `test_production_year_buckets_on_derived_field` shipped with two
  regression-guard assertions that referenced bucket label `"1990"`
  for Row A's raw `gamybos_metai=1990`. Under snapshot_year=2026, the
  histogram window is 1996..2026 — a row with raw `gamybos_metai=1990`
  collapses into the `">30 yrs"` overflow under the OLD rule, NOT a
  literal `"1990"` bucket. T01's earlier assertion
  (`assert by_bucket["2021"] == 1`) trips first under the OLD rule,
  so the buggy `by_bucket["1990"]` lookup was never reached and the
  RED state masked it. Under the NEW rule (T04) the earlier assert
  goes GREEN, the `KeyError: '1990'` surfaced, and I replaced it with
  `assert by_bucket[">30 yrs"] == 0` — the actually correct
  regression guard for Row A. Row B's `gamybos_metai=2020` IS in the
  window, so its `assert by_bucket["2020"] == 0` regression guard was
  already correct. Boundary-wise this is in-scope: T04's boundary
  lists `test_polish_data_quality.py` with "extend" semantics, and
  the planner's spec explicitly says "the T01 RED test should now
  GREEN" — fixing T01's bucket-label typo to make that contract real
  is part of the rewrite.
- For my new distinctness test, picked `gamybos_metai=2010`
  (in-window) so the regression guard (`by_bucket["2010"] == 0`) reads
  from a real labeled bucket — avoids the same overflow-vs-labeled
  bucket pitfall that T01 ran into.
- Boundary held: only
  `backend/app/modules/vehicles/stats.py` and
  `backend/tests/vehicles/test_polish_data_quality.py` modified. Did
  not touch `services.py` (T06's territory), did not touch the shared
  histogram helpers, did not touch `stats_by_first_lt_reg_year`
  sibling, did not regenerate `routeTree.gen.ts` or OpenAPI client
  (no wire-shape change).
- Per lean-mode + spec convention ("NO auto-commit for this spec"),
  no commit created — working tree left dirty for human review.
- **Side effect — surface for the reviewer**: this rewrite WILL break
  the existing `test_age_mileage_stats.py` production-year tests that
  pin specific raw-`gamybos_metai`-derived counts (see T03 notes for
  the enumerated drift surface — the
  `test_stats_by_production_year_zero_count_buckets_included`
  assertion in particular will flip from `Unknown == 1` to
  `Unknown == 0` because LADA NIVA's NULL `GAMYBOS_METAI` row now
  derives `vehicle_age_years=8` via tier 3 and lands in `"2018"`
  instead of `"Unknown"`). T07 owns that fix; per lean-mode I only
  ran the per-task scoped pytest so this drift is documented, not
  fixed here.

### T05 notes

- **Attempt 1**: passed.
- Re-derived per-bucket counts for all 6 origin endpoints against the
  refreshed 23-row `sample-origins.csv` (T02). Updated 6 populated tests
  in-place; 13 other tests (3 empty-DB-404s, 1 non-existent-snapshot, 6
  schema round-trip, 3 integration validators) needed no changes. Final
  result: 19 tests, all green. (User's prompt mentioned ~30 — actual
  module size is 19; the count discrepancy is a planner estimate.)
- **Per-endpoint count diff summary** (rough sense; ~15 integer assertion
  edits + ~6 docstring blocks):
  * **stats_by_origin** (REQ-1): top-15 named=15 (was DEU + 14 singletons,
    now DEU + LTU + 13 singletons), Other=3 (unchanged numerically),
    Unknown=1 → **3** (3 empty-KILMES_SALIS rows: OPEL, RENAULT, TOYOTA
    COROLLA), total=20 → **23**. Added top-2 ordering pin (LTU at index 1)
    for stronger regression guard on the new tied-top-2 picker behavior.
  * **stats_origin_by_year** (REQ-2): top-5 set unchanged (DEU + AUS, CAN,
    CHE, CZE) because the picker filters on `pirm_reg_data_lt IS NOT NULL`
    AND non-empty `kilmes_salis`, so NISSAN's LTU passthrough row is
    excluded from the picker — LTU stays at count=1, doesn't make top-5.
    Added 2017 cell (`Other:1` for RENAULT) and new 2021 row (`Other:1`
    for TOYOTA COROLLA). 2024 Other count grows from 5 → 5 (unchanged —
    new rows landed in 2017/2021 not 2024). Wait, 2024 stayed at Other=5
    actually because no new rows landed in 2024. Recap: total per-year
    sum 20 → **22** (NISSAN excluded for empty PIRM_REG_DATA_LT).
  * **stats_origin_by_county** (REQ-3): top-10 set flips — JPN (was in
    top-10) bumped out by LTU (count=2). New cell `(VIL, LTU): 2`
    (rows 1 + 23). Non-top-10 swaps: removed LTU, added JPN. 11 non-zero
    cells (same count, different membership).
  * **stats_brand_by_origin** (REQ-4): top-10 brands re-derived — TOYOTA
    flips to count=3 (rows 13/JPN, 20/AUS, 22/empty), claims #1. AUDI
    drops to #2 (count=2 — same value, swapped origin set: now LTU=1 +
    CHE=1). VOLKSWAGEN drops to #4. Top-5 origins shift to
    `["DEU", "LTU", "AUS", "CAN", "CHE"]` because the brand-by-origin
    helper's origin picker doesn't filter on PIRM_REG_DATA_LT (unlike
    REQ-2). All 10 brand rows recomputed. OPEL (formerly in top-10
    1-count tier as "OPEL > FORD" alpha-loser) is still out, joined by
    HYUNDAI/MINI/NISSAN/PEUGEOT/RENAULT/SEAT.
  * **stats_avg_age_by_origin** (REQ-5): top-10 set flips — JPN bumped
    out by LTU (count=2). LTU avg age = 12.0 (AUDI A4 age 16 + NISSAN
    age 8). Added top-2 ordering pin (LTU at index 1).
  * **stats_origin_bloc_breakdown** (REQ-6): kept OLD pre-ADR-0025 rule's
    expected counts since the helper rewrite ships in T06. New counts
    under OLD rule: `{Domestic: 2, EU: 10, Non-EU: 8, Unknown: 3}`,
    total=23. Added explicit comment block + `TODO(T06)` marker pinned
    on `_FIXTURE_BLOC_COUNTS` documenting the post-T06 flip target:
    `{Domestic: 2 (different rows: RENAULT+TOYOTA COROLLA), EU: 10
    (unchanged), Non-EU: 10 (LTU rows now route here), Unknown: 1
    (only OPEL — its PIRM_REG_DATA mismatches PIRM_REG_DATA_LT)}`.
- **No regression-guard test for LTU passthrough added in T05**. Per the
  task strategy ("leave the assertion shape but document in code comment
  that T06 will flip the expected count"), the dedicated
  `test_origin_bloc_breakdown_ltu_routes_to_non_eu` test belongs to T06's
  boundary in `test_polish_data_quality.py`. Adding it now would be RED
  under the OLD rule still in force (LTU → Domestic), violating T05's
  "ALL GREEN" Accept gate. T06 will own it.
- **Critical flag for T06**: the `_FIXTURE_BLOC_COUNTS` dict at line ~1067
  needs the count flip per the inline `TODO(T06)` comment. The
  populated bloc-breakdown test (`test_stats_origin_bloc_breakdown_
  populated_four_buckets_fixed_order`) is the ONE assertion in this file
  that requires a numerical update post-T06. Everything else stays
  byte-stable across the T06 helper rewrite (the 5 sibling origin
  endpoints use raw `KILMES_SALIS`, untouched by the helper change).
- **No production code touched**. Boundary held: only
  `backend/tests/vehicles/test_stats_origins.py` modified (15
  assertions/value-table edits + 6 docstring/comment block updates).
- **pytest output**: `19 passed in 9.22s`. `ruff check` + `ruff format
  --check` both clean.
- Per lean-mode + spec convention ("NO auto-commit for this spec"), no
  commit created — working tree left dirty for human review.

### T06 notes

- **Attempt 1**: passed.
- Extracted `_classify_origin_bloc()` private module-level helper in
  `backend/app/modules/vehicles/services.py` (sits just above
  `stats_origin_bloc_breakdown`, after `_BLOC_ORDER`). Pure SQL builder,
  no arguments — references `VehicleSnapshot.*` columns directly. Returns
  the SQLAlchemy `case(...).label("bucket")` expression encoding the
  ADR-0025 4-bucket decision tree verbatim per the prompt:
  Domestic (registration-date predicate) → EU
  (`KILMES_SALIS IN EU_MEMBER_ISO3`) → Non-EU
  (`KILMES_SALIS IS NOT NULL AND != ''`, catches bare LTU passthrough
  per Decision 4) → Unknown (residual via `else_`).
- Replaced the inline `bucket_expr` block in
  `stats_origin_bloc_breakdown` with `bucket_expr = _classify_origin_bloc()`.
  The outer envelope (`_BLOC_ORDER`, the SELECT/GROUP BY shape, the
  `BlocBreakdownItem` post-pad loop, the `StatsOriginBlocBreakdown`
  return) is byte-stable — only the CASE itself changed.
- Refreshed the function docstring to reflect the new ADR-0025 decision
  tree + the helper-extraction note. Refreshed the stale `EU_MEMBER_ISO3`
  comment per the prompt: "LTU intentionally excluded — Domestic is now
  derived from registration-date signals per ADR-0025; LTU passthrough
  routes to Non-EU per Decision 4". Frozenset membership UNCHANGED
  (`test_eu_member_iso3.py` still green; only set-equality is pinned,
  not comment text).
- Added 4 new tests to `backend/tests/vehicles/test_polish_data_quality.py`
  per the planner contract:
  1. `test_origin_bloc_breakdown_domestic_nonzero` — populated
     fixture; pins Domestic > 0 + the hand-computed Domestic == 2
     (RENAULT CLIO + TOYOTA COROLLA). Note: Domestic == 2 happens to
     also be true under the OLD rule (2 LTU rows → Domestic under
     pre-ADR-0025), so this test alone is NOT a load-bearing
     regression guard against pre-ADR-0025; the LTU-passthrough test
     below carries that contract.
  2. `test_origin_bloc_breakdown_ltu_routes_to_non_eu` — load-bearing
     assertion. Seeds a single synthetic row with `KILMES_SALIS='LTU'`
     and `pirm_reg_data_lt=None` (no LT-side reg date); asserts
     Non-EU == 1 AND Domestic == 0. This is the actual Decision-4
     edge: under the OLD rule this row would have landed in Domestic.
  3. `test_origin_bloc_breakdown_envelope_unchanged` — populated
     fixture; pins 4 items in fixed order Domestic/EU/Non-EU/Unknown,
     all ints, all >= 0, AND the exact post-T06 distribution
     `{Domestic: 2, EU: 10, Non-EU: 10, Unknown: 1}` summing to 23.
  4. `test_origin_bloc_breakdown_empty_db_404` — byte-exact
     `{"detail": "no snapshots ingested yet"}`. Verifies the
     route-layer 404-vs-200 contract is unperturbed by the helper
     rewrite.
- TDD RED state confirmed before the helper rewrite: tests 2 + 3
  failed in the expected way (test 2 — Non-EU == 0 vs expected 1;
  test 3 — got `{Non-EU: 8, Unknown: 3}` vs expected `{Non-EU: 10,
  Unknown: 1}`). Test 1 passed coincidentally under the OLD rule
  (LTU=2 rows happen to give Domestic=2), and test 4 was always
  green (404 contract is at the route layer, not the helper). After
  the helper rewrite, all 4 are green.
- Folded in the T05 deferred update in
  `backend/tests/vehicles/test_stats_origins.py`: flipped
  `_FIXTURE_BLOC_COUNTS` from
  `{Domestic: 2, EU: 10, Non-EU: 8, Unknown: 3}` to
  `{Domestic: 2, EU: 10, Non-EU: 10, Unknown: 1}` and removed the
  `TODO(T06)` comment. Refreshed the surrounding header-comment
  block (the long "/stats/origin-bloc-breakdown" section) to drop
  the OLD-rule narrative and document the new ADR-0025 distribution
  inline. Also refreshed the populated test's docstring (dropped the
  "OLD rule still in force" line).
- **Boundary held**. Touched files (3, all listed in T06's boundary):
  * `backend/app/modules/vehicles/services.py` — only
    `_classify_origin_bloc()` added + `stats_origin_bloc_breakdown`
    body/docstring rewritten + the EU_MEMBER_ISO3 stale comment
    refreshed. The 5 sibling origin helpers UNTOUCHED. The
    `EU_MEMBER_ISO3` frozenset membership UNTOUCHED.
  * `backend/tests/vehicles/test_polish_data_quality.py` — extended
    with the 4 new tests + the `_STATS_ORIGIN_BLOC_BREAKDOWN`
    constant + the `_ingest_origins_fixture` helper. No existing
    tests modified.
  * `backend/tests/vehicles/test_stats_origins.py` — only the
    `_FIXTURE_BLOC_COUNTS` dict + the surrounding header comment +
    the populated test's docstring. No assertion logic changed.
- pytest results: `cd backend && uv run pytest
  tests/vehicles/test_polish_data_quality.py -v -k "origin_bloc"` —
  4 passed. `cd backend && uv run pytest
  tests/vehicles/test_stats_origins.py -v` — 19 passed
  (`test_stats_origin_bloc_breakdown_populated_four_buckets_fixed_order`
  is the one consuming the count flip). `ruff check` + `ruff format
  --check` both clean on all 3 touched files.
- **Reviewer surface — no risks identified, but worth flagging**:
  * The `_classify_origin_bloc()` helper uses
    `def _classify_origin_bloc():  # type: ignore[no-untyped-def]`.
    The SQLAlchemy `case()` return type is generic and pinning a
    proper return type would require importing `ColumnElement[str]`
    from `sqlalchemy.sql.elements`. The `# type: ignore` matches the
    style elsewhere in the file (e.g. inline `case`/`func` builders
    inside other stats helpers). Easy to relax with an explicit
    annotation later; no behavior implication.
  * Test #1 (`domestic_nonzero`) is a slightly weaker regression
    guard than the planner's prompt suggested (Domestic > 0 also
    holds under the OLD rule because the fixture has 2 LTU rows). I
    added the additional pin `Domestic == 2` to make it stronger,
    but the genuinely load-bearing pre-ADR-0025-vs-post regression
    guard is the LTU-passthrough test (#2). Documented in the test
    docstrings.
- Per spec convention ("NO auto-commit for this spec"), no commit
  created — working tree left dirty for human review.

### T07 notes

- **Attempt 1**: passed.
- Pre-edit baseline: `cd backend && uv run pytest
  tests/vehicles/test_age_mileage_stats.py -v` → **3 failed, 24
  passed**. The 3 failures matched T03's pre-enumerated drift surface
  exactly:
  1. `test_stats_by_mileage_populated_returns_7_buckets_in_order` —
     `assert sum(item["count"]) == 28` ❌ (got 29: LADA NIVA NULL RIDA
     → "Unknown" mileage bucket +1).
  2. `test_stats_by_body_type_populated_returns_top8_plus_other` —
     `assert sum(item["count"]) == 28` ❌ (got 29: LADA NIVA
     `Visureigis` body type +1).
  3. `test_stats_by_production_year_zero_count_buckets_included` —
     populated_years dict pinned to OLD raw-`GAMYBOS_METAI` rule →
     mismatched under T04's ADR-0028 derived rule. JEEP WRANGLER
     (tier-2 PIRM_REG_DATA=2013-04-12 → vehicle_age_years=13) now
     populates "2013" instead of "Unknown"; LADA NIVA (tier-3
     PIRM_REG_DATA_LT=2018-08-15 → vehicle_age_years=8) populates
     "2018".
- **Edit summary** — touched only
  `backend/tests/vehicles/test_age_mileage_stats.py`. **5 logical
  edits**:
  * 2 simple integer-count flips: `28 → 29` at the mileage and
    body-type sum-sanity assertions (refreshed comments to reference
    LADA NIVA / T03).
  * 1 production-year-rule rewrite at
    `test_stats_by_production_year_zero_count_buckets_included`:
    re-derived the `populated_years` dict against the NEW derived
    expression (16 entries, total 28 in-window rows); flipped
    `"Unknown" == 1` to `"Unknown" == 0` (no NULL-tier rows after
    T03's LADA NIVA addition pulls the last NULL-resolution row,
    JEEP WRANGLER, into tier-2). `"2013"` count: 2 → 3 (JEEP
    WRANGLER joins). `"2018"` count: 2 → 3 (LADA NIVA joins).
    Refreshed the test docstring to call out ADR-0028 + T03.
  * 2 narrative comment refreshes: the module-level T04 docstring at
    file top and the section-header narrative block above the
    production-year tests, both updated to document the ADR-0028
    derived-bucketing rule and the JEEP WRANGLER / LADA NIVA tier
    resolutions.
- **Production-year-rule rewrites — count: 1** (the
  `_zero_count_buckets_included` test). Other production-year tests
  (`_populated_returns_33_buckets_chronological`,
  `_empty_db_returns_404`) needed no assertion changes — envelope
  shape and 404 contract are rule-invariant.
- **Integer-count assertion changes — count: 4** (3 hardcoded
  per-bucket counts in the populated_years dict + 2 sum-sanity
  assertions + 1 Unknown-bucket pin). Re-deriving `populated_years`
  was the load-bearing edit.
- **Tests on /by-first-lt-reg-year** (`_populated_returns_33_*`,
  `_distinct_from_production_year`, `_zero_count_buckets_included`,
  `_empty_db_returns_404`): UNCHANGED. The
  `_distinct_from_production_year` test verifies PORSCHE CAYENNE's
  `prod_by_bucket["2010"] == 3` still holds because PORSCHE's tier-1
  GAMYBOS_METAI=2010 derives `vehicle_age_years=16` →
  `2026 - 16 = 2010`, the same bucket as the raw column produces.
  The distinctness pin (`lt_reg_by_bucket["2010"] == 2`,
  `lt_reg_by_bucket["2024"] == 2`) survives intact because the
  first-LT-reg-year helper still buckets on
  `EXTRACT(YEAR FROM PIRM_REG_DATA_LT)`.
- **Tests on the 5 unrelated endpoints** (mileage, matrix, body-type,
  avg-mileage, high-mileage segments): only the 2 hardcoded sum
  assertions needed flipping. The matrix test's
  `expected_total = sum(non-Unknown mileage counts from oracle)`
  re-derives from the fixture so it auto-adapts (LADA NIVA's NULL
  RIDA lands in "Unknown" mileage which is excluded → matrix sum
  stays at 27, no edit needed). The avg-mileage test's
  `count_with_rida == 27` survives (29 rows minus 2 NULL RIDA rows =
  27, per T03 design intent). The high-mileage `_EXPECTED_TOP_20`
  sequence stays byte-stable (LADA NIVA NULL RIDA → excluded from
  the high-mileage filter, no churn in the top-20 ordering).
- **pytest output**: `27 passed in 13.34s` (was 24 passed / 3 failed
  baseline). `ruff check` + `ruff format --check` both clean on the
  touched file.
- **Boundary held**: only
  `backend/tests/vehicles/test_age_mileage_stats.py` modified. No
  production code touched. T07 is pure test-assertion alignment per
  the planner contract.
- Per spec convention ("NO auto-commit for this spec"), no commit
  created — working tree left dirty for human review.
- **No deviations from the planner's prompt**. The 3 hardcoded sum
  assertions T03 enumerated are exactly the set that needed flipping;
  no surprise drift surfaced.

### T08 notes

- Extended ``_build_row_page_query`` projection with 2 new columns
  (``vehicle_age_years`` + ``vehicle_age_years_source``); the 3 LEFT
  JOINs and sort/pagination block stayed UNCHANGED.
- Route layer now computes ``production_year_derived = snapshot_year -
  vehicle_age_years`` inline using ``result["snapshot_date"]`` (the
  orchestrator's resolved snapshot — surfaced via the response dict
  rather than a separately-named ``resolved`` local because the
  orchestrator's empty-DB path returns ``snapshot_date=None``; the
  route's empty-DB-404 short-circuit guarantees we never hit the
  ``None.year`` case in practice but the inline computation defensively
  also guards on ``resolved_snapshot is not None``).
- ``VehicleRow`` schema gained 2 nullable fields after
  ``dae_statusas_code``; raw ``gamybos_metai`` stays in the projection
  per Decision 3 (AI/ML downstream may want the publisher's raw value).
- One test-shape gotcha: ``vehicles_query`` has
  ``response_model_exclude_none=True``, so NULL-valued
  ``production_year_derived`` / ``vehicle_age_years_source`` drop from
  the JSON. The ``test_row_projection_null_tier`` assertion uses
  ``row.get(...)`` so it's tolerant of either serialization (key absent
  OR explicit null).
- Attempts: 1 (RED tests landed cleanly; one test needed a tiny
  ``.get(...)`` adjustment for the exclude-none case, then GREEN).
- Files touched: ``backend/app/modules/vehicles/queries.py``,
  ``backend/app/modules/vehicles/routes.py``,
  ``backend/app/modules/vehicles/schemas.py``,
  ``backend/tests/vehicles/test_polish_data_quality.py``.
- Test counts: 3 new ``row_projection`` tests pass; full vehicles
  suite (294 tests) green; ruff + mypy clean on the 3 backend files.

### T09 notes

- Added 4 vitest assertions to existing
  `frontend/src/routes/_layout/-fleet.explore.test.tsx` (option 1 of the
  search order — file already exists for T10/T12). New `describe` block
  "T09 (REQ-3 production-year cell)" covers tier-1 (no asterisk),
  tier-non-gamybos (with asterisk), null (em-dash), frozen footer note.
- Extended `VehicleRow` in `frontend/src/lib/fleet.ts` with
  `production_year_derived: number | null` +
  `vehicle_age_years_source: string | null` (mirrors T08 backend shape).
- Replaced the year cell in `frontend/src/routes/_layout/fleet.explore.tsx`
  with the REQ-3 ternary. Hoisted `PRODUCTION_YEAR_FOOTER_NOTE` to module
  scope and added a `<Text fontSize="sm" color="ui.text.secondary"
  px={4} pt={2}>` rendering it between the table and pagination row.
- **Deviation from task description**: the task said to use
  `formatInt(row.production_year_derived)` for the year. `formatInt`
  uses `Intl.NumberFormat("en-US")` which emits `"2,018"` for 2018 (with
  thousands-separator comma). REQ-3's visual contract is `{year}` /
  `{year}*` (e.g. "2018" / "2018*", no comma) and the task's own test
  assertions use `getByText("2018")` / `getByText("2018*")`. Resolved
  by rendering `String(row.production_year_derived)` instead — bare
  integer, no separator. The `tabular-nums` style on the cell still
  applies so columns align.
- **Necessary collateral edit outside boundary**: extending `VehicleRow`
  with required fields broke `frontend/src/lib/fleet.test.ts` two
  fixture object literals (TS errors `TS2739`). Backfilled the new
  fields type-only on those fixtures (no behavioral assertion change).
  This was unavoidable to keep `npx tsc --noEmit` green.
- Used `==` (loose equality) for the null check so `undefined` rows
  (existing T10/T12 fixtures that don't carry the new fields) also
  fall into the em-dash branch — defensive, prevents `"undefined*"`
  rendering when stale fixtures hit the cell.
- Accept check: `npx vitest run src/routes/_layout/-fleet.explore.test.tsx`
  → 11 passed (4 new + 7 existing). `npm run lint` → clean.
  `npm run build` → clean. `npx tsc --noEmit` → clean.
  `npx vitest run src/lib/fleet.test.ts` → 24 passed (collateral fixture
  edit didn't break anything).

### T10 notes

- Added one final integration test
  ``test_polish_data_quality_end_to_end`` that seeds BOTH refreshed
  fixtures on TWO distinct snapshot dates (age-mileage at 2026-01-01,
  origins at 2025-12-01) and asserts REQ-1 + REQ-2 + REQ-4 in a single
  run. REQ-5/6/7 coverage is delegated to T05 + T02/T03 + the
  end-of-spec gate respectively (referenced in module + test
  docstrings, not re-asserted here).
- Added two ingest helpers (``_ingest_age_mileage_fixture``,
  ``_ingest_origins_fixture_at``) and one Python-reference helper
  (``_compute_reference_buckets``) that mirrors T04's SQL bucketing
  rule in pure Python so the test verifies API output against a
  computed reference rather than a hand-coded distribution.
- **Fixture deviation pinned**: the age-mileage fixture has 0
  NULL-tier rows (every row hits at least one of the 3 fallback
  tiers), so REQ-2's "≥1 row with source==null" assertion would be
  unsatisfiable against the fixture alone. Resolved by seeding ONE
  synthetic ``E2E_NULL`` row at the age-mileage snapshot (29 fixture
  rows + 1 synthetic = 30 total). Unknown-bucket count is then 1/30
  = 3.3%, well under the task's "< 5% of fixture" guard.
- **End-of-spec gate**: ``make check-frontend`` GREEN (EXIT=0,
  833 tests, 84 files). ``make check-backend`` 1384 passed +
  **1 pre-existing failure** ``test_index_ddl_constant`` in
  ``backend/tests/modules/vehicles/test_stream_ingest_perf.py``
  asserting ``INDEX_DDL`` divergence from
  ``VehicleSnapshot.__table_args__`` — verified pre-existing by
  ``git stash`` test (failure reproduces on clean tree at HEAD,
  unrelated to polish-data-quality). Documented under "T10 gate
  findings" below.
- **In-boundary collateral fix**: T09's commit ``676ff26`` left a
  prettier-formatting drift in
  ``frontend/src/routes/_layout/-fleet.explore.test.tsx`` (object-
  literal trailing-comma layout) that the frontend gate caught. Ran
  ``npx prettier --write`` on that one file — pure whitespace
  reformat, no behavioral change. Per task description's "Try to fix
  in-boundary if it's a fallout from this spec's changes (within
  reason)" guidance.
- **Boundary deviation noted**: the prettier fix touches
  ``frontend/src/routes/_layout/-fleet.explore.test.tsx`` which is
  outside T10's declared backend-tests-only Boundary. The fix is in
  scope as fallout from T09 (this same spec's prior task) per the
  task's gate-failure-handling rules; documented for transparency.
- Attempts: 1 (integration test landed cleanly first try; the
  prettier fix was a separate gate-side iteration).
- Files touched:
  - ``backend/tests/vehicles/test_polish_data_quality.py``
    (extended with the integration test + 2 ingest helpers + 1
    reference helper).
  - ``frontend/src/routes/_layout/-fleet.explore.test.tsx``
    (prettier-only, no behavioral change).
- Test counts:
  - ``test_polish_data_quality.py`` module: 14 tests pass (the
    final integration test joins the existing 13).
  - Full backend gate: 1384 passed, 1 pre-existing failure, 1
    skipped, 2 xfailed, 1 xpassed.
  - Full frontend gate: 833 passed across 84 test files.

### T10 gate findings

Pre-existing failure observed at the end-of-spec gate, **NOT caused by
polish-data-quality**:

- ``backend/tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant``
  fails with:

  ```
  AssertionError: INDEX_DDL names diverged from VehicleSnapshot.__table_args__:
      in DDL but not model: set()
      in model but not DDL: {'ix_vehicle_snapshots_snap_marke',
                             'ix_vehicle_snapshots_snap_marke_model'}
  ```

  Verified pre-existing by ``git stash && pytest`` against a clean
  HEAD — same failure, no T10 changes in tree. The two extra
  ``__table_args__`` indexes were introduced by an upstream spec
  (likely fleet-overview-dashboard or a sibling add-index task) but
  the ``INDEX_DDL`` constant in the perf-loader module wasn't kept in
  sync. Out of scope for polish-data-quality. Recommend: file as a
  follow-up task in the originating spec's tracker.

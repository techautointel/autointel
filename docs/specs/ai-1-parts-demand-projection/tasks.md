# Tasks: AI-1 Parts Demand Projection (Phase 3)

> Inline plan; lean-mode autonomous run. Single combined commit.

## T01 — Alembic migration: add 6 nullable Integer columns

- **Boundary**: `backend/alembic/versions/<rev>_parts_demand_projection_ci.py`
- **Depends**: -
- **Accept**: `cd backend && uv run alembic upgrade head` + `make check-backend`
- **Status**: ✅ done

## T02 — `compute_annual_km_cohorts` helper

- **Boundary**: `backend/app/modules/parts/services.py`, model field additions on `PartsDemandEstimate` (mirror migration)
- **Depends**: T01
- **Accept**: cohort fixture test passes with sample sizes ≥30 producing real percentile values + fallback chain triggers when sample size < 30
- **Status**: ✅ done

## T03 — Update `compute_parts_demand_estimate` for projection logic

- **Boundary**: `backend/app/modules/parts/services.py`
- **Depends**: T02
- **Accept**: distinct `projected_3mo` / `_6mo` / `_12mo` values + invariant `_lower ≤ projected ≤ _upper`
- **Status**: ✅ done

## T04 — Logfire span `parts.refresh_estimate.cohorts`

- **Boundary**: `backend/app/modules/parts/tasks.py` (and potentially `services.py` for span emission inside the helper)
- **Depends**: T02
- **Accept**: span fields present in code path; smoke test passes
- **Status**: ✅ done

## T05 — Backend tests (4-6 total)

- **Boundary**: `backend/tests/parts/test_phase3_projection.py` + minor updates to `test_compute_demand.py` for new `projected_*_lower/_upper` columns + updated semantics for `projected_3mo/6mo/12mo`
- **Depends**: T01, T02, T03
- **Accept**: `cd backend && uv run pytest backend/tests/parts/ -x` green
- **Status**: ✅ done

## T06 — Frontend types + Top15PartsBarChart consumes per-window CIs

- **Boundary**: `frontend/src/lib/parts.ts`, `frontend/src/components/Parts/Top15PartsBarChart.tsx` + tests, fixture updates in other parts tests
- **Depends**: -
- **Accept**: `npm test -- --run` green
- **Status**: ✅ done

## T07 — End-of-spec gate

- **Boundary**: full repo
- **Depends**: T01-T06
- **Accept**: `make check-backend && make check-frontend` green (except pre-existing `test_index_ddl_constant`)
- **Status**: ✅ done

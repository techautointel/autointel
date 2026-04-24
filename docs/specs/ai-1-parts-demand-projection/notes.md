# Notes: AI-1 Parts Demand Projection (Phase 3)

## Inline-plan summary

- ADR-0029. Phases 1+2 already shipped (commits `5b7cfc4`, `992c666`).
- Lean-mode: skip planner, skip TDD-red, skip dispatched reviewer. Single end-of-spec gate.
- All tasks shipped as one combined commit.

## Key design choices

- **`AnnualKmStats` dataclass**: frozen dataclass with `(median, p10, p90, sample_size, fallback_level)`.
- **Cohort builder**: 4 SQL queries (one per granularity) using `percentile_cont` aggregates over `RIDA / max(1, vehicle_age_years)`.
- **Fallback chain**: `(age, fuel, region) → (age, fuel) → (age) → global`. Threshold 30 samples.
- **Projection SQL**: builds CTE joining `vehicle_snapshots → cohort stats` then aggregates eligibility per `(snapshot_date, marke, komercinis_pav, region_code, part_id)`. Eligibility predicate per spec REQ-3:
  - `interval_km` parts: `(RIDA + horizon * annual_km) // interval_km > RIDA // interval_km`.
  - `interval_years` parts: `vehicle_age_years + horizon_years > interval_years`.
- **`_lower` uses cohort p10**, **`_upper` uses cohort p90** (forms 80% CI, REQ-4).
- **`eligible_now` semantics unchanged**: still `RIDA >= interval_km` OR `vehicle_age_years >= interval_years`. `projected_*` carries the threshold-crossing semantics.

## Frontend update

- `Top15PartsBarChart` was the only widget reading `confidence_lower / confidence_upper`. Updated to read window-specific `projected_*_lower / _upper`. The legacy `confidence_lower / _upper` columns stay (Phase 1+2 placeholder rows have them as `floor/ceil(eligible_now * 0.85/1.15)`); they are now superseded for Phase 3+ snapshots by the new per-window columns.

## Follow-ups (out of scope, noted for future iteration)

- Migrate Phase 1 placeholder bands away from `confidence_lower/_upper` and drop those two columns once no historical snapshot consumers remain.
- Consider age-band derivation as an explicit `age_band` column on `vehicle_snapshots` (currently re-derived from `vehicle_age_years` on every cohort build).
- Cohort percentile evaluation against the real 2.4M dataset to validate sample-size threshold of 30 is meaningful.

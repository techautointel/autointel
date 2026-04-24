# Spec: AI-1 Parts Demand — Phase 3 Real Mileage Projection

> Slug: `ai-1-parts-demand-projection` · Phase 3 of 5 for AI-1 Parts Demand Estimation.

## Background

Phases 1–2 shipped the parts-forecast dashboard with manual + Gemini-derived service schedules. Phase 1 placeholders fill `projected_3mo`, `projected_6mo`, `projected_12mo` with `eligible_now` (the toggle UI works but all three buckets show identical data). Phase 3 ships **real forward-projection** of vehicle mileage so the toggle delivers actual forecasts.

## Goals

1. Compute typical annual km per `(age_band, fuel_category, region)` cohort from the existing `avg-mileage-by-reg-year` curve (shipped in `polish-brand-model`).
2. Project each vehicle's `RIDA` forward 3, 6, 12 months using the cohort-derived annual rate.
3. Identify vehicles crossing service thresholds within each window.
4. Populate `parts_demand_estimate.projected_3mo / _6mo / _12mo` with distinct, real values.
5. Add **80% confidence interval** columns (`projected_*_lower`, `projected_*_upper`) computed from cohort variance.
6. Update the dashboard's confidence-band rendering to consume the new CI columns (replaces Phase 1's hardcoded ±15% placeholder).

## Requirements (EARS-lite)

- **REQ-1**: A new helper `compute_annual_km_cohorts(snapshot_date)` SHALL return `dict[(age_band, fuel_category, region_code), AnnualKmStats]` where `AnnualKmStats = (median_km_per_year, p10_km_per_year, p90_km_per_year, sample_size)`. Cohorts with fewer than 30 samples fall back to the broader `(age_band, fuel_category)` cohort, then `(age_band)`, then global median.
- **REQ-2**: WHEN computing `parts_demand_estimate` for a snapshot, THE SYSTEM SHALL project each vehicle's mileage forward 3, 6, 12 months using its cohort's median annual rate.
- **REQ-3**: A vehicle is "due in 3 months" for a part WHEN its current `RIDA + 0.25 × annual_rate` crosses the next service threshold (every interval_km multiple). Same logic for 6mo (0.5×) and 12mo (1.0×).
- **REQ-4**: `projected_3mo_lower / projected_3mo_upper` SHALL be the count of vehicles whose threshold-crossing remains true under the cohort's 10th and 90th percentile annual rates respectively (forming the 80% CI band).
- **REQ-5**: WHEN a cohort sample size falls below 30 vehicles, THE SYSTEM SHALL use the next-broadest cohort fallback chain. The final cohort used SHALL be recorded for observability.
- **REQ-6**: `parts_demand_estimate.projected_3mo / _6mo / _12mo` columns SHALL hold distinct values (not identical) after Phase 3 ships. The frontend toggle now shows three different forecasts.
- **REQ-7**: The dashboard's confidence-band rendering SHALL consume `projected_*_lower / _upper` columns. The Phase 1 hardcoded `±15%` placeholder SHALL be removed.
- **REQ-8**: Logfire span `parts.refresh_estimate.cohorts` SHALL log per-snapshot: total cohorts computed, fallback distribution (how many `(age, fuel, region)` vs `(age, fuel)` vs `(age)` vs global), median annual rate.

## Pinned decisions

1. **Age bands**: reuse the 7-bucket age order from `dashboard-age-mileage` (`<3 yrs, 3-5, 6-10, 11-15, 16-20, >20, unknown`).
2. **Cohort fallback chain**: `(age, fuel, region)` → `(age, fuel)` → `(age)` → global median. Threshold: 30 samples.
3. **Confidence-band derivation**: 10th/90th percentile of cohort annual km. NOT bootstrapped — computed directly from snapshot.
4. **Projection horizon**: 3, 6, 12 months only. No 24mo / 36mo (out of v1 scope).
5. **Threshold logic**: vehicle is due if `(RIDA + projected_increment) // interval_km > RIDA // interval_km` (crosses a multiple). For interval_years, due if `vehicle_age_years + horizon > interval_years` (single threshold, not multiples).
6. **Schema migration**: ADD `projected_3mo_lower, projected_3mo_upper, projected_6mo_lower, projected_6mo_upper, projected_12mo_lower, projected_12mo_upper` columns to `parts_demand_estimate`. Backward-compat: existing rows get NULL, refreshed by Celery task.
7. **No retroactive recompute** — only future snapshots get real projection. Phase 1 + Phase 2 historical estimates stay with placeholder values.

## Non-goals

- Time-series cohort modeling (using multiple historical snapshots) — deferred until ≥6 months of snapshots are available.
- Per-brand or per-model annual rate refinement (cohort granularity stays at age/fuel/region).
- Wear modeling (e.g., predicting brake-pad wear curves vs. simple mileage thresholds) — out of scope.

## References

- ADR-0029 (parts demand architecture)
- `docs/specs/ai-1-parts-demand-foundation/` (Phase 1 schema)
- `docs/specs/polish-brand-model/` (avg-mileage-by-reg-year curves)
- `docs/specs/dashboard-age-mileage/` (age-band constants)

# 0028 — Bucket production year on derived field with asterisk provenance

> Status: accepted
> Date: 2026-04-29
> Deciders: autonomous loop

## Context

The raw `GAMYBOS_METAI` source column is **94.8% NULL** across 2.4M rows per `docs/data-analysis/tp-parko-report.md`. Dashboards that bucket directly on it (Fleet Database table column at `frontend/src/routes/_layout/fleet.explore.tsx`; `stats_by_production_year` at `backend/app/modules/vehicles/stats.py`) consequently show ~95% of vehicles in an "Unknown" production-year bucket — making the dashboard look broken even though it is reflecting source-data reality. We already ship a 3-tier age fallback in the `vehicle-age-fallback` spec (`gamybos_metai → pirm_reg_data → pirm_reg_data_lt`) which populates `vehicle_age_years` for ~97% of rows along with `vehicle_age_years_source` recording which tier won. The fallback derived a usable age but never pinned a UI surfacing convention; Wave 1 `polish-data-quality` needs that pinned now so Fleet Database, Age & Mileage, and any future year-bucketed surfaces share one rule.

## Decision

Dashboards and tables that surface a "production year" value MUST bucket on a derived field, not raw `GAMYBOS_METAI`, and MUST surface provenance via an asterisk convention.

1. **Derived field**: `production_year_derived = snapshot_date.year - vehicle_age_years` (NULL when `vehicle_age_years` is NULL).
2. **Backend stats**: endpoints that produce year-buckets (`stats_by_production_year`, `stats_age_mileage_matrix`, `stats_brand_by_origin`-style year axes when used) bucket on `production_year_derived` instead of raw `gamybos_metai`. Tests pin populated and null behaviour.
3. **Row projection**: the Fleet Database row projection includes `production_year_derived` AND `vehicle_age_years_source` so the frontend can render the year cell with provenance.
4. **UI convention**: when `vehicle_age_years_source != 'gamybos_metai'` AND a year is rendered, append `*` to the rendered year string and surface a footer/tooltip note: `"* estimated from first registration date when production year is missing in source data"`. When `vehicle_age_years_source == 'gamybos_metai'` (the publisher gave us the year), no asterisk.
5. **Schema preservation**: raw `GAMYBOS_METAI` remains in the schema and is not removed — AI/ML downstream features may want the strict source-only field. UI consumers default to derived.

This refines the `vehicle-age-fallback` spec, which derived `vehicle_age_years` but never pinned a UI surfacing convention.

## Consequences

### Positive

- The "Unknown" bucket drops from ~95% to ~3% on year-bucketed dashboards, immediately addressing 2026-04-29 punchlist items.
- Provenance is preserved in the UI — users distinguish publisher-asserted years from registration-date estimates without leaving the page.
- Strict consumers (AI/ML, audits) still have access to raw `GAMYBOS_METAI`; this is additive, not destructive.

### Negative / tradeoffs

- A registration-date-derived year is an estimate; vehicles imported used will have a `production_year_derived` equal to first-registration year, which can be off by several years from true manufacture year. The asterisk convention surfaces this but doesn't fix it.
- Backend year-bucket endpoints need new tests and refreshed snapshots; the bucket distribution shifts substantially.
- The Fleet Database row schema grows by two fields (`production_year_derived`, `vehicle_age_years_source`); minor frontend type churn.

### Neutral

- `snapshot_date.year` is already a known, deterministic value at query time.
- The asterisk character is universally renderable and accessible (paired with a tooltip / footer note for screen readers).

## Alternatives considered

- **Keep bucketing on raw `GAMYBOS_METAI` and just relabel "Unknown" as "Not reported"**: rejected — cosmetic; the ~95% Unknown bucket would persist and the dashboard would still look broken.
- **Drop rows with null `gamybos_metai` from year-bucketed charts entirely**: rejected — silently hides 95% of the fleet, which is worse than estimating.
- **Round the derived year by a confidence margin (e.g. floor to 5-year bucket when source is registration date)**: rejected for now — adds complexity, and the asterisk convention already surfaces uncertainty without introducing two granularities. We will revisit if user testing shows asterisk alone is insufficient.
- **Use a coloured badge instead of an asterisk for provenance**: rejected — heavier UI, harder to render in dense table cells, less greppable in tooltips. Asterisk is the lightest convention that remains visible.

## References

- `docs/data-analysis/tp-parko-report.md` — NULL-rate evidence (`GAMYBOS_METAI` 94.8% NULL)
- `docs/specs/vehicle-age-fallback/` — 3-tier source for `vehicle_age_years` and `vehicle_age_years_source`
- `backend/app/modules/vehicles/stats.py` — year-bucketed endpoints to migrate
- `frontend/src/routes/_layout/fleet.explore.tsx` — Fleet Database table column to migrate
- Wave 1 spec `docs/specs/polish-data-quality/` (forthcoming) — implements this decision

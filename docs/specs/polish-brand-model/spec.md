# Spec: Polish — Brand & Model Dashboard (Wave 2)

> **Slug:** `polish-brand-model`  **Priority:** P1  **Source:** user feedback 2026-04-29 (items 4.1, 4.3, 4.4, 4.5, 4.6) against `docs/features.md#db-2-brand--model-analysis`

## Summary

Polish pass over the Brand & Model dashboard (`/brand-model`) to (a) replace the inline `<FilterPanel>` with the canonical Fleet Database `<FilterModal>` popup pattern (ADR-0026), (b) collapse the 2-up chart grid into a single-column full-width VStack (ADR-0027), (c) expose the full 5-section filter set (status, region, brand/model, year range, fuel) so filtering parity with Fleet Database is reached, (d) introduce a shared `<UnknownToggle>` component above the chart grid that opt-in includes `MARKE = 'Nuasmeninta'` rows, and (e) add four reseller-/parts-trader-oriented analytics widgets approved by the user — Age × Mileage Heatmap per brand, County × Top-Models matrix, Average mileage by registration year, and Brand fuel-mix shift over registration year. Item 4.2 (production-year correctness) is delivered by Wave 1 dependency `polish-data-quality` and is out of scope here.

Primary users: automotive resellers and spare-parts traders who use the Brand & Model dashboard to identify high-wear segments, regional model preference, depreciation curves, and EV-adoption signals per brand.

## Requirements (EARS-lite)

- **REQ-1**: WHEN the user opens `/brand-model`, THE SYSTEM SHALL render the canonical `<FilterModal>` (the same component used by `/fleet-database`) in place of the legacy inline `<FilterPanel>`, exposing all 5 sections: status, region, brand/model, year range, fuel.
  - **Acceptance**:
    - `frontend/src/components/BrandModel/FilterPanel.tsx` is deleted (or renamed and unreferenced) and no longer imported by `brand-model.tsx`.
    - `brand-model.tsx` imports `FilterModal` from `frontend/src/components/FleetDatabase/FilterModal.tsx` and `ActiveFilterChips` from `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx`.
    - The modal trigger button is rendered above the chart grid; opening it shows all 5 filter sections in the same order/copy as Fleet Database.

- **REQ-2**: WHEN any Brand & Model stats endpoint is called, THE SYSTEM SHALL accept the full `FilterSpec` query shape (status, region/county, brand/model, year range, fuel) in addition to remaining backward-compatible with the existing narrow single-axis params (`?marke=`, etc.) for any external callers.
  - **Acceptance**:
    - The 6 currently-used Brand & Model endpoints (`/stats/by-fuel`, `/stats/by-region`, `/stats/by-year`, `/stats/top-brands`, `/stats/top-models`, `/search`) accept `FilterSpec` fields and apply them as SQL filters.
    - A request that supplies only the legacy `?marke=BMW` param continues to return the same shape it returned pre-change (no schema break).
    - Combined: `?marke=BMW&include_unknown=false&fuel=Dyzelinas` filters compose with AND semantics.

- **REQ-3**: WHEN the chart grid renders on `/brand-model`, THE SYSTEM SHALL render every chart full-width, one chart per row, in a single-column `VStack` per ADR-0027.
  - **Acceptance**:
    - No `SimpleGrid columns={2}` (or equivalent 2-up layout) wraps any chart on this route.
    - Each chart's `Card.Root` has `width="100%"` (or stretches to container) on a desktop ≥1280 px viewport.

- **REQ-4**: WHEN the chart grid renders, THE SYSTEM SHALL include four new widgets below the existing chart row, in this order: (a) Age × Mileage Heatmap per brand, (b) County × Top-Models matrix, (c) Average mileage by registration year, (d) Brand fuel-mix shift over registration year.
  - **Acceptance**:
    - Four new components exist under `frontend/src/components/BrandModel/`: `AgeMileageHeatmapPerBrand.tsx`, `CountyByTopModelsMatrix.tsx`, `AvgMileageByRegYearLine.tsx`, `BrandFuelMixOverTimeArea.tsx`.
    - Each consumes its corresponding new backend endpoint (REQ-7) and renders inside `Card.Root` with theme tokens only — no hardcoded hex colors.
    - Charts colors come from `system.token.var("colors.ui.primary")` etc., not hex literals; cards use `cursor="default"`.

- **REQ-5**: WHEN the dashboard renders, THE SYSTEM SHALL show a `<UnknownToggle>` shared component above the chart grid; default OFF; URL-encoded as `?include_unknown=true` (default false); UX copy byte-exact `Show anonymized records`.
  - **Acceptance**:
    - File exists at `frontend/src/components/Common/UnknownToggle.tsx` and is reusable by sibling spec `polish-fuel-emissions`.
    - Toggle's visible label string equals exactly `Show anonymized records` (verified by RTL test `getByLabelText`).
    - On first paint with no URL param, the toggle is OFF and `include_unknown` is not sent (or sent explicitly `false`).
    - Flipping the toggle ON updates the URL to include `?include_unknown=true` and re-issues stats requests.

- **REQ-6**: WHEN the `<UnknownToggle>` is OFF, THE SYSTEM SHALL exclude all rows where `MARKE = 'Nuasmeninta'` from every chart on the Brand & Model dashboard.
  - **Acceptance**:
    - Backend stats handlers, when `include_unknown` is absent or false, append `WHERE MARKE != 'Nuasmeninta'` (or equivalent SQLAlchemy expression) to the base query.
    - When the toggle is ON, no such exclusion is applied.
    - Test: with seeded fixture containing `Nuasmeninta` rows, top-brands result count drops by N when toggle is OFF and is unchanged when ON.

- **REQ-7**: WHEN a client requests one of the four new endpoints, THE SYSTEM SHALL serve the documented response shape, respect `FilterSpec`, and return HTTP 404 with byte-exact body `{"detail": "no snapshots ingested yet"}` when no snapshot has been ingested.
  - **Acceptance**:
    - `GET /stats/age-mileage-heatmap?brand={MARKE}` returns a list of `{age_bucket: str, mileage_bucket: str, count: int}` cells; bucket axes match those used by the existing DB-5 Age & Mileage matrix (7 age × 6 mileage buckets); when `brand` is unset, returns the global aggregate.
    - `GET /stats/county-by-top-models` returns a list of `{komercinis_pav: str, marke: str, apskritis_code: str, count: int}` for the global top-10 models × 15 county codes; rows where MARKE is NULL/empty/`Nuasmeninta` (subject to `include_unknown`) are excluded.
    - `GET /stats/avg-mileage-by-reg-year` returns a list of `{reg_year: int, avg_rida_km: float | None, count_with_rida: int}` for the trailing 30 years (year >= current_year - 29) ordered ascending by `reg_year`.
    - `GET /stats/brand-fuel-mix-over-time?brand={MARKE}` returns a list of `{year: int, fuel_category: str, share: float, count: int}` for the trailing 20 years; per-year `share` values sum to 1.0 ± 1e-6.
    - All four return HTTP 404 with body byte-exact `{"detail": "no snapshots ingested yet"}` on empty DB.
    - All four accept the same `FilterSpec` query params as REQ-2 endpoints.

- **REQ-8**: WHEN the rework lands, THE SYSTEM SHALL keep all currently-passing Brand & Model tests green, OR update them within this spec with the byte-exact diff captured in the "Test impact" section below.
  - **Acceptance**:
    - `make check-backend` and `make check-frontend` both green after implementation.
    - Any tests that asserted against the legacy `<FilterPanel>` are updated in the same PR; the diff is enumerated in this spec's "Test impact" section before merge.

## Non-goals

- Sidebar entry / route change. (`/brand-model` URL stays.)
- Brand-search autocomplete inside the modal — the existing free-text brand input within the canonical FilterModal is sufficient.
- Translation / localization (UI remains as today).
- Other dashboards (Fleet Overview, Regional Distribution, Fuel & Emissions, Vehicle Age & Mileage, Import Origins) — handled by sibling Wave 2 specs.
- Production-year correctness (item 4.2) — delivered by Wave 1 `polish-data-quality`.
- A "global filters" persistence layer across dashboards — that is Wave 3 `global-filters`.
- Changing the welcome-line copy or removing it (already removed in dashboard-brand-model design-review iter 2 — verify only).

## Constraints

- **Performance**: all 4 new endpoints SHALL respond within p95 < 500 ms on the 2.4M-row snapshot, leveraging existing indexes on `MARKE`, `KOMERCINIS_PAV`, `APSKRITIS`, `PIRM_REG_DATA_LT`, `GAMYBOS_METAI`, `DEGALAI`. Add new composite indexes only via human-gated migration (surface, do not auto-apply unless granted).
- **Data**: `Nuasmeninta` rows are opt-in only via the `<UnknownToggle>`; default OFF. Charts that bucket by year SHALL use the production-year semantics fixed by `polish-data-quality` (do not re-derive year locally).
- **Stack**: Chakra UI v3 + theme tokens only (no raw HTML, no hex literals, no inline pixel sizing that bypasses tokens). Charts via Recharts wrapped in `Card.Root`. `cursor="default"` on chart cards. Numeric values use `Intl.NumberFormat("en-US")` + `style={{ fontVariantNumeric: "tabular-nums" }}`. Desktop-only — no mobile responsive behavior.
- **A11y**: all new widgets render with text-color contrast ≥ AA; no `ui.text.muted` on body text. Heatmap cells SHALL include accessible labels (`aria-label` or visible text) so the data is not color-only.
- **Backward compatibility**: REQ-2 endpoints continue to accept legacy single-axis params; no schema break for `?marke=` callers.
- **Security**: all endpoints require an authenticated session (existing pattern).

## Decisions pinned

1. **Filter rework approach**: option (a) — widen the 6 existing Brand & Model stats endpoints to accept `FilterSpec` (matches Fleet Database `POST /vehicles/query`). Pre-pays Wave 3 `global-filters` work.
2. **Layout**: single-column `VStack`, full-width charts (ADR-0027).
3. **`<UnknownToggle>` location**: lives in `frontend/src/components/Common/` (shared); first consumer is Brand & Model; sibling specs reuse this component.
4. **`<UnknownToggle>` UX copy**: byte-exact `Show anonymized records`; URL param `?include_unknown=true`; default OFF.
5. **Four new widgets** per user-approved proposal (a/b/c/d above) — pinned verbatim, no substitutions.
6. **AgeMileageHeatmap** accepts optional `?brand={MARKE}`; defaults to global aggregate when unset; bucket axes reuse existing DB-5 buckets (7 age × 6 mileage).
7. **CountyByTopModels** is top-10 models (global) × all 15 county codes (matches `dashboard-regional` county set).
8. **AvgMileageByRegYear** covers trailing 30 years; `count_with_rida` discloses sample size per year so consumers can suppress low-confidence points.
9. **BrandFuelMixOverTime** covers trailing 20 years; per-year stacks normalized to sum 1.0 ± 1e-6.
10. **`Nuasmeninta` exclusion is opt-in via toggle, not default-removed at the data layer** — keeps the dashboard data-faithful and the toggle's mechanical effect visible.

## Test impact (legacy tests to update)

Implementer SHALL enumerate, before flipping the corresponding task to ✅, every existing test that asserts against:

- The legacy `<FilterPanel>` component shape, props, or rendered DOM.
- The 2-up `SimpleGrid` chart layout.
- Stats endpoint response shapes that change due to `FilterSpec` widening (none expected; widening is additive — but verify).

Any failing legacy test SHALL be updated in the same task that introduces the change, with the byte-exact diff (file path + before/after snippet) called out in the task's commit message.

## Open questions

- [ ] **Heatmap color tier count**: how many color steps for `AgeMileageHeatmapPerBrand` and `CountyByTopModelsMatrix`? Recommend 5 tiers using the theme's `ui.primary` ramp (lightest → darkest by `count` quintile), matching the existing DB-5 Age × Mileage matrix if it has a precedent. **Defer to ui-designer in `/design-ui`.**
- [ ] **AreaChart fill semantics for `BrandFuelMixOverTimeArea`**: stacked-percent (each fuel slice as % of that year) vs stacked-absolute (raw counts stacked). Spec pins **stacked-percent** (REQ-7 says stacks sum to 1.0). Confirm visual treatment with ui-designer; if absolute counts are also desired, raise as a Wave 3 follow-up.
- [ ] **Empty-state for new widgets** when filters return zero rows: should the card show a "No data for current filters" message, hide entirely, or render an empty chart frame? Recommend the existing project pattern (whatever Fleet Overview / Regional use). **Defer to planner.**

## References

- `docs/scope.md` — frozen project scope
- `docs/findings.md` — data schema (`MARKE`, `KOMERCINIS_PAV`, `APSKRITIS`, `PIRM_REG_DATA_LT`, `GAMYBOS_METAI`, `RIDA`, `DEGALAI`, `Nuasmeninta` privacy note)
- `docs/features.md#db-2-brand--model-analysis` — feature backlog source
- `docs/decisions/0026-*.md` — FilterModal canonical (ADR-0026)
- `docs/decisions/0027-*.md` — single-graph-per-row (ADR-0027)
- `docs/specs/polish-data-quality/spec.md` — Wave 1 dependency (production-year fix, item 4.2)
- `docs/specs/polish-fuel-emissions/spec.md` — sibling spec (reuses `<UnknownToggle>`)
- `frontend/src/routes/_layout/brand-model.tsx`
- `frontend/src/components/BrandModel/*.tsx`
- `frontend/src/components/FleetDatabase/FilterModal.tsx`
- `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx`
- `backend/app/modules/vehicles/services.py`

## Change log

- 2026-04-29 — initial; Wave 2 polish; 8 REQs, 3 open questions (deferred to planner / ui-designer; not blocking).

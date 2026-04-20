# Spec: Polish — Fuel & Emissions Unknown-OFF Toggle

> **Slug:** `polish-fuel-emissions`  **Priority:** P1  **Source:** Wave 2 user feedback 2026-04-29 item 3.1

## Summary

Wave 2 small polish: the Fuel & Emissions dashboard at `/fuel-emissions` ships an "Unknown buckets OFF by default" toggle so charts (FuelDetail, EuroByFuel, EV Adoption) aren't visually distorted by the source-data sparsity bucket (`fuel_category` ∈ {`unknown`, `ice_unspecified`}, `tersalu_lygis IS NULL`, etc.). The toggle reuses the shared `<UnknownToggle>` component introduced by sibling spec `polish-brand-model`, customized via a `label` prop to read byte-exact `Include unknown buckets` (different copy from the Brand & Model dashboard, where "anonymized" is the right framing). Default state: OFF — graphs render clean by default; users opt in to noise. Toggle state persists in URL as `?include_unknown=true`. Filtering happens client-side on the response payload — backend unchanged. CO2 histogram and CO2-by-county charts already drop NULL `co2_kiekis` rows server-side; toggle is a no-op on those two.

## Requirements (EARS-lite)

- **REQ-1**: WHEN the Fuel & Emissions route mounts, THE SYSTEM SHALL render an `<UnknownToggle>` (imported from `frontend/src/components/Common/UnknownToggle.tsx`) above the chart grid with copy byte-exact `Include unknown buckets` passed via the component's `label` prop.
  - **Acceptance**:
    - DOM contains exactly one `<UnknownToggle>` instance on `/fuel-emissions`.
    - The visible label text is byte-exact `Include unknown buckets` (case, spaces, no trailing punctuation).
    - The toggle renders above the chart grid (precedes all chart `Card.Root` elements in DOM order).

- **REQ-2**: WHEN the route loads with no URL search param, THE SYSTEM SHALL default the toggle to OFF (Unknown HIDDEN); WHEN the toggle is ON, THE SYSTEM SHALL encode `?include_unknown=true` in the URL.
  - **Acceptance**:
    - First visit to `/fuel-emissions` (no query string): toggle is unchecked; URL contains no `include_unknown` param.
    - Toggling ON updates URL to include `?include_unknown=true`.
    - Toggling back OFF removes the param (or sets it to default state — implementer choice as long as `/fuel-emissions` and `/fuel-emissions?include_unknown=false` are equivalent and produce a clean URL on default).

- **REQ-3**: WHEN the toggle is OFF, THE FuelDetail chart SHALL exclude rows where `fuel_category` ∈ {`unknown`, `ice_unspecified`}.
  - **Acceptance**:
    - With toggle OFF, FuelDetail chart's data array contains no items whose `fuel_category` equals `unknown` or `ice_unspecified`.
    - With toggle ON, all rows from the API response render unchanged.
    - Vitest: snapshot of rendered bars/legend confirms exclusion.

- **REQ-4**: WHEN the toggle is OFF, THE EuroByFuel chart SHALL exclude rows where `tersalu_lygis IS NULL` OR `fuel_category` ∈ {`unknown`, `ice_unspecified`}.
  - **Acceptance**:
    - With toggle OFF, EuroByFuel chart contains no row whose `tersalu_lygis` is null/undefined and no row whose `fuel_category` is `unknown` or `ice_unspecified`.
    - With toggle ON, all rows render unchanged.

- **REQ-5**: WHEN the toggle is OFF, THE EV Adoption chart's `unknown` bucket SHALL be hidden from the year-axis series.
  - **Acceptance**:
    - With toggle OFF, EV Adoption chart legend/series does not include an `unknown` entry.
    - With toggle ON, the `unknown` series is rendered as in the API response.

- **REQ-6**: WHEN the toggle is ON, ALL charts on the dashboard SHALL render the FULL response data unchanged (no client-side filtering applied).
  - **Acceptance**:
    - Chart-data prop equality test: with toggle ON, each chart's input data length equals the API response length for that chart's payload.

- **REQ-7**: WHEN the user reloads the page with a URL containing `?include_unknown=true`, THE SYSTEM SHALL restore the toggle to ON and render charts with full data.
  - **Acceptance**:
    - Hard reload of `/fuel-emissions?include_unknown=true` initializes toggle as checked; FuelDetail/EuroByFuel/EV Adoption render `unknown` buckets visibly.
    - Hard reload of `/fuel-emissions` (no param) initializes toggle as unchecked.

- **REQ-8**: WHEN the toggle is wired in, ALL currently-passing tests on the Fuel & Emissions dashboard SHALL continue to pass; THE SYSTEM SHALL ship new vitest coverage for toggle ON/OFF behavior on each affected chart.
  - **Acceptance**:
    - `cd frontend && npm test` is green after the change.
    - New tests exist and pass for FuelDetail, EuroByFuel, and EV Adoption covering both toggle states.
    - `make check-frontend` is green.

## Non-goals

- Creating the `<UnknownToggle>` component itself — owned by `polish-brand-model`. This spec consumes the shared component.
- Backend filtering via a server-side `?include_unknown=true` query param. Filtering is strictly client-side on the response payload.
- Renaming the `ice_unspecified` bucket — owned by the `fuel-category-derivation` spec.
- Changes to other dashboards (Brand & Model, Regional Distribution, etc.).
- Layout reflows or single-graph-per-row enforcement on Fuel & Emissions — implementation must verify the dashboard already complies with ADR-0027 (per `dashboard-fuel-emissions` design-review iter 2); refactoring layout is out of scope here.
- Touching CO2 histogram or CO2-by-county chart logic (toggle is a no-op on these — they already exclude NULL `co2_kiekis` server-side).

## Constraints

- **Stack**: React 18 + Chakra UI v3 + TanStack Router; URL state managed via TanStack Router `search` API.
- **Component contract**: must coordinate with `polish-brand-model` so the shared `<UnknownToggle>` accepts a `label: string` prop. Both specs land in Wave 2.
- **Performance**: client-side filter is a single `.filter()` pass per chart on already-fetched arrays (≤ a few hundred rows per chart payload); no measurable perf impact expected.
- **A11y**: toggle is keyboard-operable; label is associated with the input (Chakra Switch handles this when `label` is passed correctly).
- **Design tokens**: any toggle styling must use `ui.*` theme tokens — no hardcoded hex (per CLAUDE.md UI rules).
- **URL semantics**: clean URL on default state (`/fuel-emissions`, NOT `/fuel-emissions?include_unknown=false`).

## Decisions pinned

1. **Toggle copy**: byte-exact `Include unknown buckets` (passed via `label` prop; differs from Brand & Model's `Show anonymized records`).
2. **URL parameter**: `?include_unknown=true`, default false, omitted from URL when false.
3. **Filter location**: client-side, on the response payload, in each chart's data-transform path. Backend unchanged.
4. **Affected charts**: FuelDetail + EuroByFuel + EV Adoption. CO2 histogram and CO2-by-county charts already exclude NULL `co2_kiekis` server-side — no change.
5. **"Unknown" semantics per chart**:
   - FuelDetail: `fuel_category` ∈ {`unknown`, `ice_unspecified`}.
   - EuroByFuel: `tersalu_lygis IS NULL` OR `fuel_category` ∈ {`unknown`, `ice_unspecified`}.
   - EV Adoption: the `unknown` bucket on the year-axis series.
6. **Default state**: OFF (Unknown HIDDEN by default).
7. **Component ownership**: `<UnknownToggle>` lives at `frontend/src/components/Common/UnknownToggle.tsx`, owned by `polish-brand-model`. This spec imports and configures it.
8. **Per-chart predicate pattern**: each chart receives a typed `excludeUnknown: boolean` prop. The route hook owns the boolean (derived from URL search) and passes it uniformly to every affected chart. Each chart's render path applies its own `excludeUnknown(item)` predicate matching the semantics in decision 5.

## Dependencies

- `polish-brand-model` — ships the shared `<UnknownToggle>` component. Coordination point: the component must accept a `label: string` prop. Both specs land in Wave 2 and may be developed in parallel as long as the component contract is agreed.
- ADR-0027 (single graph per row) — verify `/fuel-emissions` already complies; if not, it's flagged as a side note for a separate cleanup task (not in this spec's scope).

## Open questions

_None._

## References

- `frontend/src/routes/_layout/fuel-emissions.tsx` — route under modification
- `frontend/src/components/FuelEmissions/*.tsx` — chart components
- `frontend/src/components/Common/UnknownToggle.tsx` — shared component (owned by `polish-brand-model`)
- `docs/specs/polish-brand-model/spec.md` — sibling spec, component owner
- `docs/specs/dashboard-fuel-emissions/spec.md` — original dashboard spec
- `docs/specs/fuel-category-derivation/spec.md` — owns the `ice_unspecified` bucket name
- `docs/decisions/0027-*.md` — single graph per row layout decision
- `docs/findings.md` — `fuel_category`, `tersalu_lygis`, `co2_kiekis` field semantics

## Change log

- 2026-04-29 — initial spec authored from Wave 2 user-feedback item 3.1; consumes shared `<UnknownToggle>` from `polish-brand-model`; pins per-chart Unknown semantics and `Include unknown buckets` copy.

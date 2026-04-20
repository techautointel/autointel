# Spec: Polish — Age & Mileage dashboard (Wave 2)

> **Slug:** `polish-age-mileage`  **Priority:** P1  **Source:** Wave 2 polish program (user feedback 2026-04-29, items 6.1–6.6)

## Summary

Wave 2 polish pass against the Age & Mileage dashboard at `/age-mileage`
(`frontend/src/routes/_layout/age-mileage.tsx`, shipped via `dashboard-age-mileage`).
This spec implements user-feedback items 6.2, 6.3, 6.4, 6.5, 6.6 (frontend-only) and
verifies item 6.1 lands cleanly via Wave 1 dependency `polish-data-quality`. Concretely:
(a) the existing 2-up `SimpleGrid` chart layout collapses to a single-column full-width
VStack per ADR-0027; (b) the Production Year and First LT Registration charts switch to
rotated -45° tick labels with `interval={0}` so all year buckets are legible on a 1280px
container; (c) the Body Type chart switches to a horizontal Recharts `BarChart` so its
multi-word body-type labels read horizontally on the Y axis; (d) the high-mileage segments
table receives a byte-exact title and subtitle that make its parts-trader use case
self-describing; (e) the Production Year chart's "Unknown" bucket drops from ~95% → ~3%
of rows after Wave 1's derived production-year backend lands, with no chart-component
change required (response shape is stable).

## Background

- The dashboard currently renders 7 widgets in a `SimpleGrid columns={{base: 1, lg: 2}}`
  for the first 5 charts plus 2 full-width widgets below.
- Production Year and First LT Reg Year charts each render 33 numeric year buckets on a
  Recharts `XAxis` with horizontally-laid-out tick labels — when the chart container goes
  full-width, the labels stack vertically and overlap, becoming unreadable.
- The Body Type chart renders 8+ buckets whose labels are multi-word strings
  (e.g. `"Lengvasis automobilis"`); horizontal X-axis labels truncate or overlap.
- The high-mileage segments table aggregates the top 20 (`MARKE`, `KOMERCINIS_PAV`)
  pairs with `RIDA > 200,000 km` ordered by count. Today's title doesn't communicate
  this purpose; user feedback (item 6.6) was: "retitle so it's clear what's shown".
- Item 6.1 (production year mostly Unknown) is already addressed by Wave 1 dependency
  `polish-data-quality` (ADR-0028 derived `production_year_derived`); no chart-component
  change is needed here, but this spec must verify the Unknown bucket no longer dominates.

## Requirements (EARS-lite)

- **REQ-1** (single-column layout, item 6.3): WHEN the Age & Mileage dashboard route
  renders, THE SYSTEM SHALL lay out all 7 widgets in a single-column full-width
  arrangement per ADR-0027.
  - **Acceptance**:
    - The `SimpleGrid columns={{base: 1, lg: 2}}` wrapper around the first 5 charts is
      replaced with a `VStack` (or equivalent single-column container) so each chart
      occupies the full width of the page content area at every breakpoint ≥1024px.
    - No chart card is rendered side-by-side with another chart card on a 1280px
      viewport.
    - Vertical order of the 7 widgets is preserved relative to today's layout.

- **REQ-2** (Production Year + First LT Reg X-axis, items 6.2 + 6.4): WHEN the
  Production Year chart and the First LT Registration Year chart render, THE SYSTEM
  SHALL display every year-bucket tick label rotated -45° with
  `<XAxis angle={-45} textAnchor="end" interval={0} />`.
  - **Acceptance**:
    - Both charts pass `angle={-45}`, `textAnchor="end"`, and `interval={0}` to their
      Recharts `<XAxis>`.
    - All 33 year-bucket labels (numeric years + `">30 yrs"` + `"Unknown"`) are present
      in the rendered SVG (verifiable by query selector count in vitest).
    - On a 1280px-wide container, no two adjacent tick labels overlap visually.
    - The chart card height is increased as needed so rotated labels are not clipped
      by the X-axis container (`XAxis height` prop bumped or chart `<Box>` minHeight
      raised).

- **REQ-3** (Body Type chart horizontal layout, item 6.5): WHEN the Body Type chart
  renders, THE SYSTEM SHALL render as a horizontal Recharts BarChart with body-type
  labels on the Y axis and counts on the X axis.
  - **Acceptance**:
    - `<BarChart layout="vertical" …>` is used (Recharts' "vertical" layout = horizontal
      bars).
    - `<XAxis type="number" />` and `<YAxis type="category" dataKey="…" />` are present.
    - Each body-type label renders horizontally (no rotation) and is fully visible
      (no truncation) on a 1280px-wide container.
    - Bar order matches today's ordering (descending count).

- **REQ-4** (high-mileage table title, item 6.6): WHEN the high-mileage segments table
  renders, THE SYSTEM SHALL render its card title byte-exact as
  `Most common high-mileage models (RIDA > 200,000 km)`.
  - **Acceptance**:
    - The card heading (today rendered via `Card.Root` heading slot or a Chakra
      `Heading`) contains exactly that string, character-for-character including the
      `>` (not `&gt;`) and the comma in `200,000`.
    - Verifiable via `screen.getByText("Most common high-mileage models (RIDA > 200,000 km)")`
      in vitest.

- **REQ-5** (high-mileage table subtitle, item 6.6): WHEN the high-mileage segments
  table renders, THE SYSTEM SHALL render a subtitle line directly above the table body
  byte-exact as `Top 20 (make, model) combinations by count among vehicles with mileage over 200,000 km — useful for parts-trader segment identification.`
  - **Acceptance**:
    - The subtitle string (with the em-dash `—`, not `--` or hyphen) is present in the
      rendered DOM as a `Text` element styled as secondary/caption (uses
      `ui.text.secondary` or equivalent theme token, not `ui.text.muted`).
    - Verifiable via `screen.getByText(/Top 20 \(make, model\) combinations by count.*parts-trader segment identification\./)`.

- **REQ-6** (Unknown bucket sanity-check, item 6.1): WHEN the Production Year chart
  renders against a populated snapshot AFTER Wave 1 `polish-data-quality` has landed,
  THE SYSTEM SHALL show the `"Unknown"` bucket holding ~3% or fewer of total rows.
  - **Acceptance**:
    - No chart-component change is required (response shape from
      `GET /api/v1/vehicles/stats/by-production-year` is stable across Wave 1).
    - Manual verification: against the dev DB post-Wave-1, the `"Unknown"` bar is
      visibly not the tallest and is not within an order of magnitude of the largest
      year bucket.
    - This REQ is verification-only; if Wave 1 has not landed, this REQ is deferred
      (do not flip to ✅).

- **REQ-7** (test parity): WHEN the rework is complete, THE SYSTEM SHALL keep the
  existing Age & Mileage component / route tests passing, OR update them in this same
  spec to reflect the new layout, axis, and table copy.
  - **Acceptance**:
    - `cd frontend && npm test` is green after the rework.
    - Any test that asserted the old `SimpleGrid` 2-column layout, the old X-axis
      orientation, or the old table title is updated, not deleted, unless its
      assertion is no longer meaningful.

## Non-goals

- Backend production-year derivation (owned by Wave 1 `polish-data-quality`).
- Any Age & Mileage widget changes beyond layout, X-axis treatment, and the
  high-mileage table title/subtitle.
- Filter integration. (Pre-`global-filters`; out of scope.)
- New API endpoints. (None added here.)
- Mobile / ≤480px responsive tweaks (project is desktop-only per CLAUDE.md).

## Constraints

- **Stack**: Chakra UI v3 + Emotion + Recharts only; no new chart libraries.
- **Theme**: chart colours sourced from `system.token.var("colors.ui.primary")` etc.
  per CLAUDE.md; no hex literals.
- **Layout**: full-width single-column per ADR-0027.
- **Typography**: subtitle uses `ui.text.secondary` (not `ui.text.muted` — fails AA).
- **Numeric formatting**: any numeric values use `Intl.NumberFormat("en-US")` +
  `style={{ fontVariantNumeric: "tabular-nums" }}` per CLAUDE.md.
- **Performance**: no measurable regression; chart payload sizes unchanged.
- **Test gate**: `make check-frontend` must be green before tasks flip to ✅.

## Decisions pinned

1. **Layout**: single-column VStack, every chart full-width, per ADR-0027.
2. **Production Year + First LT Reg charts**: tick labels rotated -45°,
   `interval={0}` (show every tick).
3. **Body Type chart**: horizontal bar chart via Recharts `<BarChart layout="vertical">`
   with `<XAxis type="number" />` and `<YAxis type="category" />`.
4. **High-mileage segments title** (byte-exact):
   `Most common high-mileage models (RIDA > 200,000 km)`.
5. **High-mileage segments subtitle** (byte-exact):
   `Top 20 (make, model) combinations by count among vehicles with mileage over 200,000 km — useful for parts-trader segment identification.`
6. **Unknown bucket on Production Year chart**: post-Wave-1 expected ~3% of rows;
   no chart-component change.

## Dependencies

- **Wave 1** `polish-data-quality` (ADR-0028 derived production-year). Sequential
  blocker for REQ-6 verification only — REQ-1..REQ-5 + REQ-7 are frontend-only and
  could land independently, but per the Wave 2 polish program this spec is sequenced
  after Wave 1.
- **ADR-0027** — single graph per row.

## Open questions

(none)

## References

- `frontend/src/routes/_layout/age-mileage.tsx`
- `frontend/src/components/AgeMileage/ProductionYearChart.tsx`
- `frontend/src/components/AgeMileage/FirstLtRegYearChart.tsx`
- `frontend/src/components/AgeMileage/BodyTypeChart.tsx`
- `frontend/src/components/AgeMileage/HighMileageSegmentsTable.tsx`
- `docs/decisions/0027-*.md` — single graph per row
- `docs/specs/polish-data-quality/spec.md` — Wave 1 dependency
- `docs/specs/dashboard-age-mileage/spec.md` — original dashboard spec

## Change log

- 2026-04-29 — initial; Wave 2 polish covering items 6.1 (verify), 6.2, 6.3, 6.4, 6.5, 6.6.

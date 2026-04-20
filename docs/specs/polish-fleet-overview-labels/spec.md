# Spec: Polish Fleet Overview Category Labels

> **Slug:** `polish-fleet-overview-labels`  **Priority:** P2  **Source:** Wave 2 polish — user feedback 2026-04-29 item 1.1

## Summary

The Fleet Overview dashboard's `<CategoryChart>` widget currently surfaces raw EU vehicle classification codes (`M1`, `O1`, `N3`, …) directly from the backend's `KATEGORIJA_KLASE` field. These codes are unintelligible to non-experts. This spec adds a frontend-only label-lookup table mapping each of the 18 known codes to a short EN human-readable description, and updates the chart's axis ticks and tooltip to render `Code — Label` and `Label (Code): count` respectively. The backend wire format stays unchanged. Codes that fall outside the table render as the raw code, so the chart is robust to publisher additions.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

- **REQ-1**: WHEN the Fleet Overview Category chart renders an item with a known `kategorija_klase` code, THE SYSTEM SHALL display the chart axis tick as `{Code} — {Label}` (em-dash U+2014) and the tooltip as `{Label} ({Code}): {count_formatted}`.
  - **Acceptance**:
    - Component test: rendering a fixture with `kategorija_klase = "M1"` produces an axis tick whose text content equals `M1 — Passenger car (≤8 seats)`.
    - Component test: hovering / activating the tooltip for the same fixture produces text matching `Passenger car (≤8 seats) (M1): 1,234` (count formatted via `Intl.NumberFormat("en-US")`).
    - Em-dash separator is exactly U+2014, asserted by code-point check in at least one test.
- **REQ-2**: WHEN the `kategorija_klase` code is not present in the label table, THE SYSTEM SHALL fall back to rendering the raw code unchanged on both the axis tick and the tooltip.
  - **Acceptance**:
    - Component test: rendering a fixture with an unknown code (e.g. `"Z9"`) produces axis tick text `Z9` and tooltip text `Z9: {count}` (no em-dash, no parentheses-wrapped code).
    - No console warning or error is emitted for the unknown-code path.
- **REQ-3**: THE label table SHALL include all 18 codes documented in `docs/data-analysis/tp-parko-report.md`: `M1`, `M2`, `M3`, `N1`, `N2`, `N3`, `O1`, `O2`, `O3`, `O4`, `L1`, `L2`, `L3`, `L4`, `L5`, `L6`, `L7`, `T`.
  - **Acceptance**:
    - Unit test asserts the label table has exactly these 18 keys (set equality) and that each maps to the byte-stable label string defined in this spec (table below).
    - Snapshot or inline assertion locks the label strings so future edits require deliberate review.

### Label table (canonical)

| Code | Label |
|------|-------|
| `M1` | `Passenger car (≤8 seats)` |
| `M2` | `Minibus (≤5t)` |
| `M3` | `Bus (>5t)` |
| `N1` | `Light commercial (≤3.5t)` |
| `N2` | `Medium goods (3.5–12t)` |
| `N3` | `Heavy goods (>12t)` |
| `O1` | `Light trailer (≤0.75t)` |
| `O2` | `Trailer (0.75–3.5t)` |
| `O3` | `Trailer (3.5–10t)` |
| `O4` | `Heavy trailer (>10t)` |
| `L1` | `Moped (≤50 cm³, ≤45 km/h)` |
| `L2` | `3-wheel moped` |
| `L3` | `Motorcycle` |
| `L4` | `Motorcycle with sidecar` |
| `L5` | `Motor tricycle` |
| `L6` | `Light quadricycle` |
| `L7` | `Heavy quadricycle` |
| `T`  | `Tractor` |

Note the use of Unicode characters: `≤` (U+2264), `≥` (U+2265), `–` (en-dash, U+2013, in numeric ranges), `³` (U+00B3 in `cm³`). Tests must compare against these exact code points.

## Non-goals

- No backend changes. `GET /api/v1/vehicles/stats/by-category` keeps returning `{kategorija_klase: str, count: int}[]`.
- No changes to other widgets / dashboards (Brand & Model, Fleet Database, Regional Distribution, etc.) that may also surface `KATEGORIJA_KLASE`. Those will be addressed in a separate spec if needed.
- No internationalisation (i18n). EN labels only.
- No changes to chart geometry, palette, sort order, theme tokens, or card layout — only the textual rendering of axis ticks + tooltip.
- No new shared lib or package; the lookup stays co-located with the chart.

## Constraints

- **Stack**: Frontend-only change. React 18 + Recharts inside Chakra `Card.Root`. Must follow ADR-0021 (Chakra theme tokens, no hardcoded colors). Numeric `{count}` must use `Intl.NumberFormat("en-US")` per CLAUDE.md.
- **Boundary**: Touch only `frontend/src/components/FleetOverview/CategoryChart.tsx`, an optional sibling `frontend/src/components/FleetOverview/categoryLabels.ts`, and matching `*.test.tsx` files under `frontend/src/components/FleetOverview/`.
- **Layout**: Desktop-only (≥1280px) per CLAUDE.md. The chart's axis must remain readable without overlap. Implementer chooses tick rotation and/or label abbreviation if width is constrained; either choice is acceptable as long as no axis label is clipped or visually overlaps a neighbour at 1280px viewport width.
- **Performance**: The lookup is an O(1) constant-time map at render time; no measurable impact expected.
- **Accessibility**: Axis tick + tooltip text remain plain readable strings (no icon-only encoding). Contrast tokens unchanged.

## Open questions

(none)

## References

- `frontend/src/components/FleetOverview/CategoryChart.tsx` — component being modified
- `frontend/src/routes/_layout/index.tsx` — Fleet Overview route that hosts the chart
- `docs/data-analysis/tp-parko-report.md` — source for the 18 distinct `KATEGORIJA_KLASE` codes (line ~100)
- `docs/decisions/0021-*.md` — Chakra UI v3 + theme tokens (no raw hex, no inline pixel bypass)
- `CLAUDE.md` — implementer rules: `Intl.NumberFormat("en-US")` + `tabular-nums` for numeric display; desktop-only

## Change log

- 2026-04-29 — initial; Wave 2 polish covering user-feedback item 1.1 (human-readable EU vehicle category codes on Fleet Overview)

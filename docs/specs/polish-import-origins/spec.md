# Spec: Polish — Import Origins KPI Tile Layout

> **Slug:** `polish-import-origins`  **Priority:** P2 (polish)  **Source:** user feedback 2026-04-29 item 7.2 (with verification of item 7.1 fixed upstream)

## Summary

Small Wave 2 polish for the Import Origins dashboard (`/import-origins`). At narrow desktop lg-breakpoint widths (~1280–1400px viewport, 4-column grid → ~270–300px per tile), the 56px icon on each KPI tile (Domestic / EU / Non-EU / Unknown) plus the count text overflows the tile — most visibly the EU card's icon clips on the right edge. This spec shrinks the icon to the 40px size used by the Fleet Overview KPI pattern and verifies (a) no clipping at the narrowest desktop breakpoint, and (b) the Domestic tile now displays a non-zero count once Wave 1 `polish-data-quality` (ADR-0025 4-bucket rule) is in place.

## Requirements (EARS-lite)

- **REQ-1**: WHEN the Import Origins dashboard renders its 4 KPI tiles (Domestic / EU / Non-EU / Unknown), THE SYSTEM SHALL pass `size={40}` (down from `size={56}`) to each tile's react-icon (`FiHome`, `FiGlobe`, `FiNavigation`, `FiHelpCircle`).
  - **Acceptance**:
    - `frontend/src/routes/_layout/import-origins.tsx` contains four icon usages with `size={40}` and zero usages of `size={56}` in the KPI tile region (≈ lines 220–300).
    - `make check-frontend` is green (eslint + prettier + tsc + knip + vitest).
- **REQ-2**: WHEN the dashboard is viewed at the narrowest supported desktop breakpoint (1280px wide viewport, lg = 4-column grid), THE SYSTEM SHALL render each tile's icon AND its count fully visible without horizontal clipping.
  - **Acceptance**:
    - Visual verification at 1280px viewport: no icon clipped on the right edge of any of the 4 tiles.
    - If 40px still clips at 1280px, implementer falls back to the absolute-positioned icon layout described under **Decisions** §2 — same pass criterion (no clipping) applies.
- **REQ-3**: WHEN the snapshot contains rows that satisfy the ADR-0025 Domestic rule (delivered by Wave 1 `polish-data-quality`), THE SYSTEM SHALL display a non-zero count in the Domestic KPI tile on the Import Origins dashboard.
  - **Acceptance**:
    - Visual confirmation against a populated snapshot — Domestic count > 0.
    - No new test added at the tile level; the Domestic-rule logic is asserted by the Wave 1 backend tests.
- **REQ-4**: WHEN this spec is implemented, THE SYSTEM SHALL keep all currently-passing Import Origins tests passing.
  - **Acceptance**:
    - `cd frontend && npm test -- import-origins` remains green.
    - `make check-frontend` remains green.

## Non-goals

- The Domestic-rule backend logic itself (delivered by Wave 1 `polish-data-quality`, ADR-0025).
- Other Import Origins layout work — origin charts already follow ADR-0027 single-column full-width; if an audit during implementation finds a violation, capture it as a side note in the task's `notes.md`, do **not** fix it in this spec.
- Translation / i18n changes to tile labels.
- Filter integration — pre-`global-filters`.
- Mobile-responsive tweaks (project is desktop-only per CLAUDE.md).

## Constraints

- Stack: Chakra UI v3 + react-icons (per ADR-0021); icons sized via the `size` prop.
- Layout: must hold at lg=1280px desktop minimum. No mobile breakpoint work.
- Tests: REQ-1 is a render-time prop change, not behavior — visual verification is sufficient. No new unit tests required unless the fallback layout in REQ-2 is taken, in which case the implementer judges whether a snapshot test adds value.
- Boundary: frontend-only. No backend / API / schema changes.

## Decisions to pin

1. **Icon size**: `size={40}` (matches the Fleet Overview KPI tile pattern referenced in CLAUDE.md and `docs/design-rubric.md` §11).
2. **Layout fallback**: if `size={40}` still clips at the narrowest desktop breakpoint (unlikely but possible), reposition icons to `position="absolute" right={3} top={3}` on the tile and let the count/label flow fill the card width. Implementer judges based on the visual check in REQ-2.
3. **No new tests** for the size change itself (REQ-1) — pixel size is a render-time prop, visual verification is enough.

## Dependencies

- **Wave 1 `polish-data-quality`** — must land first. It implements the ADR-0025 4-bucket rule (`docs/specs/polish-data-quality/spec.md`) which is what makes the Domestic count non-zero. REQ-3 is a verification-only requirement against that delivered logic; this spec does NOT touch backend code.

## Open questions

_(none — all decisions pinned above.)_

## References

- `frontend/src/routes/_layout/import-origins.tsx` — KPI tile region (≈ lines 220–300; specifically the four `size={56}` icon usages around lines 228–249)
- `docs/specs/polish-data-quality/spec.md` — Wave 1 dependency delivering the Domestic rule
- `docs/decisions/0025-*.md` — ADR-0025 4-bucket Domestic / EU / Non-EU / Unknown rule
- `docs/decisions/0021-*.md` — ADR-0021 Chakra UI v3
- `docs/decisions/0027-*.md` — ADR-0027 single-graph-per-row dashboard layout (verify already complies)
- `docs/design-rubric.md` §11 — proven KPI tile patterns (Fleet Overview reference)
- User feedback 2026-04-29 — items 7.1 (verified upstream) and 7.2 (this spec)

## Change log

- 2026-04-29 — initial. Wave 2 polish: shrink Import Origins KPI tile icons from 56→40 to fix EU card clipping at lg breakpoint; verify Domestic count non-zero post Wave 1.

# 0026 — Adopt FilterModal as canonical dashboard filter UI

> Status: accepted
> Date: 2026-04-29
> Deciders: autonomous loop

## Context

Filter UIs across the 6 contract dashboards are inconsistent. Fleet Database ships a 5-section modal popup (`frontend/src/components/FleetDatabase/FilterModal.tsx`) with `ActiveFilterChips` and a URL-encoded `FilterSpec` codec; Brand & Model uses an inline always-visible filter panel; the other 4 dashboards have no filtering at all. User feedback 2026-04-29 explicitly asked for the FilterModal pattern on every dashboard, and Wave 2 polish specs need a shared answer before they can plan their UIs in parallel.

## Decision

The 5-section FilterModal pattern proven in `frontend/src/components/FleetDatabase/FilterModal.tsx` is the standard for **all** dashboard filter UIs — modal popup over inline panel, `<ActiveFilterChips>` summary above content, URL-encoded `FilterSpec` for shareable links and back/forward state, and `key`-based remount on cancel-and-reopen so unsaved edits don't leak.

- Sections: status, region, brand/model, year range, fuel — extensible per dashboard (a dashboard may omit irrelevant sections or add one, but the visual pattern and codec stay identical).
- Until the Wave 3 `global-filters` spec lands, the canonical reference implementation lives at `frontend/src/components/FleetDatabase/FilterModal.tsx` and Wave 2 polish specs that need filtering (starting with `polish-brand-model`) consume it via direct import.
- Brand & Model's existing inline `FilterPanel` is **deprecated** and will be removed in `polish-brand-model`.
- When `global-filters` lands, the component will move to `frontend/src/components/Filters/`; consumers will be migrated at that point.

This refines ADR-0021 (Chakra UI v3 + theme tokens) by pinning a concrete cross-dashboard component pattern rather than just a token vocabulary.

## Consequences

### Positive

- Wave 2's 8 parallel polish specs all consume the same component, eliminating per-spec UX bikeshedding.
- URL-encoded state means filter combinations are shareable and survive back/forward — already validated on Fleet Database.
- The `design-reviewer` agent gets one filter exemplar to compare against, simplifying its rubric checks.

### Negative / tradeoffs

- Direct import from `FleetDatabase/` couples consumers to a feature folder until the Wave 3 move. The cost is mechanical refactoring later, not a re-design.
- Modal-over-inline costs one extra click vs. always-visible inline panels. We accept this for desktop dashboards because the active-chips row keeps current state visible without opening the modal.
- Dashboards with very few filterable fields (e.g. one or two) get a heavier UI than strictly needed; consistency wins over optimal per-dashboard density.

### Neutral

- Mobile concerns do not apply — the project is desktop-only per the existing CLAUDE.md rule and ADR-0021.

## Alternatives considered

- **Keep both patterns (inline for simple dashboards, modal for complex)**: rejected — user feedback 2026-04-29 was explicit that the modal pattern should be used everywhere; mixing patterns also makes the `design-reviewer` rubric ambiguous.
- **Build the shared component now under `frontend/src/components/Filters/`**: rejected — premature abstraction. We do not yet know which sections are truly common across all dashboards vs. dashboard-specific. Wave 2 will surface that, and Wave 3 `global-filters` will harvest it into the shared location with concrete evidence.
- **Drawer (off-canvas panel) instead of modal**: rejected — drawers are a mobile pattern; on desktop a centered modal is already the proven exemplar in `docs/design-rubric.md` §11.

## References

- `frontend/src/components/FleetDatabase/FilterModal.tsx` — canonical reference implementation
- `docs/design-rubric.md` §11 (proven patterns) — FilterModal is already an exemplar there
- ADR-0021 — Chakra UI v3 + theme tokens (this ADR refines, not supersedes)
- Wave 2 spec `docs/specs/polish-brand-model/` (forthcoming) — first consumer post-decision
- Wave 3 spec `docs/specs/global-filters/` (forthcoming) — relocates the component

# 0027 — Single graph per row, full-width, on all dashboards

> Status: accepted
> Date: 2026-04-29
> Deciders: autonomous loop

## Context

The 6 contract dashboards shipped with a mix of 2-up `SimpleGrid` chart rows and full-width hero rows. User feedback 2026-04-29 (items 4.4, 6.3, "graphs single per row as before and in every other page") asks for a uniform full-width-one-graph-per-row layout. This is implicit in `docs/design-rubric.md` §11 "proven patterns" via the Fleet Overview hero pattern but was never enforced as an explicit rule, so dashboards drifted. Wave 2 polish specs need the rule pinned before they refactor existing chart rows in parallel.

## Decision

Every dashboard's main chart area uses **one graph per row at full container width** — charts stack vertically in a single column. No 2-up, 3-up, or any multi-column `SimpleGrid` stacking is permitted for the main chart area.

Exemptions:

- **KPI tile rows** (small numeric summaries; e.g. the 4 bloc KPIs on Import Origins, the 4 KPIs on Fleet Overview) continue to use multi-column grids — these are tiles, not charts.
- **Filter chips row, header row, results-count badges**, and similar small summary surfaces are not "charts" and are not constrained by this rule.
- **Side-by-side micro-tables** (e.g. CorporateConcentrationRanking + AvgAgeRanking on Regional) are case-by-case; the default is to fold into one full-width row, and an exception requires `design-reviewer` sign-off recorded in the per-spec `design-review.md`.

The `design-reviewer` rubric checklist (per ADR-0022) gains this as a hard P0 gate item; a violating layout fails design-review.

## Consequences

### Positive

- Charts are wider, so axis labels, legends, and small-multiple breakdowns all fit without truncation — directly addresses several 2026-04-29 punchlist items.
- Layout decisions become mechanical for Wave 2 implementers; less per-spec design effort.
- The `design-reviewer` gets a crisp P0 gate item, reducing review-cycle ambiguity.

### Negative / tradeoffs

- Long dashboards become taller; users scroll more vertically. Acceptable on desktop; we mitigate via section anchoring and tighter chart heights where possible.
- Some chart pairs that were intentionally side-by-side for visual comparison (e.g. "EU vs Non-EU brand mix") lose that affordance. Designers are expected to use small-multiples or a single faceted chart instead.
- Existing 2-up `SimpleGrid` rows must be refactored across all 6 dashboards, expanding Wave 2 scope.

### Neutral

- KPI rows and chip rows are explicitly out of scope for this rule — no change to existing summary surfaces.

## Alternatives considered

- **Allow 2-up at viewport widths ≥ some breakpoint**: rejected — the project is desktop-only, so all viewports are the "wide" case; 2-up is exactly what the rule is forbidding.
- **Per-dashboard discretion (recommend single, allow 2-up with justification)**: rejected — that is the status quo and produced the inconsistency the rule is fixing. Hard rule with named exemptions is enforceable; soft guidance was not.
- **Document in `docs/design-rubric.md` §11 only, no ADR**: rejected — design-rubric is editable and the rule needs a stable, dated reference for Wave 2 specs to cite. ADR provides that anchor; rubric continues as the implementer-facing how-to.

## References

- `docs/design-rubric.md` §10 (anti-patterns) — adds "2-up SimpleGrid for main chart row"
- `docs/design-rubric.md` §11 (proven patterns) — single-graph-per-row is now explicit, not implicit
- ADR-0021 — Chakra UI v3 + theme tokens (governs how the full-width row is built)
- ADR-0022 — design-reviewer agent (this ADR adds a P0 gate item to its rubric)

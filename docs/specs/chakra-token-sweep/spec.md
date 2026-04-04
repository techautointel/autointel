# Spec: Chakra Token Sweep — Remove Hardcoded Hex Literals from Chart Components

> **Status: OBSOLETE — work absorbed by fleet-overview design-review iter1→iter3 (2026-04-27).** All 5 hex violations listed below were resolved as part of the design polish pass: each chart now reads `ui.primary` via `system.token.var("colors.ui.primary")`. Repo grep `grep -rE '#[0-9a-fA-F]{3,8}' frontend/src --include='*.tsx'` (excluding theme.tsx, *.test.tsx, routeTree.gen) returns zero hits. Spec retained for audit trail; do not `/plan` or `/implement`.

> **Slug:** `chakra-token-sweep`  **Priority:** P2  **Source:** ADR-0021 (Chakra UI v3 + theme tokens as frontend UI standard)

## Background

This is a debt-cleanup feature filed after ADR-0021 was ratified, not a new product capability. ADR-0021 establishes the rule: "no hardcoded hex literals in `.tsx` files; reviewer greps for `#[0-9a-fA-F]{3,8}` and rejects unjustified hits." A pre-spec audit (2026-04-27) found 5 violations, all in `frontend/src/components/FleetOverview/`:

```
CategoryChart.tsx:27   const BAR_COLOR = "#3182ce"
AgeChart.tsx:15        const BAR_COLOR = "#d69e2e"
FuelChart.tsx:12       const BAR_COLOR = "#38a169"
CountyChart.tsx:13     const BAR_COLOR = "#805ad5"
OwnerTypeChart.tsx:16  const SLICE_COLORS = ["#3182ce", "#dd6b20", "#718096"]
```

No other `.tsx` files (excluding `theme.tsx` where colors are *defined*, `*.test.tsx`, and `routeTree.gen.ts`) contain hex literals. No inline pixel-style bypass patterns (`style={{ padding: "..." }}` etc.) were found, so this sweep is narrowly scoped to chart fill/stroke colors.

## Summary

Replace hardcoded hex color literals in the 5 FleetOverview chart components with Chakra theme token references resolved at runtime via `system.token.var("colors.ui.<token>")` (per `docs/design-rubric.md` §10). After this change, the codebase will satisfy the ADR-0021 reviewer grep gate on `.tsx` files. Audience: developers and the reviewer agent — there is no user-visible behavior change beyond a possible palette shift, which is governed by the open question below.

## Requirements (EARS-lite)

- **REQ-1**: WHEN a Recharts chart in `frontend/src/components/FleetOverview/` renders a bar or pie-slice fill, THE SYSTEM SHALL resolve its color from a Chakra theme token (e.g. `colors.ui.primary`, `colors.ui.success`, `colors.ui.warning`, `colors.ui.error`, `colors.ui.secondary`, `colors.ui.accent`, `colors.ui.text.muted`) via `system.token.var(...)`, not from a hardcoded hex literal.
  - **Acceptance**:
    - Each of `CategoryChart.tsx`, `AgeChart.tsx`, `FuelChart.tsx`, `CountyChart.tsx`, `OwnerTypeChart.tsx` references at least one `system.token.var("colors.ui.…")` call for its fill/stroke source.
    - No `Bar`, `Cell`, `Pie`, or `Area` component in these files receives a `fill=` or `stroke=` prop containing a `#` hex literal.
- **REQ-2**: WHEN a chart component declares a color value, THE SYSTEM SHALL NOT introduce a module-scope constant containing a hex literal (e.g. `const BAR_COLOR = "#xxx"`). Color values must either (a) be assigned inside the component body from `system.token.var(...)`, or (b) be inlined directly as a token reference at the JSX call site.
  - **Acceptance**:
    - `grep -nE '^(const|let|var) [A-Z_]+ *= *"#' frontend/src/components/FleetOverview/*.tsx` returns no matches.
    - No top-level array/string literal in these 5 files contains `#`.
- **REQ-3**: WHEN the codebase is greped for hex literals in `.tsx` source, THE SYSTEM SHALL contain zero hits outside the explicitly-allowed exclusions (`theme.tsx`, `*.test.tsx`, `routeTree.gen.ts`).
  - **Acceptance**:
    - The command `grep -rE '#[0-9a-fA-F]{3,8}\b' frontend/src --include='*.tsx' | grep -v -E '(theme\.tsx|\.test\.tsx|routeTree\.gen)'` exits with no matches (empty stdout, exit code 1 from the outer pipeline is acceptable per grep semantics).
- **REQ-4**: WHEN a developer runs `make check-frontend`, THE SYSTEM SHALL pass the full gate (eslint, prettier --check, tsc, knip, vitest) after the sweep, with no new lint or type errors introduced by the token migration.
  - **Acceptance**:
    - `make check-frontend` exits 0 on a clean working tree post-change.
    - No previously-passing test transitions to failing because of this sweep.

## Non-goals

- Editing `frontend/src/theme.tsx` to add new tokens — only in scope if the user picks **Option C** in the open question below.
- Sweeping hex literals from `*.css`, `*.module.css`, SVG attributes, or any non-`.tsx` files.
- Sweeping inline pixel/length style props (`style={{ padding: "16px" }}` and similar) — pre-audit found zero hits in `.tsx`, so this sweep does not address them.
- Refactoring chart logic, axes, gridlines, tooltips, legend behavior, or rendering structure — that belongs to the design-reviewer pass under ADR-0022.
- Visual redesign of the FleetOverview dashboard beyond the minimum palette change required by the chosen token-mapping option.
- Any backend changes.
- Adding Storybook stories, snapshot tests, or visual-regression tooling.

## Constraints

- **Stack**: must use Chakra UI v3 token API as documented in `docs/design-rubric.md` §10 — `system.token.var("colors.ui.<token>")` returns a CSS variable string suitable for Recharts `fill`/`stroke` props.
- **Scope discipline**: only the 5 files listed in Background may be modified for color logic. If Option C is chosen, `frontend/src/theme.tsx` is additionally in scope (palette-additions only — no removal of existing `ui.*` tokens).
- **Gate**: `make check-frontend` must remain green; the ADR-0021 reviewer-grep check must return clean.
- **No behavior change**: chart data, axis configuration, responsive sizing, and Recharts component selection must remain functionally identical (REQ-4 protects this via the existing test/lint gate).

## Open questions

- [ ] **(PRIMARY — blocks `/plan`)** Which token-mapping option does the user want? The 5 existing colors were chosen for visual variety; collapsing them all to `ui.primary` would make every chart the same blue. Options:
  - **Option A — single-accent**: all charts use `ui.primary`. Simplest, monochrome, cleanest data-ink. Differentiation by chart titles only.
  - **Option B — semantic-mapped (recommended default)**: each chart maps to an existing semantic token preserving the original hue intent — Category → `ui.primary` (blue), Age → `ui.warning` (amber, matches `#d69e2e`), Fuel → `ui.success` (green, matches `#38a169`), County → `ui.accent` or `ui.secondary` (closest to purple `#805ad5`), OwnerType slices → `[ui.primary, ui.warning, ui.text.muted]`. Preserves visual variety using only existing tokens; no `theme.tsx` edit required.
  - **Option C — extend theme**: add `chart.{1..5}` (or named) tokens to `frontend/src/theme.tsx` and reference those. Most flexible long-term; expands `theme.tsx` scope and requires a palette-design discussion.
- [ ] If **Option B** is chosen, is `ui.accent` or `ui.secondary` the right substitute for the County chart's purple? Confirm which existing token is closest to `#805ad5`.
- [ ] If **Option C** is chosen, what naming scheme — semantic (`chart.category`, `chart.age`, …) or ordinal (`chart.1` … `chart.5`)? And what hex values for each?

## References

- `docs/decisions/0021-*.md` — Chakra UI v3 + theme tokens standard (defines the rule this spec enforces)
- `docs/decisions/0022-*.md` — design-reviewer agent (related but distinct scope)
- `docs/design-rubric.md` §10 — Chakra token API: `system.token.var("colors.ui.<token>")`
- `frontend/src/theme.tsx` — defines `ui.primary`, `ui.secondary`, `ui.accent`, `ui.success`, `ui.warning`, `ui.error`, `ui.text.muted`, `ui.border`, `ui.surface` (excluded from this sweep — colors are *defined* here)
- `CLAUDE.md` `## Stack` — frontend UI entry restating the rule
- `frontend/src/components/FleetOverview/{CategoryChart,AgeChart,FuelChart,CountyChart,OwnerTypeChart}.tsx` — the 5 files being modified

## Change log

- 2026-04-27 — initial spec; 4 REQs, 3 open questions; primary open question (token-mapping option) blocks `/plan`.

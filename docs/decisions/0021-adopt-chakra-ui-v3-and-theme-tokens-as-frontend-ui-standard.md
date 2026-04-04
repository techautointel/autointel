# 0021 — Adopt Chakra UI v3 + theme tokens as the frontend UI standard

> Status: accepted
> Date: 2026-04-27
> Deciders: autonomous loop

## Context

The frontend already runs on Chakra UI v3 (`@chakra-ui/react ^3.14.2` + `@emotion/react ^11.14.0`) with a custom semantic-token theme at `frontend/src/theme.tsx` (colors `ui.primary`/`ui.surface`/`ui.border`/`ui.text.*`/`ui.{success,warning,error}`, Inter via `fonts.heading`/`fonts.body`, `radii.{card,button,input}`, `shadows.{card,cardHover}`). Login, layout, navbar, sidebar, DataTable, and every FleetOverview chart are built on it. Until now this stack was undocumented — not in CLAUDE.md, not in any ADR, not referenced in agent rules — which is already producing token-bypass violations such as `frontend/src/components/FleetOverview/CategoryChart.tsx:27` hardcoding `BAR_COLOR = "#3182ce"` instead of `ui.primary`. We are also introducing a `design-reviewer` agent (ADR-0022) whose value collapses if the codebase doesn't use tokens consistently — token discipline is the substrate that makes automated design critique tractable, and dark-mode/branding swaps depend on it.

## Decision

Chakra UI v3 + the custom theme at `frontend/src/theme.tsx` are the frontend UI standard. All new UI must use Chakra components and theme tokens; raw HTML elements, hardcoded hex literals, and inline pixel values that bypass the theme are not allowed.

Hard rules — enforced by the `reviewer` agent on every diff:

- **Components**: prefer Chakra over raw HTML when an equivalent exists — `Card.Root` not `<div>`, `Button` not `<button>`, `Heading`/`Text` for content, `Stack`/`HStack`/`VStack`/`SimpleGrid` for layout.
- **Colors**: no hex literals (`#[0-9a-fA-F]{3,8}`) in `.tsx` files. The reviewer greps the diff and rejects unjustified hits (check added to `.claude/agents/reviewer.md` this session).
- **Spacing**: no inline pixel `style={{ padding: "16px" }}` — use Chakra's spacing scale (`p={4}`).
- **Charts (Recharts)**: reference theme tokens via `system.token.var("colors.ui.primary")` (or by reading the CSS variable), not hex literals.

Out of scope: rewriting existing pre-ADR violations as a single batch — they are flagged for opportunistic cleanup the next time those files are touched.

## Consequences

### Positive

- One UI grammar across the app: implementer, reviewer, and the new `design-reviewer` (ADR-0022) all reason about the same component + token vocabulary.
- Dark-mode / brand-swap readiness: tokens flip via theme, hex literals do not.
- Reviewer's grep-for-hex check is mechanical — no judgement call on most violations, which keeps the green-gate cheap.
- Recharts colors now follow the theme; no more drift between Chakra surfaces and chart paint.

### Negative / tradeoffs

- High switching cost: ~10 components are already on Chakra v3. Migrating away (Tailwind, Mantine, MUI, Radix) would require rewriting all of them and rebuilding the theme primitives. The lock-in is real; we accept it because the primitives are sound and v3 is in production use elsewhere.
- Small backlog of pre-ADR violations to clean up opportunistically — e.g., `frontend/src/components/FleetOverview/CategoryChart.tsx:27` hardcodes `#3182ce`. These are not blocking, but they are debt. Cleanup happens next time the surrounding file is touched, not as a dedicated migration.
- Chakra v3 is still relatively new; breaking-change risk on minor upgrades is non-zero. Mitigated by version-pinning in `package.json` and gating upgrades on the human-approval rule for dependency bumps.

### Neutral

- No runtime-stack change today: Chakra is already installed and used. This ADR codifies what is, so future agents (especially `implementer` and `design-reviewer`) have a written contract.
- Theme is editable: `frontend/src/theme.tsx` remains the single source of truth for tokens — tuning the theme tunes the app without touching component code.

## Alternatives considered

- **Tailwind CSS** — rejected: would require ripping out Chakra and the custom theme. Tokens-via-utility-classes are noisier than tokens-via-props for this app's data-density (DataTable, charts, dense filter panels), and the migration cost dwarfs any DX gain.
- **Mantine / MUI / Radix** — rejected: switching cost > benefit. Chakra v3 is already in production use, the theme primitives are sound, and none of these alternatives offer a step-change in capability for our analytics-dashboard use case.
- **Stay framework-agnostic with raw CSS modules** — rejected: would lose the design-token discipline that makes ADR-0022's `design-reviewer` agent tractable. Token-vs-hex is mechanical to enforce; "is this CSS class consistent with the rest of the app" is not.

## References

- ADR-0022 — depends on this token discipline to make automated design critique tractable
- `frontend/src/theme.tsx` — the theme this ADR codifies
- `.claude/agents/reviewer.md` — hex-literal check enforcing the rule
- `frontend/src/components/FleetOverview/CategoryChart.tsx:27` — example pre-ADR violation flagged for opportunistic cleanup
- `CLAUDE.md` — `## Stack` Frontend UI entry

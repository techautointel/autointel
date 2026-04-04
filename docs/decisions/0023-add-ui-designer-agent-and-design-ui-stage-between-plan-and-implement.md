# 0023 — Add ui-designer agent and `/design-ui` stage between `/plan` and `/implement` for UI-touching features (refines ADR-0021 and ADR-0022)

> Status: accepted
> Date: 2026-04-27
> Deciders: autonomous loop

## Context

The 6-iteration polish journey on fleet-overview-dashboard (logged in `docs/progress.md` 2026-04-27T08:14Z → 09:32Z) exposed a workflow gap: visual decisions were being made *during* the implementer's TDD loop and *fixed* afterward by `design-reviewer` (ADR-0022) iterations. The implementer chose hardcoded hex colors, ad-hoc layouts, and decorative `ui.text.muted` for body text; the design-reviewer flagged 9 fixes and iter1→iter6 churned to converge on POLISHED. The same class of issue produced the (now-OBSOLETE) chakra-token-sweep spec — token discipline (ADR-0021) was being enforced reactively via grep, not proactively via a brief. The forcing function: pre-specifying visual decisions upstream of code is cheaper than verifying-and-fixing post-code, and the rubric (`docs/design-rubric.md` §10 anti-patterns + §11 proven patterns, locked in this session) is now mature enough to anchor a brief.

## Decision

Introduce a `ui-designer` agent and a `/design-ui <slug>` slash command that runs as the **third stage of the feature track**, between `/plan` (architecture) and `/implement` (code), for UI-touching features only. Output is a markdown brief at `docs/specs/<slug>/ui-design.md` that pins layout, components, theme tokens, chart specs, and a11y to specific `docs/design-rubric.md` sections/items. The implementer reads this brief during context loading and is instructed: "visual decisions are pre-made in this file; do not invent new ones."

The stage is **opt-in and not auto-included in `/loop`** — same incremental rollout pattern ADR-0022 used for `design-reviewer` (manual `/design-review` for ~3 sessions before being wired into `/loop` step 7.5). Run `/design-ui` manually for route-level UI features (new dashboards, forms); skip for trivial UI tweaks or backend-only features. After 3–4 features have gone through this stage, if it consistently saves design-review iterations, capture that in a follow-up ADR and wire it into `/loop` as a new conditional step (post-plan, pre-task-execution, gated on any task's Boundary touching `frontend/src/**/*.tsx`).

Three artifacts now live in `docs/specs/<slug>/`: `design.md` (architectural — file plan, owned by planner), `ui-design.md` (visual — layout, tokens, components, owned by ui-designer; NEW), `tasks.md` (execution plan with boundaries). The brief is markdown, not Figma — every visual decision cites a rubric section/item (e.g., "KPI row uses §11 #1; charts grid uses §11 #2"), which makes design-reviewer verification trivial.

## Consequences

### Positive

- Moves visual decision-making upstream of code: implementer gets a token-pinned brief instead of inventing visuals during TDD. The 6-iteration polish journey on fleet-overview-dashboard would have hit POLISHED on iter1 with a brief in place.
- Preventive enforcement of ADR-0021 token discipline: brief names tokens (`ui.primary`, `ui.warning`), so implementer cannot introduce hex literals — complements ADR-0022's grep-based detection.
- Single source of truth for visual standards: ui-designer (pre-code) and design-reviewer (post-code) both read `docs/design-rubric.md`. Pre-specification + post-verification bracket the implementer.
- Bounded cost: each `/design-ui` invocation = one Claude subagent run (~1–2 LLM calls, reads spec.md + design.md + rubric, emits markdown). No browser, no screenshots.
- Opt-in rollout avoids over-committing on backend-heavy or trivial features; same conservative pattern that worked for ADR-0022.

### Negative / tradeoffs

- Over-specification risk: a brief that pins every margin/font-size produces brittle docs that rot when specs change. Mitigation in agent definition: "Be specific but not pixel-perfect — name patterns, not pixels. 'Use KPI tile pattern §11 #1 with `ui.warning` accent' beats 'padding: 16px 24px'."
- No formal designer↔implementer feedback loop: when implementer hits a Chakra constraint the designer didn't anticipate (e.g., `<Pie label>` clipping → swap to `<Legend>`), it can REJECT the brief in `notes.md` — same retry pattern as `implementer ↔ reviewer`. If this becomes common, capture in a follow-up ADR.
- Trivial features get over-engineered if the stage runs unconditionally — handled by opt-in/manual trigger; user decides whether the feature warrants a brief.
- Adds a third spec artifact — light maintenance burden when specs are refined post-`/design-ui`.

### Neutral

- Workflow extension only: green-gate stays `make check-backend` + `make check-frontend` (ADR-0006). ui-designer writes a doc; it does not gate code.
- ADR-0021 (Chakra tokens) and ADR-0022 (design-reviewer) both remain `accepted` — this ADR refines, does not supersede. ui-designer is preventive; design-reviewer is verificative; rubric is the shared standard.
- Trigger remains a human judgement call until rollout proves out — orchestrator does not auto-invoke.

## Alternatives considered

- **Bake the visual brief into `design.md` (planner's output)**: rejected — conflates architectural and visual concerns. Planner's job is file plan + boundaries; ui-designer's job is layout + tokens + components. Different decision surface, different inputs (planner reads spec; ui-designer reads spec + design.md + rubric). Separating keeps each agent's job focused.
- **Skip the brief, rely on rubric + design-reviewer iteration**: rejected — that's exactly the pattern that produced 6 iterations on fleet-overview-dashboard. Verification-only is too late; pre-specification is cheaper.
- **Generate Figma/HTML mockups instead of markdown**: rejected — fidelity gap. Markdown brief that names tokens + cites rubric patterns gives a Chakra v3 implementer everything needed without an extra translation layer. Computer-use or Figma plugins are out of scope for the agentic loop.
- **Auto-trigger in `/loop` from day one**: rejected — same conservative rollout as ADR-0022 (opt-in first, prove it out, then wire it deeper). Avoids over-committing to a workflow that might add friction on backend-heavy or trivial features.

## References

- Refines (does not supersede) [0021](./0021-adopt-chakra-ui-v3-and-theme-tokens-as-frontend-ui-standard.md) — ui-designer enforces token discipline preventively by naming tokens in the brief.
- Refines (does not supersede) [0022](./0022-integrate-design-reviewer-agent-as-loop-iteration-trigger.md) — ui-designer reduces the need for design-reviewer iterations by pre-specifying; design-reviewer remains the post-code verification stage.
- `.claude/agents/ui-designer.md` — agent definition (read-only on code, writes only to `docs/specs/<slug>/ui-design.md`)
- `.claude/commands/design-ui.md` — slash command (`/design-ui <slug>`), pre-flights spec + delegates to subagent, logs to `docs/progress.md`
- `.claude/agents/implementer.md` — modified to load `docs/specs/<slug>/ui-design.md` during context loading
- `docs/design-rubric.md` §10 (anti-patterns) + §11 (proven patterns) — the shared standard ui-designer cites and design-reviewer scores against
- `docs/progress.md` 2026-04-27T08:14Z → 09:32Z — the 6-iteration polish journey on fleet-overview-dashboard that motivated this ADR
- `CLAUDE.md` `## Agents`, `## Workflow`, `## Authoritative docs` — synced for new agent + workflow stage + artifact

# 0022 — Integrate design-reviewer agent into /loop as iteration trigger (refines ADR-0002)

> Status: accepted
> Date: 2026-04-27
> Deciders: autonomous loop

## Context

ADR-0002 (Apr 2026) deferred Playwright E2E and explicitly excluded "screenshot diffs, pixel comparisons, and scripted browser journeys" from the `/loop` green-gate, with a revisit trigger of ≥3 features shipped to `main`. That trigger has fired: fleet-overview-dashboard and data-ingestion-tp-perf are done, plus the foundation features (ADRs 0001–0020). ADR-0020 already adopted Playwright MCP for the `qa-engineer` agent, but only for ad-hoc diagnostic probing on `/review` — not as an autonomous design-quality check. The remaining gap is that the loop ships frontend tasks once `make check-frontend` is green, with no automated check on visual hierarchy, whitespace, alignment, contrast, or token discipline (the very discipline ADR-0021 just codified). User feedback after the foundation features explicitly asked for "very polished" UI without making design judgement a green-gate.

## Decision

Add a `design-reviewer` agent to `/loop` as an **iteration trigger, not a green-gate**. ADR-0002 remains accepted: the green-gate stays `make check-backend` + `make check-frontend` only, and browser-level checks do not block tasks from flipping ✅.

Mechanism (wired this session):

1. After QA PASSes, if any completed task's Boundary touched `frontend/src/**/*.tsx` (excluding `*.test.tsx` and `routeTree.gen.ts`), the orchestrator invokes `design-reviewer`.
2. The agent takes a Playwright screenshot via the MCP server (ADR-0020), runs axe-core a11y checks via `browser_evaluate`, and scores the screenshot against `docs/design-rubric.md` (11 sections: hierarchy, whitespace, typography, color, alignment, charts/Tufte, interaction states, mobile, a11y, Chakra tokens, hygiene).
3. Verdict POLISHED → continue to Done.
4. Verdict NEEDS-WORK → orchestrator parses the fix list (each fix names a file + specific change), derives a Boundary glob from the files mentioned, appends a synthetic `Tdesign-N` task to `tasks.md`, re-enters task execution. Implementer runs `Tdesign-N` like any other task; reviewer ACCEPTs based on `make check-frontend` green.
5. **Capped at `Tdesign-2`** — never spin a third design pass. Third-pass-and-still-NEEDS-WORK ships the feature with unresolved fixes surfaced in the final report.
6. Verdict BROKEN → pause loop for human review (don't auto-fix something flagged broken).

Manual entry point preserved: `/design-review <slug-or-route>` (in `.claude/commands/design-review.md`) lets the user invoke this on-demand without `/loop`. Rubric is editable: `docs/design-rubric.md` is the source of truth and is re-read every run.

## Consequences

### Positive

- Catches the bug class component tests cannot reach: hierarchy collapse, whitespace drift, contrast failures, alignment off-by-pixel, axe-core a11y violations.
- Iteration cap (2) bounds cost — at most one extra implementer pass per feature, plus 1 vision-LLM call + 1 screenshot per pass.
- ADR-0021 token discipline gets enforced visually, not just via diff-grep — the rubric scores "Chakra tokens" as a dedicated section.
- Manual `/design-review <slug-or-route>` entry point lets the user run the same agent without `/loop`, useful for one-off polish passes on already-shipped routes.

### Negative / tradeoffs

- Subjective nagging risk: design quality is opinionated, and rubric scoring will sometimes flag debatable issues. Mitigated by the iteration cap (worst case = one extra pass) and by ACCEPT-on-`make check-frontend`-green for `Tdesign-N` (reviewer doesn't re-litigate the rubric).
- Vague-fix risk: the agent and rubric explicitly require fixes to name a file/selector + specific change. Reviewer would reject vague `Tdesign-N` work as scope-creep, but that requires reviewer vigilance.
- Dev-server-down failure mode: orchestrator pre-flights `curl http://localhost:5173`. On miss, pauses with instructions; does not auto-start servers.
- Cost: each design-review pass = 1 vision LLM call + 1 screenshot. Bounded but non-zero — ~2× iterations × ~N frontend tasks per feature. Acceptable.

### Neutral

- ADR-0002's core principle stands: green-gate is `make check-*` only, browser-level checks are not gates. The `design-reviewer` is a *task generator*, not a gate; `Tdesign-N` flips ✅ on the same lint/test gate as any other task.
- Outside the 3-retry implementer budget: design-reviewer spawns its own iteration counter (capped at 2), so a `Tdesign-1` failure does not consume the implementer's retries on the original task.
- Trigger is mechanical (frontend `.tsx` boundary, excluding tests and generated route tree), so backend-only features skip design-review entirely with no overhead.

## Alternatives considered

- **Make design-reviewer a hard gate (block ✅ on POLISHED)** — rejected: design quality is opinionated; would burn the implementer retry budget on subjective issues; reverses ADR-0002's core principle. The rubric is good enough to suggest fixes, not good enough to block shipping.
- **Run design-reviewer only manually via `/design-review` (no `/loop` integration)** — rejected: defeats the purpose of an autonomous loop. The user explicitly asked for autonomous polish behavior; manual-only would leave every iteration depending on a human prompt.
- **No iteration cap (auto-fix until POLISHED)** — rejected: risks infinite spin on subjective issues (the agent and a perfect rubric do not exist). Cap at 2 keeps cost bounded at the price of occasionally shipping with one open issue.
- **Iteration cap at 1 (single shot, no auto-fix)** — rejected: first-pass fixes are usually obvious wins (alignment, contrast, missing aria-label). 2 iterations is the sweet spot for the user's "very polished" goal — the second pass is where rubric findings actually land.

## References

- ADR-0002 — refines (does not supersede); core principle "browser-level checks are not green-gates" preserved
- ADR-0020 — Playwright MCP infrastructure this agent relies on
- ADR-0021 — Chakra token discipline the rubric's "Chakra tokens" section enforces
- `.claude/agents/design-reviewer.md` — agent definition
- `.claude/commands/design-review.md` — manual entry point
- `.claude/commands/loop.md` — step 7.5 wiring
- `.claude/agents/reviewer.md` — Chakra hex check (supports ADR-0021)
- `docs/design-rubric.md` — the rubric the agent applies; editable source of truth
- `docs/progress.md` — fleet-overview-dashboard + data-ingestion-tp-perf shipping is the trigger

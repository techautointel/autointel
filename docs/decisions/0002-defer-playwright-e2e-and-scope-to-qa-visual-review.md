# 0002 — Defer Playwright E2E framework and scope future use to qa-engineer visual review

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

Girena Duomenys is an analytics dashboard (DB-1…DB-6, QB-1) backed by a read-heavy FastAPI + SQLModel API over a 2.4M-row vehicle registry — it is not a transactional app with critical user flows (checkout, payment, auth-gated state mutations) where browser-level E2E coverage pays for itself. The autonomous `/loop` uses `pytest` + `npm test` pass as a hard gate before a task flips to ✅, with a 3-retry budget per task before the `debugger` agent is invoked and the loop pauses. Browser-based E2E tests are historically the flakiest layer of any stack (timing, rendering, network jitter, headless-Chromium quirks), and false REJECTs from a flaky Playwright gate would burn the retry budget, stall the loop, and erode trust in the green-gate signal. Zero features have shipped yet; there is no observed UX-regression pain to justify the infra cost now.

## Decision

Defer adopting Playwright (or any browser-level E2E framework) until at least three user-facing features have shipped to `main`, and when it is adopted, scope it to the `qa-engineer` agent's ad-hoc visual review via the Playwright MCP server — never as an autonomous test gate inside the `/loop`.

Concretely:

- Until the trigger fires, the test pyramid is pytest (backend) + Vitest/React Testing Library (frontend component/unit) only.
- When the trigger fires, a follow-up ADR supersedes this one with the actual Playwright integration shape. That integration invokes Playwright through the MCP tool surface during `/review <slug>` so `qa-engineer` can drive the browser, take screenshots, and reason about layout/UX during human-reviewable QA passes.
- Screenshot diffs, pixel comparisons, and scripted browser journeys are explicitly excluded from the `/loop` green-gate. The loop continues to gate on `pytest` + `npm test` only.

## Consequences

### Positive

- `/loop` green-gate stays fast and deterministic; no flaky browser tests consuming the 3-retry budget.
- No Playwright container, browser downloads (~400MB), or CI matrix expansion while we have zero features to exercise.
- `qa-engineer` eventually gets a human-in-the-loop visual review tool without turning it into a brittle automated gate — the ergonomic fit matches how visual regressions are actually caught (a human looking at a screenshot), not how they pretend to be caught (a pixel diff threshold).

### Negative / tradeoffs

- Pure layout, CSS, and cross-browser rendering bugs will not be caught by the automated gate — they surface only during manual `/review` passes or user feedback.
- No regression safety net for interactive dashboard flows (filter → chart re-render, pagination, drill-down) beyond component tests, which cannot catch composition-level bugs.
- When the trigger fires, the follow-up ADR still has to solve the "what does `qa-engineer` check, and on what cadence" design question — we are deferring that design work, not eliminating it.

### Neutral

- The decision is reversible: the trigger (≥3 features shipped) is concrete and observable via `docs/progress.md`, and the follow-up ADR is a natural forcing function.
- No stack change in `CLAUDE.md` today — Playwright is not being added, it is being explicitly *not* added.

## Alternatives considered

- **Add Playwright E2E framework now**: rejected because there are zero shipped features to exercise, the `/loop` gate would gain a known-flaky layer before it has a known-valuable one, and the infra cost (CI runners, browser downloads, fixtures) lands before any regression-pain signal justifies it.
- **Storybook + Chromatic for visual regression instead**: rejected because Chromatic solves *component*-level visual diffs, which is also the flakiest part of the `/loop` gate story (anti-aliasing, font rendering, theme drift all produce false positives), and it adds a third-party SaaS dependency with a non-trivial pricing and auth-token story. The problem we are solving is "catch UX bugs a human would notice," not "enforce pixel-exact component snapshots," and Storybook/Chromatic optimizes for the latter.
- **Skip browser testing entirely, forever**: rejected because once the dashboard has multiple composed flows (filters + charts + regional drill-down + query builder interacting), there *will* be a visual/interaction class of bug that component tests cannot reach, and a human-driven Playwright MCP session is the cheapest way to catch it. This ADR defers that tool, it does not reject it.

## References

- `docs/scope.md` — F3 Visualization & Reporting (the dashboards a future `qa-engineer` pass would visually review)
- `docs/features.md` — DB-1…DB-6, QB-1 (the interactive UI surfaces)
- `CLAUDE.md` — `## Autonomous loop safety` (retry budget + green-gate rules this ADR protects)

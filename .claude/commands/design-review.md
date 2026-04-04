---
description: Visual + UX critique of a frontend route or feature. Screenshots, axe-core a11y, contrast checks, and rubric scoring. Produces a fix list — does not edit code.
argument-hint: <slug-or-route> [viewports=desktop|desktop,mobile]
---

You are handling `/design-review $ARGUMENTS`.

## Steps

1. Parse `$ARGUMENTS`:
   - First token: either a feature slug (matches `docs/specs/<slug>/`) or a literal route starting with `/`.
   - Optional `viewports=...` flag, **defaults to `desktop` only** (this is a desktop-only project per design-rubric §8). Mobile must be opted-in explicitly via `viewports=desktop,mobile`.

2. **Sanity-check the dev server** before delegating:
   - `curl -sf http://localhost:5173 >/dev/null` — Vite up?
   - `curl -sf http://localhost:8000/api/v1/utils/health-check/ >/dev/null` — API up?
   - If either fails, tell the user to start `make backend-dev` + `make frontend-dev` and stop.

3. **Invoke the `design-reviewer` subagent** with the parsed arguments.

4. **Summarize the result to the user**:
   - Verdict (POLISHED / NEEDS-WORK / BROKEN)
   - Top 3 fixes with file paths
   - Path to the full report and screenshots

5. **Offer next step**, depending on verdict:
   - **POLISHED**: nothing to do. Done.
   - **NEEDS-WORK**: offer to launch `implementer` against the fix list (user confirmation required — this writes code).
   - **BROKEN**: surface the critical issues; recommend the user inspect screenshots before deciding.

6. **Append to `docs/progress.md`**:
   - `- <ISO-8601 UTC>  <slug-or-route>  DESIGN-REVIEW  <verdict>  <fixes-count> fixes`

## Notes

- This command is **not part of `/loop`** and does not gate task completion (per ADR-0002 — browser-level checks are diagnostic).
- The agent caps the review at one pass per invocation. To iterate: run `/design-review`, have the implementer apply fixes, then re-run `/design-review`.
- If the user wants the agent to *also* apply fixes, they should follow up with `/implement <slug> <task-id>` against a task that references the design-review report. This keeps the design-reviewer read-only.

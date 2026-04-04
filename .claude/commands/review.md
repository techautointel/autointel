---
description: Full feature review — reviewer (if not already ACCEPTed) + qa-engineer end-to-end. Produces review.md.
argument-hint: <slug>
---

You are handling `/review $ARGUMENTS`.

## Steps

1. Parse `$ARGUMENTS` to `<slug>`.
2. Read `docs/specs/<slug>/tasks.md`. Verify all tasks are `✅ done`. If not, list pending/blocked tasks and tell the user which to finish first. Stop.
3. Invoke the `reviewer` subagent one more time in "full-feature" mode:
   - Pass `<slug>` and `task-id = ALL`.
   - Reviewer inspects the diff across all tasks for consistency + architectural integrity.
4. Invoke the `qa-engineer` subagent with `<slug>`. It brings up the stack and exercises every REQ end-to-end.
5. Summarize to the user:
   - Reviewer full-feature verdict
   - QA PASS/FAIL with REQ-by-REQ results
   - Any new tasks the QA engineer wants to file
6. If QA filed new tasks:
   - Echo the proposed tasks to the user.
   - Offer to `/plan <slug>` to append them (user confirmation required before touching `tasks.md`).
7. Append log line to `docs/progress.md`:
   - `- <ISO-8601 UTC>  <slug>  REVIEW  <PASS|FAIL>  <summary>`
8. If QA PASSes and reviewer ACCEPTs: move `<slug>` from "In flight" to "Done" in `docs/progress.md`.

---
description: Execute one task for a feature. Implementer → Reviewer. Task flips to ✅ only on ACCEPT + green tests.
argument-hint: <slug> [task-id]
---

You are handling `/implement $ARGUMENTS`.

## Steps

1. Parse `$ARGUMENTS` into `<slug>` and optional `<task-id>`.
2. Check `.claude/KILLSWITCH`. If present, report "HALTED — kill-switch present" and stop.
3. Read `docs/specs/<slug>/tasks.md`.
4. If no `<task-id>` given, pick the first `⬜ pending` task whose `Depends` are all `✅`. If none, report "no unblocked pending tasks" and stop.
5. Invoke the `implementer` subagent with `<slug>` and `<task-id>`.
   - Expected outcomes: `success`, `boundary-conflict`, `blocked-after-3-retries`, `halted-killswitch`.
6. On **success** from implementer:
   a. Invoke the `reviewer` subagent with `<slug>` and `<task-id>`.
   b. On `ACCEPT`:
      - Flip task to `✅ done` in `tasks.md` (implementer already did this, verify).
      - Append log line to `docs/progress.md`:
        - `- <ISO-8601 UTC>  <slug>  <task-id>  IMPL→REVIEW  ACCEPT`
      - Tell the user: task id, files touched, next pending task id.
   c. On `REJECT`:
      - Unflip task to `🔄 in-progress` if needed.
      - Re-invoke `implementer` with the reviewer's required changes as context. This counts against the implementer's retry budget.
      - Repeat review cycle.
   d. If reviewer REJECTs twice in a row → invoke `debugger` and pause. Tell user.
7. On **boundary-conflict** from implementer:
   - Mark task `❌ blocked` with reason.
   - Tell user to run `/plan <slug>` to refine Boundary.
8. On **blocked-after-3-retries**:
   - Invoke `debugger` with `<slug>` `<task-id>`.
   - Pause the task (leave as `❌ blocked`), append findings.
   - Tell user the root-cause class + what's needed.
9. Update `docs/progress.md` "In flight" row with current phase/task.

## Guardrails

- Always check kill-switch first.
- One task per invocation. Do NOT chain to the next task automatically — that's what `/loop` is for.

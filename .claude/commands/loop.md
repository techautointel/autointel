---
description: Fully autonomous end-to-end loop for one feature — spec (if needed) → plan (if needed) → implement every task → review → QA → design-review (UI features). Respects kill-switch.
argument-hint: <slug-or-prose>
---

You are handling `/loop $ARGUMENTS`. This is the **fully autonomous loop**. You are the orchestrator. Do not stop to ask the user questions — either proceed or halt cleanly with a report.

## Contract

- **Kill-switch**: before *every* iteration, check `.claude/KILLSWITCH`. If present → halt, report "HALTED — kill-switch present", leave state consistent.
- **No silent failures**: every state change (task phase, verdict, error) appends a line to `docs/progress.md`.
- **No scope creep**: never invoke agents outside the flow below.
- **Human escalation**: when `debugger` returns "requires human intervention", pause and report. Do not retry.
- **Design polish (UI features only)**: after QA PASS, if any task in this feature touched `frontend/src/**/*.tsx` (excluding `*.test.tsx`), run `design-reviewer`. NEEDS-WORK auto-appends a synthetic `Tdesign-N` task and re-enters the task loop. Capped at `Tdesign-2` — never spin a third design pass. BROKEN pauses the loop.

## Steps

1. **Resolve slug**:
   - If `$ARGUMENTS` is an existing `docs/specs/<slug>/` directory, use that slug.
   - Otherwise treat `$ARGUMENTS` as prose → run `/spec` flow first (invoke `spec-refiner`) → derive slug.
2. **Kill-switch check**. Halt if present.
3. **Ensure spec exists**:
   - If `docs/specs/<slug>/spec.md` is missing, invoke `spec-refiner`.
   - If spec has unresolved Open questions, **pause and report** — autonomous loop cannot resolve ambiguity. User must `/refine`.
4. **Kill-switch check**. Halt if present.
5. **Ensure plan exists**:
   - If `docs/specs/<slug>/design.md` or `tasks.md` is missing, invoke `planner`.
6. **Task execution loop** — repeat until all tasks are `✅` or the loop halts:
   a. Kill-switch check.
   b. Find next `⬜ pending` task with all Depends `✅`. If none: break loop (all done or remaining tasks blocked).
   c. Invoke `implementer` with `<slug>` + `<task-id>`.
   d. On implementer success → invoke `reviewer`.
      - ACCEPT → log `IMPL→REVIEW ACCEPT`, continue to next task.
      - REJECT → re-invoke `implementer` with review as context. If 2 REJECTs in a row → invoke `debugger`, pause loop, report.
   e. On implementer `boundary-conflict` → mark task `❌ blocked`, log, **pause loop**, report to user (planner refinement needed).
   f. On implementer `blocked-after-3-retries` → invoke `debugger`, pause loop, report root-cause class.
   g. Append a log line per transition to `docs/progress.md`.
7. **Feature completion** — when task execution loop exits normally (all `✅`):
   a. Kill-switch check.
   b. Invoke `/review <slug>` flow: `reviewer` in full-feature mode + `qa-engineer`.
   c. On QA FAIL with new tasks proposed → **pause loop**, report the proposed tasks, let user decide whether to append them and re-run `/loop`.
   d. On full PASS → continue to step 7.5 (design polish) before declaring Done.

7.5. **Design polish** — only if QA PASSed AND any completed task's Boundary touched `frontend/src/**/*.tsx` (excluding `*.test.tsx` and `routeTree.gen.ts`):
   a. Kill-switch check.
   b. Track a counter `design_iter` starting at 0. Cap is 2.
   c. Confirm dev server is up: `curl -sf http://localhost:5173 >/dev/null && curl -sf http://localhost:8000/api/v1/utils/health-check/ >/dev/null`. If either is down, **pause loop**, report "design-review skipped — dev server not running. Start `make backend-dev` + `make frontend-dev` and re-run `/loop <slug>`." Do not start dev servers yourself.
   d. Invoke `design-reviewer` subagent with `<slug>` and `iteration=<design_iter+1>`.
   e. Branch on verdict:
      - **POLISHED** → log `DESIGN-REVIEW POLISHED`, continue to step 8.
      - **BROKEN** → log `DESIGN-REVIEW BROKEN`, **pause loop**, surface the report path + critical issues to the user. Do not auto-fix something flagged broken.
      - **NEEDS-WORK** AND `design_iter < 2`:
         1. Read the design report at `docs/specs/<slug>/design-review.md`. Extract the Fix list — each fix names a file path (e.g., `frontend/src/routes/_layout/fuel.tsx`).
         2. Build a Boundary glob from the union of files mentioned across fixes. If a fix is vague or unscoped, **pause loop** and report — design-reviewer was instructed to be specific.
         3. Append a synthetic task to `docs/specs/<slug>/tasks.md`:
            ```markdown
            ### Tdesign-<N> — Apply design-review fixes (iteration <N>)

            **Boundary**: <derived globs>
            **Depends**: <last-original-task-id>, <prior Tdesign tasks if any>
            **Accept**: `make check-frontend` green AND `/design-review <slug>` no longer flags the same items.
            **Status**: ⬜ pending

            **Context**: see `docs/specs/<slug>/design-review.md` (latest entry). Apply the listed Fixes — do not refactor beyond them.
            ```
         4. Increment `design_iter`. Re-enter step 6 (task execution loop). The implementer will run on `Tdesign-<N>` like any other task; reviewer ACCEPT requires `make check-frontend` green.
         5. After Tdesign-<N> flips to ✅, return to step 7.5.d to re-run design-reviewer.
      - **NEEDS-WORK** AND `design_iter == 2` → log `DESIGN-REVIEW CAPPED <verdict>`, continue to step 8 with the unresolved fixes surfaced in the final report. We do not spin a third pass.
   f. After design polish concludes, move `<slug>` to Done in `docs/progress.md` (unless paused).
8. **Final report** to user:
   - Feature slug
   - Tasks completed / blocked
   - Elapsed (iteration count)
   - Next recommended action

## Logging discipline

Every log line to `docs/progress.md`:
```
- <ISO-8601-UTC>  <slug>  <task-or-phase>  <transition>  <note>
```

Examples:
```
- 2026-04-24T10:42Z  dl-1-csv-ingestion  T03  IMPL→REVIEW  reviewer ACCEPT
- 2026-04-24T10:45Z  dl-1-csv-ingestion  T04  IMPL  implementer blocked-after-3-retries
- 2026-04-24T10:46Z  dl-1-csv-ingestion  T04  DEBUG  root-cause=design, paused for human
- 2026-04-27T14:10Z  fleet-overview-dashboard  ALL  DESIGN-REVIEW  NEEDS-WORK 6 fixes (iter 1)
- 2026-04-27T14:18Z  fleet-overview-dashboard  Tdesign-1  IMPL→REVIEW  reviewer ACCEPT
- 2026-04-27T14:25Z  fleet-overview-dashboard  ALL  DESIGN-REVIEW  POLISHED (iter 2)
- 2026-04-27T14:25Z  fleet-overview-dashboard  LOOP  DONE  3 tasks + 1 design pass
```

## Kill-switch protocol

When `.claude/KILLSWITCH` is found:

1. Do not start a new agent invocation.
2. Append `- <ts>  <slug>  LOOP  HALTED  kill-switch present` to log.
3. Report to user: current task state, which task was about to run, how to resume (`rm .claude/KILLSWITCH && /loop <slug>`).
4. Exit cleanly.

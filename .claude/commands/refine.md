---
description: Refine an existing spec with new context (answered questions, changed scope). Delegates to the spec-refiner subagent.
argument-hint: <slug> [new context or "see conversation"]
---

You are handling `/refine $ARGUMENTS`.

## Steps

1. Parse `$ARGUMENTS` into `<slug>` + optional context prose.
2. Verify `docs/specs/<slug>/spec.md` exists. If not, tell the user to run `/spec` first.
3. If no context prose was given, scan the current conversation for recently-discussed answers / decisions that apply to this spec.
4. Invoke the `spec-refiner` subagent with:
   - Slug
   - The context prose or conversation summary
5. When it returns, diff old vs. new spec and summarize the changes to the user:
   - Added / changed / removed REQs
   - Resolved open questions
   - Any new open questions introduced
6. Append a log line to `docs/progress.md`:
   - `- <ISO-8601 UTC>  <slug>  SPEC  refined  <n> REQs changed`
7. If this refinement invalidates existing `design.md` / `tasks.md`, tell the user and recommend `/plan <slug>` to regenerate.

## Guardrails

- Preserve `✅ done` tasks in `tasks.md` — never delete completed work history.
- Do NOT edit code.

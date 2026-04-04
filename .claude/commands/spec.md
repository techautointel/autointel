---
description: Create a new feature spec from prose or a features.md entry. Delegates to the spec-refiner subagent.
argument-hint: <feature-name-or-prose>
---

You are handling `/spec $ARGUMENTS`.

## Steps

1. If `$ARGUMENTS` is empty, ask the user what feature to spec. Suggest the top P0 un-specced item from `docs/features.md`.
2. Invoke the `spec-refiner` subagent via the Agent tool. Pass the full `$ARGUMENTS` string. The agent will produce `docs/specs/<slug>/spec.md`.
3. When it returns, read the created `spec.md`, summarize to the user:
   - Slug
   - REQ count
   - Open question count (list them — these block `/plan`)
4. Append a log line to `docs/progress.md`:
   - `- <ISO-8601 UTC>  <slug>  SPEC  created  <REQ count> REQs, <Q count> open questions`
5. Update the "In flight" table in `docs/progress.md` with a row for this slug at phase `spec`.
6. Tell the user the next command: `/plan <slug>` (once open questions are resolved, or use `/refine <slug>` to update the spec with answers).

## Guardrails

- Do NOT invoke planner/implementer in this command. Spec-only.
- Do NOT edit code.

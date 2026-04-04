---
description: Produce design.md + tasks.md from an approved spec. Delegates to the planner subagent.
argument-hint: <slug>
---

You are handling `/plan $ARGUMENTS`.

## Steps

1. Parse `$ARGUMENTS` to `<slug>`.
2. Read `docs/specs/<slug>/spec.md`:
   - If it doesn't exist, tell the user to run `/spec` first. Stop.
   - If it has any unresolved **Open questions**, refuse to plan. Print the questions and tell the user to answer them then run `/refine <slug>`. Stop.
3. Invoke the `planner` subagent with `<slug>`. It will produce `design.md` + `tasks.md`.
4. When it returns, summarize to the user:
   - Task count
   - Any risk flags from the planner
   - The first 3 tasks (id + title)
5. Append a log line to `docs/progress.md`:
   - `- <ISO-8601 UTC>  <slug>  PLAN  created  <n> tasks`
6. Update `<slug>` row in "In flight" table: phase → `plan done, impl pending`.
7. Tell the user the next command: `/implement <slug>` (implements one task at a time) or `/loop <slug>` (full autonomous run).

## Guardrails

- Do NOT invoke implementer.
- Do NOT edit code.

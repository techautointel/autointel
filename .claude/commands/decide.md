---
description: Capture architecture / infrastructure / convention decisions as numbered ADRs. Delegates to the architect subagent. Handles single decisions or brain-dump batches.
argument-hint: <prose describing one or more decisions>
---

You are handling `/decide $ARGUMENTS`.

## Steps

1. If `$ARGUMENTS` is empty, ask the user: "What decision(s) do you want to record? Examples: 'Postgres 16 as primary DB', 'Redis 7 for caching', 'drop Alembic for native SQL migrations'." Stop until they answer.
2. Check `.claude/KILLSWITCH`. If present, report "HALTED — kill-switch present" and stop.
3. Invoke the `architect` subagent via the Agent tool. Pass the full `$ARGUMENTS` prose verbatim.
4. When the agent returns, summarize to the user:
   - ADRs created (numbered list: `0003 — Use Postgres 16 as primary database`)
   - ADRs superseded, if any
   - CLAUDE.md sections updated, if any
   - Any open questions / flagged motivation gaps
5. Append a log line to `docs/progress.md`:
   - `- <ISO-8601 UTC>  architecture  DECIDE  <n> ADRs created: NNNN,NNNN,...`
6. Suggest next action:
   - If the new ADRs have downstream implementation implications (e.g. "use Redis" → backend needs a cache layer), propose `/spec <slug>` to turn it into a feature.
   - If the ADR flagged open questions, recommend resolving them before `/spec` or `/loop`.

## Guardrails

- Do NOT implement the decisions (no code edits, no dependency installs).
- Do NOT invoke any other subagent than `architect`.
- Preserve ADR numbering — never re-use or re-number existing ADRs.

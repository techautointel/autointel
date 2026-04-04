---
description: Print a concise progress report — in-flight features, blocked tasks, recent activity.
---

You are handling `/status`.

## Steps

1. Read `docs/progress.md`. Print the "Summary" section.
2. For each row in "In flight":
   - Read `docs/specs/<slug>/tasks.md`.
   - Count `⬜` / `🔄` / `✅` / `❌`.
   - Print: `<slug>  <phase>  tasks: <done>/<total>  blocked: <n>`
3. For each row in "Done": print slug + completion date.
4. Print the last 5 entries from the "Log" section.
5. Check `.claude/KILLSWITCH`. If present, print `⚠️  KILLSWITCH ACTIVE — autonomous loop will halt on next iteration`.
6. Suggest next action based on state:
   - If features in flight with pending tasks → `/loop <slug>` or `/implement <slug>`
   - If features with ❌ blocked → `/refine <slug>` or inspect `docs/specs/<slug>/notes.md`
   - If no features in flight → `/spec <feature>` (top P0 suggestion from `docs/features.md`)

## Output

Concise. No blockquotes, no frontmatter. Plain markdown tables OK.

---
description: Produce a UI design brief (`ui-design.md`) for a feature before code is written. Pins layout, components, tokens, charts, and a11y to design-rubric patterns. Output is read by the implementer.
argument-hint: <slug>
---

You are handling `/design-ui $ARGUMENTS`.

## Steps

1. Parse `$ARGUMENTS` to `<slug>`. If missing, ask the user which feature.

2. **Pre-flight**:
   - Verify `docs/specs/<slug>/spec.md` exists. If not, tell the user to run `/spec` first and stop.
   - Check whether `docs/specs/<slug>/spec.md` has unresolved open questions. If yes, recommend `/refine <slug>` first (the brief will be vague if the spec is). Proceed if the user confirms.
   - `docs/specs/<slug>/design.md` is recommended but not required — note its absence in the summary.
   - Check for an existing `docs/specs/<slug>/ui-design.md`. If present, pass `refine` flag to the agent so it merges rather than overwrites.

3. **Invoke the `ui-designer` subagent** with `<slug>` (and `refine` if applicable).

4. **When the agent returns**, summarize to the user:
   - Path to the produced `ui-design.md`.
   - One-line pattern summary (e.g., "KPI gradient row + full-width hero chart + 2×2 secondary grid").
   - Open-question count and the questions themselves (these block `/implement` until resolved).

5. **Offer next step** depending on outcome:
   - **Open questions present** → recommend resolving with `/refine <slug>` (updates spec) then re-running `/design-ui <slug>` (refine mode).
   - **No open questions, design.md missing** → recommend `/plan <slug>` to produce file plan + tasks.
   - **No open questions, design.md present** → recommend `/implement <slug> <task-id>` (implementer will load `ui-design.md` automatically).

6. **Append to `docs/progress.md`**:
   - `- <ISO-8601 UTC>  <slug>  DESIGN-UI  <created|refined>  <pattern summary>; <N> open questions`

## Notes

- **Opt-in stage**. `/loop` does not invoke this automatically (per ADR-0022's iteration-trigger philosophy — keep it manual until 3–4 features prove it out, then revisit). Run manually for route-level UI features (new dashboards, forms). Skip for trivial UI tweaks or backend-only features.
- **Output is markdown, not code**. The implementer translates the brief into Chakra v3 + Recharts. The brief's job is to remove subjective decisions from the implementer's path.
- **Reads the rubric**. The agent applies `docs/design-rubric.md` §10 (anti-patterns) + §11 (proven patterns) by default. Tuning the rubric tunes future briefs without code changes.
- **Promotion to `/loop`**: after a few features go through this stage, if it consistently saves design-review iterations, capture that as an ADR and wire it into `/loop` step between 5.5 (post-plan, pre-task-execution).

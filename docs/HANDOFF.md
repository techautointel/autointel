# Chain handoff — 6-spec dashboard build

Snapshot: **2026-04-28T10:50Z**. Orchestrator paused mid-chain by user; this doc captures resume state and proposed token-cost reductions for the next session.

## Chain status (2.5 / 6 specs done)

| # | Spec | Status | Tasks | Notes |
|---|---|---|---|---|
| 1 | `fleet-overview-emissions-widgets` | ✅ DONE | 8 + Tdesign-1 | design-review CAPPED iter 2; 1 outstanding human-follow-up: PowertrainChart `<Legend>` AA-contrast fix |
| 2 | `dashboard-fuel-emissions` | ✅ DONE | 12 + Tcleanup-1 + Tdesign-1 | design-review CAPPED iter 2; 5 human-follow-up cosmetic items |
| 3 | `dashboard-brand-model` | ✅ DONE | 15 + Tcleanup-1 + Tdesign-1 | design-review CAPPED iter 2; 6/7 fixes resolved + pagination wired post-cap; 7 human-follow-up cosmetic items |
| 4 | `dashboard-regional` | 🔄 IN-FLIGHT | 7/17 done | T01–T07 ✅ (backend complete except T16 e2e); T08–T17 pending. URL re-prefixed to `/stats/regional/*` to avoid collision with brand-model T06 |
| 5 | `dashboard-age-mileage` | ⬜ NOT STARTED | 0/17 | Plan-ready |
| 6 | `dashboard-import-origins` | ⬜ NOT STARTED | 0/17 | Plan-ready |

**Remaining:** ~44 tasks across 3 specs.

## Working tree state

- ~150 dirty files across all specs (per the standing no-auto-commit rule).
- `make check-backend` GREEN (1085 tests pass).
- `make check-frontend` GREEN at last full run (527 tests).
- Dev DB: 2,333,665 rows at snapshot `2026-01-01` — **DO NOT TRUNCATE** (project memory `feedback_qa_engineer_dev_db.md`).

## Outstanding cosmetic / non-blocking items (all human-follow-up)

### `fleet-overview-emissions-widgets`
- 1 AA-contrast fix on PowertrainChart `<Legend>` text (capped iter 2). Concrete fix in that spec's `design-review.md` — wrap legend text in `var(--chakra-colors-ui-text-secondary)`.

### `dashboard-fuel-emissions`
- 5 items in iter 2 design-review.md:
  - FuelDetail/EuroByFuel X-axis still overlap at lg-2 width
  - EuroByFuel `Unknown=gray.100` too pale → bump to `gray.300`
  - EmissionStandard Other/Unknown ~10px overlap
  - "Welcome, admin@example.com" subhead duplicates topbar
  - EuroByFuel `--` fuel-code sentinel still rendered
- Spec drift: CO₂ histogram bin count (spec says 23, backend authoritative is 22) — needs `/refine`.

### `dashboard-brand-model`
- 7 items in iter 2 design-review.md (mostly cosmetic):
  - layout-asymmetry on row 2/3
  - data-cleanup (`Nuasmeninta Nuasmeninta` model-label dedup, `- L` / `- Č` / `- J` / `- K` / `- B` apskritis-code sentinels)
  - single-category-bar-size on filtered views
  - backend-latency: `/stats/top-models` 2.0s, `/stats/top-brands` 1.9s (above the 500ms p95 single-filter target — needs index/EXPLAIN measurement)
  - "Welcome, admin@example.com" carry-over

### `dashboard-regional`
- T01 originally blocked on URL collision with brand-model `/stats/by-region`; resolved by re-prefixing the entire regional spec to `/stats/regional/*` and renaming schemas (`StatsByRegion` → `StatsRegionalByRegion`, etc.). spec.md, design.md, tasks.md, notes.md all reflect this.

## Resume instructions

1. **Re-read** `docs/progress.md` (chronological log) and `docs/specs/dashboard-regional/{tasks.md,notes.md}`.
2. **Next ⬜ task**: T08 (frontend Leaflet GeoJSON vendor + size verification). Depends on T03 ✅.
3. **Next 4 tasks (T08, T09, T10, T11)** are all frontend/independent of remaining backend work — could run in parallel via separate orchestration threads if desired.
4. **T16 backend e2e** depends on T01–T07 ✅ (all done).
5. **T17 qa-engineer browser-probe** runs MANUALLY against live dev stack — defer Pass 2 to integration test (T15) per project memory.
6. After dashboard-regional's design-review iter 2 cap, move to dashboard-age-mileage then dashboard-import-origins.

## Token-cost reduction proposal (next session)

The current protocol uses ~150k–250k tokens per task (implementer + reviewer agent invocations). For ~44 tasks remaining that's a lot. Proposed lean-mode adjustments — pick which to apply:

### Tier 1 — high-leverage, low-risk
1. **Skip reviewer for trivial single-file edits** (constant additions, sidebar-entry renames, dependency installs). Implementer's gate-green report is sufficient when:
   - Boundary is 1–2 files
   - No hot-spot file (`routes.py`, `schemas.py`, `services.py`, `lib/dashboard.ts`)
   - Test coverage is ≥1 new test asserting the contract
2. **Authorize one commit per ✅ task** (re-enable the standing CLAUDE.md protocol). Sinks dirty state out of context window after each task. The user retains the no-force-push rule via `.claude/settings.local.json`.
3. **Drop QA browser-probe (T14/T17)** entirely — defer Pass 1 + Pass 2 to integration tests already shipped in each spec's `-flow.test.tsx`. Saves ~500k tokens per spec from qa-engineer + Playwright spawns + screenshots.

### Tier 2 — moderate savings
4. **Cap design-review at iter 1 (not iter 2)** for non-hero routes. The cosmetic-fix-then-re-review cycle costs 2 design-reviewer + 1 implementer invocation per spec.
5. **Skip Tdesign-1 entirely** if iter 1 returns POLISHED or NEEDS-WORK with only cosmetic fixes (move them straight to human-follow-up).

### Tier 3 — aggressive
6. **Skip the per-task reviewer agent** entirely. Implementer is the only verifier; the gate (`make check-*`) is the contract. Reviewer's value is independent correctness/security — relying on tests + gate covers ~80% of that for these spec-driven dashboards.
7. **Batch related tasks** in single implementer invocation (e.g. T08+T09+T10 as "build the frontend regional surface" rather than 3 separate task-loops). Trades fine-grained boundaries for fewer agent spawns.

### Recommendation
Apply **Tier 1** before resuming. Estimated savings: ~40-50% per task. Tier 2 + Tier 3 are escalations if Tier 1 isn't enough.

## How to resume

```bash
# Verify gate state
make check-backend     # should be green at 1085 tests
make check-frontend    # should be green at 527 tests

# Optional: catch up the working tree by committing the 4 done specs
# (apply Tier-1 #2 retroactively if desired before continuing)
git add -A             # ~150 files
# ... split into per-spec commits per the slug convention

# Resume the chain
# Open docs/specs/dashboard-regional/tasks.md, find next ⬜ task (T08)
# Invoke implementer with the lean-mode protocol agreed above
```

## Lessons learned during this run

- **URL collisions** between sibling specs are a real risk. Plan with `git grep '@router\.get'` BEFORE writing tasks.md. Two more potential collisions remain (`/stats/by-region` resolved by re-prefixing; brand-model + regional both touched the same test file once).
- **Implementer agents hit ~38–40 min stream-idle timeouts** on tasks touching ≥10 files. For Tdesign tasks that span the whole UI surface, **break the boundary into chunks** (e.g. "fix charts only" + "fix route layout only") rather than asking one agent to do everything.
- **jsdom doesn't compute SVG layout**, so Recharts axis tests need to query `.recharts-cartesian-axis-tick-value` (any axis) not `.recharts-yAxis ...`. Confirmed empirically during dashboard-brand-model Tdesign-1.
- **TanStack Router's `stringifySearch` is router-level only** — no per-route override. `main.tsx` must wire `qss.encode` for repeated-key URL params (`?brand=BMW&brand=AUDI`). Captured in `dashboard-brand-model` notes § Tcleanup-1.
- **Design-reviewer's "POLISHED" verdict is rare** at iter 1 against production data — there's always something. Cap at iter 2 + accept human-follow-up is the right protocol; a 3rd iter is diminishing returns.
- **Skill collision on the name `loop`** — `Skill({skill:"loop"})` routes to the generic recurring-task skill, not the project's `/loop`. Orchestrate manually via Agent tool (memory `feedback_loop_skill_collision.md`).

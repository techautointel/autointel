# Chain handoff — 6-spec dashboard build

Snapshot: **2026-04-28T14:50Z**. User-initiated session restart for token-cost reasons. Resume state captured below.

## Chain status (4 / 6 specs DONE)

| # | Spec | Status | Tasks | Notes |
|---|---|---|---|---|
| 1 | `fleet-overview-emissions-widgets` | ✅ DONE | 8 + Tdesign-1 | design-review CAPPED iter 2; 1 outstanding human-follow-up: PowertrainChart `<Legend>` AA-contrast |
| 2 | `dashboard-fuel-emissions` | ✅ DONE | 12 + Tcleanup-1 + Tdesign-1 | design-review CAPPED iter 2; 5 cosmetic items |
| 3 | `dashboard-brand-model` | ✅ DONE | 15 + Tcleanup-1 + Tdesign-1 | design-review CAPPED iter 2; 7 cosmetic items |
| 4 | `dashboard-regional` | ✅ DONE | 17/17 | URL re-prefixed to `/stats/regional/*` to avoid collision with brand-model T06; license corrected to ODbL after upstream 404. End-of-spec gate green. No design-review run yet. |
| 5 | `dashboard-age-mileage` | 🔄 IN-FLIGHT | **4/17 done (T01–T04)** | T05 `/stats/by-mileage` is the next ⬜. Backend track. |
| 6 | `dashboard-import-origins` | ⬜ NOT STARTED | 0/17 | Plan-ready. |

## Resume point — `dashboard-age-mileage` T05

Read `docs/specs/dashboard-age-mileage/tasks.md` T05 entry. T01–T04 ✅:
- T01 — bucket constants (`AGE_BUCKETS_ORDER`, `MILEAGE_BUCKETS_ORDER`, `HIGH_MILEAGE_THRESHOLD_KM`)
- T02 — 7 envelope schemas + `BucketCountItem`
- T03 — 28-row fixture CSV
- T04 — `/stats/by-production-year` + `/stats/by-first-lt-reg-year` + 7 tests

Remaining: T05 `/stats/by-mileage`, T06 age-mileage matrix, T07 by-body-type, T08 avg-mileage-by-age, T09 high-mileage-segments, T10 empty-DB matrix, T11–T15 frontend, T16 integration flow, T17 qa-engineer (skip per Tier 1 #3).

## Active protocol — lean-mode (memory `feedback_lean_mode_protocol.md`)

**Tier 1 (default):**
1. **Skip reviewer agent** for ≤2-file non-hot-spot tasks. Implementer's report + scoped gate is sufficient.
2. **Auto-commit ON** per task with format `<slug>: T<N> <summary>` + co-author trailer.
3. **Drop browser-probe** (qa-engineer) — defer to integration tests in `-flow.test.tsx`.
4. **Per-task gate = scoped tests only** — `cd backend && uv run pytest <new files>` or `cd frontend && npx vitest run <new files>` + `ruff check` / `mypy` on touched files. **Full `make check-*` with coverage runs once at end-of-spec.**

User-confirmed 2026-04-28: coverage HTML generation removed from gate, so coverage runs are cheaper but per-task scoped tests still preferred.

## Working tree state

- Clean (auto-commit per task).
- Latest commit: `d0cfe47 dashboard-age-mileage: T04 ...`
- Backend tests at last gate: 1106 pass.
- Frontend tests at last gate: 621 pass; 84% statement coverage.

## Outstanding cosmetic / non-blocking items (deferred to human follow-up)

### `fleet-overview-emissions-widgets`
- 1 AA-contrast fix on PowertrainChart `<Legend>` text (capped iter 2).

### `dashboard-fuel-emissions`
- FuelDetail/EuroByFuel X-axis still overlap at lg-2 width
- EuroByFuel `Unknown=gray.100` too pale → bump to `gray.300`
- EmissionStandard Other/Unknown ~10px overlap
- "Welcome, admin@example.com" subhead duplicates topbar
- EuroByFuel `--` fuel-code sentinel still rendered
- Spec drift: CO₂ histogram bin count (spec says 23, backend authoritative is 22)

### `dashboard-brand-model`
- Layout asymmetry on rows 2/3
- Data-cleanup: `Nuasmeninta Nuasmeninta` model dedup, apskritis `- L` / `- Č` / `- J` / `- K` / `- B` sentinels
- Single-category bar size on filtered views
- Backend latency: `/stats/top-models` 2.0s, `/stats/top-brands` 1.9s (>500ms p95 target — needs index/EXPLAIN)
- "Welcome, admin@example.com" carry-over

### `dashboard-regional`
- Design-review iter 1 has NOT been run yet. After spec is done end-to-end, optionally run `design-reviewer` (cap iter 2 per Tier 2 #4 lean-mode escalation).

## Resume instructions for next session

1. Read this file (`docs/HANDOFF.md`) + `docs/progress.md` last 50 lines + memory `MEMORY.md`.
2. Verify gate state: `git log --oneline -5` should show recent `dashboard-age-mileage: T<N>` commits. `cd backend && uv run pytest tests/vehicles/test_age_mileage_stats.py -q` should pass (10 tests as of T04).
3. Find next ⬜ pending task in `docs/specs/dashboard-age-mileage/tasks.md`. As of restart: **T05**.
4. Apply lean-mode Tier 1 protocol per implementer prompt. Auto-commit each task.
5. After dashboard-age-mileage is 17/17 ✅: run end-of-spec full gate (`make check-backend` + `make check-frontend`). Optional design-review.
6. Move to `dashboard-import-origins`. Same lean-mode protocol.
7. After all 6 specs: final summary commit + report.

## Lessons learned this run

- **URL collisions** between sibling specs are real. Plan with `git grep '@router\.get'` before tasks.md.
- **Implementer agents hit ~38–40 min stream-idle timeouts** on >10-file tasks. Break Tdesign tasks into chunks.
- **jsdom doesn't compute SVG layout**, so Recharts axis tests need `.recharts-cartesian-axis-tick-value` (any axis); jsdom strips inter-word whitespace from multi-tspan text — normalise via `replace(/\s+/g, "")`.
- **TanStack Router `stringifySearch`** is router-level only. `main.tsx` must wire `qss.encode` for repeated-key URL params.
- **Skill collision** on the name `loop` — orchestrate manually via Agent tool.
- **Coverage runs** dominate per-task gate time. Lean-mode Tier 1 #4 moves them to end-of-spec only.
- **Vendor sources can 404**. Always allow a fallback per REQ — captured in dashboard-regional T08 (AlgimantasZilinskas → seporaitis/lt-geojson swap, license caption follow-up).

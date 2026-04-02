# Progress

> Single source of truth for loop state. Updated by `/loop`, `/implement`, `/review`, `/spec`, `/plan`.

## Summary

- **Features in flight**: 1 (chakra-token-sweep — spec phase)
- **Features done**: 17 (16 prior + vehicle-age-fallback)
- **Last activity**: 2026-04-27 11:15 — `vehicle-age-fallback` FEATURE DONE 6/6 ✅; vehicle age now derived from a 3-tier fallback (`GAMYBOS_METAI` → `PIRM_REG_DATA` → `PIRM_REG_DATA_LT`) with companion `vehicle_age_years_source` column; Alembic migration `4f0a9c75db47` applied + backfilled 2.33M rows in 3m 11s; **dashboard age-chart "unknown" dropped from 2,208,853 (94.7%) → 9,189 (0.4%)**; 740 backend tests passing.

**Overnight summary**: two major specs shipped between 22:30 (2026-04-26) and 02:30 (2026-04-27): fleet-overview-dashboard delivered the M3 contractual milestone (Fleet Overview dashboard with 5 Recharts visualizations, browser-probe PASS); data-ingestion-tp-perf rewrote the CSV ingest pipeline using psycopg async COPY + collision-count via GROUP BY on staging + drop-and-recreate indexes pattern — confirmed by REQ-EQ to be byte-identical to the legacy loader. 22 commits total this session.

## In flight

| Feature | Phase | Task | Last update | Status |
|---|---|---|---|---|
| chakra-token-sweep | spec | — | 2026-04-27 | 3 open Qs (token-mapping strategy) — blocks `/plan` until resolved via `/refine` |

## Done

| Feature | Tasks | Completed |
|---|---|---|
| backend-modular-layout | 11/11 | 2026-04-24 |
| terraform-scaffold | 8/8 | 2026-04-24 (structural; awaits human `terraform fmt/validate`) |
| redis-setup | 8/8 | 2026-04-25 |
| observability-wiring | 8/8 | 2026-04-25 |
| secrets-wiring | 7/7 | 2026-04-25 |
| sqlalchemy-setup | 9/9 | 2026-04-25 |
| frontend-test-foundation | 6/6 | 2026-04-25 |
| celery-setup | 7/7 | 2026-04-25 |
| code-quality-gate | 8/8 | 2026-04-25 |
| auth-foundation | 14/14 | 2026-04-25 |
| auth-1-frontend-login | 12/12 | 2026-04-25 |
| settings-foundation | 10/10 | 2026-04-25 |
| table-foundation | 7/7 | 2026-04-25 |
| data-ingestion-tp | 13/13 | 2026-04-26 |
| fleet-overview-dashboard | 9/9 | 2026-04-27 |
| data-ingestion-tp-perf | 13/13 | 2026-04-27 |
| vehicle-age-fallback | 6/6 | 2026-04-27 |

## Log (append-only, newest first, last 50)

<!-- Format: `- YYYY-MM-DDTHH:MMZ  <slug>  <task|phase>  <transition>  <note>` -->

- 2026-04-27T07:55Z  chakra-token-sweep  SPEC  created  4 REQs, 3 open questions (primary: token-mapping strategy A/B/C — blocks /plan)
- 2026-04-27T07:51Z  architecture  DECIDE  2 ADRs created: 0021 (Chakra UI v3 + theme tokens as frontend UI standard), 0022 (design-reviewer agent as /loop iteration trigger, refines ADR-0002); CLAUDE.md Stack + Agents + loop-safety>Gates updated
- 2026-04-26T16:00Z  data-ingestion-tp  PLAN  created  13 tasks (T07/T08 HUMAN-GATED migration ship+apply; T12 manual benchmark; soft_identity_hash + 9-field SHA-256 composition is load-bearing for cross-snapshot tracking)
- 2026-04-26T15:30Z  data-ingestion-tp  SPEC  refined  open Qs resolved + 2 new REQs (snapshot-default semantics, soft_identity_hash + companions); 4 worked-example SQL queries in Background
- 2026-04-26T15:00Z  data-ingestion-tp  SPEC  created  10 REQs, 2 minor open Qs (lookup descriptions, row_hash algo) — both since resolved
- 2026-04-26T14:30Z  roadmap.md  CREATED  product-management bridge between scope.md / findings.md / features.md and the /spec backlog (12 open business decisions, 19-spec sequence map)
- 2026-04-26T14:00Z  data-analysis  CREATED  backend/scripts/analyze_csv.py + docs/data-analysis/tp-parko-report.md (full 2.4M-row scan + Jan↔Mar metadata-file md5 confirmed identical)

- 2026-04-25T18:55Z  table-foundation  FEATURE  DONE  7/7 tasks ✅; T07 final-gate PASS (make check-backend + check-frontend both green); 56 new tests (19 backend + 37 frontend across 5 files); Page[T] + TableQuery + paginate_query at app/core/pagination.py (cross-cutting per ADR-0003); <DataTable> primitive with TanStack Table v8 + Chakra v3 namespace + server-driven sort/filter/search/paginate + URL-state sync; browser-probe deferred to first-consumer spec
- 2026-04-25T18:50Z  table-foundation  T07  REVIEW  PASS  final-gate review; 4 test files green; 3 frozen literals byte-exact; @tanstack/react-table^8.21.3 pinned; pagination.py at app/core/ (NOT app/modules/)
- 2026-04-25T18:42Z  table-foundation  T06  IMPL→REVIEW  ACCEPT  flow integration test (270 LOC, 2 tests, 4-axis URL coverage; mockImplementation fix for Response stream-reuse bug)
- 2026-04-25T18:33Z  table-foundation  T05  IMPL→REVIEW  ACCEPT  <DataTable> primitive (373 LOC, 13 tests, 95.37% coverage; retry: 0 override on top of T03 retry-predicate; useRef-guarded debounce useEffects)
- 2026-04-25T18:13Z  table-foundation  T03  IMPL→REVIEW  ACCEPT  lib/table.ts (205 LOC, 18 tests, 96.72% coverage; hand-built URL string to keep filter[<col>] brackets literal — URLSearchParams would have percent-encoded them)
- 2026-04-25T18:00Z  table-foundation  T04  IMPL→REVIEW  ACCEPT  useDebouncedValue + orchestrator baseline tsc fix (global → globalThis, process.env → import.meta.env, vite-env.d.ts)
- 2026-04-25T17:55Z  table-foundation  T01  IMPL→REVIEW  ACCEPT  Page[T] + TableQuery + paginate_query (19 tests, 100% coverage)
- 2026-04-25T17:55Z  table-foundation  T02  HUMAN-GATED  human ran npm install; @tanstack/react-table@^8.21.3 pinned
- 2026-04-25T17:50Z  table-foundation  PLAN  created  7 tasks (T02 HUMAN-GATED dep add; T07 opts out of browser-probe leg per planner judgement — no real consumer route)
- 2026-04-25T17:40Z  table-foundation  SPEC  refined  10 open Qs resolved; REQ-4 deprecated (no canonical example endpoint — type-only contract); Chakra v3 Table.* namespace pinned (3.35.0 installed, 3.14.2+ in manifest)
- 2026-04-25T17:30Z  table-foundation  SPEC  created  13 REQs (4 backend + 9 frontend), 10 open questions blocking /plan
- 2026-04-25T17:15Z  settings-foundation  FEATURE  DONE  10/10 tasks ✅; qa-engineer browser-probe PASS on all three T10 Accept clauses (heading + placeholder, sidebar active state, single GET /api/v1/settings/me 200); 272 backend tests, 52 frontend tests; both make-check gates green
- 2026-04-25T17:05Z  settings-foundation  T10  REVIEW  ACCEPT (test track only — qa-engineer browser-probe is the remaining downstream gate); 9 backend tests + 3 frontend tests; both gates green
- 2026-04-25T16:53Z  settings-foundation  T10  IMPL  backend test_integration.py + frontend -settings-flow.test.tsx; knip drift cleared by import-only of SettingsRead/SettingsUpdate; T10 status held at ⬜ pending awaiting browser-probe
- 2026-04-25T16:00Z  settings-foundation  T09  REVIEW  ACCEPT (Sidebar + 3 tests; minimal diff)
- 2026-04-25T15:50Z  settings-foundation  T09  IMPL  Sidebar entry + active-state styling; FiSettings import added; jsdom display:none workaround via { hidden: true } role-opts
- 2026-04-25T15:00Z  settings-foundation  T08  REVIEW  ACCEPT (Settings route page; 2 tests; placeholder string byte-exact)
- 2026-04-25T14:45Z  settings-foundation  T08  IMPL  Settings route page with named SettingsPage export
- 2026-04-25T14:00Z  settings-foundation  T07  IMPL  frontend lib/settings.ts with 11 tests
- 2026-04-25T14:00Z  settings-foundation  T06  HUMAN-GATED  alembic upgrade head applied to local dev (d019760c8512 → 7b7f2ebe1c9a, add_user_settings_table)
- 2026-04-24T13:05Z  backend-modular-layout  PLAN  created  11 tasks (5 risk flags noted in notes.md)
- 2026-04-24T18:00Z  backend-modular-layout  FEATURE  DONE  11/11 tasks ✅; final gate 38 passed + 1 xpass, 0 ruff findings; UP035 in core/config.py fixed; 14 REQ-by-REQ integration assertions in place
- 2026-04-24T17:48Z  backend-modular-layout  T10  IMPL  REQ-8 survey appended to notes.md (5 files surveyed, all keep-as-scaffold)
- 2026-04-24T17:35Z  backend-modular-layout  T09  IMPL  vehicles.py deleted + mount removed; 22 passed, 0 new regressions; T01 integ-test stays green
- 2026-04-24T17:20Z  backend-modular-layout  T08  IMPL  wired 4 routers into api/main.py (rate-limited mid-run but code landed); added module heartbeat probes to ingestion/recommendations/auth; T01 integ-test now green (20 passed)
- 2026-04-24T14:15Z  backend-modular-layout  T07  IMPL→REVIEW  reviewer ACCEPT (auth module scaffold green)
- 2026-04-24T14:03Z  backend-modular-layout  T06  IMPL→REVIEW  reviewer ACCEPT (recommendations module green)
- 2026-04-24T13:52Z  backend-modular-layout  T05  IMPL→REVIEW  reviewer ACCEPT (analytics module green, vehicles stubs relocated)
- 2026-04-24T13:42Z  backend-modular-layout  T04  IMPL→REVIEW  reviewer ACCEPT (ingestion module green)
- 2026-04-24T13:32Z  backend-modular-layout  T03  IMPL→REVIEW  reviewer ACCEPT (core/ stubs all green)
- 2026-04-24T13:22Z  backend-modular-layout  T02  IMPL→REVIEW  reviewer ACCEPT (core/db.py is docstring-only, zero consumers broken)
- 2026-04-24T13:12Z  backend-modular-layout  tasks.md  PATCH  fixed `backend/tests/` → `tests/` path typo (10 occurrences, sed in-place)
- 2026-04-24T13:12Z  backend-modular-layout  T01  IMPL→REVIEW  reviewer ACCEPT (TDD-red confirmed)
- 2026-04-24T13:05Z  backend-modular-layout  T01  IMPL  implementer launched
- 2026-04-24T12:55Z  8 foundation specs SPEC refined — all open Qs resolved; all 10 specs ready for /plan
- 2026-04-24T12:40Z  architecture  DECIDE  2 ADRs created: 0017 (auth bounded context, extends ADR-0003), 0018 (Postgres-backed sessions via fastapi-users DatabaseStrategy, partial override of ADR-0007 and ADR-0009); CLAUDE.md Stack Cache/Auth/Backend-layout bullets updated; References in ADR-0007 and ADR-0009 cross-link to ADR-0018
- 2026-04-24T12:15Z  secrets-wiring  SPEC  created  8 REQs, 4 open Qs
- 2026-04-24T12:15Z  terraform-scaffold  SPEC  created  10 REQs, 5 open Qs
- 2026-04-24T12:15Z  observability-wiring  SPEC  created  7 REQs, 6 open Qs
- 2026-04-24T12:15Z  auth-foundation  SPEC  created  15 REQs, 7 open Qs
- 2026-04-24T12:15Z  celery-setup  SPEC  created  9 REQs, 4 open Qs
- 2026-04-24T12:15Z  redis-setup  SPEC  created  7 REQs, 7 open Qs
- 2026-04-24T12:15Z  sqlalchemy-setup  SPEC  created  7 REQs, 4 open Qs (backend already on SQLA 2.x — migration likely vacuous)
- 2026-04-24T12:15Z  backend-modular-layout  SPEC  created  9 REQs, 5 open Qs (auth context not in ADR-0003)
- 2026-04-24T12:15Z  frontend-test-foundation  SPEC  refined  all 7 open Qs resolved → ready for /plan
- 2026-04-24T12:15Z  code-quality-gate  SPEC  refined  last open Q (openapi-ts path) resolved → ready for /plan
- 2026-04-24T11:48Z  architecture  DECIDE  3 ADRs created: 0014 (fastapi-users + bcrypt), 0015 (Terraform), 0016 (GCP Secret Manager); CLAUDE.md Stack updated; features.md updated with AUTH-1..AUTH-4 section and day-0 auth header
- 2026-04-24T11:35Z  architecture  DECIDE  7 ADRs created: 0007 (Session cookies day-one), 0008 (Celery+Redis), 0009 (Redis 7), 0010 (Cloud Run + GCE VM split), 0011 (Sentry+Logfire), 0012 (TanStack Router), 0013 (Postgres-only, no MongoDB); CLAUDE.md Stack section updated with 6 new bullets
- 2026-04-24T11:17Z  frontend-test-foundation  SPEC  created  9 REQs, 7 open questions
- 2026-04-24T11:14Z  code-quality-gate  SPEC  refined  11 REQs (6 removed to sibling frontend-test-foundation); 6 questions resolved, 1 remaining (openapi-ts path)
- 2026-04-24T11:08Z  code-quality-gate  SPEC  created  17 REQs, 7 open questions (1 blocks /plan)
- 2026-04-24T11:04Z  architecture  DECIDE  1 ADR created: 0006 (Code-quality toolchain + gate split by side); CLAUDE.md Stack, Conventions>Code, and loop-safety>Gates updated
- 2026-04-24T10:37Z  architecture  DECIDE  1 ADR created: 0005 (Use SQLAlchemy over SQLModel); CLAUDE.md Stack section updated
- 2026-04-24T09:02Z  architecture  DECIDE  2 ADRs created: 0003 (Modular-monolith backend layout), 0004 (Defer full CQRS); CLAUDE.md Stack section updated
- 2026-04-24T08:45Z  architecture  DECIDE  1 ADR created: 0002 (Defer Playwright E2E and scope to qa-engineer visual review); CLAUDE.md loop-safety section updated
- 2026-04-24T08:23Z  architecture  DECIDE  1 ADR created: 0001 (Use Postgres 16 as primary database)

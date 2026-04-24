# Girena Duomenys — Agentic Loop Project

Lithuanian transport-sector open-data analytics platform. Spec-driven, agent-implemented.

## Stack

- **Backend**: FastAPI + SQLAlchemy 2.x + Alembic (Postgres 16), run via `uv` — see ADR-0005
- **Backend layout**: modular-monolith — `backend/app/modules/<context>/{routes,models,schemas,services}.py` per bounded context (`ingestion`, `analytics`, `recommendations`, `auth`); `backend/app/core/` for cross-cutting only (config, db, deps, exceptions, logging). See ADR-0003, ADR-0017.
- **Frontend**: React 18 + Vite + TypeScript, `openapi-ts`-generated client
- **Frontend UI**: Chakra UI v3 + Emotion (see ADR-0021). Custom theme at `frontend/src/theme.tsx` defines tokens (`ui.primary`, `ui.surface`, `ui.border`, `ui.text.{primary,secondary,muted}`, `ui.{success,warning,error}`, `radii.card`, `shadows.card`). **All new UI must use Chakra components and theme tokens — no raw HTML elements when a Chakra equivalent exists, no hardcoded hex colors, no inline pixel values that bypass the theme.** Charts use Recharts wrapped in `Card.Root`; chart colors must come from the theme via `system.token.var("colors.ui.primary")`, not hex literals. **Project is desktop-only — do not write mobile-responsive layouts (sidebar drawers, mobile burgers, ≤480px tweaks).** Hard implementer rules learned from prior iterations: (a) `ui.text.muted` is decorative-only, never use it for body text — fails AA contrast; on colored gradient backgrounds promote labels to `ui.text.primary`; (b) numeric UI values use `Intl.NumberFormat("en-US")` + `style={{ fontVariantNumeric: "tabular-nums" }}` always; (c) `opacity={N}` on a `<Box>` wrapping a react-icon doesn't apply reliably — use inline `style={{ opacity: N }}`; (d) `cursor="default"` on chart cards (charts are non-clickable). For full visual + UX guidance the design-reviewer applies, see `docs/design-rubric.md` §10 (anti-patterns) + §11 (proven patterns). Dashboard filter UIs use the canonical `FilterModal` pattern (modal popup + `<ActiveFilterChips>` + URL-encoded `FilterSpec`) at `frontend/src/components/FleetDatabase/FilterModal.tsx` — no inline always-visible filter panels (see ADR-0026). Main chart areas use one graph per row at full container width — no 2-up/3-up `SimpleGrid` stacking; KPI tile rows and chip rows are exempt (see ADR-0027).
- **Code quality**: ruff (check + format) · mypy · vulture · deptry · pytest+cov (backend); eslint · prettier · tsc · knip · vitest+cov (frontend). Aggregated behind `make check-backend` / `make check-frontend` / `make check`. See ADR-0006.
- **Infra**: Docker Compose for local dev (see `docker-compose.yml`, `Makefile`)
- **Data**: ~2.4M vehicle records in `src/data/Atviri_TP_parko_duomenys.csv`
- **Cache**: Redis 7 for query-result caching + Celery broker/result (colocated with Celery worker; see ADR-0009, ADR-0018)
- **Background jobs**: Celery with Redis broker (see ADR-0008)
- **Auth**: server-side session cookies, Postgres-backed via fastapi-users DatabaseStrategy (see ADR-0007, ADR-0018); `fastapi-users` + Argon2id via pwdlib (see ADR-0014, ADR-0019)
- **Frontend routing**: TanStack Router (type-safe, file-based via routeTree.gen.ts; see ADR-0012)
- **Observability**: Sentry (errors) + Logfire (tracing/structured logs) (see ADR-0011)
- **Deployment**: Cloud Run (API) + GCE VM (Celery + Redis) + Cloud SQL Postgres, europe-west4 (see ADR-0010)
- **Infrastructure-as-Code**: Terraform (GCS remote state, per-service modules; see ADR-0015)
- **Secrets**: GCP Secret Manager for runtime; `.env` for local dev only (see ADR-0016)
- **AI**: Pydantic AI agent + Vertex AI Gemini Pro via google-cloud-aiplatform; ADC auth locally; NDJSON streaming for chat (see ADR-0024)
- **AI parts-demand pattern**: LLM-as-knowledge-base + deterministic projection — Gemini supplies cached `(marke, model, 5-yr-band) → service-schedule` knowledge via structured function calling, demand counts are computed deterministically in SQL against a Celery-refreshed `parts_demand_estimate` materialization (3/6/12-month windows pre-columned), confidence bands from multi-temperature ensembling. **The LLM is never on the dashboard render path and never produces numbers.** See ADR-0029.

## Authoritative docs

Read these before writing any spec or code.

- `docs/scope.md` — contract scope (**frozen — do not edit**)
- `docs/features.md` — feature backlog, source for `/spec`
- `docs/findings.md` — data schema & facts (**frozen — do not edit**)
- `docs/specs/<slug>/` — per-feature `spec.md` + `design.md` + `tasks.md` (and optional `ui-design.md` from `/design-ui` for UI-touching features; see ADR-0023)
- `docs/progress.md` — single source of truth for loop state
- `docs/decisions/` — one ADR per architecture decision

## Workflow

```
# Feature track
/spec <prose>      → spec-refiner           → docs/specs/<slug>/spec.md
/refine <slug>     → spec-refiner           → updated spec.md
/plan <slug>       → planner                → design.md + tasks.md
/design-ui <slug>  → ui-designer            → ui-design.md (opt-in, UI features)
/implement <slug>  → implementer + reviewer → code + tests, ACCEPT/REJECT
/review <slug>     → reviewer + qa-engineer → review.md
/design-review <slug-or-route> → design-reviewer → design-review.md (manual verification)
/loop <slug>       → orchestrator           → runs all phases autonomously (incl. design-review on UI features)

# Architecture track
/decide <prose>    → architect              → docs/decisions/NNNN-*.md + CLAUDE.md sync

# Meta
/status            → summary                → prints progress.md
```

## Agents

Invoke via the `Agent` tool with the matching `subagent_type`.

| Agent | Use when |
|---|---|
| `architect` | Capturing an architecture / infrastructure / convention decision as an ADR |
| `spec-refiner` | Turning prose into EARS-lite spec or refining an existing spec |
| `planner` | Producing design.md + tasks.md from an approved spec.md |
| `implementer` | Executing a single task with TDD inside declared boundaries |
| `reviewer` | Independent correctness + security + style check against the spec |
| `qa-engineer` | Integration / e2e / edge-case testing after reviewer ACCEPTs |
| `ui-designer` | Producing a UI design brief (`ui-design.md`) for a UI-touching feature *before* `/implement` — pins layout, components, tokens, charts, and a11y to `docs/design-rubric.md` patterns. Invoked by `/design-ui <slug>`. Opt-in stage; not in `/loop` yet (see ADR-0023). |
| `design-reviewer` | Visual + UX critique of a frontend route. Screenshots, axe-core a11y, contrast, rubric scoring. Invoked by `/design-review` or by `/loop` step 7.5 (see ADR-0022). |
| `debugger` | Root-cause analysis when implementer/reviewer is stuck twice on the same task (proposes, never fixes) |

## Conventions

### EARS-lite spec format

Each requirement in `spec.md`:

- **REQ-N**: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`
- **Acceptance**: 1–3 verifiable bullets

### Task shape (in `tasks.md`)

- **task-id**: `T01`, `T02`, …
- **Boundary**: file globs the implementer may touch (hard limit — no scope creep)
- **Depends**: list of task-ids that must be ✅ first
- **Accept**: runnable check (`uv run pytest …`, `npm test …`, manual `curl` command)
- **Status**: `⬜ pending` · `🔄 in-progress` · `✅ done` · `❌ blocked`

### Code

- Backend tests: `backend/tests/<feature>/`. Run: `cd backend && uv run pytest`
- Frontend tests: `frontend/src/**/*.test.tsx`. Run: `cd frontend && npm test`
- Aggregated checks (ADR-0006): `make check-backend` (ruff check + ruff format --check + mypy + vulture + deptry + pytest) · `make check-frontend` (eslint + prettier --check + tsc + knip + vitest) · `make check` (both)
- Individual tools still callable directly: `cd backend && uv run ruff check` · `cd frontend && npm run lint` · `cd frontend && npm run build` (tsc in build). Prefer the `make check-*` entrypoints for gate parity.

### Commits

One commit per completed task inside the loop:

```
<slug>: <task-id> <short summary>

Co-Authored-By: Claude <noreply@anthropic.com>
```

### ADRs (`docs/decisions/`)

- Numbered: `NNNN-kebab-title.md` (0000 is the template; real ADRs start at 0001)
- Captured via `/decide <prose>` → `architect` subagent writes the ADR + syncs this file's `## Stack` section
- Write an ADR when a decision affects ≥2 features, changes the runtime stack, defines a convention, or is hard to reverse
- Never delete — always supersede via `Status: superseded-by-NNNN`

## Autonomous loop safety

- **Kill switch**: `touch .claude/KILLSWITCH` — loop halts before next iteration and reports "HALTED — kill-switch present"
- **Gates**: `make check-backend` and/or `make check-frontend` (by touched side of the task's Boundary) must be green before a task flips to ✅ — ruff, ruff format --check, mypy, vulture, deptry, pytest on the backend side; eslint, prettier --check, tsc, knip, vitest on the frontend side (see ADR-0006). Browser-level E2E (e.g., Playwright) is explicitly **not** a `/loop` gate (see ADR-0002). The `design-reviewer` agent (ADR-0022) is an iteration trigger, not a gate — it can append a synthetic `Tdesign-N` task (capped at 2) but never blocks an existing task from flipping ✅.
- **Retry budget**: implementer retries a task max 3 times; on 4th attempt, orchestrator invokes `debugger` (analysis only), appends findings to `notes.md`, and pauses the loop
- **Forbidden (hard-blocked in `settings.local.json`)**:
  - `rm -rf`, `git push --force`, `git reset --hard`
  - edits to `.env`
- **Human-gated (agent must surface, not execute)**:
  - `alembic upgrade`/`downgrade` — migrations are destructive
  - dependency additions/upgrades in `pyproject.toml` / `package.json`
  - changes to CORS origins, auth, or Docker Compose services
- **Last-action log**: every orchestrator iteration appends one line to `docs/progress.md` so stalls are diagnosable and resumable

## Where to look

- Spec template: `docs/specs/_template/`
- Agent definitions: `.claude/agents/`
- Command definitions: `.claude/commands/`
- Settings (permissions, hooks): `.claude/settings.local.json`
- Kill switch sentinel (absent by default): `.claude/KILLSWITCH`

## Dev quickstart

The foundation shipped in April 2026 (ADRs 0001–0019, 10 foundation features).
A fresh machine should be able to run the full stack with these commands:

```sh
# 1. Bring up Postgres + Redis
docker compose up -d db redis

# 2. Install deps (idempotent)
cd backend && uv sync           # Python deps
cd frontend && npm install      # Node deps

# 3. Apply DB migrations (reads repo-root .env via alembic/env.py dotenv shim)
cd backend && uv run alembic upgrade head

# 4. Run the dev server
make backend-dev                # FastAPI on :8000 with reload
make frontend-dev               # Vite on :5173 with HMR

# 5. Seed a dev admin user (uses AUTH_ADMIN_SEED_PASSWORD from .env)
cd backend && uv run python -m app.modules.auth.cli create-user \
    --email admin@example.com --superuser

# 6. Verify the gate (what the autonomous loop enforces)
make check                      # = check-backend + check-frontend

# 7. (one-time) Install browser-probe binary so the qa-engineer agent
#    can drive a real browser via Playwright MCP per ADR-0020.
make probe-init                 # ~200MB Chromium download into Playwright cache

# Tail dev-server logs (qa-engineer agent uses these to correlate
# browser-probe findings with server output):
make backend-logs-tail N=200    # last 200 lines of `make backend-dev` stdout
make frontend-logs-tail N=200   # last 200 lines of `make frontend-dev` stdout
```

The repo-root `.env` ships populated with working dev defaults; tests opt out
of `.env` loading via `_PYDANTIC_SETTINGS_DISABLE_ENV_FILE=1` in
`backend/tests/conftest.py` so per-test monkeypatch is authoritative.

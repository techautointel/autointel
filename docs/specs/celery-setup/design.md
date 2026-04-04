# Design: Celery + Celery Beat scaffold with Redis broker

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Add a single Celery application factory at `backend/app/core/celery.py` that reads broker + result-backend URLs from the existing `redis-setup` factory (`build_redis_url`), locks JSON-only serialization, applies 5-min soft / 10-min hard time limits, pins `result_expires` to 86400 s, and registers `autodiscover_tasks` against the four `backend.app.modules.<context>.tasks` import paths established by `backend-modular-layout`. Each of the four modules (`auth`, `ingestion`, `analytics`, `recommendations`) gains a minimal `tasks.py` stub that imports `celery_app`; the `ingestion` stub carries the one throwaway `add(x, y) -> int` smoke task (stable name `girena.ingestion.add`, intended to be deleted when DL-2 lands). The worker bootstrap calls `init_observability()` at module-import time (per the handoff note in `docs/specs/observability-wiring/notes.md` "Celery worker hook" section) so Sentry / Logfire instrumentation wraps task registration as well as execution. Deployment reuses the single `backend/Dockerfile` image: `docker-compose.yml` grows `worker` and `beat` services that depend on the existing `redis` service, inherit the same `REDIS_*` env vars as the `backend` service, and differ from `backend` only by `command:` override. All changes that touch `pyproject.toml`, `docker-compose.yml`, or `backend/Dockerfile` are HUMAN-GATED per `CLAUDE.md` — the implementer documents the diff in `notes.md` and pauses; a human applies the dep install and Compose edits. Tests run offline (no broker required) by inspecting `celery_app.conf` and `celery_app.tasks`; they never call `.delay()` or `.apply_async()`.

## Architecture

```mermaid
flowchart LR
    A[backend.app import] --> B[core/celery.py]
    B -->|build_redis_url| R1[(Redis DB 2 — broker)]
    B -->|build_redis_url| R2[(Redis DB 3 — results)]
    B -->|autodiscover| T1[modules/auth/tasks.py]
    B -->|autodiscover| T2[modules/ingestion/tasks.py]
    B -->|autodiscover| T3[modules/analytics/tasks.py]
    B -->|autodiscover| T4[modules/recommendations/tasks.py]
    W[docker-compose worker<br/>celery -A app.core.celery worker] --> B
    BT[docker-compose beat<br/>celery -A app.core.celery beat] --> B
    W -->|init_observability| OBS[core/observability.py]
    BT -->|init_observability| OBS
```

## File plan

### Create

- `backend/app/core/celery.py` — Celery app factory. Builds broker + result URLs via `build_redis_url(settings.REDIS_DB_CELERY_BROKER)` / `...RESULT)`, calls `init_observability()` before the `Celery(...)` constructor, sets JSON-only serialization, `task_soft_time_limit=300`, `task_time_limit=600`, `beat_schedule={}`, `result_expires=86400`, and registers `celery_app.autodiscover_tasks(["app.modules.auth", "app.modules.ingestion", "app.modules.analytics", "app.modules.recommendations"])` (Celery appends the `.tasks` submodule automatically).
- `backend/app/modules/auth/tasks.py` — stub (`from app.core.celery import celery_app` + empty body).
- `backend/app/modules/ingestion/tasks.py` — stub + smoke-test `add(x, y) -> int` registered as `girena.ingestion.add`. Docstring flags it as throwaway; comment points to DL-2.
- `backend/app/modules/analytics/tasks.py` — stub.
- `backend/app/modules/recommendations/tasks.py` — stub.
- `backend/tests/core/test_celery.py` — offline config assertions (broker URL, result URL, serialization triple, time limits, `result_expires`, `beat_schedule == {}`, smoke task registered under its stable name).

### Modify

- `backend/pyproject.toml` — append `"celery[redis]>=5.3"` to the runtime `dependencies` list. **HUMAN-GATED** — implementer writes the exact diff to `notes.md` and does not run `uv add` / edit the file.
- `backend/Dockerfile` — no structural change; the existing `CMD` stays `uvicorn app.main:app …`. Compose overrides handle worker/beat. A small inline comment is added noting "per-service CMD override" so operators grep the intent. **HUMAN-GATED**.
- `docker-compose.yml` — add `worker` and `beat` services (build: same context; `depends_on: [redis, db]`; same env block as `backend`; command overrides as spelled out in REQ-7 / REQ-10). No new volumes. **HUMAN-GATED**.

## Data model

No DB schema changes. No new SQLModels. No Alembic migration. Celery's own broker/result payloads live in Redis DBs 2 and 3 (already carved out in `redis-setup`).

## API contract

No HTTP surface changes in this spec. Celery is an internal background-job runner; there is no new FastAPI route, no OpenAPI delta, no frontend client regeneration required.

## Worker bootstrap — observability hook contract

Per the handoff note in `docs/specs/observability-wiring/notes.md` (section "Celery worker hook (REQ-7 handoff to `celery-setup`)"), the worker entrypoint module must call `init_observability()` **before** any task module import so instrumentation covers task registration itself. Placement in `backend/app/core/celery.py`:

```python
# backend/app/core/celery.py (structure — not to be copied verbatim)
from app.core.observability import init_observability

init_observability()  # idempotent, env-gated no-op in local dev

from celery import Celery
from app.core.config import settings
from app.core.redis import build_redis_url

celery_app = Celery(
    "girena",
    broker=build_redis_url(settings.REDIS_DB_CELERY_BROKER),
    backend=build_redis_url(settings.REDIS_DB_CELERY_RESULT),
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_soft_time_limit=300,
    task_time_limit=600,
    result_expires=86400,
    beat_schedule={},
)
celery_app.autodiscover_tasks(
    ["app.modules.auth", "app.modules.ingestion",
     "app.modules.analytics", "app.modules.recommendations"]
)
```

The `init_observability()` call is intentionally at module top-level so it fires for `celery -A app.core.celery worker`, `... beat`, and any `import app.core.celery` from tests (the local no-op branch keeps tests silent when `SENTRY_DSN` / `LOGFIRE_TOKEN` are unset — already proven by the observability T02/T07 tests).

## Deployment topology (worker placement)

Per ADR-0010, the Celery worker and Beat process run on the **GCE worker VM**, not on Cloud Run. Cloud Run's request-scoped lifecycle is incompatible with long-running task workers. `design.md` documents this explicitly so no one attempts to add worker/beat services to the Cloud Run deploy. Local `docker-compose` is the only target of this spec; GCE deployment is out of scope (tracked separately under ADR-0010 follow-up work).

## Pool choice — prefork, concurrency 4

Celery's default `prefork` pool is retained. `--concurrency=4` matches the typical 2–4 vCPU profile of the GCE worker VM and the local dev laptop. Tasks that become IO-bound in the future (e.g. large HTTP fan-outs in AI-1) may warrant a move to `gevent` / `threads`, but that is a per-feature tuning decision, not a scaffold concern. Prefork is also the pool Sentry's `CeleryIntegration` has the best instrumentation coverage for (relevant given observability is wired from day one).

## Smoke-test task lifecycle

`add(x, y) -> int` at `backend/app/modules/ingestion/tasks.py` has a docstring banner flagging it as throwaway scaffold. The DL-2 spec (monthly CSV re-imports) is the expected deleter — when the first real import task lands under the same module, the `add` function and its test-side registration assertion go with it. Until then, the task exists to prove autodiscovery is live.

## Test strategy

- **Unit — offline config assertions** (`backend/tests/core/test_celery.py`):
  - `celery_app.main == "girena"`.
  - `celery_app.conf.broker_url` ends with `/2` and parses as a redis URL.
  - `celery_app.conf.result_backend` ends with `/3`.
  - `task_serializer == result_serializer == "json"`, `accept_content == ["json"]`.
  - `task_soft_time_limit == 300`, `task_time_limit == 600`.
  - `result_expires == 86400`.
  - `beat_schedule == {}`.
  - `"girena.ingestion.add" in celery_app.tasks`.
  - A sample `@celery_app.task(soft_time_limit=…, time_limit=…)` decorator call compiles (REQ-4 overridability).
  - No test calls `.delay()` / `.apply_async()`; no live broker required. `cd backend && uv run pytest tests/core/test_celery.py` passes with Redis stopped.
- **Unit — autodiscovery smoke** (same test file): after `celery_app.loader.import_default_modules()` or a direct call to `celery_app.loader.autodiscover_tasks(...)`, the four `app.modules.<ctx>.tasks` modules are importable and do not raise. Only `ingestion.tasks` registers a task; the other three are empty stubs.
- **Integration — manual, documented**: `celery -A app.core.celery beat --loglevel=info` starts without error with an empty schedule; `celery -A app.core.celery worker --loglevel=info --concurrency=4` starts and logs the registered smoke task. Both commands documented in `notes.md`; no automated coverage (would require a live broker, out of scope per REQ-6).
- **Not covered**: end-to-end `add.delay(2, 3).get()` round-trip — requires a live broker and is explicitly deferred; REQ-6 forbids the test suite from depending on Redis.

## Risks & rollback

- **Risk — Celery 5.3 + `redis-py` 5.x version conflict.** Celery 5.3 pulls `redis` transitively; repo pins `redis>=5.0,<6` which matches the Celery requirement. Mitigation: `uv lock` during the HUMAN-GATED dep install surfaces any resolver conflict before code runs.
- **Risk — autodiscovery fails silently when a module has no `tasks.py`.** Celery logs a warning but does not raise. Mitigation: create all four stubs even though only `ingestion` has a real task, and let the offline test assert the smoke task is registered (proves the chain end-to-end).
- **Risk — `init_observability()` at module-top fires on every import, including tests.** The observability module is already idempotent and env-gated no-op in local dev (contract frozen by observability T07). No mitigation needed; documented here so a future reader does not "optimize" the call into a lazy guard.
- **Risk — worker / beat services in Compose inherit Postgres env but not `DATABASE_URL` secret in staging/prod.** Out of scope for this spec (Compose local dev only); surfaced in `notes.md` so the ADR-0010 deploy work picks it up.
- **Rollback**: `git revert <commit>` is safe — no schema migration, no data movement. HUMAN-GATED changes (`pyproject.toml`, `docker-compose.yml`, `Dockerfile`) revert cleanly; `uv lock` would need to be re-run by a human after revert.

## Dependencies

Upstream specs that must be done first (all ✅ at plan time):

- `docs/specs/backend-modular-layout/spec.md` — provides `backend/app/modules/<ctx>/` layout and `core/` package.
- `docs/specs/redis-setup/spec.md` — provides `build_redis_url` factory, `REDIS_DB_CELERY_BROKER=2`, `REDIS_DB_CELERY_RESULT=3`, Compose `redis` service.
- `docs/specs/observability-wiring/spec.md` — provides `init_observability()` with the worker-hook contract frozen by its T07.

## Decisions recorded

- `docs/decisions/0008-adopt-celery-with-redis-broker-for-background-jobs.md` — Celery + Redis broker.
- `docs/decisions/0009-adopt-redis-7-as-cache-and-session-store.md` — Redis DB index allocation (broker=2, result=3).
- `docs/decisions/0010-*.md` — worker runs on GCE VM, not Cloud Run.

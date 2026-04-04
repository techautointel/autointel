# Spec: Celery + Celery Beat scaffold with Redis broker

> **Slug:** `celery-setup`  **Priority:** P0  **Source:** ADR-0008 (`docs/decisions/0008-adopt-celery-with-redis-broker-for-background-jobs.md`)

## Summary

Stand up the Celery worker + Celery Beat infrastructure that later features (DL-2 monthly re-imports, AI-1 parts-demand calculations, scheduled aggregation refreshes) will build on. This spec is scaffold-only: it delivers a configured Celery app, autodiscovery across the four backend modules, a trivial smoke-test task, and the deployment glue (single backend image reused for API/worker/beat services in Compose) needed to run worker + beat locally and on the GCE VM (per ADR-0010). No real business tasks land in this spec — those arrive with DL-2 and AI-1.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

- **REQ-1**: WHEN the backend package is imported, THE SYSTEM SHALL expose a configured Celery app instance from `backend/app/core/celery.py`.
  - **Acceptance**:
    - `from backend.app.core.celery import celery_app` succeeds and `celery_app.main` is set to a non-empty string (e.g. `"girena"`).
    - `celery_app.conf.broker_url` resolves to `redis://:<pass>@<host>:<port>/2` using the same Redis connection settings introduced in `redis-setup`.
    - `celery_app.conf.result_backend` resolves to `redis://:<pass>@<host>:<port>/3`.

- **REQ-2**: WHEN the Celery app is initialized, THE SYSTEM SHALL autodiscover tasks from `backend.app.modules.*.tasks`.
  - **Acceptance**:
    - `celery_app.autodiscover_tasks` is configured with the four module names (`auth`, `ingestion`, `analytics`, `recommendations` — final list matches `backend-modular-layout`).
    - Each module contains an importable `tasks.py` stub (may be empty apart from `from backend.app.core.celery import celery_app`).
    - Running `celery -A backend.app.core.celery inspect registered` (with a broker running) lists the smoke-test task; offline, the task is present in `celery_app.tasks`.

- **REQ-3**: WHEN Celery serializes a task payload or result, THE SYSTEM SHALL use JSON only and reject pickle.
  - **Acceptance**:
    - `celery_app.conf.task_serializer == "json"`, `result_serializer == "json"`, and `accept_content == ["json"]`.
    - A unit test asserts the three config keys above.

- **REQ-4**: WHEN a Celery task runs without a per-task override, THE SYSTEM SHALL apply a 5-minute soft time limit and a 10-minute hard time limit.
  - **Acceptance**:
    - `celery_app.conf.task_soft_time_limit == 300` and `celery_app.conf.task_time_limit == 600`.
    - The defaults are overridable per-task via the standard `@celery_app.task(soft_time_limit=..., time_limit=...)` decorator arguments (covered by Celery itself; test asserts the decorator path compiles against one sample override).

- **REQ-5**: WHEN Celery Beat starts, THE SYSTEM SHALL load an empty schedule.
  - **Acceptance**:
    - `celery_app.conf.beat_schedule == {}` (explicit, not absent).
    - Beat process starts without error when launched with `celery -A backend.app.core.celery beat --loglevel=info` (manual check documented in design.md; no automated test required).

- **REQ-6**: WHEN the test suite runs, THE SYSTEM SHALL verify Celery configuration without requiring a running broker.
  - **Acceptance**:
    - `backend/tests/core/test_celery.py` imports `celery_app`, asserts broker/result URLs, serialization config, time limits, `result_expires`, and that the smoke-test `add` task is registered in `celery_app.tasks`.
    - The test does NOT call `.delay()` or `.apply_async()`; it MAY call `.apply()` (eager, in-process) if an execution path needs coverage.
    - `cd backend && uv run pytest tests/core/test_celery.py` passes with no Redis running.

- **REQ-7**: WHEN a developer runs `docker compose up worker beat` locally, THE SYSTEM SHALL start a Celery worker and a Celery Beat process against the Compose Redis service.
  - **Acceptance**:
    - `docker-compose.yml` defines a `worker` service and a `beat` service that reuse the existing backend image (single image, per REQ-10) and depend on the Redis service from `redis-setup`.
    - Both services set the same `REDIS_*` env vars as the `api` service so broker + backend URLs resolve correctly.
    - Worker entrypoint: `celery -A backend.app.core.celery worker --loglevel=info --concurrency=4`; Beat entrypoint: `celery -A backend.app.core.celery beat --loglevel=info`.
    - (HUMAN-GATED — planner must surface the Compose edit; not executed by implementer.)

- **REQ-8**: WHEN the smoke-test task is invoked, THE SYSTEM SHALL return the sum of its two integer arguments.
  - **Acceptance**:
    - `add(x, y) -> int` task is defined at `backend/app/modules/ingestion/tasks.py`.
    - Task is registered under a stable name (e.g. `girena.ingestion.add`).
    - Test asserts `celery_app.tasks["<registered-name>"]` is not None; test does NOT execute the task against a live broker.
    - Task is explicitly documented (docstring + design.md note) as a throwaway smoke test, intended to be removed when real DL-2 tasks land.

- **REQ-9**: WHEN the backend dependency manifest is read, THE SYSTEM SHALL declare `celery[redis]>=5.3` as a runtime dependency.
  - **Acceptance**:
    - `backend/pyproject.toml` lists `celery[redis]` with a `>=5.3` floor in the runtime dependencies section.
    - (HUMAN-GATED — planner surfaces the dep addition; implementer does not run `uv add` autonomously.)

- **REQ-10**: WHEN the worker or beat container is built, THE SYSTEM SHALL reuse the existing `backend/Dockerfile` image with a per-service CMD override.
  - **Acceptance**:
    - No new `Dockerfile.worker` or `Dockerfile.beat` is introduced; `backend/Dockerfile` remains the single source of the backend image.
    - `docker-compose.yml` `api` service uses `uvicorn app.main:app …` as its command; `worker` service uses `celery -A app.core.celery worker --loglevel=info --concurrency=4`; `beat` service uses `celery -A app.core.celery beat --loglevel=info`.
    - Image build succeeds once for the backend image and is reused (via `image:` or `build:` reference) by all three services.
    - (HUMAN-GATED — Dockerfile + Compose service changes surfaced by planner for human confirmation.)

- **REQ-11**: WHEN the Celery app is configured, THE SYSTEM SHALL set `result_expires` to 86400 seconds (1 day) by default.
  - **Acceptance**:
    - `celery_app.conf.result_expires == 86400`.
    - Unit test asserts the value.
    - design.md notes that individual tasks may override retention via `@celery_app.task(..., result_expires=<seconds>)` when longer persistence is required.

- **REQ-12**: WHEN the worker process is started, THE SYSTEM SHALL use Celery's prefork pool with 4 worker processes by default.
  - **Acceptance**:
    - Worker startup command (REQ-7, REQ-10) includes `--concurrency=4` and relies on Celery's default `prefork` pool (no explicit `--pool=…` override needed).
    - design.md documents the choice and notes prefork is suitable for mixed CPU/IO; switch to `gevent` only if a future task profile becomes IO-bound.

## Non-goals

- Flower or any other Celery monitoring UI (deferrable; revisit when operational pain justifies it).
- Dead-letter queue, custom retry policies, or exponential backoff beyond Celery defaults (tune per-task when real tasks land in DL-2 / AI-1).
- Any scheduled task definitions — `beat_schedule` is empty until DL-2 adds the monthly re-import.
- Celery signals, custom middleware, or task routing to dedicated queues (single default queue for MVP).
- Deploying worker + beat to the GCE VM (ADR-0010 scope; only local Compose is in this spec).
- Real business tasks (DL-2 import, AI-1 calculations) — this spec is scaffold only.
- Multi-stage/slimmer worker image (single image reused for API + worker + beat is acceptable for MVP size).

## Constraints

- **Security**: JSON serialization only; pickle is explicitly forbidden via `accept_content`.
- **Stack**: Celery 5.3+ with the `redis` extra. Must reuse the Redis instance from `redis-setup` (broker on DB index 2, result backend on DB index 3 — distinct from session storage indices).
- **Deployment**: Single task source tree must run unchanged on (a) local Docker Compose and (b) the GCE VM described in ADR-0010. Cloud Run does NOT host the worker — this must be documented in `design.md` so no one tries to deploy the worker alongside the API container. A single backend image is reused for the API, worker, and beat services (different CMD per service).
- **HUMAN-GATED operations**: dependency install (`uv add celery[redis]`), Docker Compose service additions, and Dockerfile changes MUST be surfaced by the planner/implementer for human confirmation, not executed autonomously (per `CLAUDE.md` "Human-gated" list).
- **Performance**: Prefork pool with `--concurrency=4` (REQ-12); Celery's default prefetch. Further tuning deferred until real tasks reveal bottlenecks.

## Open questions

- [x] RESOLVED 2026-04-24: prefork pool with `--concurrency=4` as the default worker startup. Prefork is Celery's default and safest for mixed CPU/IO tasks; revisit (potentially switch to gevent) if a future task profile becomes IO-bound. (Original: "Worker concurrency pool: prefork (Celery default), gevent, or threads? Proposed default: prefork for MVP; revisit if AI-1 task profile favors gevent. Confirm during `/plan`.")
- [x] RESOLVED 2026-04-24: `result_expires = 86400` (1 day). Sufficient for polling-completion use cases; long enough that short outages don't drop results. Individual tasks may override per-task when longer retention is needed. (Original: "Result backend retention: how long should task results persist in Redis (`result_expires`)? Proposed default: 1 day (86400 seconds). Needs explicit decision before implementation.")
- [x] RESOLVED 2026-04-24: smoke `add(x, y) -> int` task lives at `backend/app/modules/ingestion/tasks.py`. Ingestion has the clearest background-job use case per DL-2 (monthly CSV re-imports); the smoke task is intended to be replaced/deleted once real DL-2 tasks land. (Original: "Smoke-test task location: `backend/app/modules/ingestion/tasks.py` vs a dedicated `backend/app/core/tasks.py`? Trivially relocatable; planner picks one and records rationale.")
- [x] RESOLVED 2026-04-24: single image, two (actually three) entrypoints. Extend the existing `backend/Dockerfile` to serve API, worker, and beat; Compose services differ only by CMD — API uses `uvicorn app.main:app`, worker uses `celery -A app.core.celery worker --loglevel=info --concurrency=4`, beat uses `celery -A app.core.celery beat --loglevel=info`. Single image simplifies build + deploy. (Original: "Single Dockerfile with multiple entrypoints vs separate `Dockerfile.worker`? Planner to decide based on image-size and build-caching considerations.")

## References

- `docs/decisions/0008-adopt-celery-with-redis-broker-for-background-jobs.md` — source ADR
- `docs/decisions/0009-*.md` — Redis 7 instance used as broker + result backend
- `docs/decisions/0010-*.md` — Cloud Run + GCE VM split (worker placement)
- `docs/specs/backend-modular-layout/spec.md` — dependency: provides `core/` and module layout where `celery.py` + `tasks.py` stubs land
- `docs/specs/redis-setup/spec.md` — dependency: provides Redis service, env layout, and DB-index allocation
- `docs/features.md` — DL-2 (monthly re-imports), AI-1 (parts-demand calculations) — future consumers of this scaffold

## Change log

- 2026-04-24 — initial spec; scaffold-only, empty Beat schedule, smoke-test `add` task, four open questions for planner.
- 2026-04-24 — all 4 open questions resolved; prefork/4-workers/1-day-expires/ingestion-tasks.py/single-image locked; spec ready for /plan.

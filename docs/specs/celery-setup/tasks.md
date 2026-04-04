# Tasks: Celery + Celery Beat scaffold with Redis broker

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Document HUMAN-GATED dependency diff in notes.md

- **Status**: ✅ done
- **Boundary**: `docs/specs/celery-setup/notes.md`
- **Depends**: —
- **Accept**: `grep -q 'celery\[redis\]>=5.3' docs/specs/celery-setup/notes.md && grep -q 'uv add' docs/specs/celery-setup/notes.md` — exits 0
- **Description**:
  - Create `docs/specs/celery-setup/notes.md` with a top-level "HUMAN APPROVAL REQUIRED — pyproject.toml dependency changes" block (mirror the format used in `docs/specs/observability-wiring/notes.md`).
  - Provide the exact `pyproject.toml` diff adding `"celery[redis]>=5.3"` to the runtime `dependencies` list immediately after the `"redis>=5.0,<6"` line.
  - Provide the exact command `cd backend && uv add "celery[redis]>=5.3"` followed by `uv lock`.
  - Include a one-line rationale (spec REQ-9 requires Celery 5.3+ with the `redis` extra).
  - Do NOT run `uv add` and do NOT edit `backend/pyproject.toml` — this task is doc-only.
  - Add a second section "HUMAN APPROVAL REQUIRED — docker-compose.yml worker/beat services" placeholder with a TODO referencing T06 so the future diff lands in the same file.

## T02 — Write failing test for REQ-1 / REQ-3 / REQ-4 / REQ-5 / REQ-11 Celery config

- **Status**: ✅ done
- **Boundary**: `backend/tests/core/test_celery.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/core/test_celery.py -v` — fails with `ModuleNotFoundError: No module named 'app.core.celery'` (red-phase TDD)
- **Description**:
  - Create the test file. Do NOT create `backend/app/core/celery.py` yet.
  - Assert `from app.core.celery import celery_app` succeeds (will fail — that is the point).
  - Assert `celery_app.main == "girena"`.
  - Assert `celery_app.conf.broker_url` ends with `/2` and starts with `redis://`.
  - Assert `celery_app.conf.result_backend` ends with `/3`.
  - Assert `celery_app.conf.task_serializer == "json"`, `result_serializer == "json"`, `accept_content == ["json"]`.
  - Assert `celery_app.conf.task_soft_time_limit == 300` and `task_time_limit == 600`.
  - Assert `celery_app.conf.result_expires == 86400`.
  - Assert `celery_app.conf.beat_schedule == {}` (REQ-5 — explicit empty, not absent).
  - No `.delay()` / `.apply_async()` calls; no live broker dependency.

## T03 — Implement `core/celery.py` app factory

- **Status**: ✅ done
- **Boundary**: `backend/app/core/celery.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/core/test_celery.py -v` — all assertions from T02 pass
- **Description**:
  - Assumes the human has applied the T01 dep install; if `celery` is not importable, halt and surface.
  - Import `init_observability` from `app.core.observability` and call it at module top before constructing `Celery(...)` (per observability T07 handoff contract).
  - Import `build_redis_url` from `app.core.redis` and `settings` from `app.core.config`.
  - Construct `celery_app = Celery("girena", broker=build_redis_url(settings.REDIS_DB_CELERY_BROKER), backend=build_redis_url(settings.REDIS_DB_CELERY_RESULT))`.
  - `celery_app.conf.update(...)` with the seven config keys listed in T02 + `beat_schedule={}`.
  - Do NOT yet call `autodiscover_tasks` — T05 adds that. Module docstring explains the deferral.
  - Verify all T02 assertions green before handing off.

## T04 — Create empty `tasks.py` stubs for all four modules

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/auth/tasks.py`, `backend/app/modules/ingestion/tasks.py`, `backend/app/modules/analytics/tasks.py`, `backend/app/modules/recommendations/tasks.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run python -c "from app.modules.auth import tasks as a; from app.modules.ingestion import tasks as i; from app.modules.analytics import tasks as an; from app.modules.recommendations import tasks as r"` — exits 0
- **Description**:
  - Create four files. Each contains the module docstring, `from app.core.celery import celery_app`, and nothing else executable.
  - `ingestion/tasks.py` gets a longer docstring flagging "smoke-test lands in T05; replace with real DL-2 tasks when that spec ships".
  - No tests added in this task — T05 covers the smoke task test.
  - Do NOT modify `__init__.py` files; imports are lazy via Celery autodiscovery.

## T05 — Add smoke-test `add` task + autodiscovery + assertion

- **Status**: ✅ done
- **Boundary**: `backend/app/core/celery.py`, `backend/app/modules/ingestion/tasks.py`, `backend/tests/core/test_celery.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest tests/core/test_celery.py -v` — includes a new passing test `test_ingestion_add_task_registered`
- **Description**:
  - Extend `backend/app/core/celery.py` with `celery_app.autodiscover_tasks(["app.modules.auth", "app.modules.ingestion", "app.modules.analytics", "app.modules.recommendations"])` at module bottom.
  - Add `@celery_app.task(name="girena.ingestion.add") def add(x: int, y: int) -> int: return x + y` to `backend/app/modules/ingestion/tasks.py` with a docstring flagging it as throwaway scaffold (to be removed by DL-2).
  - Extend `test_celery.py`: add `test_ingestion_add_task_registered` that imports `celery_app`, forces autodiscovery if needed (call `celery_app.loader.import_default_modules()` or import the module directly), and asserts `"girena.ingestion.add" in celery_app.tasks`.
  - Add `test_task_decorator_accepts_time_limit_overrides` that defines a throwaway `@celery_app.task(soft_time_limit=30, time_limit=60)` decorator inside the test and asserts it registers — proves REQ-4 overridability.
  - No `.delay()` / `.apply_async()` / live-broker dependency.

## T06 — Document HUMAN-GATED docker-compose worker + beat service diff

- **Status**: ✅ done
- **Boundary**: `docs/specs/celery-setup/notes.md`
- **Depends**: T05
- **Accept**: `grep -q 'worker:' docs/specs/celery-setup/notes.md && grep -q 'beat:' docs/specs/celery-setup/notes.md && grep -q 'celery -A app.core.celery worker' docs/specs/celery-setup/notes.md` — exits 0
- **Description**:
  - Fill in the T01-placeholder "HUMAN APPROVAL REQUIRED — docker-compose.yml worker/beat services" section with the exact YAML diff.
  - `worker` service: `build: ./backend`, `depends_on: [redis, db]` (both `service_healthy`), same env block as the existing `backend` service (copy verbatim — no new env vars), `command: celery -A app.core.celery worker --loglevel=info --concurrency=4`, `restart: unless-stopped`, no ports exposed.
  - `beat` service: same shape, `command: celery -A app.core.celery beat --loglevel=info`, no ports.
  - Include a rationale note: single image reused per REQ-10; worker runs on GCE VM per ADR-0010 in production (design.md notes this is local-dev only).
  - Include a third sub-section "HUMAN APPROVAL REQUIRED — Dockerfile comment" with a tiny diff adding a one-line comment above the `CMD` in `backend/Dockerfile` noting "CMD is overridden per-service in docker-compose.yml for worker/beat". (Optional, but keeps the human review aware.)
  - Do NOT edit `docker-compose.yml` or `backend/Dockerfile`. This task is doc-only.

## T07 — End-to-end integration test covering all REQs

- **Status**: ✅ done
- **Boundary**: `backend/tests/core/test_celery.py`
- **Depends**: T05, T06
- **Accept**: `cd backend && uv run pytest tests/core/test_celery.py -v` — all tests green AND the file contains one test per REQ-1 / REQ-2 / REQ-3 / REQ-4 / REQ-5 / REQ-6 / REQ-8 / REQ-11 / REQ-12 (REQ-7 / REQ-9 / REQ-10 are HUMAN-GATED / out of automated scope)
- **Description**:
  - Add a module-level docstring mapping each REQ to its test (mirror the format used in `observability-wiring/core/observability.py` T08 coverage map).
  - Ensure every non-HUMAN-GATED REQ has a named test:
    - REQ-1 → `test_celery_app_exposed_with_broker_and_result_urls`
    - REQ-2 → `test_autodiscover_registers_four_modules` (inspect `celery_app.conf.packages` or force-import and assert `tasks` modules loaded)
    - REQ-3 → `test_serialization_is_json_only`
    - REQ-4 → `test_default_time_limits_applied` + `test_task_decorator_accepts_time_limit_overrides` (from T05)
    - REQ-5 → `test_beat_schedule_is_empty_dict`
    - REQ-6 → `test_suite_runs_without_broker` (meta: the other tests passing with Redis stopped is itself the proof; add an explicit `pytest.mark.parametrize` or a comment asserting no `.delay()` / `.apply_async()` is called anywhere in the file — a simple AST / grep-style check)
    - REQ-8 → `test_ingestion_add_task_registered` (from T05)
    - REQ-11 → `test_result_expires_is_one_day`
    - REQ-12 → `test_worker_command_uses_prefork_concurrency_four` — a docstring-only / string-check test that asserts the Compose YAML in `docs/specs/celery-setup/notes.md` contains `--concurrency=4` (since the runtime command lives in Compose, not in code)
  - Final `uv run pytest tests/core/test_celery.py` exits 0 with no Redis running.
  - Final `uv run ruff check backend/app/core/celery.py backend/app/modules/*/tasks.py backend/tests/core/test_celery.py` exits 0.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

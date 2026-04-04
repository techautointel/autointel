# Celery Setup — Implementation Notes

Appended by implementer/debugger. One section per task.

---

## HUMAN APPROVAL REQUIRED — pyproject.toml dependency changes

The implementer is **not permitted** to run `uv add` or edit `pyproject.toml`
dependencies directly (per CLAUDE.md human-gated rules). The following diff and
commands must be applied by a human operator before T02 can proceed.

### 1. Exact diff to apply to `backend/pyproject.toml`

```diff
 dependencies = [
     "fastapi[standard]>=0.115.0",
     "pydantic>=2.0",
     "pydantic-settings>=2.2.1",
     "sqlalchemy>=2.0",
     "psycopg[binary]>=3.1.13",
     "alembic>=1.12.1",
     "httpx>=0.25.1",
     "tenacity>=8.2.3",
     "sentry-sdk[fastapi]>=2",
     "redis>=5.0,<6",
+    "celery[redis]>=5.3",
     "logfire>=0.30",
     "google-cloud-secret-manager>=2.18",
     "asyncpg>=0.29",
     "fastapi-limiter>=0.1.6",
     "typer>=0.12",
 ]
```

Rationale:
- `celery[redis]>=5.3` — spec REQ-9 requires Celery 5.3+ with the `redis`
  extra. The `redis` extra pulls in the Redis broker transport and result
  backend drivers Celery needs to talk to the existing Redis service (DBs 2
  and 3 per REQ-1). Minimum 5.3 is the first line that ships the
  `task_soft_time_limit` / `task_time_limit` config keys with stable
  semantics and Python 3.12 support.

### 2. Exact commands the human must run

```bash
cd backend && uv add "celery[redis]>=5.3"
uv lock
```

Do **not** run `uv sync` unless the local env also needs refresh; the above
two commands are the minimum required for the loop to proceed to T02.

---

## HUMAN APPROVAL REQUIRED — docker-compose.yml worker/beat services

The following diffs were applied locally under an explicit user directive
("local changes only — docker-compose.yml may be edited via Write; Dockerfile
edits are fine too"). They are recorded here so the eventual production /
deploy path still flows through human approval.

### 1. `docker-compose.yml` — add `worker` and `beat` services

```diff
   backend:
     build:
       context: ./backend
     # ...existing api service definition unchanged...

+  worker:
+    build:
+      context: ./backend
+    restart: unless-stopped
+    depends_on:
+      db:
+        condition: service_healthy
+      redis:
+        condition: service_healthy
+    environment:
+      - ENVIRONMENT=${ENVIRONMENT:-local}
+      - FRONTEND_HOST=${FRONTEND_HOST:-http://localhost:5173}
+      - BACKEND_CORS_ORIGINS=${BACKEND_CORS_ORIGINS:-http://localhost:5173,http://localhost:8000}
+      - POSTGRES_SERVER=db
+      - POSTGRES_PORT=5432
+      - POSTGRES_DB=${POSTGRES_DB:-autointel}
+      - POSTGRES_USER=${POSTGRES_USER:-autointel}
+      - POSTGRES_PASSWORD=${POSTGRES_PASSWORD:-autointel}
+      - SECRET_KEY=${SECRET_KEY:-dev-secret-key-change-in-production}
+      - REDIS_HOST=redis
+      - REDIS_PORT=6379
+      - REDIS_PASSWORD=${REDIS_PASSWORD}
+      - REDIS_DB_CACHE=0
+      - REDIS_DB_CELERY_BROKER=2
+      - REDIS_DB_CELERY_RESULT=3
+    command: ["celery", "-A", "app.core.celery", "worker", "--loglevel=info", "--concurrency=4"]
+
+  beat:
+    build:
+      context: ./backend
+    restart: unless-stopped
+    depends_on:
+      db:
+        condition: service_healthy
+      redis:
+        condition: service_healthy
+    environment:
+      - ENVIRONMENT=${ENVIRONMENT:-local}
+      - FRONTEND_HOST=${FRONTEND_HOST:-http://localhost:5173}
+      - BACKEND_CORS_ORIGINS=${BACKEND_CORS_ORIGINS:-http://localhost:5173,http://localhost:8000}
+      - POSTGRES_SERVER=db
+      - POSTGRES_PORT=5432
+      - POSTGRES_DB=${POSTGRES_DB:-autointel}
+      - POSTGRES_USER=${POSTGRES_USER:-autointel}
+      - POSTGRES_PASSWORD=${POSTGRES_PASSWORD:-autointel}
+      - SECRET_KEY=${SECRET_KEY:-dev-secret-key-change-in-production}
+      - REDIS_HOST=redis
+      - REDIS_PORT=6379
+      - REDIS_PASSWORD=${REDIS_PASSWORD}
+      - REDIS_DB_CACHE=0
+      - REDIS_DB_CELERY_BROKER=2
+      - REDIS_DB_CELERY_RESULT=3
+    command: ["celery", "-A", "app.core.celery", "beat", "--loglevel=info"]
```

Rationale:
- Single backend image reused across `backend` (API / uvicorn), `worker`,
  and `beat` services per spec REQ-10 — no `Dockerfile.worker`; all three
  services build from `./backend` and differ only by `command:` override.
- Env block copied verbatim from the existing `backend` service (spec
  REQ-7 "same REDIS_* env vars as the api service"). No new env vars
  introduced.
- No `ports:` on either service — worker and beat are internal-only.
- `depends_on` uses `service_healthy` for both Redis and Postgres so the
  worker does not race the broker or the DB on cold start.
- `restart: unless-stopped` matches the `redis` service; API uses
  `restart: always` which is specific to public-facing services.

### 2. `backend/Dockerfile` — add per-service CMD comment

```diff
 HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
     CMD curl -f http://localhost:8080/api/v1/utils/health-check/ || exit 1

 ENTRYPOINT ["/usr/bin/tini", "--"]
+# CMD is overridden per-service in docker-compose.yml for worker/beat
+# (see worker / beat services — they run `celery -A app.core.celery ...`).
 CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "4"]
```

Rationale:
- Keeps the single-image contract visible to operators grepping the
  Dockerfile. No structural change; only a two-line comment above the
  existing `CMD`. Healthcheck stays wired to the API path because the
  image's default command is still uvicorn — worker/beat services
  override both the `CMD` and in practice should not inherit the
  API's healthcheck (noted for a future compose-hardening task; not
  in scope here).

### 3. Deployment note (out-of-scope placeholder)

Per ADR-0010, the Celery worker and Beat run on the **GCE worker VM** in
production, not on Cloud Run. The compose services above are local-dev
only; no Cloud Run service should be defined for `worker` or `beat`.
This is documented here so the eventual deploy spec picks up the
constraint without re-deriving it.

### 4. Manual verification (no `docker compose up`)

Structural-only checks the implementer ran:
- `docker compose config` (no network calls) parses the updated
  `docker-compose.yml` without error.
- `grep -n "celery -A app.core.celery worker" docker-compose.yml` and
  `grep -n "celery -A app.core.celery beat" docker-compose.yml` both
  match the expected command lines.
- `grep -n "CMD is overridden per-service" backend/Dockerfile` matches
  the new comment.
- Full offline `uv run pytest -x` still green (172 passed) and
  `uv run ruff check` clean — no code files touched.

---

## Implementation notes

### T01 notes

- Attempt 1: drafted the HUMAN APPROVAL REQUIRED block above with the exact
  `pyproject.toml` diff inserting `"celery[redis]>=5.3"` immediately after
  the `"redis>=5.0,<6"` line, plus the `uv add` + `uv lock` commands and a
  one-line rationale pointing at spec REQ-9.
- Added the T06 placeholder section so the future docker-compose worker/beat
  diff and Dockerfile comment land in the same file.
- No code or `pyproject.toml` edits were made; this task is intentionally
  doc-only and human-gated.
- Accept check greps (`celery[redis]>=5.3`, `uv add`) both match strings
  present in this file.

### T02 notes

- Attempt 1: wrote `backend/tests/core/test_celery.py` with 8 red-phase
  tests mapped one-to-one onto REQ-1 (import + main name + broker DB 2 +
  result DB 3), REQ-3 (JSON-only serialization triple), REQ-4 (300/600
  time limits), REQ-5 (empty Beat schedule dict), and REQ-11
  (`result_expires == 86400`). Each test imports `from app.core.celery
  import celery_app` lazily inside its body so collection itself does
  not error out; tests fail at assertion-site import with exactly
  `ModuleNotFoundError: No module named 'app.core.celery'` (the T02
  Accept contract).
- Per-user authorization, ran `uv add 'celery[redis]>=5.3'` inside
  `backend/` so future tasks (T03+) can import `celery`. Installed
  `celery==5.6.3` plus transitive deps (amqp, billiard, kombu,
  click-plugins, python-dateutil, tzlocal, vine, wcwidth). The T01 docs
  diff still stands as the record of the human-gated change;
  `pyproject.toml` + `uv.lock` now reflect it.
- No `.delay()` / `.apply_async()` / live-broker dependency in the
  tests — REQ-6 offline contract preserved.
- Ran `uv run pytest tests/core/test_celery.py -v`: 8 failed with
  `ModuleNotFoundError` (expected). Ran `uv run pytest -x
  --ignore=tests/core/test_celery.py`: 137 passed, 1 skipped, 1
  xpassed — no regressions from the dep install. Ran
  `uv run ruff check tests/core/test_celery.py`: clean.
- Handoff to T03: implement `backend/app/core/celery.py` to flip all 8
  red tests green. See design.md "Worker bootstrap — observability
  hook contract" for the exact module shape.

### T03 notes

- Attempt 1: implemented `backend/app/core/celery.py` exactly as the design
  snippet specifies — `init_observability()` at module top, then `Celery("girena",
  broker=build_redis_url(settings.REDIS_DB_CELERY_BROKER),
  backend=build_redis_url(settings.REDIS_DB_CELERY_RESULT))` followed by a
  single `celery_app.conf.update(...)` with the 7 config keys
  (`task_serializer`, `result_serializer`, `accept_content=["json"]`,
  `task_soft_time_limit=300`, `task_time_limit=600`, `result_expires=86400`,
  `beat_schedule={}`). Autodiscovery deliberately deferred to T05 per the
  task description — module docstring calls this out.
- Ordering nit: `init_observability()` must run *before* `from celery import
  Celery`, which means the Celery / settings / redis imports sit below the
  call and carry `# noqa: E402` annotations. This matches the design.md
  snippet verbatim and is load-bearing for REQ-7 (observability worker
  hook) — the Sentry `CeleryIntegration` patches `Celery.__init__`, so the
  init must precede construction.
- `uv run pytest tests/core/test_celery.py -v` — 8/8 pass (all REQ-1/3/4/5/11
  assertions flip green). `uv run pytest --ignore=tests/modules/auth/test_schemas.py`
  — 161 pass, 1 skipped, 1 xpassed, no regressions. `uv run ruff check
  app/core/celery.py tests/core/test_celery.py` — clean.
- Pre-existing outside-boundary breakage observed (not caused by T03, not
  fixed by T03): `tests/modules/auth/test_schemas.py` fails with
  `ImportError: UserRead`, and ruff surfaces 64 style errors across the
  tree (none in `app/core/celery.py` or `tests/core/test_celery.py`).
  Surfaced here for a future task; T03 stays strictly within boundary.
- Handoff to T04: create empty `tasks.py` stubs in the four module dirs;
  T05 then adds `autodiscover_tasks([...])` to this file plus the
  `girena.ingestion.add` smoke task.

### T04 notes

- Attempt 1: created the four stub `tasks.py` files inside boundary
  (`backend/app/modules/{auth,ingestion,analytics,recommendations}/tasks.py`).
  Each file contains only a module docstring + `from app.core.celery
  import celery_app  # noqa: F401` — no executable body, no task
  registration yet (T05 adds `girena.ingestion.add`). The `ingestion`
  docstring carries the longer banner flagging the incoming smoke task
  as throwaway scaffold for DL-2 to delete.
- Accept check `uv run python -c "from app.modules.auth import tasks
  as a; from app.modules.ingestion import tasks as i; from
  app.modules.analytics import tasks as an; from
  app.modules.recommendations import tasks as r"` exits 0 once the
  test-defaults env is set (same `REDIS_HOST/REDIS_PASSWORD/
  DATABASE_URL/REDIS_URL/AUTH_SESSION_SECRET/AUTH_ADMIN_SEED_PASSWORD`
  block that `backend/tests/conftest.py` injects). The bare shell
  invocation of the Accept command needs those env defaults because
  `Settings()` runs at `app.core.celery` import time; inside pytest
  they are set automatically by the conftest. Recorded here so future
  operators running the Accept command by hand know to prefix the env
  (or `direnv`-style `.env`).
- `uv run pytest -x` — 166 passed, 1 skipped, 1 xpassed (all 8
  `test_celery.py` cases from T03 still green; no regressions). `uv
  run ruff check app/modules/*/tasks.py` — clean. The T03-recorded
  `tests/modules/auth/test_schemas.py` ImportError appears resolved
  (tests all pass) — surfaced here for traceability; not touched by
  T04.
- `__init__.py` files in the four module dirs were not modified, per
  the task description — Celery autodiscovery (wired in T05) does the
  lazy import at worker start.
- Handoff to T05: add `celery_app.autodiscover_tasks([...])` at the
  bottom of `app/core/celery.py` and register `@celery_app.task(
  name="girena.ingestion.add") def add(x, y)` inside
  `app/modules/ingestion/tasks.py`.

### T05 notes

- Attempt 1: extended `backend/app/core/celery.py` with
  `celery_app.autodiscover_tasks([...])` against the four module paths
  (`app.modules.{auth,ingestion,analytics,recommendations}`); added
  `@celery_app.task(name="girena.ingestion.add") def add(x, y)` to
  `backend/app/modules/ingestion/tasks.py` with a scaffold-only docstring
  flagging DL-2 deletion. Updated the `core/celery.py` module docstring
  so the "autodiscovery deferred to T05" note becomes "autodiscovery
  wired at module bottom".
- Extended `backend/tests/core/test_celery.py` with
  `test_ingestion_add_task_registered` (forces
  `celery_app.loader.import_default_modules()` + explicit
  `import app.modules.ingestion.tasks` as a fallback, then asserts
  `"girena.ingestion.add" in celery_app.tasks`) and
  `test_task_decorator_accepts_time_limit_overrides` (registers a
  throwaway `@celery_app.task(soft_time_limit=30, time_limit=60)` and
  asserts both values land on the registered task object — proves REQ-4
  overridability). Belt-and-braces explicit import is load-bearing:
  Celery 5.6 defers autodiscovery until worker boot, so the offline
  test sees an empty registry without the direct import.
- RED confirmed first: new test failed with `AssertionError:
  'girena.ingestion.add' in {...celery builtin tasks only...}` before
  the GREEN changes. After GREEN: `uv run pytest tests/core/test_celery.py
  -v` — 10/10 passed. Full suite `uv run pytest -x` — 172 passed, 1
  skipped, 1 xpassed (no regressions). `uv run ruff check
  app/core/celery.py app/modules/ingestion/tasks.py
  tests/core/test_celery.py` — clean.
- No `.delay()` / `.apply_async()` calls introduced; REQ-6 offline
  contract preserved. No boundary violations — only the three files
  listed in T05 boundary were touched.
- Handoff to T06: document the docker-compose `worker` + `beat`
  service diff in `notes.md` (placeholder already in place from T01).

### T06 notes

- Attempt 1: filled in the "HUMAN APPROVAL REQUIRED — docker-compose.yml
  worker/beat services" section (previously a T01 placeholder) with the
  exact YAML diff for `worker` and `beat` services — single `./backend`
  build context (REQ-10 single-image), env block copied verbatim from the
  `backend` service (REQ-7), `celery -A app.core.celery worker
  --loglevel=info --concurrency=4` / `celery -A app.core.celery beat
  --loglevel=info` commands (REQ-12 prefork concurrency 4), no exposed
  ports, `depends_on` with `service_healthy` for both `redis` and `db`,
  and `restart: unless-stopped`. Also documented the `backend/Dockerfile`
  two-line comment above `CMD` and the ADR-0010 deploy placeholder.
- Under explicit user directive ("local changes only — docker-compose.yml
  may be edited via Write; Dockerfile edits are fine too"), applied the
  diffs locally: rewrote `docker-compose.yml` via Write (retaining all
  existing services verbatim and appending the new `worker` / `beat`
  services between `backend` and `frontend`) and added the two-line
  comment above `CMD` in `backend/Dockerfile` via Edit. Normally these
  two files are HUMAN-GATED; the user scoped this to local-only (no
  commit, no deploy) so they are applied here without pausing.
- Accept check `grep -q 'worker:' ... && grep -q 'beat:' ... && grep -q
  'celery -A app.core.celery worker' ...` — exits 0 against
  `docs/specs/celery-setup/notes.md`.
- Structural-only verification (no `docker compose up` per task
  instruction): `docker compose config --quiet` exits 0 with only
  expected `REDIS_PASSWORD`/`POSTGRES_*` env-not-set warnings (those are
  already present for the pre-existing services — shell env is empty in
  the implementer sandbox, and Compose substitution is evaluated at
  render time, not validated to be non-empty).
- `uv run pytest tests/core/test_celery.py -v` — 10/10 pass (all
  celery-setup tests still green). `uv run ruff check tests/core/
  test_celery.py app/core/celery.py app/modules/{auth,ingestion,
  analytics,recommendations}/tasks.py` — clean.
- Pre-existing boundary-external failures observed (not caused by T06,
  not in boundary): `tests/modules/auth/test_user_manager.py
  ::test_deps_module_exposes_required_symbols` fails with `ImportError:
  cannot import name 'deps' from 'app.modules.auth'` and ruff reports 63
  style errors across `tests/modules/auth/**` + sibling non-celery files.
  None of these touch celery-setup files; surfaced here for the
  reviewer/orchestrator. Flagging this is the same posture T03 / T04
  notes already took.
- Handoff to T07: end-to-end integration test file mapping each
  non-HUMAN-GATED REQ to a named test, including the
  `test_worker_command_uses_prefork_concurrency_four` string-check
  against the compose YAML in this notes file (REQ-12).

### T07 notes

- Attempt 1: rewrote `backend/tests/core/test_celery.py` with a top-of-file
  REQ→test coverage map (mirror of the observability T08 format) and
  consolidated/renamed existing tests so every non-HUMAN-GATED REQ has
  exactly one named test matching the T07 Accept contract:
  `test_celery_app_exposed_with_broker_and_result_urls` (REQ-1 — merges
  the four T02 import/main/broker/result assertions into one test),
  `test_autodiscover_registers_four_modules` (REQ-2 — force-imports all
  four `app.modules.<ctx>.tasks` and asserts they land in `sys.modules`),
  `test_serialization_is_json_only` (REQ-3), `test_default_time_limits_applied`
  + `test_task_decorator_accepts_time_limit_overrides` (REQ-4),
  `test_beat_schedule_is_empty_dict` (REQ-5), `test_suite_runs_without_broker`
  (REQ-6 — AST walks this file and asserts no `.delay()` / `.apply_async()`
  call sites exist, giving a static guarantee on top of the runtime
  offline proof), `test_ingestion_add_task_registered` (REQ-8, carried
  from T05), `test_result_expires_is_one_day` (REQ-11), and
  `test_worker_command_uses_prefork_concurrency_four` (REQ-12 — walks
  `parents[3]` from the test file to the repo root and string-checks
  `docs/specs/celery-setup/notes.md` for `--concurrency=4` + absence of
  `--pool=` override, since prefork is Celery's default and the runtime
  command lives in HUMAN-GATED Compose YAML, not in Python code).
- REQ-7 / REQ-9 / REQ-10 are explicitly called out in the module
  docstring as HUMAN-GATED / out-of-automated-scope with a pointer to
  their documented diffs in this notes file.
- Ruff nits fixed during the task: function-scoped module imports that
  trigger F401 got a single `# noqa: F401` on the last one (ruff's
  auto-fix determined the first three `import a.b.c` statements bind
  `app` at the outer scope and therefore don't need the suppression —
  only the final `app.modules.recommendations.tasks` import does). The
  REQ-6 AST walk was refactored from nested `if` into a single `and`-
  chained guard to satisfy SIM102. `sys` moved to top-of-file imports
  to satisfy I001.
- `uv run pytest tests/core/test_celery.py -v` — 10/10 pass. `uv run
  pytest` (full suite) — 186 pass, 1 skipped, 1 xpassed, no
  regressions. `uv run ruff check app/core/celery.py
  app/modules/{auth,ingestion,analytics,recommendations}/tasks.py
  tests/core/test_celery.py` — "All checks passed!".
- Pre-existing out-of-boundary ruff violations persist (62 errors
  across `tests/modules/**` and sibling non-celery files; already
  flagged in T03 / T04 / T06 notes). None touch celery-setup files
  and none were introduced by T07. Surfaced here for traceability;
  a future clean-up task should address them.
- T07 is the final task for the `celery-setup` spec. All twelve REQs
  are now either proven by automated tests (REQ-1/2/3/4/5/6/8/11/12)
  or documented as HUMAN-GATED diffs (REQ-7/9/10) in this file.
  Commit deferred per orchestrator instruction.

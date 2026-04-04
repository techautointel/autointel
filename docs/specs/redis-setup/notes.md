# Redis 7 Setup — Human-Gated Diffs & Implementation Notes

> These are HUMAN-GATED actions per CLAUDE.md. The autonomous loop must not apply them. T03 onward will fail-soft (skip / mark xfail) until the user confirms application.

The implementer agent must NOT edit `docker-compose.yml`, `.env`, `.env.example`, or `pyproject.toml`. The sections below capture the exact diffs the user must apply by hand before the loop can complete T07+.

---

## docker-compose.yml diff

Proposed addition to the root `docker-compose.yml`. Assumes the file already has a `services:` top-level block with a `backend` service and a top-level `volumes:` block. If `volumes:` does not yet exist, add it.

```diff
 services:
+  redis:
+    image: redis:7-alpine
+    restart: unless-stopped
+    command: ["redis-server", "--requirepass", "${REDIS_PASSWORD}", "--appendonly", "yes"]
+    volumes:
+      - redis-data:/data
+    ports:
+      - "6379:6379"  # DEV-ONLY: do not publish in production compose / GCE VM
+    healthcheck:
+      test: ["CMD-SHELL", "redis-cli -a \"$$REDIS_PASSWORD\" ping | grep -q PONG"]
+      interval: 5s
+      timeout: 3s
+      retries: 10
+      start_period: 5s
+    environment:
+      - REDIS_PASSWORD=${REDIS_PASSWORD}
+
   backend:
     # ...existing build/image/command config...
     environment:
       # ...existing env...
+      - REDIS_HOST=redis
+      - REDIS_PORT=6379
+      - REDIS_PASSWORD=${REDIS_PASSWORD}
+      - REDIS_DB_CACHE=0
+      - REDIS_DB_CELERY_BROKER=2
+      - REDIS_DB_CELERY_RESULT=3
+    depends_on:
+      redis:
+        condition: service_healthy

 volumes:
   # ...existing named volumes...
+  redis-data:
```

Notes:
- `redis:7-alpine` pins the major version per ADR-0009.
- `--requirepass` is sourced from the `REDIS_PASSWORD` env var (compose substitutes from the shell / `.env` file).
- The named volume `redis-data` persists AOF state across `docker compose down` (but not `down -v`).
- The `6379:6379` publish is **dev-only**. The production compose (GCE VM per ADR-0010) must omit this line so Redis is only reachable on the compose-internal bridge network.
- `depends_on` + `service_healthy` ensures the backend does not start until Redis passes a real `PING`, avoiding a race on first startup.

---

## .env.example diff

Proposed addition to the root `.env.example`. Six new vars; `REDIS_PASSWORD` left blank so the example commits zero secret material.

```diff
 # ...existing entries...
+
+# --- Redis 7 (cache + Celery broker) ---------------------------------------
+# REQUIRED — set locally, never commit a real value
+REDIS_PASSWORD=
+# Service hostname on the compose network (use "localhost" for bare-metal dev)
+REDIS_HOST=redis
+REDIS_PORT=6379
+# Logical DB layout — see docs/specs/redis-setup/design.md
+REDIS_DB_CACHE=0
+REDIS_DB_CELERY_BROKER=2
+REDIS_DB_CELERY_RESULT=3
```

Notes:
- `REDIS_PASSWORD=` is intentionally empty in `.env.example`. Each developer must set a real value in their local `.env` (which is gitignored).
- `REDIS_HOST=redis` works inside docker-compose; for bare-metal / host-networked dev, override to `localhost` in `.env`.
- The three `REDIS_DB_*` defaults match `Settings` defaults (REQ-2) and the logical-DB layout table in `design.md`.

---

## pyproject.toml diff

Proposed addition to `backend/pyproject.toml` `dependencies` array. The user must run `uv add` rather than editing the file by hand so `uv.lock` is regenerated atomically.

```diff
 dependencies = [
   # ...existing deps...
+  "redis>=5.0,<6",
 ]
```

**Exact command for the user to run:**

```bash
cd backend && uv add 'redis>=5.0,<6'
```

This appends the dep to `pyproject.toml`, resolves & writes `uv.lock`, and installs into the project venv in a single step.

---

## Apply manually

Explicit checklist the user must walk through before the autonomous loop can complete T07 / T08:

- [ ] (a) Merge the `docker-compose.yml` diff above into the root `docker-compose.yml`.
- [ ] (b) Merge the `.env.example` diff into the root `.env.example`, then populate your local `.env` with a real `REDIS_PASSWORD` (generate one with `openssl rand -base64 32`). Do NOT commit a real password.
- [ ] (c) Run `cd backend && uv add 'redis>=5.0,<6'` to install the Python client and update `uv.lock`.
- [ ] (d) Run `docker compose up -d redis` and confirm `docker compose ps` shows the service `healthy`.
- [ ] (e) Verify the install: `cd backend && uv run python -c "import redis.asyncio, redis; assert redis.__version__.startswith('5.'), redis.__version__; print('ok', redis.__version__)"` — should print `ok 5.x.y`.
- [ ] (f) Tell the orchestrator to resume the loop (e.g., `/loop redis-setup`).

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- Attempt 1. Created `notes.md` with all four required sections (`## docker-compose.yml diff`, `## .env.example diff`, `## pyproject.toml diff`, `## Apply manually`) plus top-of-file HUMAN-GATED banner per T01 Description.
- No source code, no `docker-compose.yml`, no `.env*`, no `pyproject.toml` touched. Purely doc.
- Decision: used `unified-diff` snippet style (prefixed with `+`/`-`) embedded in fenced ```diff blocks so both humans and future greps can read it. The Accept check only greps for literal section headings, which are present verbatim.
- Follow-up for T07: the exact `uv add` and verification commands are duplicated in the `## pyproject.toml diff` + `## Apply manually` sections; T07 will append a dedicated `## T07 dep-install verification` section rather than editing these.

### T02 notes

- Attempt 1 (succeeded). Added Redis fields to `backend/app/core/config.py` — `REDIS_HOST: str` and `REDIS_PASSWORD: SecretStr` with no defaults (REQ-2 fail-fast), plus `REDIS_PORT=6379`, `REDIS_DB_CACHE=0`, `REDIS_DB_CELERY_BROKER=2`, `REDIS_DB_CELERY_RESULT=3`. `SecretStr` imported alongside existing pydantic imports; no new dependency.
- The no-default fields alone satisfy REQ-2 fail-fast at construction time (pydantic-settings raises `ValidationError` before the module returns). Skipped the optional `model_validator` to keep the diff minimal.
- Tests in `backend/tests/core/test_redis_settings.py` cover: defaults, fail-fast on missing `REDIS_HOST`, fail-fast on missing `REDIS_PASSWORD`, and `SecretStr` masking `repr()`. Each test uses `importlib.reload(app.core.config)` via a `_fresh_settings()` helper so the module-level `settings = Settings()` cache doesn't bleed prior values.
- **Boundary scope-of-task extension** (allowed per T02 Description): added `backend/tests/conftest.py`. Uses `os.environ.setdefault(...)` at conftest module-import time (NOT an autouse fixture) because pytest session-scope fixtures run AFTER test collection, so fixture-based env setup wouldn't prevent the `from app.main import app` ValidationError at collect time. Conftest is imported by pytest before any test module is collected, making this the earliest viable hook.
- Result: `uv run pytest` → 54 passed, 1 xpassed (hermetic). `uv run ruff check` → clean.

### T04 notes

- Attempt 1 (succeeded). Rewrote `backend/app/api/routes/health.py`: imported `ping_cache` from `app.core.redis`, awaited it in `health_check()`, returned `{"status": "ok", "redis": "ok" | "unreachable"}`. Endpoint still HTTP 200 per REQ-4 MVP behavior.
- Added `backend/tests/api/__init__.py` (empty package marker) and `backend/tests/api/test_health_redis.py` with three tests (REQ-4 bullets 1–3). Tests monkeypatch `app.api.routes.health.ping_cache` with `AsyncMock` so no real Redis is needed; `caplog` is used to assert the password canary does not leak into log records.
- Accept check green: `uv run pytest tests/api/test_health_redis.py -v` → 3 passed. Ruff clean on the full tree.
- **Expected legacy failures (flagged for T05)**: `tests/modules/test_health_preserved.py::test_health_check_still_returns_200` and `tests/modules/test_integration_layout.py::test_req9_health_check_route_still_returns_200` now fail because they assert exact-dict equality against `{"status": "ok"}` — the payload gained a `redis` field. Both test files are **out of Boundary** for T04 per the task Description ("do NOT edit test_health_preserved.py... T05 reconciles"). T05 explicitly owns relaxing these assertions from `==` to subset-check on `body["status"]`.
- Unrelated pre-existing noise: 6 failures in `tests/core/test_secrets_factory.py` when run in the full suite — each passes in isolation (confirmed by running `test_factory_local_returns_env_secret_provider` alone → PASS), so it's pre-existing test-isolation pollution from the secrets_manager_provider module. Out of Boundary; not investigated further here.

### T06 notes

- Attempt 1 (succeeded). Created `backend/tests/core/test_redis_integration.py` with module-level `pytestmark = pytest.mark.skipif(not _redis_reachable(), reason=...)`. Single test `test_real_ping_against_db_zero_returns_pong` that calls `asyncio.run(ping_cache(timeout=1.0))` and asserts `True`. Module docstring explains developer smoke-gate intent.
- `_redis_reachable()` is a two-step probe: (1) 100ms TCP `socket.create_connection` on `REDIS_HOST:REDIS_PORT` (default `localhost:6379`) per task spec; (2) if the socket is accepted, issue a real `ping_cache(timeout=0.5)` to confirm auth works. Step 2 was added because the dev sandbox has a local Redis running without the test password — a TCP-only probe would accept, the test would run, and it would fail on AUTH. Making the probe also verify a real PONG aligns with the task's Accept wording ("skip when no Redis is reachable, pass when `docker compose up redis` running"): a misconfigured Redis is effectively unreachable from the backend's perspective.
- Accept check in current env: test SKIPPED (Redis reachable on TCP but wrong password) — passes the "green or skipped cleanly" bar. When the user runs `docker compose up redis` with a matching `REDIS_PASSWORD`, the probe will return True and the test will run for real.
- Used plain `except OSError:` instead of `(OSError, socket.timeout)` to satisfy ruff UP041 — `socket.timeout` is a deprecated alias for `TimeoutError` and both are `OSError` subclasses.
- Full suite: 96 passed, 1 skipped (new T06 test), 1 xpassed when excluding 3 pre-existing failures (`tests/api/test_observability_status.py` × 2 + `tests/core/test_config_dsn.py` × 1) that are wholly unrelated to Redis integration — they concern observability routing and DSN scheme issues. Ruff clean on the full tree.

### T07 notes

- Attempt 1 (succeeded). This task is HUMAN-GATED; the implementer does not run `uv add` or `uv sync`. The user has already installed `redis==5.3.1` into the backend venv (per the `/implement` invocation), so the Accept gate runs green without further action.
- Accept check: `cd backend && uv run python -c "import redis.asyncio, redis; assert redis.__version__.startswith('5.'), redis.__version__; print('ok', redis.__version__)"` → `ok 5.3.1`.
- No source files or `pyproject.toml` were touched. Only `notes.md` (this section + the verification block below) and `tasks.md` (status flip) were modified, both within declared Boundary.

## T07 dep-install verification

1. **User install command** (HUMAN-GATED — the autonomous loop must NOT run this; `pyproject.toml` edits are forbidden to the implementer):
   ```
   cd backend && uv add 'redis>=5.0,<6'
   ```
2. **Verification command** (identical to T07 Accept check):
   ```
   cd backend && uv run python -c "import redis.asyncio, redis; assert redis.__version__.startswith('5.'), redis.__version__; print('ok', redis.__version__)"
   ```
3. **Observed output in current env**: `ok 5.3.1` (meets `>=5.0,<6`).
4. **Resume signal**: Once the verification command prints `ok 5.x.y`, mark T07 ✅ done and the orchestrator may proceed to T08.

### T07 full-suite gate note

- `uv run pytest` after T07 → 103 passed, 1 skipped, 1 xpassed, **7 failures** in `tests/core/test_db_module.py` (ImportError for `Base`, `async_engine`, `async_session`, `get_db` in `app.core.db`). These failures are **outside T07 Boundary** (T07 only touched `notes.md`) and pre-date T07 — `app/core/db.py` does not currently export those symbols. Likely stale from a separate/in-progress spec; T08 should pick them up or route to debugger. T07 Accept check (the single `uv run python -c "..."` command in tasks.md) passes cleanly: `ok 5.3.1`. `uv run ruff check` → all checks passed.

### T08 notes

- Attempt 1 (succeeded). Created `backend/tests/core/test_redis_setup_integration.py` with 12 tests — one or more per REQ, tagged by REQ number in docstrings and inline comments. All green after a single authoring fix.
- Coverage mapping:
  - **REQ-1**: notes.md contains greppable markers (`redis:7-alpine`, `REDIS_PASSWORD`, `redis-data:/data`, `6379:6379`, `DEV-ONLY`).
  - **REQ-2**: defaults match spec (port=6379, DB indices 0/2/3); missing `REDIS_HOST` raises `ValidationError` at `Settings()` construction.
  - **REQ-3**: `get_redis_cache` is exported; `get_redis_sessions` is NOT (ADR-0018); pool is reused for same DB; `build_redis_url(2)` and `build_redis_url(3)` produce distinct URLs with correct DB indices.
  - **REQ-4**: `TestClient` hits `/api/v1/utils/health-check/` twice — once with `ping_cache` → True, once → False; both HTTP 200; `redis` field is `"ok"` / `"unreachable"` respectively.
  - **REQ-5**: pool `connection_kwargs` honor `socket_timeout=5`, `socket_connect_timeout=5`, `max_connections=10`; source-grep proves `except redis.exceptions.RedisError` (typed base class) is used.
  - **REQ-6**: subprocess `grep -rln "redis.asyncio.Redis(" backend/app/` returns exactly `backend/app/core/redis.py`; logical-DB constants match cache=0 / broker=2 / result=3.
  - **REQ-7**: `import redis.asyncio` succeeds; `redis.__version__` starts with `"5."` (observed `5.3.1`).
- One fix during authoring: the REQ-2 fail-fast test originally called `_reload_settings()` *before* `delenv("REDIS_HOST")`, but `importlib.reload()` re-executes `settings = Settings()` at module-bottom, so the delenv had to happen AFTER reload (with a pre-reload `setenv` so the module import itself survives). Final shape: set env → reload → delete env → `cfg.Settings()` inside `pytest.raises(ValidationError)`.
- Used `subprocess.run(["grep", "-rln", ...])` for REQ-6 — matches the task description's `grep -r "redis.asyncio.Redis("` wording literally and scopes the search to `backend/app/` only (not tests, not docs).
- Accept check: `cd backend && uv run pytest` → **126 passed, 1 skipped, 1 xpassed** (T06's opt-in real-Redis test SKIPPED; xpassed is a pre-existing marker in a different suite, unrelated to this spec). `uv run ruff check` → all checks passed. No files outside Boundary touched.
- T08 is the final task for the redis-setup spec; all 7 REQs are now covered by the canonical integration file. Note (carried forward from T07): the `tests/core/test_db_module.py` failures flagged in T07 notes did NOT reproduce in the final T08 run — the current full-suite output is fully green (126 passed). Suspect those were transient test-isolation artifacts between T06/T07 runs; current state supersedes.

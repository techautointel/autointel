# Tasks: Redis 7 Setup (cache + Celery broker)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Draft HUMAN-GATED diffs in notes.md (compose / .env.example / pyproject)

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/redis-setup/notes.md`
- **Depends**: —
- **Accept**: `test -f docs/specs/redis-setup/notes.md && grep -q "docker-compose.yml diff" docs/specs/redis-setup/notes.md && grep -q "pyproject.toml diff" docs/specs/redis-setup/notes.md && grep -q ".env.example diff" docs/specs/redis-setup/notes.md` exits 0.
- **Description**:
  - This task is **doc-only**. The implementer MUST NOT edit `docker-compose.yml`, `.env`, `.env.example`, or `pyproject.toml` — those are HUMAN-GATED per CLAUDE.md.
  - Create `docs/specs/redis-setup/notes.md` with four sections:
    1. `## docker-compose.yml diff` — proposed unified-diff or before/after snippet adding a `redis` service: image `redis:7-alpine`, command sets `--requirepass ${REDIS_PASSWORD}`, named volume `redis-data:/data`, healthcheck `redis-cli -a ${REDIS_PASSWORD} ping`, dev-only port `"6379:6379"` with explicit inline comment `# DEV-ONLY: do not publish in production compose / GCE VM`, env wiring on the `backend` service (`REDIS_HOST=redis`, `REDIS_PORT=6379`, `REDIS_PASSWORD=${REDIS_PASSWORD}`, `REDIS_DB_CACHE=0`, `REDIS_DB_CELERY_BROKER=2`, `REDIS_DB_CELERY_RESULT=3`), and `depends_on: redis: { condition: service_healthy }` added to `backend`. Add `redis-data:` to the top-level `volumes:` block.
    2. `## .env.example diff` — proposed addition of the six new vars with documented defaults; `REDIS_PASSWORD` left blank with a `# REQUIRED — set locally, never commit a real value` comment.
    3. `## pyproject.toml diff` — proposed addition of `"redis>=5.0,<6"` to the `dependencies` array in `backend/pyproject.toml`, plus the exact `cd backend && uv add 'redis>=5.0,<6'` command for the user to run.
    4. `## Apply manually` — explicit checklist: (a) merge each diff, (b) populate `.env` with a real `REDIS_PASSWORD`, (c) run `cd backend && uv add 'redis>=5.0,<6'`, (d) run `docker compose up -d redis`, (e) tell the orchestrator to resume.
  - Add a top-of-file note: "These are HUMAN-GATED actions per CLAUDE.md. The autonomous loop must not apply them. T03 onward will fail-soft (skip / mark xfail) until the user confirms application."

## T02 — Add Redis env vars to Settings with fail-fast validation (REQ-2)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/config.py`
  - `backend/tests/core/__init__.py`
  - `backend/tests/core/test_redis_settings.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/core/test_redis_settings.py -v` — all green.
- **Description**:
  - Write the failing test first (TDD red): `test_redis_settings.py` covers REQ-2:
    1. `test_settings_loads_redis_defaults_when_required_vars_present` — uses `monkeypatch.setenv` for `REDIS_HOST=localhost`, `REDIS_PASSWORD=test`; constructs a fresh `Settings()` instance; asserts `REDIS_PORT == 6379`, `REDIS_DB_CACHE == 0`, `REDIS_DB_CELERY_BROKER == 2`, `REDIS_DB_CELERY_RESULT == 3`.
    2. `test_settings_fail_fast_when_redis_host_missing` — `monkeypatch.delenv("REDIS_HOST", raising=False)`; assert `Settings()` raises `pydantic.ValidationError` (or equivalent) at construction time, NOT on first attribute access.
    3. `test_settings_fail_fast_when_redis_password_missing` — symmetric.
    4. `test_settings_redis_password_not_in_repr` — assert `"test_password"` does not appear in `repr(settings)` after building with `REDIS_PASSWORD=test_password` (security: no log leakage; pydantic's `SecretStr` is the recommended path).
  - Extend `Settings` in `backend/app/core/config.py`:
    - Add `REDIS_HOST: str` and `REDIS_PASSWORD: SecretStr` (use `pydantic.SecretStr` to satisfy test 4) with **no default** — pydantic-settings then raises at construction when the env var is absent. Note: SecretStr is in pydantic core; no new dep.
    - Add `REDIS_PORT: int = 6379`, `REDIS_DB_CACHE: int = 0`, `REDIS_DB_CELERY_BROKER: int = 2`, `REDIS_DB_CELERY_RESULT: int = 3`.
    - Do NOT add a model_validator unless the no-default fields alone fail to enforce presence; keep the diff minimal.
  - Do NOT touch `.env`, `.env.example`, `docker-compose.yml`, `pyproject.toml` in this task.
  - Note: existing tests that import `Settings()` with no env may now fail — if they do, add a session-scoped autouse fixture in `backend/tests/conftest.py` that sets `REDIS_HOST=localhost` and `REDIS_PASSWORD=test` for the entire test run. Create the conftest if it does not exist; add the conftest path to this task's Boundary if you take that route (allowed scope-of-task extension; document the choice in T02 notes).

## T03 — Implement core/redis.py client factory + URL builder + ping helper (REQ-3, REQ-5)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/redis.py`
  - `backend/tests/core/test_redis.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/core/test_redis.py -v` — all green.
- **Description**:
  - Write the failing tests first (TDD red), all hermetic via `unittest.mock.AsyncMock` and monkeypatching `redis.asyncio.Redis` / `redis.asyncio.ConnectionPool`. At the top of the test file, guard the `redis` import with `pytest.importorskip("redis.asyncio", reason="redis dep not installed; complete T07 human-gate first")` so this task can run green even before the user installs the dep (assuming a stub exists in the venv) — if the import fails entirely, the test module is skipped and the accept-check passes vacuously. The integration gate in T08 catches any real install gap.
  - Cover (REQ-3 + REQ-5):
    1. `test_build_redis_url_includes_password_host_port_db` — `build_redis_url(0)` returns `redis://:test@localhost:6379/0` (URL-encoded password if it contains special chars).
    2. `test_get_redis_client_reuses_pool_per_db_index` — call `get_redis_client(0)` twice; assert both clients reference the same `ConnectionPool` instance (single-pool-per-DB guarantee).
    3. `test_get_redis_client_creates_distinct_pool_per_db_index` — `get_redis_client(0)` vs `get_redis_client(2)` use different pools.
    4. `test_get_redis_client_applies_socket_timeouts_and_max_connections` — introspect the constructed pool's `connection_kwargs`: `socket_timeout == 5`, `socket_connect_timeout == 5`, `max_connections == 10`.
    5. `test_redis_module_import_does_not_create_pools` — after `import app.core.redis`, the internal pool cache is empty until `get_redis_client(...)` is invoked.
    6. `test_ping_cache_returns_true_on_pong` — monkeypatch the cache client's `ping` to `AsyncMock(return_value=True)`; assert `await ping_cache() is True`.
    7. `test_ping_cache_returns_false_on_redis_error` — monkeypatch `ping` to raise `redis.exceptions.ConnectionError("boom")`; assert `False` and that the exception is logged at WARNING (use `caplog`) but does NOT propagate.
    8. `test_ping_cache_returns_false_on_timeout` — monkeypatch `ping` to `await asyncio.sleep(0.5)`; assert `await ping_cache(timeout=0.1) is False`.
  - Implement `backend/app/core/redis.py` with the symbols described in design.md "Create" section: module-level constants, lazy `_pools: dict[int, ConnectionPool]`, `build_redis_url(db)`, `get_redis_client(db)`, `get_redis_cache()` (FastAPI dependency yielding the cache client), `ping_cache(timeout=...)`. Use `app.core.logging.logger` for the WARNING-level error log in `ping_cache`. Read `settings.REDIS_PASSWORD.get_secret_value()` once when building the URL (do not log the result).
  - Do NOT touch the health-check route in this task (separate task).
  - Do NOT add a `get_redis_sessions()` symbol — sessions are out of scope per ADR-0018.
  - Do NOT modify `pyproject.toml`.

## T04 — Wire Redis ping into /api/v1/utils/health-check/ (REQ-4)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/api/routes/health.py`
  - `backend/tests/api/__init__.py`
  - `backend/tests/api/test_health_redis.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/api/test_health_redis.py -v` — all green.
- **Description**:
  - Write failing tests first (TDD red) covering REQ-4:
    1. `test_health_check_includes_redis_ok_when_pingable` — monkeypatch `app.core.redis.ping_cache` → `AsyncMock(return_value=True)`; `TestClient(app).get("/api/v1/utils/health-check/")`; assert HTTP 200 and `response.json() == {"status": "ok", "redis": "ok"}`.
    2. `test_health_check_reports_unreachable_when_ping_fails` — monkeypatch `ping_cache` → `AsyncMock(return_value=False)`; assert HTTP 200 and `response.json() == {"status": "ok", "redis": "unreachable"}`.
    3. `test_health_check_does_not_leak_redis_password` — set `REDIS_PASSWORD=super-secret-leak-canary`; trigger ping failure via monkeypatch; assert the literal `"super-secret-leak-canary"` is NOT in the response body or the captured log records (`caplog`).
  - Modify `backend/app/api/routes/health.py`: change `health_check()` to `async def`, await `ping_cache()` from `app.core.redis`, and return `{"status": "ok", "redis": "ok" if reachable else "unreachable"}`. Endpoint always returns HTTP 200 (REQ-4 MVP).
  - Confirm the legacy regression test (`backend/tests/modules/test_health_preserved.py` from `backend-modular-layout`) still passes — its assertion is `response.json() == {"status": "ok"}` which **will now fail** because the payload has a new `redis` field. That test file was written for the previous spec's contract; this spec's REQ-4 supersedes it.
    - **Action**: do NOT edit `test_health_preserved.py` (out of Boundary). Instead, document this contract change in T04 notes and flag for the orchestrator. The cleanest path forward is to relax that legacy test in a follow-up commit owned by this spec's T08 (its Boundary already includes integration coverage). This task notes the issue but does not resolve it.
  - The `test_integration_layout.py` from `backend-modular-layout` also asserts `response.json() == {"status": "ok"}` (REQ-9 of that spec). Same handling: flag in T04 notes; T08 reconciles.
  - Do NOT touch any file outside the Boundary in this task.

## T05 — Reconcile legacy health-check assertions with new payload shape

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/test_health_preserved.py`
  - `backend/tests/modules/test_integration_layout.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest tests/modules/test_health_preserved.py tests/modules/test_integration_layout.py -v` — green.
- **Description**:
  - The `backend-modular-layout` spec asserted exact equality `response.json() == {"status": "ok"}`. REQ-4 of THIS spec adds a `"redis"` field. The two contracts must be reconciled in favor of the newer one.
  - Update both legacy assertions from exact-dict equality to a subset check: `body = response.json(); assert body["status"] == "ok"` (drop the `== {...}` literal). Leave the rest of those test files untouched.
  - Add an inline comment at each changed line: `# Updated by redis-setup spec REQ-4: payload gained a "redis" field`.
  - This is a doc-style cleanup task — the production code path is already correct after T04; this just lets the legacy tests describe the new (broader) contract.
  - Do NOT modify any other file. Do NOT touch `app/` source. Do NOT add new tests.

## T06 — Opt-in real-Redis integration test (skip when Redis unreachable)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/core/test_redis_integration.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/core/test_redis_integration.py -v` — green (test is SKIPPED when no Redis is reachable, which is the default-CI state; PASSES when the developer has `docker compose up redis` running).
- **Description**:
  - Create `backend/tests/core/test_redis_integration.py`. Top-of-file: a small `_redis_reachable()` probe that opens a TCP socket to `os.environ.get("REDIS_HOST", "localhost"):6379` with a 100ms timeout. If the socket fails, define `pytestmark = pytest.mark.skipif(True, reason="Redis not reachable; set up via docker compose up redis")`.
  - Single test: `test_real_ping_against_db_zero_returns_pong` — calls `await ping_cache()` against the real instance; asserts `True`.
  - Document in the module docstring: "This test is the developer's smoke gate after `docker compose up redis`. It is intentionally skipped in default-CI runs to keep the suite hermetic and Redis-free."
  - Do NOT modify any other file.

## T07 — Surface dep-install gate to user, verify import succeeds (REQ-7)

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/redis-setup/notes.md` (append-only — add T07 verification section)
- **Depends**: T03
- **Accept**: `cd backend && uv run python -c "import redis.asyncio, redis; assert redis.__version__.startswith('5.'), redis.__version__; print('ok', redis.__version__)"` prints `ok 5.x.y`.
- **Description**:
  - This task is **HUMAN-GATED** per CLAUDE.md — the implementer must NOT execute `uv add` or `uv sync` on the user's behalf.
  - Append to `notes.md` a `## T07 dep-install verification` section with:
    1. The exact command for the user to run: `cd backend && uv add 'redis>=5.0,<6'`.
    2. The verification command (same as Accept above).
    3. A "Resume signal" line: "Once the verification command prints `ok 5.x.y`, mark T07 ✅ done and the orchestrator may proceed to T08."
  - The implementer marks this task `⬜ pending` and surfaces it to the orchestrator. The orchestrator is expected to pause the loop here and wait for the user to confirm. When the user has installed the dep and verified, the orchestrator (or user) flips this to `✅ done`.
  - If the orchestrator runs the Accept command and it succeeds without intervention (e.g., the user already installed the dep proactively), that is acceptable — mark ✅ done immediately.
  - Do NOT modify `pyproject.toml`. Do NOT modify any source file.

## T08 — End-to-end integration test covering all 7 REQs

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/core/test_redis_setup_integration.py`
- **Depends**: T02, T03, T04, T05, T06, T07
- **Accept**: `cd backend && uv run pytest && uv run ruff check` — full suite green and lint passes.
- **Description**:
  - Create `backend/tests/core/test_redis_setup_integration.py` — single canonical file that asserts every REQ in one place. Each test docstring tags the REQ it realizes.
  - REQ-1 (compose surface): assert `docs/specs/redis-setup/notes.md` exists and contains the strings `redis:7-alpine`, `REDIS_PASSWORD`, `redis-data:/data`, `6379:6379`, and the `DEV-ONLY` comment marker. (The actual `docker-compose.yml` is HUMAN-GATED; we verify the diff was authored, not applied.)
  - REQ-2 (env-var fail-fast): import `Settings` with all six Redis vars set; assert defaults match the spec; with `REDIS_HOST` removed, assert construction raises.
  - REQ-3 (single-pool client factory): import `app.core.redis`; assert `get_redis_cache` is exported, `get_redis_sessions` is NOT exported (`hasattr(redis_module, "get_redis_sessions") is False`); call `get_redis_client(0)` twice and assert pool reuse; call `build_redis_url(2)` and `build_redis_url(3)` and assert distinct URLs with the right DB indices.
  - REQ-4 (health-check exposes redis field): `TestClient(app).get("/api/v1/utils/health-check/")` returns 200 with a `redis` key whose value is in `{"ok", "unreachable"}`. Run twice — once with `ping_cache` monkeypatched to `True`, once to `False` — and assert both branches.
  - REQ-5 (typed error + timeouts + pool size): inspect the connection pool built for DB 0; assert `socket_timeout=5`, `socket_connect_timeout=5`, `max_connections=10`. Assert `redis.exceptions.RedisError` is the typed base class (importable, used in `ping_cache`'s except clause via grep on the source file).
  - REQ-6 (single client factory across envs): assert there is exactly one place in the codebase that constructs Redis clients (`grep -r "redis.asyncio.Redis(" backend/app/` returns only `backend/app/core/redis.py`). Assert the logical-DB layout constants `REDIS_DB_CACHE=0`, `REDIS_DB_CELERY_BROKER=2`, `REDIS_DB_CELERY_RESULT=3` are honored by `Settings()` defaults.
  - REQ-7 (dep gate): `import redis.asyncio` succeeds and `redis.__version__` is `>=5.0,<6` (parse with `packaging.version.Version` if available, otherwise simple `startswith("5.")` check).
  - Run `cd backend && uv run pytest` — full suite (including the legacy tests reconciled in T05) must be green.
  - Run `cd backend && uv run ruff check` — lint clean.
  - If anything is red, do NOT silently skip — fail loudly and let the orchestrator route to debugger.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- Attempt 1 (succeeded): added `REDIS_HOST: str`, `REDIS_PASSWORD: SecretStr` (no defaults → fail-fast at `Settings()` construction), plus `REDIS_PORT=6379`, `REDIS_DB_CACHE=0`, `REDIS_DB_CELERY_BROKER=2`, `REDIS_DB_CELERY_RESULT=3` with defaults. `SecretStr` import added alongside existing pydantic imports in `backend/app/core/config.py`.
- The no-default fields alone enforce REQ-2 fail-fast; no `model_validator` was needed. Kept the diff minimal.
- `backend/tests/core/test_redis_settings.py` covers all four REQ-2 bullets. `importlib.reload(app.core.config)` is used inside `_fresh_settings()` so each test sees the current monkeypatched env (the module-level `settings = Settings()` caches on first import).
- Added `backend/tests/conftest.py` with module-import-time `os.environ.setdefault(...)` for `REDIS_HOST=localhost` / `REDIS_PASSWORD=test`. Conftest autouse session-fixtures run AFTER collection, so they would not prevent `from app.main import app` collect-time failures — setting env at conftest module import is the earliest available hook. Boundary scope-of-task extension per task-02 description (allowed).
- Full suite result: `uv run pytest` → 54 passed, 1 xpassed. `uv run ruff check` → clean.
- Note: `tests/core/__init__.py` already existed (empty file) — no change needed.

### T03 notes

- Attempt 1 (succeeded). Created `backend/app/core/redis.py` with lazy `_pools: dict[int, ConnectionPool]`, `build_redis_url(db)`, `get_redis_client(db)`, `get_redis_cache()` async-generator FastAPI dep, and `ping_cache(timeout=...)`. Module constants `REDIS_MAX_CONNECTIONS=10`, `REDIS_SOCKET_TIMEOUT=5.0`, `REDIS_SOCKET_CONNECT_TIMEOUT=5.0`, `REDIS_HEALTHCHECK_TIMEOUT=0.25` per design.md.
- `ping_cache` wraps `client.ping()` in `asyncio.wait_for(...)` for per-call timeout; `TimeoutError` and `redis.exceptions.RedisError` are caught, logged at WARNING via `app.core.logging.logger`, and surface as `False` (no stack trace in the payload).
- `build_redis_url` URL-encodes the password via `urllib.parse.quote(..., safe="")` so special chars (`@`, `:`, `/`) do not break the authority.
- Tests use `asyncio.run()` directly rather than `pytest.mark.asyncio` since `pytest-asyncio` is not in the test deps; keeps T03 hermetic and dep-free. `fresh_redis_module` fixture reloads `app.core.config` + `app.core.redis` so `_pools` starts empty and env monkeypatches take effect.
- Followup not touched this task: T04 will wire `ping_cache()` into `/api/v1/utils/health-check/`.
- Pre-existing failures in `tests/core/test_secrets_manager_provider.py` (missing `SecretManagerProvider` attr + 4 ruff E501s) are unrelated — outside T03 Boundary and pre-date this task.

### T04 notes

- (empty)

### T05 notes

- Attempt 1 (succeeded). Relaxed the two legacy exact-dict assertions to subset checks (`body = response.json(); assert body["status"] == "ok"`) in `tests/modules/test_health_preserved.py` and in `test_req9_health_check_route_still_returns_200` inside `tests/modules/test_integration_layout.py`. Added the inline comment `# Updated by redis-setup spec REQ-4: payload gained a "redis" field` at each changed line per the task description.
- The second REQ-9 test in `test_integration_layout.py` (`test_req9_four_module_prefixes_present_alongside_health_route`) only asserted `status_code == 200`, not the payload shape, so it needed no change.
- Accept check (`pytest tests/modules/test_health_preserved.py tests/modules/test_integration_layout.py -v`) → 15 passed. Full `uv run pytest` → 88 passed, 1 xpassed. Ruff against the two touched files → clean. Pre-existing unused-`logging`-import ruff error in `tests/core/test_observability.py` is outside this task's Boundary and predates T05.

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty)

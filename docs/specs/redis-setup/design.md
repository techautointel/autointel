# Design: Redis 7 Setup (cache + Celery broker)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Stand up a single Redis 7 instance reachable from the backend via one shared async `redis-py` client per logical DB, configured exclusively through env vars so local-dev (docker-compose) and production (GCE VM per ADR-0010) flow through identical code paths. The implementer adds a new `backend/app/core/redis.py` module that owns (a) one `ConnectionPool` per logical DB, (b) a `get_redis_cache()` FastAPI dependency for DB 0, (c) URL builders the Celery wiring (ADR-0008 follow-up spec) consumes for DB 2 / DB 3, and (d) a tight ping helper used by the health-check route. No `get_redis_sessions()` is exported — sessions moved to Postgres per ADR-0018 and are owned by the `auth-foundation` spec. All destructive or environment-touching steps (`docker-compose.yml` edits, `.env.example` additions, `pyproject.toml` dep addition, `uv sync`) are surfaced as **HUMAN-GATED diffs** in `notes.md`; the implementer never executes `docker compose up`, never edits `.env`, and never runs `uv add`. The existing `backend-modular-layout` scaffold (`backend/app/core/` package, four module routers, preserved `/api/v1/utils/health-check/` route) is reused as-is — this spec only adds files, never restructures them. Tests rely on mocking `redis.asyncio.Redis` so the suite stays hermetic and does not require a running Redis instance; an opt-in integration test (skipped when `REDIS_HOST` is unset) provides smoke coverage when the developer actually runs `docker compose up`.

## Architecture

```mermaid
flowchart LR
    A[Client] -->|GET /api/v1/utils/health-check/| B[health route]
    B -->|PING DB 0, 250ms timeout| C[get_redis_cache dep]
    C --> D[ConnectionPool DB 0]
    D --> E[(Redis 7 :6379)]
    F[FastAPI route via Depends] --> C
    G[Celery app config] -->|build_redis_url DB 2/3| H[Celery broker/result client]
    H --> E
    I[Settings Redis* env vars] -.config.-> C
    I -.config.-> G
```

## File plan

### Create

- `backend/app/core/redis.py` — async Redis client factory. Exports:
  - module-level constants `REDIS_MAX_CONNECTIONS = 10`, `REDIS_SOCKET_TIMEOUT = 5.0`, `REDIS_SOCKET_CONNECT_TIMEOUT = 5.0`, `REDIS_HEALTHCHECK_TIMEOUT = 0.25`.
  - private cache for `ConnectionPool` instances keyed by logical DB index (one pool per DB per process).
  - `build_redis_url(db: int) -> str` — constructs `redis://:{password}@{host}:{port}/{db}` from settings. Used by Celery wiring (no FastAPI Depends needed).
  - `get_redis_client(db: int) -> redis.asyncio.Redis` — returns a client backed by the cached pool for `db`, configured with both socket timeouts and `max_connections`.
  - `async def get_redis_cache() -> AsyncIterator[redis.asyncio.Redis]` — FastAPI dependency yielding a client bound to `settings.REDIS_DB_CACHE` (DB 0). Closes the client on teardown but **not** the pool (pool persists for process lifetime).
  - `async def ping_cache(timeout: float = REDIS_HEALTHCHECK_TIMEOUT) -> bool` — issues `PING` against DB 0 with a per-call timeout; returns `True` on PONG, `False` on any `RedisError` or `asyncio.TimeoutError` (logs at WARNING with no stack trace in payload).
  - module docstring states no module-import-time connection is opened (lazy pool creation on first `get_redis_client(db)` call).
- `backend/tests/core/__init__.py` — package marker.
- `backend/tests/core/test_redis.py` — unit tests for the factory + URL builder + pool reuse + timeout config + ping helper, all using `unittest.mock.AsyncMock` / `monkeypatch` against `redis.asyncio`. Marked hermetic — no real Redis required.
- `backend/tests/core/test_redis_integration.py` — opt-in integration test: `pytest.mark.skipif` when `REDIS_HOST` env var is absent or unreachable, otherwise actually pings DB 0. Used by the developer after `docker compose up`; skipped in default CI loop runs.
- `backend/tests/api/__init__.py` — package marker (if not already present).
- `backend/tests/api/test_health_redis.py` — TestClient assertion for REQ-4: `GET /api/v1/utils/health-check/` returns `{"status": "ok", "redis": "ok" | "unreachable"}` (uses monkeypatch to swap `ping_cache`).

### Modify

- `backend/app/core/config.py` — extend `Settings` with:
  - `REDIS_HOST: str` (no default — fail-fast required value)
  - `REDIS_PORT: int = 6379`
  - `REDIS_PASSWORD: str` (no default — fail-fast required value)
  - `REDIS_DB_CACHE: int = 0`
  - `REDIS_DB_CELERY_BROKER: int = 2`
  - `REDIS_DB_CELERY_RESULT: int = 3`
  - One `model_validator` extension that ensures `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD` are non-empty (the no-default fields enforce presence; the validator adds an explicit error message). REQ-2 acceptance: missing values must raise at startup, not on first request.
  - Note: pydantic-settings reads from `../.env` per existing `model_config`; for tests a `monkeypatch.setenv` strategy applies.
- `backend/app/api/routes/health.py` — extend the `health_check()` async handler to call `await ping_cache()` and include `"redis": "ok" | "unreachable"` in the returned dict alongside the existing `"status": "ok"` field. Endpoint always returns HTTP 200 (REQ-4 MVP behavior).
- `docs/specs/redis-setup/notes.md` — **created in T01** as the home for human-gated diffs. Contains:
  - Section 1: proposed `docker-compose.yml` diff (add `redis` service, named volume, healthcheck, dev-only `6379:6379` port mapping with inline comment, env wiring in `backend` service for `REDIS_HOST`/`REDIS_PORT`/`REDIS_PASSWORD`/`REDIS_DB_*`, `depends_on: redis: { condition: service_healthy }`).
  - Section 2: proposed `.env.example` diff adding the six new vars with documented defaults (`REDIS_PASSWORD` left blank with a `# REQUIRED — set locally, never commit a real value` comment).
  - Section 3: proposed `pyproject.toml` diff adding `"redis>=5.0,<6"` to `dependencies`.
  - Section 4: explicit "Apply manually" checklist for the user.
- `docs/progress.md` — appended by orchestrator (out of scope for implementer; named here for traceability).

### Out of scope (tracked, not modified)

- `docker-compose.yml` (root) — diff drafted in `notes.md`; user applies manually (HUMAN-GATED per CLAUDE.md).
- `.env.example` (root) — diff drafted in `notes.md`; user applies manually (env edits are forbidden territory; only `.env.example` is permissible, but to keep all human-gated changes in one place we surface the `.env.example` diff in `notes.md` first and let the user merge it).
- `pyproject.toml` — diff drafted in `notes.md`; user runs `uv add 'redis>=5.0,<6'` manually (HUMAN-GATED per CLAUDE.md).
- `.env` — never touched.
- Celery app config — out of scope; this spec only exposes `build_redis_url` for the future Celery spec.
- Frontend — no changes; OpenAPI schema for `/utils/health-check/` gains a new `redis` field. Regeneration is automatic on the next `make generate-client`.

## Data model

None at the persistence layer. Pure infrastructure / runtime config additions to `Settings`:

| Setting | Type | Default | Required at startup | Source |
|---|---|---|---|---|
| `REDIS_HOST` | `str` | — | yes | env / Secret Manager (prod) |
| `REDIS_PORT` | `int` | `6379` | yes (with default) | env |
| `REDIS_PASSWORD` | `str` | — | yes | env / Secret Manager (prod) |
| `REDIS_DB_CACHE` | `int` | `0` | no | env |
| `REDIS_DB_CELERY_BROKER` | `int` | `2` | no | env |
| `REDIS_DB_CELERY_RESULT` | `int` | `3` | no | env |

Logical DB layout (REQ-6 cross-environment contract):

| DB index | Consumer | Owner spec |
|---|---|---|
| 0 | query-result cache | this spec exposes the client; cache keys / TTL belong to feature specs |
| 1 | reserved | future use; no env var declared |
| 2 | Celery broker | future Celery wiring spec (ADR-0008) |
| 3 | Celery result backend | future Celery wiring spec (ADR-0008) |

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/utils/health-check/` | — | HTTP 200 `{"status": "ok", "redis": "ok" \| "unreachable"}` | open |

OpenAPI delta auto-regenerates via `make generate-client`; the only schema change is the new `redis` string field in the health-check response. Frontend impact: nil unless a UI surface starts reading `redis` (out of scope here).

## Test strategy

- **Unit (hermetic, default-CI)** — `backend/tests/core/test_redis.py`:
  - `test_build_redis_url_includes_password_and_db_index` — REQ-3 URL contract.
  - `test_get_redis_client_reuses_pool_per_db_index` — calls `get_redis_client(0)` twice; asserts identical underlying `ConnectionPool` object (REQ-3 single-pool guarantee).
  - `test_get_redis_client_creates_distinct_pool_per_db` — `get_redis_client(0)` and `get_redis_client(2)` use different pools (REQ-3, REQ-6 logical-DB separation).
  - `test_get_redis_client_applies_socket_timeouts_and_max_connections` — inspects the constructed `ConnectionPool`'s `connection_kwargs` for `socket_timeout=5`, `socket_connect_timeout=5`, `max_connections=10` (REQ-5).
  - `test_ping_cache_returns_true_on_pong` — monkeypatch `redis.asyncio.Redis.ping` → `AsyncMock(return_value=True)`; asserts `await ping_cache() is True`.
  - `test_ping_cache_returns_false_on_redis_error` — monkeypatch `ping` → raises `redis.exceptions.ConnectionError`; asserts `False` and that no exception escapes (REQ-4 + REQ-5).
  - `test_ping_cache_returns_false_on_timeout` — monkeypatch `ping` → sleeps longer than 250ms; asserts `False` and that the timeout was honored.
  - `test_get_redis_cache_dependency_yields_db_zero_client` — exercises the FastAPI dependency in a `TestClient`-injected route and asserts the client's `connection_pool.connection_kwargs["db"] == 0` (or equivalent introspection).
  - `test_redis_module_import_does_not_open_connections` — REQ-3 lazy-pool guarantee: import the module, assert internal `_pools` cache is empty until `get_redis_client(...)` is called.
- **Config (hermetic)** — embedded inside `test_redis.py` or `test_health_redis.py`:
  - `test_settings_fail_fast_when_redis_host_missing` — uses `monkeypatch.delenv("REDIS_HOST")` + reload, asserts `Settings()` raises `pydantic.ValidationError` at construction (REQ-2).
  - `test_settings_fail_fast_when_redis_password_missing` — symmetric (REQ-2).
  - `test_settings_defaults_match_env_example` — asserts `REDIS_DB_CACHE=0`, `REDIS_DB_CELERY_BROKER=2`, `REDIS_DB_CELERY_RESULT=3` when only required vars are provided (REQ-2 acceptance bullet 2).
- **Integration (route-level, hermetic)** — `backend/tests/api/test_health_redis.py`:
  - `test_health_check_includes_redis_ok_when_pingable` — monkeypatch `app.core.redis.ping_cache` → `AsyncMock(return_value=True)`; assert response body is `{"status": "ok", "redis": "ok"}` and HTTP 200 (REQ-4).
  - `test_health_check_reports_unreachable_when_ping_fails` — monkeypatch `ping_cache` → `AsyncMock(return_value=False)`; assert `{"status": "ok", "redis": "unreachable"}` and still HTTP 200 (REQ-4 MVP behavior).
  - `test_existing_health_check_payload_keys_preserved` — regression on the legacy `{"status": "ok"}` field.
- **Integration (real Redis, opt-in)** — `backend/tests/core/test_redis_integration.py`:
  - `pytest.mark.skipif(not _redis_reachable(), reason="...")` guard.
  - `test_real_ping_against_db_zero` — actually issues `PING` against the configured Redis instance; asserts PONG.
  - Used by the developer after `docker compose up`; skipped in default `cd backend && uv run pytest` runs when no Redis is reachable.
- **Frontend**: nil — no new UI surface. OpenAPI delta auto-regenerates on next `make generate-client`.
- **E2E**: deferred — Redis is exercised end-to-end the moment the first cache-consumer feature spec lands (DB-1 et al.).

## Risks & rollback

- **Risk**: implementer edits `docker-compose.yml`, `.env`, or runs `uv add` directly.
  - **Mitigation**: T01 surfaces all three diffs in `notes.md`; tasks T02–T07 carry an explicit Boundary that excludes those files. The accept-checks for T02 / T07 explicitly skip when the dep / env var is absent so the loop stays green pre-human-gate.
- **Risk**: missing `REDIS_HOST` / `REDIS_PASSWORD` crashes the entire app at import time, including the test suite, before the user has applied the env diff.
  - **Mitigation**: tests inject env vars via `monkeypatch.setenv` + `Settings()` re-construction inside fixtures; the `app.main` module is imported only inside test functions (not at module top-level) so a missing var does not crash collection. Conftest sets sane test defaults if needed.
- **Risk**: `redis>=5.0,<6` not installed when `core/redis.py` is imported → `ImportError` cascades into every test.
  - **Mitigation**: T03 (the unit tests) uses a try/except around the import inside the test fixtures with a clear `pytest.skip("redis package not installed; complete T07 human-gate first")` message. T07's accept-check verifies the install ran. The integration test (T08) is the gate that everything is wired.
- **Risk**: pool leak — if the FastAPI dependency closes the underlying pool on each request, performance dies.
  - **Mitigation**: REQ-3 acceptance + the unit test `test_get_redis_client_reuses_pool_per_db_index` enforces single-pool-per-DB. The dependency closes the **client**, not the pool (the pool is held by a module-level dict).
- **Risk**: dev port `6379:6379` accidentally lands in production compose.
  - **Mitigation**: explicit inline comment in the diff; non-goal for this spec to author the production compose; risk surfaced to the deployment-time spec.
- **Risk**: health-check timeout (250ms) too tight on first cold connect.
  - **Mitigation**: redis-py opens the TCP connection lazily; the first `PING` after process start may take longer than steady-state. If observed flakes appear, bump to 500ms — single-line change behind `REDIS_HEALTHCHECK_TIMEOUT`. Documented in notes.md follow-ups.
- **Rollback**: `git revert` is safe — no migrations, no data, no destructive operations. The `notes.md` human-gated diffs are documentation only; if the user has not yet applied them, nothing in the runtime changed. If the user has applied the docker-compose diff, `docker compose stop redis && docker compose rm redis` reverts cleanly (the named volume persists data but is harmless when unused).

## Dependencies

Upstream specs that must be done first:
- `docs/specs/backend-modular-layout/spec.md` — provides the `backend/app/core/` package (✅ done).

Downstream specs that depend on this:
- The Celery wiring spec (ADR-0008 follow-up) — consumes `build_redis_url(db)`.
- All cache-consumer feature specs (DB-1…DB-6, QB-1) — consume `get_redis_cache()` as a FastAPI dependency.
- The `auth-foundation` spec is **not** a downstream consumer (sessions live in Postgres per ADR-0018).

## Decisions recorded

- ADR-0009 — Redis 7 adopted as cache + (originally) session store + Celery broker (primary source).
- ADR-0018 — sessions moved from Redis to Postgres (amends ADR-0009; removes the session consumer from this spec).
- ADR-0008 — Celery + Redis background jobs (broker/result consumer).
- ADR-0010 — Cloud Run + GCE VM placement (production Redis host).
- ADR-0016 — GCP Secret Manager (production secret source for `REDIS_PASSWORD`; out-of-scope here).

No new ADRs produced by this spec.

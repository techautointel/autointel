# Spec: Redis 7 Setup (cache + Celery broker)

> **Slug:** `redis-setup`  **Priority:** P0  **Source:** ADR-0009 (`docs/decisions/0009-adopt-redis-7-as-cache-and-session-store.md`), amended by ADR-0018 (sessions moved to Postgres)

## Summary

Stand up a single Redis 7 instance that serves two consumers: (1) a short-TTL query-result cache for expensive dashboard aggregations (per ADR-0009), and (2) the Celery broker + result backend (per ADR-0008). Session storage is **not** a consumer of this Redis instance — per ADR-0018, sessions moved to Postgres via `fastapi-users` `DatabaseStrategy`. This spec covers only the infrastructure wiring — Docker Compose service, env vars, a reusable async Redis client factory in `backend/app/core/redis.py`, and a health-check surface. Cache key conventions, invalidation strategies, and feature-level consumers are explicitly out of scope and picked up by later specs. In production Redis runs on the GCE worker VM (ADR-0010); locally it runs as a docker-compose service. The backend must behave identically in both environments — configuration flows through env vars only.

## Requirements (EARS-lite)

- **REQ-1**: WHEN the developer runs `docker compose up` in local dev, THE SYSTEM SHALL start a Redis 7 service with password auth, a named persistent volume, and a container-level healthcheck.
  - **Acceptance**:
    - `docker compose config` lists a service using image `redis:7-alpine` and declares a `healthcheck` using `redis-cli ping` (or equivalent) with `AUTH`.
    - The service declares a named volume mounted at `/data` so data survives `docker compose down` (not `down -v`).
    - Password is read from a compose env var (e.g. `REDIS_PASSWORD`) — no literal password in `docker-compose.yml`.
    - Dev compose publishes `6379:6379` to the host for `redis-cli` debugging with an explicit inline comment noting this is **dev-only** and must not be published in the production docker-compose config or on the GCE worker VM.
    - Docker Compose changes are surfaced as a **HUMAN-GATED diff** per CLAUDE.md; the implementer must not execute `docker compose up` on behalf of the user.

- **REQ-2**: WHEN the backend process starts, THE SYSTEM SHALL read Redis connection parameters from environment variables and fail fast on missing required values.
  - **Acceptance**:
    - The following vars are read: `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD`, `REDIS_DB_CACHE`, `REDIS_DB_CELERY_BROKER`, `REDIS_DB_CELERY_RESULT`.
    - Defaults documented in `.env.example`: `REDIS_HOST=redis`, `REDIS_PORT=6379`, `REDIS_DB_CACHE=0`, `REDIS_DB_CELERY_BROKER=2`, `REDIS_DB_CELERY_RESULT=3`. `REDIS_PASSWORD` has no default (must be set). DB index `1` is intentionally left free for future use (no env var declared).
    - Missing `REDIS_HOST`/`REDIS_PORT`/`REDIS_PASSWORD` raises a configuration error at startup (not on first request).
    - `.env` is **never** written or modified by the implementer; only `.env.example` is updated.

- **REQ-3**: WHEN backend code requests a Redis client for the cache DB, THE SYSTEM SHALL return a shared async `redis-py` client backed by a single connection pool.
  - **Acceptance**:
    - `backend/app/core/redis.py` exports `get_redis_cache()` usable as a FastAPI `Depends(...)` dependency. **No** `get_redis_sessions()` is exported (sessions live in Postgres per ADR-0018).
    - The cache logical DB has exactly one `ConnectionPool` instance for the lifetime of the process; repeated `Depends` calls do not create new pools.
    - The factory exposes helpers (or URL builders) that Celery can consume for the broker/result DBs (2 and 3). Celery uses its own Redis client constructed from the broker/result URLs — no FastAPI `Depends` layer is required for Celery's Redis connection.
    - Clients use `redis.asyncio` (async API of `redis-py` >=5.0,<6).
    - The factory is reusable by Celery wiring (ADR-0008) without re-duplicating pool or URL construction.

- **REQ-4**: WHEN `GET /api/v1/utils/health-check/` (or its documented sub-route) is called, THE SYSTEM SHALL include a Redis reachability field in the response payload.
  - **Acceptance**:
    - Response JSON contains a single-string field `"redis": "ok"` or `"redis": "unreachable"` (not a per-DB-index object).
    - Reachability is determined by issuing a `PING` against the cache DB (index 0) client with a short timeout (≤250 ms). If DB 0 responds, Redis is considered up.
    - If Redis is unreachable, the endpoint still returns HTTP 200 for MVP (log-and-report-unhealthy) with `"redis": "unreachable"`.
    - Redis errors during health-check are logged at WARNING level with no stack-trace leakage to the response body.

- **REQ-5**: WHEN a connection to Redis is lost mid-request, THE SYSTEM SHALL raise a typed error that upstream callers can distinguish from generic exceptions.
  - **Acceptance**:
    - Connection errors propagate as `redis.exceptions.RedisError` (or a thin wrapper) — not swallowed, not remapped to `Exception`.
    - The factory configures `socket_connect_timeout=5` seconds and `socket_timeout=5` seconds on every client it builds.
    - Each connection pool is constructed with `max_connections=10` (redis-py default at the time of writing). Value documented in `design.md` and tunable via a single constant in `core/redis.py`.
    - No automatic reconnect loop is implemented at this layer (redis-py handles pool-level reconnects natively).

- **REQ-6**: WHEN the backend runs in the deployed GCE VM environment (ADR-0010), THE SYSTEM SHALL connect to Redis using the same client factory and env-var contract as local dev.
  - **Acceptance**:
    - No code branches on environment name for Redis connection logic.
    - Only `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD` differ between environments; they come from GCP Secret Manager (ADR-0016) in production.
    - Docker Compose service and VM-hosted Redis share identical logical-DB layout (cache=0, celery-broker=2, celery-result=3; index 1 reserved).
    - Production compose (and the GCE VM systemd unit, if any) does **not** publish port 6379 to the host.

- **REQ-7**: WHEN `redis>=5.0,<6` is added as a runtime dependency, THE SYSTEM SHALL surface the dep addition as a human-gated action, not execute it silently.
  - **Acceptance**:
    - `pyproject.toml` diff adding `redis>=5.0,<6` is proposed and presented to the user.
    - The implementer does not run `uv add` / `uv sync` on behalf of the user.
    - Once installed by the user, `uv run python -c "import redis.asyncio; print(redis.__version__)"` prints a version `>=5.0,<6`.

## Non-goals

- **GCP Memorystore provisioning.** Deferred per ADR-0009; MVP uses docker-compose locally and Redis-on-VM in production.
- **TLS / `rediss://` connections.** Local dev does not need it; production TLS is deferred and will be revisited if required by a terraform-scaffold spec.
- **Session storage in Redis.** Removed from scope per ADR-0018. Sessions live in Postgres via `fastapi-users` `DatabaseStrategy`; the AUTH spec (`auth-foundation`) owns that plumbing, including its own `AUTH_SESSION_SECRET` env var.
- **Key-prefix conventions** (`cache:analytics:…`, etc.). Feature specs pick their own prefix (e.g., `cache:analytics:fleet-overview:<hash>`); the planner confirms the feature-level convention in each feature's `design.md`. No global helper centralized in `core/redis.py`.
- **Cache invalidation strategies** (TTL choices, flush-on-reimport hooks, etc.). Feature-level concern.
- **Eviction policy tuning** (`allkeys-lru` vs `noeviction`). Deferred to a deployment-time spec per ADR-0009.
- **Persistence mode tuning** (AOF vs RDB, `appendfsync` cadence). Deferred; local dev uses defaults, production tuning is a separate ops decision.
- **Rate limiting or pub/sub primitives** on top of Redis. Out of scope.
- **Memory sizing / `maxmemory`.** Deferred to deployment-time spec.
- **Celery wiring itself.** This spec only makes the broker/result-DB reachable; Celery app config belongs to the ADR-0008 follow-up spec.

## Constraints

- **Stack**: `redis>=5.0,<6` (async client); Docker image `redis:7-alpine`; FastAPI `Depends`-based factory for cache; Celery uses broker/result URLs directly. No `aioredis` (deprecated, merged into `redis-py`).
- **Boundary**: Backend code changes are confined to `backend/app/core/redis.py`, the health-check route module, `.env.example`, and `pyproject.toml`. Compose changes land in `docker-compose.yml` at repo root.
- **Dependency**: Relies on `backend-modular-layout` so that `backend/app/core/` exists as the target directory. If that scaffolding is not yet in place, this spec is blocked and the planner should surface it.
- **Security**:
  - `REDIS_PASSWORD` is never logged, never echoed to health-check responses, never written to `.env`.
  - In production, the password comes from GCP Secret Manager (ADR-0016).
  - Redis bind: host port `6379` published in **dev compose only**; production compose and GCE VM host must not publish the port.
- **Operational**:
  - Single connection pool per logical DB per process — no per-request pool creation.
  - `max_connections=10` per pool; `socket_connect_timeout=5s`, `socket_timeout=5s`.
  - Startup does not block on Redis availability (health-check reports unhealthy instead of crashing).
- **Human-gated actions** (implementer MUST surface, not execute): `docker-compose.yml` edits, `pyproject.toml` dep addition.

## Open questions

- [x] **RESOLVED 2026-04-24:** Health-check response shape uses a single string field `{"redis": "ok" | "unreachable"}` (not a per-DB-index object). The health check pings DB 0 (cache) only; if DB 0 responds, Redis is considered up. (Original: "does the existing `/api/v1/utils/health-check/` return a flat `{"status": "ok"}` or a structured object? Is there already an aggregate flag, and how should a degraded-Redis status affect it (HTTP 200 with `status: "degraded"` vs HTTP 503)? Requires inspecting the existing route before implementation.")
- [x] **RESOLVED 2026-04-24:** Key-prefix convention is deferred to feature specs. No global convention at this level; each feature spec picks its own prefix (e.g., `cache:analytics:fleet-overview:<hash>`). The planner confirms the chosen prefix in that feature's `design.md`. (Original: "`cache:analytics:fleet-overview:<hash>` vs terse `ft:ov:<hash>`, and whether to centralize prefix helpers in `core/redis.py` or leave to feature modules. Defer to `design.md` or per-feature specs.")
- [x] **RESOLVED 2026-04-24:** Connection pool size is `max_connections=10` (redis-py default). Tune later if observability indicates pressure. (Original: "redis-py default is `max_connections=50` on the async pool. Tune down (e.g. 10) for the Cloud Run instance footprint, or accept default? Planner/design decision.")
- [x] **RESOLVED 2026-04-24:** Socket timeouts are `socket_connect_timeout=5` seconds and `socket_timeout=5` seconds on every client built by the factory. (Original: "exact `socket_timeout` / `socket_connect_timeout` values (likely 1–3 s for app traffic, 250 ms for health-check). Decide in `design.md`.")
- [x] **RESOLVED 2026-04-24:** Session cookie signing key is **removed from this spec's scope** per ADR-0018 — sessions no longer live in Redis. The `auth-foundation` spec declares `AUTH_SESSION_SECRET` independently and this spec makes no assumption about its name. (Original: "ADR-0016 says GCP Secret Manager. This spec assumes that contract; confirm the env-var name the session layer will read (`SESSION_SECRET_KEY`?) so `.env.example` stays consistent across specs. Surfaced here; resolved by the AUTH-1 spec.")
- [x] **RESOLVED 2026-04-24:** Dev compose publishes `6379:6379` on the host with an explicit inline comment; production docker-compose config and the GCE worker VM do **not** publish the port. (Original: "should the dev compose publish `6379:6379` to the host for `redis-cli` debugging, or keep it container-network-only? User preference.")
- [x] **RESOLVED 2026-04-24:** Pin is `redis:7-alpine` for the Docker image and `redis>=5.0,<6` for the Python client. Matches stable 2026 releases. (Original: "ADR-0009 says 7.x but does not pin. Use `redis:7-alpine` (rolling) vs a pinned minor (e.g. `redis:7.4-alpine`)? Deployment ADR follow-up.")

## References

- `docs/scope.md` — contract scope
- `docs/features.md` — DB-1…DB-6 / QB-1 (cache consumers)
- `docs/decisions/0009-adopt-redis-7-as-cache-and-session-store.md` — primary source (original three-consumer design)
- `docs/decisions/0018-*.md` — **ADR-0018: session storage moved from Redis to Postgres** (amends ADR-0009; removes sessions consumer from this spec)
- ADR-0008 — Celery + Redis background jobs (broker/result consumer)
- ADR-0010 — Cloud Run + GCE VM placement (production Redis host)
- ADR-0016 — GCP Secret Manager (production secret source for `REDIS_PASSWORD`)
- `docs/specs/backend-modular-layout/spec.md` — provides `backend/app/core/` scaffold (dependency)
- `docs/specs/auth-foundation/spec.md` — owns session plumbing and `AUTH_SESSION_SECRET` (no longer this spec's concern)

## Change log

- 2026-04-24 — initial spec; 7 REQs, 7 open questions; depends on `backend-modular-layout`.
- 2026-04-24 — all 7 open questions resolved; session-store consumer removed per ADR-0018 (Redis now serves cache + Celery broker only, not sessions); spec ready for /plan.

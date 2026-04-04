# Design: Auth Foundation (Day-0 Login + Admin Provisioning)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Bolt `fastapi-users[sqlalchemy]>=13` onto the existing `modules/auth/` scaffold and route every auth primitive (login, logout, `/users/me`, password hashing, cookie transport, session persistence) through its first-class components rather than inventing bespoke code. Session tokens live in a SQLAlchemy-managed `session_tokens` table inheriting from `SQLAlchemyBaseAccessTokenTableUUID`, persisted to Postgres via `DatabaseStrategy` (ADR-0018). Rate limiting wraps the library's login route with `fastapi-limiter>=0.1.6` against the existing Redis cache (ADR-0009). The first admin is seeded by a Typer CLI (`python -m app.modules.auth.cli create-user --email X --superuser`) that reads the password from `AUTH_ADMIN_SEED_PASSWORD`. Because `sqlalchemy-setup` is in flight and its `Base` / `async_session` are not yet available, the task sequence front-loads everything that can be built against mocks (Pydantic schemas, CLI scaffold, settings extension, route-skeleton import checks, pyproject dep diff) so the loop can keep progressing while the human runs `uv sync` for the sqlalchemy-setup branch; DB-dependent work (User model, session_tokens model, UserManager/DatabaseStrategy wiring, real login/logout integration tests) is deferred to later tasks that hard-depend on `sqlalchemy-setup` being ✅ and on the human having applied `uv sync` for the auth dep diff. No feature introduces a dev-mode bypass — `ENV=dev` behaves identically to `ENV=prod` for auth (REQ-16). No Alembic migration is authored or executed here.

## Architecture

```mermaid
flowchart LR
    A[Client] -->|POST /auth/login<br/>form username+password| B[auth router]
    B -->|rate-limit dep| R[(Redis<br/>fastapi-limiter)]
    B -->|fastapi-users<br/>auth_backend| C[UserManager]
    C -->|verify hash bcrypt12| D[passlib CryptContext]
    C -->|insert row| E[(Postgres<br/>session_tokens)]
    B -->|Set-Cookie autointel_session<br/>HttpOnly SameSite=Lax| A

    A -.GET /users/me<br/>cookie.-> F[current_active_user dep]
    F -->|DatabaseStrategy.read_token| E
    F -->|row lookup| G[(Postgres users)]
    F -->|UserRead| A

    A -.POST /auth/logout<br/>cookie.-> H[CookieTransport.get_logout_response]
    H -->|DELETE row| E
    H -->|Set-Cookie empty+past expires| A

    CLI[CLI: create-user --email --superuser<br/>AUTH_ADMIN_SEED_PASSWORD env] -->|upsert| G
```

## File plan

### Create

- `backend/app/modules/auth/deps.py` — `get_user_db`, `get_access_token_db`, `get_user_manager`, `auth_backend`, `fastapi_users`, and the `current_active_user` dependency. Imports fastapi-users and `app.core.db.get_db` + `async_session`.
- `backend/app/modules/auth/manager.py` — `UserManager(BaseUserManager[User, UUID])` subclass emitting `auth.user_registered` / `auth.user_logged_in` structured log events via `app.core.logging.logger` (REQ-17). Reads `AUTH_SESSION_SECRET` from settings for reset/verification token secret (even though we don't expose those endpoints — fastapi-users requires values).
- `backend/app/modules/auth/password.py` — `get_password_hasher()` returning a `passlib.context.CryptContext` configured with `schemes=["bcrypt"]`, `bcrypt__default_rounds=<settings.AUTH_BCRYPT_ROUNDS>`. Honored by fastapi-users via `PasswordHelperProtocol` adapter.
- `backend/app/modules/auth/rate_limit.py` — `RateLimiter(times=5, seconds=60)` dependency factory + module-level `init_rate_limiter()` / `close_rate_limiter()` hooks bound to FastAPI lifespan. Uses `redis.asyncio` client to `ratelimit:` prefix, DB index 0.
- `backend/app/modules/auth/cli.py` — Typer (or argparse — see Decisions) entrypoint with a `create-user` command. Reads password from env var only; refuses to accept `--password` argv.
- `backend/tests/modules/auth/test_schemas.py` — unit tests for REQ-2 (UserRead/UserCreate/UserUpdate shapes, no `hashed_password` leak).
- `backend/tests/modules/auth/test_password_hasher.py` — unit tests for REQ-15 (default rounds=12, env override honored).
- `backend/tests/modules/auth/test_settings.py` — unit tests for REQ-9 (missing `AUTH_SESSION_SECRET` fails fast) and REQ-15 (AUTH_BCRYPT_ROUNDS default+override).
- `backend/tests/modules/auth/test_routes_skeleton.py` — asserts route paths are registered (`/auth/login`, `/auth/logout`, `/users/me`) without hitting DB — uses FastAPI's `app.routes` inspection.
- `backend/tests/modules/auth/test_user_model.py` — round-trip `User` row through an `async_db_session` fixture (REQ-1).
- `backend/tests/modules/auth/test_session_tokens_model.py` — asserts `SessionToken` table name, PK, FK, `expires_at` column (REQ-10).
- `backend/tests/modules/auth/test_login_logout.py` — integration tests for REQ-3/4/5/6/10 using `httpx.AsyncClient` against the app with DB fixture.
- `backend/tests/modules/auth/test_users_me.py` — integration tests for REQ-7/8 (valid cookie → 200, no cookie → 401, tampered cookie → 401).
- `backend/tests/modules/auth/test_rate_limit.py` — integration test for REQ-11 using a mocked `fastapi-limiter` backend (or fakeredis) so the test runs offline.
- `backend/tests/modules/auth/test_cli_create_user.py` — subprocess / Typer runner tests for REQ-12/13/14 (happy path, idempotent, missing password).
- `backend/tests/modules/auth/test_no_dev_bypass.py` — REQ-16: source-level grep + `ENV=dev` 401 assertion.
- `backend/tests/modules/auth/test_observability.py` — REQ-17: caplog captures `auth.user_registered` + `auth.user_logged_in` events, asserts no password / cookie value leaks.
- `backend/tests/modules/auth/test_integration_auth_foundation.py` — end-to-end covering all 17 REQs (final gate).
- `docs/specs/auth-foundation/notes.md` — HUMAN-GATED dep diff (T01), follow-ups (Celery Beat purge task for expired session_tokens), bcrypt-on-target-hardware latency measurement.

### Modify

- `backend/pyproject.toml` — **HUMAN-GATED**: add `fastapi-users[sqlalchemy]>=13`, `bcrypt>=4.1`, `fastapi-limiter>=0.1.6`, `redis>=5.0`, `typer>=0.12` (or confirm argparse path). Add `fakeredis>=2.23` to `[dependency-groups].dev`. Actual pyproject edit lands in a later task after the human runs `uv sync`. The diff is authored first in `notes.md`.
- `backend/app/core/config.py` — add three settings fields: `AUTH_SESSION_SECRET: str` (required, no default; pydantic fails fast if missing), `AUTH_BCRYPT_ROUNDS: int = 12`, `AUTH_ADMIN_SEED_PASSWORD: str | None = None`. Do **not** add a default for `AUTH_SESSION_SECRET` — REQ-9 mandates fail-fast.
- `backend/app/modules/auth/models.py` — define `User(SQLAlchemyBaseUserTableUUID, Base)` and `SessionToken(SQLAlchemyBaseAccessTokenTableUUID, Base)`. Depends on `sqlalchemy-setup` landing `Base`.
- `backend/app/modules/auth/schemas.py` — define `UserRead`, `UserCreate`, `UserUpdate` per fastapi-users conventions (REQ-2). `UserRead` must not expose `hashed_password`.
- `backend/app/modules/auth/services.py` — keep CQS markers; add no business logic (fastapi-users owns it).
- `backend/app/modules/auth/routes.py` — replace the heartbeat-only router with `fastapi_users.get_auth_router(auth_backend)` + `fastapi_users.get_users_router(UserRead, UserUpdate)` + rate-limit dependency bolted to `/auth/login`. Preserves `prefix="/auth"` for the auth router; the users router mounts at `prefix="/users"` (fastapi-users convention).
- `backend/app/api/main.py` — include the new `users_router` alongside the existing `auth_router`. One-line addition.
- `backend/app/main.py` — add `lifespan` (or on-startup hook) calling `init_rate_limiter()` / `close_rate_limiter()`. **Human-surface**: this touches the app factory; keep the change minimal and auditable.

## Data model

### `User` (SQLAlchemy)

```python
class User(SQLAlchemyBaseUserTableUUID, Base):
    # Inherits: id: UUID PK, email: str unique, hashed_password: str,
    #           is_active: bool=True, is_superuser: bool=False, is_verified: bool=False
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
```

### `SessionToken` (SQLAlchemy)

```python
class SessionToken(SQLAlchemyBaseAccessTokenTableUUID, Base):
    # Inherits: token: str PK, user_id: UUID FK->users.id, created_at: datetime
    # fastapi-users DatabaseStrategy computes expires_at from (created_at + lifetime_seconds)
    # when lifetime_seconds=604800 — matches cookie max_age.
    pass
```

### Pydantic schemas

- `UserRead(BaseUser[UUID])` — no `hashed_password`, includes `id`, `email`, `is_active`, `is_superuser`, `is_verified`, `created_at`.
- `UserCreate(BaseUserCreate)` — `email`, `password`, optional `is_superuser`.
- `UserUpdate(BaseUserUpdate)` — optional `email`, `password`, `is_active`, `is_superuser`.

### Settings additions (`app.core.config.Settings`)

```python
AUTH_SESSION_SECRET: str  # required, no default → fail-fast
AUTH_BCRYPT_ROUNDS: int = 12
AUTH_ADMIN_SEED_PASSWORD: str | None = None
SESSION_COOKIE_NAME: str = "autointel_session"
SESSION_LIFETIME_SECONDS: int = 604800  # 7 days
REDIS_URL: str = "redis://redis:6379/0"  # fastapi-limiter
```

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| POST | `/api/v1/auth/login` | form: `username`, `password` | 204 + `Set-Cookie: autointel_session=...` | open (rate-limited 5/60s/IP) |
| POST | `/api/v1/auth/logout` | cookie | 204 + `Set-Cookie: autointel_session=; expires=<past>` | cookie |
| GET | `/api/v1/users/me` | cookie | 200 + `UserRead` | cookie |
| PATCH | `/api/v1/users/me` | cookie + JSON | 200 + `UserRead` | cookie |

OpenAPI delta is auto-generated via fastapi-users' router factories; frontend client regenerates via `make generate-client`. The frontend spec will consume these endpoints — out of scope here.

## Test strategy

- **Unit** (fast, mockable, no DB / no Redis): schemas (REQ-2), password hasher config (REQ-15), settings fail-fast (REQ-9), route-path registration (REQ-3/7 skeleton checks via `app.routes` inspection), CLI argv/env parsing (REQ-12/14 — Typer's `CliRunner`).
- **Integration (DB)**: User model round-trip (REQ-1), SessionToken row lifecycle (REQ-10), end-to-end login → `/users/me` → logout (REQ-3/5/6/7/8), CLI idempotency (REQ-13). Uses the `async_db_session` fixture from `sqlalchemy-setup` (testcontainers Postgres 16 or `TEST_DATABASE_URL` fallback) + `httpx.AsyncClient(app=app)`.
- **Integration (Redis)**: rate-limit exhaustion test (REQ-11) uses `fakeredis.aioredis` via dependency-override of fastapi-limiter's Redis client so tests run offline.
- **Source-grep**: REQ-16 no-dev-bypass test greps `backend/app/` for forbidden patterns (`ENV == "dev"`, `DEBUG and ...`, `if settings.ENVIRONMENT ... return`).
- **Observability**: REQ-17 uses `caplog` at DEBUG level; asserts event names + `user_id` field; asserts no substring of the test password or cookie value appears in any captured record.
- **E2E**: out of scope — frontend spec owns the browser-level flow.

## Risks & rollback

- **Risk**: `sqlalchemy-setup` is in flight and still requires a `uv sync` for `asyncpg` + `testcontainers`. Tasks that need `Base` / `async_session` will fail if run before that spec is green.
  - **Mitigation**: hard-depend DB-tied tasks on `sqlalchemy-setup` being ✅; front-load mockable tasks (schemas, CLI, settings, pyproject diff) so the loop keeps making progress. The first auth task is doc-only (pyproject diff). Tests that need the DB fixture use `pytest.skip` with a clear message when the fixture isn't registered.
- **Risk**: `fastapi-users[sqlalchemy]>=13`, `bcrypt>=4.1`, `fastapi-limiter>=0.1.6`, `redis>=5.0`, `typer>=0.12`, `fakeredis>=2.23` are all **new** runtime/dev deps → HUMAN-GATED per CLAUDE.md.
  - **Mitigation**: T01 authors the diff in `notes.md`, surfaces "HUMAN: apply and run `uv sync`" to the orchestrator, never edits `pyproject.toml` itself. T02 edits `pyproject.toml` only after human confirmation.
- **Risk**: bcrypt cost 12 may exceed the <300ms p95 target on slow dev hardware.
  - **Mitigation**: measure on target hardware in a follow-up; `AUTH_BCRYPT_ROUNDS` env var lets ops tune without a code change (REQ-15).
- **Risk**: fastapi-users 13.x API may deviate from the spec's described shape (cookie transport constructor, `DatabaseStrategy` base class name). Per spec's "Scope discipline" constraint, the implementer defers to the library's actual API and records deviations in `design.md`.
  - **Mitigation**: observable acceptance criteria (cookie attributes, HTTP codes, DB row presence) remain authoritative; library-API deviations are acceptable.
- **Risk**: No Alembic migration is created here — `users` and `session_tokens` tables won't exist in a real DB until a downstream spec authors the migration. Integration tests against the `async_db_session` fixture work because the fixture does `Base.metadata.create_all` per `sqlalchemy-setup`'s design.
  - **Mitigation**: explicit non-goal; first downstream spec that needs the real tables will coordinate the HUMAN-GATED migration.
- **Risk**: `session_tokens` grows unbounded without a cleanup job — `DatabaseStrategy` deletes on read but not proactively.
  - **Mitigation**: flagged as a follow-up in `notes.md` + `celery-setup` backlog (spec non-goal explicitly notes this).
- **Rollback**: `git revert <commit>` per task. No alembic down-migration needed because no migration is authored here. Pyproject changes revert cleanly; human re-runs `uv sync`.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/backend-modular-layout/spec.md` — ✅ done (modules/auth/ exists).
- `docs/specs/sqlalchemy-setup/spec.md` — **hard dep** (must be ✅ before T05–T13 run). Provides `Base`, `async_engine`, `async_session`, `get_db`, and the `async_db_session` test fixture.
- `docs/specs/secrets-wiring/spec.md` — **soft dep** (env fallback acceptable per REQ-9 resolution).

## Decisions recorded

- **CLI framework**: Typer (already idiomatic for FastAPI projects; clean `CliRunner` for tests). If Typer is rejected during human review of the dep diff, fall back to `argparse` + a plain `__main__.py`. No new ADR needed.
- **Redis client**: `redis.asyncio` from the official `redis` package (v5+ ships asyncio natively; no separate `aioredis` dep needed).
- **Test Redis**: `fakeredis.aioredis` to keep rate-limit tests offline and deterministic.
- **No ADR needed** — all substantive decisions are already recorded in ADR-0007, ADR-0009, ADR-0014, ADR-0016, ADR-0018. This spec is pure execution of those ADRs.

# Tasks: Auth Foundation (Day-0 Login + Admin Provisioning)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **HUMAN-GATED** markers mean the agent MUST NOT run the referenced command — propose a diff, surface to orchestrator, wait.

Tasks T01–T04 and T06 are designed to run **in parallel with `sqlalchemy-setup` still in flight** (they do not touch `Base` / `async_session`). T05 and T07+ hard-depend on `sqlalchemy-setup` being ✅.

---

## T01 — Author HUMAN-GATED pyproject.toml dep diff in notes.md (REQ-1 scaffold, REQ-11, REQ-15)

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/auth-foundation/notes.md`
- **Depends**: —
- **Accept**: `docs/specs/auth-foundation/notes.md` exists and contains a `## T01 — Proposed pyproject.toml diff (HUMAN-GATED)` section with (a) a unified diff block adding `fastapi-users[sqlalchemy]>=13`, `bcrypt>=4.1`, `fastapi-limiter>=0.1.6`, `redis>=5.0`, `typer>=0.12` to `[project].dependencies` and `fakeredis>=2.23` to `[dependency-groups].dev`; (b) the exact `uv sync` command the human must run; (c) a checklist the orchestrator ticks once `uv sync` completes.
- **Description**:
  - Doc-only task. No code edits. No `pyproject.toml` edits — those happen in T02 after the human approves.
  - Capture the current `backend/pyproject.toml` contents in a "before" block for the diff.
  - Produce a clean unified-diff block the human can apply literally with `patch` or manual edit.
  - Surface the "HUMAN: apply diff and run `uv sync`" step to the orchestrator explicitly at the top of the section.
  - Add a `## Follow-ups` section capturing (a) Celery Beat purge of expired `session_tokens` rows (tracked in `celery-setup` backlog per spec non-goal); (b) bcrypt cost-12 latency measurement on target hardware (REQ-15 performance constraint); (c) Alembic migration for `users` + `session_tokens` — authored by whichever downstream spec first needs real persistence.
  - This task is the ONLY place pyproject changes are specified before human approval.

## T02 — Apply dep changes to pyproject.toml (REQ-1, REQ-11, REQ-15)

- **Status**: ✅ done
- **Boundary**:
  - `backend/pyproject.toml`
  - `backend/tests/modules/auth/__init__.py`
  - `backend/tests/modules/auth/test_pyproject_contract.py`
- **Depends**: T01 (and human confirmation that `uv sync` has been run after the diff is applied)
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_pyproject_contract.py -v` green. `grep fastapi-users backend/pyproject.toml` matches; `grep fastapi-limiter backend/pyproject.toml` matches; `grep bcrypt backend/pyproject.toml` matches; `grep fakeredis backend/pyproject.toml` matches in the dev group.
- **Description**:
  - Write failing test first: `test_pyproject_contract.py` uses `tomllib` to parse `backend/pyproject.toml` and asserts each of the five required additions is present with the pinned versions from T01's diff.
  - Apply T01's diff to `pyproject.toml`. Verbatim — no improvisation on pins.
  - **HUMAN-GATED prerequisite**: if `uv run pytest` complains about missing `fastapi_users` / `fastapi_limiter` / `bcrypt` / `typer` / `fakeredis` at import time, pause and surface "HUMAN: `uv sync` required" to orchestrator — do NOT run `uv sync` yourself.
  - Do NOT touch any `backend/app/` file in this task.

## T03 — Extend Settings with AUTH_SESSION_SECRET + AUTH_BCRYPT_ROUNDS + AUTH_ADMIN_SEED_PASSWORD (REQ-9, REQ-15)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/config.py`
  - `backend/tests/modules/auth/test_settings.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_settings.py -v` green.
- **Description**:
  - Write failing tests first (REQ-9, REQ-15 happy path):
    1. `AUTH_SESSION_SECRET` unset → `Settings()` raises `pydantic.ValidationError` (or equivalent fail-fast error) and the process would exit non-zero. Use `monkeypatch.delenv("AUTH_SESSION_SECRET", raising=False)` + `pytest.raises`.
    2. `AUTH_SESSION_SECRET=<any>` + default env → `Settings().AUTH_BCRYPT_ROUNDS == 12`.
    3. `AUTH_BCRYPT_ROUNDS=10` env → `Settings().AUTH_BCRYPT_ROUNDS == 10`.
    4. `AUTH_ADMIN_SEED_PASSWORD` is optional and defaults to `None`.
    5. `SESSION_COOKIE_NAME == "autointel_session"` and `SESSION_LIFETIME_SECONDS == 604800`.
    6. `REDIS_URL` has a sensible default (e.g. `redis://redis:6379/0`).
  - Add those six fields to `Settings` in `backend/app/core/config.py`. Keep `AUTH_SESSION_SECRET: str` with NO default (required). Do NOT commit any development default.
  - Do NOT touch any other file or validator in this task.

## T04 — Pydantic schemas: UserRead / UserCreate / UserUpdate (REQ-2)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/auth/schemas.py`
  - `backend/tests/modules/auth/test_schemas.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_schemas.py -v` green.
- **Description**:
  - Write failing tests first (REQ-2):
    1. `UserRead.model_fields` does NOT contain `hashed_password`.
    2. `UserRead.model_fields` contains `id`, `email`, `is_active`, `is_superuser`.
    3. `UserCreate.model_fields` contains `email` and `password`.
    4. `UserUpdate.model_fields` contains optional `password`, `email`, `is_active`, `is_superuser`.
    5. Importing `backend.app.modules.auth.schemas` has no side effects (no DB connection, no network).
  - Implement the three schemas in `schemas.py` inheriting from `fastapi_users.schemas.BaseUser[UUID]`, `BaseUserCreate`, `BaseUserUpdate`. Use `uuid.UUID` as the id type parameter.
  - Add `created_at: datetime` to `UserRead` (REQ-1 surfaces this in responses).
  - Do NOT import `app.core.db` or anything that requires `Base` — schemas must be importable while `sqlalchemy-setup` is still in flight.

## T05 — SQLAlchemy User + SessionToken models (REQ-1, REQ-10)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/auth/models.py`
  - `backend/tests/modules/auth/test_user_model.py`
  - `backend/tests/modules/auth/test_session_tokens_model.py`
- **Depends**: T04, **`sqlalchemy-setup` spec must be ✅** (provides `Base` + `async_db_session` fixture).
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_user_model.py tests/modules/auth/test_session_tokens_model.py -v` green.
- **Description**:
  - Write failing tests first:
    1. `test_user_model.py`: insert a `User` via `async_db_session` with all six REQ-1 fields (`id`, `email`, `hashed_password`, `is_active`, `is_superuser`, `created_at`), flush, SELECT, assert round-trip equality. Assert unique constraint on `email` (insert duplicate raises `IntegrityError`).
    2. `test_session_tokens_model.py`: assert `SessionToken.__tablename__ == "session_tokens"` (or fastapi-users' default — implementer confirms via library API and documents), `user_id` is a FK to `users.id`, `token` is the PK column, a `created_at` column exists. Insert+SELECT round-trip.
  - Implement `User(SQLAlchemyBaseUserTableUUID, Base)` and `SessionToken(SQLAlchemyBaseAccessTokenTableUUID, Base)` in `models.py`. Import `Base` from `app.core.db`.
  - Add `created_at: Mapped[datetime]` with `server_default=func.now()` to `User` (REQ-1 explicitly requires a timestamped column; fastapi-users' base table doesn't provide one).
  - Do NOT author any Alembic migration in this task (explicit non-goal).
  - Do NOT touch `routes.py`, `services.py`, or `deps.py` in this task.

## T06 — Password hasher + CLI skeleton (REQ-12 scaffold, REQ-14, REQ-15)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/auth/password.py`
  - `backend/app/modules/auth/cli.py`
  - `backend/tests/modules/auth/test_password_hasher.py`
  - `backend/tests/modules/auth/test_cli_scaffold.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_password_hasher.py tests/modules/auth/test_cli_scaffold.py -v` green.
- **Description**:
  - Write failing tests first:
    1. `test_password_hasher.py` (REQ-15): with `AUTH_BCRYPT_ROUNDS` unset, `get_password_hasher().schemes() == ("bcrypt",)` and the bcrypt `default_rounds` is `12`. With env `AUTH_BCRYPT_ROUNDS=10`, default is `10`. Hashing is deterministic in length (60 chars for bcrypt).
    2. `test_cli_scaffold.py` (REQ-14 happy path — the no-DB cases):
       - `typer.testing.CliRunner` invoking `create-user --email foo@bar.com --superuser` with `AUTH_ADMIN_SEED_PASSWORD` UNSET exits non-zero AND stderr contains a clear "AUTH_ADMIN_SEED_PASSWORD is required" message.
       - Invoking `create-user --email foo@bar.com --password secret` (i.e. password as argv) exits non-zero AND refuses to accept the `--password` flag (the CLI spec forbids passing it as argv).
       - Capture `sys.argv` via `CliRunner` — assert the password never appears in captured argv / output / stderr across any invocation.
  - Implement `password.py`: `get_password_hasher()` returning a `passlib.context.CryptContext(schemes=["bcrypt"], bcrypt__default_rounds=settings.AUTH_BCRYPT_ROUNDS)`.
  - Implement `cli.py` using Typer: expose a single `create-user` command accepting `--email`, `--superuser`/`--no-superuser`; read password from `os.environ["AUTH_ADMIN_SEED_PASSWORD"]` with a `typer.Abort()` + non-zero exit if missing; NO `--password` option exposed. Actual user creation (DB insert) is a TODO stub raising `NotImplementedError("wired in T10")` — T10 replaces it.
  - Do NOT import `app.core.db` or `models.py` in this task — CLI scaffold must be importable while `sqlalchemy-setup` is in flight.

## T07 — UserManager + auth_backend + fastapi-users wiring (REQ-17 scaffold)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/auth/manager.py`
  - `backend/app/modules/auth/deps.py`
  - `backend/tests/modules/auth/test_user_manager.py`
- **Depends**: T05, T06
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_user_manager.py -v` green.
- **Description**:
  - Write failing tests first:
    1. `from app.modules.auth.deps import fastapi_users, auth_backend, current_active_user, get_user_manager` succeeds.
    2. `auth_backend.name == "autointel_session"` (or whatever the implementer picks — document in test comment).
    3. `auth_backend.transport` is a `CookieTransport` with `cookie_name == "autointel_session"`, `cookie_max_age == 604800`, `cookie_httponly is True`, `cookie_samesite == "lax"`.
    4. `auth_backend.get_strategy()` returns a `DatabaseStrategy` with `lifetime_seconds == 604800`.
    5. Manager emits `auth.user_registered` log event (REQ-17): create a user via `UserManager.create(...)` inside the `async_db_session` fixture, assert `caplog` captured a record with event name `auth.user_registered` and a `user_id` field; assert the test password does NOT appear anywhere in captured records.
    6. `CookieTransport`'s `cookie_secure` attribute is `False` when `ENV=local`/`dev` and `True` when `ENV=production` (REQ-3). Parametrize the test over both values via `monkeypatch`.
  - Implement `manager.py`: `UserManager(UUIDIDMixin, BaseUserManager[User, UUID])` with `reset_password_token_secret = settings.AUTH_SESSION_SECRET`, `verification_token_secret = settings.AUTH_SESSION_SECRET`, and `on_after_register` / `on_after_login` hooks that call `logger.info("auth.user_registered", extra={"user_id": str(user.id)})` / `"auth.user_logged_in"`. NEVER log `hashed_password`, password, or cookie values.
  - Implement `deps.py`: `get_user_db`, `get_access_token_db` (via `SQLAlchemyUserDatabase` / `SQLAlchemyAccessTokenDatabase`), `get_user_manager`, `cookie_transport = CookieTransport(cookie_name=settings.SESSION_COOKIE_NAME, cookie_max_age=settings.SESSION_LIFETIME_SECONDS, cookie_httponly=True, cookie_samesite="lax", cookie_secure=(settings.ENVIRONMENT != "local"))`, `get_database_strategy`, `auth_backend = AuthenticationBackend(name=..., transport=cookie_transport, get_strategy=get_database_strategy)`, `fastapi_users = FastAPIUsers[User, UUID](get_user_manager, [auth_backend])`, `current_active_user = fastapi_users.current_user(active=True)`.
  - Do NOT import or wire rate-limiting here — that's T08.

## T08 — fastapi-limiter rate-limit wiring + login-route dependency (REQ-11)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/auth/rate_limit.py`
  - `backend/app/main.py`
  - `backend/tests/modules/auth/test_rate_limit_init.py`
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_rate_limit_init.py -v` green.
- **Description**:
  - Write failing tests first:
    1. `from app.modules.auth.rate_limit import login_rate_limiter, init_rate_limiter, close_rate_limiter` succeeds.
    2. Patching the `redis.asyncio.Redis.from_url` to a `fakeredis.aioredis.FakeRedis`, `await init_rate_limiter()` completes without raising; `await close_rate_limiter()` completes without raising.
    3. `login_rate_limiter` is a fastapi-limiter `RateLimiter` instance configured with `times=5, seconds=60`.
  - Implement `rate_limit.py`:
    - `login_rate_limiter = RateLimiter(times=5, seconds=60)` module-level.
    - `async def init_rate_limiter():` opens a `redis.asyncio.Redis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)` client and calls `await FastAPILimiter.init(redis_client, prefix="ratelimit")`.
    - `async def close_rate_limiter():` calls `await FastAPILimiter.close()` (idempotent).
  - Modify `backend/app/main.py`: add a `lifespan` async-context-manager (or `on_event("startup")`/`on_event("shutdown")` if simpler) that calls `init_rate_limiter()` on startup and `close_rate_limiter()` on shutdown. Keep the diff minimal and ruff-clean. **Surface this to orchestrator** — modifying `main.py` is reviewer-flagged per CLAUDE.md convention ("changes to CORS origins, auth, or Docker Compose services" — this is auth-adjacent).
  - Do NOT wire the `login_rate_limiter` into the auth router yet — T09 does that together with mounting the router.

## T09 — Wire auth + users routers with rate-limited login (REQ-3, REQ-4, REQ-5, REQ-6, REQ-7, REQ-8, REQ-11 route binding)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/auth/routes.py`
  - `backend/app/api/main.py`
  - `backend/tests/modules/auth/test_routes_skeleton.py`
- **Depends**: T08
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_routes_skeleton.py -v` green. `TestClient(app).get("/api/v1/auth/")` no longer returns the old heartbeat (route replaced); inspection of `app.routes` finds `/api/v1/auth/login`, `/api/v1/auth/logout`, `/api/v1/users/me`.
- **Description**:
  - Write failing tests first:
    1. `test_routes_skeleton.py` collects `app.routes` paths and asserts `/api/v1/auth/login`, `/api/v1/auth/logout`, `/api/v1/users/me` are all registered.
    2. The `/auth/login` route's dependency tree includes a `RateLimiter` dependency (inspect `route.dependant.dependencies` — assert any dep's call is the `login_rate_limiter` or matches by attribute `times == 5, seconds == 60`).
    3. Importing the module has no side effects (no DB, no Redis — fastapi-limiter's init happens only in lifespan).
  - Replace the heartbeat-only `routes.py` with:
    - `router = APIRouter(prefix="/auth", tags=["auth"])`
    - `router.include_router(fastapi_users.get_auth_router(auth_backend), dependencies=[Depends(login_rate_limiter)])` — applies rate limit to the login endpoint only. If fastapi-users mounts `/login` + `/logout` under the same sub-router and we need to apply rate-limit to login-only, use `router.post("/login", ...)` override or mount the auth router and attach `login_rate_limiter` to the login route by path filtering (implementer chooses the cleanest approach and documents in a code comment).
    - Export a second `users_router = fastapi_users.get_users_router(UserRead, UserUpdate)` with `prefix="/users"`, `tags=["users"]`.
  - Modify `backend/app/api/main.py`: add `api_router.include_router(users_router)` alongside the existing `auth_router` include. Remove the old heartbeat `/auth/` route (the `module_info` endpoint from the backend-modular-layout scaffold) — it's replaced by the real auth router. Note: this will cause `test_auth_router.py::test_auth_mount_point_returns_heartbeat` from the backend-modular-layout spec to fail; delete that one test OR mark it `xfail(reason="replaced by auth-foundation")` and document in task notes. Coordinate with orchestrator.
  - Do NOT run integration login/logout tests in this task — those are T11.

## T10 — Wire CLI create-user to real DB insert (REQ-12, REQ-13, REQ-14)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/auth/cli.py`
  - `backend/tests/modules/auth/test_cli_create_user.py`
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_cli_create_user.py -v` green.
- **Description**:
  - Write failing tests first (all use the `async_db_session` fixture + Typer's `CliRunner`):
    1. REQ-12 happy path: `AUTH_ADMIN_SEED_PASSWORD=Sup3rSecret!` + `create-user --email admin@example.com --superuser` exits 0. After: exactly one `User` row exists with `email=admin@example.com`, `is_superuser=True`, `is_active=True`, and the bcrypt-hashed password verifies.
    2. REQ-12 non-disclosure: neither the password nor the hash appears in stdout, stderr, or any captured log record.
    3. REQ-13 idempotent: running the same command twice results in exactly ONE `User` row, both invocations exit 0, the second invocation logs an `auth.user_seed_skipped` (or equivalent) message.
    4. REQ-14 missing password: same command with `AUTH_ADMIN_SEED_PASSWORD` unset exits non-zero and creates NO user (SELECT count == 0).
  - Replace the T06 `NotImplementedError` stub in `cli.py` with real logic: open an `async_session`, use `UserManager.create(UserCreate(email=..., password=..., is_superuser=...))` for REQ-12; catch the fastapi-users `UserAlreadyExists` exception for REQ-13 and log + exit 0.
  - Password must be consumed from env ONLY. Clear the env var from memory immediately after use (defensive — optional but recommended).
  - Do NOT modify `manager.py`, `deps.py`, or `routes.py` in this task.

## T11 — Integration tests: login / logout / /users/me happy + sad paths + session_tokens lifecycle (REQ-3, REQ-4, REQ-5, REQ-6, REQ-7, REQ-8, REQ-10)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/auth/test_login_logout.py`
  - `backend/tests/modules/auth/test_users_me.py`
- **Depends**: T09, T10
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_login_logout.py tests/modules/auth/test_users_me.py -v` green.
- **Description**:
  - Write failing tests first using `httpx.AsyncClient(app=app, base_url="http://test")` + the `async_db_session` fixture. Seed a user via the CLI (T10) or `UserManager.create` before each test.
  - REQ-3: POST `/api/v1/auth/login` with correct `username`+`password` form → success status (204 per fastapi-users default, or 200 — whichever the library emits). Assert `Set-Cookie: autointel_session=...` present with `HttpOnly` and `SameSite=Lax` attributes. Parametrize `ENVIRONMENT ∈ {"local", "production"}` and assert `Secure` presence only in production.
  - REQ-4: POST with unknown email AND POST with wrong password → identical HTTP 400 response body; no `Set-Cookie` header. Assert the bodies are byte-identical (no email-existence disclosure).
  - REQ-5 + REQ-10 (post-logout): log in, capture cookie + DB `session_tokens.token`; POST `/api/v1/auth/logout` with the cookie → success + `Set-Cookie: autointel_session=` with an empty value AND an `expires` attribute in the past. Confirm via DB that the matching `session_tokens` row no longer exists. Confirm that reusing the cookie on `/users/me` returns 401.
  - REQ-6: POST `/auth/logout` with NO cookie → 401; assert no DB writes.
  - REQ-7: GET `/api/v1/users/me` with valid cookie → 200 + `UserRead` payload matching the seeded user (`email`, `id`). Assert `hashed_password` is NOT in the response body.
  - REQ-8: GET `/users/me` with no cookie → 401; with tampered cookie (mutate one byte) → 401.
  - REQ-10 (during-login assertions): after a successful login, exactly one row exists in `session_tokens` with `user_id = <seeded user id>` and `expires_at ≈ now() + 604800s` (±5s tolerance). The login response's `Set-Cookie` includes `Max-Age=604800`.
  - REQ-10 (Redis isolation): use `unittest.mock.patch` on `redis.asyncio.Redis.from_url` or a spy on the `fakeredis` client; assert zero Redis calls are issued during login/logout (only rate-limit middleware touches Redis, and that's a separate test).
  - If fastapi-users 13.x's exact cookie attributes or response codes deviate, document the deviation in `notes.md` and adjust assertions — observable acceptance (cookie present, HTTP success/failure, DB row present/absent) is authoritative.

## T12 — Rate-limit integration test with fakeredis (REQ-11)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/auth/test_rate_limit.py`
  - `backend/tests/modules/auth/conftest.py`
- **Depends**: T11
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_rate_limit.py -v` green; no network calls, no real Redis needed.
- **Description**:
  - Write failing tests first:
    1. Override the app's rate-limit Redis client with `fakeredis.aioredis.FakeRedis()` via a FastAPI dependency override (or by monkeypatching `redis.asyncio.Redis.from_url` in a `conftest.py` fixture before app startup).
    2. Issue 5 rapid POST `/api/v1/auth/login` requests with invalid creds from simulated IP `X-Forwarded-For: 10.0.0.1` — all return 400. The 6th returns 429 with a `Retry-After` header.
    3. From a different IP `X-Forwarded-For: 10.0.0.2`, a single login attempt still succeeds/fails normally (isolation — the other IP's counter does not affect it).
    4. Inspect the fakeredis keyspace post-test — confirm at least one key matches `ratelimit:*` (shared counter verification).
  - Add a fixture in `backend/tests/modules/auth/conftest.py` that sets up `fakeredis.aioredis.FakeRedis`, patches `FastAPILimiter.redis`, and cleans up after.
  - Do NOT touch `rate_limit.py` — wiring already happened in T08.

## T13 — No-dev-bypass + observability tests (REQ-16, REQ-17)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/auth/test_no_dev_bypass.py`
  - `backend/tests/modules/auth/test_observability.py`
- **Depends**: T11
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_no_dev_bypass.py tests/modules/auth/test_observability.py -v` green.
- **Description**:
  - Write failing tests first:
    1. REQ-16 behavior: monkeypatch `ENVIRONMENT=local`, restart-app equivalent (fresh `TestClient`), GET `/api/v1/users/me` without a cookie → assert 401 (identical to production).
    2. REQ-16 source grep: walk `backend/app/modules/auth/**/*.py` + `backend/app/core/config.py`; apply regexes for forbidden patterns:
       - `r'ENVIRONMENT\s*==\s*["\']local["\']'` in any auth-bypass context
       - `r'if\s+settings\.ENVIRONMENT.*:\s*return'`
       - `r'DEBUG\s+and\s+'`
       - `r'#.*bypass'` (flag for review)
       Assert zero auth-bypass matches. (Regex hits in config/read paths are OK — the test specifically checks bypass patterns.)
    3. REQ-17: seed a user via CLI → capture `caplog` records → assert at least one record has `auth.user_registered` event name AND a `user_id` field. Login that user → assert `auth.user_logged_in` + `user_id` captured.
    4. REQ-17 PII: across all captured records (registration + login + `/users/me`), assert the raw password substring and the cookie value substring do NOT appear anywhere.
  - Do NOT modify any source file in this task — these are pure verification tests.

## T14 — End-to-end integration test covering all 17 REQs + lint gate

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/auth/test_integration_auth_foundation.py`
- **Depends**: T02, T03, T04, T05, T06, T07, T08, T09, T10, T11, T12, T13
- **Accept**: `cd backend && uv run pytest && uv run ruff check` — all tests green and lint passes.
- **Description**:
  - Single-file check hitting every REQ (summary assertions; the per-REQ tests in T04–T13 remain the primary gates):
    - REQ-1: round-trip a `User` row with all six fields.
    - REQ-2: `UserRead` excludes `hashed_password`; OpenAPI schema (via `app.openapi()`) for `/users/me` response does not reference `hashed_password`.
    - REQ-3: integration login → `Set-Cookie` attributes asserted.
    - REQ-4: unknown email + wrong password → identical 400 body.
    - REQ-5: logout → row gone, cookie cleared.
    - REQ-6: logout without cookie → 401.
    - REQ-7/8: `/users/me` with/without cookie → 200/401.
    - REQ-9: fresh `Settings()` with `AUTH_SESSION_SECRET` unset raises.
    - REQ-10: `session_tokens` row exists post-login with `expires_at ≈ now + 604800s`; cookie `Max-Age=604800`; zero Redis calls during login.
    - REQ-11: 6th login in 60s from same IP → 429; isolation + Redis key present.
    - REQ-12/13/14: CLI happy + idempotent + missing-password — rerun via `CliRunner`.
    - REQ-15: `CryptContext` default rounds = 12; env override to 10 honored.
    - REQ-16: `ENV=local` — `/users/me` unauthenticated → 401; source grep yields zero bypass hits.
    - REQ-17: `caplog` captures `auth.user_registered` + `auth.user_logged_in` with `user_id`; no password / cookie leak.
  - Run `cd backend && uv run ruff check` and fix any lint findings inside this file only. If ruff flags another module, surface to orchestrator — do not modify out-of-boundary code.
  - Confirm the entire `cd backend && uv run pytest` suite is green (no pre-existing regressions introduced by this spec).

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

### T08 notes
- (empty)

### T09 notes
- (empty)

### T10 notes
- (empty)

### T11 notes
- (empty)

### T12 notes
- (empty)

### T13 notes
- (empty)

### T14 notes
- (empty)

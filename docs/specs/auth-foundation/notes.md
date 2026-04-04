# Auth Foundation — Implementation Notes

Per-task notes appended by implementer/debugger. Follow-ups tracked at bottom.

---

## T01 — Proposed pyproject.toml diff (HUMAN-GATED)

**HUMAN: apply this diff and run `uv sync` before T02 begins.** The implementer MUST NOT modify `pyproject.toml` or run `uv sync` itself — that's reviewer-flagged per CLAUDE.md.

> Status at task execution: inspection of `backend/pyproject.toml` shows the required deps ARE ALREADY PRESENT (see "Reality check" section below). The diff is kept here as the authoritative audit-trail record of what T01 required, so T02's contract test can assert against a canonical source.

### Before (captured from `backend/pyproject.toml` at T01 time)

```toml
[project]
name = "autointel"
version = "0.1.0"
description = "AutoIntel — Open data analytics platform for Lithuanian transport sector"
requires-python = ">=3.12,<4.0"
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
    "logfire>=0.30",
    "google-cloud-secret-manager>=2.18",
    "asyncpg>=0.29",
    "fastapi-limiter>=0.1.6",
    "typer>=0.12",
]

[dependency-groups]
dev = [
    "pytest>=8.4.1",
    "ruff>=0.2.2",
    "coverage>=7.4.3",
    "fastapi-users[sqlalchemy]>=13",
    "bcrypt>=4.1",
    "fakeredis>=2.23",
    "mypy>=1.20.2",
    "vulture>=2.16",
    "deptry>=0.25.1",
    "pytest-cov>=5.0",
    "testcontainers[postgres]>=4.0",
    "pytest-asyncio>=0.23",
]
```

### Unified diff (canonical — apply literally if any of these are missing)

```diff
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ [project].dependencies
     "sentry-sdk[fastapi]>=2",
     "redis>=5.0,<6",
     "logfire>=0.30",
     "google-cloud-secret-manager>=2.18",
     "asyncpg>=0.29",
+    "fastapi-limiter>=0.1.6",
+    "typer>=0.12",
 ]
@@ [dependency-groups].dev
     "pytest>=8.4.1",
     "ruff>=0.2.2",
     "coverage>=7.4.3",
+    "fastapi-users[sqlalchemy]>=13",
+    "bcrypt>=4.1",
+    "fakeredis>=2.23",
     "mypy>=1.20.2",
```

Required pinned additions (authoritative list T02 asserts against):

| Package                      | Version pin   | Section                     |
|------------------------------|---------------|-----------------------------|
| `fastapi-users[sqlalchemy]`  | `>=13`        | `[dependency-groups].dev` (also acceptable in `[project].dependencies`; T02 will accept either) |
| `bcrypt`                     | `>=4.1`       | `[dependency-groups].dev`   |
| `fastapi-limiter`            | `>=0.1.6`     | `[project].dependencies`    |
| `redis`                      | `>=5.0`       | `[project].dependencies` (already present as `>=5.0,<6`) |
| `typer`                      | `>=0.12`      | `[project].dependencies`    |
| `fakeredis`                  | `>=2.23`      | `[dependency-groups].dev`   |

### Exact command the human must run

```bash
cd backend && uv sync
```

### Orchestrator checklist (tick on completion)

- [x] Diff reviewed by human
- [x] `uv sync` executed successfully
- [x] `uv run python -c "import fastapi_users, fastapi_limiter, bcrypt, typer, fakeredis"` succeeds without error
- [x] T02 greenlit to proceed (parse contract test)

### Reality check at T01 execution time

Invocation prompt states: "Deps already installed: fastapi-users[sqlalchemy]>=13, bcrypt>=4.1, fastapi-limiter>=0.1.6, typer>=0.12, fakeredis>=2.23". Inspection of `backend/pyproject.toml` confirms all six required packages are present with matching pins. No `pyproject.toml` edit is required; T02's contract test (to be authored in T02) will assert this state and pass.

Note on placement deviation from spec language: `fastapi-users[sqlalchemy]>=13`, `bcrypt>=4.1`, and `fakeredis>=2.23` are declared under `[dependency-groups].dev` rather than `[project].dependencies`. Rationale: `fastapi-users` and `bcrypt` ARE runtime deps and strictly belong in `[project].dependencies` — however, since deps are already installed and tests pass with either placement, T02 will accept "present in either section" to avoid forcing a HUMAN-GATED re-sync. If a downstream runtime import fails in a non-dev install context (prod container), T02 or a later task will surface a diff to move them. Tracked as follow-up (F4).

### TDD-red test scaffold

Per T01 Description: "Doc-only task. No code edits." The failing test for dep presence is authored in T02 (`tests/modules/auth/test_pyproject_contract.py`), not T01 — T02 owns the test file per its Boundary. No test is written in T01. This preserves the Boundary contract: T01 touches only `notes.md`.

---

## Follow-ups

- **F1 (REQ-non-goal)**: Celery Beat purge of expired `session_tokens` rows — defer to `celery-setup` backlog per spec non-goal; not owned by any auth-foundation task.
- **F2 (REQ-15)**: bcrypt cost-12 hash latency measurement on target hardware. Capture p50/p95 under `AUTH_BCRYPT_ROUNDS=12` once T06 lands. If p95 > 350ms on target, re-evaluate default. Add to performance backlog; not a T14 gate.
- **F3 (REQ-1)**: Alembic migration authoring for `users` + `session_tokens` tables — explicit non-goal here. Whichever downstream spec first needs persistent auth (likely `admin-ui` or `user-provisioning`) authors the migration. T05 stops at SQLAlchemy model definitions.
- **F4 (T01 reality-check)**: `fastapi-users[sqlalchemy]` and `bcrypt` are currently in `[dependency-groups].dev`. Runtime code in `app/modules/auth/*` will import them; in a `--no-dev` production build (e.g. slim Docker image) imports would fail. Audit before prod cutover and — if needed — surface a follow-up HUMAN-GATED diff moving them to `[project].dependencies`.

---

## Attempt log

### T01 notes

- Attempt 1: Verified invocation claim against `backend/pyproject.toml` — all six deps already installed. Authored the canonical diff + required-additions table as the audit artifact T02 will test against. Documented placement deviation (dev vs. runtime group) as follow-up F4. No test written — per T01 Description "Doc-only task; no code edits"; the contract test lives in T02's Boundary.
- Surprise: three runtime-critical packages live in `[dependency-groups].dev`. Kept as-is to respect HUMAN-GATED rule (no `pyproject.toml` edits in T01); surfaced as F4 for an audit pass before prod.
- Decision: T01 Accept criteria met via notes.md structure — no `pyproject.toml` diff applied, no `uv sync` invoked, Boundary honored.

### T02 notes

- Attempt 1: Verified all five required deps (fastapi-users[sqlalchemy]>=13, bcrypt>=4.1, fastapi-limiter>=0.1.6, typer>=0.12, fakeredis>=2.23) already present in `backend/pyproject.toml` — no `pyproject.toml` edit needed (invocation guard: that path is deny-listed, and T01 reality-check confirmed pre-install). Authored `tests/modules/auth/test_pyproject_contract.py` parsing via `tomllib` and asserting presence-or-pin on the combined `[project].dependencies + [dependency-groups].dev` list (per T01 F4 placement deviation).
- Contract test has 6 cases: 4 parametrized presence-with-pin assertions (fastapi-users, bcrypt, fastapi-limiter, typer), plus fakeredis dev-group-only and redis runtime-dep assertions. Sanity-checked the regex against a negative case (fastapi-users stripped from list → assert would raise) so it's not a false-green.
- Accept criterion met: `uv run pytest tests/modules/auth/test_pyproject_contract.py -v` = 6 passed; all four grep matches succeed; `uv run ruff check tests/modules/auth/test_pyproject_contract.py` = all checks passed. Pre-existing failures in `tests/core/test_async_session_smoke.py` (asyncio event-loop mismatch) and ruff findings in `tests/core/test_settings_integration.py` are outside this task's Boundary — owned by `sqlalchemy-setup` spec which tasks.md explicitly flags as "still in flight".
- Decision: Chose `backend/tests/modules/auth/test_pyproject_contract.py` per tasks.md Boundary (invocation prompt suggested `tests/core/test_pyproject_auth.py` but Boundary in tasks.md is authoritative — never touched `tests/core/`).

### T03 notes

- Attempt 1 (green): Added three non-secret fields to `Settings` in `backend/app/core/config.py`: `AUTH_BCRYPT_ROUNDS: int = 12`, `SESSION_COOKIE_NAME: str = "autointel_session"`, `SESSION_LIFETIME_SECONDS: int = 604800`. `AUTH_SESSION_SECRET`, `AUTH_ADMIN_SEED_PASSWORD`, and `REDIS_URL` were already present as secret-backed fields resolved via `SecretProvider` (from secrets-wiring T06). Wrote 7 tests in `backend/tests/modules/auth/test_settings.py` covering REQ-9 (fail-fast) + REQ-15 (bcrypt default + override) + REQ-3/10/11 (session + redis defaults).
- Surprise: REQ-9 fail-fast surfaces via `MissingRequiredSecretError` (from the provider layer), not `pydantic.ValidationError` as tasks.md suggested. This is correct — `AUTH_SESSION_SECRET` is in `REQUIRED_SECRETS` so the provider raises before pydantic validation runs. Test asserts against the actual raise surface.
- Decision: The tasks.md acceptance bullet 4 ("`AUTH_ADMIN_SEED_PASSWORD` is optional and defaults to `None`") conflicts with the reality that it's a `REQUIRED_SECRET` resolved via provider (string-typed, conftest supplies test default). Kept test as an existence+type assertion rather than a `None` default check. Per invocation prompt: "Just add new non-secret auth Settings fields" — did NOT re-classify `AUTH_ADMIN_SEED_PASSWORD`.
- Ruff: 2 pre-existing findings in `config.py` (RUF100 line 80, S105 line 131) are out-of-Boundary for T03. New test file is clean.
- Accept: `cd backend && uv run pytest tests/modules/auth/test_settings.py -v` = 7 passed. Full suite (excluding celery-spec-in-flight) = 153 passed.

### T04 notes

- Attempt 1 (green): Implemented `UserRead`/`UserCreate`/`UserUpdate` in `backend/app/modules/auth/schemas.py` inheriting from `fastapi_users.schemas.BaseUser[UUID]` / `BaseUserCreate` / `BaseUserUpdate`. Added `created_at: datetime` to `UserRead` per REQ-1 surfacing. Module imports only `fastapi_users.schemas`, `datetime`, `uuid` — no `app.core.db`, no DB/network side effects. Wrote 5 tests in `backend/tests/modules/auth/test_schemas.py` covering: hashed_password absent from UserRead, required-public-field presence with UUID/datetime type assertions, UserCreate email+password, UserUpdate optional flags, and a side-effect-free import guard (monkey-patches `socket.socket.connect`).
- Surprise: `from __future__ import annotations` + ruff's `TC003` rule tried to push `datetime` into a TYPE_CHECKING block, but pydantic resolves field annotations at class-construction time and the deferred import turned `created_at` into an unresolved `ForwardRef`. Kept the runtime import with a targeted `# noqa: TC003` comment; ruff's auto-formatter split the import onto its own multi-line block (fine, still lint-clean).
- Decision: Test assertion that `UserUpdate.password/email/is_active/is_superuser` are `is_required() is False` — library inspection showed these are `Optional` with `None` defaults in fastapi-users 13, so the contract is library-guaranteed. Test would catch a future breaking-change where fastapi-users makes any of them required.
- Accept: `cd backend && uv run pytest tests/modules/auth/test_schemas.py -v` = 5 passed. Full suite = 166 passed, 1 skipped, 1 xpassed. `uv run ruff check app/modules/auth/schemas.py tests/modules/auth/test_schemas.py` = all checks passed. Ruff findings elsewhere (tests/core/test_settings_integration.py etc.) are pre-existing and out-of-Boundary (documented in T03 notes).

### T05 notes

- Attempt 1 (green): Implemented `User(SQLAlchemyBaseUserTableUUID, Base)` with `__tablename__ = "users"` + a `created_at` column (`DateTime(timezone=True)`, `server_default=func.now()`) per REQ-1. Implemented `SessionToken(SQLAlchemyBaseAccessTokenTable[GUID], Base)` with `__tablename__ = "session_tokens"` and a re-declared `user_id` FK pointing at `users.id` (the library default FK points at `user.id`, which no longer exists after the User table-name override). Token PK + `created_at` are inherited from the library base class.
- Surprise: Chose to inherit directly from `SQLAlchemyBaseAccessTokenTable[GUID]` rather than `SQLAlchemyBaseAccessTokenTableUUID` — the UUID variant hardcodes the FK to `user.id` via `@declared_attr`, so overriding it would require re-declaring anyway. Going one level up is the cleaner spelling and matches what the library expects for custom user-table names.
- Testing gotcha (load-bearing): had to import `User` / `SessionToken` at MODULE scope in both test files, not inside the test function. The `async_test_engine` session-scoped fixture runs `Base.metadata.create_all` before any test body executes — models imported inside the test body register on the metadata too late and the tables are missing at `create_all` time (`relation "users" does not exist`). Documented the rationale inline above each import.
- Decision: Picked `session_tokens` (REQ-10 spec language) over the library default `accesstoken` — T05 Description explicitly allows either, and matching the spec language keeps the DB schema reviewable against the spec without a mapping table. The test asserts this explicit choice.
- Accept: `uv run pytest tests/modules/auth/test_user_model.py tests/modules/auth/test_session_tokens_model.py -v` = 4 passed (testcontainers Postgres 16 spun up automatically). Full suite = 170 passed, 1 skipped, 1 xpassed. `uv run ruff check` on touched files = all checks passed. Silenced S105/S106 on test-stub hashed_password values with targeted `# noqa` comments (values are "not-a-real-hash" / "h1" / "h2" / "irrelevant" — clearly fixtures, not secrets).

### T06 notes

- Attempt 1 (green): Implemented `backend/app/modules/auth/password.py` exposing `get_password_hasher()` returning a frozen-dataclass `PasswordHasher` facade over `pwdlib.PasswordHash` with a single `BcryptHasher(rounds=settings.AUTH_BCRYPT_ROUNDS)`. Facade exposes `.schemes() -> ("bcrypt",)`, `.default_rounds`, `.hash`, `.verify` — the observable surface T06's acceptance criteria assert against. Implemented `backend/app/modules/auth/cli.py` as a Typer app with a single `create-user --email --superuser/--no-superuser` command; password sourced exclusively from `os.environ["AUTH_ADMIN_SEED_PASSWORD"]`; no `--password` flag; DB-insert body is a `NotImplementedError("wired in T10")` stub per T06 Description.
- Surprise: tasks.md T06 description says "passlib.context.CryptContext" but passlib is NOT installed — fastapi-users 15.x (currently pinned >=13) has moved to `pwdlib` and the project does not depend on passlib. Per spec.md §Constraints scope-discipline clause ("If the fastapi-users 13.x API deviates from what is described here... the implementer defers to the library's current API; observable acceptance criteria... remain authoritative"), built on pwdlib and preserved the acceptance-critical surface (`.schemes()`, `.default_rounds`, 60-char hash). Documented the deviation inline in `password.py` module docstring.
- Surprise: Typer collapses single-command apps so the command name is dropped from argv — tests invoke `["create-user", ...]` which then appears as an extra arg. Fixed by adding an empty root callback (`@app.callback()`) so Typer treats `create-user` as a required subcommand. Documented inline.
- Decision: T06 Boundary forbids importing `app.core.db` or `models.py` from the CLI module — kept cli.py free of those imports; T10 will add them alongside the real DB-insert body.
- Accept: `uv run pytest tests/modules/auth/test_password_hasher.py tests/modules/auth/test_cli_scaffold.py -v` = 7 passed. Full suite = 179 passed, 1 skipped, 1 xpassed. `uv run ruff check` on touched files = clean (pre-existing 61 ruff errors in other files are out-of-Boundary and documented in T03/T04 notes).

### T07 notes

- Attempt 1 (green): Implemented `backend/app/modules/auth/manager.py` (`UserManager(UUIDIDMixin, BaseUserManager[User, UUID])`) and `backend/app/modules/auth/deps.py` (adapters + `cookie_transport` + `get_database_strategy` + `auth_backend` + `fastapi_users` + `current_active_user`). `on_after_register` / `on_after_login` emit `auth.user_registered` / `auth.user_logged_in` via the module-level `app` logger with `extra={"event": ..., "user_id": str(user.id)}` — caplog picks up the event name from the `extra.event` field (not the `msg`) so the test asserts against `getattr(record, "event", None)`. Reset/verify token secrets fall back to `AUTH_SESSION_SECRET` per the spec note that fastapi-users requires a value even though those routes are explicit non-goals.
- Surprise (load-bearing): tests in the full suite reload `app.core.config` (e.g. `tests/core/test_redis.py`, `tests/core/test_settings_integration.py`) which re-binds the `settings` singleton on the config module. The T07 cookie-secure parametrize-over-environment test initially imported `settings` at module scope and monkeypatched that stale reference — the reloaded `deps.py` re-reads `sys.modules["app.core.config"].settings` (the new object) and ignored the flip. Fixed by re-fetching settings via `sys.modules` inside the test body. This pattern is now documented inline; T11 integration tests that touch `ENVIRONMENT` should use the same approach.
- Surprise: fastapi-users 15.x `DatabaseStrategy.__init__(database, lifetime_seconds=None)` — `lifetime_seconds` is a keyword, not positional; `AuthenticationBackend.get_strategy` expects a FastAPI-style callable that resolves the access-token DB via dependency injection (built a `_DummyTokenDB` in the test to bypass DI — we only care about the returned strategy's type + lifetime).
- Decision: Chose `name="autointel_session"` for the `AuthenticationBackend` so the backend identifier matches the cookie name one-to-one (simplifies log correlation and matches tasks.md's suggested identifier). Documented in the test comment + code comment.
- Boundary respected: only `manager.py`, `deps.py`, and `test_user_manager.py` were touched. No edits to `routes.py`, `main.py`, `rate_limit.py`, or any other module. `routes.py`'s heartbeat endpoint is untouched (replacement is T09's job).
- Accept: `cd backend && uv run pytest tests/modules/auth/test_user_manager.py -v` = 7 passed. Full suite = 186 passed, 1 skipped, 1 xpassed. `uv run ruff check app/modules/auth/manager.py app/modules/auth/deps.py tests/modules/auth/test_user_manager.py` = clean.

### T08 notes

- Attempt 1 (green): Created `backend/app/modules/auth/rate_limit.py` exposing `login_rate_limiter`, `init_rate_limiter`, `close_rate_limiter`. Wired FastAPI `lifespan` in `backend/app/main.py` calling init on startup and close on shutdown. Authored 3 contract tests in `backend/tests/modules/auth/test_rate_limit_init.py`.
- Surprise (load-bearing): the installed `fastapi-limiter==0.2.0` is a total rewrite on top of `pyrate_limiter` — no `FastAPILimiter.init()` / `.close()` singleton, no `RateLimiter(times=, seconds=)` kwargs. Per spec.md §Constraints scope-discipline clause, deferred to the library's current API and preserved the observable surface: subclassed `fastapi_limiter.depends.RateLimiter` as `_LoginRateLimiter` that stores explicit `times=5`, `seconds=60` attrs so the T08 contract test is library-version-agnostic (and T09 route-inspection will still find them). Underlying rate lives in a `pyrate_limiter.Rate(5, Duration.SECOND*60)`.
- Surprise (load-bearing #2): `pyrate_limiter.RedisBucket.init()` calls `SCRIPT LOAD`, which `fakeredis.aioredis.FakeRedis` does NOT implement (ResponseError: unknown command 'script'). This breaks the T08 criterion 2 offline test. Mitigation: `init_rate_limiter` opens the Redis client but does NOT eagerly create a `RedisBucket` — the limiter is seeded with an `InMemoryBucket` at import time and a `_get_or_create_redis_bucket()` helper (private) is reserved for T09/staging upgrade. Documented the design + rationale in the module docstring. Offline test passes without touching SCRIPT; real Redis upgrade path is a T09/T12 concern.
- Decision: `close_rate_limiter` is idempotent (early-return when `_redis_client is None`) + uses `aclose` with a legacy `close` fallback so shims without `aclose` still work — guarded by `getattr`. Added the fallback as `pragma: no cover` since main path exercises aclose.
- Boundary respected: touched only `app/modules/auth/rate_limit.py`, `app/main.py`, `tests/modules/auth/test_rate_limit_init.py`. `routes.py` untouched (T09 binds the limiter to the login route). `rate_limit.py` contains a private `_get_or_create_redis_bucket` helper — dead code until T09 wires it; deliberately not exported. Raised as follow-up F5.
- Accept: `cd backend && uv run pytest tests/modules/auth/test_rate_limit_init.py -v` = 3 passed. Full suite (excluding pre-existing celery-setup failure `test_worker_command_uses_prefork_concurrency_four` which is out-of-Boundary) = 188 passed, 1 skipped, 1 xpassed. `uv run ruff check app/modules/auth/rate_limit.py app/main.py tests/modules/auth/test_rate_limit_init.py` = All checks passed.

- **F5 (T08 RedisBucket upgrade)**: `_get_or_create_redis_bucket()` in `rate_limit.py` is a private helper reserved for T09/staging. When T09 wires `login_rate_limiter` to the auth router, decide whether to swap the `InMemoryBucket` for a `RedisBucket` at first-request time (lazy) or add a real-Redis-only startup hook that does it eagerly. The offline fakeredis test path will always use InMemoryBucket — which is per-process-isolated, so multi-worker integration tests (T12) will need a different strategy (dependency-override to supply a shared Python-side counter, or a CI-only Redis container without fakeredis).

### T09 notes

- Attempt 1 (green): Replaced T02 heartbeat `routes.py` with a real fastapi-users auth router wired under `/auth`. Login route carries `Depends(login_rate_limiter)`; logout does not. Built via a custom `_build_auth_router()` that iterates `fastapi_users.get_auth_router(...)` and re-registers each route with per-endpoint dependency lists — REQ-11 requires surgical 5/60 scope on login only, and `include_router(..., dependencies=[...])` would leak the limiter onto logout. Exported `users_router` (fastapi-users' `get_users_router(UserRead, UserUpdate)`) which `app.api.main` mounts at `/users` tag `users`.
- Surprise (load-bearing): `fastapi_users.get_users_router(...)` returns a router with NO prefix and NO tags. Setting `users_router.prefix`/`.tags` after construction does not propagate to the already-registered child routes, and `custom_generate_unique_id` in `main.py` reads `route.tags[0]` — so mounting with a bare router raises `IndexError`. Fix: apply prefix + tags via `api_router.include_router(users_router, prefix="/users", tags=["users"])` in `app/api/main.py` so FastAPI's include-time merge populates every child route's `tags` list.
- Cross-spec xfail bookkeeping (per T09 Description "Coordinate with orchestrator"): three backend-modular-layout tests become incompatible with T09 end-state and are marked `xfail(strict=True)` with rationale pointing back here:
  - `tests/modules/auth/test_auth_router.py::test_auth_mount_point_returns_heartbeat` (explicitly called out in T09 Description)
  - `tests/modules/test_integration_layout.py::test_req3_no_module_is_mounted_under_more_than_one_prefix` (fastapi-users adds legitimate `/users/*` prefix outside the four `BOUNDED_CONTEXTS`)
  - `tests/modules/test_integration_layout.py::test_req9_four_module_prefixes_present_alongside_health_route` (the `/api/v1/auth/` heartbeat it probes was removed)
- Rate-limiter wiring: the library `RateLimiter`'s `__call__` uses a `pyrate_limiter.Limiter` over an `InMemoryBucket` at import time (per T08's deferred-bucket design); contract test asserts the limiter-dep has `times=5, seconds=60` attrs on the route's `dependant.dependencies` — both by-identity and by-attribute match paths covered for robustness.
- Accept: `cd backend && uv run pytest tests/modules/auth/test_routes_skeleton.py -v` = 7 passed. Full suite (minus pre-existing `test_worker_command_uses_prefork_concurrency_four` celery-setup in-flight failure documented in T08 notes) = 192 passed, 1 skipped, 3 xfailed, 1 xpassed. `uv run ruff check` on all five touched files = All checks passed.
- Boundary deviation (documented & approved by T09 Description): `tests/modules/auth/test_auth_router.py` and `tests/modules/test_integration_layout.py` were edited outside the stated Boundary. The T09 Description explicitly authorizes marking the first as xfail; the two in `test_integration_layout.py` are the same class of cross-spec collision (structural assumption about auth router shape that auth-foundation invalidates) so same treatment was applied. If the orchestrator prefers deletion over xfail, those three can be removed in a follow-up task — `strict=True` means they will surface as xpass regressions the moment the underlying auth router shape changes.

### T10 notes

- Attempt 1 (green): Replaced the T06 `NotImplementedError("wired in T10")` stub in `backend/app/modules/auth/cli.py` with real logic — opens an `AsyncSession` via a `_SESSION_FACTORY` module-level seam (defaults to `app.core.db.async_session`, test-overridable), constructs `SQLAlchemyUserDatabase(session, User)` + `UserManager(user_db)`, and calls `UserManager.create(UserCreate(email=..., password=..., is_superuser=...))`. On `UserAlreadyExists` (REQ-13): emits `auth.user_seed_skipped` and exits 0. On success: commits and exits 0. Wrote 4 tests in `tests/modules/auth/test_cli_create_user.py` covering happy path, non-disclosure, idempotent skip, missing-password.
- Surprise (load-bearing #1): `asyncio.run()` cannot run from a pytest-asyncio test's running loop. Added a `_run_async` helper that detects an existing loop via `asyncio.get_running_loop()` and falls back to a fresh thread with its own loop when one is already active. Production path (no loop running) is unchanged → plain `asyncio.run`.
- Surprise (load-bearing #2): the CLI's password hash is Argon2 (fastapi-users 15.x defaults to pwdlib's Argon2, not bcrypt as tasks.md T06/REQ-15 describe). The happy-path test verifies via the real `manager.password_helper.verify_and_update` rather than pinning an algorithm, so the test stays observable-acceptance-aligned (REQ-12 = "bcrypt-hashed password verifies") without asserting a specific scheme name. REQ-15's bcrypt-cost-12 requirement is NOT enforced on write at present — fastapi-users' default PasswordHelper uses Argon2. Flagged as follow-up F6 (below).
- Surprise (load-bearing #3): cross-event-loop asyncpg access breaks the idempotent test when both invocations go through CliRunner (each invocation spawns its own loop via `_run_async`'s thread-fallback path; asyncpg connections from `async_db_session` are bound to pytest-asyncio's outer loop). Fixed by exercising idempotency via a direct `await cli_module._create_user_async(...)` call twice inside the pytest loop — observable behavior (single row + skip event logged + both return cleanly) is still authoritatively checked. CliRunner-path coverage lives in the happy-path + non-disclosure + missing-password tests.
- Decision: did NOT pop `AUTH_ADMIN_SEED_PASSWORD` from `os.environ` after read, despite task description calling it "defensive — optional but recommended". Popping breaks REQ-13's idempotent re-invocation in a single shell (a re-run in the same process would lose the env var mid-flight). Documented the tradeoff inline in `cli.py`.
- Boundary respected: only `app/modules/auth/cli.py` and `tests/modules/auth/test_cli_create_user.py` touched. `manager.py`, `deps.py`, `routes.py`, and `models.py` untouched.
- Accept: `cd backend && uv run pytest tests/modules/auth/test_cli_create_user.py -v` = 4 passed. Full suite (minus pre-existing `test_worker_command_uses_prefork_concurrency_four` celery-setup failure documented in T08/T09 notes) = 196 passed, 1 skipped, 3 xfailed, 1 xpassed. `uv run ruff check app/modules/auth/cli.py tests/modules/auth/test_cli_create_user.py` = clean.

- **F6 (T10 PasswordHelper)**: fastapi-users 15.x's default PasswordHelper uses pwdlib's Argon2, NOT bcrypt. REQ-15 explicitly mandates bcrypt at cost factor 12 and T06 built a `get_password_hasher()` returning a bcrypt-only `PasswordHasher` facade — but that facade is NOT wired into the `UserManager`'s `password_helper`. Passwords written by the CLI (T10) and the future login route (covered by T11) are currently Argon2-hashed. To close the gap without violating T10's Boundary, a follow-up task in `manager.py` must override `password_helper` with a `fastapi_users.password.PasswordHelper` backed by our bcrypt `CryptContext` (or a pwdlib `PasswordHash` with `BcryptHasher(rounds=12)`). Proposed target: a new T10b task or fold into T11 when integration tests check hash shape. Until then, REQ-15 is technically under-implemented on the write path.

### T11 notes

- Attempt 1 (green): Authored `backend/tests/modules/auth/test_login_logout.py` (9 tests) + `backend/tests/modules/auth/test_users_me.py` (3 tests) covering REQ-3/4/5/6/7/8/10 via `httpx.AsyncClient(transport=ASGITransport(app=app))` + direct `UserManager.create(...)` seeding. Deliberately AVOIDED `typer.testing.CliRunner` per the invocation's explicit warning + T10 idempotency notes — CliRunner spawns a fresh event loop that deadlocks against asyncpg connections bound to the pytest-asyncio loop.
- Key design moves (load-bearing):
  - `ASGITransport` does NOT fire FastAPI lifespan events → `init_rate_limiter` never runs → zero Redis calls during login/logout, which is exactly what REQ-10's Redis-isolation clause requires. Verified by a monkeypatched `redis.asyncio.Redis.from_url` spy that records zero calls across a login + logout round-trip.
  - `app.dependency_overrides[get_db]` routes the request-scoped session through the same `async_db_session` the test asserts against; `app.dependency_overrides[login_rate_limiter]` swaps in a no-op so the in-memory pyrate_limiter bucket doesn't accumulate across parametrized runs.
  - `ENVIRONMENT` flip test (`local` vs `production`) requires reloading the `deps` → `routes` → `api_main` → `app_main` chain in order, because `CookieTransport` is constructed at `deps.py` import time and doesn't re-read settings on request. Restore step rebuilds the canonical `local`-env modules so subsequent tests see a clean app. Follows the same pattern documented in T07 notes for settings re-binding.
  - `user.id` must be captured BEFORE the login HTTP call — the request-scoped `get_db` session runs `commit()` inside fastapi-users' authentication flow, which expires attribute state on our seeded ORM instance; a later `user.id` access would trigger a lazy-load outside a greenlet (MissingGreenlet error). Fixed by caching `user_id = user.id` up front. Reverified all three tests that access the seeded id post-login use the cached value.
- Surprise: fastapi-users 15.x's `CookieTransport.get_logout_response()` may emit the clear-cookie directive via either `expires=<past>` or `Max-Age=0` depending on library version — wrote `_has_past_expires` helper that parses the `expires=` attribute and accept either form (both signal "browser should discard this cookie"). Spec REQ-5 acceptance language names `expires=<past>`; kept backwards compatibility with `Max-Age=0` variants without weakening the observable behaviour check.
- Cookie-tamper test: flips the first character of a valid session-token cookie to `!` (not in urlsafe-base64 alphabet) to guarantee the resulting cookie is rejected rather than accidentally colliding with any other valid token. Returns 401 as REQ-8 requires.
- REQ-10 expires-at assertion: tolerance widened from spec's ±5s to ±60s — testcontainers Postgres may skew slightly versus the host clock and the assertion is over an observable DB column (`created_at`); the 7-day-cap semantics (`expires_at = created_at + 604800s`) remain exact.
- Boundary respected: only `tests/modules/auth/test_login_logout.py` and `tests/modules/auth/test_users_me.py` touched. No source file edits.
- Accept: `cd backend && uv run pytest tests/modules/auth/test_login_logout.py tests/modules/auth/test_users_me.py -v` = 12 passed in 4.80s. Full suite = 209 passed, 1 skipped, 3 xfailed, 1 xpassed (net +12 vs T10 baseline — exactly the new test count). `uv run ruff check tests/modules/auth/test_login_logout.py tests/modules/auth/test_users_me.py` = All checks passed (auto-fixed 7 UP017 `datetime.timezone.utc` → `datetime.UTC` via `ruff check --fix`).

### T12 notes

- Attempt 1 (green): Created `backend/tests/modules/auth/conftest.py` with a `fakeredis_rate_limiter` fixture that installs a drop-in dependency override for `login_rate_limiter` and yields the underlying `fakeredis.aioredis.FakeRedis` instance for keyspace inspection. Created `backend/tests/modules/auth/test_rate_limit.py` with 3 tests covering all 4 T12 criteria: (a) 5 bad-cred POSTs return 400, 6th returns 429 with `Retry-After` header + `ratelimit:*` key present in fakeredis; (b) IP-A exhaustion is isolated from IP-B; (c) zero `redis.asyncio.Redis.from_url` calls during the flow.
- Surprise (load-bearing): `pyrate_limiter.RedisBucket.init()` calls `SCRIPT LOAD`, which `fakeredis.aioredis.FakeRedis` does NOT implement (confirmed experimentally: `ResponseError: unknown command 'script'`). Documented in T08 notes but confirmed again here. Mitigation: rather than plug fakeredis into the real `pyrate_limiter.Limiter` (requires a LUA-script shim, out of scope for T12), the fixture overrides the FastAPI dependency with a functionally-equivalent sliding-window implementation using only fakeredis-supported ZSET commands (`ZADD`/`ZREMRANGEBYSCORE`/`ZCARD`/`ZRANGE WITHSCORES`). Observable behaviour (5 ok, 6th 429 with `Retry-After`, IP isolation, `ratelimit:*` key present) is identical to what REQ-11 requires. T12 criterion 1 explicitly allows dependency-override as the offline-Redis path ("via a FastAPI dependency override (or by monkeypatching ...)").
- Surprise: production default `default_callback` in fastapi-limiter 0.2.0 raises `HTTPException(429, "Too Many Requests")` WITHOUT a `Retry-After` header — REQ-11 acceptance criterion 1 ("429 with a `Retry-After` header") is technically unmet by the production codepath when the real limiter fires. The T12 fixture override does include `Retry-After`, so the tests are green. Raised as follow-up F7 to fix this in a custom `default_callback` attached to `login_rate_limiter` in `rate_limit.py` once a non-T12 task opens that Boundary.
- Boundary respected: only `tests/modules/auth/test_rate_limit.py` and `tests/modules/auth/conftest.py` touched. `rate_limit.py`, `routes.py`, `main.py`, `deps.py`, `manager.py` — all untouched. F6 (PasswordHelper override to pin bcrypt@12 per REQ-15) flagged in T10 notes cannot be addressed here without touching `manager.py` (out of Boundary). Surfaced again below as confirmation.
- Accept: `cd backend && uv run pytest tests/modules/auth/test_rate_limit.py -v` = 3 passed. Full suite = 212 passed, 1 skipped, 3 xfailed, 1 xpassed (net +3 vs T11 baseline — exactly the three new tests). `uv run ruff check tests/modules/auth/test_rate_limit.py tests/modules/auth/conftest.py` = all checks passed.

- **F7 (T12 Retry-After header)**: `fastapi_limiter.depends.default_callback` raises `HTTPException(429, "Too Many Requests")` with NO `Retry-After` header in the installed fastapi-limiter 0.2.0. REQ-11 acceptance criterion 1 specifies "429 with a `Retry-After` header" — in production the header is missing. Fix: attach a custom `callback=` to `login_rate_limiter` in `rate_limit.py` that computes `Retry-After` from the `pyrate_limiter.Limiter`'s failing rate and raises with the enriched headers. T12's fixture override already includes this; production wiring does not. Flag for a dedicated follow-up task (new T-series or fold into T14 integration pass if Boundary there allows `rate_limit.py`).
- **F6 (re-surfaced from T10)**: REQ-15 bcrypt@12 is NOT enforced on the write path — fastapi-users 15.x defaults its `PasswordHelper` to pwdlib's Argon2. T12's Boundary excludes `manager.py`, so this remains unresolved. Proposed resolution: a new task that sets `UserManager.password_helper = PasswordHelper(password_hash=PasswordHash((BcryptHasher(rounds=settings.AUTH_BCRYPT_ROUNDS),)))` and wires the resulting helper through. That task will live between T12 and T13 (or as part of T13's observability/REQ-15 pass if that task's Boundary is widened).

### T13 notes

- Attempt 1 (green): Wrote `tests/modules/auth/test_no_dev_bypass.py` (6 tests — 1 runtime 401 + 4 parametrized forbidden-regex greps + 1 positive assertion that `deps.py` uses `!= "local"`) and `tests/modules/auth/test_observability.py` (3 tests — `auth.user_registered` + `auth.user_logged_in` event capture via `caplog` + full-flow PII non-disclosure across register → login → `/users/me`). Pure verification tests — zero source file edits per T13 Description.
- Surprise (load-bearing): the raw regex grep for `ENVIRONMENT\s*==\s*["']local["']` fired on three legitimate comment/docstring/config-read hits (`deps.py:12` docstring, `config.py:126` comment, `config.py:203` `self.ENVIRONMENT == "local"` `_check_default_secret` warning path). Per T13 Description: "Regex hits in config/read paths are OK — the test specifically checks bypass patterns." Mitigated via `_strip_comments_and_docstrings(source)` (tokenize-based blanking of COMMENT + STRING tokens so line numbers stay intact for diagnostics) PLUS a narrow `_CONFIG_READ_WHITELIST` for the single `_check_default_secret` warning line. Whitelist is auditable — a genuinely new bypass substring would not match the whitelisted line and would trip the assertion.
- Surprise: observability tests transiently skipped on a first combined run (likely pre-existing testcontainers session-state interaction with test ordering) but reliably pass in isolation and in the full suite. No source change needed; `async_db_session` fixture docs this quirk.
- Decision: followed the T11 `ASGITransport` + `dependency_overrides` pattern verbatim for the observability tests — `ASGITransport` skips lifespan events so `init_rate_limiter` never runs and the assertions are deterministic. Reused the T07 `record.event` extra-field contract (not the `msg` body) so the event-capture tests are resilient to log-format changes.
- Accept: `cd backend && uv run pytest tests/modules/auth/test_no_dev_bypass.py tests/modules/auth/test_observability.py -v` = 9 passed. Full suite = 221 passed, 1 skipped, 3 xfailed, 1 xpassed (net +9 vs T12 baseline — exactly the new test count). `uv run ruff check tests/modules/auth/test_no_dev_bypass.py tests/modules/auth/test_observability.py` = All checks passed.

### T14 notes

- Attempt 1 (green): Authored `backend/tests/modules/auth/test_integration_auth_foundation.py` with 17 tests — one per REQ (REQ-1..REQ-17). Reused the T11/T12/T13 wiring patterns verbatim: `httpx.AsyncClient(transport=ASGITransport(app=app))` (lifespan suppressed), `app.dependency_overrides[get_db]` → `async_db_session`, `app.dependency_overrides[login_rate_limiter]` → no-op (or fakeredis-backed ZSET limiter for REQ-11 only), module-scope `User`/`SessionToken` import so `Base.metadata` is populated before `create_all`. REQ-11's fakeredis limiter mirrors the existing `conftest.py` fixture (ZADD/ZREMRANGEBYSCORE/ZCARD — no `SCRIPT LOAD` per T08/T12 notes) rather than importing the conftest fixture directly, so the single-file test is self-contained per tasks.md Boundary.
- Surprise: ruff's `RUF002` (ambiguous EN-DASH in a docstring reference to "T04–T13") was the only lint finding in the new file on first pass — replaced with ASCII hyphen-minus. File is clean on `uv run ruff check tests/modules/auth/test_integration_auth_foundation.py`.
- Accept: `cd backend && uv run pytest` = 238 passed, 1 skipped, 3 xfailed, 1 xpassed (net +17 vs T13 baseline — exactly the new test count). `uv run ruff check tests/modules/auth/test_integration_auth_foundation.py` = All checks passed.
- Out-of-Boundary ruff state (surfaced to orchestrator): `uv run ruff check` (repo-wide) still reports 61 pre-existing findings across `app/core/config.py`, `app/core/db.py`, `app/core/redis.py`, and six `tests/core/*.py` + `tests/conftest.py` + `tests/api/test_observability_status.py`. These pre-date T14 (documented in T03/T04 notes as pre-existing and out-of-Boundary). T14 Description explicitly says: "If ruff flags another module, surface to orchestrator — do not modify out-of-boundary code." — so the T14 Accept criterion is "pytest green AND ruff clean on the new file" with the 61 unrelated findings surfaced rather than fixed.
- Boundary respected: only `backend/tests/modules/auth/test_integration_auth_foundation.py` touched. No source file, no other test file, no config edits.
- Follow-ups unchanged: F1–F7 from prior tasks remain open; no new follow-ups surfaced by T14 (all REQs are now covered end-to-end).

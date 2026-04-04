# Spec: Auth Foundation (Day-0 Login + Admin Provisioning)

> **Slug:** `auth-foundation`  **Priority:** P0  **Source:** `docs/features.md#auth-p0` (AUTH-1, AUTH-2); ADR-0007 (session cookies day-one); ADR-0014 (fastapi-users + bcrypt); ADR-0018 (Postgres DatabaseStrategy for sessions, supersedes the Redis-sessions portion of ADR-0009); ADR-0016 (Secret Manager)

## Summary

Day-0 authentication foundation for the platform. Covers AUTH-1 (email/password login, logout, rate-limited) and AUTH-2 (admin-bootstrapped user provisioning via CLI — no self-registration). Every non-public API route on the backend will require a valid authenticated session, so this feature must land before any dashboard, query builder, or ingestion-triggering endpoint is exposed. Sessions are server-side and persisted in Postgres via fastapi-users' `DatabaseStrategy` against a `session_tokens` SQLAlchemy-managed table in `modules/auth/models.py` (per ADR-0018); authentication state flows through an `autointel_session` HttpOnly cookie. Password hashing and user lifecycle are delegated to `fastapi-users` with bcrypt (ADR-0014). The first admin user is seeded from an env-sourced secret (ADR-0016) via a CLI command. Rate limiting for login uses Redis-backed `fastapi-limiter` (Redis cache DB per ADR-0009) — Redis is no longer used for session storage itself.

## Depends on

- **Hard**: `backend-modular-layout` (establishes `modules/auth/` layout), `sqlalchemy-setup` (session + `Base` metadata needed for `users` and `session_tokens` tables).
- **Soft**: `secrets-wiring` (production secret provider; until then env fallback is acceptable — see REQ-9).

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

### User model & schemas

- **REQ-1**: WHEN the auth module is imported, THE SYSTEM SHALL expose a `User` SQLAlchemy model with fields `id: UUID` (PK), `email: str` (unique, case-insensitive lookup), `hashed_password: str`, `is_active: bool` (default `True`), `is_superuser: bool` (default `False`), `created_at: datetime` (UTC, server-default `now()`).
  - **Acceptance**:
    - `User` inherits from fastapi-users' `SQLAlchemyBaseUserTableUUID`.
    - Model lives at `backend/app/modules/auth/models.py` and is importable without side effects.
    - A unit test inserts a user via the SQLAlchemy session and round-trips all six fields.
- **REQ-2**: WHEN a client consumes the OpenAPI schema, THE SYSTEM SHALL publish `UserRead`, `UserCreate`, `UserUpdate` Pydantic schemas compatible with fastapi-users and excluding `hashed_password` from any response.
  - **Acceptance**:
    - Schemas live at `backend/app/modules/auth/schemas.py`.
    - A test asserts `hashed_password` is absent from `UserRead.model_fields`.

### Login / logout / session

- **REQ-3**: WHEN a client POSTs valid credentials to `/auth/login` (form `username` + `password`, where `username` is the email), THE SYSTEM SHALL return HTTP 204 (or 200 per fastapi-users default) and set an `autointel_session` cookie that is `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` whenever `ENV != "dev"`.
  - **Acceptance**:
    - Integration test: seed a user, POST correct credentials, assert response status is success and `Set-Cookie: autointel_session=...` is present with `HttpOnly` and `SameSite=Lax` attributes.
    - In `ENV=prod` the `Secure` attribute is present; in `ENV=dev` it is absent (assert both).
- **REQ-4**: WHEN a client POSTs to `/auth/login` with an unknown email or wrong password, THE SYSTEM SHALL return HTTP 400 (fastapi-users default `LOGIN_BAD_CREDENTIALS`) with a generic error body and SHALL NOT set a session cookie.
  - **Acceptance**:
    - Response body does not disclose whether the email exists vs password is wrong (identical error code for both cases).
    - No `Set-Cookie` header on the response.
- **REQ-5**: WHEN a client POSTs to `/auth/logout` with a valid session cookie, THE SYSTEM SHALL invalidate the session token row in the `session_tokens` table and return a response that clears the `autointel_session` cookie. The cookie-clearing mechanics are delegated to fastapi-users' `CookieTransport.get_logout_response()` (produces a `Set-Cookie` header with an empty value and a past `expires` attribute).
  - **Acceptance**:
    - After logout, the same cookie sent to `/users/me` returns HTTP 401.
    - The logout response contains a `Set-Cookie: autointel_session=...` header whose value is empty and whose `expires` attribute is in the past (library-provided; no custom handler).
    - The corresponding row in `session_tokens` no longer exists (SELECT returns 0 rows).
- **REQ-6**: WHEN `/auth/logout` is called without a valid session, THE SYSTEM SHALL return HTTP 401 and SHALL NOT touch the session store.

### Protected user endpoint

- **REQ-7**: WHEN a client GETs `/users/me` with a valid session cookie, THE SYSTEM SHALL return HTTP 200 with the `UserRead` payload for the authenticated user.
- **REQ-8**: WHEN a client GETs `/users/me` without a cookie or with an expired/unknown session, THE SYSTEM SHALL return HTTP 401.
  - **Acceptance (REQ-7/8 combined)**:
    - Test: no cookie → 401; valid cookie → 200 with `email` and `id` matching the seeded user; tampered cookie → 401.

### Session storage & signing key

- **REQ-9**: WHEN the application starts, THE SYSTEM SHALL read `AUTH_SESSION_SECRET` from the environment (via the existing `Settings`/pydantic-settings object; `secrets-wiring` will later wrap this in a `SecretManagerProvider` without touching auth code) and SHALL fail fast at startup with a non-zero exit code if the value is missing or empty.
  - **Acceptance**:
    - Starting the app with `AUTH_SESSION_SECRET` unset raises at import/boot and the process exits (test via `pytest` with monkeypatched env).
    - No default/dev value is committed to source; no generated fallback.
- **REQ-10**: WHEN a session is created, THE SYSTEM SHALL persist the session token in the Postgres `session_tokens` table using fastapi-users' `DatabaseStrategy` (per ADR-0018). The cookie's `max_age` is a hard expiry of 7 days (604800 seconds); the `session_tokens.expires_at` column matches the cookie expiry and `DatabaseStrategy` handles cleanup on token read.
  - **Acceptance**:
    - `session_tokens` is a SQLAlchemy-managed table declared in `backend/app/modules/auth/models.py`, inheriting from fastapi-users' `SQLAlchemyBaseAccessTokenTableUUID` (or the library's equivalent `DatabaseStrategy` base).
    - After a successful login, exactly one row is inserted into `session_tokens` with `user_id` matching the authenticated user and `expires_at` approximately `now() + 604800s` (within ±5s tolerance).
    - After logout, that row is deleted (0 rows returned by SELECT).
    - The login response's `Set-Cookie: autointel_session=...` includes `Max-Age=604800`.
    - No Redis calls are issued by session-create or session-read paths (assert by mocking the Redis client and confirming zero interactions).
  - **Note**: Idle-timeout / sliding expiration is **not** implemented at MVP (hard cap only). A Celery Beat task to purge expired `session_tokens` rows is a follow-up — tracked in `notes.md` and the `celery-setup` spec backlog.

### Rate limiting

- **REQ-11**: WHEN a single source IP submits more than 5 `POST /auth/login` requests within a rolling 60-second window, THE SYSTEM SHALL reject additional login attempts from that IP with HTTP 429 until the window elapses. Implementation uses `fastapi-limiter>=0.1.6` against the Redis cache DB (index 0, key prefix `ratelimit:`) per ADR-0009.
  - **Acceptance**:
    - Test issues 6 rapid login attempts from the same simulated IP; the 6th returns 429 with a `Retry-After` header.
    - Successful logins do not count against a different IP's budget (isolation test).
    - Rate-limit counter state is shared across backend workers (Redis-backed; verifiable via a key matching `ratelimit:*` existing in Redis during the test).
  - **Note**: Adding `fastapi-limiter` to `pyproject.toml` is **HUMAN-GATED**.

### Admin bootstrap CLI

- **REQ-12**: WHEN an operator runs the admin-bootstrap CLI `create-user --email <addr> --superuser` with the initial password supplied via env var (`AUTH_ADMIN_SEED_PASSWORD`, not as an argv), THE SYSTEM SHALL create a new `User` row with `is_superuser=True`, `is_active=True`, bcrypt-hashed password, and exit 0.
  - **Acceptance**:
    - After the command, logging in with the supplied credentials succeeds (integration test).
    - The password never appears in process argv, stdout, or log output (assert by capturing both).
- **REQ-13**: WHEN the CLI is invoked for an email that already exists, THE SYSTEM SHALL NOT modify the existing row, SHALL log an idempotent-skip message, and SHALL exit 0.
  - **Acceptance**:
    - Running the command twice back-to-back produces exactly one `User` row and both invocations exit 0.
- **REQ-14**: WHEN `AUTH_ADMIN_SEED_PASSWORD` is missing or empty while the CLI is invoked, THE SYSTEM SHALL exit with a non-zero code and a clear error message and SHALL NOT create a user.

### Password hashing

- **REQ-15**: WHEN a password is hashed (on user creation or password change), THE SYSTEM SHALL use bcrypt with cost factor `12` via passlib's `CryptContext`. Cost is configurable via env var `AUTH_BCRYPT_ROUNDS` but defaults to `12` (2026 recommended baseline).
  - **Acceptance**:
    - A unit test asserts the `CryptContext` configuration uses `bcrypt__default_rounds=12` when `AUTH_BCRYPT_ROUNDS` is unset.
    - A unit test asserts the env override is honored when `AUTH_BCRYPT_ROUNDS=10` is set.

### Auth posture

- **REQ-16**: WHEN any environment (including `ENV=dev`) is running, THE SYSTEM SHALL enforce authentication on every protected route. There is **no** `DEBUG` or dev-mode bypass of authentication. Dev users are created exclusively via the admin-bootstrap CLI (REQ-12).
  - **Acceptance**:
    - A test runs the app with `ENV=dev` and asserts that `/users/me` without a cookie returns 401 (identical behavior to `ENV=prod`).
    - Source-level grep: no code path short-circuits `current_active_user` based on `ENV`, `DEBUG`, or any feature flag.

### Observability hooks

- **REQ-17**: WHEN a user registers (via CLI/seed) or successfully logs in, THE SYSTEM SHALL emit a structured log event (`auth.user_registered` / `auth.user_logged_in`) containing at minimum the user id and timestamp.
  - **Acceptance**:
    - Tests capture log records and assert event names + presence of `user_id`.
    - No raw password or cookie value appears in any emitted log record.
  - **Note**: Deeper PII scrubbing / log shipping is out of scope; handled by the `observability-wiring` spec.

## Non-goals

- AUTH-3 password reset flow (time-limited token email) — deferred to its own spec.
- AUTH-4 self-registration + email verification — deferred to its own spec.
- OAuth / SSO / social login.
- Roles and permissions beyond `is_superuser` (RBAC deferred).
- An admin UI or admin API for listing/editing users beyond what fastapi-users ships out of the box at `/users/*`.
- Alembic migration authoring — no migration is generated or run by this spec; the first spec that actually requires the `users` or `session_tokens` tables to exist in a real DB will coordinate the migration (human-gated).
- Frontend login/logout screens — this spec delivers the backend contract only; frontend consumption is a separate spec.
- Transactional email provider selection.
- Celery Beat cleanup of expired `session_tokens` rows (tracked in `celery-setup` backlog).
- Idle-timeout / sliding expiration on sessions — hard 7-day cap only at MVP.

## Constraints

- **Stack**: Python + FastAPI backend; `fastapi-users[sqlalchemy]>=13`, `bcrypt`, and `fastapi-limiter>=0.1.6` as new runtime deps. Dependency installs are **HUMAN-GATED** — the implementer must surface them and not auto-install.
- **Security**:
  - No default or development-mode session signing key is committed; missing `AUTH_SESSION_SECRET` is a startup fatal error (REQ-9).
  - Password hashing via bcrypt at cost factor 12 (REQ-15).
  - Cookie: `HttpOnly`, `SameSite=Lax`, `Secure` when `ENV != "dev"`. Never `SameSite=None` without an explicit ADR.
  - No PII in logs (at this stage, user id + event only; deeper scrubbing in `observability-wiring`).
  - Identical error response for "user not found" vs "wrong password" (REQ-4).
  - No auth bypass in any environment (REQ-16).
- **Boundaries**: All code lives under `backend/app/modules/auth/` (`models.py`, `schemas.py`, `services.py`, `routes.py`, `cli.py`, `deps.py` as needed). Tests under `backend/tests/modules/auth/`. No changes to other modules from this spec. Session storage uses the SQLAlchemy session provided by `sqlalchemy-setup`; **no** `get_redis_sessions()` or similar Redis-session helper is used (Redis is only touched by `fastapi-limiter`).
- **Performance**: Login endpoint must complete in <300ms p95 at idle load (bcrypt at cost 12 dominates — confirm on target hardware in planner). Session validation on protected routes must add <20ms p95 (single indexed Postgres SELECT on `session_tokens.token`).
- **Compatibility**: Must run under the existing FastAPI app factory and its `uv`-managed env; no alternative runtimes.
- **Scope discipline**: If the fastapi-users 13.x API deviates from what is described here (e.g., route names, cookie transport constructor signature, exact `DatabaseStrategy` base class name), the implementer defers to the library's current API and records the deviation in `design.md`; the spec's observable acceptance criteria (cookie attributes, HTTP codes, DB row presence/absence, behavior) remain authoritative.

## Open questions

All previously-open questions have been resolved — see the Change log entry for 2026-04-24.

- [x] **RESOLVED 2026-04-24** (original: *Redis-backed session strategy — Does `fastapi-users` 13.x ship a first-class Redis strategy, or must we implement a custom `RedisStrategy` against `redis-py`? If neither is viable in the milestone, is `DatabaseStrategy` on Postgres an acceptable temporary deviation from ADR-0009?*): ADR-0018 mandates **`DatabaseStrategy` against Postgres** as the permanent choice. Session tokens live in a SQLAlchemy-managed `session_tokens` table in `modules/auth/models.py`. Redis is no longer used for session storage; it remains in scope only for cache and rate-limit counters. All REQs and the Summary have been updated accordingly.
- [x] **RESOLVED 2026-04-24** (original: *Rate-limit library — `slowapi` vs `fastapi-limiter`*): **`fastapi-limiter`** (Redis-backed). Rationale: `slowapi` is in-memory and does not share state across Cloud Run instances; `fastapi-limiter` aligns with the existing Redis cache stack (ADR-0009). Install `fastapi-limiter>=0.1.6` (HUMAN-GATED). Configure against cache Redis DB index 0 with key prefix `ratelimit:`. Reflected in REQ-11.
- [x] **RESOLVED 2026-04-24** (original: *Session `max_age` semantics — Default 7 days — is this an idle timeout (sliding expiration on each request) or a hard cap from login?*): **7-day hard expiry, no idle timeout at MVP.** Cookie `max_age=604800`; `session_tokens.expires_at` matches; `DatabaseStrategy` cleans up expired tokens on access. A Celery Beat periodic purge is a follow-up — flagged in `notes.md` and added to the `celery-setup` spec backlog. Reflected in REQ-10 and Non-goals.
- [x] **RESOLVED 2026-04-24** (original: *Dev-mode auth bypass — Should `DEBUG=true` ever short-circuit auth locally?*): **No bypass, in any environment.** Dev users are created via the admin-bootstrap CLI (REQ-12). This is a firm security-posture decision. Encoded as REQ-16 with an explicit test + source-grep acceptance criterion.
- [x] **RESOLVED 2026-04-24** (original: *Bcrypt cost factor — fastapi-users default vs project-chosen (12 is common)*): **12 rounds** (2026 recommended default). Configurable via `AUTH_BCRYPT_ROUNDS` env var for tuning; hardcoded default in passlib `CryptContext`. Encoded as REQ-15.
- [x] **RESOLVED 2026-04-24** (original: *Secret source fallback — is reading `AUTH_SESSION_SECRET` / `AUTH_BOOTSTRAP_PASSWORD` from plain env acceptable as an interim?*): **Yes, env fallback is acceptable until `secrets-wiring` lands.** `AUTH_SESSION_SECRET` and `AUTH_ADMIN_SEED_PASSWORD` are read via the existing `Settings`/pydantic-settings object; `secrets-wiring` later wraps this in a `SecretManagerProvider` without requiring changes to auth code. Startup fails fast if `AUTH_SESSION_SECRET` is missing — no default, no generated fallback. (Note: bootstrap env var renamed from `AUTH_BOOTSTRAP_PASSWORD` to `AUTH_ADMIN_SEED_PASSWORD` to match ADR-0016 conventions; reflected in REQ-12 and REQ-14.) Reflected in REQ-9.
- [x] **RESOLVED 2026-04-24** (original: *Cookie `max_age=0` vs `expires` on logout — fastapi-users' `CookieTransport.get_logout_response()` specifics*): **Delegate to the library.** `CookieTransport.get_logout_response()` returns a `Set-Cookie` header with an empty value and a past `expires` attribute, which all browsers accept as a clear directive. No custom logout handler is needed; the library's `get_auth_router().post("/logout")` is sufficient. REQ-5 acceptance updated to describe the library-provided behavior (empty value + past `expires`) rather than asserting `Max-Age=0` specifically.

## References

- `docs/scope.md` — contract scope
- `docs/features.md` — AUTH-1, AUTH-2 (P0), AUTH-3/4 (non-goals here)
- `docs/findings.md` — data schema (no overlap; auth does not read the vehicle dataset)
- ADR-0007 — session cookies day-one
- ADR-0009 — Redis for caching + rate-limit counters (Redis **no longer** used for session storage — see ADR-0018)
- ADR-0014 — fastapi-users + bcrypt
- ADR-0016 — Secret Manager for production secrets
- ADR-0018 — Postgres `DatabaseStrategy` for fastapi-users session storage (supersedes Redis-sessions portion of ADR-0009)
- `docs/specs/backend-modular-layout/spec.md` — module layout dependency (`modules/auth/`) — **hard dep**
- `docs/specs/sqlalchemy-setup/spec.md` — SQLAlchemy wiring dependency (needed for both `users` and `session_tokens` tables) — **hard dep**
- `docs/specs/secrets-wiring/spec.md` — secret source for signing key + admin seed password — **soft dep** (env fallback acceptable in the interim)

## Change log

- 2026-04-24 — initial spec covering AUTH-1 (login/logout, rate-limited) and AUTH-2 (admin-bootstrapped provisioning) per ADR-0007 + ADR-0014.
- 2026-04-24 — all 7 open questions resolved; session strategy switched to Postgres DatabaseStrategy per ADR-0018; dev-mode bypass explicitly forbidden; fastapi-limiter over slowapi; bcrypt rounds=12; spec ready for /plan.

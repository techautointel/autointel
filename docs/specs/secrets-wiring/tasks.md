# Tasks: GCP Secret Manager Client Wiring

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Draft pyproject.toml dep diff + scaffold failing happy-path test

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/secrets-wiring/notes.md`
  - `backend/tests/core/__init__.py`
  - `backend/tests/core/test_secrets_env_provider.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/core/test_secrets_env_provider.py -v` runs and fails with `ModuleNotFoundError: No module named 'app.core.secrets'` (TDD red). `docs/specs/secrets-wiring/notes.md` contains the full `pyproject.toml` diff for human review.
- **Description**:
  - Write the **REQ-1 + REQ-2 happy-path failing test first** in `test_secrets_env_provider.py`: `test_env_provider_reads_from_os_environ_for_database_url()` — patches `os.environ["DATABASE_URL"]="postgresql://x"`, instantiates `EnvSecretProvider()`, asserts `provider.get("DATABASE_URL") == "postgresql://x"`. Expected to fail at import-time because `app.core.secrets` does not exist yet.
  - Create empty `backend/tests/core/__init__.py`.
  - Write `docs/specs/secrets-wiring/notes.md` documenting: (a) exact `pyproject.toml` diff adding `google-cloud-secret-manager>=2.18` under `[project].dependencies`; (b) the exact `uv add google-cloud-secret-manager>=2.18` command for the human to run; (c) a note that this is HUMAN-GATED per `CLAUDE.md` loop-safety — the implementer MUST NOT run `uv add` autonomously; (d) the rotation-restart ops pointer sentence to be added to `infra/terraform/README.md` in a later spec.
  - Do NOT create `backend/app/core/secrets.py` in this task.
  - Do NOT modify `pyproject.toml` in this task.
  - Do NOT touch `backend/app/core/config.py`.

## T02 — HUMAN GATE: install google-cloud-secret-manager dependency

- **Status**: ✅ done
- **Boundary**:
  - `backend/pyproject.toml`
  - `backend/uv.lock`
- **Depends**: T01
- **Accept**: `cd backend && uv run python -c "import google.cloud.secretmanager; print(google.cloud.secretmanager.__version__)"` prints a version `>= 2.18`.
- **Description**:
  - **HUMAN-GATED** per `CLAUDE.md`. The implementer surfaces the dep diff (prepared in T01's `notes.md`) and pauses. A human runs `cd backend && uv add "google-cloud-secret-manager>=2.18"`.
  - Implementer verifies the `pyproject.toml` change matches the diff drafted in T01 and that `uv.lock` is updated.
  - No other file may be modified in this task.
  - If the human declines or modifies the version constraint, update `notes.md` with the decision and halt — downstream tasks depend on this dep.

## T03 — Implement secrets.py name helper + EnvSecretProvider (REQ-2, REQ-4, REQ-5 local, REQ-6 local)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/secrets.py`
  - `backend/tests/core/test_secrets_env_provider.py`
  - `backend/tests/core/test_secrets_name.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/core/test_secrets_env_provider.py tests/core/test_secrets_name.py -v` — all green.
- **Description**:
  - Expand `test_secrets_env_provider.py` to cover: (a) required secret absent → `MissingRequiredSecretError` whose message contains the key name and `"EnvSecretProvider"` but NOT the (empty) value; (b) optional secret absent → returns `None`; (c) importing `app.core.secrets` does NOT import `google.cloud.secretmanager` (verify via `sys.modules` probe: patch `sys.modules` to insert a sentinel MagicMock that raises on attr access, then import `app.core.secrets`, then assert the sentinel was not touched).
  - Write `test_secrets_name.py` table-driven per design: `("SENTRY_DSN","staging") -> "autointel-staging-sentry-dsn"`, `("DATABASE_URL","production") -> "autointel-production-database-url"`, `("AUTH_ADMIN_SEED_PASSWORD","local") -> "autointel-local-auth-admin-seed-password"`.
  - Implement `backend/app/core/secrets.py`: `SecretProvider` Protocol, `REQUIRED_SECRETS` + `OPTIONAL_SECRETS` frozensets, `MissingRequiredSecretError(RuntimeError)`, `SecretAccessDeniedError(RuntimeError)`, `secret_name_for(env_var_name, env)` pure function, `EnvSecretProvider` class with `get()`. Do NOT import `google.cloud.secretmanager` at module top-level — defer to `SecretManagerProvider` (added in T04) using a lazy import inside that class.
  - Do NOT implement `SecretManagerProvider` or the factory in this task.
  - Do NOT touch `config.py`.

## T04 — Implement SecretManagerProvider with mocked client tests (REQ-3, REQ-5 GCP, REQ-7)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/secrets.py`
  - `backend/tests/core/test_secrets_manager_provider.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/core/test_secrets_manager_provider.py -v` — all green; no network calls (verified by asserting the mocked `SecretManagerServiceClient` constructor is called exactly once and no other `google.cloud` symbol is touched).
- **Description**:
  - Write failing test first. Module-level docstring in `test_secrets_manager_provider.py` MUST state: "All Secret Manager API calls in this test module are mocked via `unittest.mock`. No real GCP credentials are required and no network traffic is generated. CI must pass without `GOOGLE_APPLICATION_CREDENTIALS` set."
  - Test cases: (a) happy path — `access_secret_version` returns `payload.data=b"secret-value"`, `provider.get("DATABASE_URL")` returns `"secret-value"`; assert the resource name passed equals `projects/-/secrets/autointel-staging-database-url/versions/latest` (or equivalent derived form — document the exact format in the test); (b) `google.api_core.exceptions.NotFound` for a REQUIRED key → `MissingRequiredSecretError` including the env-var name, `"SecretManagerProvider"`, and the resource name; (c) `NotFound` for an OPTIONAL key → returns `None`; (d) `google.api_core.exceptions.PermissionDenied` → `SecretAccessDeniedError` whose message contains `"permission"` (case-insensitive) and the resource name; (e) UTF-8 decode of non-ASCII payload bytes works correctly.
  - Implement `SecretManagerProvider(env: str)` in `secrets.py`: lazy-import `google.cloud.secretmanager` and `google.api_core.exceptions` inside `__init__` / `get` so local-dev import of `secrets.py` never touches the GCP library. `get()` builds the resource name via `secret_name_for`, calls `access_secret_version`, decodes `payload.data` as UTF-8, maps exceptions per design.
  - Do NOT implement the factory yet; do NOT touch `config.py`.

## T05 — Implement get_secret_provider factory + ENVIRONMENT validation (REQ-3, REQ-9)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/secrets.py`
  - `backend/tests/core/test_secrets_factory.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest tests/core/test_secrets_factory.py -v` — all green.
- **Description**:
  - Write failing test first covering: (a) `get_secret_provider("local")` returns an `EnvSecretProvider` instance; (b) `get_secret_provider("staging")` returns a `SecretManagerProvider` instance bound to `"staging"`; (c) `get_secret_provider("production")` returns a `SecretManagerProvider` bound to `"production"`; (d) `get_secret_provider("prod")` raises `ValueError` whose message contains `"prod"` and lists `"local"`, `"staging"`, `"production"`; (e) `get_secret_provider("Production")` likewise rejected (case-sensitive); (f) `get_secret_provider("")` raises the same `ValueError`.
  - Implement `get_secret_provider(environment: str) -> SecretProvider` in `secrets.py` with a `_CANONICAL_ENVIRONMENTS: frozenset[str] = frozenset({"local","staging","production"})` module constant; raise `ValueError` with a message listing the sorted canonical set when the input is not in it.
  - Do NOT touch `config.py` yet.

## T06 — Wire Settings through the provider (REQ-1, REQ-6 integration, REQ-8)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/config.py`
  - `backend/tests/core/test_settings_integration.py`
  - `.env.example`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest tests/core/test_settings_integration.py -v` — all green; `cd backend && uv run python -c "from app.core.config import settings; print(settings.ENVIRONMENT)"` prints `local` without error when the new required env vars are set to placeholder values.
- **Description**:
  - Write failing integration test first in `test_settings_integration.py`:
    - REQ-1 / REQ-8: patch `os.environ` with all required secrets, instantiate `Settings()`, assert each required field is populated; wrap the provider in a spy (`unittest.mock.Mock(wraps=EnvSecretProvider())`) and assert `provider.get` is called exactly once per distinct key during construction; assert repeated access to `settings.database_url` does not trigger additional `provider.get` calls.
    - REQ-6: with `SENTRY_DSN` and `LOGFIRE_TOKEN` absent, assert `settings.sentry_dsn is None` and `settings.logfire_token is None` and `Settings()` does not raise.
    - REQ-8: assert `settings.ENVIRONMENT` and `settings.API_V1_STR` still read directly from env (not via the provider spy's call list).
    - REQ-9: with `ENVIRONMENT=prod`, assert `Settings()` raises a `pydantic.ValidationError` (Literal enforcement already in place from `backend-modular-layout`) before any provider code path runs.
  - Rewire `backend/app/core/config.py`:
    - Resolve `AUTH_SESSION_SECRET`, `AUTH_ADMIN_SEED_PASSWORD`, `DATABASE_URL`, `REDIS_URL`, `SENTRY_DSN`, `LOGFIRE_TOKEN` through `get_secret_provider(ENVIRONMENT)`.
    - Keep `API_V1_STR`, `BACKEND_CORS_ORIGINS`, `FRONTEND_HOST`, `PROJECT_NAME`, `ENVIRONMENT` as direct-env fields.
    - Replace the ad-hoc `SECRET_KEY = secrets.token_urlsafe(32)` default — required secrets must NOT have a generated default.
    - Preserve the `POSTGRES_*` local-compose fields but add a computed-field fallback that assembles `DATABASE_URL` from them only when `ENVIRONMENT == "local"` AND `DATABASE_URL` is unset, to keep Docker Compose usable without rewriting `.env`.
    - Keep the module-level `settings = Settings()` singleton to satisfy REQ-1's process-lifetime cache.
  - Update `.env.example` to add placeholder entries for `AUTH_SESSION_SECRET`, `AUTH_ADMIN_SEED_PASSWORD`, `DATABASE_URL`, `REDIS_URL`, `LOGFIRE_TOKEN`. Do NOT edit `.env` itself — deny-listed.
  - Do NOT touch `backend/app/main.py` or any module router.

## T07 — End-to-end integration test covering all REQs + static gates

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/core/test_settings_integration.py`
  - `backend/tests/core/test_secrets_env_provider.py`
  - `backend/tests/core/test_secrets_manager_provider.py`
  - `backend/tests/core/test_secrets_factory.py`
  - `backend/tests/core/test_secrets_name.py`
  - `docs/specs/secrets-wiring/notes.md`
- **Depends**: T06
- **Accept**: `cd backend && make check-backend` — ruff, ruff format --check, mypy, vulture, deptry, pytest all green; every REQ (1–9) maps to at least one test identified by a comment `# REQ-N` on the test function.
- **Description**:
  - Add an end-to-end test `test_end_to_end_all_reqs()` in `test_settings_integration.py` that walks: local-env startup with all required secrets present → `Settings()` constructs cleanly → provider spy shows exactly one call per required key; then same test parametrized with `ENVIRONMENT=staging` using a mocked `SecretManagerServiceClient` returning distinct values per resource name, asserting REQ-3 + REQ-7 end-to-end.
  - Audit all five test files and ensure every REQ-1..REQ-9 has a `# REQ-N` marker comment on at least one test function; fill any gap.
  - Run `make check-backend` and fix any mypy / ruff / vulture / deptry findings inside the feature's boundary. In particular: vulture may flag the `SecretProvider` Protocol — add it to the vulture allowlist at feature-level if already established, otherwise document in `notes.md` for the reviewer.
  - Append a "Final verification" section to `notes.md` listing the REQ-to-test mapping for the reviewer.
  - Do NOT expand the boundary beyond test files + `notes.md` — any code issues surfacing here that are outside this boundary must be flagged in `notes.md` and pause the loop per `CLAUDE.md` loop-safety.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty — to be filled by implementer after first attempt)

### T03 notes

- (empty — to be filled by implementer after first attempt)

### T04 notes

- (empty — to be filled by implementer after first attempt)

### T05 notes

- (empty — to be filled by implementer after first attempt)

### T06 notes

- (empty — to be filled by implementer after first attempt)

### T07 notes

- (empty — to be filled by implementer after first attempt)

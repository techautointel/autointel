# Design: GCP Secret Manager Client Wiring

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Introduce a small `SecretProvider` abstraction under `backend/app/core/secrets.py` with two concrete implementations — `EnvSecretProvider` (reads `os.environ` only; zero GCP imports on this branch) and `SecretManagerProvider` (calls `google.cloud.secretmanager.SecretManagerServiceClient.access_secret_version`). Selection is made by a pure factory keyed off the validated `ENVIRONMENT` slug (`local` → env; `staging`/`production` → Secret Manager). A single pure naming function (`secret_name_for`) encodes the `autointel-{env}-{kebab-name}` convention. Required-vs-optional classification lives in two module-level `frozenset`s consumed by both providers. `backend/app/core/config.py` is rewired so that all secret-backed fields are resolved through the provider exactly once at `Settings` construction time and cached via the module-level `settings` singleton. Required secrets raise `MissingRequiredSecretError` (subclass of `RuntimeError`); optional secrets return `None`. Secret Manager `PermissionDenied` maps to a distinct `SecretAccessDeniedError` carrying the resource name. Tests use `unittest.mock` to patch `google.cloud.secretmanager.SecretManagerServiceClient` — no real GCP calls, no credentials required in CI. The `google-cloud-secret-manager` dependency addition is human-gated; the implementer drafts the `pyproject.toml` diff into `notes.md` and pauses for human approval before the install lands.

## Architecture

```mermaid
flowchart LR
    A[Process start] --> B[Read ENVIRONMENT from os.environ]
    B --> C{validate slug}
    C -- invalid --> X[raise ValueError listing canonical set]
    C -- local --> D1[EnvSecretProvider]
    C -- staging/production --> D2[SecretManagerProvider]
    D1 --> E[Settings construction]
    D2 --> F[google-cloud-secret-manager client]
    F -->|access_secret_version| G[(GCP Secret Manager)]
    F --> E
    E --> H[module-level settings singleton cached for process lifetime]
    H --> I[downstream: db, redis, auth, observability]
```

## File plan

### Create

- `backend/app/core/secrets.py` — `SecretProvider` protocol, `EnvSecretProvider`, `SecretManagerProvider`, `secret_name_for(env_var, env)`, `get_secret_provider(environment)` factory, `REQUIRED_SECRETS` + `OPTIONAL_SECRETS` frozensets, `MissingRequiredSecretError`, `SecretAccessDeniedError`.
- `backend/tests/core/__init__.py` — empty package marker.
- `backend/tests/core/test_secrets_env_provider.py` — unit tests for `EnvSecretProvider` (REQ-2, REQ-5 local branch, REQ-6 local branch); asserts no `google.cloud.secretmanager` import occurs.
- `backend/tests/core/test_secrets_name.py` — unit tests for `secret_name_for` purity/mapping (REQ-4).
- `backend/tests/core/test_secrets_manager_provider.py` — unit tests for `SecretManagerProvider` using a mocked `SecretManagerServiceClient` (REQ-3, REQ-5 GCP branch, REQ-7). Module-level docstring documents the mocking strategy and the "no real GCP calls" invariant.
- `backend/tests/core/test_secrets_factory.py` — unit tests for factory selection by `ENVIRONMENT` (REQ-3 happy path, REQ-9 invalid slug).
- `backend/tests/core/test_settings_integration.py` — integration test covering REQ-1, REQ-8, REQ-9 end-to-end: patches `os.environ`, patches the GCP client for staging, asserts `Settings()` resolves all fields through the provider exactly once per key and that non-secret config (`ENVIRONMENT`, `API_V1_STR`) still reads direct from env.
- `docs/specs/secrets-wiring/notes.md` — implementer records the `pyproject.toml` dep diff for human approval, the rotation-restart ops pointer (per spec Non-goals bullet), and any per-task gotchas.

### Modify

- `backend/app/core/config.py` — rewire secret-backed fields (`AUTH_SESSION_SECRET`, `AUTH_ADMIN_SEED_PASSWORD`, `DATABASE_URL`, `REDIS_URL`, `SENTRY_DSN`, `LOGFIRE_TOKEN`) to resolve through `get_secret_provider(settings.ENVIRONMENT)`. Replace the current `SECRET_KEY = secrets.token_urlsafe(32)` default and ad-hoc `POSTGRES_*` composition with provider-resolved `DATABASE_URL` + `AUTH_SESSION_SECRET`. Preserve the existing `ENVIRONMENT: Literal["local","staging","production"]` (already satisfies REQ-9). Keep non-secret fields (`API_V1_STR`, `BACKEND_CORS_ORIGINS`, `FRONTEND_HOST`, `PROJECT_NAME`) reading directly from env.
- `backend/pyproject.toml` — **human-gated** — add `google-cloud-secret-manager>=2.18` to `[project].dependencies`. Implementer writes the diff into `notes.md` and pauses; human runs `uv add`.
- `.env.example` — add `AUTH_SESSION_SECRET`, `AUTH_ADMIN_SEED_PASSWORD`, `DATABASE_URL`, `REDIS_URL`, `LOGFIRE_TOKEN` entries (placeholders only; `SENTRY_DSN` already present). Keep the existing `POSTGRES_*` block for local Docker Compose convenience but comment the relationship to `DATABASE_URL`.

### Out of scope (do NOT touch in this spec)

- `backend/app/main.py` — downstream specs (`observability-wiring`, `sqlalchemy-setup`) consume `settings` directly; no wiring change needed here.
- `backend/app/modules/**` — no module code reads secrets today.
- `terraform-scaffold/**` — secret resources + SA bindings live in that spec.

## Data model

Pure Python, no ORM. Module-level shapes in `secrets.py`:

```python
REQUIRED_SECRETS: frozenset[str] = frozenset({
    "DATABASE_URL",
    "REDIS_URL",
    "AUTH_SESSION_SECRET",
    "AUTH_ADMIN_SEED_PASSWORD",
})
OPTIONAL_SECRETS: frozenset[str] = frozenset({
    "SENTRY_DSN",
    "LOGFIRE_TOKEN",
})

class SecretProvider(Protocol):
    def get(self, env_var_name: str) -> str | None: ...

class MissingRequiredSecretError(RuntimeError): ...
class SecretAccessDeniedError(RuntimeError): ...
```

Settings gains provider-resolved fields (types: `str` for required, `str | None` for optional). The existing `ENVIRONMENT: Literal[...]` already satisfies REQ-9.

## API contract

Internal-only feature — no HTTP surface. No OpenAPI delta. No `make generate-client` required.

## Test strategy

- **Unit (`EnvSecretProvider`)** — patch `os.environ`, assert passthrough; assert `google.cloud.secretmanager` is not imported on the local branch (use `sys.modules` introspection or `unittest.mock.patch.dict(sys.modules, ...)` with a `MagicMock(spec=...)` that raises on import). Cover `MissingRequiredSecretError` for absent required key; `None` for absent optional key.
- **Unit (`SecretManagerProvider`)** — patch `google.cloud.secretmanager.SecretManagerServiceClient` with `MagicMock`; stub `access_secret_version` to return an object with `payload.data = b"value"`. Cover: happy decode, `NotFound` → `MissingRequiredSecretError`, `PermissionDenied` → `SecretAccessDeniedError` with "permission" + resource name in message, UTF-8 decode correctness. No real GCP calls — asserted by the `MagicMock` call-count + absence of credentials in the test env.
- **Unit (`secret_name_for`)** — table-driven: `("SENTRY_DSN","staging")→"autointel-staging-sentry-dsn"`, `("DATABASE_URL","production")→"autointel-production-database-url"`, idempotent when called repeatedly.
- **Unit (factory)** — `get_secret_provider("local")` returns `EnvSecretProvider`; `"staging"`/`"production"` returns `SecretManagerProvider`; `"prod"` raises `ValueError` listing the canonical set (REQ-9); `"Production"` likewise (case-sensitive).
- **Integration (`Settings`)** — REQ-1 call-count assertion via provider spy; REQ-8 non-secret fields still read direct-from-env; REQ-9 invalid `ENVIRONMENT` rejected before provider code path runs; REQ-6 optional absence produces `None` without error.
- **Frontend / e2e** — none (internal backend feature).

Gate: `cd backend && make check-backend` (ruff, ruff format --check, mypy, vulture, deptry, pytest).

## Risks & rollback

- **Risk**: human-gated dep install blocks the loop on T02 if the human is not around.
  - **Mitigation**: T01 drafts the diff into `notes.md`; implementer pauses cleanly and the orchestrator surfaces the block per `CLAUDE.md` loop-safety. T02+ cannot start without the dep.
- **Risk**: test mocks drift from real `google-cloud-secret-manager` API (e.g., exception class paths move between versions).
  - **Mitigation**: import exception classes via `google.api_core.exceptions` (stable surface since 2.x); pin `>=2.18` in `pyproject.toml` so the mocked API shape is bounded; reviewer cross-checks against the pinned version.
- **Risk**: Rewiring `config.py` breaks existing local workflows that rely on `POSTGRES_*` env vars composing into `SQLALCHEMY_DATABASE_URI`.
  - **Mitigation**: accept `DATABASE_URL` as the canonical field; keep `POSTGRES_*` as non-secret local-compose convenience with a computed-field fallback that assembles `DATABASE_URL` from them when absent and `ENVIRONMENT=local`; covered in T05 integration test.
- **Risk**: Accidental secret logging via exception messages.
  - **Mitigation**: unit test asserts no secret *value* (only keys + resource names) appears in any raised exception message; enforced in `test_secrets_env_provider.py` and `test_secrets_manager_provider.py`.
- **Rollback**: `git revert` is safe — the change is additive (`secrets.py`) plus a refactor of `config.py`. If reverted before downstream specs consume the provider, no data/migration state is affected. After downstream specs land, rollback means reverting those specs first.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/backend-modular-layout/spec.md` — ✅ complete; `backend/app/core/` exists.

No other hard runtime dependency. `terraform-scaffold` is a cross-reference (provisions the GCP-side resources) but carries no runtime coupling into this spec.

## Decisions recorded

- `docs/decisions/0016-adopt-gcp-secret-manager-for-runtime-secrets.md` — source ADR for this feature.

# Spec: GCP Secret Manager Client Wiring

> **Slug:** `secrets-wiring`  **Priority:** P0  **Source:** `docs/decisions/0016-adopt-gcp-secret-manager-for-runtime-secrets.md`

## Summary

Wire a Secret Manager client abstraction into the backend so runtime secrets (Postgres URL, Redis URL, session signing key, admin seed password, and optional Sentry DSN / Logfire token) resolve from GCP Secret Manager in staging/production and from environment variables (populated by `.env` in local dev) — transparently. Introduces a `SecretProvider` abstraction in `backend/app/core/secrets.py` with an explicit, `ENVIRONMENT`-driven factory: local dev uses `EnvSecretProvider` (os.environ passthrough), staging/prod use `SecretManagerProvider` (GCP API with IAM-scoped, dedicated service account). Settings load once at startup and fail fast when required secrets are missing. Downstream consumers are subagents of this feature: `observability-wiring` (Sentry/Logfire), `sqlalchemy-setup` / `redis-setup` / `celery-setup` (connections), AUTH-2 (admin seed), and the session/auth stack.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

- **REQ-1**: WHEN the backend application starts, THE SYSTEM SHALL resolve all declared secrets exactly once via a `SecretProvider` instance and cache the resulting `Settings` object for process lifetime.
  - **Acceptance**:
    - A single call to the provider is made per secret key during startup (verified via test spy on the provider).
    - No runtime re-resolution path exists — rotation requires a process restart.
    - Repeated access to the resolved `Settings` returns the same cached values without additional provider calls.

- **REQ-2**: WHEN `ENVIRONMENT=local` (or unset and defaulting to `local`), THE SYSTEM SHALL use `EnvSecretProvider`, which returns values from `os.environ` without reading any `.env` file directly or calling GCP.
  - **Acceptance**:
    - `EnvSecretProvider.get("DATABASE_URL")` returns the value of `os.environ["DATABASE_URL"]`.
    - No module-level or call-time import of `google.cloud.secretmanager` occurs in the local branch (verified by patching/asserting import absence or via provider type assertion).
    - The provider does not invoke `python-dotenv`, `pydantic-settings`' `env_file` loader, or any other env-file mechanism from within `secrets.py`.

- **REQ-3**: WHEN `ENVIRONMENT` is any value other than `local` (i.e., `staging` or `production`), THE SYSTEM SHALL use `SecretManagerProvider`, which reads each secret via the GCP Secret Manager API using application-default credentials bound to a dedicated service account.
  - **Acceptance**:
    - Factory returns a `SecretManagerProvider` instance for `ENVIRONMENT in {"staging", "production"}`.
    - Each `get(env_var_name)` call issues one `access_secret_version` request against the derived resource name with version `latest`.
    - A test with a mocked `SecretManagerServiceClient` confirms correct resource-name construction and response decoding (UTF-8).

- **REQ-4**: WHEN resolving a secret name, THE SYSTEM SHALL map an env-var-style name to a Secret Manager resource via a single, pure naming function: `SENTRY_DSN` → `autointel-{env}-sentry-dsn` (lowercase, underscores → hyphens, prefixed with `autointel-` and the environment slug).
  - **Acceptance**:
    - `secret_name_for("SENTRY_DSN", env="staging")` returns `"autointel-staging-sentry-dsn"`.
    - `secret_name_for("DATABASE_URL", env="production")` returns `"autointel-production-database-url"`.
    - The function is the sole place where the naming convention is encoded (no inline string concatenation elsewhere in `secrets.py`).

- **REQ-5**: WHEN a required secret is missing at startup (absent env var in local; `NotFound` / `PermissionDenied` in Secret Manager), THE SYSTEM SHALL fail fast with a clear `RuntimeError` identifying the missing key, the provider used, and (for SecretManager) the fully-qualified resource name.
  - **Acceptance**:
    - Startup raises a typed exception (`MissingRequiredSecretError` subclassing `RuntimeError`, or equivalent) before FastAPI begins serving requests.
    - Error message includes the env-var name, the provider class name, and the resource name when applicable.
    - No silent fallback to empty string, `None`, or a hard-coded default occurs for required secrets.

- **REQ-6**: WHEN an optional secret is missing (`SENTRY_DSN`, `LOGFIRE_TOKEN`), THE SYSTEM SHALL return `None` and allow startup to proceed; downstream initializers are responsible for skipping integration.
  - **Acceptance**:
    - `Settings.sentry_dsn is None` when the secret is absent, and the application starts successfully.
    - No error log is emitted at `ERROR` level for missing optional secrets (at most `INFO` / `DEBUG`).
    - The required-vs-optional split is declared in one place (two module-level constants / frozensets in `secrets.py`) and consumed by both providers.

- **REQ-7**: WHEN `SecretManagerProvider` receives a `PermissionDenied` from the Secret Manager API, THE SYSTEM SHALL surface a distinct error indicating an IAM misconfiguration (not a missing secret), including the resource name.
  - **Acceptance**:
    - A mocked client raising `google.api_core.exceptions.PermissionDenied` produces an exception whose message contains "permission" and the resource name.
    - The raised exception type is distinguishable from the missing-secret error (different class or clearly different message prefix).

- **REQ-8**: WHEN configuring the application, the existing `Settings` / `BaseSettings` class in `backend/app/core/config.py` SHALL resolve secret-backed fields through the `SecretProvider` rather than reading them directly from env at field-definition time.
  - **Acceptance**:
    - All secret-classified fields (see required + optional sets below and in design.md) flow through the provider.
    - Non-secret config (e.g., `ENVIRONMENT`, `LOG_LEVEL`, `API_PORT`) continues to read directly from env and is unaffected.
    - Existing local-dev workflows (`.env` → pydantic-settings) continue to work with no changes to `.env.example` beyond what this spec adds.

- **REQ-9**: WHEN `ENVIRONMENT` is set to a value outside the canonical set `{local, staging, production}` (e.g., `prod`, `Staging`, `dev`), THE SYSTEM SHALL fail fast at startup with a validation error naming the offending value and listing the accepted values.
  - **Acceptance**:
    - `ENVIRONMENT=prod` raises a startup error mentioning `prod` and listing `{local, staging, production}`.
    - Case-sensitive: `Production` is rejected; only lowercase `production` is accepted.
    - Validation is wired to the `ENVIRONMENT` field in `Settings` (pydantic validator or `Literal` type) so no provider code paths are reached with an invalid slug.

## Secret classification

These two sets are the source of truth for `secrets.py` (module-level constants) and must match what `terraform-scaffold/modules/secrets/` provisions.

- **Required (startup fails with `MissingRequiredSecretError` if absent)**:
  - `DATABASE_URL` — Postgres connection string (drives `sqlalchemy-setup`)
  - `REDIS_URL` — Redis connection string (drives `redis-setup` and `celery-setup`)
  - `AUTH_SESSION_SECRET` — session cookie signing key (drives `auth-foundation`)
  - `AUTH_ADMIN_SEED_PASSWORD` — initial superuser seed password (drives AUTH-2)
- **Optional (resolver returns `None`; startup continues; downstream init skipped)**:
  - `SENTRY_DSN` — error tracking
  - `LOGFIRE_TOKEN` — Logfire observability

## Non-goals

- Creating actual secret resources in GCP Secret Manager (owned by `terraform-scaffold` module; values populated out-of-band by a human operator via `gcloud secrets versions add`).
- Creating the dedicated service accounts themselves (`autointel-api-sa@`, `autointel-worker-sa@`) or the per-secret `roles/secretmanager.secretAccessor` grants — these live in `terraform-scaffold/modules/secrets/`. This spec only codifies the contract that ADC resolves to such an SA.
- Automated secret rotation or hot-reload on rotation (post-launch per ADR-0016; MVP requires a Cloud Run redeploy or worker `systemctl restart` to pick up new versions).
- KMS / CMEK customization — GCP default at-rest encryption is accepted for MVP.
- Secret versioning semantics beyond `latest` (no pinning, no staged rollouts).
- Running against a real GCP project in CI tests (all GCP calls are mocked).
- Initializing Sentry / Logfire (consumed by `observability-wiring`).
- Writing the ops rotation-restart runbook itself (implementer adds a pointer in `docs/specs/secrets-wiring/notes.md` and `infra/terraform/README.md` at `/implement` time; full runbook content is out of scope here).

## Constraints

- **Dependency**: requires `google-cloud-secret-manager>=2.18` — **HUMAN-GATED** install (per `CLAUDE.md` loop-safety); the implementer must surface the `pyproject.toml` change for human approval, not execute `uv add` autonomously.
- **Stack**: must land under `backend/app/core/` per `backend-modular-layout` scaffold; no new top-level package.
- **Env loading**: `EnvSecretProvider` must NOT introduce a new env-loading mechanism — it reads `os.environ` only; whatever populates the environment (pydantic-settings, python-dotenv already in scaffold) is unchanged.
- **`.env` is deny-listed**: only `.env.example` may be edited to document any new env-var surface.
- **No real GCP calls in tests**: all Secret Manager API interactions in tests use mocks (`unittest.mock` or the library's test doubles). CI must pass with no GCP credentials.
- **Security**: raised exceptions and log messages must not include secret *values* — only keys and resource names.
- **Dependency direction**: `secrets.py` has no dependency on FastAPI, routers, or database modules; it is pure `core/`.
- **Environment slug**: canonical set is exactly `{local, staging, production}` (lowercase); matches Terraform workspace names from `terraform-scaffold`.

## Open questions

- [x] **RESOLVED 2026-04-24**: Required (fail-fast): `DATABASE_URL`, `REDIS_URL`, `AUTH_SESSION_SECRET`, `AUTH_ADMIN_SEED_PASSWORD`. Optional (resolver returns `None`): `SENTRY_DSN`, `LOGFIRE_TOKEN`. Documented as two explicit sets in `core/secrets.py` with type-safe accessors; missing required secret raises `RuntimeError` naming the specific secret. (Original: *Fail-fast required-secret list — Proposed required: `DB_PASSWORD`, `REDIS_PASSWORD`, `SESSION_SIGNING_KEY`. Proposed optional: `SENTRY_DSN`, `LOGFIRE_TOKEN`, `ADMIN_SEED_EMAIL`, `ADMIN_SEED_PASSWORD` (the seed pair may become required once AUTH-2 lands — confirm at plan time). Needs product/ops confirmation.*)
- [x] **RESOLVED 2026-04-24**: Dedicated `autointel-api-sa@<project-id>.iam.gserviceaccount.com` for Cloud Run; dedicated `autointel-worker-sa@<project-id>.iam.gserviceaccount.com` for the worker VM. Each receives `roles/secretmanager.secretAccessor` granted per-secret (not project-wide). SAs and grants are created in `terraform-scaffold/modules/secrets/`; this spec codifies the contract (dedicated SA discoverable via ADC) but does not provision them. (Original: *Service-account scoping — Cloud Run default SA vs. a dedicated `autointel-api-sa@` with per-secret `roles/secretmanager.secretAccessor`? Planner's recommendation: dedicated SA. Final binding lives in `terraform-scaffold`; this spec only needs the SA's credentials to be discoverable via ADC.*)
- [x] **RESOLVED 2026-04-24**: Rotation triggers a restart — Cloud Run auto-restarts on new deploy; the worker VM requires manual `systemctl restart autointel-worker` (or equivalent). Single-load-at-startup means no runtime refresh. Documented at implementation time in `infra/terraform/README.md` and `docs/specs/secrets-wiring/notes.md`; the full runbook content itself is out of scope for this spec. (Original: *Rotation trigger operator doc — On secret rotation, single-load at startup means a Cloud Run revision restart / GCE systemd restart is required to pick up the new version. Confirm this is documented in ops runbooks (this spec surfaces the need; it does not produce the runbook).*)
- [x] **RESOLVED 2026-04-24**: Canonical set is lowercase `{local, staging, production}`. Enforced via a validator on the `ENVIRONMENT` env var (see REQ-9) — invalid values (`prod`, `Production`, `dev`, …) error at startup before provider code paths are reached. Matches Terraform workspace names from `terraform-scaffold`. (Original: *Environment slug normalization — Does `ENVIRONMENT=prod` map to `autointel-prod-*` or is it normalized to `autointel-production-*`? Pin the canonical set: `{local, staging, production}`. Confirm.*)

## References

- `docs/scope.md` — contract scope
- `docs/decisions/0016-adopt-gcp-secret-manager-for-runtime-secrets.md` — source ADR
- `docs/decisions/0010-*` — Cloud Run + GCE + Cloud SQL deployment (secret consumers)
- `docs/decisions/0015-*` — Terraform (manages secret resources, not values)
- `docs/specs/backend-modular-layout/spec.md` — depends on scaffolded `core/`
- `docs/specs/terraform-scaffold/spec.md` — cross-reference (`modules/secrets/`, SA creation, IAM grants); no hard runtime dependency
- `docs/specs/observability-wiring/spec.md` — downstream consumer of `SENTRY_DSN`, `LOGFIRE_TOKEN`
- `CLAUDE.md` — loop-safety (`.env` deny-listed, dep installs human-gated)

## Change log

- 2026-04-24 — initial
- 2026-04-24 — all 4 open questions resolved; 4 required + 2 optional secrets enumerated, dedicated SAs, lowercase env slugs; spec ready for /plan.

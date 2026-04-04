# Design: Observability Wiring (Sentry + Logfire)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Consolidate all SDK bootstrap logic into a single module `backend/app/core/observability.py` that exposes one entry point `init_observability()`. The function is idempotent, defensive, and env-gated: both Sentry and Logfire only initialize when their respective credentials (`SENTRY_DSN`, `LOGFIRE_TOKEN`) are present and non-empty. When they are absent — the default local-dev posture — the function returns silently without any network traffic, which preserves the existing "boots without external services" contract. Each SDK is wrapped in a `try/except` that logs a stdlib `warning` and continues (REQ-6), so a malformed DSN or a Logfire outage can never take down the app. The module also exposes a lightweight `get_observability_status()` helper that reports initialization state without echoing secrets; this is consumed by a new `/api/v1/utils/observability-status/` route that lives next to the existing `health-check`. The existing ad-hoc `sentry_sdk.init(...)` call in `backend/app/main.py` is replaced by `init_observability()`. The Celery worker entry point (placeholder until `celery-setup` lands — see Risks) will call the same function. Settings are extended on `core/config.py` with `LOGFIRE_TOKEN`, `LOGFIRE_TRACES_SAMPLE_RATE`, and `GIT_SHA` fields, keeping all env → app mapping centralized. Dependency additions (`sentry-sdk[fastapi]>=2`, `logfire>=0.30`) are HUMAN-GATED: T01 writes the proposed `pyproject.toml` diff into `notes.md` for operator approval rather than invoking `uv add`.

## Architecture

```mermaid
flowchart LR
    ENV[Environment<br/>SENTRY_DSN, LOGFIRE_TOKEN,<br/>ENVIRONMENT, GIT_SHA] --> Settings[core/config.Settings]
    Settings --> Init[core/observability.init_observability]
    Init -->|DSN set| Sentry[sentry_sdk.init<br/>+ FastAPI/SQLA/Celery/Redis<br/>integrations]
    Init -->|token set| Logfire[logfire.configure<br/>+ auto-instrument<br/>+ ScrubbingOptions]
    Init -->|neither set| Noop[silent no-op<br/>local dev path]
    Main[app/main.py<br/>import-time] --> Init
    Worker[celery worker<br/>entry point] --> Init
    Client -->|GET /api/v1/utils/<br/>observability-status/| Route[routes/observability.py]
    Route --> Status[core/observability.<br/>get_observability_status]
    Status --> Response[JSON: per-SDK<br/>initialized flag +<br/>configured/unconfigured]
```

## File plan

### Create

- `backend/app/core/observability.py` — `init_observability()`, `get_observability_status()`, `PII_SCRUB_PATTERNS` constant, `_sentry_init()` + `_logfire_init()` private helpers, module-level `_state` dict tracking initialization outcome.
- `backend/app/api/routes/observability.py` — single `GET /observability-status/` route handler under `tags=["utils"]` with the `# TODO(auth-foundation): gate behind require_superuser` comment.
- `backend/tests/core/test_observability.py` — all unit tests for the module (env gating, PII scrub, status shape, failure path, worker hook, source-grep assertion).
- `backend/tests/api/__init__.py` — empty package marker if missing.
- `backend/tests/api/test_observability_status.py` — FastAPI TestClient route test asserting shape, HTTP 200, no secret leakage.

### Modify

- `backend/app/main.py` — replace the current inline `sentry_sdk.init(...)` block with `from app.core.observability import init_observability; init_observability()`. Keep the existing ordering (before `FastAPI(...)` construction).
- `backend/app/api/main.py` — register the new router under `/utils` (same prefix as `health`).
- `backend/app/core/config.py` — add `LOGFIRE_TOKEN: str | None = None`, `LOGFIRE_TRACES_SAMPLE_RATE: float = 0.1`, `GIT_SHA: str | None = None` settings fields. No change to `SENTRY_DSN` (already present).
- `.env.example` — add `LOGFIRE_TOKEN=`, `LOGFIRE_TRACES_SAMPLE_RATE=0.1`, `GIT_SHA=` entries; annotate the existing `SENTRY_DSN=` block to note it is optional for local dev.
- `docs/specs/observability-wiring/notes.md` — created in T01 with the proposed `pyproject.toml` diff for human approval (no code change yet).

### Out of scope (explicit non-edits)

- `pyproject.toml` / `uv.lock` — HUMAN-GATED. Implementer proposes the diff in `notes.md`; only a human runs `uv add sentry-sdk[fastapi]>=2 logfire>=0.30 && uv lock`.
- Celery worker module file — does not yet exist in the tree (owned by `celery-setup`). This spec adds a `# TODO(celery-setup)` hook site in `notes.md` and T07 validates via a **mocked import** that `init_observability()` is wired from any future `celery_app` module, rather than creating the worker module here.
- `.env` — deny-listed.
- Frontend — Sentry browser SDK explicitly out of scope per spec.

## Data model

No DB schema changes. One new in-memory structure in `core/observability.py`:

```python
_state: dict[str, dict[str, Any]] = {
    "sentry": {"initialized": False, "environment": "", "release": None, "dsn": "unconfigured"},
    "logfire": {"initialized": False, "environment": "", "token": "unconfigured"},
}
```

Response schema for the status endpoint (Pydantic model `ObservabilityStatus` in the route module):

```python
class SDKSentryStatus(BaseModel):
    initialized: bool
    environment: str
    release: str | None
    dsn: Literal["configured", "unconfigured"]

class SDKLogfireStatus(BaseModel):
    initialized: bool
    environment: str
    token: Literal["configured", "unconfigured"]

class ObservabilityStatus(BaseModel):
    sentry: SDKSentryStatus
    logfire: SDKLogfireStatus
```

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/utils/observability-status/` | — | `ObservabilityStatus` (200) | **temporarily open** — `# TODO(auth-foundation)` marker; flips to superuser once `auth-foundation` lands |

OpenAPI delta is auto-generated; frontend client regenerated via `make generate-client` (but no frontend consumer planned — operator tool).

## Test strategy

All tests run under `cd backend && uv run pytest` with **no network access**. Network isolation is enforced by mocking `sentry_sdk.init` and `logfire.configure`.

- **Unit — `tests/core/test_observability.py`**:
  - **REQ-1 happy & no-DSN branches**: `monkeypatch.delenv("SENTRY_DSN", raising=False)` → assert `init` mock not called; `monkeypatch.setenv("SENTRY_DSN", "https://abc@o0.ingest.sentry.io/0")` → assert `init` called once with the expected kwargs, and that integrations list includes `FastApiIntegration`, `SqlalchemyIntegration`, `CeleryIntegration`, `RedisIntegration`.
  - **REQ-2 happy & no-token branches**: same pattern with `LOGFIRE_TOKEN`.
  - **REQ-3 kwargs**: inspect the captured kwargs — `send_default_pii is False`, `traces_sample_rate == 0.1`, `profiles_sample_rate == 0.1`, `environment == "local"`, `release == "unknown"` (fallback) or `release == "abc123"` when `GIT_SHA` set.
  - **REQ-3 source-grep assertion**: `assert "send_default_pii=True" not in (Path(...)/"core/observability.py").read_text()`.
  - **REQ-4 PII scrubbing**: construct the scrubber callback (or inspect `ScrubbingOptions.extra_patterns`), pass the fixture attribute dict `{password, token, cookie, authorization, email, session, brand}`, assert the first six values redacted and `brand` preserved.
  - **REQ-4 sampling override**: `monkeypatch.setenv("LOGFIRE_TRACES_SAMPLE_RATE", "0.25")` → captured kwarg equals `0.25`.
  - **REQ-6 failure path**: mock `sentry_sdk.init` to raise `RuntimeError("boom")`; call `init_observability()`; assert no re-raise and `caplog` contains a `WARNING` record with text matching both `"sentry"` and `"RuntimeError"`. Repeat symmetrically for Logfire.
  - **REQ-7 worker hook**: patch `app.core.observability.init_observability` and assert that importing `app.core.observability` from a simulated worker context (a module-level import in a fixture) resolves to the same callable.
- **Integration — `tests/api/test_observability_status.py`**:
  - **REQ-5**: use `TestClient(app)`; assert HTTP 200, JSON matches `ObservabilityStatus` shape, and `str(response.content)` contains neither the raw DSN value nor the raw token value when env vars are set to obviously-unique sentinels (`"https://SENTINEL_DSN@example.com/0"`, `"SENTINEL_TOKEN"`).
  - Assert response in the unconfigured state returns `{"sentry": {"initialized": false, ..., "dsn": "unconfigured"}, "logfire": {..., "token": "unconfigured"}}`.
- **Frontend**: none — no UI consumer in this spec.
- **E2E**: none — operator-facing only.

## Risks & rollback

- **Risk — dependencies not installed before T02 test runs**: `sentry-sdk[fastapi]>=2` is present at `>=1.40.6`, so the major-version bump *might* be invoked transparently if a human runs `uv lock --upgrade`, but `logfire` is absent entirely. Until the human approves the `pyproject.toml` diff from T01, importing `logfire` will `ModuleNotFoundError`.
  - **Mitigation**: Tasks T02–T07 **mock both SDKs at the module level** using `sys.modules["logfire"] = MagicMock()` in a `conftest.py` fixture scoped to `tests/core/` and `tests/api/`. This lets the test suite stay green before the deps actually land. A smoke task (T08) is gated on the human install and runs a real `import` check.
- **Risk — Celery worker module does not yet exist**: The `celery-setup` spec owns the worker entry point. Today there is no `celery_app` to attach to.
  - **Mitigation**: REQ-7 is satisfied by (a) exporting `init_observability()` with a stable name, (b) a test that asserts the symbol is importable from `app.core.observability` and callable with no arguments, and (c) a `# TODO(celery-setup): call init_observability() in worker bootstrap` line appended to `notes.md`. The `celery-setup` implementer reads this hook.
- **Risk — logfire 0.30 API drift on `ScrubbingOptions`**: The constant name or constructor signature may have shifted in a later minor.
  - **Mitigation**: T04 includes a doc-check task where the implementer reads the installed `logfire.ScrubbingOptions` signature (once deps land) and records any deviation from the spec in `notes.md`. If `extra_patterns` is renamed, update the call site and the test together.
- **Risk — PII leak regression**: A future maintainer flips `send_default_pii=True`.
  - **Mitigation**: The source-grep test in T03 is a load-bearing guard. It fails CI the moment the string appears in the source.
- **Risk — import-time init_observability() slows Cloud Run cold start**: Both SDKs do network I/O on init.
  - **Mitigation**: The no-op fast path (no DSN, no token) returns in microseconds. Cold-start measurement is deferred to T08's smoke test (local + `ENVIRONMENT=local` without credentials → must complete `init_observability()` in <50ms).
- **Rollback**: `git revert <commit-range>` is safe; no DB migration. The status endpoint is additive (new route only). The only call-site change in `main.py` (replacing the ad-hoc `sentry_sdk.init`) is trivially revertible. If a human already ran `uv lock` for the deps, `git revert` on `pyproject.toml` + `uv lock` restores the pre-feature lockfile.

## Dependencies

Upstream specs that must be done first:
- `backend-modular-layout` — ✅ done (`backend/app/core/` exists).

Downstream specs this hooks into:
- `celery-setup` — will call `init_observability()` from the worker entry point (REQ-7 completion handoff).
- `auth-foundation` — will flip the `/observability-status/` route to `require_superuser` (REQ-5 auth completion handoff).
- `secrets-wiring` — provides `SENTRY_DSN` / `LOGFIRE_TOKEN` from GCP Secret Manager in production (transparent env swap; no change here).

## Decisions recorded

- `docs/decisions/0011-adopt-sentry-plus-logfire-for-observability.md` — source ADR (no new ADR needed).

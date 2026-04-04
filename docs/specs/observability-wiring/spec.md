# Spec: Observability Wiring (Sentry + Logfire)

> **Slug:** `observability-wiring`  **Priority:** P0  **Source:** `docs/decisions/0011-adopt-sentry-plus-logfire-for-observability.md`

## Summary

Wire the two observability SDKs chosen in ADR-0011 — **Sentry** (errors, crash reports, release tracking) and **Logfire** (structured logs, distributed traces) — into the FastAPI backend and Celery worker. Both SDKs are env-gated: if the DSN / token is absent (e.g. local dev without credentials) initialization is skipped silently and the app still boots. PII scrubbing is configured up-front because both tools send data to external SaaS, and the vehicle registry dataset contains anonymized owner attributes that must not leak. An operator-facing status endpoint reports whether each SDK actually initialized, without exposing secrets. Consumers are operators and on-call engineers — end users never interact with this feature directly.

## Requirements (EARS-lite)

- **REQ-1**: WHEN the FastAPI application boots, THE SYSTEM SHALL initialize Sentry if and only if `SENTRY_DSN` is set and non-empty in the environment.
  - **Acceptance**:
    - Booting with `SENTRY_DSN` unset does not raise, and `sentry_sdk.Hub.current.client` is `None` (or equivalent "not initialized" sentinel).
    - Booting with `SENTRY_DSN=<valid-looking-dsn>` calls `sentry_sdk.init(...)` exactly once with FastAPI, SQLAlchemy, Celery, and Redis integrations registered.
    - Redis integration is imported as `from sentry_sdk.integrations.redis import RedisIntegration` (sentry-sdk 2.x). See Q6 resolution.
    - Unit test uses `monkeypatch.setenv` + a mock of `sentry_sdk.init` to assert both branches.

- **REQ-2**: WHEN the FastAPI application boots, THE SYSTEM SHALL initialize Logfire if and only if `LOGFIRE_TOKEN` is set and non-empty in the environment.
  - **Acceptance**:
    - Booting with `LOGFIRE_TOKEN` unset does not raise and does not send any network traffic to Logfire.
    - Booting with `LOGFIRE_TOKEN=<token>` calls `logfire.configure(...)` and invokes the auto-instrumentations for FastAPI, SQLAlchemy v2, Celery, and Redis.
    - Unit test uses `monkeypatch.setenv` + a mock of `logfire.configure` to assert both branches.

- **REQ-3**: WHEN Sentry is initialized, THE SYSTEM SHALL configure it with `send_default_pii=False`, `traces_sample_rate=0.1`, `profiles_sample_rate=0.1`, `environment=<ENVIRONMENT>`, and `release=<GIT_SHA or "unknown">`.
  - **Acceptance**:
    - Recorded kwargs passed to the mocked `sentry_sdk.init` match the values above.
    - `release` is sourced from the runtime env var `GIT_SHA` (set by Cloud Run deploy from image label / CI variable); falls back to the literal string `"unknown"` when unset. No build-time baking. See Q3 resolution.
    - No code path in this feature passes `send_default_pii=True`; a lint-style assertion in the test file greps the `core/observability.py` source for `send_default_pii=True` and fails if found.

- **REQ-4**: WHEN Logfire is initialized, THE SYSTEM SHALL configure it with `environment=<ENVIRONMENT>`, `traces_sample_rate=<LOGFIRE_TRACES_SAMPLE_RATE or 0.1>`, and redact log attribute values whose keys match any of the PII patterns: `password`, `token`, `cookie`, `authorization`, `email`, `session`.
  - **Acceptance**:
    - A unit test emits a Logfire log event with attributes `{password, token, cookie, authorization, email, session, brand}`, captures the scrubber output, and asserts the first six values are redacted while `brand` is preserved.
    - The PII pattern list is defined in a single module-level constant (single source of truth).
    - Redaction is wired via `logfire.configure(scrubbing=logfire.ScrubbingOptions(extra_patterns=[...]))` (logfire 0.30+). See Q5 resolution.
    - Default `traces_sample_rate` is `0.1`; overridable via the `LOGFIRE_TRACES_SAMPLE_RATE` env var. See Q2 resolution.

- **REQ-5**: WHEN an operator calls `GET /api/v1/utils/observability-status/`, THE SYSTEM SHALL return a JSON payload describing whether each SDK is initialized, without exposing the DSN or token.
  - **Acceptance**:
    - Response shape: `{"sentry": {"initialized": bool, "environment": str, "release": str|null, "dsn": "configured"|"unconfigured"}, "logfire": {"initialized": bool, "environment": str, "token": "configured"|"unconfigured"}}`.
    - The response body contains neither the raw DSN nor the raw token (string assertion in test) — secret-bearing fields are reduced to the literal tokens `"configured"` / `"unconfigured"`.
    - Endpoint returns HTTP 200 in both initialized and un-initialized states.
    - **Auth posture**: endpoint requires superuser once `auth-foundation` lands (see Q4 resolution). Until then it is temporarily open and the route handler carries a `# TODO(auth-foundation): gate behind require_superuser` comment. The `auth-foundation` spec is responsible for adding the `Depends(get_current_active_superuser)` dependency.

- **REQ-6**: WHEN either SDK fails to initialize (e.g. malformed DSN, network error in `logfire.configure`), THE SYSTEM SHALL log a warning via the stdlib logger and continue booting the application.
  - **Acceptance**:
    - Test injects an `init` mock that raises; app startup still completes and the FastAPI app is importable/usable.
    - A `logging.WARNING` record is emitted containing the SDK name and the exception class.

- **REQ-7**: WHEN the Celery worker process starts, THE SYSTEM SHALL apply the same env-gated Sentry + Logfire initialization as the API process.
  - **Acceptance**:
    - The worker entry point (wherever `celery_app` is defined) imports and invokes the shared `core/observability.init_observability()` function.
    - A test asserts the worker bootstrap path calls the init function (mock + import-time assertion).

## Non-goals

- Log aggregation to GCP Cloud Logging or any other backend outside Sentry / Logfire.
- Custom dashboards, alerts, or metric pipelines beyond what the two SaaS tools provide out of the box.
- Frontend observability (Sentry browser SDK, session replay, web vitals) — deferred to a follow-up spec.
- Migrating existing `print()` / `logging.getLogger()` call sites to Logfire-native spans. Auto-instrumentation covers the framework layer; surviving call sites are to be enumerated in `notes.md` during implementation but not rewritten here.
- Defining runtime alert routing, on-call rotations, or Sentry project / Logfire project provisioning (org-level ops, not code).
- Integrating with Secret Manager for production secret retrieval — owned by `secrets-wiring` spec. This spec reads from the existing Settings / env layer; `secrets-wiring` later swaps the backing provider transparently via the `SecretProvider` abstraction (see Q1 resolution).
- Adding `require_superuser` gating to `/observability-status/` — that decorator flip is owned by the `auth-foundation` spec (see Q4 resolution).

## Constraints

- **Runtime dependency install is HUMAN-GATED.** The implementer surfaces the additions to `pyproject.toml` (`sentry-sdk[fastapi]>=2`, `logfire>=0.30`) but does not run `uv add` / `uv lock` without human approval (per `CLAUDE.md` autonomous-loop safety rules).
- **`.env` is deny-listed.** Only `.env.example` may be edited to document the new `LOGFIRE_TOKEN`, `LOGFIRE_TRACES_SAMPLE_RATE` (optional, default `0.1`), and confirm existing `SENTRY_DSN`, `ENVIRONMENT`, `GIT_SHA` variables.
- **PII scrubbing is load-bearing.** `send_default_pii=True` must never appear in any code path. The vehicle registry contains anonymized owner attributes (see `docs/findings.md` privacy note on "Nuasmeninta") that must not be forwarded to either SaaS.
- **Three runtime contexts must work**: Cloud Run API (ADR-0010), GCE worker VM running Celery, local dev. Init code must be defensive — missing integrations (e.g. no Celery loaded in API-only process) must not raise.
- **Module boundary**: init lives in `backend/app/core/observability.py` (per ADR-0003 modular layout), called from `backend/app/main.py` on startup and from the Celery worker entry point.
- **No secret leakage**: neither logs nor the status endpoint may echo DSN or token values. Status endpoint reduces secret-bearing fields to `"configured" | "unconfigured"`.
- **Performance**: init overhead must be <500ms on cold start so Cloud Run cold-start SLOs (see ADR-0010) are not degraded.
- **Test boundary**: all tests live under `backend/tests/core/test_observability.py` and must pass `uv run pytest` without network access (all SDK calls mocked).

## Open questions

- [x] **Q1 — Secret Manager mapping** RESOLVED 2026-04-24: Defers to `secrets-wiring` spec — the `SecretProvider` abstraction handles the env → Secret Manager mapping transparently. This spec reads from the existing Settings / env layer; `secrets-wiring` later swaps the backing provider without touching observability code. Cross-reference added here and to be added in `secrets-wiring` spec. *(Original: In production, `SENTRY_DSN` and `LOGFIRE_TOKEN` should come from GCP Secret Manager per ADR-0016, not raw env. How is the Secret-Manager-to-env mapping expressed (sidecar, startup shim, Cloud Run secret binding)? Likely resolved by `secrets-wiring` spec; this spec assumes the values arrive in the process env by the time `init_observability()` runs.)*

- [x] **Q2 — Logfire free-tier limits** RESOLVED 2026-04-24: Start at **10% `traces_sample_rate`** (matches Sentry's default). Adjust via the `LOGFIRE_TRACES_SAMPLE_RATE` env var if usage approaches tier limits. Planner pins the env-var name in `design.md`. *(Original: Auto-instrumentation on a chatty endpoint (e.g. the 2.4M-row ingest) may saturate the free tier. What is the current Logfire free-tier event cap, and is `traces_sample_rate=0.1` sufficient or do we also need per-span sampling hooks? Planner to confirm current pricing page at plan time.)*

- [x] **Q3 — Sentry release source** RESOLVED 2026-04-24: Use the **runtime env var `GIT_SHA`** set by Cloud Run deploy (from image label or CI variable). Fallback to the literal `"unknown"` if unset. No build-time baking. *(Original: Should `release` be baked into the image at build time via a `GIT_SHA` ARG, or injected at runtime via a Cloud Run env var set during deploy? Pick one in `design.md` — build-time is more reliable, runtime is easier to change.)*

- [x] **Q4 — Status endpoint auth** RESOLVED 2026-04-24: **Require superuser** once auth is live. Response excludes secrets (DSN / token redacted to `"configured" | "unconfigured"`). Before `auth-foundation` lands, the endpoint is temporarily open with a `# TODO(auth-foundation)` comment; the `auth-foundation` spec flips the `require_superuser` decorator. *(Original: Does `/api/v1/utils/observability-status/` require operator auth, or is it public (like a liveness probe)? If public, it must still not leak secrets (REQ-5 already covers that). Needs a product/security call before implementation.)*

- [x] **Q5 — Logfire redaction API** RESOLVED 2026-04-24: Use `logfire.configure(scrubbing=logfire.ScrubbingOptions(extra_patterns=[...]))` with patterns for `password`, `token`, `cookie`, `authorization`, `email`, `session`. Planner double-checks the API against logfire 0.30+ during implementation; if the constant name differs, update and note the deviation in `design.md`. *(Original: Exact mechanism for attribute redaction (scrubbing callback vs. built-in `scrubbing` config vs. OTel `SpanProcessor`) depends on the Logfire SDK version chosen. Planner pins a minor version and documents the chosen API in `design.md`.)*

- [x] **Q6 — Redis integration name** RESOLVED 2026-04-24: `from sentry_sdk.integrations.redis import RedisIntegration` (sentry-sdk 2.x), called alongside FastAPI, SQLAlchemy, and Celery integrations in the Sentry init block. If redis-py 5.x surfaces a breaking change, planner adjusts during implementation. *(Original: `sentry-sdk` exposes a `RedisIntegration`; Logfire's Redis instrumentation may come from `opentelemetry-instrumentation-redis`. Confirm the exact import paths and whether Redis instrumentation auto-activates or requires an explicit call. Planner to resolve.)*

## References

- `docs/decisions/0011-adopt-sentry-plus-logfire-for-observability.md` — source ADR
- `docs/decisions/0003-modular-monolith-layout.md` — placement of `core/observability.py` (depends-on: `backend-modular-layout` spec)
- `docs/decisions/0010-*` — GCP deployment targets (Cloud Run API + GCE worker)
- `docs/decisions/0016-*` — Secret Manager (source of production DSN/token)
- `docs/specs/secrets-wiring/` — owns the env → Secret Manager mapping (Q1 resolution)
- `docs/specs/auth-foundation/` — owns the `require_superuser` gate on `/observability-status/` (Q4 resolution)
- `docs/findings.md` — privacy note on anonymized ("Nuasmeninta") records, motivating PII scrubbing
- `.env.example` — existing `SENTRY_DSN` scaffold; `LOGFIRE_TOKEN` and `LOGFIRE_TRACES_SAMPLE_RATE` to be added

## Change log

- 2026-04-24 — initial spec drafted from ADR-0011 and user scope brief.
- 2026-04-24 — all 6 open questions resolved; Logfire 10% sampling, Sentry GIT_SHA runtime release, observability-status endpoint gated to superuser post-auth; spec ready for /plan.

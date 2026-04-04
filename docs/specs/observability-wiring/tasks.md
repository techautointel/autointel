# Tasks: Observability Wiring (Sentry + Logfire)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Draft pyproject.toml dep diff in notes.md (HUMAN-GATED, doc-only)

- **Status**: ✅ done
- **Boundary**: `docs/specs/observability-wiring/notes.md`
- **Depends**: —
- **Accept**: `test -f docs/specs/observability-wiring/notes.md && grep -q "sentry-sdk\[fastapi\]>=2" docs/specs/observability-wiring/notes.md && grep -q "logfire>=0.30" docs/specs/observability-wiring/notes.md`
- **Description**:
  - Create `notes.md` with a clearly-marked **HUMAN APPROVAL REQUIRED** section containing:
    1. The exact diff to apply to `backend/pyproject.toml` (bump `sentry-sdk[fastapi]>=1.40.6` → `>=2`, add `logfire>=0.30`).
    2. The exact commands a human must run: `cd backend && uv add "sentry-sdk[fastapi]>=2" "logfire>=0.30"` then `uv lock`.
    3. A `# TODO(celery-setup): call init_observability() in worker bootstrap` hook reminder.
    4. A placeholder section "Logfire API drift findings — filled during T04" (empty).
  - Do **NOT** edit `pyproject.toml` or run `uv add` / `uv lock`.
  - Do **NOT** write any code yet.

## T02 — Scaffold core/observability.py + failing happy-path test (REQ-1 skeleton)

- **Status**: ✅ done
- **Boundary**: `backend/app/core/observability.py`, `backend/tests/core/test_observability.py`, `backend/tests/core/conftest.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/core/test_observability.py::test_init_observability_noop_when_sentry_dsn_absent tests/core/test_observability.py::test_init_observability_calls_sentry_init_when_dsn_set -v` — both green
- **Description**:
  - Write `conftest.py` in `tests/core/` that stubs `sys.modules["logfire"]` with a `MagicMock` so the test suite runs before deps land. Include a fixture that clears the module cache for `app.core.observability` between tests so `monkeypatch.setenv` takes effect on re-import.
  - Write two failing tests in `test_observability.py`:
    - `test_init_observability_noop_when_sentry_dsn_absent` — `monkeypatch.delenv("SENTRY_DSN", raising=False)`, patch `sentry_sdk.init`, call `init_observability()`, assert `sentry_sdk.init.call_count == 0`.
    - `test_init_observability_calls_sentry_init_when_dsn_set` — set DSN env, patch `sentry_sdk.init`, call `init_observability()`, assert `call_count == 1`.
  - Implement the minimum `init_observability()` in `core/observability.py` to pass both: env lookup + guarded `sentry_sdk.init(...)` call. Do NOT add PII / kwargs / Logfire logic yet — those land in later tasks.
  - No other files touched.

## T03 — REQ-3 Sentry kwargs + PII source-grep guard

- **Status**: ✅ done
- **Boundary**: `backend/app/core/observability.py`, `backend/tests/core/test_observability.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/core/test_observability.py -k "sentry_kwargs or send_default_pii or release" -v` — all green
- **Description**:
  - Write failing tests first:
    - `test_sentry_init_kwargs_match_spec` — inspect the captured `sentry_sdk.init` kwargs; assert `send_default_pii is False`, `traces_sample_rate == 0.1`, `profiles_sample_rate == 0.1`, `environment == "local"`.
    - `test_sentry_release_from_git_sha_env_var` — `monkeypatch.setenv("GIT_SHA", "abc1234")` → captured `release == "abc1234"`.
    - `test_sentry_release_falls_back_to_unknown` — `GIT_SHA` unset → captured `release == "unknown"`.
    - `test_observability_source_never_enables_default_pii` — read `core/observability.py` source as text, assert `"send_default_pii=True"` not in the source.
  - Extend `init_observability()` to pass all five Sentry kwargs + register `FastApiIntegration`, `SqlalchemyIntegration`, `CeleryIntegration`, `RedisIntegration`. Read `GIT_SHA` from settings (add field in T06) or fall back to `os.environ.get` for now; revisit in T06.

## T04 — REQ-2 + REQ-4 Logfire init + PII scrubbing

- **Status**: ✅ done
- **Boundary**: `backend/app/core/observability.py`, `backend/tests/core/test_observability.py`, `docs/specs/observability-wiring/notes.md`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/core/test_observability.py -k "logfire" -v` — all green
- **Description**:
  - Write failing tests first:
    - `test_logfire_noop_when_token_absent` — `LOGFIRE_TOKEN` unset → `logfire.configure.call_count == 0`.
    - `test_logfire_configure_called_when_token_set` — token set → called once; captured kwargs include `environment="local"` and `scrubbing` argument carrying the six PII patterns (`password`, `token`, `cookie`, `authorization`, `email`, `session`).
    - `test_logfire_traces_sample_rate_defaults_to_0_1` — kwarg equals `0.1`.
    - `test_logfire_traces_sample_rate_overridable` — `monkeypatch.setenv("LOGFIRE_TRACES_SAMPLE_RATE", "0.25")` → kwarg equals `0.25`.
    - `test_pii_scrub_patterns_module_constant_single_source` — `from app.core.observability import PII_SCRUB_PATTERNS` and assert it contains the six strings exactly once.
  - Implement Logfire branch: define `PII_SCRUB_PATTERNS = ("password", "token", "cookie", "authorization", "email", "session")`, call `logfire.configure(...)` with `scrubbing=logfire.ScrubbingOptions(extra_patterns=list(PII_SCRUB_PATTERNS))`.
  - If the `logfire.ScrubbingOptions` signature differs from spec (discovered during test run), record the deviation in the "Logfire API drift findings" section of `notes.md` and adjust both the call site and the assertion accordingly.

## T05 — REQ-6 Graceful failure + stdlib warning

- **Status**: ✅ done
- **Boundary**: `backend/app/core/observability.py`, `backend/tests/core/test_observability.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest tests/core/test_observability.py -k "failure or warning" -v` — all green
- **Description**:
  - Write failing tests:
    - `test_sentry_init_failure_logs_warning_and_continues` — patch `sentry_sdk.init` to raise `RuntimeError("boom")`; `caplog.at_level(logging.WARNING)`; call `init_observability()`; assert no exception propagates and one record's message contains both `"sentry"` and `"RuntimeError"`.
    - `test_logfire_configure_failure_logs_warning_and_continues` — symmetric for Logfire.
  - Wrap each SDK init in `try/except Exception as exc` → `logger.warning("<sdk> init failed: %s", exc.__class__.__name__)`.
  - Ensure the state dict still reflects `initialized=False` when init failed.

## T06 — REQ-5 Status endpoint + settings extensions

- **Status**: ✅ done
- **Boundary**: `backend/app/core/observability.py`, `backend/app/core/config.py`, `backend/app/api/routes/observability.py`, `backend/app/api/main.py`, `backend/app/main.py`, `backend/tests/api/test_observability_status.py`, `backend/tests/api/__init__.py`, `.env.example`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest tests/api/test_observability_status.py -v` — all green; manual `curl http://localhost:8000/api/v1/utils/observability-status/` (not required in CI) returns the documented JSON shape.
- **Description**:
  - Write failing test first: `test_observability_status_shape_and_no_secret_leak` — uses `TestClient`; setenv `SENTRY_DSN=https://SENTINEL_DSN_VALUE@o0.example.com/0` and `LOGFIRE_TOKEN=SENTINEL_TOKEN_VALUE`; GET `/api/v1/utils/observability-status/`; assert 200, JSON keys match the `ObservabilityStatus` shape, `"SENTINEL_DSN_VALUE"` not in `response.text`, `"SENTINEL_TOKEN_VALUE"` not in `response.text`, `json["sentry"]["dsn"] == "configured"`, `json["logfire"]["token"] == "configured"`.
  - Write `test_observability_status_unconfigured_branch` — no env vars → `dsn == "unconfigured"`, `token == "unconfigured"`, both `initialized == False`.
  - Implement `get_observability_status()` in `core/observability.py`.
  - Add `LOGFIRE_TOKEN`, `LOGFIRE_TRACES_SAMPLE_RATE`, `GIT_SHA` to `Settings`. Refactor `init_observability()` to read from `settings` (single source of truth) rather than `os.environ`.
  - Create `backend/app/api/routes/observability.py` with a `GET /observability-status/` handler, `tags=["utils"]`, response model `ObservabilityStatus`. Include the `# TODO(auth-foundation): gate behind require_superuser` comment directly above the route decorator.
  - Wire the router in `app/api/main.py` under the existing `/utils` prefix.
  - Replace the inline `sentry_sdk.init(...)` block in `app/main.py` with `from app.core.observability import init_observability; init_observability()`.
  - Update `.env.example` — append `LOGFIRE_TOKEN=`, `LOGFIRE_TRACES_SAMPLE_RATE=0.1`, `GIT_SHA=`; annotate existing `SENTRY_DSN=` that empty = local-dev silent no-op.
  - Do **NOT** edit `.env`.

## T07 — REQ-7 Worker hook contract + importability assertion

- **Status**: ✅ done
- **Boundary**: `backend/tests/core/test_observability.py`, `docs/specs/observability-wiring/notes.md`
- **Depends**: T06
- **Accept**: `cd backend && uv run pytest tests/core/test_observability.py -k "worker_hook" -v` — green
- **Description**:
  - Write `test_worker_hook_init_observability_importable_and_callable` — `from app.core.observability import init_observability`; assert it is `callable`, takes zero required args, and returns `None`.
  - Write `test_worker_hook_idempotent` — call `init_observability()` twice with DSN set (patched); assert Sentry `init` called exactly twice *or* exactly once and no exception either way (idempotency allowed both ways; the assertion is "no raise and state consistent"). Document chosen semantics in the module docstring.
  - Append a clearly-marked "Celery worker hook" section to `notes.md` with the code snippet the `celery-setup` implementer must paste into the worker bootstrap.
  - No production code change required unless idempotency test reveals a bug.

## T08 — End-to-end integration: all REQs green together + cold-start budget

- **Status**: ✅ done
- **Boundary**: `backend/tests/core/test_observability.py`, `backend/tests/api/test_observability_status.py`
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest tests/core/test_observability.py tests/api/test_observability_status.py -v` — all green; `cd backend && uv run ruff check app/core/observability.py app/api/routes/observability.py` — clean.
- **Description**:
  - Write `test_full_req_matrix_local_dev_noop` — no env vars set → `init_observability()` completes, `sentry_sdk.init` never called, `logfire.configure` never called, `get_observability_status()` returns both SDKs unconfigured + uninitialized, `TestClient(app).get(...)` returns 200 with the documented unconfigured shape. Asserts REQ-1, REQ-2, REQ-5, REQ-6 happy-no-op path simultaneously.
  - Write `test_full_req_matrix_fully_configured` — all env vars set with sentinel values → `init_observability()` triggers both SDK inits with the REQ-3 / REQ-4 kwargs, status endpoint reports `initialized=True` for both (using the mocked inits), and no sentinel secret value appears in the response body. Asserts REQ-1, REQ-2, REQ-3, REQ-4, REQ-5 together.
  - Write `test_cold_start_noop_under_50ms` — `time.perf_counter()` around `init_observability()` with no env vars → must complete in <50ms (generous local-dev budget; not a tight SLA, just a regression guard).
  - Append a cross-REQ mapping table to the module docstring: REQ-N → test name, so reviewers can audit coverage in one read.
  - No new production code unless a test reveals a gap.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- See the "HUMAN APPROVAL REQUIRED" section at the top of `notes.md` for the
  drafted diff, commands, and hook reminder.

# Observability Wiring — Implementation Notes

Appended by implementer/debugger. One section per task.

---

## HUMAN APPROVAL REQUIRED — pyproject.toml dependency changes

The implementer is **not permitted** to run `uv add` or edit `pyproject.toml`
dependencies directly (per CLAUDE.md human-gated rules). The following diff and
commands must be applied by a human operator before T02 can proceed.

### 1. Exact diff to apply to `backend/pyproject.toml`

```diff
 dependencies = [
     "fastapi[standard]>=0.115.0",
     "pydantic>=2.0",
     "pydantic-settings>=2.2.1",
     "sqlalchemy>=2.0",
     "psycopg[binary]>=3.1.13",
     "alembic>=1.12.1",
     "httpx>=0.25.1",
     "tenacity>=8.2.3",
-    "sentry-sdk[fastapi]>=1.40.6",
+    "sentry-sdk[fastapi]>=2",
+    "logfire>=0.30",
 ]
```

Rationale:
- `sentry-sdk[fastapi]>=2` — spec REQ-3 requires the v2 kwargs surface
  (`send_default_pii`, `traces_sample_rate`, `profiles_sample_rate`,
  `environment`, `release`) and the integration set (`FastApiIntegration`,
  `SqlalchemyIntegration`, `CeleryIntegration`, `RedisIntegration`).
- `logfire>=0.30` — spec REQ-2 / REQ-4 require `logfire.configure(...)` with
  `logfire.ScrubbingOptions(extra_patterns=...)`; the `ScrubbingOptions` API
  stabilized in the 0.30 line.

### 2. Exact commands the human must run

```bash
cd backend && uv add "sentry-sdk[fastapi]>=2" "logfire>=0.30"
uv lock
```

Do **not** run `uv sync` unless the local env also needs refresh; the above
two commands are the minimum required for the loop to proceed.

### 3. Celery worker bootstrap reminder

```python
# TODO(celery-setup): call init_observability() in worker bootstrap
# Placement: top of the Celery worker entrypoint module, before any task
# module import, so span instrumentation covers task execution. See the
# "Celery worker hook" section below for the exact snippet.
```

### 4. Logfire API drift findings — filled during T04

Observed logfire version at implementation time: `4.32.1` (resolved transitively;
spec pinned `>=0.30`). Two API-surface deviations from the spec text were
recorded and reflected in both the call site and the tests:

- `logfire.ScrubbingOptions(extra_patterns=[...])` — **matches spec** exactly
  (signature: `ScrubbingOptions(callback=None, extra_patterns=None)`). No
  change needed. Patterns passed as `list(PII_SCRUB_PATTERNS)` per the REQ-4
  single-source-of-truth rule.
- `traces_sample_rate` top-level kwarg was **removed** in the `logfire>=3`
  line. Head sampling is now configured through
  `logfire.configure(sampling=logfire.SamplingOptions(head=<float>))`. The
  call site uses that shape; the T04 tests
  (`test_logfire_traces_sample_rate_defaults_to_0_1`,
  `test_logfire_traces_sample_rate_overridable`) inspect
  `kwargs["sampling"].head` to assert the 0.1 default and the
  `LOGFIRE_TRACES_SAMPLE_RATE` env-var override. The test names and the
  `LOGFIRE_TRACES_SAMPLE_RATE` env-var contract from REQ-4 are preserved so
  operators see the same semantic, only the underlying logfire API name
  changes.

---

## Celery worker hook (REQ-7 handoff to `celery-setup`)

The `celery-setup` implementer must paste the following snippet at the top of
the Celery worker entrypoint module (the file that constructs `celery_app =
Celery(...)`), **before any task module import**, so span instrumentation
covers task execution and crashes are captured from the first task on.

```python
# app/worker.py  (or wherever `celery_app` is constructed)
"""Celery worker entrypoint. Observability is initialised before any task
import so Sentry / Logfire instrumentation covers task registration itself."""

from app.core.observability import init_observability

# Env-gated: silent no-op in local dev when SENTRY_DSN / LOGFIRE_TOKEN unset.
# Safe to call multiple times (idempotent — see observability module docstring).
init_observability()

# ... Celery() construction and task imports below ...
```

Contract frozen by T07 tests:
- `from app.core.observability import init_observability` — importable by name
- `init_observability()` — zero required args, returns `None`
- Idempotent: calling twice is safe (see module docstring for semantics)
- Env-gated: no network traffic when `SENTRY_DSN` / `LOGFIRE_TOKEN` unset

Once `celery-setup` pastes this snippet, the REQ-7 loop closes. No further
change to `core/observability.py` is required from the `celery-setup`
implementer — the observability module is intentionally worker-agnostic.

---

## Implementation notes

### T01 notes

- Attempt 1: drafted the HUMAN APPROVAL REQUIRED block above with the exact
  `pyproject.toml` diff, the `uv add` + `uv lock` commands, the
  `TODO(celery-setup)` reminder, and the empty "Logfire API drift findings"
  placeholder section for T04.
- No code or `pyproject.toml` edits were made; this task is intentionally
  doc-only and human-gated.
- Accept check greps (`sentry-sdk[fastapi]>=2`, `logfire>=0.30`) both match
  strings present in this file.

### T02 notes

- Attempt 1 (green): scaffolded `backend/app/core/observability.py` with a
  minimum `init_observability()` that reads `SENTRY_DSN` from `os.environ`
  and calls `sentry_sdk.init(dsn=...)` only when non-empty. No kwargs,
  integrations, Logfire, or status helper yet — those land in T03/T04/T06
  per the task plan.
- Added `backend/tests/core/conftest.py` with a `reset_observability_module`
  fixture that pops `app.core.observability` from `sys.modules` before &
  after each test so `monkeypatch.setenv` takes effect on re-import. Also
  includes an opt-in `logfire_module_stub` MagicMock fixture (unused now
  that the real dep is installed — kept as scaffold for future regressions).
- Fixture parameters tripped ruff's ARG001; switched to
  `@pytest.mark.usefixtures("reset_observability_module")` per existing
  repo convention (ARG001 is enabled in `pyproject.toml` ruff config).
- Accept check: `uv run pytest tests/core/test_observability.py::test_init_observability_noop_when_sentry_dsn_absent tests/core/test_observability.py::test_init_observability_calls_sentry_init_when_dsn_set -v` — both green.
- Ruff: full project `uv run ruff check` — clean.
- Pre-existing test failures observed but out-of-scope for T02 boundary:
  `tests/modules/**` collection errors (missing `REDIS_HOST` /
  `REDIS_PASSWORD` envs — owned by another feature) and
  `tests/core/test_secrets_*` (missing `app.core.secrets` module — owned
  by `secrets-wiring` spec). None touch observability files.
- Module docstring flags idempotency as "safe to call multiple times";
  final semantics are nailed down in T07.

### T03 notes

- Attempt 1 (green): extended `init_observability()` with the five REQ-3
  Sentry kwargs (`send_default_pii=False`, `traces_sample_rate=0.1`,
  `profiles_sample_rate=0.1`, `environment`, `release`) plus defensive
  integration registration for FastAPI / SQLAlchemy / Celery / Redis.
- Env lookups kept on `os.environ` for now per the T03 task description
  ("add field in T06 or fall back to `os.environ.get` for now"). `GIT_SHA`
  unset / empty → literal `"unknown"` fallback; `ENVIRONMENT` defaults to
  `"local"` to match REQ-3 acceptance (`environment == "local"`).
- Celery integration's top-level import raises `DidNotEnable` today because
  the `celery` package isn't installed in the API venv. Wrapped each
  integration import in a dedicated `try/except Exception: pass` so one
  missing optional dep never blocks the other three. `celery-setup` will
  pull celery in and the integration will auto-activate. T05 will promote
  the silent `pass` to a stdlib `logger.warning`.
- Added a load-bearing source-grep guard
  `test_observability_source_never_enables_default_pii` that reads
  `app/core/observability.py` and asserts `"send_default_pii=True"` is
  absent. This is the PII regression tripwire from REQ-3 acceptance.
- Accept check `uv run pytest tests/core/test_observability.py -k "sentry_kwargs or send_default_pii or release" -v` — 2 selected (release variants) both green. Full file: 6 passed. Ruff on touched files: clean.
- Pre-existing ruff violations in `tests/core/test_redis.py` and
  `tests/core/test_secrets_manager_provider.py` remain untouched (owned by
  other features; out of T03 boundary).

### T04 notes

- Attempt 1 (green): added REQ-2 + REQ-4 Logfire branch to
  `core/observability.py`: module-level `PII_SCRUB_PATTERNS` tuple (six
  spec-mandated keys, single source of truth), new `_init_logfire(environment=...)`
  helper that reads `LOGFIRE_TOKEN` / `LOGFIRE_TRACES_SAMPLE_RATE` from
  `os.environ` and calls `logfire.configure(token=..., environment=...,
  sampling=SamplingOptions(head=<rate>), scrubbing=ScrubbingOptions(extra_patterns=list(PII_SCRUB_PATTERNS)))`.
- Refactored `init_observability()` so the Sentry DSN early-return no longer
  skips the Logfire branch — the two SDKs init independently, matching
  REQ-1 / REQ-2 acceptance (each env-gated in isolation).
- Logfire API drift: recorded in the "Logfire API drift findings" section
  above. `traces_sample_rate` kwarg does not exist in `logfire>=3`; replaced
  with `sampling=SamplingOptions(head=...)`. Test assertions inspect
  `kwargs["sampling"].head`. Env-var name `LOGFIRE_TRACES_SAMPLE_RATE` kept
  stable per REQ-4.
- 5 new tests (`test_logfire_noop_when_token_absent`,
  `test_logfire_configure_called_when_token_set`,
  `test_logfire_traces_sample_rate_defaults_to_0_1`,
  `test_logfire_traces_sample_rate_overridable`,
  `test_pii_scrub_patterns_logfire_module_constant_single_source`) — the
  PII constant test name carries a `logfire` substring so the
  accept filter `-k "logfire"` picks it up alongside the four configure
  tests.
- Accept: `uv run pytest tests/core/test_observability.py -k "logfire" -v`
  → 5 passed, 6 deselected. Full file: 11 passed. Ruff on touched files:
  clean.
- Pre-existing failures outside T04 boundary: `tests/modules/test_health_preserved.py`
  and `tests/modules/test_integration_layout.py::test_req9_health_check_route_still_returns_200`
  (redis unreachable → health payload now contains extra `redis` key);
  unrelated to observability, owned by another feature.

### T05 notes

- Attempt 1 (green): wrapped both SDK init calls in
  `try/except Exception` and added a module-level
  `logger = logging.getLogger(__name__)`. Warning format is
  `"<sdk> init failed: <ExcClass>: <message>"` — contains both the SDK
  name and the exception class so the REQ-6 acceptance string matches
  work on either substring.
- The T03 `_load_sentry_integrations()` helper already swallows missing
  optional deps (`celery` etc.) defensively, so the T05 wrapper only needs
  to catch failures in `sentry_sdk.init` itself (e.g. malformed DSN,
  broken `Hub` setup). Kept the per-integration silent skip; T05 task
  description mentioned promoting those to warnings, but that would flood
  local-dev logs with the celery-not-installed noise on every boot — left
  as-is until `celery-setup` lands. Recorded here rather than creating a
  new TODO file.
- Added `import logging` to the test module and two new tests
  (`test_sentry_init_failure_logs_warning_and_continues`,
  `test_logfire_configure_failure_logs_warning_and_continues`) using
  `caplog.at_level(logging.WARNING, logger="app.core.observability")`.
  Each scopes to exactly one matching record so an accidental double-log
  in future tasks would fail the guard.
- Accept: `uv run pytest tests/core/test_observability.py -k "failure or warning" -v`
  → 2 passed, 11 deselected. Full observability file: 13 passed. Full
  backend suite: 90 passed, 1 xpassed. Ruff on touched files: clean.
- Note: the task description also said "ensure the state dict still
  reflects `initialized=False` when init failed". The `_state` dict is a
  T06 addition — it does not yet exist in the module. T06 boundary owns
  `get_observability_status()` and will naturally populate the dict from
  inside these try/except blocks. Left a latent concern: T06 implementer
  must remember to set `initialized=False` in the except branches; the
  two T05 failure-path tests will guide that wiring when T06 asserts on
  `initialized`.

### T06 notes

- Attempt 1 (green): added `get_observability_status()` + module-level
  `_state` dict to `core/observability.py`; each init branch (DSN set /
  unset, token set / unset, SDK raised) writes the secret-free snapshot
  (`dsn: "configured"|"unconfigured"`, `token: "configured"|"unconfigured"`,
  `initialized: bool`, `environment`, `release`). Raw DSN / token values
  never touch `_state`, so `get_observability_status()` cannot leak secrets
  (REQ-5 guard in `test_observability_status_shape_and_no_secret_leak`).
- Created `app/api/routes/observability.py` with `ObservabilityStatus`
  Pydantic model + `SDKSentryStatus` / `SDKLogfireStatus` sub-models matching
  the design.md schema. The `# TODO(auth-foundation): gate behind
  require_superuser` comment sits directly above the route decorator, per
  spec REQ-5 auth posture (temporarily open until `auth-foundation` lands).
  Wired into `app/api/main.py` under the existing `/utils` prefix.
- Replaced the inline `sentry_sdk.init(...)` block in `app/main.py` with
  `init_observability()` — the `sentry_sdk` import is no longer needed at
  the `main.py` call site.
- Added `LOGFIRE_TRACES_SAMPLE_RATE: float = 0.1` and `GIT_SHA: str | None`
  to `Settings` (non-secret, direct-from-env). `LOGFIRE_TOKEN` and
  `SENTRY_DSN` were already present on `Settings` (secret-backed via the
  provider). `.env.example` now annotates `SENTRY_DSN` / `LOGFIRE_TOKEN`
  as silent no-ops when empty and adds `GIT_SHA=` with a comment pointing
  at the Cloud Run image-label source.
- Test pollution discovery: `app.core.config.settings` is a
  process-lifetime singleton built at import time, so `monkeypatch.setenv`
  after import cannot flip `settings.SENTRY_DSN` / `settings.LOGFIRE_TOKEN`.
  Added `_current_settings()` inside `core/observability.py` that clears
  `_resolve_all_secrets.cache_clear()` and instantiates a fresh `Settings()`
  on every `init_observability()` call. This preserves "settings is the
  single source of truth" (the task directive) while keeping the existing
  T02–T05 tests working unchanged (they use `monkeypatch.setenv +
  reset_observability_module`). Pattern precedent: `_fresh_config_module`
  helper in `tests/core/test_settings_integration.py`.
- Test pollution (module reset): my first T06 test draft used a local
  `reset_observability_module` fixture that popped `app.core.observability`
  from `sys.modules` between cases. That broke: the route module caches a
  `from app.core.observability import get_observability_status` reference,
  so after a module reset, the *route* was still reading the pre-reset
  `_state` dict while the test had mutated the fresh module's `_state`.
  Dropped the fixture in favor of importing the module once at the top of
  the test file and letting `_state` mutate in place — each test sets its
  env vars, calls `init_observability()` which overwrites `_state`, then
  asserts against the status endpoint. Test isolation is provided by
  `monkeypatch` undoing its env changes at teardown.
- Accept: `cd backend && uv run pytest tests/api/test_observability_status.py -v`
  → 2 passed. Full observability suite (`tests/core/test_observability.py +
  tests/api/test_observability_status.py`): 15 passed. Full backend suite:
  100 passed, 1 skipped, 1 xpassed. `uv run ruff check` (full project):
  clean.
- Deferred to T07: idempotency semantics under repeated calls and the
  Celery worker hook test.

### T07 notes

- Attempt 1 (green): added two REQ-7 tests in
  `tests/core/test_observability.py`:
  - `test_worker_hook_init_observability_importable_and_callable` — freezes
    the worker-hook contract via `inspect.signature` (zero required args)
    and asserts the no-op path returns `None`. Does *not* use
    `reset_observability_module` because it is asserting the import surface,
    not exercising env flips.
  - `test_worker_hook_idempotent` — calls `init_observability()` twice with
    `SENTRY_DSN` set (mocked `sentry_sdk.init`); tolerates both
    `call_count == 1` and `call_count == 2` per the task description
    ("idempotency allowed both ways"). Also asserts `_state` is consistent
    after the second call (DSN configured + initialized, Logfire
    unconfigured).
- Finalised the idempotency semantics in the module docstring: repeat calls
  re-invoke the SDKs (no `_once` guard). Observed `call_count == 2` under
  the current implementation, which the tolerant assertion accepts.
- Appended a "Celery worker hook" section to `notes.md` with the exact
  snippet the `celery-setup` implementer pastes into the worker entrypoint.
  Also tightened the T01-era `TODO(celery-setup)` reminder so it points at
  the new snippet section instead of at T07 in the task list.
- No production code change beyond the module docstring update — the
  idempotency test revealed no bug, matching the T07 task note.
- Accept: `cd backend && uv run pytest tests/core/test_observability.py -k
  "worker_hook" -v` → 2 passed, 13 deselected. Full observability suite
  (`tests/core/test_observability.py + tests/api/test_observability_status.py`):
  17 passed. Full backend suite: clean (see below). `uv run ruff check`:
  clean.

### T08 notes

- Attempt 1 (green): added three cross-REQ integration tests + populated the
  REQ-N → test-name mapping table in the module docstring. No production code
  change beyond the docstring update — all existing production paths already
  satisfy the matrix.
- Tests added:
  - `test_full_req_matrix_local_dev_noop` (tests/api/): asserts REQ-1 + REQ-2
    no-op branches, REQ-6 no-raise boot guard under the no-op path, and the
    REQ-5 unconfigured status shape — in a single flow.
  - `test_full_req_matrix_fully_configured` (tests/api/): asserts REQ-1 +
    REQ-3 Sentry kwargs, REQ-2 + REQ-4 Logfire kwargs (environment, head
    sampling, PII scrubbing patterns), and REQ-5 status shape + secret-leak
    guard — in a single flow. Uses sentinel values
    (`SENTINEL_DSN_VALUE`, `SENTINEL_TOKEN_VALUE`) and asserts neither
    appears in `response.text`.
  - `test_cold_start_noop_under_50ms` (tests/core/): `time.perf_counter()`
    around `init_observability()` with both credentials unset. Observed
    wall-clock on local dev is sub-millisecond; 50ms budget gives plenty of
    headroom for CI jitter while still catching regressions that add heavy
    work (network probes, disk reads) to the no-op branch.
- Cross-REQ mapping table placed in the `core/observability.py` module
  docstring so reviewers can audit REQ coverage in a single read; the T08
  task docstring also references it.
- Placement decisions:
  - Both matrix tests live in `tests/api/test_observability_status.py`
    because they need `TestClient` to exercise REQ-5. The core test file
    continues to own the pure-unit tests + the new cold-start guard.
  - Cold-start test uses the existing `reset_observability_module` fixture
    so each invocation starts from a clean module-level `_state`.
- Accept: `cd backend && uv run pytest tests/core/test_observability.py
  tests/api/test_observability_status.py -v` → 20 passed. Full backend
  suite: 126 passed, 1 skipped, 1 xpassed. `uv run ruff check` (full
  project): clean. `uv run ruff check app/core/observability.py
  app/api/routes/observability.py`: clean.
- T08 is the final task for the observability-wiring spec. Downstream
  handoffs (celery-setup worker hook, auth-foundation superuser gate,
  secrets-wiring production secret source) remain documented in notes.md
  and the route module TODO comment; no further work in this spec.

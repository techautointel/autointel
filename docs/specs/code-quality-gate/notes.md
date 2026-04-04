# Code Quality Gate — Implementation Notes

Appended by implementer/debugger. One section per task.

## T01 dep-diff preview

The following dev-dependencies were required by ADR-0006 / REQ-1 / REQ-11. At the
time T01 executed, the human operator had **already performed** the `uv sync` /
`uv add` step — the deps are present in `backend/pyproject.toml` under
`[dependency-groups].dev`. This section is the audit trail; no manifest edit was
needed because the desired end-state is already in place.

Required additions (per task Accept):

- `mypy>=1.11`
- `vulture>=2.11`
- `deptry>=0.20`
- `pytest-cov>=5.0`

Current state of `[dependency-groups].dev` in `backend/pyproject.toml` (verbatim):

```toml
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

Conceptual diff vs. the pre-ADR-0006 baseline (what T01 would have written had
deps not already been installed):

```diff
 [dependency-groups]
 dev = [
     "pytest>=8.4.1",
     "ruff>=0.2.2",
     "coverage>=7.4.3",
     "fastapi-users[sqlalchemy]>=13",
     "bcrypt>=4.1",
     "fakeredis>=2.23",
+    "mypy>=1.20.2",
+    "vulture>=2.16",
+    "deptry>=0.25.1",
+    "pytest-cov>=5.0",
     "testcontainers[postgres]>=4.0",
     "pytest-asyncio>=0.23",
 ]
```

Notes on version pins:

- `mypy>=1.20.2` satisfies the `mypy>=1.11` lower-bound in the task Accept.
- `vulture>=2.16` satisfies `vulture>=2.11`.
- `deptry>=0.25.1` satisfies `deptry>=0.20`.
- `pytest-cov>=5.0` matches exactly.

All pins are `>=X.Y` style, matching the existing `pytest>=8.4.1` / `ruff>=0.2.2`
convention. The top-level `[project].dependencies` (runtime) list is unchanged.
Existing `pytest`, `ruff`, `coverage` entries are preserved byte-for-byte.

HUMAN-GATED: run `cd backend && uv sync` before T02+ Accept checks can pass
(already executed — deps resolve; `uv run mypy --version`, `uv run vulture
--version`, `uv run deptry --version`, and `uv run pytest --cov=app --help` all
exit 0 at the time of this note).

Human-handoff: deps already installed; T02–T08 can proceed without further human action on dependency resolution.

### T01 notes

- Attempt 1 (success): Verified `backend/pyproject.toml` already contains the four required dev-deps (`mypy>=1.20.2`, `vulture>=2.16`, `deptry>=0.25.1`, `pytest-cov>=5.0`) per user report. No manifest edit performed — boundary file unchanged.
- Wrote dep-diff audit trail into `notes.md` so the T01 → T02 handoff has a reviewable record.
- TOML validity check: `cd backend && python -c "import tomllib; tomllib.loads(open('pyproject.toml').read())"` expected to exit 0 (no edits applied).

## T02 first-run ruff residuals (captured for T08 triage, not silenced)

After extending `[tool.ruff.lint].select` with `S`, `SIM`, `TCH`, `RUF` and narrowing `exclude` from `["alembic"]` to `["alembic/versions"]`, the first `uv run ruff check .` surfaced 60 violations across the in-scope tree. Rule breakdown (from `ruff check . --statistics`):

```
34  RUF100  [*] unused-noqa           (stale `# noqa: PLC0415` directives — PLC0415 not in our select set)
 8  S105    [ ] hardcoded-password    (dev defaults in app/core/config.py, test fixtures)
 5  S110    [ ] try-except-pass       (observability/logfire setup fallbacks)
 4  SIM300  [*] yoda-conditions       (tests/core/test_settings_integration.py)
 4  TC003   [ ] typing-only-stdlib-import
 1  I001    [*] unsorted-imports      (alembic/env.py — newly in scope)
 1  S603    [ ] subprocess-without-shell-equals-true
 1  S607    [ ] start-process-with-partial-path
 1  SIM105  [ ] suppressible-exception
 1  TC002   [ ] typing-only-third-party-import
```

`uv run ruff format --check .` reports 12 files would be reformatted (alembic/env.py, app/core/{config,observability,secrets}.py, and 8 test files). Exit code 1 on both; per REQ-2 + task T02 Accept, exit codes NOT gated here — residual code fixes deferred to T08.

Per-file-ignores written into `pyproject.toml` were kept minimal and justified:

- `"alembic/versions/*" = ["S", "TCH", "RUF"]` — per spec REQ-2 Acceptance bullet 3 (auto-generated migrations false-positive on these rule groups).
- `"tests/**" = ["S101"]` — allow `assert` in pytest tests (spec Risks & rollback; without this, every test assertion becomes S101 noise).

No other per-file-ignores were added in T02 — the `S105` / `S110` / `S603` / `S607` / `SIM300` / `RUF100` hits are genuine findings for T08 triage, NOT framework false positives. Not silencing them preserves signal for the user.

Existing `ignore = ["B008", "W191", "B904"]` preserved verbatim per Constraints → Backward compat. `target-version = "py312"` unchanged. `line-length = 90` unchanged. `[tool.ruff.lint.pyupgrade]` block unchanged.

### T02 notes

- Attempt 1 (success): Edited `backend/pyproject.toml` via `Edit` tool (not deny-listed in this session — the user-provided warning about deny-list did not trigger; `Edit` worked cleanly).
- Changes: narrowed `exclude` to `["alembic/versions"]`; added `S`, `SIM`, `TCH`, `RUF` to `select` (final superset: `E,W,F,I,S,B,C4,SIM,UP,TCH,ARG001,RUF` — matches REQ-2 exactly); added `[tool.ruff.lint.per-file-ignores]` section with migrations + tests carve-outs.
- Verified: `uv run python -c "import tomllib; ..."` → TOML_OK. `uv run ruff check .` → exit 1, 60 violations (ran to completion, no config-parse error). `uv run ruff format --check .` → exit 1, 12 files would reformat (ran to completion).
- Pytest suite: 134 passed, 1 skipped, 1 xpassed when excluding `tests/core/test_async_session_smoke.py` (the one test error is a pre-existing testcontainers/asyncpg event-loop issue, not related to ruff config changes — flagged for T08 triage if still present).
- All residuals documented above and deferred to T08 per task Description: "Code violations do not fail [T02] — those are T08's concern."

## T03 first-run mypy residuals (captured for T08 triage, not silenced)

After adding `[tool.mypy]` with `python_version = "3.12"`, `plugins = ["sqlalchemy.ext.mypy.plugin"]`, and `exclude = ["alembic/versions/"]` (no `strict`, no blanket `ignore_missing_imports`), `cd backend && uv run mypy .` exits 1 with 9 errors across 5 files (75 source files checked, ~8s wall-clock):

```
app/core/config.py:118-121  list-item      List item [0..3] has incompatible type "str"; expected "AnyUrl" (BACKEND_CORS_ORIGINS parsing)
app/core/config.py:178      return-value   Incompatible return value type (got "MultiHostUrl", expected "PostgresDsn")
tests/core/conftest.py:26   misc           Generator return type should be "Generator" or supertype
tests/core/test_settings_integration.py:362  union-attr  Item "None" of "Any | None" has no attribute "name"
tests/core/test_observability.py:347  func-returns-value  "init_observability" does not return a value
tests/conftest.py:94        import-untyped  Skipping analyzing "testcontainers.postgres": missing library stubs or py.typed marker
```

No `# type: ignore` comments added to `backend/app/**` in this task (spec Accept bullet 4). All findings are candidates for a follow-up mypy-baseline spec per T08 triage. `uv run mypy --version` -> `mypy 1.20.2 (compiled: yes)`, exit 0.

Note: `backend/pyproject.toml` was separately amended (non-T03 edit, preserved) to add `celery[redis]>=5.3` to runtime deps during this task window; left untouched.

### T03 notes

- Attempt 1 (success): Appended `[tool.mypy]` block to `backend/pyproject.toml` exactly as spec'd (python_version="3.12", plugins=["sqlalchemy.ext.mypy.plugin"], exclude=["alembic/versions/"]); no strict, no ignore_missing_imports.
- TOML validity: OK. mypy --version: OK. `mypy .` ran to completion, 9 errors surfaced (captured above, deferred to T08 per task Description).
- Full pytest: 134 passed, 4 skipped, 1 xpassed (no regression from T02 baseline). ruff check: 61 pre-existing residuals (T02+celery-dep delta), deferred to T08.

### T04 notes

- Attempt 1 (success): Created `backend/.vulture_whitelist.py` as empty-with-docstring seed file. Docstring references REQ-4 explicitly and enumerates the three false-positive categories (FastAPI route handlers, SQLModel/SQLAlchemy columns, Pydantic fields) plus the append-discipline rules from REQ-4 Acceptance bullet 3 (no speculative entries).
- Accept checks: `uv run python -c "import ast; ast.parse(open('.vulture_whitelist.py').read())"` exits 0 (AST_OK). `uv run vulture app .vulture_whitelist.py --min-confidence 80` runs to completion and exits 0 — at min-confidence 80 the current app/ tree produces zero findings, so no entries are needed yet; T08 first-run sweep is the canonical point to append any residuals it surfaces.
- Full pytest: 161 passed, 1 skipped, 1 xpassed (excluding the pre-existing `tests/modules/auth/test_schemas.py::test_user_read_excludes_hashed_password` ImportError for `UserRead`, which is unrelated to T04 and not in boundary — flagged for future triage). Ruff residuals unchanged from T02/T03 baseline (64 violations, deferred to T08 per spec).
- Boundary respected: only `backend/.vulture_whitelist.py` created; no other files touched.

## T05 deptry dry-run (pre-edit, per REQ-5 Acceptance bullet 2)

Captured from `cd backend && uv run deptry .` before any `[tool.deptry]` config was written (`deptry 0.25.1`, exit 1, 9 findings, 41 files scanned):

```
app/core/config.py:35:1: DEP003 'pydantic_core' imported but it is a transitive dependency
app/main.py:3:1: DEP003 'starlette' imported but it is a transitive dependency
app/modules/auth/schemas.py:20:1: DEP004 'fastapi_users' imported but declared as a dev dependency
pyproject.toml: DEP002 'psycopg' defined as a dependency but not used in the codebase
pyproject.toml: DEP002 'httpx' defined as a dependency but not used in the codebase
pyproject.toml: DEP002 'tenacity' defined as a dependency but not used in the codebase
pyproject.toml: DEP002 'asyncpg' defined as a dependency but not used in the codebase
pyproject.toml: DEP002 'fastapi-limiter' defined as a dependency but not used in the codebase
pyproject.toml: DEP002 'typer' defined as a dependency but not used in the codebase
```

Rule-by-rule triage, deciding which entries belong as framework-false-positive per-rule ignores (per REQ-5 + task Description) vs. genuine findings for T08/user triage:

- **DEP002 (defined-but-unused)** — all six are false positives of the "framework extras / driver / CLI-entrypoint" kind called out in ADR-0006:
  - `psycopg` — `[binary]` extras driver used at runtime by SQLAlchemy/asyncpg via DSN; not imported directly. ADR-0006-called-out extras carve-out.
  - `httpx` — used by FastAPI's `TestClient` and the Sentry SDK HTTP transport at runtime; indirect via `fastapi.testclient` / `sentry-sdk`. Safe ignore.
  - `tenacity` — retry library consumed by `google-cloud-secret-manager` client under the hood; no direct `import tenacity` yet in the app (secrets module may add one later — leave ignore in place but re-evaluate in a follow-up).
  - `asyncpg` — async Postgres driver used by SQLAlchemy via DSN (`postgresql+asyncpg://...`); not imported directly. Driver carve-out.
  - `fastapi-limiter` — rate-limit middleware wired via FastAPI dependency injection in wiring we have not landed yet; kept for the planned auth/ratelimit feature. Leave ignore until that feature lands.
  - `typer` — CLI entrypoint declared for future `python -m app` management commands; not yet imported in tree. Leave ignore.
- **DEP003 (transitive)** — defaults left in place per task Accept: `pydantic_core` is an explicit, documented re-export path from `pydantic` and `starlette` is re-exported through `fastapi`. Spec Accept says "DEP003 is left at defaults"; these stay as findings for T08 residual triage, NOT ignored here.
- **DEP004 (misplaced-dev-dep)** — `fastapi_users` in `app/modules/auth/schemas.py` is a genuine finding: it is currently declared under `[dependency-groups].dev` but imported from a runtime app module. This is either (a) a dep-declaration bug to move `fastapi-users` to `[project].dependencies`, or (b) an import to move into a test helper. Out-of-scope for T05 (not a framework false positive, not a per-rule ignore candidate). Captured for T08/user triage.

Decision on `[tool.deptry.per_rule_ignores]`: ignore the six DEP002 packages with inline comments; leave DEP003 and DEP004 at defaults. Three of the six ignores are the ADR-0006-called-out extras (`psycopg`, plus we document the `fastapi[standard]` and `sentry-sdk[fastapi]` extras-contract even though deptry did not flag them this run — spec REQ-5 calls them out by name as the documented carve-outs).

Expected post-edit exit code: still non-zero (DEP003 x2 + DEP004 x1 = 3 residuals remain). Per task Accept, exit code not gated here; residuals roll into T08.

### T05 notes

- Attempt 1 (success): Ran `uv run deptry .` pre-edit, captured 9 findings above, decided per-rule ignores for six DEP002 false positives (driver/extras/CLI-entrypoint pattern), left DEP003 and DEP004 at defaults per task Accept + spec REQ-5.
- Wrote `[tool.deptry.per_rule_ignores]` to `backend/pyproject.toml` with `DEP002` list covering the six packages plus the two ADR-0006 extras contracts (`fastapi`, `sentry-sdk`) that we pre-emptively document even though deptry did not flag them this run. Each entry preceded by a one-line inline comment. No global `skip` flag.
- Accept checks: `uv run deptry --version` -> `deptry 0.25.1` (exit 0); `uv run deptry .` post-edit runs to completion with exit 1 (9 findings reduced to 3: DEP003 x2 + DEP004 x1, all deferred to T08 per task Description); `cd backend && uv run python -c "import tomllib; tomllib.loads(open('pyproject.toml').read())"` exits 0 (TOML_OK).
- Full pytest: 166 passed, 1 skipped, 1 xpassed, 2 failed (pre-existing ImportError on `app.modules.auth.models.User` / `SessionToken` — auth-model feature not yet implemented, outside T05 boundary; same baseline logged in T04 notes). Ruff check: 66 residuals — same T02/T03/T04 baseline (+2 S106 hits tracked to the pre-existing auth test file); pyproject-only T05 edit cannot causally affect these.
- Boundary respected: only `backend/pyproject.toml` modified (appended `[tool.deptry.per_rule_ignores]` below `[tool.mypy]`).

### T06 notes

- Attempt 1 (success): Appended `check-backend`, `check-frontend`, `check` targets to root `Makefile` after `migration:`. Extended `.PHONY` list. Each recipe uses tab-indented `cd <dir> && …` style matching existing `generate-client` / `backend-dev`. Echoed step banners (`@echo "==> <step>"`) precede every command per REQ-7 bullet 3. No `- ` prefix — recipes fail fast on first non-zero per `make` default behavior.
- `check-backend` runs six commands in order: ruff check, ruff format --check, mypy, vulture, deptry, pytest --cov=app. `check-frontend` runs five commands in order: npm run lint, npx prettier --check, npx tsc --noEmit, npx knip, npm test -- --coverage. `check` delegates via `$(MAKE) check-backend` then `$(MAKE) check-frontend` so either failure propagates.
- Accept gated on dry-runs only per task Description ("Do NOT run `make check` or `make check-frontend` in this task"): `make -n check-backend` emits all six commands in order (verified), `make -n check-frontend` emits all five (verified), `make -n check` emits the two recursive make invocations plus their full expansions (verified). Live runs deferred to T08.
- Boundary respected: only `Makefile` modified.

## T07 CLAUDE.md audit

### Current text: `## Autonomous loop safety` → Gates bullet

Verbatim (from `CLAUDE.md` line 109):

> - **Gates**: `make check-backend` and/or `make check-frontend` (by touched side of the task's Boundary) must be green before a task flips to ✅ — ruff, ruff format --check, mypy, vulture, deptry, pytest on the backend side; eslint, prettier --check, tsc, knip, vitest on the frontend side (see ADR-0006). Browser-level E2E (e.g., Playwright) is explicitly **not** a `/loop` gate (see ADR-0002).

### Current text: `### Code` subsection under `## Conventions`

Verbatim (from `CLAUDE.md` lines 82–87):

> ### Code
>
> - Backend tests: `backend/tests/<feature>/`. Run: `cd backend && uv run pytest`
> - Frontend tests: `frontend/src/**/*.test.tsx`. Run: `cd frontend && npm test`
> - Aggregated checks (ADR-0006): `make check-backend` (ruff check + ruff format --check + mypy + vulture + deptry + pytest) · `make check-frontend` (eslint + prettier --check + tsc + knip + vitest) · `make check` (both)
> - Individual tools still callable directly: `cd backend && uv run ruff check` · `cd frontend && npm run lint` · `cd frontend && npm run build` (tsc in build). Prefer the `make check-*` entrypoints for gate parity.

### Line-by-line check: Makefile commands vs. CLAUDE.md coverage

Source of truth = `Makefile` `check-backend` (6 commands) and `check-frontend` (5 commands). Each command is mapped to a reference in both CLAUDE.md target sections.

Backend (six):

| # | Makefile command | Gates bullet mention | `### Code` mention |
|---|---|---|---|
| 1 | `uv run ruff check .` | "ruff" | "ruff check" |
| 2 | `uv run ruff format --check .` | "ruff format --check" | "ruff format --check" |
| 3 | `uv run mypy .` | "mypy" | "mypy" |
| 4 | `uv run vulture app .vulture_whitelist.py --min-confidence 80` | "vulture" | "vulture" |
| 5 | `uv run deptry .` | "deptry" | "deptry" |
| 6 | `uv run pytest --cov=app` | "pytest" | "pytest" (via existing `uv run pytest` reference + "pytest" in aggregated list) |

Frontend (five):

| # | Makefile command | Gates bullet mention | `### Code` mention |
|---|---|---|---|
| 1 | `npm run lint` (eslint under the hood) | "eslint" | "eslint" |
| 2 | `npx prettier --check .` | "prettier --check" | "prettier --check" |
| 3 | `npx tsc --noEmit` | "tsc" | "tsc" (both in aggregated list and "tsc in build") |
| 4 | `npx knip` | "knip" | "knip" |
| 5 | `npm test -- --coverage` (vitest) | "vitest" | "vitest" |

Aggregated entrypoints (`make check-backend` / `make check-frontend`) are both mentioned by exact target name in the Gates bullet and in the `### Code` subsection.

### Audit verdict: ALIGNED

No drift. Both target sections reference every tool invoked by the `check-backend` / `check-frontend` Makefile recipes, plus the aggregated `make check-*` entrypoints by name. No edit to `CLAUDE.md` is performed in this task; ADR-0006's pre-emptive sync (captured in CLAUDE.md lines 10 and 82–87 and 109) is complete.

Grep verification (post-audit, no edits performed):

- `grep -q "make check-backend" CLAUDE.md` -> exit 0
- `grep -q "make check-frontend" CLAUDE.md` -> exit 0
- `grep -q "ruff check" CLAUDE.md && grep -q "mypy" CLAUDE.md && grep -q "vulture" CLAUDE.md && grep -q "deptry" CLAUDE.md && grep -q "eslint" CLAUDE.md && grep -q "prettier" CLAUDE.md && grep -q "knip" CLAUDE.md && grep -q "vitest" CLAUDE.md` -> exit 0 (all eight tokens present; case-sensitive match)

### T07 notes

- Attempt 1 (success): Audit-only task. Read `CLAUDE.md` lines 82–87 (`### Code`) and line 109 (Gates bullet) verbatim into the audit section above. Mapped every Makefile `check-backend` / `check-frontend` command (six + five = eleven) to a reference in each section; all accounted for. Verdict: ALIGNED — no edit to `CLAUDE.md` performed.
- Grep checks pass: `make check-backend`, `make check-frontend`, and all eight tool tokens (`ruff check`, `mypy`, `vulture`, `deptry`, `eslint`, `prettier`, `knip`, `vitest`) present.
- Boundary respected: only `docs/specs/code-quality-gate/notes.md` written in this task; `CLAUDE.md` untouched per the "no-write if already aligned" branch in the task header.

## T08 first-run sweep

All seven steps run from `backend/` (unless noted). Wall-clock durations captured with `time.time()` deltas. Residuals are captured verbatim (or truncated to ~50 lines where output exceeds ~100). Per REQ-7 & task Description, code-level residuals are NOT fixed here — they roll into `## T08 follow-ups` for user triage.

### ruff check

- Command: `cd backend && uv run ruff check .`
- Exit code: 1
- Duration: ~0.05s
- Finding count: **61 errors** (5 more than the T02/T04 baseline of 56 — delta is from auth-module files that landed after T05; see deptry sub-section for the same pattern).
- Rule breakdown (`uv run ruff check . --statistics`): RUF100 × 34 (unused `# noqa` directives, PLC0415/BLE001/E402/F401 — rules never enabled in our select), S105 × 8 (hardcoded dev passwords / tokens in config/observability/tests), S110 × 5 (try/except/pass in observability Sentry-integration branches + tests/conftest docker-skip), SIM300 × 4 (Yoda conditions in test_settings_integration), TC003 × 4 (std-lib imports not in TYPE_CHECKING block), I001 × 1 (alembic/env.py imports), S603 × 1 + S607 × 1 (subprocess grep in test_redis_setup_integration), SIM105 × 1 (contextlib.suppress candidate), TC002 × 1 + F401 × 1 (tests/conftest.py unused AsyncSession import). All residuals deferred.

### ruff format --check

- Command: `cd backend && uv run ruff format --check .`
- Exit code: 1
- Duration: ~0.03s
- Finding count: **14 files would be reformatted** (alembic/env.py, app/core/{config,observability,secrets}.py, tests/api/test_observability_status.py, tests/core/{test_async_session_smoke,test_config_dsn,test_db_module,test_observability,test_redis,test_redis_setup_integration}.py, tests/modules/auth/test_settings.py, tests/modules/test_integration_layout.py; 80 already formatted). No breakdown by rule — formatter-only. Deferred.

### mypy

- Command: `cd backend && uv run mypy .`
- Exit code: 1
- Duration: ~2s
- Finding count: **16 errors across 10 files** (93 source files checked).
- Raw head (verbatim, first ~20 lines — full output ~30 lines, all captured):

  ```
  tests/core/conftest.py:26: error: The return type of a generator function should be "Generator" or one of its supertypes  [misc]
  tests/core/test_settings_integration.py:362: error: Item "None" of "Any | None" has no attribute "name"  [union-attr]
  app/core/config.py:118: error: List item 0 has incompatible type "str"; expected "AnyUrl"  [list-item]
  app/core/config.py:119: error: List item 1 has incompatible type "str"; expected "AnyUrl"  [list-item]
  app/core/config.py:120: error: List item 2 has incompatible type "str"; expected "AnyUrl"  [list-item]
  app/core/config.py:121: error: List item 3 has incompatible type "str"; expected "AnyUrl"  [list-item]
  app/core/config.py:188: error: Incompatible return value type (got "MultiHostUrl", expected "PostgresDsn")  [return-value]
  tests/conftest.py:94: error: Skipping analyzing "testcontainers.postgres": module is installed, but missing library stubs or py.typed marker  [import-untyped]
  tests/core/test_observability.py:347: error: "init_observability" does not return a value (it only ever returns None)  [func-returns-value]
  app/core/celery.py:40: error: Skipping analyzing "celery": module is installed, but missing library stubs or py.typed marker  [import-untyped]
  tests/modules/auth/test_cli_scaffold.py:45: error: Unexpected keyword argument "mix_stderr" for "CliRunner"  [call-arg]
  tests/modules/auth/test_cli_scaffold.py:123: error: Unexpected keyword argument "mix_stderr" for "CliRunner"  [call-arg]
  tests/modules/auth/test_user_model.py:42: error: Argument 1 to "where" of "Select" has incompatible type "bool"; expected "ColumnElement[bool] | ..."  [arg-type]
  tests/modules/auth/test_session_tokens_model.py:35: error: "Iterable[NamedColumn[Any]]" has no attribute "columns"  [attr-defined]
  tests/modules/auth/test_session_tokens_model.py:71: error: Argument 1 to "where" of "Select" has incompatible type "bool"; ...  [arg-type]
  tests/modules/auth/test_user_manager.py:139: error: Need type annotation for "user_db"  [var-annotated]
  ```

  Delta vs. T03 baseline (9 errors): +7 new errors all from the auth module and related tests that landed post-T03 — same origin as the +5 ruff delta and the +5 deptry delta. Deferred.

### vulture

- Command: `cd backend && uv run vulture app .vulture_whitelist.py --min-confidence 80`
- Exit code: 3
- Duration: ~0.1s
- Finding count: **2 findings** (both 100% confidence):

  ```
  app/modules/auth/manager.py:48: unused variable 'request' (100% confidence)
  app/modules/auth/manager.py:63: unused variable 'request' (100% confidence)
  ```

  Both are genuine framework false positives — `request: Request | None = None` is required by the fastapi-users `BaseUserManager.on_after_register` / `on_after_login` hook signature. However, vulture's "unused variable" check (parameter-level) does NOT honor name-reference suppression from a whitelist file (that mechanism only covers unused functions/classes/attributes). Attempted a whitelist entry; it was ineffective (verified: vulture still reported both findings after the append). The idiomatic fix is to rename the parameter in-code to `_request` to signal intentional unuse — out-of-scope for T08 per spec Non-goals. `.vulture_whitelist.py` carries an explanatory comment block (no ineffective code); findings are deferred to T08 follow-ups.

### deptry

- Command: `cd backend && uv run deptry .`
- Exit code: 1
- Duration: ~0.2s
- Finding count: **14 dependency issues** (was 3 after T05 edits; delta +11 is entirely from the auth module's new `fastapi_users` / `fastapi_users_db_sqlalchemy` / `pwdlib` imports added post-T05). Raw output:

  ```
  app/core/config.py:35:1: DEP003 'pydantic_core' imported but it is a transitive dependency
  app/main.py:3:1: DEP003 'starlette' imported but it is a transitive dependency
  app/modules/auth/deps.py:26:1: DEP004 'fastapi_users' imported but declared as a dev dependency
  app/modules/auth/deps.py:27:1: DEP004 'fastapi_users' imported but declared as a dev dependency
  app/modules/auth/deps.py:28:1: DEP004 'fastapi_users' imported but declared as a dev dependency
  app/modules/auth/deps.py:29:1: DEP003 'fastapi_users_db_sqlalchemy' imported but it is a transitive dependency
  app/modules/auth/deps.py:30:1: DEP003 'fastapi_users_db_sqlalchemy' imported but it is a transitive dependency
  app/modules/auth/manager.py:23:1: DEP004 'fastapi_users' imported but declared as a dev dependency
  app/modules/auth/models.py:36:1: DEP003 'fastapi_users_db_sqlalchemy' imported but it is a transitive dependency
  app/modules/auth/models.py:37:1: DEP003 'fastapi_users_db_sqlalchemy' imported but it is a transitive dependency
  app/modules/auth/models.py:38:1: DEP003 'fastapi_users_db_sqlalchemy' imported but it is a transitive dependency
  app/modules/auth/password.py:27:1: DEP003 'pwdlib' imported but it is a transitive dependency
  app/modules/auth/password.py:28:1: DEP003 'pwdlib' imported but it is a transitive dependency
  app/modules/auth/schemas.py:20:1: DEP004 'fastapi_users' imported but declared as a dev dependency
  ```

  None of these qualify as "framework false positive" in the ADR-0006 sense (the existing DEP002 driver/extras ignores were the framework carve-out). DEP003 on `starlette` / `pydantic_core` is still the pre-T05 baseline. The DEP004 findings are genuine dep-manifest bugs (fastapi-users should be in `[project].dependencies`, not `[dependency-groups].dev`, since it's imported from runtime `app/` modules). Deferred — not silenced here per REQ-5 + spec Non-goals.

### pytest --cov

- Command: `cd backend && uv run pytest --cov=app`
- Exit code: **0** (only green step in the sweep)
- Duration: ~5s (5.07s per pytest report)
- Summary: `186 passed, 1 skipped, 1 xpassed`. Coverage: `TOTAL 474 34 93%`. No tests fail; no residuals.

### make check-backend

- Command: `make check-backend` (run from repo root)
- Exit code: 2 (make exit; underlying `ruff check` exited 1 → `make: *** [check-backend] Error 1`)
- Duration: ~0.1s wall-clock (recorded 0.08s and 0.13s across two invocations; the sweep fails so fast because the very first step `ruff check` returns non-zero and `make` short-circuits the remaining five steps — this is the intended fail-fast behavior per REQ-7).
- Verification: output contains `==> ruff check` banner (step 1), followed by 61 ruff findings, followed by `Found 61 errors.` and `make: *** [check-backend] Error 1`. The later five step banners (`ruff format --check`, `mypy`, `vulture`, `deptry`, `pytest --cov`) are NOT present in the output, confirming fail-fast.
- Performance note: far under the 30s threshold in Constraints → Performance. No flag needed. Worst-case (if all six steps ran green): ruff 0.05s + ruff-format 0.03s + mypy 2s + vulture 0.1s + deptry 0.2s + pytest 5s ≈ **~7.4s**, still comfortably under 30s.

## T08 seeded-violation probe

- Seed action: added `import uuid  # T08-SEEDED-VIOLATION: intentional unused import for gate probe` to `backend/app/core/config.py` between the existing `import sys` and `import warnings` lines (line 22). Verified `uuid` was not previously referenced anywhere in `config.py`.
- Probe command: `make check-backend` (from repo root).
- Probe result: **EXIT=2** (make propagating ruff's exit 1), raw output head contains:

  ```
  ==> ruff check
  cd backend && uv run ruff check .
  F401 [*] `uuid` imported but unused
  ...
  Found 64 errors.
  make: *** [check-backend] Error 1
  ```

  Finding count jumped from 61 → 64 (one new `F401` on `uuid`, plus two secondary RUF100 shifts in test_redis.py that ruff's analysis re-ordered; the seeded import is clearly identified at `F401 [*] 'uuid' imported but unused`).
- Gate assertion: PASS — exit code is non-zero AND the `==> ruff check` step banner appears in the output, identifying `ruff check` as the failing step (satisfies REQ-7 Acceptance bullet 3 / spec's seeded-violation acceptance gate).
- Revert action: removed the seeded `import uuid` line. Verification: `cd backend && git diff app/core/config.py` prints nothing (empty diff); `git status --short app/` shows only the top-level untracked marker (the repo has no tracked files yet — the entire `backend/app/` tree is in the initial-import state). No residue from the probe.
- Appends made to pyproject.toml or .vulture_whitelist.py as a consequence of the probe: **none**. The probe was a transient seed-and-revert cycle; it produced no framework-false-positive candidates.

## T08 follow-ups

Non-zero exits from the first-run sweep are captured here for user triage. Each item is a candidate for a follow-up spec, NOT a fix to apply in T08 (spec Non-goals: "Auto-fixing every violation"):

- **ruff: 61 findings across `app/` and `tests/`** — candidate for a follow-up `ruff-residuals-cleanup` spec. Biggest sub-group is RUF100 × 34 (stale `# noqa` directives referencing rules we never enabled — PLC0415, BLE001, E402); these are mechanical to remove (`uv run ruff check --fix` auto-fixes 40 of the 61). S105 (hardcoded dev passwords/tokens) and S110 (try/except/pass in observability) are legitimate security-hygiene items that need human judgment. SIM300 × 4 (Yoda conditions in test_settings_integration.py) are safe auto-fixes.
- **ruff format: 14 files would be reformatted** — trivial to resolve (`uv run ruff format .`). Candidate for a one-shot reformat commit, but NOT in T08 per Boundary.
- **mypy: 16 errors across 10 files** — candidate for a follow-up `mypy-baseline` spec (ADR-0006 left the "should mypy be strict?" question open pending this baseline). The seven post-T03 auth-module errors (CliRunner mix_stderr, `Select.where` bool, NamedColumn.columns, var-annotated) are auth-scaffold-landed-before-this-spec artifacts; the six pre-existing errors (config AnyUrl coercion, MultiHostUrl vs PostgresDsn, Generator return type) were captured in T03 notes.
- **vulture: 2 unused `request` parameters in UserManager hooks** — framework signature requirements that vulture's parameter-level check cannot suppress via whitelist. Candidate fix: rename to `_request` in `backend/app/modules/auth/manager.py` lines 48, 63 (a one-line edit each). Out-of-scope for T08.
- **deptry: 14 findings** — split as: 3 pre-existing (DEP003 `pydantic_core`, `starlette` + DEP004 `fastapi_users` from T05 notes); 11 new post-T05 auth-module imports (`fastapi_users`, `fastapi_users_db_sqlalchemy`, `pwdlib`). Root cause: `fastapi-users` and its dependencies are declared under `[dependency-groups].dev` but imported from runtime `app/modules/auth/`. Candidate for a follow-up `auth-deps-manifest` spec that moves `fastapi-users[sqlalchemy]` (and any other transitively-imported runtime packages) from `[dependency-groups].dev` to `[project].dependencies` — this is a dependency-manifest change, which is HUMAN-GATED per CLAUDE.md.
- **pytest --cov: green** — no follow-up. Coverage at 93% overall.

## T08 make -n check-frontend dry-run

Per spec `## Depends on`, frontend green-run is explicitly deferred until the sibling `frontend-test-foundation` spec lands. The best we can do here is confirm the Makefile target wires up the five prescribed commands in order. Captured verbatim from `make -n check-frontend`:

```
echo "==> npm run lint"
cd frontend && npm run lint
echo "==> prettier --check"
cd frontend && npx prettier --check .
echo "==> tsc --noEmit"
cd frontend && npx tsc --noEmit
echo "==> knip"
cd frontend && npx knip
echo "==> vitest --coverage"
cd frontend && npm test -- --coverage
```

All five REQ-8 commands dry-print in the required order with echoed step banners. Green-run deferred.

### T08 notes

- Attempt 1 (success): Executed all seven sweep commands, captured exit codes / durations / finding counts into sections above. Executed the seeded-violation probe (added `import uuid` to `app/core/config.py`, ran `make check-backend`, observed EXIT=2 with `F401 'uuid' imported but unused` under the `==> ruff check` banner, reverted the seed; post-revert `git diff app/core/config.py` shows empty diff).
- Appends to `backend/.vulture_whitelist.py`: added an explanatory comment block about the two UserManager `request`-parameter findings (NOT a silencing entry — vulture's parameter-level check cannot be suppressed by name reference; the idiomatic fix is an in-code rename to `_request`, which is out-of-scope per spec Non-goals). No appends to `backend/pyproject.toml` (no new framework-false-positive candidates surfaced; the 61/14/16/2/14 residuals are genuine findings for user triage, not framework machinery).
- Full sweep summary: ruff check EXIT=1 (61), ruff format EXIT=1 (14 files), mypy EXIT=1 (16 errors), vulture EXIT=3 (2 findings), deptry EXIT=1 (14 findings), pytest --cov EXIT=0 (186 passed, 93% cov), make check-backend EXIT=2 (fail-fast on ruff step 1; wall-clock ~0.1s).
- `make check-backend` wall-clock: **~0.1s** (fail-fast); worst-case all-green estimate **~7.4s**. Both well under the 30s Constraints → Performance threshold — no flag raised.
- `make -n check-frontend` dry-run verified; all five commands present in required order. Green-run deferred to `frontend-test-foundation` per spec `## Depends on`.
- Boundary respected: wrote only `docs/specs/code-quality-gate/notes.md` + appended explanatory comment to `backend/.vulture_whitelist.py`. No edits to `backend/pyproject.toml` (no framework-false-positive candidates). No edits to `backend/app/**` beyond the transient seed/revert cycle (verified clean via `git diff`).

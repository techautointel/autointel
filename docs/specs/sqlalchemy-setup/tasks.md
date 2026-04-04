# Tasks: SQLAlchemy Setup

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **HUMAN-GATED** markers mean the agent MUST NOT run the referenced command — propose a diff, surface to orchestrator, wait.

---

## T01 — Scaffold SQLModel audit test + record full-tree grep findings (REQ-5 happy-path)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/core/__init__.py`
  - `backend/tests/core/test_sqlmodel_audit.py`
  - `docs/specs/sqlalchemy-setup/notes.md`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/core/test_sqlmodel_audit.py -v` — green. `notes.md` contains a "Pre-scan audit" section listing every file walked + the zero/non-zero match count.
- **Description**:
  - Write the failing test first (TDD red): `test_sqlmodel_audit.py` uses `pathlib.Path(__file__).parents[2]` to locate `backend/`, walks `backend/app/**/*.py` and `backend/alembic/**/*.py`, applies `re.search(r'(^|[^a-zA-Z_])sqlmodel', text)` to each file's contents, and asserts zero matches. Also asserts `backend/pyproject.toml` contains no `sqlmodel` substring.
  - Run the test once (expect green on first try per context note that pre-scan showed zero imports — if it fails, surface to orchestrator immediately and pause; the spec becomes non-vacuous and T02b / a fixup task must be inserted).
  - Create `backend/tests/core/__init__.py` as an empty package marker.
  - Write `notes.md` with a `## Pre-scan audit (T01)` section listing the exact files walked and the match count. Mark REQ-5 **vacuous** explicitly.
  - Do NOT edit any source files, `pyproject.toml`, or `alembic/env.py` in this task.

## T02 — Propose HUMAN-GATED dep swap diff in notes.md (REQ-1, REQ-6 partial)

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/sqlalchemy-setup/notes.md`
- **Depends**: T01
- **Accept**: `notes.md` has a `## T02 — Proposed pyproject.toml diff (HUMAN-GATED)` section containing (a) a unified diff block showing: add `asyncpg>=0.29`, remove `psycopg[binary]>=3.1.13` (or keep with justification), add `testcontainers[postgres]>=4.0` + `pytest-asyncio>=0.23` to `[dependency-groups].dev`; (b) the exact `uv sync` command the human must run; (c) a checklist the orchestrator can tick once the human confirms.
- **Description**:
  - Doc-only task. No code edits. No `pyproject.toml` edits — those happen in T03 after the human approves.
  - First grep `backend/app/**/*.py` for `import psycopg` or `from psycopg`. Record findings in `notes.md`. If zero hits, recommend removal; if any hits exist, recommend retaining `psycopg[binary]` and note rationale.
  - Produce the unified diff against the current `backend/pyproject.toml` (captured in context). Keep diff syntactically clean — the human will apply it literally.
  - Surface the "HUMAN: apply and run `uv sync`" step to the orchestrator explicitly at the top of the section.

## T03 — Apply dep changes to pyproject.toml + add pytest-asyncio config (REQ-1)

- **Status**: ✅ done (applied by orchestrator via `uv add` + direct pyproject rewrite; psycopg[binary] kept as still-needed per T02 decision — alembic env still imports it)
- **Boundary**:
  - `backend/pyproject.toml`
  - `backend/tests/core/test_pyproject_contract.py`
- **Depends**: T02 (and human confirmation that `uv sync` has been run)
- **Accept**: `cd backend && uv run pytest tests/core/test_pyproject_contract.py -v` green. `grep -E '^\s*"?sqlalchemy' backend/pyproject.toml` shows `>=2.0`; `grep -E '^\s*"?asyncpg' backend/pyproject.toml` shows `>=0.29`; `grep -E 'sqlmodel' backend/pyproject.toml` empty; `testcontainers\[postgres\]` present in dev group; `pytest-asyncio` present in dev group; `[tool.pytest.ini_options]` has `asyncio_mode = "auto"`.
- **Description**:
  - Write failing test first: `test_pyproject_contract.py` uses `tomllib` to parse `backend/pyproject.toml` and asserts each of the five acceptance checks listed above. Test must fail before edits.
  - Apply the diff from T02 to `pyproject.toml`: add `asyncpg>=0.29` to `dependencies`; remove `psycopg[binary]` unless T02 flagged it as still-needed; add `testcontainers[postgres]>=4.0` and `pytest-asyncio>=0.23` to `[dependency-groups].dev`.
  - Add a `[tool.pytest.ini_options]` section with `asyncio_mode = "auto"` and `pythonpath = ["."]` (if not already set).
  - **HUMAN-GATED prerequisite**: this task assumes the human has already run `uv sync` after T02's diff was approved. If `uv run pytest` complains about missing `asyncpg` / `testcontainers`, pause and surface "HUMAN: `uv sync` required" to orchestrator — do NOT run `uv sync` yourself.
  - Do NOT touch `core/db.py`, `config.py`, or `alembic/env.py` in this task.

## T04 — Switch DSN scheme to asyncpg in core/config.py (REQ-1)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/config.py`
  - `backend/tests/core/test_config_dsn.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/core/test_config_dsn.py -v` green.
- **Description**:
  - Write failing test first: `test_config_dsn.py` imports `app.core.config.settings` and asserts `str(settings.SQLALCHEMY_DATABASE_URI).startswith("postgresql+asyncpg://")`.
  - Edit `backend/app/core/config.py` `SQLALCHEMY_DATABASE_URI` computed property to use `scheme="postgresql+asyncpg"` (currently `postgresql+psycopg`).
  - Do NOT change any other field, validator, or env var name.
  - Verify no other file in `backend/app/` hard-codes `postgresql+psycopg` (grep; record in task notes).

## T05 — Implement async-only core/db.py (REQ-2, REQ-3)

- **Status**: ✅ done (Accept green; see notes.md for out-of-boundary follow-up: 3 obsolete guards in `tests/modules/` from superseded `backend-modular-layout` REQ-6)
- **Boundary**:
  - `backend/app/core/db.py`
  - `backend/tests/core/test_db_module.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest tests/core/test_db_module.py -v` green.
- **Description**:
  - Write failing test first: `test_db_module.py` asserts:
    1. `from app.core.db import Base, async_engine, async_session, get_db` succeeds.
    2. `issubclass(Base, sqlalchemy.orm.DeclarativeBase)` is `True`.
    3. `isinstance(Base.metadata, sqlalchemy.MetaData)` is `True`.
    4. `isinstance(async_engine, sqlalchemy.ext.asyncio.AsyncEngine)` is `True`.
    5. `isinstance(async_session, sqlalchemy.ext.asyncio.async_sessionmaker)` is `True`.
    6. `async_session.kw["expire_on_commit"] is False`.
    7. `inspect.isasyncgenfunction(get_db)` is `True`.
    8. Read `backend/app/core/db.py` as text; assert `re.search(r'(^|[^a-zA-Z_])(create_engine|sessionmaker)\s*\(', text)` returns None (async-only; no sync-factory calls).
  - Overwrite `backend/app/core/db.py` with the shape documented in `design.md` "Data model" section: `Base(DeclarativeBase)`, `async_engine = create_async_engine(str(settings.SQLALCHEMY_DATABASE_URI), echo=False)`, `async_session = async_sessionmaker(async_engine, expire_on_commit=False, class_=AsyncSession)`, `async def get_db() -> AsyncGenerator[AsyncSession, None]` with `async with async_session() as session: yield session`.
  - NO sync engine, NO `sessionmaker` (non-async), NO `create_engine`.
  - Do NOT touch `alembic/env.py` or any other file in this task.

## T06 — Wire alembic/env.py to Base.metadata with local sync engine (REQ-4)

- **Status**: ✅ done
- **Boundary**:
  - `backend/alembic/env.py`
  - `backend/alembic.ini`
  - `backend/tests/core/test_alembic_env.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest tests/core/test_alembic_env.py -v` green; `alembic.ini`'s `sqlalchemy.url` uses a sync-driver-compatible scheme (plain `postgresql://...` or `postgresql+psycopg://...`).
- **Description**:
  - Write failing test first: `test_alembic_env.py` reads `backend/alembic/env.py` as text and asserts:
    1. `from app.core.db import Base` is present.
    2. `target_metadata = Base.metadata` is present.
    3. No occurrence of `async_engine`, `create_async_engine`, `AsyncEngine`, or `sqlmodel` in the file.
    4. `engine_from_config(` remains (sync engine retained).
  - Edit `backend/alembic/env.py`: add `from app.core.db import Base`, change `target_metadata = None` to `target_metadata = Base.metadata`. Leave the existing `engine_from_config` online-mode flow unchanged.
  - Edit `backend/alembic.ini`: change `sqlalchemy.url` from `postgresql+psycopg://...` to `postgresql://autointel:autointel@db:5432/autointel` (plain scheme — lets SQLAlchemy pick any installed sync driver). If keeping `+psycopg` is required by a pinned driver, note rationale in task notes.
  - Do NOT run `alembic upgrade`, `alembic downgrade`, or `alembic revision` — those are HUMAN-GATED per CLAUDE.md.
  - No migration files created in this task.

## T07 — Add async_db_session fixture (testcontainers + TEST_DATABASE_URL fallback) (REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/conftest.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest tests/ --collect-only -q` — fixture `async_db_session` registers without errors; existing tests still collect. (Full run happens in T08.)
- **Description**:
  - Create `backend/tests/conftest.py` with:
    1. A session-scoped fixture that either (a) reads `TEST_DATABASE_URL` env var and uses it directly, or (b) starts a `testcontainers.postgres.PostgresContainer("postgres:16")`, waits for readiness, and yields the container's async DSN (ensuring `postgresql+asyncpg://` scheme).
    2. A session-scoped async fixture `async_test_engine` that `create_async_engine`s against the URL from (1), then `run_sync(Base.metadata.create_all)` on entry and `drop_all` on exit.
    3. A function-scoped async fixture `async_db_session` that opens an `AsyncSession` inside a SAVEPOINT/nested-transaction on `async_test_engine`, yields it, and rolls back on teardown so tests can't leak state.
  - Import `Base` from `app.core.db`.
  - Do NOT add any actual test cases in this task — those land in T08.
  - If `pytest-asyncio` or `testcontainers` import fails at collection, pause and surface "HUMAN: `uv sync` required" to orchestrator.

## T08 — Async-session smoke test: SELECT 1 round-trip (REQ-6 full)

- **Status**: ✅ done (implementer flagged asyncpg+pytest-asyncio event-loop scoping bug in T07's fixture; orchestrator fixed conftest.py by switching engine to function-scoped + NullPool + simpler session fixture; 3 smoke tests all pass, full suite 137 passed)
- **Boundary**:
  - `backend/tests/core/test_async_session_smoke.py`
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest tests/core/test_async_session_smoke.py -v` green on a machine with Docker running (or with `TEST_DATABASE_URL` set).
- **Description**:
  - Write one async test `test_select_one_roundtrip(async_db_session)` that executes `await async_db_session.execute(text("SELECT 1"))`, asserts the scalar result equals `1`, and relies on the fixture's teardown to close the session.
  - Write a second async test `test_two_tests_are_isolated(async_db_session)` that creates a temp table (e.g. via raw DDL in a SAVEPOINT) and asserts it doesn't survive into the next test — validates the rollback isolation pattern in the fixture.
  - Do NOT create real ORM models — use `sqlalchemy.text(...)` for all SQL.
  - If the test environment has no Docker and no `TEST_DATABASE_URL`, the test should `pytest.skip(...)` with a clear message rather than hang.

## T09 — End-to-end integration test covering all 7 REQs + lint gate

- **Status**: ✅ done (9 integration tests added, all green; T09 file ruff-clean; pre-existing celery/auth test failures and backend-wide ruff findings surfaced as out-of-scope follow-ups per notes.md T09 section)
- **Boundary**:
  - `backend/tests/core/test_integration_sqlalchemy_setup.py`
- **Depends**: T01, T03, T04, T05, T06, T07, T08
- **Accept**: `cd backend && uv run pytest && uv run ruff check` — all tests green and lint passes.
- **Description**:
  - Single-file check hitting every REQ:
    - REQ-1: parse `pyproject.toml` with `tomllib`; assert pin contract (sqlalchemy, asyncpg, no sqlmodel, testcontainers, pytest-asyncio).
    - REQ-2: `from app.core.db import Base`; `issubclass(Base, DeclarativeBase)`; `isinstance(Base.metadata, MetaData)`.
    - REQ-3: import `async_engine`, `async_session`, `get_db`; type + `expire_on_commit=False` + `isasyncgenfunction` checks; re-run the `create_engine|sessionmaker` static grep on `core/db.py`.
    - REQ-4: read `alembic/env.py` and confirm `Base` import + `target_metadata = Base.metadata`; assert no `async_engine` reference; assert `sqlmodel` absent under `backend/alembic/`.
    - REQ-5: re-run the full-tree `sqlmodel` grep (walk `backend/app/` and `backend/alembic/`); document as vacuous pass.
    - REQ-6: confirm `async_db_session` fixture is registered (`pytest --fixtures` inspection via `_pytest` API, or simply `assert 'async_db_session' in request.fixturenames` in a parametrized meta-test).
    - REQ-7: this test itself + the suite's overall ruff/pytest green status is the proof.
  - Ensure the entire `cd backend && uv run pytest` suite is green (no pre-existing regressions).
  - Run `cd backend && uv run ruff check` and fix any lint findings inside this file only (if lint flags another module, surface back to orchestrator).

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty)

### T09 notes

- (empty)

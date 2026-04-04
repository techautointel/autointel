# Design: SQLAlchemy Setup

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Populate the `backend/app/core/db.py` placeholder (left empty by `backend-modular-layout` T02) with a SQLAlchemy 2.x async-only data layer: a typed `DeclarativeBase` subclass named `Base`, an `async_engine` bound to `postgresql+asyncpg://...`, an `async_sessionmaker` with `expire_on_commit=False`, and an async `get_db` FastAPI dependency. Wire `backend/alembic/env.py` so `target_metadata = Base.metadata` using a locally-built sync engine (Alembic keeps its own sync URL — async engines cannot safely run online migrations without `async_engine.sync_engine` gymnastics that add no value for a human-gated workflow). Swap `psycopg[binary]` for `asyncpg>=0.29` in `pyproject.toml` (human-gated), and add `testcontainers[postgres]>=4.0` as a dev dep so tests spin an ephemeral Postgres 16 container per run (with `TEST_DATABASE_URL` as a CI escape hatch). The SQLModel migration requirement (REQ-5) is marked **vacuous** after the full-tree audit in T01 — no `sqlmodel` imports exist anywhere in `backend/`. No feature models, no migration files, no `alembic upgrade` runs.

## Architecture

```mermaid
flowchart LR
    A[FastAPI route] -->|Depends\nget_db| B[async_session\nAsyncSession]
    B --> C[async_engine\nasyncpg driver]
    C --> D[(Postgres 16)]
    E[alembic/env.py\nsync engine] -->|target_metadata| F[Base.metadata]
    G[core/db.py Base] --> F
    H[pytest fixture\nasync_db_session] -->|testcontainers\nor TEST_DATABASE_URL| C
```

## File plan

### Create

- `backend/tests/core/__init__.py` — package marker for core-level tests.
- `backend/tests/core/test_sqlmodel_audit.py` — REQ-5 vacuous audit test (grep-in-Python).
- `backend/tests/core/test_db_module.py` — REQ-2 + REQ-3 unit tests: `Base`, `async_engine`, `async_session`, `get_db` surface + types.
- `backend/tests/core/test_alembic_env.py` — REQ-4 static check: `alembic/env.py` imports `Base` from `app.core.db` and sets `target_metadata = Base.metadata`.
- `backend/tests/conftest.py` — root pytest conftest exposing the `async_db_session` fixture (testcontainers-primary, `TEST_DATABASE_URL` fallback) and an `event_loop` scope compatible with async fixtures.
- `backend/tests/core/test_async_session_smoke.py` — REQ-6 smoke test: acquires session, runs `SELECT 1`, closes cleanly; rolls back between tests.
- `docs/specs/sqlalchemy-setup/notes.md` — implementer log (pre-scan audit findings, human-gated diffs to apply).

### Modify

- `backend/pyproject.toml` — **HUMAN-GATED**: add `asyncpg>=0.29`, remove `psycopg[binary]` (or justify retention), add `testcontainers[postgres]>=4.0` to `[dependency-groups].dev`, plus `pytest-asyncio>=0.23` (required to run async fixtures/tests). Agent proposes unified diff in `notes.md`; human applies `uv sync`.
- `backend/app/core/db.py` — replace docstring-only placeholder with full async-only implementation: `Base(DeclarativeBase)`, `async_engine`, `async_session`, `async def get_db()`.
- `backend/app/core/config.py` — switch `SQLALCHEMY_DATABASE_URI`'s scheme from `postgresql+psycopg` to `postgresql+asyncpg` (one-line change; falls under the same HUMAN-GATED dep swap).
- `backend/alembic/env.py` — import `Base` from `app.core.db`, set `target_metadata = Base.metadata`, and derive a sync URL (strip `+asyncpg` or use `postgresql+psycopg2`/`postgresql` scheme) for `engine_from_config`. No async code in this file.
- `backend/alembic.ini` — keep `sqlalchemy.url` as a sync DSN (plain `postgresql://...` or retain `postgresql+psycopg://...` only if driver is kept for Alembic; default choice: switch to plain `postgresql://` so it works with whatever sync driver the user has locally). Requires small edit only.

### Not modified

- `backend/app/main.py` — no router / middleware changes (per spec boundary).
- `backend/app/modules/**` — no feature models created in this spec.
- `frontend/**` — zero frontend impact; OpenAPI surface unchanged.

## Data model

No ORM-mapped tables. `Base.metadata` is intentionally empty — first real table lands in a downstream feature spec (`auth-foundation`'s user model, or `ingestion`'s vehicles table).

```python
# backend/app/core/db.py — target shape
from collections.abc import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncSession, async_sessionmaker, create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from app.core.config import settings

class Base(DeclarativeBase):
    pass

async_engine = create_async_engine(str(settings.SQLALCHEMY_DATABASE_URI), echo=False)
async_session = async_sessionmaker(async_engine, expire_on_commit=False, class_=AsyncSession)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        yield session
```

## API contract

This spec adds no HTTP endpoints. The only "contract" is the Python import surface:

| Symbol | Module | Shape | Consumer |
|---|---|---|---|
| `Base` | `app.core.db` | `type[DeclarativeBase]` | module-level `models.py` in every feature |
| `async_engine` | `app.core.db` | `AsyncEngine` | health checks, rare raw SQL |
| `async_session` | `app.core.db` | `async_sessionmaker[AsyncSession]` | scripts, non-FastAPI callers |
| `get_db` | `app.core.db` | async generator yielding `AsyncSession` | FastAPI `Depends(get_db)` in routes |
| `target_metadata` | `alembic/env.py` | `Base.metadata` | `alembic revision --autogenerate` |

OpenAPI delta: **none**. No `make generate-client` needed.

## Test strategy

- **Unit (import-surface)**: `test_db_module.py` asserts `Base`, `async_engine`, `async_session`, `get_db` exist with correct types; asserts `get_db` is an async generator function; asserts `expire_on_commit=False`.
- **Unit (static audit)**: `test_sqlmodel_audit.py` walks `backend/app/` and `backend/alembic/` with `pathlib.Path.rglob` + `re.search(r'(^|[^a-zA-Z_])sqlmodel')` on every `.py`; REQ-5 vacuously satisfied if zero matches. `test_alembic_env.py` reads `env.py` as text and asserts the required imports/assignments.
- **Integration (smoke)**: `test_async_session_smoke.py` uses the `async_db_session` fixture to open a session, execute `SELECT 1`, and close cleanly. This exercises the real asyncpg driver end-to-end.
- **Fixture isolation**: `async_db_session` is session-scoped for the container lifecycle, function-scoped for the actual `AsyncSession` with a SAVEPOINT/rollback pattern so tests can't leak state. CI escape hatch: if `TEST_DATABASE_URL` is set, the fixture skips the container and connects directly.
- **Lint gate**: `cd backend && uv run ruff check` must remain green.
- **Out of scope**: frontend (vitest), e2e (playwright) — this spec has no UI surface.

## Risks & rollback

- **Risk**: `asyncpg` installed but `psycopg[binary]` removed could break any non-ORM caller (none identified in audit, but flag). **Mitigation**: T02 audit logs any `import psycopg` usage; if found, retain `psycopg[binary]` and note rationale in `notes.md`. **Rollback**: revert `pyproject.toml`; `uv sync` reinstalls.
- **Risk**: `testcontainers` requires Docker daemon running locally. On CI without Docker-in-Docker, fixture would hang. **Mitigation**: `TEST_DATABASE_URL` fallback; fixture checks env var first and skips container spin-up if set.
- **Risk**: Alembic's sync engine + async-only `core/db.py` drift — if someone later changes the DSN in `config.py` without updating `alembic.ini`, autogenerate breaks silently. **Mitigation**: document in `notes.md` that `alembic.ini`'s `sqlalchemy.url` must track `POSTGRES_*` env vars; follow-up task in a future spec can read env in `env.py`.
- **Risk**: `pytest-asyncio` version mismatch / event-loop-scope config. **Mitigation**: pin `>=0.23` (recent, stable), configure `asyncio_mode = "auto"` in `pyproject.toml` under `[tool.pytest.ini_options]` as part of T03.
- **Risk**: Human forgets to run `uv sync` after dep swap. **Mitigation**: T03 Accept criterion fails loudly with `ModuleNotFoundError: asyncpg`, signaling the human step.
- **Rollback**: `git revert <range>` — no schema changes were applied (no `alembic upgrade` was run), so there's nothing to undo in the database.

## Dependencies

Upstream specs that must be ✅ before this starts:

- `docs/specs/backend-modular-layout/spec.md` — supplies the `backend/app/core/` directory and the empty `db.py` placeholder. **Status: ✅ complete per context note.**

## Decisions recorded

- `docs/decisions/0005-use-sqlalchemy-over-sqlmodel.md` — primary source; this spec is its implementation.
- Sub-decisions locked in spec "Open questions" resolution (2026-04-24): **asyncpg** over `psycopg[async]`; **testcontainers-postgres** over shared CI DB; **async-only** in `core/db.py` (Alembic keeps its own sync engine). These are inline in the spec — no separate ADRs needed unless a later spec revisits them.

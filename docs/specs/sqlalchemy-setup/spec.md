# Spec: SQLAlchemy Setup

> **Slug:** `sqlalchemy-setup`  **Priority:** P0  **Source:** `docs/decisions/0005-use-sqlalchemy-over-sqlmodel.md`

## Summary

Install and configure SQLAlchemy 2.x as the backend ORM per ADR-0005, and migrate any existing SQLModel usage in the scaffold to plain SQLAlchemy 2.x. Delivers a declarative `Base`, an async engine + session factory, and Alembic wired to the SQLAlchemy metadata — but no feature models, no migration files, and no `alembic upgrade` runs. This is foundational plumbing consumed by every subsequent data-layer feature (DL-1, AUTH-*, DB-*). Used by backend implementers who will define module-level `models.py` under ADR-0003's modular-monolith layout.

Locked decisions (see resolved Open questions): **asyncpg** as the async driver, **testcontainers-postgres** as the primary test-DB strategy (with env-configured fallback), and **async-only** engine/session code in `app.core.db` (Alembic keeps its own sync engine in `alembic/env.py`).

## Requirements (EARS-lite)

- **REQ-1**: WHEN a developer inspects `backend/pyproject.toml`, THE SYSTEM SHALL declare `sqlalchemy>=2.0` and `asyncpg>=0.29` as runtime dependencies, with **no** `sqlmodel` dependency present. If `psycopg[binary]` is currently declared solely for ORM use, it SHALL be swapped for `asyncpg` (human-gated dep change).
  - **Acceptance**:
    - `grep -E '^\s*"?sqlalchemy' backend/pyproject.toml` matches a pin `>=2.0`.
    - `grep -E '^\s*"?asyncpg' backend/pyproject.toml` matches a pin `>=0.29`.
    - `grep -E 'sqlmodel' backend/pyproject.toml` returns no matches.
    - If `psycopg[binary]` remains in deps, a comment or ADR note justifies the retained non-ORM use; otherwise it is removed.
- **REQ-2**: WHEN the backend imports from `app.core.db`, THE SYSTEM SHALL expose a SQLAlchemy 2.x `DeclarativeBase` subclass named `Base` whose `metadata` attribute is the single source of truth for all ORM-mapped tables.
  - **Acceptance**:
    - `from app.core.db import Base` succeeds and `issubclass(Base, sqlalchemy.orm.DeclarativeBase)` is `True`.
    - `Base.metadata` is a `sqlalchemy.MetaData` instance.
- **REQ-3**: WHEN the backend imports from `app.core.db`, THE SYSTEM SHALL expose an async engine and an `async_sessionmaker` factory (e.g. `async_engine`, `async_session`), plus an async `get_db` dependency that yields an `AsyncSession` usable by FastAPI routes. **No sync engine or sync session factory is exposed from `app.core.db`.**
  - **Acceptance**:
    - `from app.core.db import async_engine, async_session, get_db` succeeds.
    - `async_session` is an instance of `sqlalchemy.ext.asyncio.async_sessionmaker` configured with `expire_on_commit=False`.
    - `get_db` is an async generator (`inspect.isasyncgenfunction(get_db)` is `True`).
    - `grep -E '(^|[^a-zA-Z_])(create_engine|sessionmaker)\s*\(' backend/app/core/db.py` returns no matches (async-only module).
- **REQ-4**: WHEN Alembic runs (`alembic revision --autogenerate`, offline or online), THE SYSTEM SHALL bind `target_metadata` to `Base.metadata` from `app.core.db` so that autogeneration sees the declarative base. Alembic's `env.py` retains its own sync engine factory (separate from `core/db.py`'s async factory) for running migrations.
  - **Acceptance**:
    - `backend/alembic/env.py` contains `from app.core.db import Base` and assigns `target_metadata = Base.metadata`.
    - `backend/alembic/env.py` constructs a sync engine locally (e.g. via `engine_from_config` or a sync URL) — it does **not** import an async engine from `app.core.db`.
    - No reference to `sqlmodel` or `SQLModel.metadata` remains anywhere in `backend/alembic/`.
    - `alembic check` (or equivalent dry-run command) exits 0 against an empty metadata (no tables yet).
- **REQ-5**: WHEN any file under `backend/app/` or `backend/alembic/` previously imported from `sqlmodel`, THE SYSTEM SHALL replace those imports with SQLAlchemy 2.x equivalents, preserving table names and column types byte-for-byte.
  - **Acceptance**:
    - `grep -rE '(^|[^a-zA-Z_])sqlmodel' backend/app/ backend/alembic/` returns no matches.
    - If pre-migration SQLModel table definitions existed, the planner's pre/post diff shows identical `__tablename__` values and identical column `type_`/`nullable`/`primary_key` attributes. Any drift blocks the task.
    - **Vacuous-satisfaction clause**: if the planner's full-tree audit (see Open question 1 resolution) confirms zero SQLModel imports exist, this REQ is marked **vacuous** in `tasks.md` (task present but no-op) rather than removed from the spec, preserving history.
- **REQ-6**: WHEN the backend test suite runs, THE SYSTEM SHALL provide an async DB session fixture using `testcontainers[postgres]>=4.0` as the primary strategy, with an env-configured `TEST_DATABASE_URL` fallback path for CI environments where testcontainers cannot run.
  - **Acceptance**:
    - `testcontainers[postgres]>=4.0` is declared as a dev dependency in `backend/pyproject.toml` (human-gated install).
    - A pytest fixture (e.g. `async_db_session`) exists under `backend/tests/` that yields an `AsyncSession` bound to `Base.metadata` against a container-managed Postgres matching the production major version (16).
    - The fixture honors `TEST_DATABASE_URL` if set in the environment, using the env-configured DB instead of spinning a container (documented escape hatch for CI).
    - `cd backend && uv run pytest` collects and executes at least one smoke test that opens the session, executes `SELECT 1`, and closes cleanly.
    - The fixture rolls back or drops state between tests so no cross-test leakage occurs.
- **REQ-7**: WHEN a developer runs `cd backend && uv run ruff check` and `cd backend && uv run pytest`, THE SYSTEM SHALL exit with status 0.
  - **Acceptance**:
    - Ruff reports no new violations introduced by this spec's changes.
    - Pytest green, including the REQ-6 smoke test.

## Non-goals

- **No Alembic migration files.** The first migration is deferred to whichever feature spec introduces a real table (e.g. AUTH-2's user model).
- **No `alembic upgrade` / `alembic downgrade` execution.** Migrations are human-gated per CLAUDE.md — agents surface the command for the human to run.
- **No feature models** (no `User`, `Vehicle`, `Session`, etc.). Only `Base` + session plumbing.
- **No query helpers, repository pattern, or CRUD abstractions.** Those land in module-level `services.py` per ADR-0003/0004 when features need them.
- **No sync engine in `app.core.db`.** Async-only per the locked decision; any pre-existing sync engine code in that module is removed. Alembic's internal sync engine is out of scope for this prohibition.
- **No CORS, auth middleware, or Docker Compose changes.** Those are separately gated.
- **No automated `uv sync` / dep install.** Dep additions (`asyncpg`, `testcontainers[postgres]`) are surfaced to the human; the implementer edits `pyproject.toml` only.

## Constraints

- **Stack**: SQLAlchemy 2.x with typed `Mapped[...]` annotations (ADR-0005). Postgres 16 (ADR-0001). Modular-monolith layout (ADR-0003).
- **Async-only driver**: `asyncpg>=0.29` is the locked choice. DSN scheme must be `postgresql+asyncpg://...` for the async engine.
- **Human-gated**:
  - `pyproject.toml` edits (dep add/remove/upgrade, including `asyncpg` add and any `psycopg` swap) — implementer proposes diff, human applies `uv sync`.
  - `testcontainers[postgres]` dev-dep install — human-gated.
  - `alembic upgrade` / `downgrade` — never executed inside the loop.
  - Any CORS/Docker Compose/auth change — out of scope here.
- **Backward compat (byte-for-byte)**: if the pre-migration scan finds SQLModel models, their `__tablename__`, column names, column types, nullability, PK/FK, and index definitions must survive the port. Planner produces a pre/post diff; any schema drift blocks the task.
- **Depends on `backend-modular-layout`**: the `backend/app/core/` directory must exist (stub from that spec) before `core/db.py` can land in its final form. If that spec is not yet complete, block until it is.
- **File boundary**: implementer may only touch `backend/pyproject.toml`, `backend/app/core/db.py`, `backend/alembic/env.py`, files under `backend/app/` that currently import `sqlmodel`, and new files under `backend/tests/`. No edits to `main.py`, routes, or other modules unless they currently import `sqlmodel`.
- **Kill switch respected**: per CLAUDE.md, loop halts if `.claude/KILLSWITCH` is present.

## Open questions

- [x] **RESOLVED 2026-04-24:** Planner runs `grep -r "sqlmodel" backend/` at plan time and records findings in `notes.md`. Pre-scan during spec drafting showed no SQLModel imports in `core/db.py`, `main.py`, or `alembic/env.py`; final audit happens at plan time. If zero SQLModel imports exist tree-wide, REQ-5 (SQLModel→SQLA migration) becomes a no-op and is marked "vacuous" in `tasks.md` rather than removed from the spec (keeps history). (*Original: Current SQLModel usage audit — planner must grep `backend/app/` and `backend/alembic/` for any `sqlmodel` imports and list every file + line before writing `design.md`. Current inspection of `backend/pyproject.toml`, `backend/app/core/db.py`, `backend/app/main.py`, and `backend/alembic/env.py` shows no SQLModel references and `sqlalchemy>=2.0` already pinned — but the planner must re-verify across the full tree (including `backend/app/api/`, `backend/app/core/config.py`, any module `models.py` stubs) before concluding the migration is a no-op.*)
- [x] **RESOLVED 2026-04-24:** **asyncpg**. Better performance, async-native, widely used with SQLAlchemy 2.x async engine. Pin as `asyncpg>=0.29` in `pyproject.toml`. If `psycopg[binary]` is currently declared, swap (HUMAN-GATED dep change). Rationale recorded in `design.md` at plan time. (*Original: Async-first driver confirmation — default is `asyncpg` per ADR-0005's async-capable direction and the scope note. The planner must confirm that (a) `backend/app/main.py` and all existing routes use `async def`, (b) `backend/app/core/config.py`'s `SQLALCHEMY_DATABASE_URI` scheme is compatible with `asyncpg` (`postgresql+asyncpg://...`) or needs adjustment, and (c) whether the existing sync engine in `core/db.py` still serves a caller. Note: the existing `backend/pyproject.toml` pins `psycopg[binary]>=3.1.13` — switching to `asyncpg` would be a dep swap (human-gated). If `psycopg` 3 async mode is preferred to avoid a dep change, planner should document the rationale in `design.md`.*)
- [x] **RESOLVED 2026-04-24:** **testcontainers-postgres**. Better isolation per-test-run, no shared-state bugs, matches production DB version. Install `testcontainers[postgres]>=4.0` as dev dep (HUMAN-GATED). An env-configured fallback (`TEST_DATABASE_URL`) is acceptable for CI if testcontainers can't run — planner documents the escape hatch in `design.md`. (*Original: Test DB strategy — `testcontainers[postgres]` gives hermetic isolation but adds a dev-deps install (human-gated). An env-configured `TEST_DATABASE_URL` pointing at a dedicated Postgres instance (e.g. from `docker-compose.yml`) avoids the install but requires infra to be up during test runs. Planner picks one and justifies. Implementer writes the fixture so it can be retargeted later without rewriting feature tests.*)
- [x] **RESOLVED 2026-04-24:** **async-only**. Drop any sync engine/session code; FastAPI + SQLAlchemy 2.x + asyncpg is all-async. Alembic keeps its sync connection (alembic upgrades don't run in the request cycle), so `alembic/env.py` keeps a sync engine factory separate from `core/db.py`'s async factory. (*Original: Sync engine retention — the existing `core/db.py` defines both a sync `engine` and an `async_engine`. Alembic online mode historically uses sync; under async, a common pattern is `async_engine.sync_engine` or a separate sync URL. Planner decides whether to keep the dual-engine pattern or drop sync entirely, and updates `alembic/env.py` accordingly.*)

## References

- `docs/scope.md` — contract scope
- `docs/findings.md` — data schema (informational; no tables defined here)
- `docs/decisions/0001-*.md` — Postgres 16 decision
- `docs/decisions/0003-*.md` — modular-monolith layout
- `docs/decisions/0004-*.md` — defer CQRS
- `docs/decisions/0005-use-sqlalchemy-over-sqlmodel.md` — **primary source**
- `docs/specs/backend-modular-layout/spec.md` — **dependency** (core/ directory)
- `backend/pyproject.toml` — current dep pins
- `backend/app/core/db.py` — current engine + session wiring
- `backend/alembic/env.py` — current Alembic entrypoint

## Change log

- 2026-04-24 — initial spec drafted from ADR-0005; pre-scan shows backend already on SQLAlchemy 2.x with no SQLModel imports, so migration work is expected to be a no-op pending planner's full-tree verification.
- 2026-04-24 — all 4 open questions resolved; spec ready for /plan. asyncpg + testcontainers-postgres + async-only locked in; SQLModel audit deferred to planner-time investigation with vacuous-task handling.

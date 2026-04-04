# 0005 — Use SQLAlchemy over SQLModel as the backend ORM

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

Earlier ADRs (0001, 0003, 0004) were written assuming SQLModel as the ORM layer on top of Postgres 16, but none of them formally *chose* SQLModel — it was carried in as a default. The backend code in `backend/` has already materialized against SQLAlchemy directly: `backend/pyproject.toml` pins `sqlalchemy>=2.0` (with no `sqlmodel` dependency), `backend/app/core/db.py` constructs a sync + async engine via `sqlalchemy.create_engine` / `sqlalchemy.ext.asyncio.create_async_engine`, and `backend/alembic/env.py` uses the standard Alembic + SQLAlchemy wiring. This ADR ratifies that reality and resolves the drift between the existing prose ADRs and the code, before any table models are written under `backend/app/modules/*/models.py`.

The user's stated motivation is **existing experience with SQLAlchemy**: team fluency with plain SQLAlchemy patterns (sessions, `Mapped[...]` typing, Alembic wiring) reduces ramp-up and debugging friction versus learning SQLModel's abstractions on top.

## Decision

Use SQLAlchemy 2.x (async-capable, with `psycopg` 3 driver) as the single ORM / database-toolkit for the backend. Declarative models live under each module's `models.py` using SQLAlchemy's `DeclarativeBase` / `Mapped[...]` typing, and request/response DTOs continue to be defined separately as Pydantic models in the module's `schemas.py`. Alembic drives migrations against the SQLAlchemy metadata. SQLModel is explicitly not adopted.

## Consequences

### Positive

- Matches the ORM already present in `backend/pyproject.toml` and `backend/app/core/db.py` — zero retrofit cost today.
- SQLAlchemy 2.x typed `Mapped[...]` annotations give first-class static typing without the Pydantic coupling SQLModel bakes in.
- Async session support (`AsyncSession`, `async_sessionmaker`) is already wired, unblocking the read-heavy dashboard workload (DB-1…DB-6, QB-1) without extra glue.
- Alembic integrates natively with SQLAlchemy metadata; no SQLModel-specific migration shims.
- Clear separation of persistence models (`models.py`) from API DTOs (`schemas.py`), which is the layout ADR-0003 already prescribes.

### Negative / tradeoffs

- Each entity requires two classes (a SQLAlchemy model + a Pydantic schema) instead of SQLModel's single unified class; mild boilerplate cost on every new table.
- ADR-0004's rationale ("SQLModel unifies read and write models, so CQRS fights the ORM") loses that specific argument — the defer-CQRS decision still stands on workload-shape grounds, but the framing needs to be read with this ADR in mind.
- Contributors familiar with FastAPI's SQLModel-first tutorial content have to mentally switch to plain SQLAlchemy patterns.

### Neutral

- Async + sync engines coexist in `app/core/db.py`; that pattern is unchanged by this decision.
- Postgres 16 (ADR-0001) and the modular-monolith layout (ADR-0003) are untouched — only the ORM library identity changes.

## Alternatives considered

- **SQLModel** (the default carried forward from ADR-0001/0003 prose): rejected per the user's directive. Practical supporting reasons: SQLModel's unified model couples persistence shape to API shape (complicating request validation that must differ from table columns), its maintenance cadence lags SQLAlchemy's, and the typing story under SQLAlchemy 2.x `Mapped[...]` is now strong enough that SQLModel's main ergonomic pitch is weaker than it was in 2021.
- **Tortoise ORM / Piccolo / async-first alternatives**: not considered in depth — the existing code already commits to SQLAlchemy 2.x, and introducing a third option would only exist to create a false alternative.

## References

- ADR-0001 — Use Postgres 16 as primary database (prose mentions SQLModel; superseded only in that incidental mention, not in substance)
- ADR-0003 — Adopt modular-monolith layout for the backend (layout example uses SQLModel; `models.py` semantics now map to SQLAlchemy `DeclarativeBase` subclasses)
- ADR-0004 — Defer full CQRS, use comment-sectioned services (one supporting argument referenced SQLModel's unified model; decision still stands on workload grounds)
- `backend/pyproject.toml` — `sqlalchemy>=2.0`, no `sqlmodel`
- `backend/app/core/db.py` — async + sync engine wiring on SQLAlchemy
- `backend/alembic/env.py` — Alembic + SQLAlchemy migration entrypoint

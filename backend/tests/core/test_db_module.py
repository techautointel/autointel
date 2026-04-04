"""T05 — unit tests for async-only ``app.core.db`` (REQ-2, REQ-3).

Covers the 8 assertions from ``docs/specs/sqlalchemy-setup/tasks.md``:
the module exposes ``Base`` (a ``DeclarativeBase`` subclass with a
``MetaData`` attribute), ``async_engine`` (an ``AsyncEngine``),
``async_session`` (an ``async_sessionmaker`` configured with
``expire_on_commit=False``), and ``get_db`` (an async generator
function). A static grep over the module source asserts no sync-factory
calls (``create_engine(`` / ``sessionmaker(``) are present.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import sqlalchemy
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase


def test_db_module_exports_all_symbols() -> None:
    """Assertion 1 — the four public names import cleanly."""
    from app.core.db import Base, async_engine, async_session, get_db

    # Touch each so unused-import lint is silenced and the assertion is
    # about the import itself succeeding.
    assert Base is not None
    assert async_engine is not None
    assert async_session is not None
    assert get_db is not None


def test_base_is_declarative_base_subclass() -> None:
    """Assertion 2 — ``Base`` is a ``DeclarativeBase`` subclass."""
    from app.core.db import Base

    assert issubclass(Base, DeclarativeBase)


def test_base_metadata_is_sqlalchemy_metadata() -> None:
    """Assertion 3 — ``Base.metadata`` is a ``sqlalchemy.MetaData``."""
    from app.core.db import Base

    assert isinstance(Base.metadata, sqlalchemy.MetaData)


def test_async_engine_is_async_engine_instance() -> None:
    """Assertion 4 — ``async_engine`` is an ``AsyncEngine`` instance."""
    from app.core.db import async_engine

    assert isinstance(async_engine, AsyncEngine)


def test_async_session_is_async_sessionmaker_instance() -> None:
    """Assertion 5 — ``async_session`` is an ``async_sessionmaker``."""
    from app.core.db import async_session

    assert isinstance(async_session, async_sessionmaker)


def test_async_session_has_expire_on_commit_false() -> None:
    """Assertion 6 — sessionmaker configured with ``expire_on_commit=False``."""
    from app.core.db import async_session

    assert async_session.kw["expire_on_commit"] is False


def test_get_db_is_async_generator_function() -> None:
    """Assertion 7 — ``get_db`` is an async generator function."""
    from app.core.db import get_db

    assert inspect.isasyncgenfunction(get_db)


def test_db_module_has_no_sync_factory_calls() -> None:
    """Assertion 8 — the module source contains no ``create_engine(`` or
    ``sessionmaker(`` call (async-only; bare ``sessionmaker`` as a type
    alias would still be flagged, which is fine — we want zero sync
    factories)."""
    db_path = Path(__file__).resolve().parents[2] / "app" / "core" / "db.py"
    text = db_path.read_text(encoding="utf-8")
    match = re.search(r"(^|[^a-zA-Z_])(create_engine|sessionmaker)\s*\(", text)
    assert match is None, f"Sync factory call found in core/db.py: {match.group(0)!r}"

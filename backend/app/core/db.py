"""Async-only SQLAlchemy 2.x data layer (sqlalchemy-setup REQ-2, REQ-3).

Exposes a typed ``DeclarativeBase`` subclass (``Base``), a module-level
``AsyncEngine`` bound to the ``postgresql+asyncpg://`` DSN from
``app.core.config.settings``, an ``async_sessionmaker`` factory
(``async_session``) configured with ``expire_on_commit=False``, and an
async ``get_db`` FastAPI dependency that yields an ``AsyncSession``.

No sync engine, ``sessionmaker``, or ``create_engine`` is exported
from this module — Alembic maintains its own sync engine inside
``alembic/env.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


class Base(DeclarativeBase):
    """Single source of truth for ORM-mapped table metadata.

    Feature modules import ``Base`` from here and subclass it in their
    module-level ``models.py`` so that ``Base.metadata`` is the one
    registry Alembic consults via ``target_metadata``.
    """


# Prefer the secret-resolved DATABASE_URL (per ADR-0016 / secrets-wiring) so
# CLI / dev / production all read from the same source of truth. Fall back to
# the local-compose POSTGRES_*-assembled DSN only when DATABASE_URL is unset
# (the SettingsConfigDict resolves DATABASE_URL via SecretProvider; in local
# dev with .env populated, this is always set).
async_engine = create_async_engine(
    settings.DATABASE_URL or str(settings.SQLALCHEMY_DATABASE_URI),
    echo=False,
)

async_session = async_sessionmaker(
    async_engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an ``AsyncSession`` per request."""
    async with async_session() as session:
        yield session

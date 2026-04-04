"""Settings bounded-context SQLAlchemy models (REQ-1).

Defines the ``UserSettings`` table — a per-user 0..1 row keyed by
``user_id`` (PK + FK to ``users.id`` with ON DELETE CASCADE) carrying a
single JSONB ``settings`` blob. The blob always contains a top-level
``version: int`` field (default ``1``) so future schema migrations can
detect and lazily migrate older payloads. Bound to the project's shared
``Base`` from ``app.core.db`` so ``Base.metadata`` is the single registry
Alembic (and the test fixture's ``create_all``) consults.

Design notes:

- Storage shape is a **single JSONB column** named ``settings`` (not typed
  columns, not a key-value side-table). Adding new setting keys does not
  require new migrations — they extend the JSONB payload (REQ-1).
- ``server_default=text("'{\"version\": 1}'::jsonb")`` so a row inserted
  via raw SQL (e.g. ``INSERT INTO user_settings (user_id) VALUES (...)``)
  still receives the canonical default. ``default=lambda: {"version": 1}``
  covers the ORM-level ``UserSettings(user_id=...)`` construction path.
- ``user_id`` uses ``fastapi_users_db_sqlalchemy.generics.GUID`` for
  cross-dialect UUID storage, mirroring ``app.modules.auth.models``.
- ``updated_at`` carries both ``server_default=now()`` and
  ``onupdate=func.now()`` so DB-level UPDATEs bump the timestamp without
  the ORM having to set it explicitly.

Import discipline: this module imports ``app.core.db.Base`` (needed for
metadata registration), the SQLAlchemy ``JSONB`` dialect type, and the
fastapi-users ``GUID`` generic. No DB connection or network side effects
at import time.
"""

from __future__ import annotations

from datetime import (
    datetime,  # noqa: TC003 — runtime-resolved via SQLAlchemy Mapped annotation
)
from typing import Any
from uuid import UUID  # noqa: TC003 — runtime-resolved via SQLAlchemy Mapped annotation

from fastapi_users_db_sqlalchemy.generics import GUID
from sqlalchemy import DateTime, ForeignKey, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class UserSettings(Base):
    """Per-user settings table (REQ-1).

    PK ``user_id`` is also a FK back to ``users.id`` with ON DELETE CASCADE,
    enforcing the per-user 0..1 cardinality (REQ-2) at the DB layer. The
    JSONB ``settings`` column carries the opaque payload, server-defaulted
    to ``'{"version": 1}'::jsonb`` so freshly-provisioned rows always carry
    the required version field.
    """

    __tablename__ = "user_settings"

    user_id: Mapped[UUID] = mapped_column(
        GUID,
        ForeignKey("users.id", ondelete="cascade"),
        primary_key=True,
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{\"version\": 1}'::jsonb"),
        default=lambda: {"version": 1},
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


__all__ = ["UserSettings"]

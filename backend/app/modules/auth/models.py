"""Auth bounded-context SQLAlchemy models (REQ-1, REQ-10).

Defines the ``User`` table (inheriting fastapi-users'
``SQLAlchemyBaseUserTableUUID``) and the ``SessionToken`` table (inheriting
``SQLAlchemyBaseAccessTokenTable`` with a UUID ``user_id`` FK back to the User
table). Both are bound to the project's shared ``Base`` from
``app.core.db`` so that ``Base.metadata`` is a single registry Alembic (and the
test fixture's ``create_all``) can consult.

Design notes:

- fastapi-users' ``SQLAlchemyBaseUserTable`` defaults to ``__tablename__ =
  "user"`` and its ``SQLAlchemyBaseAccessTokenTableUUID`` declares a FK to
  ``user.id``. REQ-1 / REQ-10 (and `spec.md`) name the tables ``users`` and
  ``session_tokens`` respectively, so we override ``__tablename__`` on each
  and re-declare ``user_id`` on ``SessionToken`` with a FK pointing at
  ``users.id`` so referential integrity matches the overridden User table.
- REQ-1 requires a ``created_at`` column on ``User``. fastapi-users' base
  table does not ship one (only ``SessionToken`` has ``created_at`` by
  default), so we add it here with a server-side ``now()`` default and
  ``timezone=True`` per project convention.
- No Alembic migration is authored in this task (explicit T05 non-goal); the
  async test fixture builds the schema via ``Base.metadata.create_all``.

Import discipline: this module imports ``app.core.db.Base`` (needed for
metadata) and fastapi-users SQLAlchemy adapter. No DB connection or network
side effects at import time.
"""

from __future__ import annotations

from datetime import (
    datetime,  # noqa: TC003 — runtime-resolved via SQLAlchemy Mapped annotation
)

from fastapi_users_db_sqlalchemy import SQLAlchemyBaseUserTableUUID
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyBaseAccessTokenTable
from fastapi_users_db_sqlalchemy.generics import GUID
from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.core.db import Base


class User(SQLAlchemyBaseUserTableUUID, Base):
    """User table (REQ-1).

    Inherits from fastapi-users' ``SQLAlchemyBaseUserTableUUID`` which supplies
    ``id: UUID`` (PK), ``email: str`` (unique), ``hashed_password: str``,
    ``is_active: bool``, ``is_superuser: bool``, and ``is_verified: bool``.
    Adds ``created_at: datetime`` (server-default ``now()``) per REQ-1.
    """

    __tablename__ = "users"

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class SessionToken(SQLAlchemyBaseAccessTokenTable[GUID], Base):
    """Session-token table backing fastapi-users' ``DatabaseStrategy`` (REQ-10).

    Inherits ``token: str`` (PK, length 43) and ``created_at: datetime``
    (timezone-aware, server-default ``now()``) from
    ``SQLAlchemyBaseAccessTokenTable``. We re-declare ``user_id`` here so the
    FK points at the overridden ``users.id`` instead of the library default
    ``user.id``.
    """

    __tablename__ = "session_tokens"

    @declared_attr
    def user_id(cls) -> Mapped[GUID]:
        return mapped_column(
            GUID, ForeignKey("users.id", ondelete="cascade"), nullable=False
        )


__all__ = ["SessionToken", "User"]

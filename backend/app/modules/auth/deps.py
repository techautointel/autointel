"""Auth bounded-context fastapi-users dependency wiring (T07 — REQ-17 scaffold).

Exposes the primitives the rest of the backend consumes:

* ``get_user_db`` / ``get_access_token_db`` — SQLAlchemy adapters.
* ``get_user_manager`` — yields a ``UserManager`` bound to the request's
  ``AsyncSession``.
* ``cookie_transport`` + ``auth_backend`` — fastapi-users auth backend
  named ``autointel_session`` with a ``CookieTransport`` whose attrs are
  driven by ``settings.SESSION_COOKIE_NAME`` /
  ``settings.SESSION_LIFETIME_SECONDS`` and whose ``Secure`` flag flips to
  ``True`` outside ``ENVIRONMENT == "local"`` (REQ-3).
* ``fastapi_users`` — the fastapi-users app; ``current_active_user`` is
  the ``active=True`` dependency downstream routes consume.

Rate-limiting wiring is deliberately NOT imported here — that lives in
``rate_limit.py`` and is wired in T08.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import Depends
from fastapi_users import FastAPIUsers
from fastapi_users.authentication import AuthenticationBackend, CookieTransport
from fastapi_users.authentication.strategy.db import DatabaseStrategy
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase

from app.core.config import settings
from app.core.db import get_db
from app.modules.auth.manager import UserManager
from app.modules.auth.models import SessionToken, User

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from sqlalchemy.ext.asyncio import AsyncSession


async def get_user_db(
    session: AsyncSession = Depends(get_db),
) -> AsyncGenerator[SQLAlchemyUserDatabase, None]:
    """Yield a SQLAlchemy user DB adapter bound to the request session."""
    yield SQLAlchemyUserDatabase(session, User)


async def get_access_token_db(
    session: AsyncSession = Depends(get_db),
) -> AsyncGenerator[SQLAlchemyAccessTokenDatabase, None]:
    """Yield a SQLAlchemy access-token DB adapter bound to the request session."""
    yield SQLAlchemyAccessTokenDatabase(session, SessionToken)


async def get_user_manager(
    user_db: SQLAlchemyUserDatabase = Depends(get_user_db),
) -> AsyncGenerator[UserManager, None]:
    """Yield a ``UserManager`` for the current request."""
    yield UserManager(user_db)


# REQ-3: ``Secure`` is off only in local dev. Any non-``local`` environment
# (staging / production) runs behind HTTPS and MUST set Secure=True.
cookie_transport = CookieTransport(
    cookie_name=settings.SESSION_COOKIE_NAME,
    cookie_max_age=settings.SESSION_LIFETIME_SECONDS,
    cookie_httponly=True,
    cookie_samesite="lax",
    cookie_secure=(settings.ENVIRONMENT != "local"),
)


def get_database_strategy(
    access_token_db: SQLAlchemyAccessTokenDatabase = Depends(get_access_token_db),
) -> DatabaseStrategy:
    """REQ-10: session tokens live in Postgres via ``DatabaseStrategy``."""
    return DatabaseStrategy(
        database=access_token_db,
        lifetime_seconds=settings.SESSION_LIFETIME_SECONDS,
    )


# ``name`` == cookie name by convention — makes logs / metrics easier to correlate
# and matches the spec's canonical ``autointel_session`` identifier.
auth_backend = AuthenticationBackend(
    name="autointel_session",
    transport=cookie_transport,
    get_strategy=get_database_strategy,
)

fastapi_users = FastAPIUsers[User, UUID](get_user_manager, [auth_backend])

#: Dependency downstream routes consume to require an authenticated user.
current_active_user = fastapi_users.current_user(active=True)


__all__ = [
    "auth_backend",
    "cookie_transport",
    "current_active_user",
    "fastapi_users",
    "get_access_token_db",
    "get_database_strategy",
    "get_user_db",
    "get_user_manager",
]

"""Auth bounded-context ``UserManager`` (REQ-17).

Subclasses fastapi-users' ``BaseUserManager`` to emit structured log events
(``auth.user_registered`` / ``auth.user_logged_in``) on the two lifecycle
hooks that matter for observability (REQ-17).

Import discipline:

* Pulls the User SQLAlchemy model from ``app.modules.auth.models`` and the
  signing secret from ``app.core.config.settings``.
* Log records carry ``user_id`` as an ``extra={}`` field; the raw password
  is NEVER logged (REQ-17 PII clause).
* Token secrets fall back to ``AUTH_SESSION_SECRET`` — fastapi-users
  requires SOME value even when the reset-password / verification flows are
  not routed (they are spec non-goals in this release).
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from fastapi_users import BaseUserManager, UUIDIDMixin

from app.core.config import settings
from app.core.logging import logger
from app.modules.auth.models import User

if TYPE_CHECKING:
    from fastapi import Request, Response


class UserManager(UUIDIDMixin, BaseUserManager[User, UUID]):
    """Concrete fastapi-users manager for the ``User`` model.

    ``reset_password_token_secret`` / ``verification_token_secret`` are
    populated from ``settings.AUTH_SESSION_SECRET`` so the library's internal
    token machinery has a value. The reset / verify routes themselves are
    NOT mounted by this spec (see spec.md Non-goals).
    """

    reset_password_token_secret = settings.AUTH_SESSION_SECRET
    verification_token_secret = settings.AUTH_SESSION_SECRET

    async def on_after_register(
        self,
        user: User,
        _request: Request | None = None,
    ) -> None:
        """REQ-17: emit ``auth.user_registered`` with ``user_id``.

        The raw password is never in scope here (fastapi-users only passes the
        already-hashed user row to the hook).
        """
        logger.info(
            "auth.user_registered",
            extra={"event": "auth.user_registered", "user_id": str(user.id)},
        )

    async def on_after_login(
        self,
        user: User,
        _request: Request | None = None,
        _response: Response | None = None,
    ) -> None:
        """REQ-17: emit ``auth.user_logged_in`` with ``user_id``.

        Cookie values flow through the response object we receive here, but we
        NEVER inspect or log them — only ``user.id``.
        """
        logger.info(
            "auth.user_logged_in",
            extra={"event": "auth.user_logged_in", "user_id": str(user.id)},
        )


__all__ = ["UserManager"]

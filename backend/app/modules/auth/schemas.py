"""Auth bounded-context Pydantic schemas (REQ-2).

Public read/create/update schemas for users. These schemas are imported by
fastapi-users' router factories (`get_users_router`) and exposed through the
OpenAPI contract. `UserRead` deliberately excludes ``hashed_password`` so that
secrets never leak to clients.

Import discipline: this module MUST NOT import ``app.core.db`` or touch DB /
network, so it remains importable while ``sqlalchemy-setup`` is still in flight
(see docs/specs/auth-foundation/design.md and tasks.md T04 boundary).
"""

from __future__ import annotations

from datetime import (
    datetime,  # noqa: TC003 — runtime-resolved via pydantic field annotation
)
from uuid import UUID

from fastapi_users import schemas as fastapi_users_schemas


class UserRead(fastapi_users_schemas.BaseUser[UUID]):
    """Public user projection returned by `/users/me` and other read endpoints.

    Inherits `id`, `email`, `is_active`, `is_superuser`, `is_verified` from
    fastapi-users' `BaseUser[UUID]`. Excludes `hashed_password` by construction
    (REQ-2). Adds `created_at` so REQ-1's timestamp is observable to clients.
    """

    created_at: datetime


class UserCreate(fastapi_users_schemas.BaseUserCreate):
    """Payload for creating a user (admin CLI or future self-registration).

    Inherits `email`, `password`, `is_active`, `is_superuser`, `is_verified`
    from fastapi-users' `BaseUserCreate`.
    """


class UserUpdate(fastapi_users_schemas.BaseUserUpdate):
    """Payload for partial user updates (PATCH `/users/me`).

    Inherits optional `password`, `email`, `is_active`, `is_superuser`,
    `is_verified` from fastapi-users' `BaseUserUpdate`.
    """


__all__ = ["UserCreate", "UserRead", "UserUpdate"]

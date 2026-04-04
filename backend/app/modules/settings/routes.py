"""Settings bounded-context router (REQ-3, REQ-4, REQ-5, REQ-6).

Exposes ``GET`` / ``PATCH`` ``/api/v1/settings/me`` (the ``/api/v1`` prefix is
applied at the app level by ``app.main`` via ``settings.API_V1_STR``; this
router only owns the ``/settings`` segment + tag).

Routes:

* ``GET /settings/me`` — REQ-3 + REQ-2: returns the caller's settings,
  lazy-provisioning a row with ``{"version": 1}`` on first read.
* ``PATCH /settings/me`` — REQ-4: full-replace the caller's settings with the
  supplied blob (which must carry ``version: int``); ``updated_at`` is bumped.

Both endpoints depend on ``current_active_user`` (REQ-5: 401 without a
session cookie — fastapi-users emits the 401 itself, no custom handling
needed) and on ``get_db`` for the AsyncSession.

Import discipline: no DB / network side effects at import time. The router
is a module-level constant so ``app.api.main`` can include it directly.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends

from app.core.db import get_db
from app.modules.auth.deps import current_active_user
from app.modules.settings import services
from app.modules.settings.schemas import SettingsRead, SettingsUpdate

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.auth.models import User


router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/me", response_model=SettingsRead)
async def get_my_settings(
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_db),
) -> SettingsRead:
    """REQ-3 + REQ-2: return the caller's settings, lazy-provisioning if absent."""
    row = await services.get_or_create_settings(session, user.id)
    return SettingsRead.model_validate(row)


@router.patch("/me", response_model=SettingsRead)
async def patch_my_settings(
    body: SettingsUpdate,
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_db),
) -> SettingsRead:
    """REQ-4: full-replace the caller's settings with the supplied blob."""
    row = await services.replace_settings(session, user.id, body.settings)
    return SettingsRead.model_validate(row)


__all__ = ["router"]

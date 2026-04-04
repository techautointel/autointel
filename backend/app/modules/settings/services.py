"""Settings bounded-context service layer (REQ-2 + REQ-4).

CQS section markers (ADR-0004): query functions land below the ``Queries``
marker; command / mutation functions land below the ``Commands`` marker.

Public surface:

- ``get_or_create_settings(session, user_id)`` — idempotent lazy-provision
  (REQ-2). Issues ``INSERT ... ON CONFLICT (user_id) DO NOTHING`` (Postgres
  upsert) followed by a SELECT, then commits. The PK uniqueness on
  ``user_id`` guarantees idempotence under concurrent first-time access:
  exactly one of the racing INSERTs wins, both callers observe the same
  row.
- ``replace_settings(session, user_id, payload)`` — full-replace (REQ-4).
  Issues ``INSERT ... ON CONFLICT (user_id) DO UPDATE`` so the call lazy-
  creates the row when there is no prior entry (PATCH-on-empty path) and
  otherwise overwrites the JSONB blob. ``updated_at`` is bumped explicitly
  to ``now()`` in the UPDATE branch — relying on the column's
  ``onupdate=func.now()`` would not fire because the upsert path does not
  go through the ORM's UPDATE machinery in the conflict branch.

Both functions take a caller-owned ``AsyncSession`` and commit on success
so the row is durably persisted before the route encodes the response.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.modules.settings.models import UserSettings

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession


# --- Queries ---


async def get_or_create_settings(session: AsyncSession, user_id: UUID) -> UserSettings:
    """Return the user's settings row, lazily creating it if absent (REQ-2).

    Idempotent under concurrent first-time access: the ``ON CONFLICT
    (user_id) DO NOTHING`` clause means a racing INSERT becomes a no-op,
    so both callers SELECT the same winning row. Commits before returning
    so the lazy-provisioned row is durable from the caller's perspective.
    """
    stmt = (
        pg_insert(UserSettings)
        .values(user_id=user_id, settings={"version": 1})
        .on_conflict_do_nothing(index_elements=[UserSettings.user_id])
    )
    await session.execute(stmt)
    await session.commit()

    result = await session.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    )
    return result.scalar_one()


# --- Commands ---


async def replace_settings(
    session: AsyncSession, user_id: UUID, payload: dict[str, Any]
) -> UserSettings:
    """Full-replace the user's settings blob (REQ-4).

    Lazy-creates the row when none exists (PATCH-on-empty path) and
    otherwise overwrites the JSONB blob, bumping ``updated_at`` to
    ``now()`` so callers can observe a strictly-later timestamp than the
    previous write.
    """
    stmt = (
        pg_insert(UserSettings)
        .values(user_id=user_id, settings=payload)
        .on_conflict_do_update(
            index_elements=[UserSettings.user_id],
            set_={"settings": payload, "updated_at": func.now()},
        )
    )
    await session.execute(stmt)
    await session.commit()

    # The ON CONFLICT DO UPDATE branch bypasses the ORM, so any
    # identity-mapped instance carries stale `settings` / `updated_at`
    # values. Expire by-PK so the SELECT below re-reads the canonical row.
    existing = await session.get(UserSettings, user_id)
    if existing is not None:
        await session.refresh(existing)
        return existing
    result = await session.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    )
    return result.scalar_one()


__all__ = ["get_or_create_settings", "replace_settings"]

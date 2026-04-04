"""REQ-2 + REQ-4 service-layer tests for the settings bounded context.

Exercises ``app.modules.settings.services`` against the ``async_db_session``
fixture from ``backend/tests/conftest.py``. Each test seeds a ``User`` row
(the FK target) and then drives the service functions:

- ``get_or_create_settings`` lazily provisions a row with the canonical
  ``{"version": 1}`` payload (REQ-2).
- A second call for the same user returns the existing row (idempotent —
  no duplicate INSERT, count stays at 1).
- ``replace_settings`` performs a full-replace (NOT a deep-merge) of the
  stored JSONB blob (REQ-4) and bumps ``updated_at``.
- ``replace_settings`` also lazy-creates the row when there is no prior
  ``user_settings`` entry (PATCH-on-empty path).

Task boundary: ``tests/modules/settings/test_services.py`` (T03).
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import func, select

# Module-scope imports register both tables on ``Base.metadata`` before
# the ``async_test_engine`` fixture runs ``create_all``.
from app.modules.auth.models import User
from app.modules.settings import services
from app.modules.settings.models import UserSettings


async def _seed_user(session, *, email: str) -> User:
    """Insert a minimal User row and return it (commits via the caller's tx)."""
    user = User(
        id=uuid4(),
        email=email,
        hashed_password="not-a-real-hash",
        is_active=True,
        is_superuser=False,
    )
    session.add(user)
    await session.flush()
    return user


@pytest.mark.asyncio
async def test_get_or_create_settings_lazy_provisions_row(async_db_session) -> None:
    """REQ-2: first call inserts a row with `{"version": 1}` and returns it."""
    user = await _seed_user(async_db_session, email="lazy@example.com")

    row = await services.get_or_create_settings(async_db_session, user.id)

    assert isinstance(row, UserSettings)
    assert row.user_id == user.id
    assert row.settings == {"version": 1}

    count = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user.id)
    )
    assert count.scalar_one() == 1


@pytest.mark.asyncio
async def test_get_or_create_settings_is_idempotent(async_db_session) -> None:
    """REQ-2: re-calling for the same user does not duplicate or race."""
    user = await _seed_user(async_db_session, email="idem@example.com")

    first = await services.get_or_create_settings(async_db_session, user.id)
    second = await services.get_or_create_settings(async_db_session, user.id)

    assert first.user_id == second.user_id == user.id
    assert second.settings == {"version": 1}

    count = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user.id)
    )
    assert count.scalar_one() == 1


@pytest.mark.asyncio
async def test_replace_settings_full_replace_semantics(async_db_session) -> None:
    """REQ-4: replace overwrites the stored blob (no deep-merge)."""
    user = await _seed_user(async_db_session, email="replace@example.com")
    user_id = user.id  # capture before expire_all() drops attribute state

    # Seed an initial payload via the service (lazy-create then replace).
    await services.replace_settings(async_db_session, user_id, {"version": 1, "y": 2})

    replaced = await services.replace_settings(
        async_db_session, user_id, {"version": 1, "x": 1}
    )

    assert replaced.settings == {"version": 1, "x": 1}
    assert "y" not in replaced.settings

    # Re-read to ensure the persisted state matches (not just the in-memory row).
    async_db_session.expire_all()
    result = await async_db_session.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    )
    fetched = result.scalar_one()
    assert fetched.settings == {"version": 1, "x": 1}


@pytest.mark.asyncio
async def test_replace_settings_lazy_creates_row(async_db_session) -> None:
    """REQ-4: PATCH on a user with no row inserts the row with the patched payload."""
    user = await _seed_user(async_db_session, email="patch-empty@example.com")

    # Pre-condition: no row exists yet.
    pre = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user.id)
    )
    assert pre.scalar_one() == 0

    row = await services.replace_settings(
        async_db_session, user.id, {"version": 1, "foo": "bar"}
    )

    assert row.user_id == user.id
    assert row.settings == {"version": 1, "foo": "bar"}

    post = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user.id)
    )
    assert post.scalar_one() == 1


@pytest.mark.asyncio
async def test_replace_settings_bumps_updated_at(async_db_session) -> None:
    """REQ-4: replace bumps ``updated_at`` strictly later than the previous value."""
    user = await _seed_user(async_db_session, email="bump@example.com")

    first = await services.replace_settings(
        async_db_session, user.id, {"version": 1, "n": 1}
    )
    first_updated_at = first.updated_at

    # Sleep briefly so server-side ``now()`` advances measurably even on
    # very fast wall-clocks.
    await asyncio.sleep(0.01)

    second = await services.replace_settings(
        async_db_session, user.id, {"version": 1, "n": 2}
    )

    assert second.updated_at > first_updated_at

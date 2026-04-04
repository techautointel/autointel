"""REQ-1 integration tests for the `UserSettings` SQLAlchemy model.

Round-trips a ``UserSettings`` row through the `async_db_session` fixture
supplied by ``sqlalchemy-setup`` (see `backend/tests/conftest.py`). Asserts
the JSONB ``settings`` payload defaults to ``{"version": 1}``, that nested
dicts round-trip with the ``version`` field preserved, and that deleting
the parent ``User`` row cascades and removes the corresponding settings row.

Task boundary: ``tests/modules/settings/test_models.py`` (T01).
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select

# Module-scope import: forces ``User`` + ``UserSettings`` to register on
# ``Base.metadata`` before the async_test_engine fixture runs ``create_all``.
# Deferring the import inside the test function would cause "relation does not
# exist" because the metadata is empty at schema-creation time.
from app.modules.auth.models import User
from app.modules.settings.models import UserSettings


@pytest.mark.asyncio
async def test_user_settings_default_payload_and_timestamps(async_db_session) -> None:
    """REQ-1: a freshly-provisioned row has settings == {"version": 1} and timestamps."""
    user_id = uuid4()
    async_db_session.add(
        User(
            id=user_id,
            email="default@example.com",
            hashed_password="not-a-real-hash",
            is_active=True,
            is_superuser=False,
        )
    )
    await async_db_session.flush()

    # Insert a UserSettings row leaving `settings` at its application default.
    row = UserSettings(user_id=user_id)
    async_db_session.add(row)
    await async_db_session.flush()
    await async_db_session.refresh(row)

    result = await async_db_session.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    )
    fetched = result.scalar_one()

    assert fetched.user_id == user_id
    assert fetched.settings == {"version": 1}
    assert isinstance(fetched.created_at, datetime)
    assert isinstance(fetched.updated_at, datetime)


@pytest.mark.asyncio
async def test_user_settings_jsonb_round_trip_preserves_version(async_db_session) -> None:
    """REQ-1: nested dicts round-trip through JSONB with the version field preserved."""
    user_id = uuid4()
    async_db_session.add(
        User(
            id=user_id,
            email="rt@example.com",
            hashed_password="not-a-real-hash",
            is_active=True,
            is_superuser=False,
        )
    )
    await async_db_session.flush()

    payload = {"version": 1, "foo": "bar"}
    async_db_session.add(UserSettings(user_id=user_id, settings=payload))
    await async_db_session.flush()
    async_db_session.expire_all()

    result = await async_db_session.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    )
    fetched = result.scalar_one()
    assert fetched.settings == {"version": 1, "foo": "bar"}
    assert fetched.settings["version"] == 1


@pytest.mark.asyncio
async def test_user_settings_cascade_delete(async_db_session) -> None:
    """REQ-1: deleting the parent User cascades to remove the UserSettings row."""
    user_id = uuid4()
    async_db_session.add(
        User(
            id=user_id,
            email="cascade@example.com",
            hashed_password="not-a-real-hash",
            is_active=True,
            is_superuser=False,
        )
    )
    await async_db_session.flush()

    async_db_session.add(UserSettings(user_id=user_id, settings={"version": 1}))
    await async_db_session.flush()

    # Sanity: row exists.
    pre = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user_id)
    )
    assert pre.scalar_one() == 1

    # Delete the parent user; cascade should remove the settings row.
    await async_db_session.execute(delete(User).where(User.id == user_id))
    await async_db_session.flush()

    post = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user_id)
    )
    assert post.scalar_one() == 0

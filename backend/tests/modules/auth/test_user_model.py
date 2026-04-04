"""REQ-1 integration tests for the `User` SQLAlchemy model.

Round-trips a ``User`` row through the `async_db_session` fixture supplied by
``sqlalchemy-setup`` (see `backend/tests/conftest.py`). Asserts all six REQ-1
fields survive an insert + flush + SELECT cycle and that the ``email`` unique
constraint is enforced at the DB layer.

Task boundary: ``tests/modules/auth/test_user_model.py`` (T05).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

# Import at module scope so ``User`` registers on ``Base.metadata`` BEFORE
# the session-scoped async_test_engine fixture runs ``create_all``. Deferring
# the import inside the test function causes ``relation "users" does not exist``
# because the metadata is empty at schema-creation time.
from app.modules.auth.models import User


@pytest.mark.asyncio
async def test_user_round_trip_all_six_req1_fields(async_db_session) -> None:
    """REQ-1: insert + SELECT a user, assert all six fields round-trip."""

    user_id = uuid4()
    user = User(
        id=user_id,
        email="alice@example.com",
        hashed_password="not-a-real-hash",
        is_active=True,
        is_superuser=False,
    )
    async_db_session.add(user)
    await async_db_session.flush()

    result = await async_db_session.execute(select(User).where(User.id == user_id))
    fetched = result.scalar_one()

    assert isinstance(fetched.id, UUID)
    assert fetched.id == user_id
    assert fetched.email == "alice@example.com"
    assert fetched.hashed_password == "not-a-real-hash"
    assert fetched.is_active is True
    assert fetched.is_superuser is False
    # REQ-1: created_at is server-defaulted to now() — must be populated after flush.
    assert isinstance(fetched.created_at, datetime)


@pytest.mark.asyncio
async def test_user_email_unique_constraint(async_db_session) -> None:
    """REQ-1: inserting two users with the same email raises IntegrityError."""
    async_db_session.add(
        User(
            id=uuid4(),
            email="dup@example.com",
            hashed_password="h1",
            is_active=True,
            is_superuser=False,
        )
    )
    await async_db_session.flush()

    async_db_session.add(
        User(
            id=uuid4(),
            email="dup@example.com",
            hashed_password="h2",
            is_active=True,
            is_superuser=False,
        )
    )
    with pytest.raises(IntegrityError):
        await async_db_session.flush()

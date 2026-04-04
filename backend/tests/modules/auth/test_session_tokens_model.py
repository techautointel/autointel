"""REQ-10 integration tests for the `SessionToken` SQLAlchemy model.

Asserts the table shape (PK = `token`, FK `user_id` → `users.id`, `created_at`
column) and round-trips a row through the `async_db_session` fixture.

Per tasks.md T05 description the implementer may either name the table
``session_tokens`` (REQ-10 spec language) or keep fastapi-users' default.
The implementation chose ``session_tokens`` to match REQ-10 verbatim; this
test asserts that explicit name and documents the choice inline.

Task boundary: ``tests/modules/auth/test_session_tokens_model.py`` (T05).
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

# Module-scope import: forces ``User`` + ``SessionToken`` to register on
# ``Base.metadata`` before the session-scoped async_test_engine fixture runs
# ``create_all``. See test_user_model.py for the same rationale.
from app.modules.auth.models import SessionToken, User


def test_session_token_tablename_and_columns() -> None:
    """REQ-10: `SessionToken` has `token` PK, `user_id` FK → users.id, `created_at`."""

    # Implementer choice (documented): table name follows REQ-10 spec language.
    assert SessionToken.__tablename__ == "session_tokens"

    # token is the primary key column
    pk_cols = [c.name for c in SessionToken.__table__.primary_key.columns]
    assert pk_cols == ["token"], f"expected PK=[token], got {pk_cols}"

    # created_at column exists
    assert "created_at" in SessionToken.__table__.columns

    # user_id is a FK pointing to the users table id column
    user_id_col = SessionToken.__table__.columns["user_id"]
    assert len(user_id_col.foreign_keys) == 1
    fk = next(iter(user_id_col.foreign_keys))
    # Resolve FK target: must reference the User model's actual table + id column
    assert fk.column.table.name == User.__tablename__
    assert fk.column.name == "id"


@pytest.mark.asyncio
async def test_session_token_round_trip(async_db_session) -> None:
    """REQ-10: insert + SELECT a SessionToken row tied to a User."""
    user_id = uuid4()
    async_db_session.add(
        User(
            id=user_id,
            email="tok@example.com",
            hashed_password="irrelevant",
            is_active=True,
            is_superuser=False,
        )
    )
    await async_db_session.flush()

    token_value = "k" * 43  # fastapi-users' default token column length
    token = SessionToken(token=token_value, user_id=user_id)
    async_db_session.add(token)
    await async_db_session.flush()

    result = await async_db_session.execute(
        select(SessionToken).where(SessionToken.token == token_value)
    )
    fetched = result.scalar_one()

    assert fetched.token == token_value
    assert fetched.user_id == user_id
    assert isinstance(fetched.created_at, datetime)

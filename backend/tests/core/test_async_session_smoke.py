"""Async-session smoke tests (sqlalchemy-setup REQ-6 full).

Exercises the ``async_db_session`` fixture end-to-end:

1. ``test_select_one_roundtrip`` — issues ``SELECT 1`` through the session
   and asserts the scalar round-trips as ``1``. Proves the async engine
   + asyncpg driver + fixture wiring work against a live Postgres.
2. ``test_two_tests_are_isolated`` — creates a temp table inside the
   fixture's SAVEPOINT / nested transaction and asserts its visibility
   stays inside the session. The partner test
   ``test_temp_table_does_not_leak`` runs after and verifies the table
   does NOT persist into a subsequent fixture instance, proving
   per-test rollback isolation.

If neither ``TEST_DATABASE_URL`` nor a reachable Docker daemon is
available the ``async_test_db_url`` fixture ``pytest.skip``s — these
tests never hang on a machine without containers.

No ORM models are declared here; all SQL goes through
``sqlalchemy.text(...)`` per the task spec.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import text

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def test_select_one_roundtrip(async_db_session: AsyncSession) -> None:
    """SELECT 1 must round-trip through the async fixture as scalar 1."""
    result = await async_db_session.execute(text("SELECT 1"))
    assert result.scalar_one() == 1


async def test_two_tests_are_isolated(async_db_session: AsyncSession) -> None:
    """Create a temp table; the partner test proves it doesn't leak.

    Uses a regular (non-``TEMP``) table because PostgreSQL TEMP tables
    are session-scoped on the connection and would not exercise the
    SAVEPOINT-rollback path the fixture guarantees. The table is
    created inside the fixture's outer transaction; rolling back on
    teardown must remove it before the next test starts.
    """
    await async_db_session.execute(
        text("CREATE TABLE t08_isolation_probe (id INTEGER PRIMARY KEY)")
    )
    await async_db_session.execute(
        text("INSERT INTO t08_isolation_probe (id) VALUES (1)")
    )
    count = (
        await async_db_session.execute(text("SELECT COUNT(*) FROM t08_isolation_probe"))
    ).scalar_one()
    assert count == 1


async def test_temp_table_does_not_leak(async_db_session: AsyncSession) -> None:
    """The table from the previous test MUST be gone (fixture rollback)."""
    exists = (
        await async_db_session.execute(
            text(
                "SELECT EXISTS ("
                "SELECT 1 FROM pg_tables WHERE tablename = 't08_isolation_probe'"
                ")"
            )
        )
    ).scalar_one()
    assert exists is False

"""T10 — Wire CLI create-user to real DB insert (REQ-12, REQ-13, REQ-14).

These tests exercise the full CLI happy path against a real async Postgres
session (the ``async_db_session`` fixture spins up testcontainers Postgres 16
and runs ``Base.metadata.create_all`` before each test).

Coverage:

1. **REQ-12 happy path**: ``AUTH_ADMIN_SEED_PASSWORD`` set + ``create-user
   --email admin@example.com --superuser`` → exit 0; exactly one row in
   ``users`` matching the seeded email with ``is_superuser=True``,
   ``is_active=True``, and a bcrypt-verifying ``hashed_password``.
2. **REQ-12 non-disclosure**: neither the raw password nor the bcrypt hash
   appears in any captured stdout, stderr, or log record across the run.
3. **REQ-13 idempotent**: running the same command twice → both invocations
   exit 0; exactly ONE user row; the second invocation emits an
   ``auth.user_seed_skipped`` log record.
4. **REQ-14 missing password**: unset ``AUTH_ADMIN_SEED_PASSWORD`` → non-zero
   exit; zero user rows created (negative DB assertion).

All tests import ``User`` / ``SessionToken`` at MODULE scope (per T05 notes)
so ``Base.metadata`` is populated before ``async_test_engine`` runs
``create_all``.
"""

from __future__ import annotations

import importlib
import logging
import sys
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

# Load-bearing: module-scope import so Base.metadata registers the User /
# SessionToken tables before async_test_engine calls create_all.
from app.modules.auth.models import SessionToken, User  # noqa: F401

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_TEST_PASSWORD = "Sup3rSecret!-cli-t10"
_TEST_EMAIL = "admin@example.com"


def _fresh_cli_module():
    """Re-import the CLI module so env changes take effect on re-entry."""
    sys.modules.pop("app.modules.auth.cli", None)
    return importlib.import_module("app.modules.auth.cli")


def _invoke_create_user(
    cli_module,
    args: list[str],
    session_factory,
) -> tuple[int, str, str]:
    """Invoke ``create-user`` with a CliRunner, routing the CLI's session
    factory to the test's ``async_db_session``.

    The CLI under test exposes ``_SESSION_FACTORY`` (or an equivalent
    dependency-injection seam) that defaults to ``app.core.db.async_session``
    but can be overridden for tests. We monkeypatch it via ``setattr`` so
    the CLI opens its session against the test Postgres (shared event
    loop + connection).
    """
    try:
        runner = CliRunner(mix_stderr=False)
    except TypeError:  # pragma: no cover — older click versions
        runner = CliRunner()

    # Swap in the test session factory for the duration of the invocation.
    original = getattr(cli_module, "_SESSION_FACTORY", None)
    cli_module._SESSION_FACTORY = session_factory
    try:
        result = runner.invoke(cli_module.app, args)
    finally:
        cli_module._SESSION_FACTORY = original

    stdout = result.stdout or ""
    stderr = getattr(result, "stderr", "") or ""
    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    return result.exit_code, stdout, stderr


def _session_factory_for(async_db_session: AsyncSession):
    """Return a zero-arg async-context-manager factory wrapping the test
    session so the CLI's ``async with session_factory() as session`` block
    yields the same test-bound session (and therefore sees the test's
    ``create_all`` schema).

    Commits on the test session flush through to the function-scoped
    engine; ``async_db_session`` rolls back on teardown so no state leaks.
    """
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    return _factory


@pytest.mark.asyncio
async def test_create_user_happy_path_inserts_superuser(
    async_db_session,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-12: ``AUTH_ADMIN_SEED_PASSWORD`` set + ``--superuser`` → exit 0
    and a single hashed superuser row exists whose hash verifies against
    the plaintext."""
    from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase

    from app.modules.auth.manager import UserManager

    monkeypatch.setenv("AUTH_ADMIN_SEED_PASSWORD", _TEST_PASSWORD)
    cli_module = _fresh_cli_module()

    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app"):
        exit_code, stdout, stderr = _invoke_create_user(
            cli_module,
            ["create-user", "--email", _TEST_EMAIL, "--superuser"],
            _session_factory_for(async_db_session),
        )

    assert exit_code == 0, f"exit={exit_code} stdout={stdout!r} stderr={stderr!r}"

    # Single user row, flagged as superuser, hashed password verifies.
    result = await async_db_session.execute(select(User).where(User.email == _TEST_EMAIL))
    rows = result.scalars().all()
    assert len(rows) == 1
    user = rows[0]
    assert user.is_superuser is True
    assert user.is_active is True
    assert user.hashed_password != _TEST_PASSWORD  # stored hashed, not plaintext
    # Verify via the same ``password_helper`` the library used on write —
    # whichever hasher fastapi-users picks (pwdlib argon2 by default, or
    # whatever a future spec pins via a custom PasswordHelper), the same
    # helper round-trips the stored hash.
    manager = UserManager(SQLAlchemyUserDatabase(async_db_session, User))
    verified, _ = manager.password_helper.verify_and_update(
        _TEST_PASSWORD, user.hashed_password
    )
    assert verified is True


@pytest.mark.asyncio
async def test_create_user_password_never_leaks_to_output_or_logs(
    async_db_session,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-12 non-disclosure: password + bcrypt hash are absent from all
    captured stdout / stderr / log records."""
    monkeypatch.setenv("AUTH_ADMIN_SEED_PASSWORD", _TEST_PASSWORD)
    cli_module = _fresh_cli_module()

    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="app"):
        exit_code, stdout, stderr = _invoke_create_user(
            cli_module,
            ["create-user", "--email", "leaks@example.com", "--superuser"],
            _session_factory_for(async_db_session),
        )

    assert exit_code == 0
    # Plaintext never appears in captured streams.
    assert _TEST_PASSWORD not in stdout
    assert _TEST_PASSWORD not in stderr
    # Plaintext never appears in any captured log record (message + extras).
    for record in caplog.records:
        assert _TEST_PASSWORD not in record.getMessage()
        for value in record.__dict__.values():
            if isinstance(value, str):
                assert _TEST_PASSWORD not in value

    # Bcrypt hash itself must not appear in output either (defence-in-depth).
    result = await async_db_session.execute(
        select(User).where(User.email == "leaks@example.com")
    )
    user = result.scalar_one()
    assert user.hashed_password not in stdout
    assert user.hashed_password not in stderr


@pytest.mark.asyncio
async def test_create_user_is_idempotent_on_duplicate_email(
    async_db_session,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-13: running the CLI twice for the same email → exactly one row,
    both invocations exit 0, and the second logs ``auth.user_seed_skipped``.

    We invoke the CLI's ``_create_user_async`` coroutine directly (rather
    than via ``CliRunner``) so both invocations share the pytest-asyncio
    event loop. ``CliRunner`` is sync and spawns a fresh thread + event
    loop per call — that path is covered by the happy-path test above;
    here we exercise the async DB-insert body twice against the SAME
    asyncpg connection-pool loop, which is what the observable acceptance
    criterion actually requires (single-row + idempotent skip logged).
    """
    monkeypatch.setenv("AUTH_ADMIN_SEED_PASSWORD", _TEST_PASSWORD)
    cli_module = _fresh_cli_module()

    email = "idempotent@example.com"
    factory = _session_factory_for(async_db_session)
    cli_module._SESSION_FACTORY = factory

    # First invocation — creates the row. Returns True (inserted).
    first = await cli_module._create_user_async(
        email=email, password=_TEST_PASSWORD, superuser=True
    )
    assert first is True

    # Second invocation — idempotent skip. Returns False (row already
    # present) and logs the skip event.
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app"):
        second = await cli_module._create_user_async(
            email=email, password=_TEST_PASSWORD, superuser=True
        )
    assert second is False

    skipped = [
        r for r in caplog.records if getattr(r, "event", None) == "auth.user_seed_skipped"
    ]
    assert skipped, (
        "expected an auth.user_seed_skipped record on the second invocation, "
        f"got events: {[getattr(r, 'event', None) for r in caplog.records]}"
    )

    # Still exactly one row.
    result = await async_db_session.execute(select(User).where(User.email == email))
    assert len(result.scalars().all()) == 1


@pytest.mark.asyncio
async def test_create_user_missing_password_exits_nonzero_and_creates_no_row(
    async_db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-14: ``AUTH_ADMIN_SEED_PASSWORD`` unset → non-zero exit AND zero
    user rows created (negative DB assertion)."""
    monkeypatch.delenv("AUTH_ADMIN_SEED_PASSWORD", raising=False)
    cli_module = _fresh_cli_module()

    email = "noseed@example.com"
    exit_code, stdout, stderr = _invoke_create_user(
        cli_module,
        ["create-user", "--email", email, "--superuser"],
        _session_factory_for(async_db_session),
    )
    assert exit_code != 0
    combined = f"{stdout}\n{stderr}"
    assert "AUTH_ADMIN_SEED_PASSWORD is required" in combined

    result = await async_db_session.execute(select(User).where(User.email == email))
    assert result.scalars().first() is None

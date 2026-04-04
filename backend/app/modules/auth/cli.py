"""Admin-bootstrap CLI (T10 — REQ-12, REQ-13, REQ-14).

Exposes a Typer ``create-user`` command that creates a new ``User`` row via
fastapi-users' ``UserManager``. The initial password is read from the
``AUTH_ADMIN_SEED_PASSWORD`` environment variable exclusively — there is no
``--password`` flag, so the password never surfaces in process argv.

Behaviour:

* REQ-12: happy path → ``UserManager.create(UserCreate(...))`` inserts a
  new bcrypt-hashed user row; commits the session; exits 0.
* REQ-13: if a user with the supplied email already exists, the library
  raises ``fastapi_users.exceptions.UserAlreadyExists``; we catch it,
  emit ``auth.user_seed_skipped``, and exit 0 (idempotent).
* REQ-14: missing / empty ``AUTH_ADMIN_SEED_PASSWORD`` → non-zero exit
  with a clear error message, no DB work performed.

Import discipline: T10 lifts the T06 ban on ``app.core.db`` /
``app.modules.auth.models`` imports now that ``sqlalchemy-setup`` is ✅ and
``UserManager`` + ``User`` are available. The module-level ``_SESSION_FACTORY``
seam defaults to ``app.core.db.async_session`` but tests can override it to
point at the ``async_db_session`` testcontainers session without touching
the production wiring.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import TYPE_CHECKING

import typer
from fastapi_users.exceptions import UserAlreadyExists
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase

from app.core.db import async_session as _default_session_factory
from app.core.logging import logger
from app.modules.auth.manager import UserManager

if TYPE_CHECKING:
    import uuid
from app.modules.auth.models import User
from app.modules.auth.schemas import UserCreate

# ``no_args_is_help=True`` + an explicit empty callback keep the single
# ``create-user`` command addressable as a subcommand (``create-user ...``)
# instead of Typer's default single-command collapse (where Typer drops the
# command name from argv). The tests invoke via ``["create-user", ...]``.
app = typer.Typer(help="Auth-foundation admin CLI.", no_args_is_help=True)


@app.callback()
def _root() -> None:
    """Root callback — required so Typer treats ``create-user`` as a real
    subcommand name rather than collapsing the single-command CLI."""


# Operator-facing error text (not a secret). S105 flags the "PASSWORD" substring.
_MISSING_PASSWORD_MESSAGE = (
    "AUTH_ADMIN_SEED_PASSWORD is required: set the env var before invoking "  # noqa: S105
    "`create-user`. The password MUST NOT be passed as an argv."
)


# Test seam: tests may monkeypatch this to an async-context-manager factory
# that yields the testcontainers-backed ``AsyncSession``. Production uses the
# module-level ``async_session`` factory imported from ``app.core.db``.
_SESSION_FACTORY = _default_session_factory


async def _create_user_async(email: str, password: str, superuser: bool) -> bool:
    """Open a DB session and create (or skip) the user.

    Returns ``True`` when a new row was inserted, ``False`` on idempotent
    skip. Commits the session on success so the row survives the CLI's
    one-shot lifecycle.
    """
    async with _SESSION_FACTORY() as session:
        user_db: SQLAlchemyUserDatabase[User, uuid.UUID] = SQLAlchemyUserDatabase(
            session, User
        )
        manager = UserManager(user_db)
        try:
            await manager.create(
                UserCreate(email=email, password=password, is_superuser=superuser),
            )
        except UserAlreadyExists:
            # REQ-13: idempotent skip. ``user_id`` intentionally omitted —
            # we don't leak the existing row's id via a best-effort lookup
            # because the CLI is an operator tool, not an enumeration API.
            logger.info(
                "auth.user_seed_skipped",
                extra={"event": "auth.user_seed_skipped", "email": email},
            )
            return False
        else:
            await session.commit()
            return True


@app.command("create-user")
def create_user(
    email: str = typer.Option(
        ...,
        "--email",
        help="Email address for the new user (used as login identifier).",
    ),
    superuser: bool = typer.Option(
        False,
        "--superuser/--no-superuser",
        help="Grant the new user superuser privileges (default: no).",
    ),
) -> None:
    """Create a bootstrap user. Password MUST come from ``AUTH_ADMIN_SEED_PASSWORD``.

    REQ-14: missing / empty ``AUTH_ADMIN_SEED_PASSWORD`` → non-zero exit with
    a clear error message. REQ-12: password sourced from env exclusively —
    there is intentionally NO ``--password`` flag, so any attempt to pass
    ``--password`` on argv fails with Typer's standard "No such option"
    error (handled by Click/Typer before this body runs). REQ-13: duplicate
    email is a no-op idempotent skip (exits 0).
    """
    password = os.environ.get("AUTH_ADMIN_SEED_PASSWORD", "")
    if not password:
        typer.echo(_MISSING_PASSWORD_MESSAGE, err=True)
        raise typer.Exit(code=1)

    # Design note: the spec allows (but does not require) clearing
    # ``AUTH_ADMIN_SEED_PASSWORD`` from ``os.environ`` immediately after
    # read. We do NOT pop it here — that would break REQ-13's idempotent
    # re-invocation contract (a repeat CLI call in the same process would
    # lose the env var mid-flight). The password's in-memory lifetime is
    # already bounded by the CLI process's one-shot run; the local
    # ``password`` string is reclaimed at function return.

    coro = _create_user_async(email=email, password=password, superuser=superuser)
    _run_async(coro)


def _run_async(coro: object) -> None:
    """Execute ``coro`` whether or not an event loop is already running.

    Production path (CLI invoked from a shell): no loop is running →
    ``asyncio.run`` creates one, executes, and closes it.

    Test path (CLI invoked inside a ``pytest.mark.asyncio`` test via
    ``CliRunner``): the pytest-asyncio loop is already running in this
    thread, so ``asyncio.run`` would raise. Fall back to a dedicated
    thread running its own loop — this mirrors how ``anyio`` /
    ``asgiref.sync.async_to_sync`` handle the same nested-loop problem.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # No loop running — safe to use asyncio.run.
        asyncio.run(coro)  # type: ignore[arg-type]
        return

    # A loop is already running in this thread (pytest-asyncio test
    # execution). Offload to a fresh thread with its own loop.
    import threading

    error_box: list[BaseException] = []

    def _runner() -> None:
        try:
            asyncio.run(coro)  # type: ignore[arg-type]
        except BaseException as exc:
            # Capture and re-raise from the main thread so test-path
            # failures surface through CliRunner as ``result.exception``.
            error_box.append(exc)

    thread = threading.Thread(target=_runner)
    thread.start()
    thread.join()
    if error_box:
        raise error_box[0]


def main() -> None:  # pragma: no cover — entry-point shim for console scripts
    """Console-script entrypoint. Exists for `python -m app.modules.auth.cli`
    and future ``pyproject.toml`` console-script wiring."""
    sys.exit(app(prog_name="autointel-auth") or 0)


__all__ = ["app", "create_user", "main"]


if __name__ == "__main__":  # pragma: no cover — script-mode entry
    main()

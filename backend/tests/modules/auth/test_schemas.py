"""REQ-2 unit tests for auth schemas (UserRead / UserCreate / UserUpdate).

Tests assert the public schema shape without touching the DB or network.
See ``docs/specs/auth-foundation/tasks.md`` T04.
"""

from __future__ import annotations

import importlib
import sys
from datetime import datetime
from uuid import UUID


def test_user_read_excludes_hashed_password() -> None:
    """REQ-2: `UserRead` MUST NOT surface `hashed_password` to clients."""
    from app.modules.auth.schemas import UserRead

    assert "hashed_password" not in UserRead.model_fields


def test_user_read_contains_required_public_fields() -> None:
    """REQ-2: `UserRead` includes id, email, is_active, is_superuser, created_at."""
    from app.modules.auth.schemas import UserRead

    fields = UserRead.model_fields
    for required in ("id", "email", "is_active", "is_superuser", "created_at"):
        assert required in fields, f"UserRead missing required field: {required}"

    # id must be UUID-typed (fastapi-users BaseUser[UUID] parametrization)
    assert fields["id"].annotation is UUID
    # created_at must be datetime-typed (REQ-1 surfacing via UserRead)
    assert fields["created_at"].annotation is datetime


def test_user_create_has_email_and_password() -> None:
    """REQ-2: `UserCreate` exposes email + password for account creation."""
    from app.modules.auth.schemas import UserCreate

    fields = UserCreate.model_fields
    assert "email" in fields
    assert "password" in fields


def test_user_update_has_optional_email_password_flags() -> None:
    """REQ-2: `UserUpdate` exposes optional password/email/is_active/is_superuser.

    fastapi-users' BaseUserUpdate declares these as optional (default None).
    """
    from app.modules.auth.schemas import UserUpdate

    fields = UserUpdate.model_fields
    for required in ("password", "email", "is_active", "is_superuser"):
        assert required in fields, f"UserUpdate missing required field: {required}"
        # fastapi-users' BaseUserUpdate declares these as optional (default None)
        assert fields[required].is_required() is False, (
            f"UserUpdate.{required} should be optional per REQ-2"
        )


def test_schemas_module_import_has_no_side_effects(monkeypatch) -> None:
    """Importing `app.modules.auth.schemas` must not touch DB / network.

    We purge the module from sys.modules, install guards on DB/network entry points,
    and re-import. Any guard trip fails the test.
    """
    tripped: list[str] = []

    def _trip(name: str):
        def _raise(*_a, **_kw):
            tripped.append(name)
            raise AssertionError(f"schemas import touched forbidden resource: {name}")

        return _raise

    # Block common side-effect surfaces. If schemas.py tried to call these at import,
    # we'd see the AssertionError.
    import socket

    monkeypatch.setattr(socket.socket, "connect", _trip("socket.connect"))

    # Force reimport
    schemas_mod = "app.modules.auth.schemas"
    for mod in list(sys.modules):
        if mod == schemas_mod or mod.startswith(schemas_mod + "."):
            del sys.modules[mod]

    importlib.import_module("app.modules.auth.schemas")

    assert tripped == [], f"side effects detected during import: {tripped}"

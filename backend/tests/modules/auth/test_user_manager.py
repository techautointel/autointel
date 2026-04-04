"""T07 — UserManager + auth_backend + fastapi-users wiring (REQ-17 scaffold).

Asserts the following observable surface exposed by
``app.modules.auth.deps`` + ``app.modules.auth.manager``:

* ``fastapi_users``, ``auth_backend``, ``current_active_user``,
  ``get_user_manager`` are all importable from ``app.modules.auth.deps``.
* ``auth_backend`` uses the canonical name ``"autointel_session"`` and a
  ``CookieTransport`` whose attrs match the spec-defined cookie shape
  (REQ-3 / REQ-5 / REQ-10).
* ``auth_backend.get_strategy()`` returns a ``DatabaseStrategy`` with
  ``lifetime_seconds == settings.SESSION_LIFETIME_SECONDS``.
* ``UserManager`` emits structured ``auth.user_registered`` /
  ``auth.user_logged_in`` log events carrying ``user_id`` (REQ-17), and
  never leaks the plaintext password to log output.
* ``CookieTransport.cookie_secure`` flips from ``False`` in ``local`` to
  ``True`` in ``production`` (REQ-3).

Module-scope imports only — per the T05 precedent, importing the ``User``
/ ``SessionToken`` models at module scope is load-bearing so
``Base.metadata`` is populated before the async-engine fixture runs
``create_all``.
"""

from __future__ import annotations

import logging
from uuid import UUID

import pytest
from fastapi_users.authentication import AuthenticationBackend, CookieTransport
from fastapi_users.authentication.strategy.db import DatabaseStrategy

from app.modules.auth.models import SessionToken, User  # noqa: F401 — Base.metadata

_TEST_PASSWORD = "S3cretP@ssw0rd-unique-marker"
_TEST_EMAIL = "registered@example.com"


def test_deps_module_exposes_required_symbols() -> None:
    """REQ-17 scaffold: the deps module exports all required primitives."""
    from app.modules.auth import deps

    required = (
        "fastapi_users",
        "auth_backend",
        "current_active_user",
        "get_user_manager",
    )
    for name in required:
        assert hasattr(deps, name), f"deps.{name} missing"


def test_auth_backend_name_is_autointel_session() -> None:
    """Backend name — we pick ``autointel_session`` so it matches the cookie."""
    from app.modules.auth.deps import auth_backend

    assert isinstance(auth_backend, AuthenticationBackend)
    assert auth_backend.name == "autointel_session"


def test_auth_backend_cookie_transport_attrs() -> None:
    """REQ-3 / REQ-5 / REQ-10: cookie shape matches the spec."""
    from app.modules.auth.deps import auth_backend

    transport = auth_backend.transport
    assert isinstance(transport, CookieTransport)
    assert transport.cookie_name == "autointel_session"
    assert transport.cookie_max_age == 604800
    assert transport.cookie_httponly is True
    assert transport.cookie_samesite == "lax"


def test_auth_backend_strategy_is_database_strategy_with_7d_lifetime() -> None:
    """REQ-10: strategy is DatabaseStrategy with 7-day lifetime."""
    from app.modules.auth.deps import auth_backend

    # ``get_strategy`` is a FastAPI dependency callable expecting a token
    # DB instance. Build a dummy stand-in and introspect the returned
    # strategy — we only care about its type and lifetime.
    class _DummyTokenDB:
        pass

    strategy = auth_backend.get_strategy(_DummyTokenDB())  # type: ignore[arg-type]
    assert isinstance(strategy, DatabaseStrategy)
    assert strategy.lifetime_seconds == 604800


@pytest.mark.parametrize(
    ("environment", "expected_secure"),
    [("local", False), ("production", True)],
)
def test_cookie_secure_flips_by_environment(
    environment: str,
    expected_secure: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-3: ``cookie_secure`` is False in local/dev and True in production.

    Re-fetches ``settings`` from ``sys.modules["app.core.config"]`` at test
    time because prior tests in the full suite sometimes ``importlib.reload``
    the config module — re-binding the module-level ``settings`` singleton
    to a new object. We must mutate the CURRENT singleton, not the one bound
    at this test module's import time, so the reloaded ``deps.py`` (which
    re-imports ``settings`` from ``app.core.config``) observes the flip.
    """
    import importlib
    import sys

    import app.modules.auth.deps as deps_module

    live_settings = sys.modules["app.core.config"].settings
    monkeypatch.setattr(live_settings, "ENVIRONMENT", environment, raising=False)
    reloaded = importlib.reload(deps_module)
    try:
        transport = reloaded.auth_backend.transport
        assert transport.cookie_secure is expected_secure
    finally:
        # Restore the module to its local-env state for subsequent tests.
        monkeypatch.setattr(live_settings, "ENVIRONMENT", "local", raising=False)
        importlib.reload(deps_module)


@pytest.mark.asyncio
async def test_user_manager_emits_user_registered_log_event(
    async_db_session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-17: ``auth.user_registered`` log event with ``user_id`` on create.

    Also asserts the plaintext password does NOT appear anywhere in
    captured records (the PII-non-disclosure half of REQ-17).
    """
    from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase

    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(async_db_session, User)
    manager = UserManager(user_db)

    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app"):
        user = await manager.create(
            UserCreate(email=_TEST_EMAIL, password=_TEST_PASSWORD),
        )

    # Event present with user_id field.
    registered_records = [
        r for r in caplog.records if getattr(r, "event", None) == "auth.user_registered"
    ]
    assert registered_records, (
        f"expected an auth.user_registered log record, got: "
        f"{[(r.name, getattr(r, 'event', None), r.getMessage()) for r in caplog.records]}"
    )
    record = registered_records[0]
    assert getattr(record, "user_id", None) == str(user.id)
    assert isinstance(user.id, UUID)

    # PII: the raw password must not appear in any captured record.
    for r in caplog.records:
        assert _TEST_PASSWORD not in r.getMessage()
        for value in r.__dict__.values():
            if isinstance(value, str):
                assert _TEST_PASSWORD not in value

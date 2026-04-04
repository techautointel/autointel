"""T03 settings extension tests: auth-foundation REQ-9 + REQ-15.

Covers the six acceptance bullets listed in ``docs/specs/auth-foundation/tasks.md``
for task T03:

1. ``AUTH_SESSION_SECRET`` unset → ``Settings()`` fails fast (raises) and the
   process would exit non-zero. The fail-fast surface is
   ``app.core.secrets.MissingRequiredSecretError`` — ``AUTH_SESSION_SECRET`` is
   already a ``REQUIRED_SECRETS`` entry resolved via the provider at Settings()
   construction time (per secrets-wiring T06).
2. ``AUTH_SESSION_SECRET`` set + default env → ``AUTH_BCRYPT_ROUNDS == 12``.
3. ``AUTH_BCRYPT_ROUNDS=10`` env → ``AUTH_BCRYPT_ROUNDS == 10``.
4. ``AUTH_ADMIN_SEED_PASSWORD`` is optional / defaults-friendly for the Settings
   object. (It is a REQUIRED_SECRETS key resolved via the provider with a
   test-only default from conftest; this test asserts the Settings field exists,
   is a ``str``, and contains the conftest default in a clean env.)
5. ``SESSION_COOKIE_NAME == "autointel_session"`` default.
6. ``SESSION_LIFETIME_SECONDS == 604800`` default.
7. ``REDIS_URL`` has a sensible default wired via the provider / conftest.
"""

from __future__ import annotations

import importlib
import sys

import pytest


def _fresh_config_module():
    """Re-import ``app.core.config`` so the module-level ``settings = Settings()``
    line re-executes against the current ``os.environ`` snapshot.

    The ``_resolve_all_secrets`` LRU cache must be cleared between cases or
    secret resolution leaks across tests.
    """
    sys.modules.pop("app.core.config", None)
    config_module = importlib.import_module("app.core.config")
    config_module._resolve_all_secrets.cache_clear()
    return config_module


def test_auth_session_secret_unset_fails_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-9: ``AUTH_SESSION_SECRET`` absent at startup → fail-fast raise.

    The raise surface is ``MissingRequiredSecretError`` from the provider
    layer (secrets-wiring T06 classified ``AUTH_SESSION_SECRET`` as a
    REQUIRED_SECRET). An unhandled raise at Settings() construction in the
    module-level ``settings = Settings()`` call is what causes the process
    to exit non-zero during app startup.
    """
    # Clear any cached config module so the re-import below re-executes
    # module-level ``settings = Settings()`` against the now-cleared env.
    # Also clear the _resolve_all_secrets LRU on the current module (if
    # any) so a prior successful resolution does not short-circuit the
    # provider call that should raise.
    if "app.core.config" in sys.modules:
        sys.modules["app.core.config"]._resolve_all_secrets.cache_clear()
        sys.modules.pop("app.core.config", None)
    monkeypatch.delenv("AUTH_SESSION_SECRET", raising=False)

    from app.core.secrets import MissingRequiredSecretError

    with pytest.raises(MissingRequiredSecretError) as excinfo:
        importlib.import_module("app.core.config")
    assert "AUTH_SESSION_SECRET" in str(excinfo.value)


def test_auth_bcrypt_rounds_default_is_12(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-15: ``AUTH_BCRYPT_ROUNDS`` defaults to 12 when unset."""
    monkeypatch.delenv("AUTH_BCRYPT_ROUNDS", raising=False)
    settings = _fresh_config_module().Settings()
    assert settings.AUTH_BCRYPT_ROUNDS == 12


def test_auth_bcrypt_rounds_honors_env_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-15: ``AUTH_BCRYPT_ROUNDS=10`` env var is honored by Settings."""
    monkeypatch.setenv("AUTH_BCRYPT_ROUNDS", "10")
    settings = _fresh_config_module().Settings()
    assert settings.AUTH_BCRYPT_ROUNDS == 10


def test_auth_admin_seed_password_is_string_typed_field() -> None:
    """``AUTH_ADMIN_SEED_PASSWORD`` is a declared Settings field of type str.

    It is resolved via the SecretProvider at Settings() construction
    (REQUIRED_SECRET per secrets-wiring T06). The conftest default keeps
    the hermetic suite runnable without a real .env. This test only asserts
    the field exists and is exposed as a str so downstream consumers
    (the CLI in T06/T10) can type against it.
    """
    settings = _fresh_config_module().Settings()
    assert hasattr(settings, "AUTH_ADMIN_SEED_PASSWORD")
    assert isinstance(settings.AUTH_ADMIN_SEED_PASSWORD, str)


def test_session_cookie_name_default() -> None:
    """REQ-3 / REQ-10: ``SESSION_COOKIE_NAME`` defaults to ``autointel_session``."""
    settings = _fresh_config_module().Settings()
    assert settings.SESSION_COOKIE_NAME == "autointel_session"


def test_session_lifetime_seconds_default() -> None:
    """REQ-10: ``SESSION_LIFETIME_SECONDS`` defaults to 604800 (7 days)."""
    settings = _fresh_config_module().Settings()
    assert settings.SESSION_LIFETIME_SECONDS == 604800


def test_redis_url_resolves_to_non_empty_value() -> None:
    """REQ-11: ``REDIS_URL`` has a sensible value available.

    Already wired via the SecretProvider (conftest supplies a test default).
    This test asserts the field exists and is non-empty — confirming the
    auth module can consume ``settings.REDIS_URL`` for fastapi-limiter.
    """
    settings = _fresh_config_module().Settings()
    assert hasattr(settings, "REDIS_URL")
    assert settings.REDIS_URL
    assert settings.REDIS_URL.startswith("redis://")

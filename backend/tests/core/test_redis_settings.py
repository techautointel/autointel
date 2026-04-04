"""Tests for Redis env-var fail-fast settings (REQ-2)."""

from __future__ import annotations

import importlib

import pytest
from pydantic import SecretStr, ValidationError


def _fresh_settings():
    """Re-import config module so Settings() sees the current env.

    Passes ``_env_file=None`` so pydantic-settings does NOT load the repo-root
    ``.env`` (which populates REDIS_HOST / REDIS_PASSWORD with real dev values
    and would defeat fail-fast assertions).
    """
    import app.core.config as config_module

    importlib.reload(config_module)
    return config_module.Settings(_env_file=None)


def _set_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Populate every currently-required Settings env var."""
    monkeypatch.setenv("POSTGRES_SERVER", "db")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_USER", "autointel")
    monkeypatch.setenv("POSTGRES_PASSWORD", "autointel")
    monkeypatch.setenv("POSTGRES_DB", "autointel")
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")


def test_settings_loads_redis_defaults_when_required_vars_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-2: defaults for port + DB indices match the spec's logical layout."""
    _set_required_env(monkeypatch)
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "test")
    monkeypatch.delenv("REDIS_PORT", raising=False)
    monkeypatch.delenv("REDIS_DB_CACHE", raising=False)
    monkeypatch.delenv("REDIS_DB_CELERY_BROKER", raising=False)
    monkeypatch.delenv("REDIS_DB_CELERY_RESULT", raising=False)

    settings = _fresh_settings()

    assert settings.REDIS_HOST == "localhost"
    assert settings.REDIS_PORT == 6379
    assert settings.REDIS_DB_CACHE == 0
    assert settings.REDIS_DB_CELERY_BROKER == 2
    assert settings.REDIS_DB_CELERY_RESULT == 3


def test_settings_fail_fast_when_redis_host_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-2: construction raises (not first-access) when REDIS_HOST is absent."""
    _set_required_env(monkeypatch)
    monkeypatch.delenv("REDIS_HOST", raising=False)
    monkeypatch.setenv("REDIS_PASSWORD", "test")

    with pytest.raises(ValidationError):
        _fresh_settings()


def test_settings_fail_fast_when_redis_password_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-2: construction raises (not first-access) when REDIS_PASSWORD is absent."""
    _set_required_env(monkeypatch)
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)

    with pytest.raises(ValidationError):
        _fresh_settings()


def test_settings_redis_password_not_in_repr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-2 security: SecretStr prevents leaking the password through repr()."""
    _set_required_env(monkeypatch)
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "test_password")

    settings = _fresh_settings()

    assert isinstance(settings.REDIS_PASSWORD, SecretStr)
    assert "test_password" not in repr(settings)
    assert settings.REDIS_PASSWORD.get_secret_value() == "test_password"

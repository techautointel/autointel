"""Tests for the regitra-auto-ingest helpers + config-default surface.

Scope (T02): cover ONLY the two helpers (``resolved_cache_dir`` +
``make_run_dir``) and the two new ``Settings`` fields
(``REGITRA_TP_SOURCE_URL`` + ``REGITRA_AUTO_INGEST_CACHE_DIR``). The
orchestrator (``auto_ingest_if_new``) lands in T03 and gets its own
test block appended to this file.

The ``Settings``-construction tests mirror the existing
``tests/core/test_settings_integration.py`` pattern: a fresh import of
``app.core.config`` plus ``monkeypatch.setenv`` on the env vars the
field defaults are keyed on (``ENVIRONMENT``).
"""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path
from unittest import mock
from unittest.mock import Mock

import pytest


def _fresh_config_module():
    """Drop+reload ``app.core.config`` so a new ``Settings()`` sees the
    current env state. Mirrors ``tests/core/test_settings_integration.py``.
    """
    sys.modules.pop("app.core.config", None)
    config_module = importlib.import_module("app.core.config")
    config_module._resolve_all_secrets.cache_clear()
    return config_module


_SPEC_URL = (
    "https://www.regitra.lt/wp-content/uploads/failai/Atviri_TP_parko_duomenys.zip"
)


def _build_settings_with_env_provider():
    """Force the ``EnvSecretProvider`` regardless of ``ENVIRONMENT`` so the
    production / staging branches do not try to hit GCP Secret Manager.

    Mirrors the existing pattern in
    ``tests/core/test_settings_integration.py``: wrap
    ``EnvSecretProvider`` in a spy and patch ``get_secret_provider`` for
    the duration of the ``Settings()`` construction.
    """
    from app.core.secrets import EnvSecretProvider

    spy = Mock(wraps=EnvSecretProvider())
    with mock.patch(
        "app.core.secrets.get_secret_provider",
        return_value=spy,
    ):
        return _fresh_config_module().Settings()


# ---------------------------------------------------------------------------
# config defaults
# ---------------------------------------------------------------------------


def test_config_regitra_tp_source_url_default_matches_spec(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-11 (spec literal): the default URL points at the publisher's
    Regitra ZIP exactly as listed in the spec Background."""
    monkeypatch.delenv("REGITRA_TP_SOURCE_URL", raising=False)
    settings = _fresh_config_module().Settings()
    assert settings.REGITRA_TP_SOURCE_URL == _SPEC_URL


def test_config_cache_dir_default_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-11: production default resolves to ``/tmp/regitra-auto-ingest/``."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("REGITRA_AUTO_INGEST_CACHE_DIR", raising=False)
    settings = _build_settings_with_env_provider()
    assert Path(settings.REGITRA_AUTO_INGEST_CACHE_DIR) == Path(
        "/tmp/regitra-auto-ingest",  # noqa: S108 — production default per REQ-11
    )


@pytest.mark.parametrize("environment", ["local", "staging"])
def test_config_cache_dir_default_non_production(
    monkeypatch: pytest.MonkeyPatch,
    environment: str,
) -> None:
    """REQ-11: dev/staging default resolves to ``./data/regitra-cache/``
    (resolved relative to cwd — implementer choice documented in
    notes.md)."""
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.delenv("REGITRA_AUTO_INGEST_CACHE_DIR", raising=False)
    settings = _build_settings_with_env_provider()
    assert Path(settings.REGITRA_AUTO_INGEST_CACHE_DIR) == Path("./data/regitra-cache")


def test_config_cache_dir_env_override_wins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-11: explicit ``REGITRA_AUTO_INGEST_CACHE_DIR`` env var wins over
    the environment-keyed default, even in production."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("REGITRA_AUTO_INGEST_CACHE_DIR", "/var/tmp/foo")  # noqa: S108
    settings = _build_settings_with_env_provider()
    assert Path(settings.REGITRA_AUTO_INGEST_CACHE_DIR) == Path("/var/tmp/foo")  # noqa: S108


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _make_settings(
    monkeypatch: pytest.MonkeyPatch,
    cache_dir: Path,
):
    """Build a fresh ``Settings`` instance whose
    ``REGITRA_AUTO_INGEST_CACHE_DIR`` points at ``cache_dir``."""
    monkeypatch.setenv("REGITRA_AUTO_INGEST_CACHE_DIR", str(cache_dir))
    return _fresh_config_module().Settings()


def test_resolved_cache_dir_creates_directory_idempotently(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """REQ-11: ``resolved_cache_dir`` mkdir's the path on first access and
    is a no-op on subsequent calls. The returned value is a ``Path``."""
    from app.modules.vehicles.auto_ingest import resolved_cache_dir

    target = tmp_path / "cache-root"
    assert not target.exists()
    settings = _make_settings(monkeypatch, target)

    result = resolved_cache_dir(settings)
    assert isinstance(result, Path)
    assert result == target
    assert result.is_dir()

    # Idempotent: second call returns the same path and does not raise.
    result_again = resolved_cache_dir(settings)
    assert result_again == target
    assert result_again.is_dir()


def test_make_run_dir_creates_iso8601_subdir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """REQ-4 (timestamped subdir): ``make_run_dir`` creates a child whose
    name matches the filesystem-safe ISO-8601 UTC pattern
    ``YYYY-MM-DDTHH-MM-SSZ`` and ensures the directory exists."""
    from app.modules.vehicles.auto_ingest import make_run_dir

    settings = _make_settings(monkeypatch, tmp_path / "cache")

    run_dir = make_run_dir(settings)
    assert isinstance(run_dir, Path)
    assert run_dir.is_dir()
    assert run_dir.parent == tmp_path / "cache"
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z$", run_dir.name)

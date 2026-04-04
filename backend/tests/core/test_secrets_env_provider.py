"""Unit tests for ``app.core.secrets.EnvSecretProvider``.

Covers REQ-1 (provider contract — single ``get`` call per key returns the
env value), REQ-2 (local-branch ``EnvSecretProvider`` reads from
``os.environ`` passthrough and must not import ``google.cloud.secretmanager``
at import time), REQ-5 local branch (missing required secret raises
``MissingRequiredSecretError`` naming the key + provider, without the
value), and REQ-6 local branch (absent optional secret returns ``None``).
"""

from __future__ import annotations

import importlib
import sys
from unittest import mock

import pytest


# REQ-1 / REQ-2
def test_env_provider_reads_from_os_environ_for_database_url() -> None:
    """REQ-1 / REQ-2: ``EnvSecretProvider.get`` returns the matching value
    from ``os.environ`` for a required secret key (happy path)."""
    from app.core.secrets import EnvSecretProvider

    with mock.patch.dict(
        "os.environ",
        {"DATABASE_URL": "postgresql://x"},
        clear=False,
    ):
        provider = EnvSecretProvider()
        assert provider.get("DATABASE_URL") == "postgresql://x"


# REQ-5
def test_env_provider_missing_required_raises_and_hides_value() -> None:
    """REQ-5 (local): missing required secret raises
    ``MissingRequiredSecretError`` whose message contains the key name and
    the provider class name, and does NOT include the (empty) value."""
    from app.core.secrets import (
        EnvSecretProvider,
        MissingRequiredSecretError,
    )

    with mock.patch.dict("os.environ", {}, clear=True):
        provider = EnvSecretProvider()
        with pytest.raises(MissingRequiredSecretError) as excinfo:
            provider.get("DATABASE_URL")

    msg = str(excinfo.value)
    assert "DATABASE_URL" in msg
    assert "EnvSecretProvider" in msg
    # Must not leak an (empty) secret value — typical leakage patterns:
    assert "=''" not in msg
    assert '=""' not in msg
    assert "value=" not in msg.lower()


# REQ-6
def test_env_provider_missing_optional_returns_none() -> None:
    """REQ-6 (local): absent optional secret returns ``None`` — no raise."""
    from app.core.secrets import EnvSecretProvider

    with mock.patch.dict("os.environ", {}, clear=True):
        provider = EnvSecretProvider()
        assert provider.get("SENTRY_DSN") is None
        assert provider.get("LOGFIRE_TOKEN") is None


# REQ-2
def test_importing_app_core_secrets_does_not_import_gcp_library() -> None:
    """REQ-2: importing ``app.core.secrets`` must not pull in
    ``google.cloud.secretmanager``. We install a sentinel ``MagicMock`` for
    the module in ``sys.modules`` that raises on any attribute access, then
    force a fresh import of ``app.core.secrets`` and assert the sentinel
    was never touched.
    """

    class _ExplodingSentinel:
        def __getattr__(self, name: str) -> object:  # pragma: no cover
            raise AssertionError(
                "app.core.secrets eagerly touched google.cloud.secretmanager"
                f" (attr={name!r}); it must lazy-import inside"
                " SecretManagerProvider only.",
            )

    sentinel = _ExplodingSentinel()

    # Drop any cached copy of the target module so the patched sys.modules
    # is consulted during a fresh import.
    to_drop = [name for name in sys.modules if name.startswith("app.core.secrets")]
    saved = {name: sys.modules[name] for name in to_drop}
    for name in to_drop:
        del sys.modules[name]

    try:
        with mock.patch.dict(
            sys.modules,
            {
                "google.cloud.secretmanager": sentinel,  # type: ignore[dict-item]
            },
        ):
            module = importlib.import_module("app.core.secrets")
            # Touch a public symbol to ensure the import actually ran.
            assert hasattr(module, "EnvSecretProvider")
    finally:
        # Restore whatever was cached before, to avoid leaking test state.
        for name in to_drop:
            sys.modules[name] = saved[name]

"""T06 password-hasher tests — REQ-15.

Observable-acceptance assertions per ``docs/specs/auth-foundation/tasks.md``:

1. ``get_password_hasher().schemes() == ("bcrypt",)`` — the factory returns an
   object whose ``schemes()`` method enumerates configured password schemes.
2. With ``AUTH_BCRYPT_ROUNDS`` unset, the bcrypt hasher's ``default_rounds`` is
   ``12`` (REQ-15 baseline).
3. With env ``AUTH_BCRYPT_ROUNDS=10``, the effective rounds become ``10``.
4. A produced hash is exactly 60 characters (bcrypt's fixed-length encoding).

Spec constraint (scope discipline, spec.md §Constraints): "If the fastapi-users
13.x API deviates from what is described here (e.g., route names, cookie
transport constructor signature, exact DatabaseStrategy base class name), the
implementer defers to the library's current API". ``passlib`` is no longer a
dependency of the current fastapi-users release (15.x uses ``pwdlib``), so we
build on ``pwdlib`` and expose the same observable surface (``schemes()`` +
``default_rounds``) that the acceptance criteria assert against.
"""

from __future__ import annotations

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest


def _fresh_config_module():
    """Re-import ``app.core.config`` so ``AUTH_BCRYPT_ROUNDS`` is re-read."""
    sys.modules.pop("app.core.config", None)
    config_module = importlib.import_module("app.core.config")
    config_module._resolve_all_secrets.cache_clear()
    return config_module


def _fresh_password_module():
    """Re-import the password module so the hasher binds to the current rounds."""
    sys.modules.pop("app.modules.auth.password", None)
    # Also bust the config cache so the password module re-reads AUTH_BCRYPT_ROUNDS.
    _fresh_config_module()
    return importlib.import_module("app.modules.auth.password")


def test_password_hasher_exposes_bcrypt_scheme(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-15: the factory advertises bcrypt as the single configured scheme."""
    monkeypatch.delenv("AUTH_BCRYPT_ROUNDS", raising=False)
    password_module = _fresh_password_module()
    hasher = password_module.get_password_hasher()
    assert hasher.schemes() == ("bcrypt",)


def test_password_hasher_default_rounds_is_12(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-15: ``AUTH_BCRYPT_ROUNDS`` unset → bcrypt default_rounds == 12."""
    monkeypatch.delenv("AUTH_BCRYPT_ROUNDS", raising=False)
    password_module = _fresh_password_module()
    hasher = password_module.get_password_hasher()
    assert hasher.default_rounds == 12


def test_password_hasher_rounds_override_honored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-15: ``AUTH_BCRYPT_ROUNDS=10`` is honored by the hasher."""
    monkeypatch.setenv("AUTH_BCRYPT_ROUNDS", "10")
    password_module = _fresh_password_module()
    hasher = password_module.get_password_hasher()
    assert hasher.default_rounds == 10


def test_password_hasher_produces_60_char_bcrypt_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-15: bcrypt output is a fixed 60-character string."""
    monkeypatch.delenv("AUTH_BCRYPT_ROUNDS", raising=False)
    password_module = _fresh_password_module()
    hasher = password_module.get_password_hasher()
    digest = hasher.hash("correct horse battery staple")
    assert isinstance(digest, str)
    assert len(digest) == 60

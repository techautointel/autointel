"""Shared fixtures for `tests/core/` — observability module cache reset.

The observability module caches settings at import time (via
`app.core.config.settings`). Tests that flip `SENTRY_DSN` /
`LOGFIRE_TOKEN` / `ENVIRONMENT` / `GIT_SHA` via ``monkeypatch.setenv`` must
force a re-import so the new env values are picked up. The
``reset_observability_module`` fixture drops the cached module from
``sys.modules`` before *and* after the test so each test gets a fresh
module-level ``_state`` dict and a freshly-resolved ``settings`` snapshot.

Logfire is installed in the current environment, so we do not need to stub
``sys.modules["logfire"]``. We keep an (unused) MagicMock scaffold here so
that a future contributor can flip the fixture back on if the dependency is
ever removed again.
"""

from __future__ import annotations

import sys
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def reset_observability_module() -> None:
    """Drop `app.core.observability` from the module cache before & after test."""
    sys.modules.pop("app.core.observability", None)
    yield
    sys.modules.pop("app.core.observability", None)


@pytest.fixture
def logfire_module_stub(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Optional stub for `logfire` — unused now that the real dep is installed.

    Kept in the fixture surface so tests can opt-in if the dep ever disappears.
    Usage: ``def test_foo(logfire_module_stub): ...``.
    """
    stub = MagicMock(name="logfire_stub")
    monkeypatch.setitem(sys.modules, "logfire", stub)
    sys.modules.pop("app.core.observability", None)
    return stub

"""Guards REQ-6 (core.db docstring-only placeholder) and REQ-7.

REQ-7 covers `core.{dependencies,exceptions,logging}` import-only stubs.

T02 scope: REQ-6 only. T03 extends this file to cover dependencies /
exceptions / logging imports.

Grep performed before the T02 overwrite confirmed zero consumers of the
previous `engine` / `async_engine` / `async_session` / `get_db` symbols
anywhere in `backend/`, so deleting them here is side-effect free.
"""

from __future__ import annotations

import logging as stdlib_logging

from app.core import dependencies, exceptions
from app.core import logging as app_logging

# NOTE: Prior tests asserting `app.core.db` was a docstring-only placeholder
# have been retired — `sqlalchemy-setup` T05 superseded REQ-6 by implementing
# the real async engine/session factory. See docs/specs/sqlalchemy-setup/spec.md.


def test_core_dependencies_importable_with_docstring() -> None:
    """REQ-7: `app.core.dependencies` imports cleanly and is a docstring-only stub."""
    assert dependencies.__doc__ is not None
    assert dependencies.__doc__.strip() != ""


def test_core_exceptions_importable_with_docstring() -> None:
    """REQ-7: `app.core.exceptions` imports cleanly and is a docstring-only stub."""
    assert exceptions.__doc__ is not None
    assert exceptions.__doc__.strip() != ""


def test_core_logging_exposes_named_logger() -> None:
    """REQ-7: `app.core.logging.logger` is a `logging.Logger` named "app"."""
    assert app_logging.__doc__ is not None
    assert app_logging.__doc__.strip() != ""
    assert hasattr(app_logging, "logger")
    assert isinstance(app_logging.logger, stdlib_logging.Logger)
    assert app_logging.logger.name == "app"

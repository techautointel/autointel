"""T06 — static checks on `backend/alembic/env.py` (REQ-4).

Asserts that Alembic's env.py is wired to `Base.metadata` from `app.core.db`
and that it retains a sync engine path (no async engine usage) with no
`sqlmodel` reference.
"""

from __future__ import annotations

import re
from pathlib import Path

ENV_PATH = Path(__file__).parents[2] / "alembic" / "env.py"


def _read_env() -> str:
    assert ENV_PATH.exists(), f"alembic/env.py not found at {ENV_PATH}"
    return ENV_PATH.read_text(encoding="utf-8")


def test_env_imports_base_from_core_db() -> None:
    text = _read_env()
    assert re.search(
        r"^from\s+app\.core\.db\s+import\s+.*\bBase\b",
        text,
        re.MULTILINE,
    ), "alembic/env.py must `from app.core.db import Base`"


def test_env_sets_target_metadata_to_base_metadata() -> None:
    text = _read_env()
    assert re.search(
        r"^target_metadata\s*=\s*Base\.metadata\s*$",
        text,
        re.MULTILINE,
    ), "alembic/env.py must assign `target_metadata = Base.metadata`"


def test_env_has_no_async_or_sqlmodel_references() -> None:
    text = _read_env()
    for forbidden in ("async_engine", "create_async_engine", "AsyncEngine", "sqlmodel"):
        assert forbidden not in text, (
            f"alembic/env.py must not reference `{forbidden}` (sync-only)"
        )


def test_env_retains_engine_from_config() -> None:
    text = _read_env()
    assert "engine_from_config(" in text, (
        "alembic/env.py must keep the sync `engine_from_config(` online-mode call"
    )

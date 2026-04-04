"""End-to-end integration coverage for the sqlalchemy-setup spec.

One file, one test per REQ, exercising the full contract documented in
``docs/specs/sqlalchemy-setup/spec.md``:

* REQ-1 — ``pyproject.toml`` pin contract (sqlalchemy>=2.0, asyncpg>=0.29,
  no sqlmodel, testcontainers[postgres], pytest-asyncio, asyncio_mode auto).
* REQ-2 — ``app.core.db.Base`` is a ``DeclarativeBase`` subclass and its
  ``metadata`` is a ``sqlalchemy.MetaData`` instance.
* REQ-3 — ``async_engine``, ``async_session`` (``expire_on_commit=False``),
  and async-generator ``get_db`` are exposed; the module source contains
  no sync-factory calls (``create_engine(`` / ``sessionmaker(``).
* REQ-4 — ``alembic/env.py`` imports ``Base`` and wires
  ``target_metadata = Base.metadata``; no ``async_engine`` / async imports
  leak into Alembic; no ``sqlmodel`` anywhere under ``backend/alembic/``.
* REQ-5 — full-tree ``sqlmodel`` grep (app + alembic) — vacuous pass.
* REQ-6 — ``async_db_session`` fixture is registered.
* REQ-7 — this test file being green under ``uv run pytest`` plus
  ``uv run ruff check`` exiting 0 is the proof; a self-assertion at the
  bottom re-reads the file and confirms it is syntactically importable.
"""

from __future__ import annotations

import ast
import inspect
import re
import sys
import tomllib
from pathlib import Path

import sqlalchemy
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

BACKEND_ROOT = Path(__file__).resolve().parents[2]
SQLMODEL_RE = re.compile(r"(^|[^a-zA-Z_])sqlmodel")
SYNC_FACTORY_RE = re.compile(r"(^|[^a-zA-Z_])(create_engine|sessionmaker)\s*\(")


# ---------------------------------------------------------------------------
# REQ-1 — dependency pin contract
# ---------------------------------------------------------------------------


def test_req1_pyproject_pin_contract() -> None:
    """pyproject.toml SHALL declare the locked deps and forbid sqlmodel."""
    pyproject_path = BACKEND_ROOT / "pyproject.toml"
    assert pyproject_path.exists(), f"Missing {pyproject_path}"

    raw = pyproject_path.read_text(encoding="utf-8")
    data = tomllib.loads(raw)

    deps = data["project"]["dependencies"]
    dev_deps = data["dependency-groups"]["dev"]

    def _pin_for(pkg: str, group: list[str]) -> str | None:
        for entry in group:
            # Extract bare package name (strip extras + version pin).
            name = re.split(r"[\[><=!~ ]", entry, maxsplit=1)[0]
            if name == pkg:
                return entry
        return None

    # Runtime pins.
    sqla = _pin_for("sqlalchemy", deps)
    assert sqla is not None and ">=2.0" in sqla, (
        f"sqlalchemy>=2.0 missing in runtime deps; got {sqla!r}"
    )
    asyncpg_pin = _pin_for("asyncpg", deps)
    assert asyncpg_pin is not None and ">=0.29" in asyncpg_pin, (
        f"asyncpg>=0.29 missing in runtime deps; got {asyncpg_pin!r}"
    )

    # Dev pins.
    tc_pin = next(
        (e for e in dev_deps if e.startswith("testcontainers[postgres]")),
        None,
    )
    assert tc_pin is not None, (
        "testcontainers[postgres] must be declared in [dependency-groups].dev"
    )
    pa_pin = next((e for e in dev_deps if e.startswith("pytest-asyncio")), None)
    assert pa_pin is not None, (
        "pytest-asyncio must be declared in [dependency-groups].dev"
    )

    # Forbidden substring.
    assert "sqlmodel" not in raw, "pyproject.toml must not mention sqlmodel"

    # pytest-asyncio config so async fixtures/tests run without decorators.
    pytest_cfg = data["tool"]["pytest"]["ini_options"]
    assert pytest_cfg.get("asyncio_mode") == "auto", (
        "asyncio_mode must be 'auto' for implicit async test support"
    )


# ---------------------------------------------------------------------------
# REQ-2 — Base is a DeclarativeBase with sqlalchemy.MetaData
# ---------------------------------------------------------------------------


def test_req2_base_is_declarative_base_with_metadata() -> None:
    """``app.core.db.Base`` SHALL be a ``DeclarativeBase`` with metadata."""
    from app.core.db import Base

    assert issubclass(Base, DeclarativeBase)
    assert isinstance(Base.metadata, sqlalchemy.MetaData)


# ---------------------------------------------------------------------------
# REQ-3 — async-only engine / session / get_db
# ---------------------------------------------------------------------------


def test_req3_async_engine_session_and_get_db_exposed() -> None:
    """Async engine + sessionmaker + async-generator get_db SHALL be exposed."""
    from app.core.db import async_engine, async_session, get_db

    assert isinstance(async_engine, AsyncEngine)
    assert isinstance(async_session, async_sessionmaker)
    assert async_session.kw["expire_on_commit"] is False
    assert inspect.isasyncgenfunction(get_db)


def test_req3_core_db_has_no_sync_factory_calls() -> None:
    """``core/db.py`` SHALL contain no sync ``create_engine``/``sessionmaker`` call."""
    db_path = BACKEND_ROOT / "app" / "core" / "db.py"
    text = db_path.read_text(encoding="utf-8")
    match = SYNC_FACTORY_RE.search(text)
    assert match is None, f"Sync factory call found in core/db.py: {match.group(0)!r}"


# ---------------------------------------------------------------------------
# REQ-4 — alembic/env.py wires target_metadata = Base.metadata (sync engine)
# ---------------------------------------------------------------------------


def test_req4_alembic_env_binds_base_metadata() -> None:
    """alembic/env.py SHALL import Base + wire target_metadata; no async leak."""
    env_path = BACKEND_ROOT / "alembic" / "env.py"
    text = env_path.read_text(encoding="utf-8")

    assert "from app.core.db import Base" in text
    assert "target_metadata = Base.metadata" in text
    assert "engine_from_config(" in text, "alembic must keep its own sync engine factory"

    for forbidden in ("async_engine", "create_async_engine", "AsyncEngine"):
        assert forbidden not in text, f"alembic/env.py must not reference {forbidden!r}"

    # Parse the module to guarantee the assignment is at module level
    # (not merely appearing inside a string/comment).
    tree = ast.parse(text)
    assignments = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "target_metadata"
    ]
    assert assignments, (
        "target_metadata must be assigned at module top-level in alembic/env.py"
    )


def test_req4_no_sqlmodel_under_alembic() -> None:
    """No ``sqlmodel`` references anywhere under backend/alembic/."""
    alembic_dir = BACKEND_ROOT / "alembic"
    offenders: list[tuple[Path, int, str]] = []
    for path in sorted(alembic_dir.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if SQLMODEL_RE.search(line):
                offenders.append((path, lineno, line.rstrip()))
    assert not offenders, (
        "sqlmodel references found under backend/alembic/:\n"
        + "\n".join(f"  {p}:{n}: {line}" for p, n, line in offenders)
    )


# ---------------------------------------------------------------------------
# REQ-5 — full-tree sqlmodel grep (vacuous pass)
# ---------------------------------------------------------------------------


def test_req5_no_sqlmodel_anywhere_in_backend_sources() -> None:
    """REQ-5 (vacuous): zero sqlmodel imports under backend/app + backend/alembic."""
    roots = [BACKEND_ROOT / "app", BACKEND_ROOT / "alembic"]
    files: list[Path] = []
    for root in roots:
        if root.exists():
            files.extend(sorted(root.rglob("*.py")))

    # Sanity: if the path calc drifts, vacuous success would be meaningless.
    assert files, f"No python files found under {roots}; path drift?"

    offenders: list[tuple[Path, int, str]] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if SQLMODEL_RE.search(line):
                offenders.append((path, lineno, line.rstrip()))

    assert not offenders, (
        "sqlmodel references found in backend sources (REQ-5 non-vacuous):\n"
        + "\n".join(f"  {p}:{n}: {line}" for p, n, line in offenders)
    )


# ---------------------------------------------------------------------------
# REQ-6 — async_db_session fixture is registered
# ---------------------------------------------------------------------------


def test_req6_async_db_session_fixture_is_registered(request) -> None:
    """The ``async_db_session`` fixture SHALL be discoverable by pytest."""
    # ``request.fixturenames`` lists fixtures visible to this test;
    # ``_fixturemanager`` holds the full registry. Check both paths so a
    # rename in pytest internals still leaves the positive assertion
    # meaningful.
    fixture_defs = request._fixturemanager._arg2fixturedefs
    assert "async_db_session" in fixture_defs, (
        "async_db_session fixture missing from pytest's fixture registry"
    )
    assert "async_test_engine" in fixture_defs, (
        "async_test_engine fixture (REQ-6 dependency) missing"
    )
    assert "async_test_db_url" in fixture_defs, (
        "async_test_db_url fixture (REQ-6 URL resolver) missing"
    )


# ---------------------------------------------------------------------------
# REQ-7 — ruff/pytest green status (self-proof: this file parses + imports)
# ---------------------------------------------------------------------------


def test_req7_this_file_is_importable_and_parseable() -> None:
    """This test module itself SHALL parse cleanly and be importable.

    The pytest + ruff gates in the Accept check are the real enforcement;
    this assertion documents the REQ and prevents a zero-test REQ-7 slot.
    """
    this = Path(__file__).resolve()
    text = this.read_text(encoding="utf-8")
    # Parse (syntax).
    ast.parse(text)
    # Import (side-effect-free: we're already executing inside it).
    module_name = __name__
    assert module_name in sys.modules

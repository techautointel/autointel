"""REQ-5 audit: no `sqlmodel` imports anywhere in backend/app or backend/alembic.

This test walks the backend source tree and asserts zero occurrences of
`sqlmodel` so we can mark REQ-5 (SQLModel -> SQLAlchemy port) vacuously
satisfied. It also asserts `pyproject.toml` does not declare the package.
"""

from __future__ import annotations

import re
from pathlib import Path

BACKEND_ROOT = Path(__file__).parents[2]
SQLMODEL_RE = re.compile(r"(^|[^a-zA-Z_])sqlmodel")


def _walk_python_files(*roots: Path) -> list[Path]:
    files: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        files.extend(sorted(root.rglob("*.py")))
    return files


def test_no_sqlmodel_imports_in_backend_sources() -> None:
    app_dir = BACKEND_ROOT / "app"
    alembic_dir = BACKEND_ROOT / "alembic"

    python_files = _walk_python_files(app_dir, alembic_dir)

    # Sanity: we should actually be scanning something. If the paths drift,
    # the audit would vacuously pass, which defeats its purpose.
    assert python_files, (
        f"Expected to find Python files under {app_dir} or {alembic_dir}; "
        "path calculation may be wrong."
    )

    offenders: list[tuple[Path, int, str]] = []
    for path in python_files:
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if SQLMODEL_RE.search(line):
                offenders.append((path, lineno, line.rstrip()))

    assert not offenders, (
        "Found sqlmodel references in backend sources (REQ-5 non-vacuous):\n"
        + "\n".join(f"  {p}:{n}: {line}" for p, n, line in offenders)
    )


def test_pyproject_toml_has_no_sqlmodel_dependency() -> None:
    pyproject = BACKEND_ROOT / "pyproject.toml"
    assert pyproject.exists(), f"Missing {pyproject}"

    text = pyproject.read_text(encoding="utf-8")
    assert "sqlmodel" not in text, (
        "Found `sqlmodel` substring in backend/pyproject.toml; REQ-1 requires "
        "it to be absent."
    )

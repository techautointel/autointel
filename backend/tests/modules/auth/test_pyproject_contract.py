"""T02 contract test: auth-foundation dependency presence in pyproject.toml.

Asserts the five required dep additions from T01's canonical diff are present
with the pinned versions. Per T01 notes, placement in [project].dependencies
vs [dependency-groups].dev is accepted for either-or; the contract is presence
+ pin, not section.

REQ-1 (runtime User model -> fastapi-users SQLAlchemy adapter),
REQ-11 (rate-limit -> fastapi-limiter),
REQ-15 (bcrypt cost-12 hashing -> bcrypt).
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

PYPROJECT = Path(__file__).resolve().parents[3] / "pyproject.toml"


@pytest.fixture(scope="module")
def pyproject_data() -> dict:
    assert PYPROJECT.exists(), f"pyproject.toml not found at {PYPROJECT}"
    with PYPROJECT.open("rb") as fh:
        return tomllib.load(fh)


@pytest.fixture(scope="module")
def all_declared_deps(pyproject_data: dict) -> list[str]:
    """Combine [project].dependencies + [dependency-groups].dev into one list.

    T01 notes (F4) document that fastapi-users / bcrypt / fakeredis currently
    live in the dev group; this fixture accepts either placement.
    """
    runtime = pyproject_data.get("project", {}).get("dependencies", [])
    dev = pyproject_data.get("dependency-groups", {}).get("dev", [])
    return list(runtime) + list(dev)


def _find_dep(deps: list[str], package_prefix: str) -> str | None:
    """Return the first dep string whose package name matches `package_prefix`.

    Matches the package name up to any `[extras]` or version specifier.
    """
    pattern = re.compile(rf"^{re.escape(package_prefix)}(\[[^\]]+\])?\s*([<>=!~].*)?$")
    for dep in deps:
        if pattern.match(dep):
            return dep
    return None


@pytest.mark.parametrize(
    ("package", "expected_min"),
    [
        ("fastapi-users", "13"),
        # bcrypt dropped per ADR-0019 — Argon2id via pwdlib (fastapi-users 15.x
        # default) is the hasher; bcrypt is no longer a direct dep.
        ("fastapi-limiter", "0.1.6"),
        ("typer", "0.12"),
    ],
)
def test_runtime_or_dev_dep_present_with_pin(
    all_declared_deps: list[str], package: str, expected_min: str
) -> None:
    dep = _find_dep(all_declared_deps, package)
    assert dep is not None, (
        f"{package} missing from pyproject.toml "
        f"([project].dependencies + [dependency-groups].dev)"
    )
    assert f">={expected_min}" in dep, (
        f"{package} pin mismatch: expected '>={expected_min}', got '{dep}'"
    )


def test_fakeredis_in_dev_group(pyproject_data: dict) -> None:
    """fakeredis is a test-only dep — must live in [dependency-groups].dev."""
    dev_deps = pyproject_data.get("dependency-groups", {}).get("dev", [])
    dep = _find_dep(list(dev_deps), "fakeredis")
    assert dep is not None, "fakeredis missing from [dependency-groups].dev"
    assert ">=2.23" in dep, f"fakeredis pin mismatch: expected '>=2.23', got '{dep}'"


def test_redis_runtime_dep_present(pyproject_data: dict) -> None:
    """REQ-11 rate-limit needs a real redis client at runtime."""
    runtime = pyproject_data.get("project", {}).get("dependencies", [])
    dep = _find_dep(list(runtime), "redis")
    assert dep is not None, "redis missing from [project].dependencies"
    assert ">=5.0" in dep, f"redis pin mismatch: expected '>=5.0', got '{dep}'"

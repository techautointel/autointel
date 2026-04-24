"""REQ-15 Phase-2 seam guard test (T04).

Phase 1 must NEVER write rows with ``source != 'manual'`` into
``service_schedule``. This file scans the parts production code via
``ast`` for executable string literals matching the forbidden values
``'gemini'`` and ``'manual_override'``. Allow-listed contexts:

- Module / class / function docstrings (the leading ``ast.Constant``
  string of an ``ast.Module`` / ``ast.ClassDef`` / ``ast.FunctionDef``).
- ``typing.Literal[...]`` subscript annotations (the forbidden values
  appear as type-system whitelists, not row writes).
- The ``SERVICE_SCHEDULE_SOURCES`` tuple constant whose only purpose
  is to publish the whitelist for downstream Phase 2 + 5 specs.

Any other appearance of the forbidden literals — e.g. as a value
inside a row-dict at INSERT time — fails the test.

Phase 2 exemption: ``gemini_lookup.py`` and ``cli.py`` are the
explicitly-planned Phase 2 production modules that DO write
``source='gemini'`` rows per the
``ai-1-parts-demand-gemini-lookup`` spec. They are excluded from
this scan; the rest of the parts module surface is still guarded.
"""

from __future__ import annotations

import ast
from pathlib import Path

FORBIDDEN_LITERALS = frozenset({"gemini", "manual_override"})

# Phase 2 production files that legitimately write ``source='gemini'``.
# Excluded from this Phase-1 seam scan per the
# ``ai-1-parts-demand-gemini-lookup`` spec.
_PHASE2_FILES = frozenset({"gemini_lookup.py", "cli.py"})


def _parts_production_files() -> list[Path]:
    parts_dir = Path(__file__).resolve().parents[2] / "app" / "modules" / "parts"
    assert parts_dir.is_dir(), f"parts module dir not found: {parts_dir}"
    return sorted(
        p
        for p in parts_dir.rglob("*.py")
        if "__pycache__" not in str(p) and p.name not in _PHASE2_FILES
    )


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    """Return ``id(node)`` for every ``ast.Constant`` that is a docstring."""
    out: set[int] = set()
    for parent in ast.walk(tree):
        if isinstance(
            parent,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            body = getattr(parent, "body", [])
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                out.add(id(body[0].value))
    return out


def _literal_subscript_node_ids(tree: ast.AST) -> set[int]:
    """Return ``id(node)`` for every Constant inside a ``Literal[...]`` slice."""
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and (
            (isinstance(node.value, ast.Name) and node.value.id == "Literal")
            or (isinstance(node.value, ast.Attribute) and node.value.attr == "Literal")
        ):
            for sub in ast.walk(node.slice):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    out.add(id(sub))
    return out


def _whitelist_constant_ids(tree: ast.AST) -> set[int]:
    """Return ``id(node)`` for every Constant inside a SERVICE_SCHEDULE_SOURCES assign."""
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if "SERVICE_SCHEDULE_SOURCES" not in targets:
                continue
            for sub in ast.walk(node.value):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    out.add(id(sub))
        elif isinstance(node, ast.AnnAssign):
            if (
                isinstance(node.target, ast.Name)
                and node.target.id == "SERVICE_SCHEDULE_SOURCES"
                and node.value is not None
            ):
                for sub in ast.walk(node.value):
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        out.add(id(sub))
    return out


def test_no_phase1_code_writes_non_manual_source() -> None:
    """Phase 1 code must not write rows with ``source != 'manual'``."""
    for path in _parts_production_files():
        text = path.read_text()
        tree = ast.parse(text)

        allowed_ids = (
            _docstring_node_ids(tree)
            | _literal_subscript_node_ids(tree)
            | _whitelist_constant_ids(tree)
        )

        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            if node.value not in FORBIDDEN_LITERALS:
                continue
            if id(node) in allowed_ids:
                continue
            raise AssertionError(
                f"Phase-1 code at {path}:{node.lineno} contains the forbidden "
                f"string literal {node.value!r} outside an allowed "
                "Literal[...] / docstring / whitelist context."
            )

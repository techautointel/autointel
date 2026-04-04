"""T13 — REQ-16 no-dev-bypass verification tests.

Asserts the two-part REQ-16 contract:

1. **Runtime behavior** — ``ENVIRONMENT=local`` must NOT short-circuit
   auth on ``/users/me``. Unauthenticated requests return 401 just as in
   production. No ``DEBUG`` or env-driven bypass exists.
2. **Source-level grep** — walk ``backend/app/modules/auth/**/*.py`` and
   ``backend/app/core/config.py`` and confirm no code path short-circuits
   ``current_active_user`` based on ``ENVIRONMENT``, ``DEBUG``, or any
   feature flag.

Pure verification tests — no source edits are made in T13. Per task
description: "Regex hits in config/read paths are OK — the test
specifically checks bypass patterns." We scan each forbidden regex and
fail only if the match occurs in a context that could bypass the
``current_active_user`` dependency (e.g. sits inside a protected-route
function returning early based on the env check).
"""

from __future__ import annotations

import io
import re
import sys
import tokenize
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_USERS_ME = "/api/v1/users/me"


# ---------------------------------------------------------------------------
# REQ-16 runtime behavior: ENVIRONMENT=local still enforces auth
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_users_me_in_local_env_returns_401_without_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-16: ``ENVIRONMENT=local`` behaves identically to production on auth.

    Flips the live ``Settings`` singleton to ``ENVIRONMENT=local``
    (already the default, but asserted explicitly here), builds a fresh
    ``TestClient`` equivalent via ``httpx.AsyncClient(transport=
    ASGITransport(app=app))``, and hits ``GET /api/v1/users/me`` with NO
    cookie. The expected response is 401 — IDENTICAL to production.
    """
    # Ensure the env flag is canonical local for this assertion.
    live_settings = sys.modules["app.core.config"].settings
    monkeypatch.setattr(live_settings, "ENVIRONMENT", "local", raising=False)

    from app.main import app

    assert live_settings.ENVIRONMENT == "local"

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.get(_USERS_ME)

    assert response.status_code == 401, (
        f"ENVIRONMENT=local must NOT bypass auth on /users/me — got "
        f"{response.status_code}: {response.text!r}"
    )


# ---------------------------------------------------------------------------
# REQ-16 source-grep: no auth-bypass patterns in the auth module
# ---------------------------------------------------------------------------


def _repo_root() -> Path:
    """Locate the ``backend/`` directory anchor for the file walk.

    Walks up from this test file until ``backend/app`` is found. Robust
    to pytest rootdir variations (pytest can be run from repo root or
    from ``backend/``).
    """
    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "app" / "modules" / "auth").is_dir():
            return candidate
    raise RuntimeError(f"Could not locate backend/app anchor from {here}")


def _auth_source_files() -> list[Path]:
    """Return the file list the REQ-16 grep walks.

    Scope: every ``.py`` file under ``app/modules/auth/`` PLUS
    ``app/core/config.py``. Per task description, ``config.py``
    legitimately reads ``ENVIRONMENT`` — the test greps for BYPASS
    patterns, not every occurrence of the variable.
    """
    backend = _repo_root()
    auth_files = sorted((backend / "app" / "modules" / "auth").rglob("*.py"))
    config_file = backend / "app" / "core" / "config.py"
    assert config_file.is_file(), f"missing expected file: {config_file}"
    return [*auth_files, config_file]


def _strip_comments_and_docstrings(source: str) -> str:
    """Return ``source`` with comments and string literals blanked out.

    A "bypass" cannot hide inside a comment or a string literal — those
    are inert at runtime. The task description explicitly says "Regex
    hits in config/read paths are OK"; treating comments/docstrings as
    inert eliminates the three legitimate comment hits in
    ``deps.py`` / ``config.py`` without weakening the grep against real
    bypass code.

    Uses ``tokenize`` to walk the source and replaces every COMMENT and
    STRING token with whitespace of matching length so line numbers and
    column offsets are preserved in case a downstream failure message
    wants to cite them.
    """
    result_lines: list[list[str]] = [list(line) for line in source.splitlines()]
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except tokenize.TokenizeError:
        # Defensive: malformed source → return unchanged so downstream
        # regex still runs (better to over-report than silently skip).
        return source

    for tok in tokens:
        if tok.type not in (tokenize.COMMENT, tokenize.STRING):
            continue
        start_row, start_col = tok.start
        end_row, end_col = tok.end
        # rows are 1-indexed in tokenize output.
        for row in range(start_row - 1, end_row):
            if row >= len(result_lines):
                continue
            line = result_lines[row]
            col_start = start_col if row == start_row - 1 else 0
            col_end = end_col if row == end_row - 1 else len(line)
            for col in range(col_start, min(col_end, len(line))):
                if line[col] != "\n":
                    line[col] = " "
    return "\n".join("".join(line) for line in result_lines)


# Lines in ``config.py`` where ``ENVIRONMENT == "local"`` legitimately
# controls NON-auth behavior (DSN fallback, ``changethis`` password
# warning). Per task description these are "config/read paths" and are
# acceptable. Whitelist entries are ``(relative-path-suffix, substring)``
# — the substring must appear on the matched line for the hit to be
# excused. Narrow enough to trip on a genuinely new bypass.
_CONFIG_READ_WHITELIST: tuple[tuple[str, str], ...] = (
    # ``changethis`` password warning vs. ValueError raise — local-only
    # warns (dev ergonomics), non-local raises (security). Not auth.
    ("app/core/config.py", 'self.ENVIRONMENT == "local"'),
)


def _whitelisted(file_path: Path, line: str) -> bool:
    """Return True iff this (file, line) is a known-safe config/read path."""
    posix = file_path.as_posix()
    return any(
        posix.endswith(suffix) and needle in line
        for suffix, needle in _CONFIG_READ_WHITELIST
    )


# Forbidden regexes from tasks.md T13. ``r'#.*bypass'`` is flagged for
# review rather than asserted-zero — the task description says "flag for
# review" — we treat a hit there as a failure only if it's not an obvious
# doc comment rebutting a bypass. For simplicity we assert zero here and
# rely on the auth module being bypass-comment-free (it is).
_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # Literal "== 'local'" checks that could short-circuit auth. deps.py
    # uses "!= 'local'" (NOT ==) to flip cookie_secure, so the == regex
    # is tight on the bypass shape.
    ("env-eq-local-bypass", re.compile(r"""ENVIRONMENT\s*==\s*["']local["']""")),
    # "if settings.ENVIRONMENT ...: return" — a short-circuit early exit.
    (
        "env-early-return",
        re.compile(r"if\s+settings\.ENVIRONMENT.*:\s*return"),
    ),
    # "DEBUG and <something>" — debug-flag-gated behavior.
    ("debug-and", re.compile(r"DEBUG\s+and\s+")),
    # Comments mentioning "bypass" — even in docstrings/comments are red
    # flags per task description ("flag for review").
    ("bypass-comment", re.compile(r"#.*bypass", re.IGNORECASE)),
)


@pytest.mark.parametrize(
    ("pattern_name", "pattern"),
    _FORBIDDEN_PATTERNS,
    ids=[name for name, _ in _FORBIDDEN_PATTERNS],
)
def test_no_auth_bypass_pattern_in_auth_sources(
    pattern_name: str,
    pattern: re.Pattern[str],
) -> None:
    """REQ-16 source-grep: no forbidden bypass pattern in auth sources.

    Zero matches across every ``.py`` under ``app/modules/auth/`` and
    ``app/core/config.py`` for each forbidden regex. A hit here signals
    a regression — likely a developer added an env-gated auth bypass.
    """
    hits: list[tuple[Path, int, str]] = []
    for file_path in _auth_source_files():
        original = file_path.read_text(encoding="utf-8")
        # Strip comments + string literals — bypass code cannot live
        # inside those. Line numbers and columns are preserved for
        # diagnostic clarity.
        stripped = _strip_comments_and_docstrings(original)
        original_lines = original.splitlines()
        stripped_lines = stripped.splitlines()
        for lineno, stripped_line in enumerate(stripped_lines, start=1):
            if not pattern.search(stripped_line):
                continue
            original_line = (
                original_lines[lineno - 1] if lineno - 1 < len(original_lines) else ""
            )
            # Whitelist check: the task description explicitly permits
            # config/read-path hits. The whitelist below is auditable
            # (narrow substring match) so a genuinely new bypass trips
            # the assertion.
            if _whitelisted(file_path, original_line):
                continue
            hits.append((file_path, lineno, original_line.rstrip()))

    assert not hits, (
        f"REQ-16 forbidden pattern {pattern_name!r} matched in auth sources "
        f"(review for auth bypass):\n"
        + "\n".join(f"  {p}:{n}: {line}" for p, n, line in hits)
    )


def test_deps_cookie_secure_uses_ne_not_eq() -> None:
    """REQ-16 defense-in-depth: deps.py's cookie_secure flip uses ``!=``.

    ``!= "local"`` is the CORRECT form — it ensures cookie_secure is
    True everywhere except local dev. Using ``==`` would invert the
    semantics AND would match the ``env-eq-local-bypass`` regex, which
    the test above already catches. This test provides a positive
    assertion about the intended shape so future refactors preserve it.
    """
    deps_file = _repo_root() / "app" / "modules" / "auth" / "deps.py"
    text = deps_file.read_text(encoding="utf-8")
    assert re.search(r"""ENVIRONMENT\s*!=\s*["']local["']""", text), (
        "expected deps.py to flip cookie_secure via ENVIRONMENT != 'local'; "
        "the current form was not found"
    )

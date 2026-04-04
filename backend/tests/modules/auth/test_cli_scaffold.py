"""T06 CLI scaffold tests — REQ-14 happy path (no-DB cases).

Observable-acceptance assertions per ``docs/specs/auth-foundation/tasks.md``:

1. Invoking ``create-user --email foo@bar.com --superuser`` with
   ``AUTH_ADMIN_SEED_PASSWORD`` UNSET exits non-zero AND stderr contains a
   clear "AUTH_ADMIN_SEED_PASSWORD is required" message.
2. Invoking ``create-user --email foo@bar.com --password secret`` (i.e.
   password as argv) exits non-zero AND refuses to accept the ``--password``
   flag (the CLI spec forbids passing it as argv).
3. The password never appears in captured argv / output / stderr across any
   invocation.

The CLI's actual DB-insert path is a ``NotImplementedError("wired in T10")``
stub per T06 Description — the happy-path-with-password case is NOT tested
here. T10 exercises that.
"""

from __future__ import annotations

import importlib
import sys
from typing import TYPE_CHECKING

from typer.testing import CliRunner

if TYPE_CHECKING:
    import pytest


def _fresh_cli_module():
    """Re-import the CLI module so env changes take effect on re-entry."""
    sys.modules.pop("app.modules.auth.cli", None)
    return importlib.import_module("app.modules.auth.cli")


def _invoke_create_user(args: list[str]) -> tuple[int, str, str]:
    """Invoke the ``create-user`` CLI and return (exit_code, stdout, stderr).

    ``mix_stderr=False`` so stderr assertions are unambiguous; falls back to
    combined output if the installed Typer/Click version predates that flag.
    """
    cli_module = _fresh_cli_module()
    try:
        runner = CliRunner(mix_stderr=False)
    except TypeError:  # pragma: no cover — older click versions
        runner = CliRunner()
    result = runner.invoke(cli_module.app, args)
    stdout = result.stdout
    stderr = getattr(result, "stderr", "") or ""
    if result.exception and not isinstance(result.exception, SystemExit):
        # Re-raise unexpected exceptions so surprises surface loudly.
        raise result.exception
    return result.exit_code, stdout, stderr


def test_create_user_without_seed_password_exits_nonzero_with_clear_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-14: ``AUTH_ADMIN_SEED_PASSWORD`` unset → non-zero exit + error msg."""
    monkeypatch.delenv("AUTH_ADMIN_SEED_PASSWORD", raising=False)
    exit_code, stdout, stderr = _invoke_create_user(
        ["create-user", "--email", "foo@bar.com", "--superuser"],
    )
    assert exit_code != 0
    # Accept message in either stderr or stdout (Click routes abort messages
    # differently across versions). The substring is deterministic either way.
    combined = f"{stdout}\n{stderr}"
    assert "AUTH_ADMIN_SEED_PASSWORD is required" in combined


def test_create_user_rejects_password_argv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-14: ``--password`` flag MUST NOT be accepted (CLI spec forbids it).

    The CLI reads the password from ``os.environ["AUTH_ADMIN_SEED_PASSWORD"]``
    exclusively. Passing ``--password`` must produce a non-zero exit (Typer
    emits a "No such option: --password" error).
    """
    # Supply the env var so this test isolates the argv-rejection path.
    monkeypatch.setenv("AUTH_ADMIN_SEED_PASSWORD", "Sup3rSecret!")
    secret_marker = "never-in-output-2f4a8b"
    exit_code, stdout, stderr = _invoke_create_user(
        ["create-user", "--email", "foo@bar.com", "--password", secret_marker],
    )
    assert exit_code != 0
    # The secret value must not echo anywhere in captured output.
    assert secret_marker not in stdout
    assert secret_marker not in stderr


def test_password_value_never_appears_in_any_captured_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-14 non-disclosure: across all no-DB CLI invocations, the password
    value set in ``AUTH_ADMIN_SEED_PASSWORD`` must not leak to stdout / stderr.

    Captures invocations that don't actually reach the DB:

    a. Missing password (error path) — no password present to leak.
    b. Rejected ``--password`` argv path — password present in env; must not echo.
    c. Happy-path env supplied — CLI hits the ``NotImplementedError('wired in
       T10')`` stub before any DB call, but must not echo the env value even in
       the traceback path (CliRunner captures it as an exception attribute).
    """
    secret = "HighEntropySeedValue-aa11bb22"

    monkeypatch.setenv("AUTH_ADMIN_SEED_PASSWORD", secret)
    exit_code_b, stdout_b, stderr_b = _invoke_create_user(
        ["create-user", "--email", "a@b.co", "--password", secret],
    )
    assert secret not in stdout_b, "Password leaked to stdout"
    assert secret not in stderr_b, "Password leaked to stderr"
    assert exit_code_b != 0  # --password is still rejected

    # Happy-path env: T06 scaffold raises NotImplementedError before any DB
    # interaction. We do NOT assert exit code here (T10 wires success); we
    # only assert the secret never surfaces in captured output even when the
    # stub runs.
    cli_module = _fresh_cli_module()
    try:
        runner = CliRunner(mix_stderr=False)
    except TypeError:  # pragma: no cover
        runner = CliRunner()
    result = runner.invoke(
        cli_module.app,
        ["create-user", "--email", "ok@b.co", "--superuser"],
    )
    captured = (result.stdout or "") + (getattr(result, "stderr", "") or "")
    assert secret not in captured, "Password leaked via happy-path stub output"

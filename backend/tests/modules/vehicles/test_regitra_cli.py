"""T04 — Tests for the ``regitra-pull`` CLI subcommand (REQ-9).

The subcommand wraps :func:`app.modules.vehicles.auto_ingest.auto_ingest_if_new`
so the same service path is reachable from both the daily Celery beat
task (T05) and an operator at a shell. The four cases below pin REQ-9's
acceptance bullets:

1. ``regitra-pull`` (no flag) → service called with ``force=False``; exit 0
   on a mocked ``outcome="skipped"`` (REQ-2 no-op path).
2. ``regitra-pull --force`` → service called with ``force=True``; exit 0
   on a mocked ``outcome="succeeded"``.
3. Service raises mid-run → CLI exits non-zero (REQ-9 acceptance bullet 3).
4. The CLI uses the same ``_SESSION_FACTORY`` test seam as the existing
   ``ingest`` command — the seam is exercised by patching it to a spy.

The tests do NOT actually run the orchestrator — they mock
``auto_ingest_if_new`` at the CLI module's namespace so the CLI wiring is
the only thing under test. End-to-end coverage of the orchestrator lives
in ``test_auto_ingest.py`` (T03) and the final-gate integration test (T06).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
from typer.testing import CliRunner

# Ensure Base.metadata is populated before tests reach the testcontainer.
from app.modules.auth.models import SessionToken, User  # noqa: F401
from app.modules.vehicles.models import VehicleSnapshot  # noqa: F401

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def _make_result(outcome: str):
    """Construct a real :class:`AutoIngestResult` so the CLI body's
    isinstance / attribute access works regardless of how the service is
    mocked. Using the real dataclass beats a ``Mock`` because the CLI may
    legitimately inspect ``result.outcome`` to decide its exit code.
    """
    from app.modules.vehicles.auto_ingest import AutoIngestResult

    return AutoIngestResult(outcome=outcome, import_log_id=None, error_summary=None)


@pytest.mark.asyncio
async def test_cli_regitra_pull_default_dispatches_with_force_false(
    async_db_session: AsyncSession,
) -> None:
    """``regitra-pull`` (no flag) calls ``auto_ingest_if_new(force=False)``
    and returns exit code 0 on a skipped outcome.

    REQ-9 acceptance: ``--force`` is a boolean flag whose default is False
    AND exit code is 0 on a no-op skip.
    """
    from app.modules.vehicles import cli as cli_module

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    service_mock = AsyncMock(return_value=_make_result("skipped"))

    runner = CliRunner()
    with patch.object(cli_module, "auto_ingest_if_new", service_mock):
        result = runner.invoke(cli_module.app, ["regitra-pull"])

    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    assert result.exit_code == 0, (
        f"regitra-pull (no --force) on outcome='skipped' must exit 0; got "
        f"exit_code={result.exit_code}, output={result.output!r}"
    )
    service_mock.assert_called_once()
    _args, kwargs = service_mock.call_args
    assert kwargs.get("force") is False, (
        f"regitra-pull without --force must propagate force=False; got kwargs={kwargs!r}"
    )


@pytest.mark.asyncio
async def test_cli_regitra_pull_force_dispatches_with_force_true(
    async_db_session: AsyncSession,
) -> None:
    """``regitra-pull --force`` calls ``auto_ingest_if_new(force=True)``
    and returns exit code 0 on a successful outcome.

    REQ-9 acceptance: ``--force`` flag flips the kwarg AND exit code is 0
    on a successful ingest.
    """
    from app.modules.vehicles import cli as cli_module

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    service_mock = AsyncMock(return_value=_make_result("succeeded"))

    runner = CliRunner()
    with patch.object(cli_module, "auto_ingest_if_new", service_mock):
        result = runner.invoke(cli_module.app, ["regitra-pull", "--force"])

    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    assert result.exit_code == 0, (
        f"regitra-pull --force on outcome='succeeded' must exit 0; got "
        f"exit_code={result.exit_code}, output={result.output!r}"
    )
    service_mock.assert_called_once()
    _args, kwargs = service_mock.call_args
    assert kwargs.get("force") is True, (
        f"regitra-pull --force must propagate force=True; got kwargs={kwargs!r}"
    )


@pytest.mark.asyncio
async def test_cli_regitra_pull_exception_exits_nonzero(
    async_db_session: AsyncSession,
) -> None:
    """When ``auto_ingest_if_new`` raises mid-run, the CLI exits non-zero.

    REQ-9 acceptance bullet 3: "non-zero on REQ-7 failure". This pins the
    operator-visible exit-code contract for the Celery beat task's CLI
    counterpart — a failed run must surface to the shell rather than be
    swallowed.
    """
    from app.modules.vehicles import cli as cli_module

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    service_mock = AsyncMock(side_effect=RuntimeError("simulated failure"))

    runner = CliRunner()
    with patch.object(cli_module, "auto_ingest_if_new", service_mock):
        result = runner.invoke(cli_module.app, ["regitra-pull"])

    assert result.exit_code != 0, (
        f"regitra-pull must exit non-zero when the service raises; got "
        f"exit_code={result.exit_code}, output={result.output!r}"
    )


@pytest.mark.asyncio
async def test_cli_regitra_pull_uses_session_factory_seam(
    async_db_session: AsyncSession,
) -> None:
    """The ``regitra-pull`` body opens a session via ``cli._SESSION_FACTORY``
    — the same test seam the existing ``ingest`` command uses (mirrors
    ``tests/modules/vehicles/test_cli.py``).

    Verifies the factory was actually invoked (proxies the contract that
    the CLI does not bypass the seam and pull ``async_session`` directly,
    which would defeat the testcontainer-backed test path).
    """
    from app.modules.vehicles import cli as cli_module

    factory_invocations = 0

    @asynccontextmanager
    async def _spy_factory():
        nonlocal factory_invocations
        factory_invocations += 1
        yield async_db_session

    cli_module._SESSION_FACTORY = _spy_factory

    service_mock = AsyncMock(return_value=_make_result("skipped"))

    runner = CliRunner()
    with patch.object(cli_module, "auto_ingest_if_new", service_mock):
        result = runner.invoke(cli_module.app, ["regitra-pull"])

    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    assert result.exit_code == 0
    assert factory_invocations == 1, (
        f"regitra-pull must open exactly one session via cli._SESSION_FACTORY; "
        f"got {factory_invocations} invocations"
    )


def test_cli_regitra_pull_present_in_help() -> None:
    """``regitra-pull`` is listed in the top-level ``--help`` next to
    ``ingest`` (REQ-9 acceptance: the subcommand is registered on the
    existing typer app)."""
    from app.modules.vehicles import cli as cli_module

    runner = CliRunner()
    result = runner.invoke(cli_module.app, ["--help"])
    assert result.exit_code == 0, (
        f"root --help should exit 0; got {result.exit_code}, output={result.output!r}"
    )
    assert "regitra-pull" in result.output, (
        f"regitra-pull must appear in the CLI's root --help output; got:\n{result.output}"
    )
    assert "ingest" in result.output, (
        f"existing 'ingest' subcommand must remain in the CLI's root --help "
        f"alongside regitra-pull; got:\n{result.output}"
    )


def test_cli_regitra_pull_force_flag_present_in_subcommand_help() -> None:
    """``regitra-pull --help`` lists ``--force`` (REQ-9 acceptance: the
    flag must be discoverable to operators)."""
    from app.modules.vehicles import cli as cli_module

    runner = CliRunner()
    result = runner.invoke(cli_module.app, ["regitra-pull", "--help"])
    assert result.exit_code == 0, (
        f"regitra-pull --help should exit 0; got {result.exit_code}, "
        f"output={result.output!r}"
    )
    assert "--force" in result.output, (
        f"--force must appear in the regitra-pull --help output; got:\n{result.output}"
    )

"""T09 — Vehicles CLI ``--verify`` flag tests.

The boundary for T09 declares ``backend/tests/vehicles/test_cli.py``;
the modular-monolith layout (per ADR-0003) puts the test at
``backend/tests/modules/vehicles/test_cli.py`` — same path correction
T01..T08 made.

Coverage:

* ``test_cli_ingest_verify_flag_dispatches_with_verify_true`` — invoking
  the CLI with ``--verify`` results in ``stream_ingest`` being called
  with ``verify=True``. The verifier inside ``stream_ingest`` is the one
  that runs against the live table; this CLI-level test is the wiring
  smoke test that the flag propagates through.
* ``test_cli_ingest_default_dispatches_with_verify_false`` — without the
  flag, ``stream_ingest`` is called with ``verify=False`` (default).
* ``test_cli_ingest_verify_flag_present_in_help`` — ``--help`` lists
  ``--verify``; this is the user-discoverability acceptance bullet.

The ``--legacy`` flag and the basic CLI dispatch contracts are owned by
``test_stream_ingest_perf.py``; this file ONLY covers ``--verify``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
from typer.testing import CliRunner

# Ensure Base.metadata is populated before tests reach the testcontainer.
from app.modules.auth.models import SessionToken, User  # noqa: F401
from app.modules.vehicles.models import VehicleSnapshot  # noqa: F401

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_cli_ingest_verify_flag_dispatches_with_verify_true(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """CLI invoked with ``--verify`` calls ``stream_ingest(..., verify=True)``.

    Mocks ``stream_ingest`` so the test asserts ONLY the wiring (the
    actual verifier behavior is covered by
    ``test_stream_ingest_verify_*`` in ``test_stream_ingest_perf.py``).
    """
    from contextlib import asynccontextmanager

    from app.modules.vehicles import cli as cli_module

    csv_path, _ = tp_fixture_csv()

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    new_mock = AsyncMock(return_value=None)

    runner = CliRunner()
    with patch.object(cli_module, "stream_ingest", new_mock):
        result = runner.invoke(
            cli_module.app,
            [
                "ingest",
                "--csv",
                str(csv_path),
                "--snapshot-date",
                "2026-04-01",
                "--verify",
            ],
        )

    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    assert result.exit_code == 0, (
        f"CLI with --verify should exit 0; got exit_code={result.exit_code}, "
        f"output={result.output!r}"
    )
    new_mock.assert_called_once()
    # The kwargs passed to ``stream_ingest`` must include ``verify=True``.
    _args, kwargs = new_mock.call_args
    assert kwargs.get("verify") is True, (
        f"CLI --verify must propagate as verify=True kwarg to stream_ingest; "
        f"got kwargs={kwargs!r}"
    )


@pytest.mark.asyncio
async def test_cli_ingest_default_dispatches_with_verify_false(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """CLI invoked WITHOUT ``--verify`` calls
    ``stream_ingest(..., verify=False)`` (the default).

    Confirms ``--verify`` is opt-in (REQ-VERIFY-OPT acceptance: "Without
    ``--verify`` (default), the helper is not called and ingest wall-time
    is not affected").
    """
    from contextlib import asynccontextmanager

    from app.modules.vehicles import cli as cli_module

    csv_path, _ = tp_fixture_csv()

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    new_mock = AsyncMock(return_value=None)

    runner = CliRunner()
    with patch.object(cli_module, "stream_ingest", new_mock):
        result = runner.invoke(
            cli_module.app,
            [
                "ingest",
                "--csv",
                str(csv_path),
                "--snapshot-date",
                "2026-04-01",
            ],
        )

    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    assert result.exit_code == 0
    new_mock.assert_called_once()
    _args, kwargs = new_mock.call_args
    assert kwargs.get("verify") is False, (
        f"CLI without --verify must call stream_ingest with verify=False; "
        f"got kwargs={kwargs!r}"
    )


def test_cli_ingest_verify_flag_present_in_help() -> None:
    """``--help`` output for ``ingest`` lists ``--verify`` as an option.

    Acceptance bullet: the flag must be discoverable to operators.
    """
    from app.modules.vehicles import cli as cli_module

    runner = CliRunner()
    result = runner.invoke(cli_module.app, ["ingest", "--help"])
    assert result.exit_code == 0, (
        f"--help should exit 0; got {result.exit_code}, output={result.output!r}"
    )
    assert "--verify" in result.output, (
        f"--verify must appear in CLI help output; got:\n{result.output}"
    )

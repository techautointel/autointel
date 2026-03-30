"""T03 — `stream_ingest` skeleton + CLI wiring tests.

Per ``data-ingestion-tp-perf`` tasks.md T03, this file exists to lock in
three contracts:

1. ``stream_ingest`` is importable, has the same signature as
   ``stream_ingest_legacy`` plus a new ``verify`` kwarg, and raises
   ``NotImplementedError`` (T04..T07 will fill in the body).
2. The CLI's default dispatch (no ``--legacy``) routes through
   ``stream_ingest`` — the ``NotImplementedError`` surfaces as a
   non-zero CLI exit.
3. The CLI's ``--legacy`` flag dispatches to ``stream_ingest_legacy``
   instead, realizing REQ-ROLLBACK as a runtime flag (faster than the
   import-rename rollback recipe in spec § REQ-ROLLBACK; both still
   work).

T04..T08 progressively fill in the real ``stream_ingest`` body. After
T08 these skeleton tests will be REPLACED (or removed) since the body
will no longer raise.

Boundary: only ``test_stream_ingest_perf.py`` per the T03 task — no
edits to other test files.

Test-path correction: the planner declared the boundary as
``backend/tests/vehicles/test_stream_ingest_perf.py``; the modular-
monolith layout (per ADR-0003) puts the test at
``backend/tests/modules/vehicles/test_stream_ingest_perf.py`` —
same correction T01 + T02 made.
"""

from __future__ import annotations

from datetime import date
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


# ---------------------------------------------------------------------------
# 1. ``stream_ingest`` skeleton raises NotImplementedError (REQ-COPY scaffold).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_ingest_skeleton_raises(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """T03 acceptance — calling ``stream_ingest`` raises NotImplementedError.

    The new function is a stub for T04..T07 to fill in. Its body MUST
    raise ``NotImplementedError`` carrying a debugger-friendly message
    that mentions the next-step task IDs and the legacy escape hatch.
    """
    from app.modules.vehicles.services import stream_ingest

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 4, 1)

    with pytest.raises(NotImplementedError) as exc_info:
        await stream_ingest(
            async_db_session,
            csv_path=csv_path,
            snapshot_date=snapshot_date,
        )

    # Message hints at T04+ pending impl OR the legacy escape hatch so a
    # human reading the traceback can self-serve.
    msg = str(exc_info.value)
    assert "T04" in msg or "stream_ingest_legacy" in msg, (
        f"NotImplementedError message should reference T04+ or the legacy "
        f"escape hatch; got: {msg!r}"
    )


@pytest.mark.asyncio
async def test_stream_ingest_skeleton_accepts_verify_kwarg(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """T03 / REQ-VERIFY-OPT — the new signature accepts ``verify=`` kwarg.

    The stub still raises ``NotImplementedError``, but it must not raise
    ``TypeError`` for the ``verify`` kwarg — the signature shape is
    locked at T03 even though the behaviour lands in T08.
    """
    from app.modules.vehicles.services import stream_ingest

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 4, 1)

    # Calling with verify=True must hit the stub's NotImplementedError
    # (NOT a TypeError on the kwarg).
    with pytest.raises(NotImplementedError):
        await stream_ingest(
            async_db_session,
            csv_path=csv_path,
            snapshot_date=snapshot_date,
            verify=True,
        )


# ---------------------------------------------------------------------------
# 2. CLI default dispatch routes through ``stream_ingest`` (skeleton).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cli_default_dispatches_to_stream_ingest(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """CLI invoked WITHOUT ``--legacy`` calls ``stream_ingest`` (the new stub).

    Asserts: (a) the CLI exits non-zero because the stub raises
    NotImplementedError; (b) ``stream_ingest_legacy`` is NOT invoked.
    """
    from contextlib import asynccontextmanager

    from app.modules.vehicles import cli as cli_module

    csv_path, _ = tp_fixture_csv()

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    # Mock both functions so we can assert which one was called.
    new_mock = AsyncMock(side_effect=NotImplementedError("stub"))
    legacy_mock = AsyncMock()

    runner = CliRunner()
    with (
        patch.object(cli_module, "stream_ingest", new_mock),
        patch.object(cli_module, "stream_ingest_legacy", legacy_mock),
    ):
        result = runner.invoke(
            cli_module.app,
            ["ingest", "--csv", str(csv_path), "--snapshot-date", "2026-04-01"],
        )

    # The CLI surfaces NotImplementedError as a non-zero exit (Typer
    # propagates the exception to ``result.exception``).
    assert result.exit_code != 0, (
        f"CLI default dispatch should exit non-zero when stub raises; "
        f"got exit_code={result.exit_code}, output={result.output!r}"
    )
    new_mock.assert_called_once()
    legacy_mock.assert_not_called()


# ---------------------------------------------------------------------------
# 3. CLI ``--legacy`` flag dispatches to ``stream_ingest_legacy``.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cli_legacy_flag_dispatches_to_stream_ingest_legacy(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-ROLLBACK as a runtime flag — ``--legacy`` reaches the legacy loader.

    Asserts: (a) the CLI exits 0 (legacy loader works end-to-end);
    (b) ``stream_ingest_legacy`` was called; (c) the new ``stream_ingest``
    stub was NOT called.
    """
    from contextlib import asynccontextmanager

    from app.modules.vehicles import cli as cli_module

    csv_path, _ = tp_fixture_csv()

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    new_mock = AsyncMock(side_effect=NotImplementedError("should not be called"))
    legacy_mock = AsyncMock(return_value=None)

    runner = CliRunner()
    with (
        patch.object(cli_module, "stream_ingest", new_mock),
        patch.object(cli_module, "stream_ingest_legacy", legacy_mock),
    ):
        result = runner.invoke(
            cli_module.app,
            [
                "ingest",
                "--csv",
                str(csv_path),
                "--snapshot-date",
                "2026-04-01",
                "--legacy",
            ],
        )

    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    assert result.exit_code == 0, (
        f"CLI with --legacy should exit 0; got exit_code={result.exit_code}, "
        f"output={result.output!r}"
    )
    legacy_mock.assert_called_once()
    new_mock.assert_not_called()


# ---------------------------------------------------------------------------
# 4. ``__all__`` exposes both names.
# ---------------------------------------------------------------------------


def test_services_all_exposes_stream_ingest_and_legacy() -> None:
    """``__all__`` lists both ``stream_ingest`` and ``stream_ingest_legacy``.

    REQ-LEGACY: legacy loader stays importable. T03 introduces the new
    name alongside it; both must be in ``__all__`` for the public surface.
    """
    from app.modules.vehicles import services as services_module

    assert "stream_ingest" in services_module.__all__
    assert "stream_ingest_legacy" in services_module.__all__

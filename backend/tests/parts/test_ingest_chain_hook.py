"""REQ-6: ingest finalize → refresh task hook (T09).

Asserts that ``_ingest_async`` dispatches
``refresh_parts_demand_estimate.delay(snapshot_date_iso)`` after the
ingest loader returns successfully. The dispatch is wrapped in a
``try/except Exception`` so a Redis broker outage cannot fail an
otherwise-successful ingest — this test also confirms that an
exception raised by ``.delay()`` is swallowed, leaving the ingest
result intact.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_SNAPSHOT = date(2026, 4, 1)


@pytest.mark.asyncio
async def test_ingest_finalize_dispatches_refresh_task(
    async_db_session: AsyncSession,
) -> None:
    """REQ-6: ingest success triggers ``refresh_parts_demand_estimate.delay``."""
    from contextlib import asynccontextmanager

    from app.modules.parts import tasks as parts_tasks
    from app.modules.vehicles import cli as cli_module

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    # Mock the ingest loader so it succeeds without doing real work.
    stream_mock = AsyncMock(return_value=None)
    delay_mock = MagicMock()

    with (
        patch.object(cli_module, "stream_ingest", stream_mock),
        patch.object(
            parts_tasks.refresh_parts_demand_estimate,
            "delay",
            delay_mock,
        ),
    ):
        await cli_module._ingest_async(
            csv_path=None, snapshot_date=_SNAPSHOT, legacy=False, verify=False
        )

    stream_mock.assert_called_once()
    delay_mock.assert_called_once_with(_SNAPSHOT.isoformat())


@pytest.mark.asyncio
async def test_ingest_does_not_fail_when_broker_dispatch_raises(
    async_db_session: AsyncSession,
) -> None:
    """Broker outage during dispatch must NOT fail the ingest (REQ-6 risk mitigation)."""
    from contextlib import asynccontextmanager

    from app.modules.parts import tasks as parts_tasks
    from app.modules.vehicles import cli as cli_module

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    stream_mock = AsyncMock(return_value=None)
    delay_mock = MagicMock(side_effect=ConnectionError("broker down"))

    with (
        patch.object(cli_module, "stream_ingest", stream_mock),
        patch.object(
            parts_tasks.refresh_parts_demand_estimate,
            "delay",
            delay_mock,
        ),
    ):
        # Must not raise — the try/except inside _ingest_async swallows.
        await cli_module._ingest_async(
            csv_path=None, snapshot_date=_SNAPSHOT, legacy=False, verify=False
        )

    stream_mock.assert_called_once()
    delay_mock.assert_called_once_with(_SNAPSHOT.isoformat())

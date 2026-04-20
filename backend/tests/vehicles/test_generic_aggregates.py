"""Unit tests for ``app.modules.vehicles.generic_aggregates`` helpers
(ai-chat-generic-tools T03 — ``count_vehicles`` only; T04/T05/T06 extend
this module with ``top_by_metric`` / ``time_series`` / ``distribution`` /
``import_rate_denominator``).

T03 covers ``count_vehicles`` end-to-end against the seeded
``sample-brand-model.csv`` fixture (15 rows, 10 distinct brands, mixed
statuses + regions). Realises ``ai-chat-generic-tools`` REQ-1 acceptance
on the SQL-helper layer; the per-tool surface is exercised separately by
``backend/tests/chat/test_generic_tools.py``.

Coverage:

* No predicates ⇒ returns the row count for the snapshot (15).
* A single predicate ⇒ returns the matching subset count.
* Multiple predicates AND-combined ⇒ returns the intersection count.
* Different snapshot ⇒ returns 0 (snapshot scoping pinned).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
import sqlalchemy as sa

# Module-scope imports register the lookup + snapshot tables on
# ``Base.metadata`` BEFORE the ``async_test_engine`` fixture runs
# ``create_all`` (mirrors the sibling stats tests' harness).
from app.modules.vehicles.models import (  # noqa: F401 — registers tables
    Apskritis,
    DaeStatusas,
    Degalai,
    DeguluRezimas,
    ElektrineTp,
    HibridinesTpKategorija,
    ImportLog,
    KategorijaKlase,
    PavaruDezesTipas,
    SpecKodas,
    UzbaigtumoPakopa,
    VairasDesineje,
    ValdGimDatInt,
    ValdTipas,
    VehicleSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-brand-model.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


async def _ingest_fixture(session: AsyncSession) -> None:
    """Ingest the 15-row sample-brand-model.csv at 2026-01-01 + commit."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await session.commit()


@pytest_asyncio.fixture
async def populated_session(async_db_session: AsyncSession) -> AsyncSession:
    """Yield an ``AsyncSession`` populated with the brand-model fixture."""
    await _ingest_fixture(async_db_session)
    return async_db_session


# ---------------------------------------------------------------------------
# count_vehicles
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_count_vehicles(populated_session: AsyncSession) -> None:
    """Top-level happy-path alias of
    :meth:`TestCountVehicles.test_count_vehicles` so the accept-check
    command in ``tasks.md`` can target this test directly via
    ``::test_count_vehicles``."""
    from app.modules.vehicles.generic_aggregates import count_vehicles

    result = await count_vehicles(
        populated_session,
        _SNAPSHOT_DATE,
        predicates=[],
    )
    assert result == 15  # fixture has 15 rows


@pytest.mark.asyncio
class TestCountVehicles:
    """``count_vehicles(session, snapshot_date, predicates) -> int``."""

    async def test_count_vehicles(self, populated_session: AsyncSession) -> None:
        """Happy path — empty predicates ⇒ returns total row count for snapshot."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[],
        )
        assert result == 15  # fixture has 15 rows

    async def test_count_vehicles_with_marke_predicate(
        self, populated_session: AsyncSession
    ) -> None:
        """A single ``marke`` predicate narrows the count correctly."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[VehicleSnapshot.marke == "BMW"],
        )
        # Fixture has 2 BMW rows: BMW X5 (KAU) + BMW 320 (VIL).
        assert result == 2

    async def test_count_vehicles_with_multiple_predicates_and_combined(
        self, populated_session: AsyncSession
    ) -> None:
        """Multiple predicates are AND-combined."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        # BMW + production year 2017 ⇒ exactly the BMW X5 row.
        result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[
                VehicleSnapshot.marke == "BMW",
                VehicleSnapshot.gamybos_metai == 2017,
            ],
        )
        assert result == 1

    async def test_count_vehicles_different_snapshot_returns_zero(
        self, populated_session: AsyncSession
    ) -> None:
        """A snapshot with no ingested rows returns 0 (no error)."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        result = await count_vehicles(
            populated_session,
            date(2025, 1, 1),
            predicates=[],
        )
        assert result == 0

    async def test_count_vehicles_with_no_match_predicate(
        self, populated_session: AsyncSession
    ) -> None:
        """Predicate that matches nothing returns 0, not None."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[VehicleSnapshot.marke == "FERRARI"],
        )
        assert result == 0

    async def test_count_vehicles_uses_sa_and_for_predicates(
        self, populated_session: AsyncSession
    ) -> None:
        """Predicates are wrapped in sa.and_(*predicates) — equivalent to chained AND.

        Pin via direct SQL comparison: helper result must equal the same
        ``SELECT COUNT(*)`` issued by the test against the same predicates.
        """
        from app.modules.vehicles.generic_aggregates import count_vehicles

        predicates = [
            VehicleSnapshot.snapshot_date == _SNAPSHOT_DATE,
            VehicleSnapshot.marke == "BMW",
        ]
        helper_result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[VehicleSnapshot.marke == "BMW"],
        )
        # Build the same query independently via sa.and_ — must match.
        direct_stmt = sa.select(sa.func.count()).where(sa.and_(*predicates))
        direct_result = (await populated_session.execute(direct_stmt)).scalar_one()
        assert helper_result == direct_result == 2

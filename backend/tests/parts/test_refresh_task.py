"""Tests for the Celery refresh task (T08, REQ-5).

Two checks:

1. **Registration** — ``girena.parts.refresh_demand`` is registered on
   the Celery app after autodiscovery imports ``app.modules.parts.tasks``.
2. **Idempotency** — running the task twice for the same
   ``snapshot_date`` produces identical row counts + values.

The idempotency test patches :data:`app.modules.parts.tasks.async_session`
to point at the testcontainer-bound session factory, then calls the
task body in-process (bypassing the broker) so the test stays
hermetic.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.modules.parts import tasks as parts_tasks
from app.modules.parts.models import (
    PartsCatalog,
    PartsDemandEstimate,
    ServiceSchedule,
)
from app.modules.vehicles.models import (
    Apskritis,
    ImportLog,
    VehicleSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_SNAPSHOT_DATE = date(2026, 4, 1)


def test_refresh_task_is_registered() -> None:
    """REQ-5 acceptance: the task is registered under the canonical name."""
    from app.core.celery import celery_app

    # Force Celery to materialize all autodiscovered tasks.
    celery_app.loader.import_default_modules()
    assert "girena.parts.refresh_demand" in celery_app.tasks


async def _seed_minimal_fixture(session: AsyncSession) -> None:
    apskritis_vil = Apskritis(code="VIL", description_en="Vilnius")
    session.add(apskritis_vil)
    await session.flush()

    oil_filter = PartsCatalog(
        id=1,
        code="oil_filter",
        name_en="Oil filter",
        category="consumable",
        display_order=1,
    )
    session.add(oil_filter)
    await session.flush()

    session.add(
        ServiceSchedule(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            year_band_start=2010,
            year_band_end=2014,
            part_id=1,
            interval_km=15_000,
            interval_years=None,
            source_confidence="high",
            source="manual",
        )
    )
    for i in range(3):
        seed = f"v{i}".encode()
        session.add(
            VehicleSnapshot(
                snapshot_date=_SNAPSHOT_DATE,
                marke="TOYOTA",
                komercinis_pav="COROLLA",
                gamybos_metai=2012,
                rida=20_000,
                apskritis_id=apskritis_vil.id,
                vehicle_age_years=10,
                soft_identity_hash=hashlib.sha256(seed + b"-soft").digest(),
                row_hash=hashlib.sha256(seed + b"-row").digest(),
            )
        )
    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="test://fixture",
            row_count_in=3,
            row_count_loaded=3,
            row_count_skipped=0,
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
            status="succeeded",
        )
    )
    await session.commit()


@pytest.mark.asyncio
async def test_refresh_task_is_idempotent(
    async_db_session: AsyncSession,
    async_test_engine,
    monkeypatch,
) -> None:
    """REQ-5: running the task twice produces identical rows."""
    await _seed_minimal_fixture(async_db_session)

    # Patch ``async_session`` (used inside the task body) so the task
    # opens a session against the testcontainer engine, not the dev DB.
    test_session_factory = async_sessionmaker(async_test_engine, expire_on_commit=False)
    monkeypatch.setattr(parts_tasks, "async_session", test_session_factory)

    # The task body uses ``asyncio.run(...)`` internally, which conflicts
    # with the running pytest-asyncio loop. Run the task in a worker
    # thread (its own loop) — mirrors the production worker model.
    import asyncio

    def _invoke() -> int:
        return parts_tasks.refresh_parts_demand_estimate.run(_SNAPSHOT_DATE.isoformat())

    first = await asyncio.to_thread(_invoke)
    second = await asyncio.to_thread(_invoke)

    # Both invocations produce the same row count.
    assert first == second
    assert first >= 1

    # Re-read rows in a fresh session to confirm the materialization.
    async with test_session_factory() as verify_session:
        rows = (
            (
                await verify_session.execute(
                    select(PartsDemandEstimate).order_by(
                        PartsDemandEstimate.marke,
                        PartsDemandEstimate.komercinis_pav,
                        PartsDemandEstimate.region_code,
                        PartsDemandEstimate.part_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == first
        # 3 vehicles x 1 part x 1 region = 1 row with eligible_now=3.
        toyota_vil = next(
            (r for r in rows if r.marke == "TOYOTA" and r.region_code == "VIL"),
            None,
        )
        assert toyota_vil is not None
        assert toyota_vil.eligible_now == 3

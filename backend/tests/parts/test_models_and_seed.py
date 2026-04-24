"""Tests for parts ORM models + Alembic migration seed determinism (T01, T03).

REQ-1: ``parts_catalog`` has exactly 15 seeded rows with stable
``display_order`` 1..15. REQ-2: ``service_schedule`` has ≥400 rows
with ``source='manual'``. REQ-3: ``parts_demand_estimate`` table
shape + 3 indexes.

These tests run against the testcontainer's ``async_test_engine``
fixture, which calls ``Base.metadata.create_all`` per test (so the
tables exist) but does NOT run the Alembic seed. The seed is
materialized in T03's migration body; tests here that need seed
data either (a) re-execute the migration's seed-row tuples manually
via the same constants exported from the migration module, or (b)
exercise the migration through the Alembic test harness.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy import func, select

from app.modules.parts import models as parts_models
from app.modules.parts.models import (
    PartsCatalog,
    PartsDemandEstimate,
    ServiceSchedule,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def test_parts_catalog_tablename() -> None:
    """REQ-1 sanity: ORM table name is the literal ``parts_catalog``."""
    assert PartsCatalog.__tablename__ == "parts_catalog"
    assert ServiceSchedule.__tablename__ == "service_schedule"
    assert PartsDemandEstimate.__tablename__ == "parts_demand_estimate"


def test_parts_demand_estimate_indexes_declared() -> None:
    """REQ-3 acceptance: 3 indexes ship with the materialization table.

    The Alembic migration MUST mirror these names; declaring them on
    the ORM means ``Base.metadata.create_all`` (testcontainer) builds
    them so any future query that depends on them stays index-friendly
    in CI.
    """
    index_names = {idx.name for idx in PartsDemandEstimate.__table__.indexes}
    assert index_names == {
        "ix_parts_demand_estimate_snap_part",
        "ix_parts_demand_estimate_snap_region_part",
        "ix_parts_demand_estimate_snap_marke_part",
    }


def test_service_schedule_composite_pk() -> None:
    """REQ-2 acceptance: PK does NOT include ``source`` (Phase 2 seam)."""
    pk_columns = {col.name for col in ServiceSchedule.__table__.primary_key.columns}
    assert pk_columns == {
        "marke",
        "komercinis_pav",
        "year_band_start",
        "year_band_end",
        "part_id",
    }
    # Phase-2 seam guarantee: ``source`` is a regular column, NOT part of the PK.
    assert "source" not in pk_columns


def test_whitelist_constants_exported() -> None:
    """REQ-15 seam: Phase 2 + 5 will consume these whitelist tuples."""
    assert parts_models.PARTS_CATEGORIES == ("consumable", "wear")
    assert parts_models.SERVICE_SCHEDULE_SOURCES == (
        "manual",
        "gemini",
        "manual_override",
    )
    assert parts_models.SERVICE_SCHEDULE_CONFIDENCES == ("high", "medium", "low")


# ---------------------------------------------------------------------------
# REQ-1 / REQ-2 / REQ-3 seed assertions — exercise the seed-row constants
# that ship with the T03 Alembic migration. We import them from the
# migration module directly so the ORM-level test verifies the same data
# the migration's bulk_insert pushes into Postgres at upgrade time.
# ---------------------------------------------------------------------------


def _import_migration():
    """Import the T03 migration module by file path (revision-id agnostic)."""
    import importlib.util
    from pathlib import Path

    versions_dir = Path(__file__).resolve().parent.parent.parent / "alembic" / "versions"
    candidates = list(versions_dir.glob("*parts_demand_foundation*.py"))
    assert len(candidates) == 1, (
        f"expected exactly one parts_demand_foundation migration file; found {candidates}"
    )
    spec = importlib.util.spec_from_file_location("_parts_migration", candidates[0])
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parts_catalog_seed_has_15_rows() -> None:
    """REQ-1: the migration's seed constant has exactly 15 rows."""
    migration = _import_migration()
    rows = migration.PARTS_CATALOG_SEED
    assert len(rows) == 15
    # display_order is 1..15 unique
    orders = sorted(r["display_order"] for r in rows)
    assert orders == list(range(1, 16))
    # 10 consumables + 5 wear
    consumables = [r for r in rows if r["category"] == "consumable"]
    wear = [r for r in rows if r["category"] == "wear"]
    assert len(consumables) == 10
    assert len(wear) == 5
    # Required parts present (REQ-1 acceptance enumerates them)
    codes = {r["code"] for r in rows}
    required = {
        "oil_filter",
        "air_filter",
        "cabin_filter",
        "oil_change",
        "brake_pads_front",
        "brake_pads_rear",
        "brake_fluid",
        "coolant",
        "spark_plugs",
        "wiper_blades",
        "timing_belt",
        "clutch",
        "alternator",
        "water_pump",
        "brake_discs_front",
    }
    assert codes == required


def test_service_schedule_seed_has_at_least_400_rows() -> None:
    """REQ-2: 10 brands x 1 model x 3 year-bands x 15 parts = 450 rows."""
    migration = _import_migration()
    rows = migration.SERVICE_SCHEDULE_SEED
    assert len(rows) >= 400
    # All rows have source='manual' (REQ-15 seam — Phase 1 ONLY writes 'manual')
    assert {r["source"] for r in rows} == {"manual"}
    # All confidence values are in the whitelist
    assert {r["source_confidence"] for r in rows} <= {"high", "medium", "low"}
    # 10 distinct brands
    brands = {r["marke"] for r in rows}
    assert len(brands) == 10
    # Year-bands are inclusive on both sides
    for r in rows:
        assert r["year_band_start"] <= r["year_band_end"]
        assert r["year_band_end"] - r["year_band_start"] == 4  # 5-year bands


@pytest.mark.asyncio
async def test_seed_round_trip_against_orm(async_db_session: AsyncSession) -> None:
    """REQ-1 / REQ-2 round-trip: bulk-INSERT the seed via ORM and re-read.

    This test does NOT run Alembic — instead it imports the seed
    constants from the migration module and inserts them directly via
    the SQLAlchemy session. That exercises the same row-tuple shape
    the migration uses, but stays inside the testcontainer's
    rollback-on-teardown discipline.
    """

    migration = _import_migration()

    # Insert parts_catalog first so service_schedule.part_id FKs resolve.
    catalog_rows = [PartsCatalog(**row) for row in migration.PARTS_CATALOG_SEED]
    async_db_session.add_all(catalog_rows)
    await async_db_session.flush()

    # Resolve part_id by code (the migration uses the same lookup pattern).
    code_to_id = {row.code: row.id for row in catalog_rows}

    schedule_rows = [
        ServiceSchedule(
            marke=row["marke"],
            komercinis_pav=row["komercinis_pav"],
            year_band_start=row["year_band_start"],
            year_band_end=row["year_band_end"],
            part_id=code_to_id[row["part_code"]],
            interval_km=row["interval_km"],
            interval_years=row["interval_years"],
            source_confidence=row["source_confidence"],
            source=row["source"],
        )
        for row in migration.SERVICE_SCHEDULE_SEED
    ]
    async_db_session.add_all(schedule_rows)
    await async_db_session.flush()

    catalog_count = (
        await async_db_session.execute(select(func.count()).select_from(PartsCatalog))
    ).scalar_one()
    schedule_count = (
        await async_db_session.execute(select(func.count()).select_from(ServiceSchedule))
    ).scalar_one()

    assert catalog_count == 15
    assert schedule_count >= 400
    assert schedule_count == len(migration.SERVICE_SCHEDULE_SEED)

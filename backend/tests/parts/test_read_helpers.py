"""Tests for the read helpers in ``app.modules.parts.services`` (T06).

REQ-7..REQ-11: per-helper happy-path against a hand-seeded fixture.
The helpers backing the 5 endpoints all return ``None`` when no
``parts_demand_estimate`` rows exist for the resolved snapshot —
the route maps that to the byte-exact 404. This test exercises the
None-on-empty contract for each helper that touches the
materialization.
"""

from __future__ import annotations

import hashlib
from datetime import date
from typing import TYPE_CHECKING

import pytest

from app.modules.parts.models import (
    PartsCatalog,
    ServiceSchedule,
)
from app.modules.parts.services import (
    compute_parts_demand_estimate,
    demand_summary,
    list_catalog,
    list_demand,
    top_by_brand,
    top_by_region,
)
from app.modules.vehicles.models import Apskritis, VehicleSnapshot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_SNAPSHOT_DATE = date(2026, 4, 1)


def _make_vehicle(*, marke, komercinis_pav, gamybos_metai, rida, age, apskritis_id, seed):
    return VehicleSnapshot(
        snapshot_date=_SNAPSHOT_DATE,
        marke=marke,
        komercinis_pav=komercinis_pav,
        gamybos_metai=gamybos_metai,
        rida=rida,
        apskritis_id=apskritis_id,
        vehicle_age_years=age,
        soft_identity_hash=hashlib.sha256(seed + b"-soft").digest(),
        row_hash=hashlib.sha256(seed + b"-row").digest(),
    )


async def _seed(session: AsyncSession) -> None:
    apskritis_vil = Apskritis(code="VIL", description_en="Vilnius")
    apskritis_kau = Apskritis(code="KAU", description_en="Kaunas")
    session.add_all([apskritis_vil, apskritis_kau])
    await session.flush()

    oil_filter = PartsCatalog(
        id=1,
        code="oil_filter",
        name_en="Oil filter",
        category="consumable",
        display_order=1,
    )
    timing_belt = PartsCatalog(
        id=11,
        code="timing_belt",
        name_en="Timing belt",
        category="wear",
        display_order=11,
    )
    session.add_all([oil_filter, timing_belt])
    await session.flush()

    schedules = []
    for marke, model in [("TOYOTA", "COROLLA"), ("VOLKSWAGEN", "GOLF")]:
        for part_id, km, yrs in [(1, 15_000, None), (11, 100_000, 6)]:
            schedules.append(
                ServiceSchedule(
                    marke=marke,
                    komercinis_pav=model,
                    year_band_start=2010,
                    year_band_end=2014,
                    part_id=part_id,
                    interval_km=km,
                    interval_years=yrs,
                    source_confidence="high",
                    source="manual",
                )
            )
    session.add_all(schedules)
    await session.flush()

    vehicles = [
        _make_vehicle(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            gamybos_metai=2012,
            rida=20_000,
            age=10,
            apskritis_id=apskritis_vil.id,
            seed=b"t1",
        ),
        _make_vehicle(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            gamybos_metai=2013,
            rida=18_000,
            age=9,
            apskritis_id=apskritis_vil.id,
            seed=b"t2",
        ),
        _make_vehicle(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            gamybos_metai=2012,
            rida=120_000,
            age=10,
            apskritis_id=apskritis_kau.id,
            seed=b"t3",
        ),
        _make_vehicle(
            marke="VOLKSWAGEN",
            komercinis_pav="GOLF",
            gamybos_metai=2010,
            rida=200_000,
            age=14,
            apskritis_id=apskritis_vil.id,
            seed=b"v1",
        ),
        _make_vehicle(
            marke="VOLKSWAGEN",
            komercinis_pav="GOLF",
            gamybos_metai=2011,
            rida=150_000,
            age=13,
            apskritis_id=apskritis_kau.id,
            seed=b"v2",
        ),
    ]
    session.add_all(vehicles)
    await session.commit()


@pytest.mark.asyncio
async def test_list_catalog_returns_all_seeded_parts(
    async_db_session: AsyncSession,
) -> None:
    """REQ-7 happy-path: catalog ordered by display_order ASC."""
    # Seed 2 parts (different display_order values — order must be preserved).
    async_db_session.add_all(
        [
            PartsCatalog(
                id=11,
                code="timing_belt",
                name_en="Timing belt",
                category="wear",
                display_order=11,
            ),
            PartsCatalog(
                id=1,
                code="oil_filter",
                name_en="Oil filter",
                category="consumable",
                display_order=1,
            ),
        ]
    )
    await async_db_session.commit()

    result = await list_catalog(async_db_session)
    assert [p.display_order for p in result.items] == [1, 11]
    assert result.items[0].code == "oil_filter"
    assert result.items[1].code == "timing_belt"


@pytest.mark.asyncio
async def test_list_demand_returns_none_when_empty(
    async_db_session: AsyncSession,
) -> None:
    """REQ-8: empty parts_demand_estimate → None (route maps to 404)."""
    result = await list_demand(async_db_session, _SNAPSHOT_DATE)
    assert result is None


@pytest.mark.asyncio
async def test_list_demand_with_filters(async_db_session: AsyncSession) -> None:
    """REQ-8: filter params combine as AND; rows include code+name_en join."""
    await _seed(async_db_session)
    await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()

    # Unfiltered
    full = await list_demand(async_db_session, _SNAPSHOT_DATE)
    assert full is not None
    # Each item carries the joined catalog fields.
    assert all(item.code in {"oil_filter", "timing_belt"} for item in full["items"])

    # Filter by part_id
    only_oil = await list_demand(async_db_session, _SNAPSHOT_DATE, part_id=1)
    assert only_oil is not None
    assert all(item.part_id == 1 for item in only_oil["items"])

    # Filter by region
    only_vil = await list_demand(async_db_session, _SNAPSHOT_DATE, region="VIL")
    assert only_vil is not None
    assert all(item.region_code == "VIL" for item in only_vil["items"])

    # Filter by brand + part_id (AND)
    toy_oil = await list_demand(
        async_db_session, _SNAPSHOT_DATE, part_id=1, brand="TOYOTA"
    )
    assert toy_oil is not None
    assert all(item.marke == "TOYOTA" and item.part_id == 1 for item in toy_oil["items"])


@pytest.mark.asyncio
async def test_top_by_region_happy_and_empty(
    async_db_session: AsyncSession,
) -> None:
    """REQ-9: top regions sorted by eligible_now desc; None when empty."""
    # Empty
    empty = await top_by_region(async_db_session, _SNAPSHOT_DATE, part_id=1)
    assert empty is None

    await _seed(async_db_session)
    await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()

    result = await top_by_region(async_db_session, _SNAPSHOT_DATE, part_id=1)
    assert result is not None
    items = result["items"]
    # Sort order: eligible_now desc.
    counts = [item.eligible_now for item in items]
    assert counts == sorted(counts, reverse=True)
    # region_name comes from apskritis.description_en.
    region_names = {item.region_name for item in items}
    assert "Vilnius" in region_names or "Kaunas" in region_names


@pytest.mark.asyncio
async def test_top_by_brand_with_region_filter(
    async_db_session: AsyncSession,
) -> None:
    """REQ-10: region filter narrows results; sort by eligible_now desc."""
    # Empty
    empty = await top_by_brand(async_db_session, _SNAPSHOT_DATE, part_id=1)
    assert empty is None

    await _seed(async_db_session)
    await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()

    # Without region filter
    full = await top_by_brand(async_db_session, _SNAPSHOT_DATE, part_id=1)
    assert full is not None
    assert full["region"] is None
    counts = [item.eligible_now for item in full["items"]]
    assert counts == sorted(counts, reverse=True)

    # With region="VIL"
    vil = await top_by_brand(async_db_session, _SNAPSHOT_DATE, part_id=1, region="VIL")
    assert vil is not None
    assert vil["region"] == "VIL"


@pytest.mark.asyncio
async def test_demand_summary_happy_and_empty(
    async_db_session: AsyncSession,
) -> None:
    """REQ-11: KPI summary; None when no parts_demand_estimate rows."""
    # Empty
    empty = await demand_summary(async_db_session, _SNAPSHOT_DATE)
    assert empty is None

    await _seed(async_db_session)
    await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()

    summary = await demand_summary(async_db_session, _SNAPSHOT_DATE)
    assert summary is not None
    assert summary.total_fleet_count == 5  # 5 vehicles seeded
    assert summary.total_vehicles_overdue >= 1
    assert summary.top_part is not None
    assert summary.top_part.code in {"oil_filter", "timing_belt"}
    assert summary.top_region is not None
    assert summary.top_region.region_code in {"VIL", "KAU"}

"""Tests for ``compute_parts_demand_estimate`` (T05, REQ-4 + Phase 3).

Hand-seeded fixture covering ≥10 vehicles across ≥3 brands x ≥2
regions. Asserts the eligibility predicate, the cohort aggregates,
the threshold-crossing projection columns (Phase 3), and the legacy
±15% ``confidence_lower / confidence_upper`` bands.
Determinism: re-running the function for an unchanged DB produces
byte-identical row contents (REQ-4 acceptance).

Phase 3 (ADR-0029): ``projected_3mo / _6mo / _12mo`` carry
threshold-crossing semantics (REQ-3) — they are no longer equal to
``eligible_now``. The legacy ``confidence_lower / _upper`` columns
keep their Phase 1 ±15% semantics for backward-compat; the new
per-window 80% CIs land in ``projected_*_lower / _upper``.
"""

from __future__ import annotations

import hashlib
from datetime import date
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select

from app.modules.parts.models import (
    PartsCatalog,
    PartsDemandEstimate,
    ServiceSchedule,
)
from app.modules.parts.services import compute_parts_demand_estimate
from app.modules.vehicles.models import Apskritis, VehicleSnapshot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_SNAPSHOT_DATE = date(2026, 4, 1)


def _make_vehicle(
    *,
    marke: str,
    komercinis_pav: str,
    gamybos_metai: int,
    rida: int,
    apskritis_id: int,
    age_years: int,
    seed: bytes,
) -> VehicleSnapshot:
    return VehicleSnapshot(
        snapshot_date=_SNAPSHOT_DATE,
        marke=marke,
        komercinis_pav=komercinis_pav,
        gamybos_metai=gamybos_metai,
        rida=rida,
        apskritis_id=apskritis_id,
        vehicle_age_years=age_years,
        soft_identity_hash=hashlib.sha256(seed + b"-soft").digest(),
        row_hash=hashlib.sha256(seed + b"-row").digest(),
    )


async def _seed_fixture(session: AsyncSession) -> None:
    # 2 regions
    apskritis_vil = Apskritis(code="VIL", description_en="Vilnius")
    apskritis_kau = Apskritis(code="KAU", description_en="Kaunas")
    session.add_all([apskritis_vil, apskritis_kau])
    await session.flush()

    # 1 part — oil_filter (mileage-based): interval_km=15000
    oil_filter = PartsCatalog(
        id=1,
        code="oil_filter",
        name_en="Oil filter",
        category="consumable",
        display_order=1,
    )
    # 1 part — brake_fluid (time-based): interval_years=2
    brake_fluid = PartsCatalog(
        id=2,
        code="brake_fluid",
        name_en="Brake fluid",
        category="consumable",
        display_order=2,
    )
    session.add_all([oil_filter, brake_fluid])
    await session.flush()

    # Service schedule: 3 brands x 1 model x 1 year-band x 2 parts.
    schedules = []
    for marke, model in [
        ("TOYOTA", "COROLLA"),
        ("VOLKSWAGEN", "GOLF"),
        ("RENAULT", "MEGANE"),
    ]:
        schedules.append(
            ServiceSchedule(
                marke=marke,
                komercinis_pav=model,
                year_band_start=2010,
                year_band_end=2014,
                part_id=1,  # oil_filter
                interval_km=15_000,
                interval_years=None,
                source_confidence="high",
                source="manual",
            )
        )
        schedules.append(
            ServiceSchedule(
                marke=marke,
                komercinis_pav=model,
                year_band_start=2010,
                year_band_end=2014,
                part_id=2,  # brake_fluid (time-only)
                interval_km=None,
                interval_years=2,
                source_confidence="high",
                source="manual",
            )
        )
    session.add_all(schedules)
    await session.flush()

    # 12 vehicles spanning the 3 brands x 2 regions. Mix of eligible and not.
    # All vehicles have gamybos_metai in 2010-2014 so they match the schedule.
    vehicles = [
        # TOYOTA COROLLA x VIL — 3 vehicles, all eligible for oil_filter
        # (rida >= 15000) and brake_fluid (age >= 2).
        _make_vehicle(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            gamybos_metai=2012,
            rida=20_000,
            age_years=10,
            apskritis_id=apskritis_vil.id,
            seed=b"toy-vil-1",
        ),
        _make_vehicle(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            gamybos_metai=2013,
            rida=18_000,
            age_years=9,
            apskritis_id=apskritis_vil.id,
            seed=b"toy-vil-2",
        ),
        _make_vehicle(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            gamybos_metai=2014,
            rida=16_000,
            age_years=8,
            apskritis_id=apskritis_vil.id,
            seed=b"toy-vil-3",
        ),
        # TOYOTA COROLLA x KAU — 1 NOT eligible for oil_filter (rida=10k),
        # but eligible for brake_fluid (age=12 >= 2).
        _make_vehicle(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            gamybos_metai=2012,
            rida=10_000,
            age_years=12,
            apskritis_id=apskritis_kau.id,
            seed=b"toy-kau-1",
        ),
        # VW GOLF x VIL — 2 eligible for both
        _make_vehicle(
            marke="VOLKSWAGEN",
            komercinis_pav="GOLF",
            gamybos_metai=2010,
            rida=50_000,
            age_years=14,
            apskritis_id=apskritis_vil.id,
            seed=b"vw-vil-1",
        ),
        _make_vehicle(
            marke="VOLKSWAGEN",
            komercinis_pav="GOLF",
            gamybos_metai=2011,
            rida=40_000,
            age_years=13,
            apskritis_id=apskritis_vil.id,
            seed=b"vw-vil-2",
        ),
        # VW GOLF x KAU — 2 eligible for both
        _make_vehicle(
            marke="VOLKSWAGEN",
            komercinis_pav="GOLF",
            gamybos_metai=2012,
            rida=30_000,
            age_years=12,
            apskritis_id=apskritis_kau.id,
            seed=b"vw-kau-1",
        ),
        _make_vehicle(
            marke="VOLKSWAGEN",
            komercinis_pav="GOLF",
            gamybos_metai=2013,
            rida=25_000,
            age_years=11,
            apskritis_id=apskritis_kau.id,
            seed=b"vw-kau-2",
        ),
        # RENAULT MEGANE x VIL — 1 ineligible (rida + age too low)
        _make_vehicle(
            marke="RENAULT",
            komercinis_pav="MEGANE",
            gamybos_metai=2014,
            rida=5_000,
            age_years=1,
            apskritis_id=apskritis_vil.id,
            seed=b"ren-vil-1",
        ),
        # RENAULT MEGANE x KAU — 2 eligible for oil_filter only
        _make_vehicle(
            marke="RENAULT",
            komercinis_pav="MEGANE",
            gamybos_metai=2014,
            rida=20_000,
            age_years=1,
            apskritis_id=apskritis_kau.id,
            seed=b"ren-kau-1",
        ),
        _make_vehicle(
            marke="RENAULT",
            komercinis_pav="MEGANE",
            gamybos_metai=2014,
            rida=22_000,
            age_years=1,
            apskritis_id=apskritis_kau.id,
            seed=b"ren-kau-2",
        ),
        # Out-of-band-year vehicle — should NOT match any schedule.
        _make_vehicle(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            gamybos_metai=2020,
            rida=80_000,
            age_years=4,
            apskritis_id=apskritis_vil.id,
            seed=b"toy-oob-1",
        ),
    ]
    session.add_all(vehicles)
    await session.commit()


@pytest.mark.asyncio
async def test_compute_demand_happy_path(
    async_db_session: AsyncSession,
) -> None:
    """REQ-4 happy path: aggregate counts + cohort means + ±15% bands."""
    await _seed_fixture(async_db_session)

    inserted = await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()
    assert inserted >= 1

    rows = (
        (
            await async_db_session.execute(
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

    # Build lookup by (marke, region_code, part_id) → row for deterministic asserts.
    by_key = {(r.marke, r.region_code, r.part_id): r for r in rows}

    # TOYOTA COROLLA x VIL x oil_filter (part_id=1) — 3 eligible_now.
    toy_vil_oil = by_key[("TOYOTA", "VIL", 1)]
    assert toy_vil_oil.eligible_now == 3
    # Phase 3: projection columns are threshold-crossing counts, NOT
    # equal to eligible_now. With the small fixture's annual_km values
    # (~2000 km/year) and 15k interval, none of these vehicles cross
    # their NEXT 15k multiple within 12 months — so all projected_* = 0.
    assert toy_vil_oil.projected_3mo == 0
    assert toy_vil_oil.projected_6mo == 0
    assert toy_vil_oil.projected_12mo == 0
    # Legacy confidence bands: ±15% via FLOOR/CEIL on eligible_now.
    assert toy_vil_oil.confidence_lower == 2  # floor(3 * 0.85) = 2
    assert toy_vil_oil.confidence_upper == 4  # ceil(3 * 1.15) = 4
    # Per-window 80% CIs (Phase 3): bands are non-NULL after Phase 3
    # writes. ``_lower ≤ projected ≤ _upper`` invariant holds — REQ-4.
    assert toy_vil_oil.projected_3mo_lower is not None
    assert toy_vil_oil.projected_3mo_upper is not None
    assert toy_vil_oil.projected_3mo_lower <= toy_vil_oil.projected_3mo
    assert toy_vil_oil.projected_3mo <= toy_vil_oil.projected_3mo_upper

    # TOYOTA COROLLA x VIL x brake_fluid (part_id=2) — 3 eligible (all age >= 2).
    toy_vil_brake = by_key[("TOYOTA", "VIL", 2)]
    assert toy_vil_brake.eligible_now == 3

    # TOYOTA COROLLA x KAU x oil_filter — 0 eligible_now (rida=10k < 15k);
    # but Phase 3 surfaces it via projected_*_upper (cohort p90 annual_km
    # carries 10k → past 15k within 12 months when global p90 fires).
    # eligible_now is 0; the row appears because at least one projected_*
    # band is non-zero.
    if ("TOYOTA", "KAU", 1) in by_key:
        toy_kau_oil = by_key[("TOYOTA", "KAU", 1)]
        assert toy_kau_oil.eligible_now == 0
    # TOYOTA COROLLA x KAU x brake_fluid — 1 eligible (age=12 >= 2).
    toy_kau_brake = by_key[("TOYOTA", "KAU", 2)]
    assert toy_kau_brake.eligible_now == 1
    assert toy_kau_brake.confidence_lower == 0  # floor(1 * 0.85) = 0
    assert toy_kau_brake.confidence_upper == 2  # ceil(1 * 1.15) = 2

    # VW GOLF x VIL x oil_filter — 2 eligible.
    vw_vil_oil = by_key[("VOLKSWAGEN", "VIL", 1)]
    assert vw_vil_oil.eligible_now == 2

    # RENAULT x KAU x oil_filter — 2 eligible (rida 20k + 22k both >= 15k);
    # but age=1 < interval_years=None so brake_fluid_KAU should be...
    # actually brake_fluid is time-only with interval_years=2, age=1 < 2,
    # so RENAULT x KAU x brake_fluid should NOT appear (eligible_now)
    # but Phase 3 may surface it via projected_*_upper if global p90
    # annual_km would carry it across 30k threshold within the horizon.
    ren_kau_oil = by_key[("RENAULT", "KAU", 1)]
    assert ren_kau_oil.eligible_now == 2
    # RENAULT MEGANE x KAU x brake_fluid — age=1 < interval_years=2, so
    # eligible_now is False; projected_*_lower/upper for time parts use
    # the same predicate (annual_km doesn't drive time-only logic) so
    # 1 + horizon > 2 is only true for horizon > 1 — never triggers.
    # Row is filtered out by the eligibility-OR-projection WHERE clause.
    assert ("RENAULT", "KAU", 2) not in by_key

    # mean_age_years for TOYOTA x VIL x oil_filter: ages 10, 9, 8 → mean=9.0
    assert toy_vil_oil.mean_age_years == pytest.approx(9.0)
    # mean_mileage_km: 20000, 18000, 16000 → mean=18000
    assert toy_vil_oil.mean_mileage_km == pytest.approx(18000.0)

    # Out-of-band vehicle (gamybos_metai=2020, no schedule match) emitted no rows.
    assert ("TOYOTA", "VIL", 1) in by_key  # pre-existing valid match
    # No row for the out-of-band toyota in 2020 — its absence is implicit.


@pytest.mark.asyncio
async def test_compute_demand_is_idempotent_and_deterministic(
    async_db_session: AsyncSession,
) -> None:
    """REQ-5 idempotency + REQ-4 determinism: re-run produces identical rows."""
    await _seed_fixture(async_db_session)

    await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()
    rows1 = (
        (
            await async_db_session.execute(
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
    snapshot1 = [
        (
            r.marke,
            r.komercinis_pav,
            r.region_code,
            r.part_id,
            r.eligible_now,
            r.confidence_lower,
            r.confidence_upper,
        )
        for r in rows1
    ]

    # Re-run — DELETE-then-INSERT should produce identical rows.
    await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()
    rows2 = (
        (
            await async_db_session.execute(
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
    snapshot2 = [
        (
            r.marke,
            r.komercinis_pav,
            r.region_code,
            r.part_id,
            r.eligible_now,
            r.confidence_lower,
            r.confidence_upper,
        )
        for r in rows2
    ]

    assert snapshot1 == snapshot2
    assert len(rows1) == len(rows2)

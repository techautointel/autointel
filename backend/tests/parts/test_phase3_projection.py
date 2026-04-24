"""Phase 3 (ADR-0029) tests for parts-demand projection.

Coverage (lean — 4 tests per the inline plan):

1. ``compute_annual_km_cohorts`` returns non-trivial cohorts whose
   percentile_cont aggregates differ between p10 / p50 / p90 when the
   sample population spans varied annual_km values, and produces at
   least one cohort with sample_size >= 30 against a fixture seeded
   with 60+ vehicles.
2. The :class:`_CohortResolver`'s fallback chain triggers correctly
   when a (age, fuel, region) cohort has fewer than 30 samples — the
   resolver falls through to (age, fuel) → (age) → global.
3. ``compute_parts_demand_estimate`` produces DISTINCT projected_3mo
   / _6mo / _12mo values across the materialized rows (the Phase 1
   placeholder behavior was identical-to-eligible_now; Phase 3 must
   show real divergence given a fixture engineered to cross
   thresholds at varying horizons).
4. The invariant ``projected_*_lower <= projected_* <= projected_*_upper``
   holds for every materialized row (REQ-4 — 80% CI band must contain
   the median forecast).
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
from app.modules.parts.services import (
    AnnualKmStats,
    build_cohort_resolver,
    compute_annual_km_cohorts,
    compute_parts_demand_estimate,
)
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
    fuel_category: str | None,
    seed: bytes,
) -> VehicleSnapshot:
    """Build a ``VehicleSnapshot`` row with the minimum non-null fields the
    cohort SQL relies on (snapshot_date, rida, vehicle_age_years,
    apskritis_id, fuel_category).
    """
    return VehicleSnapshot(
        snapshot_date=_SNAPSHOT_DATE,
        marke=marke,
        komercinis_pav=komercinis_pav,
        gamybos_metai=gamybos_metai,
        rida=rida,
        apskritis_id=apskritis_id,
        vehicle_age_years=age_years,
        fuel_category=fuel_category,
        soft_identity_hash=hashlib.sha256(seed + b"-soft").digest(),
        row_hash=hashlib.sha256(seed + b"-row").digest(),
    )


async def _seed_phase3_fixture(session: AsyncSession) -> None:
    """Seed a fixture with enough vehicles + variance to exercise Phase 3.

    Layout:
    - 1 region (VIL, KAU, KLA all created so the JOIN works).
    - 60 TOYOTA COROLLA vehicles in VIL with annual_km spanning
      1_000..40_000 — enough to give the (age=11-15, fuel=petrol, VIL)
      cohort a sample_size of 60 (well above the 30 threshold).
    - 5 RENAULT MEGANE vehicles in KAU — too small for any narrow
      cohort, so they exercise the resolver's fallback chain.
    - oil_filter (interval_km=15_000) and brake_fluid (interval_years=2)
      registered as service_schedule rows.
    """
    apskritis_vil = Apskritis(code="VIL", description_en="Vilnius")
    apskritis_kau = Apskritis(code="KAU", description_en="Kaunas")
    apskritis_kla = Apskritis(code="KLA", description_en="Klaipeda")
    session.add_all([apskritis_vil, apskritis_kau, apskritis_kla])
    await session.flush()

    oil_filter = PartsCatalog(
        id=1,
        code="oil_filter",
        name_en="Oil filter",
        category="consumable",
        display_order=1,
    )
    brake_fluid = PartsCatalog(
        id=2,
        code="brake_fluid",
        name_en="Brake fluid",
        category="consumable",
        display_order=2,
    )
    session.add_all([oil_filter, brake_fluid])
    await session.flush()

    schedules = []
    for marke, model in [("TOYOTA", "COROLLA"), ("RENAULT", "MEGANE")]:
        schedules.append(
            ServiceSchedule(
                marke=marke,
                komercinis_pav=model,
                year_band_start=2010,
                year_band_end=2014,
                part_id=1,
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
                part_id=2,
                interval_km=None,
                interval_years=2,
                source_confidence="high",
                source="manual",
            )
        )
    session.add_all(schedules)
    await session.flush()

    # 60 TOYOTA COROLLA vehicles in VIL — age 12 (11-15 band), petrol.
    # RIDA values from 12_000..72_000 step 1000 → annual_km from 1k..6k
    # (age=12 fixed). This gives:
    #   * sample_size = 60 (well above 30 threshold).
    #   * RIDA values spanning multiple 15k thresholds — some vehicles
    #     are eligible_now, some cross 15k/30k/45k within projected
    #     windows.
    vehicles: list[VehicleSnapshot] = []
    for idx in range(60):
        rida = 12_000 + idx * 1_000  # 12k, 13k, ..., 71k
        vehicles.append(
            _make_vehicle(
                marke="TOYOTA",
                komercinis_pav="COROLLA",
                gamybos_metai=2012,
                rida=rida,
                age_years=12,
                apskritis_id=apskritis_vil.id,
                fuel_category="petrol",
                seed=f"toy-vil-{idx}".encode(),
            )
        )

    # 5 RENAULT MEGANE in KAU — too small for any narrow cohort, so
    # the resolver must fall back to global.
    for idx in range(5):
        vehicles.append(
            _make_vehicle(
                marke="RENAULT",
                komercinis_pav="MEGANE",
                gamybos_metai=2013,
                rida=20_000 + idx * 5_000,
                age_years=11,
                apskritis_id=apskritis_kau.id,
                fuel_category="diesel",
                seed=f"ren-kau-{idx}".encode(),
            )
        )

    session.add_all(vehicles)
    await session.commit()


@pytest.mark.asyncio
async def test_compute_annual_km_cohorts_produces_real_percentiles(
    async_db_session: AsyncSession,
) -> None:
    """REQ-1: ``compute_annual_km_cohorts`` returns non-trivial cohorts.

    Asserts:
    - The (11-15, petrol, VIL) cohort exists with sample_size = 60.
    - Its p10 < p50 < p90 — i.e. percentile_cont produced a real
      spread, not collapsed to the same value.
    """
    await _seed_phase3_fixture(async_db_session)

    cohorts = await compute_annual_km_cohorts(async_db_session, _SNAPSHOT_DATE)

    # The TOYOTA VIL cohort lands in (11-15, petrol, VIL) — age 12.
    key = ("11-15", "petrol", "VIL")
    assert key in cohorts, f"Missing cohort {key!r}, available: {list(cohorts)!r}"
    stats = cohorts[key]
    assert stats.sample_size == 60
    # annual_km ranges from 1000 (12k/12) to 5916 (71k/12) — ample
    # spread between the percentile points.
    assert stats.p10_km_per_year < stats.median_km_per_year
    assert stats.median_km_per_year < stats.p90_km_per_year
    assert stats.fallback_level == "age_fuel_region"


@pytest.mark.asyncio
async def test_cohort_fallback_chain_triggers_below_threshold(
    async_db_session: AsyncSession,
) -> None:
    """REQ-5: when sample_size < 30 the resolver falls through.

    The 5-vehicle RENAULT/diesel/KAU cohort has sample_size=5 — well
    below 30. The resolver MUST skip it and walk down to a coarser
    level. With this fixture the (11-15, diesel) cohort also has only
    5 samples, then (11-15) has 60 (TOYOTA) + 5 (RENAULT) = 65. So
    the resolver should land on level "age".
    """
    await _seed_phase3_fixture(async_db_session)

    _, resolver = await build_cohort_resolver(async_db_session, _SNAPSHOT_DATE)

    # Lookup the (11-15, diesel, KAU) cohort — only 5 RENAULTs there.
    stats = resolver.lookup(age_band="11-15", fuel_category="diesel", region_code="KAU")
    # Resolver should have skipped the age_fuel_region (5 < 30) AND
    # age_fuel (5 diesel < 30) levels; landed on age (65 >= 30).
    assert stats.sample_size >= 30
    assert stats.fallback_level == "age"

    # Sanity: the (11-15, petrol, VIL) cohort should resolve directly
    # at age_fuel_region (60 vehicles >= 30).
    petrol_stats = resolver.lookup(
        age_band="11-15", fuel_category="petrol", region_code="VIL"
    )
    assert petrol_stats.sample_size == 60
    assert petrol_stats.fallback_level == "age_fuel_region"


@pytest.mark.asyncio
async def test_projection_columns_are_distinct_from_each_other(
    async_db_session: AsyncSession,
) -> None:
    """REQ-6: ``projected_3mo / _6mo / _12mo`` show real divergence.

    Phase 1's placeholder set all three equal to ``eligible_now``.
    Phase 3 MUST produce non-trivial differences across the
    materialized rows — the 60-vehicle TOYOTA fixture spans RIDA from
    12k to 71k, so different vehicles cross the 15k / 30k / 45k / 60k
    thresholds at different horizons. Aggregated over the cohort
    we expect ``projected_3mo < projected_6mo < projected_12mo`` (or
    at least: NOT all three equal).
    """
    await _seed_phase3_fixture(async_db_session)
    await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()

    rows = (
        (
            await async_db_session.execute(
                select(PartsDemandEstimate).where(
                    PartsDemandEstimate.snapshot_date == _SNAPSHOT_DATE
                )
            )
        )
        .scalars()
        .all()
    )

    # The TOYOTA-VIL-oil_filter aggregate row is our load-bearing
    # assertion target — it has the largest cohort and the widest
    # mileage spread.
    toy_vil_oil = next(
        r
        for r in rows
        if r.marke == "TOYOTA" and r.region_code == "VIL" and r.part_id == 1
    )
    # Phase 3: longer horizons mean MORE vehicles cross the next 15k
    # multiple. Counts must be monotonically non-decreasing.
    assert toy_vil_oil.projected_3mo <= toy_vil_oil.projected_6mo
    assert toy_vil_oil.projected_6mo <= toy_vil_oil.projected_12mo
    # And NOT all three equal (the Phase 1 placeholder bug).
    assert (
        toy_vil_oil.projected_3mo != toy_vil_oil.projected_6mo
        or toy_vil_oil.projected_6mo != toy_vil_oil.projected_12mo
    ), "Phase 3 produced identical projected_3mo/6mo/12mo — placeholder regression"


@pytest.mark.asyncio
async def test_projection_ci_invariant_lower_le_value_le_upper(
    async_db_session: AsyncSession,
) -> None:
    """REQ-4: CI invariant ``_lower <= projected <= _upper`` for all rows.

    The 80% CI band uses cohort p10 (lower) and p90 (upper) annual km
    rates. Because higher annual_km causes MORE vehicles to cross the
    next interval threshold, ``_upper`` (using p90) must be >= the
    median count, and ``_lower`` (using p10) must be <=. This is a
    strict invariant on every row Phase 3 writes.
    """
    await _seed_phase3_fixture(async_db_session)
    await compute_parts_demand_estimate(async_db_session, _SNAPSHOT_DATE)
    await async_db_session.commit()

    rows = (
        (
            await async_db_session.execute(
                select(PartsDemandEstimate).where(
                    PartsDemandEstimate.snapshot_date == _SNAPSHOT_DATE
                )
            )
        )
        .scalars()
        .all()
    )

    assert rows, "Phase 3 fixture produced zero materialized rows"

    for row in rows:
        # Each row has 6 new columns; all should be non-NULL after a
        # Phase 3 refresh (NULL is reserved for legacy Phase 1+2 rows).
        assert row.projected_3mo_lower is not None
        assert row.projected_3mo_upper is not None
        assert row.projected_6mo_lower is not None
        assert row.projected_6mo_upper is not None
        assert row.projected_12mo_lower is not None
        assert row.projected_12mo_upper is not None

        assert row.projected_3mo_lower <= row.projected_3mo, (
            f"3mo lower band breach: {row!r}"
        )
        assert row.projected_3mo <= row.projected_3mo_upper, (
            f"3mo upper band breach: {row!r}"
        )
        assert row.projected_6mo_lower <= row.projected_6mo
        assert row.projected_6mo <= row.projected_6mo_upper
        assert row.projected_12mo_lower <= row.projected_12mo
        assert row.projected_12mo <= row.projected_12mo_upper


def test_annual_km_stats_is_frozen_dataclass() -> None:
    """:class:`AnnualKmStats` is frozen — defensive against accidental mutation."""
    stats = AnnualKmStats(
        median_km_per_year=10_000.0,
        p10_km_per_year=5_000.0,
        p90_km_per_year=15_000.0,
        sample_size=50,
        fallback_level="age_fuel_region",
    )
    with pytest.raises((AttributeError, Exception)):  # FrozenInstanceError subclasses
        stats.median_km_per_year = 0.0  # type: ignore[misc]

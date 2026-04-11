"""Tests for ``dashboard-import-origins`` (REQ-1..REQ-7).

This module is the single test entry-point for the
``dashboard-import-origins`` spec. Tasks T01..T08 progressively grow it.

T01 — schema-import smoke. Asserts the 13 new Pydantic shapes added to
``app.modules.vehicles.schemas`` for the 6 stats endpoints round-trip
through ``model_dump()`` with representative payloads. No routes /
services exercised yet — those land starting at T03.
"""

from __future__ import annotations

from datetime import date

from app.modules.vehicles.schemas import (
    AvgAgeByOriginItem,
    BlocBreakdownItem,
    BrandByOriginItem,
    OriginByCountyCounty,
    OriginByCountyItem,
    OriginByYearItem,
    OriginStatItem,
    StatsAvgAgeByOrigin,
    StatsBrandByOrigin,
    StatsByOrigin,
    StatsOriginBlocBreakdown,
    StatsOriginByCounty,
    StatsOriginByYear,
)

SNAPSHOT = date(2026, 1, 1)


def test_stats_by_origin_round_trips() -> None:
    """REQ-1 envelope round-trips with top-N + ``Other`` + ``Unknown``."""

    payload = StatsByOrigin(
        snapshot_date=SNAPSHOT,
        items=[
            OriginStatItem(kilmes_salis_code="DEU", count=42),
            OriginStatItem(kilmes_salis_code="Other", count=7),
            OriginStatItem(kilmes_salis_code="Unknown", count=2),
        ],
    )
    dumped = payload.model_dump()
    assert dumped == {
        "snapshot_date": SNAPSHOT,
        "items": [
            {"kilmes_salis_code": "DEU", "count": 42},
            {"kilmes_salis_code": "Other", "count": 7},
            {"kilmes_salis_code": "Unknown", "count": 2},
        ],
    }


def test_stats_origin_by_year_round_trips() -> None:
    """REQ-2 envelope round-trips with stable per-year key set."""

    payload = StatsOriginByYear(
        snapshot_date=SNAPSHOT,
        top_origins=["DEU", "FRA", "JPN", "USA", "ITA"],
        items=[
            OriginByYearItem(
                year=2025,
                counts={"DEU": 5, "FRA": 3, "JPN": 2, "USA": 1, "ITA": 0, "Other": 4},
            ),
        ],
    )
    dumped = payload.model_dump()
    assert dumped["top_origins"] == ["DEU", "FRA", "JPN", "USA", "ITA"]
    assert dumped["items"][0]["counts"]["Other"] == 4


def test_stats_origin_by_county_round_trips() -> None:
    """REQ-3 envelope round-trips with counties + cell items."""

    payload = StatsOriginByCounty(
        snapshot_date=SNAPSHOT,
        top_origins=["DEU", "FRA"],
        counties=[
            OriginByCountyCounty(
                apskritis_code="VIL", apskritis_description_en="Vilnius County"
            ),
            OriginByCountyCounty(apskritis_code="KAU", apskritis_description_en=None),
        ],
        items=[
            OriginByCountyItem(apskritis_code="VIL", kilmes_salis_code="DEU", count=10),
            OriginByCountyItem(apskritis_code="KAU", kilmes_salis_code="FRA", count=3),
        ],
    )
    dumped = payload.model_dump()
    assert len(dumped["counties"]) == 2
    assert dumped["items"][0]["count"] == 10


def test_stats_brand_by_origin_round_trips() -> None:
    """REQ-4 envelope round-trips with per-brand origin counts."""

    payload = StatsBrandByOrigin(
        snapshot_date=SNAPSHOT,
        top_origins=["DEU", "FRA", "JPN", "USA", "ITA"],
        items=[
            BrandByOriginItem(
                marke_code="AUDI",
                total=10,
                counts={"DEU": 8, "FRA": 0, "JPN": 0, "USA": 0, "ITA": 0, "Other": 2},
            ),
        ],
    )
    dumped = payload.model_dump()
    assert dumped["items"][0]["total"] == 10


def test_stats_avg_age_by_origin_round_trips() -> None:
    """REQ-5 envelope round-trips, including ``avg_age_years=None`` case."""

    payload = StatsAvgAgeByOrigin(
        snapshot_date=SNAPSHOT,
        items=[
            AvgAgeByOriginItem(kilmes_salis_code="DEU", count=42, avg_age_years=12.4),
            AvgAgeByOriginItem(kilmes_salis_code="USA", count=3, avg_age_years=None),
        ],
    )
    dumped = payload.model_dump()
    assert dumped["items"][0]["avg_age_years"] == 12.4
    assert dumped["items"][1]["avg_age_years"] is None


def test_stats_origin_bloc_breakdown_round_trips() -> None:
    """REQ-6 envelope round-trips with all four buckets in fixed order."""

    payload = StatsOriginBlocBreakdown(
        snapshot_date=SNAPSHOT,
        items=[
            BlocBreakdownItem(bloc="Domestic", count=5),
            BlocBreakdownItem(bloc="EU", count=10),
            BlocBreakdownItem(bloc="Non-EU", count=3),
            BlocBreakdownItem(bloc="Unknown", count=2),
        ],
    )
    dumped = payload.model_dump()
    assert [item["bloc"] for item in dumped["items"]] == [
        "Domestic",
        "EU",
        "Non-EU",
        "Unknown",
    ]
    assert sum(item["count"] for item in dumped["items"]) == 20

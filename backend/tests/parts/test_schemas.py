"""Pydantic schema instantiation tests (T02).

REQ-7..REQ-11: each response envelope round-trips through
``model_dump()`` with snake_case keys and accepts the example data
the routes will serialize.
"""

from __future__ import annotations

from datetime import date

from app.modules.parts.schemas import (
    DemandResponse,
    DemandRow,
    DemandSummaryResponse,
    KpiTopPart,
    KpiTopRegion,
    PartItem,
    PartsCatalogResponse,
    TopByBrandItem,
    TopByBrandResponse,
    TopByRegionItem,
    TopByRegionResponse,
)


def test_parts_catalog_response_dump() -> None:
    item = PartItem(
        id=1,
        code="oil_filter",
        name_en="Oil filter",
        category="consumable",
        display_order=1,
    )
    envelope = PartsCatalogResponse(items=[item])
    dumped = envelope.model_dump()
    assert dumped == {
        "items": [
            {
                "id": 1,
                "code": "oil_filter",
                "name_en": "Oil filter",
                "category": "consumable",
                "display_order": 1,
            }
        ]
    }


def test_demand_response_dump() -> None:
    row = DemandRow(
        snapshot_date=date(2026, 4, 1),
        marke="Toyota",
        komercinis_pav="COROLLA",
        region_code="VIL",
        part_id=1,
        code="oil_filter",
        name_en="Oil filter",
        eligible_now=42,
        projected_3mo=42,
        projected_6mo=42,
        projected_12mo=42,
        mean_age_years=12.5,
        mean_mileage_km=180000.0,
        confidence_lower=35,
        confidence_upper=49,
    )
    envelope = DemandResponse(snapshot_date=date(2026, 4, 1), items=[row])
    dumped = envelope.model_dump()
    assert dumped["snapshot_date"] == date(2026, 4, 1)
    assert len(dumped["items"]) == 1
    assert dumped["items"][0]["region_code"] == "VIL"
    assert dumped["items"][0]["mean_mileage_km"] == 180000.0


def test_top_by_region_response_dump() -> None:
    envelope = TopByRegionResponse(
        snapshot_date=date(2026, 4, 1),
        part_id=1,
        items=[
            TopByRegionItem(
                region_code="VIL",
                region_name="Vilnius",
                eligible_now=100,
                projected_3mo=100,
                projected_6mo=100,
                projected_12mo=100,
                confidence_lower=85,
                confidence_upper=115,
            )
        ],
    )
    dumped = envelope.model_dump()
    assert dumped["part_id"] == 1
    assert dumped["items"][0]["region_name"] == "Vilnius"


def test_top_by_brand_response_dump() -> None:
    envelope = TopByBrandResponse(
        snapshot_date=date(2026, 4, 1),
        part_id=1,
        region=None,
        items=[
            TopByBrandItem(
                marke="Toyota",
                komercinis_pav="COROLLA",
                eligible_now=50,
                projected_3mo=50,
                projected_6mo=50,
                projected_12mo=50,
                confidence_lower=42,
                confidence_upper=58,
            )
        ],
    )
    dumped = envelope.model_dump()
    assert dumped["region"] is None
    assert dumped["items"][0]["marke"] == "Toyota"


def test_demand_summary_response_dump() -> None:
    envelope = DemandSummaryResponse(
        snapshot_date=date(2026, 4, 1),
        total_fleet_count=2_400_000,
        total_vehicles_overdue=120_000,
        top_part=KpiTopPart(
            part_id=1, code="oil_filter", name_en="Oil filter", count=500_000
        ),
        top_region=KpiTopRegion(region_code="VIL", region_name="Vilnius", count=80_000),
    )
    dumped = envelope.model_dump()
    assert dumped["total_fleet_count"] == 2_400_000
    assert dumped["top_part"]["code"] == "oil_filter"
    assert dumped["top_region"]["region_code"] == "VIL"


def test_demand_summary_with_null_kpis() -> None:
    """REQ-11 edge: empty cohort yields null top_part/top_region (not error)."""
    envelope = DemandSummaryResponse(
        snapshot_date=date(2026, 4, 1),
        total_fleet_count=0,
        total_vehicles_overdue=0,
        top_part=None,
        top_region=None,
    )
    dumped = envelope.model_dump()
    assert dumped["top_part"] is None
    assert dumped["top_region"] is None

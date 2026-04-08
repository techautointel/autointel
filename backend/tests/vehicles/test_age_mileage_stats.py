"""Tests for ``dashboard-age-mileage`` (REQ-1..REQ-15).

This module is the single test entry-point for the
``dashboard-age-mileage`` spec. Tasks T01..T10 progressively grow it.

T01 — REQ-1 happy-path scaffold: assert the three shared constants
(``AGE_BUCKETS_ORDER``, ``MILEAGE_BUCKETS_ORDER``,
``HIGH_MILEAGE_THRESHOLD_KM``) are publicly importable from
``app.modules.vehicles.stats`` with the exact values the spec pins.
"""

from __future__ import annotations


def test_shared_bucket_constants() -> None:
    """REQ-1 / REQ-3 / REQ-7 — shared bucket + threshold constants.

    The three names MUST be public (no leading underscore) so the
    ``dashboard-age-mileage`` endpoints (T04..T09) and the
    ``fleet-overview-dashboard``'s existing ``stats_by_age`` can both
    import the same source-of-truth tuple. ``HIGH_MILEAGE_THRESHOLD_KM``
    pins REQ-7's ``RIDA > 200000`` filter as a single named constant so
    the SQL ``WHERE`` clause can never drift from the test expectations.
    """

    from app.modules.vehicles.stats import (
        AGE_BUCKETS_ORDER,
        HIGH_MILEAGE_THRESHOLD_KM,
        MILEAGE_BUCKETS_ORDER,
    )

    assert AGE_BUCKETS_ORDER == (
        "<3 yrs",
        "3-5",
        "6-10",
        "11-15",
        "16-20",
        ">20",
        "unknown",
    )
    assert MILEAGE_BUCKETS_ORDER == (
        "<50k",
        "50-100k",
        "100-200k",
        "200-300k",
        "300-500k",
        ">500k",
        "Unknown",
    )
    assert HIGH_MILEAGE_THRESHOLD_KM == 200_000


def test_schemas_round_trip() -> None:
    """REQ-1..REQ-7 — pydantic envelopes + item rows round-trip cleanly.

    Imports each of the 7 envelope models + their item models from
    ``app.modules.vehicles.schemas`` and round-trips a minimal payload
    through ``model_validate`` / ``model_dump`` so the wire shape (snake
    case, exact field set) is locked in before T04..T09 wire the SQL
    helpers + routes that emit these envelopes.
    """

    from datetime import date

    from app.modules.vehicles.schemas import (
        AgeMileageMatrixCell,
        AvgMileageByAgeItem,
        BucketCountItem,
        HighMileageSegmentItem,
        StatsAgeMileageMatrix,
        StatsAvgMileageByAge,
        StatsByBodyType,
        StatsByFirstLtRegYear,
        StatsByMileage,
        StatsByProductionYear,
        StatsHighMileageSegments,
    )

    snap = date(2026, 1, 1)

    # Shared bucket+count item (REQ-1, REQ-2, REQ-3, REQ-5).
    bucket = BucketCountItem.model_validate({"bucket": "<50k", "count": 12})
    assert bucket.model_dump() == {"bucket": "<50k", "count": 12}

    # REQ-1 — by-production-year envelope.
    by_prod = StatsByProductionYear.model_validate(
        {"snapshot_date": snap, "items": [{"bucket": "2010", "count": 7}]}
    )
    assert by_prod.model_dump() == {
        "snapshot_date": snap,
        "items": [{"bucket": "2010", "count": 7}],
    }

    # REQ-2 — by-first-lt-reg-year envelope.
    by_first = StatsByFirstLtRegYear.model_validate(
        {"snapshot_date": snap, "items": [{"bucket": "2024", "count": 3}]}
    )
    assert by_first.model_dump() == {
        "snapshot_date": snap,
        "items": [{"bucket": "2024", "count": 3}],
    }

    # REQ-3 — by-mileage envelope.
    by_mileage = StatsByMileage.model_validate(
        {"snapshot_date": snap, "items": [{"bucket": "100-200k", "count": 5}]}
    )
    assert by_mileage.model_dump() == {
        "snapshot_date": snap,
        "items": [{"bucket": "100-200k", "count": 5}],
    }

    # REQ-5 — by-body-type envelope.
    by_body = StatsByBodyType.model_validate(
        {"snapshot_date": snap, "items": [{"bucket": "Sedan", "count": 9}]}
    )
    assert by_body.model_dump() == {
        "snapshot_date": snap,
        "items": [{"bucket": "Sedan", "count": 9}],
    }

    # REQ-4 — age-mileage matrix cell + envelope.
    cell = AgeMileageMatrixCell.model_validate(
        {"age_bucket": "3-5", "mileage_bucket": "50-100k", "count": 4}
    )
    assert cell.model_dump() == {
        "age_bucket": "3-5",
        "mileage_bucket": "50-100k",
        "count": 4,
    }
    matrix = StatsAgeMileageMatrix.model_validate(
        {
            "snapshot_date": snap,
            "items": [
                {"age_bucket": "3-5", "mileage_bucket": "50-100k", "count": 4},
            ],
        }
    )
    assert matrix.model_dump() == {
        "snapshot_date": snap,
        "items": [{"age_bucket": "3-5", "mileage_bucket": "50-100k", "count": 4}],
    }

    # REQ-6 — avg-mileage-by-age item + envelope (None-tolerant avg_rida_km).
    avg_item = AvgMileageByAgeItem.model_validate(
        {"age_bucket": "6-10", "avg_rida_km": 145_678.5, "count_with_rida": 11}
    )
    assert avg_item.model_dump() == {
        "age_bucket": "6-10",
        "avg_rida_km": 145_678.5,
        "count_with_rida": 11,
    }
    avg_item_null = AvgMileageByAgeItem.model_validate(
        {"age_bucket": "unknown", "avg_rida_km": None, "count_with_rida": 0}
    )
    assert avg_item_null.avg_rida_km is None

    avg_env = StatsAvgMileageByAge.model_validate(
        {
            "snapshot_date": snap,
            "items": [
                {"age_bucket": "6-10", "avg_rida_km": 145_678.5, "count_with_rida": 11},
            ],
        }
    )
    assert avg_env.model_dump() == {
        "snapshot_date": snap,
        "items": [
            {"age_bucket": "6-10", "avg_rida_km": 145_678.5, "count_with_rida": 11},
        ],
    }

    # REQ-7 — high-mileage segment item + envelope.
    seg_item = HighMileageSegmentItem.model_validate(
        {
            "marke": "VOLKSWAGEN",
            "komercinis_pav": "PASSAT",
            "count_high_mileage": 42,
            "avg_rida_km": 312_500.0,
            "avg_age_years": 14.5,
        }
    )
    assert seg_item.model_dump() == {
        "marke": "VOLKSWAGEN",
        "komercinis_pav": "PASSAT",
        "count_high_mileage": 42,
        "avg_rida_km": 312_500.0,
        "avg_age_years": 14.5,
    }
    seg_item_null = HighMileageSegmentItem.model_validate(
        {
            "marke": "X",
            "komercinis_pav": "Y",
            "count_high_mileage": 1,
            "avg_rida_km": 250_000.0,
            "avg_age_years": None,
        }
    )
    assert seg_item_null.avg_age_years is None

    seg_env = StatsHighMileageSegments.model_validate(
        {
            "snapshot_date": snap,
            "items": [
                {
                    "marke": "VOLKSWAGEN",
                    "komercinis_pav": "PASSAT",
                    "count_high_mileage": 42,
                    "avg_rida_km": 312_500.0,
                    "avg_age_years": 14.5,
                },
            ],
        }
    )
    assert seg_env.snapshot_date == snap
    assert len(seg_env.items) == 1

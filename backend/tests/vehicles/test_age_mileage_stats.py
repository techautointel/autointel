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


def test_fixture_shape() -> None:
    """REQ-14 — sample-age-mileage.csv covers every aggregation dimension.

    Hand-rolled fixture pinned to ``snapshot_date=2026-01-01`` so the 30-
    year production-year cap is deterministic. Asserts the 6 coverage
    invariants the integration tests in T04..T09 rely on, parsing the
    CSV with the stdlib so this test runs without a DB.
    """

    import csv
    from pathlib import Path

    fixture = Path(__file__).parent / "fixtures" / "sample-age-mileage.csv"
    assert fixture.is_file(), f"fixture not found: {fixture}"

    with fixture.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames
        rows = list(reader)

    # Header must preserve the publisher's 69-column shape verbatim so
    # the existing ingestion machinery parses the fixture without quirks.
    assert header is not None
    assert len(header) == 69
    assert header[0] == "MARKE"
    assert header[1] == "KOMERCINIS_PAV"
    assert "GAMYBOS_METAI" in header
    assert "RIDA" in header
    assert "PIRM_REG_DATA_LT" in header
    assert "KEB_PAVADINIMAS" in header

    assert 0 < len(rows) <= 30, "fixture must be ≤30 rows (T03)"

    snapshot_year = 2026

    def _gamybos(row: dict[str, str]) -> int | None:
        v = row["GAMYBOS_METAI"].strip()
        return int(v) if v else None

    def _rida(row: dict[str, str]) -> int | None:
        v = row["RIDA"].strip()
        return int(v) if v else None

    # Coverage 1 — production years: ≥3 in-range + ≥1 >30 yrs + ≥1 NULL.
    in_range_years = {
        _gamybos(r)
        for r in rows
        if _gamybos(r) is not None and snapshot_year - 30 <= _gamybos(r) <= snapshot_year  # type: ignore[operator]
    }
    over_30 = [
        r
        for r in rows
        if _gamybos(r) is not None and _gamybos(r) < snapshot_year - 30  # type: ignore[operator]
    ]
    null_gamybos = [r for r in rows if _gamybos(r) is None]
    assert len(in_range_years) >= 3
    assert len(over_30) >= 1
    assert len(null_gamybos) >= 1

    # Coverage 2 — ≥1 row per of the 7 mileage bins (incl. NULL).
    bins = {
        "<50k": 0,
        "50-100k": 0,
        "100-200k": 0,
        "200-300k": 0,
        "300-500k": 0,
        ">500k": 0,
        "Unknown": 0,
    }
    for r in rows:
        rida = _rida(r)
        if rida is None:
            bins["Unknown"] += 1
        elif rida < 50_000:
            bins["<50k"] += 1
        elif rida < 100_000:
            bins["50-100k"] += 1
        elif rida < 200_000:
            bins["100-200k"] += 1
        elif rida < 300_000:
            bins["200-300k"] += 1
        elif rida < 500_000:
            bins["300-500k"] += 1
        else:
            bins[">500k"] += 1
    for bucket, n in bins.items():
        assert n >= 1, f"mileage bin {bucket} must have ≥1 row, got {n}"

    # Coverage 3 — ≥9 distinct KEB_PAVADINIMAS values (top-8 + Other).
    body_types = {
        r["KEB_PAVADINIMAS"].strip() for r in rows if r["KEB_PAVADINIMAS"].strip()
    }
    assert len(body_types) >= 9

    # Coverage 4 — ≥1 row per of the 7 age buckets (incl. unknown).
    age_buckets = {
        "<3 yrs": 0,
        "3-5": 0,
        "6-10": 0,
        "11-15": 0,
        "16-20": 0,
        ">20": 0,
        "unknown": 0,
    }
    for r in rows:
        gy = _gamybos(r)
        if gy is None:
            age_buckets["unknown"] += 1
            continue
        age = snapshot_year - gy
        if age < 3:
            age_buckets["<3 yrs"] += 1
        elif age <= 5:
            age_buckets["3-5"] += 1
        elif age <= 10:
            age_buckets["6-10"] += 1
        elif age <= 15:
            age_buckets["11-15"] += 1
        elif age <= 20:
            age_buckets["16-20"] += 1
        else:
            age_buckets[">20"] += 1
    for bucket, n in age_buckets.items():
        assert n >= 1, f"age bucket {bucket} must have ≥1 row, got {n}"

    # Coverage 5 — ≥21 rows with RIDA > 200000 spanning ≥21 distinct
    # (MARKE, KOMERCINIS_PAV) pairs (REQ-7 has a 20-cap; we need 21+ to
    # prove the cap fires).
    high_mileage_rows = [r for r in rows if (_rida(r) or 0) > 200_000]
    assert len(high_mileage_rows) >= 21
    high_mileage_pairs = {
        (r["MARKE"].strip(), r["KOMERCINIS_PAV"].strip()) for r in high_mileage_rows
    }
    assert len(high_mileage_pairs) >= 21

    # Coverage 6 — REQ-2 distinctness: ≥1 row with GAMYBOS_METAI = 2010
    # AND PIRM_REG_DATA_LT = '2024-03-15' (proves prod-year vs first-LT-
    # reg-year are independent dimensions).
    distinctness = [
        r
        for r in rows
        if r["GAMYBOS_METAI"].strip() == "2010"
        and r["PIRM_REG_DATA_LT"].strip() == "2024-03-15"
    ]
    assert len(distinctness) >= 1

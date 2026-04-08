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

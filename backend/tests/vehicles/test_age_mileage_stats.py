"""Tests for ``dashboard-age-mileage`` (REQ-1..REQ-15).

This module is the single test entry-point for the
``dashboard-age-mileage`` spec. Tasks T01..T10 progressively grow it.

T01 — REQ-1 happy-path scaffold: assert the three shared constants
(``AGE_BUCKETS_ORDER``, ``MILEAGE_BUCKETS_ORDER``,
``HIGH_MILEAGE_THRESHOLD_KM``) are publicly importable from
``app.modules.vehicles.stats`` with the exact values the spec pins.

T04 — Backend: ``/stats/by-production-year`` + ``/stats/by-first-lt-reg-year``
populated + empty-DB tests. Pinned to ``snapshot_date=2026-01-01`` so the
30-year cap window is deterministic. Tests assert (a) byte-exact ordered
33-label sequence (oldest year first → ``>30 yrs`` → ``Unknown``), (b)
zero-count buckets are included, (c) REQ-2 distinctness — the row with
``GAMYBOS_METAI=2010`` and ``PIRM_REG_DATA_LT='2024-03-15'`` lands in
``"2010"`` for REQ-1 and in ``"2024"`` for REQ-2, and (d) empty-DB →
404 byte-exact ``{"detail": "no snapshots ingested yet"}``.

polish-data-quality T07 — production-year bucketing now uses the
derived expression ``snapshot_date.year - vehicle_age_years`` per
ADR-0028 (was raw ``GAMYBOS_METAI``). Tests on
``/stats/by-production-year`` were re-derived against the new rule
+ the 29-row T03 fixture refresh (LADA NIVA tier-3 row added).
Tests on ``/stats/by-first-lt-reg-year`` are UNCHANGED — that
helper still buckets on ``EXTRACT(YEAR FROM PIRM_REG_DATA_LT)``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

# Module-scope imports register the lookup + snapshot tables on
# ``Base.metadata`` BEFORE the ``async_test_engine`` fixture runs
# ``create_all`` (mirrors the sibling test_brand_model_stats.py harness).
from app.modules.auth.models import User
from app.modules.vehicles.models import (  # noqa: F401 — registers tables
    Apskritis,
    DaeStatusas,
    Degalai,
    DeguluRezimas,
    ElektrineTp,
    HibridinesTpKategorija,
    ImportLog,
    KategorijaKlase,
    PavaruDezesTipas,
    SpecKodas,
    UzbaigtumoPakopa,
    VairasDesineje,
    ValdGimDatInt,
    ValdTipas,
    VehicleSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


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


# ===========================================================================
# T04 — /stats/by-production-year + /stats/by-first-lt-reg-year (REQ-1, REQ-2).
# ===========================================================================
#
# Per spec REQ-1 / REQ-2 both endpoints return a stable 33-label sequence:
#
#   * 31 individual year buckets covering ``[snapshot_year - 30 ..
#     snapshot_year]`` in CHRONOLOGICAL order (oldest first).
#   * Then ``">30 yrs"`` rolling up rows older than the cap.
#   * Then ``"Unknown"`` for NULL ``GAMYBOS_METAI`` / NULL
#     ``PIRM_REG_DATA_LT`` rows respectively.
#
# Snapshot date pinned to ``2026-01-01`` so the 30-year cap window is
# ``[1996..2026]``. Fixture coverage (per T03 / polish-data-quality T07):
#
#   * REQ-1 (``/by-production-year``) buckets on the DERIVED expression
#     ``snapshot_year - vehicle_age_years`` per ADR-0028. The 3-tier
#     ``vehicle_age_years`` fallback resolves rows like JEEP WRANGLER
#     (NULL ``GAMYBOS_METAI``, ``PIRM_REG_DATA=2013-04-12``) to
#     ``vehicle_age_years=13`` → bucket ``"2013"`` (was ``"Unknown"``
#     under the pre-ADR-0028 raw-``GAMYBOS_METAI`` rule). LADA NIVA
#     (NULL ``GAMYBOS_METAI``, NULL ``PIRM_REG_DATA``,
#     ``PIRM_REG_DATA_LT=2018-08-15``) resolves to
#     ``vehicle_age_years=8`` → bucket ``"2018"``.
#   * 1990 row (ALFA ROMEO 159: ``GAMYBOS_METAI=1990`` → tier-1 →
#     ``vehicle_age_years=36``) → ``">30 yrs"`` for REQ-1.
#   * The new fixture has zero NULL-tier rows so REQ-1's ``"Unknown"``
#     bucket holds count=0.
#   * 1995 row (ALFA ROMEO 159 PIRM_REG_DATA_LT=1995-04-10) → ``">30 yrs"``
#     for REQ-2.
#   * Row 28 (PORSCHE CAYENNE: GAMYBOS_METAI=2010 AND
#     PIRM_REG_DATA_LT=2024-03-15) → REQ-2 distinctness assertion:
#     under the new derived rule its tier-1 ``vehicle_age_years=16``
#     still lands the row in ``"2010"`` bucket for REQ-1 (because the
#     derived year ``2026 - 16 = 2010`` matches the raw ``GAMYBOS_METAI``);
#     in ``"2024"`` bucket for REQ-2 (helper unchanged).

_API = "/api/v1"
_STATS_BY_PRODUCTION_YEAR = f"{_API}/vehicles/stats/by-production-year"
_STATS_BY_FIRST_LT_REG_YEAR = f"{_API}/vehicles/stats/by-first-lt-reg-year"
_STATS_BY_MILEAGE = f"{_API}/vehicles/stats/by-mileage"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-age-mileage-stats-user@example.com"
_TEST_PASSWORD = "Vehicles-AgeMileage-T04-Secret"

_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-age-mileage.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)
_SNAPSHOT_YEAR = 2026


# Byte-exact expected 33-label sequence — chronological (oldest first), then
# the ``">30 yrs"`` / ``"Unknown"`` overflow buckets per REQ-1 / REQ-2
# acceptance ("oldest individual year first up to ``snapshot_year``, then
# ``">30 yrs"`` last, then ``"Unknown"``").
_EXPECTED_YEAR_BUCKETS: tuple[str, ...] = tuple(
    [str(year) for year in range(_SNAPSHOT_YEAR - 30, _SNAPSHOT_YEAR + 1)]
    + [">30 yrs", "Unknown"]
)


# ---------------------------------------------------------------------------
# Shared httpx + login + ingest helpers — copied from the sibling
# test_brand_model_stats.py module (same pattern as every other
# integration-shaped test in this directory).
# ---------------------------------------------------------------------------


async def _seed_user(session: AsyncSession, *, email: str, password: str) -> User:
    """Seed a User directly via UserManager.create — no CLI."""
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=email, password=password))
    await session.commit()
    return user


def _build_client(session: AsyncSession) -> AsyncClient:
    """Build an httpx.AsyncClient bound to the FastAPI app over ASGITransport."""
    from app.core.db import get_db
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter

    async def _override_get_db():
        yield session

    async def _noop_rate_limit() -> None:
        return None

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[login_rate_limiter] = _noop_rate_limit

    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    )


@pytest_asyncio.fixture
async def http_client(async_db_session: AsyncSession):
    """Yield an httpx.AsyncClient wired to the app + the test DB session."""
    from app.main import app

    client = _build_client(async_db_session)
    try:
        yield client
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


async def _login(client: AsyncClient) -> None:
    """Log in as the seeded test user; raises if login does not 2xx."""
    response = await client.post(
        _LOGIN,
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )
    assert 200 <= response.status_code < 300, (
        f"login must succeed, got {response.status_code}: {response.text!r}"
    )
    assert client.cookies.get("autointel_session"), (
        "login must set autointel_session cookie"
    )


async def _ingest_fixture(session: AsyncSession) -> None:
    """Ingest the 28-row sample-age-mileage.csv fixture at 2026-01-01."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )


# ---------------------------------------------------------------------------
# REQ-1 — /stats/by-production-year populated tests.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_production_year_populated_returns_33_buckets_chronological(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — items list is byte-exactly the 33-label chronological sequence.

    Sequence: ``["1996", "1997", ..., "2026", ">30 yrs", "Unknown"]``. The
    byte-exact list comparison locks both label format and order — any
    drift in helper logic surfaces immediately.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert len(items) == 33, f"items must be exactly 33 entries; got {len(items)}"

    actual_buckets = [item["bucket"] for item in items]
    assert actual_buckets == list(_EXPECTED_YEAR_BUCKETS), (
        "production-year buckets must be 31 individual years (oldest first) "
        f'plus ">30 yrs" then "Unknown"; got {actual_buckets!r}'
    )


@pytest.mark.asyncio
async def test_stats_by_production_year_zero_count_buckets_included(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — buckets with ``count == 0`` ARE INCLUDED.

    The 29-row fixture only populates ~17 distinct in-window production
    years (under the ADR-0028 derived rule); the remaining ~14
    individual-year buckets MUST still be present with ``count = 0`` so
    the bar chart renders all 33 slots.

    polish-data-quality T07 — bucketing now uses the derived expression
    ``snapshot_year - vehicle_age_years`` (ADR-0028). The 3-tier
    ``vehicle_age_years`` fallback (``GAMYBOS_METAI`` → ``PIRM_REG_DATA``
    → ``PIRM_REG_DATA_LT``) resolves rows like JEEP WRANGLER (tier-2,
    PIRM_REG_DATA=2013-04-12) and LADA NIVA (tier-3, PIRM_REG_DATA_LT=
    2018-08-15) to non-NULL ``vehicle_age_years``, so they no longer
    collapse into ``"Unknown"`` — they instead populate ``"2013"``
    (JEEP) and ``"2018"`` (LADA NIVA) per the derived year.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    by_bucket = {item["bucket"]: item["count"] for item in body["items"]}

    # Per-bucket populations from the 29-row fixture (snapshot 2026)
    # derived under ADR-0028's ``snapshot_year - vehicle_age_years`` rule.
    # The 3-tier fallback resolves JEEP WRANGLER's PIRM_REG_DATA=2013-04-12
    # to ``vehicle_age_years=13`` → bucket "2013", and LADA NIVA's
    # PIRM_REG_DATA_LT=2018-08-15 to ``vehicle_age_years=8`` → bucket "2018".
    populated_years = {
        "2006": 1,  # OPEL ASTRA (tier-1, GAMYBOS_METAI=2006)
        "2007": 1,  # SUBARU FORESTER (tier-1, GAMYBOS_METAI=2007)
        "2008": 1,  # TOYOTA AVENSIS (tier-1, GAMYBOS_METAI=2008)
        "2009": 1,  # VOLVO V70 (tier-1, GAMYBOS_METAI=2009)
        "2010": 3,  # MERCEDES-BENZ E220 + FIAT DUCATO + PORSCHE CAYENNE
        "2011": 2,  # PEUGEOT 308 + SEAT LEON
        "2012": 2,  # VOLKSWAGEN PASSAT + MAZDA 6
        # JEEP WRANGLER joins SKODA OCTAVIA + CITROEN BERLINGO — its tier-2
        # PIRM_REG_DATA=2013-04-12 derives ``vehicle_age_years=13`` →
        # bucket "2013" (was "Unknown" under the pre-ADR-0028 rule).
        "2013": 3,  # SKODA OCTAVIA + CITROEN BERLINGO + JEEP WRANGLER
        "2014": 3,  # RENAULT MEGANE + NISSAN QASHQAI + MITSUBISHI LANCER
        "2015": 2,  # BMW 320 + HONDA CIVIC
        "2016": 1,  # KIA CEED
        "2017": 2,  # FORD FOCUS + SUZUKI SX4
        # LADA NIVA joins AUDI A4 + MINI COOPER — its tier-3
        # PIRM_REG_DATA_LT=2018-08-15 derives ``vehicle_age_years=8`` →
        # bucket "2018" (T03 fixture refresh, ADR-0028).
        "2018": 3,  # AUDI A4 + MINI COOPER + LADA NIVA
        "2019": 1,  # HYUNDAI I30
        "2022": 1,  # CHEVROLET CRUZE
        "2024": 1,  # DACIA SANDERO
    }
    for year, expected in populated_years.items():
        assert by_bucket[year] == expected, (
            f"production-year {year} expected {expected}, got {by_bucket[year]}"
        )

    # Zero-count in-window year buckets MUST still be present with count=0.
    for year_int in range(_SNAPSHOT_YEAR - 30, _SNAPSHOT_YEAR + 1):
        year = str(year_int)
        if year in populated_years:
            continue
        assert year in by_bucket, f"in-window year {year!r} missing from response"
        assert by_bucket[year] == 0, (
            f"unpopulated in-window year {year} must have count=0; got {by_bucket[year]}"
        )

    # Overflow buckets: ALFA ROMEO 159 GAMYBOS_METAI=1990 → tier-1 →
    # vehicle_age_years=36 → ``">30 yrs"``. Under ADR-0028 the fixture has
    # no NULL-``vehicle_age_years`` row (every row resolves through one of
    # the 3 fallback tiers), so the ``"Unknown"`` bucket carries count=0.
    assert by_bucket[">30 yrs"] == 1, (
        "ALFA ROMEO 159 (1990) must collapse into >30 yrs; "
        f"got count {by_bucket['>30 yrs']}"
    )
    assert by_bucket["Unknown"] == 0, (
        "no fixture row resolves to NULL vehicle_age_years under the "
        "ADR-0028 3-tier fallback; Unknown bucket count must be 0; "
        f"got {by_bucket['Unknown']}"
    )


@pytest.mark.asyncio
async def test_stats_by_production_year_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — empty-DB → 404 with byte-exact body."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-2 — /stats/by-first-lt-reg-year populated tests.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_first_lt_reg_year_populated_returns_33_buckets_chronological(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — items list is byte-exactly the same 33-label chronological
    sequence as REQ-1, but bucketing on ``EXTRACT(YEAR FROM
    PIRM_REG_DATA_LT)`` instead of ``GAMYBOS_METAI``.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FIRST_LT_REG_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert len(items) == 33, f"items must be exactly 33 entries; got {len(items)}"

    actual_buckets = [item["bucket"] for item in items]
    assert actual_buckets == list(_EXPECTED_YEAR_BUCKETS), (
        "first-LT-reg-year buckets must be 31 individual years (oldest first) "
        f'plus ">30 yrs" then "Unknown"; got {actual_buckets!r}'
    )


@pytest.mark.asyncio
async def test_stats_by_first_lt_reg_year_distinct_from_production_year(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — distinctness from REQ-1: a fixture row with
    ``GAMYBOS_METAI=2010`` AND ``PIRM_REG_DATA_LT='2024-03-15'`` lands in
    the ``"2010"`` bucket for REQ-1 and in the ``"2024"`` bucket for REQ-2.

    Asserted by inspecting the absolute counts: PORSCHE CAYENNE (row 28)
    contributes 1 to ``"2010"`` for production-year and 1 to ``"2024"``
    for first-LT-reg-year. Combined with the populated baseline:
    production-year ``"2010"`` carries 3 (MERCEDES-BENZ E220 + FIAT
    DUCATO + PORSCHE); first-LT-reg-year ``"2010"`` carries 2
    (MERCEDES-BENZ + FIAT — PORSCHE moved to ``"2024"``).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    prod = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    lt_reg = await http_client.get(_STATS_BY_FIRST_LT_REG_YEAR)
    assert prod.status_code == 200
    assert lt_reg.status_code == 200

    prod_by_bucket = {item["bucket"]: item["count"] for item in prod.json()["items"]}
    lt_reg_by_bucket = {item["bucket"]: item["count"] for item in lt_reg.json()["items"]}

    # PORSCHE CAYENNE moved buckets between the two endpoints — its
    # GAMYBOS_METAI=2010 vs PIRM_REG_DATA_LT='2024-03-15'.
    assert prod_by_bucket["2010"] == 3, (
        "production-year 2010 must include MERCEDES + FIAT + PORSCHE; "
        f"got {prod_by_bucket['2010']}"
    )
    assert lt_reg_by_bucket["2010"] == 2, (
        "first-LT-reg-year 2010 must include MERCEDES + FIAT only (PORSCHE "
        f"moved to 2024 by PIRM_REG_DATA_LT); got {lt_reg_by_bucket['2010']}"
    )
    assert lt_reg_by_bucket["2024"] == 2, (
        "first-LT-reg-year 2024 must include PORSCHE CAYENNE + DACIA "
        f"SANDERO; got {lt_reg_by_bucket['2024']}"
    )


@pytest.mark.asyncio
async def test_stats_by_first_lt_reg_year_zero_count_buckets_included(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — buckets with ``count == 0`` ARE INCLUDED.

    The fixture's PIRM_REG_DATA_LT distribution: 1995 (1, → >30 yrs),
    2006-2024 inclusive distributed across ~18 years, with several gaps.
    The remaining in-window-year buckets MUST be present with count=0.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FIRST_LT_REG_YEAR)
    assert response.status_code == 200
    body = response.json()
    by_bucket = {item["bucket"]: item["count"] for item in body["items"]}

    # Sanity: at least some in-window years with count=0 must exist
    # (e.g. 1996, 1997, 1998 are not in the fixture).
    zero_buckets = [
        year
        for year_int in range(_SNAPSHOT_YEAR - 30, _SNAPSHOT_YEAR + 1)
        for year in [str(year_int)]
        if by_bucket.get(year) == 0
    ]
    assert len(zero_buckets) >= 1, (
        "at least one in-window year bucket must have count=0; "
        f"all populated: {by_bucket!r}"
    )

    # ALFA ROMEO 159 PIRM_REG_DATA_LT=1995-04-10 → >30 yrs.
    assert by_bucket[">30 yrs"] == 1, (
        "ALFA ROMEO 159 (PIRM_REG_DATA_LT=1995-04-10) must collapse into "
        f">30 yrs; got count {by_bucket['>30 yrs']}"
    )
    # No fixture row has NULL PIRM_REG_DATA_LT → Unknown bucket = 0
    # (zero-count buckets are still INCLUDED).
    assert "Unknown" in by_bucket, "Unknown bucket must be present even when zero"
    assert by_bucket["Unknown"] == 0, (
        "no fixture row has NULL PIRM_REG_DATA_LT; Unknown count must be 0; "
        f"got {by_bucket['Unknown']}"
    )


@pytest.mark.asyncio
async def test_stats_by_first_lt_reg_year_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — empty-DB → 404 with byte-exact body."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FIRST_LT_REG_YEAR)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T05 — /stats/by-mileage (REQ-3).
# ===========================================================================
#
# REQ-3: items list MUST always be exactly 7 entries in the
# ``MILEAGE_BUCKETS_ORDER`` sequence — including zero-count buckets.
#
# Half-open km boundaries (per design.md):
#   <50k        = RIDA < 50000
#   50-100k     = 50000 <= RIDA < 100000
#   100-200k    = 100000 <= RIDA < 200000
#   200-300k    = 200000 <= RIDA < 300000
#   300-500k    = 300000 <= RIDA < 500000
#   >500k       = RIDA >= 500000
#   Unknown     = RIDA IS NULL
#
# Per-bucket reference distribution computed via stdlib over the 28-row
# ``sample-age-mileage.csv`` fixture (oracle, recomputed in the test from
# the fixture itself so any future fixture edit re-derives the expectation
# rather than drifting silently).


def _expected_mileage_counts_from_fixture() -> dict[str, int]:
    """Compute the per-bucket reference distribution by parsing the fixture.

    Pure-stdlib oracle — runs without a DB so the populated test asserts
    that the SQL helper's bucketing is byte-identical to a Python ``if/elif``
    over ``RIDA`` per the half-open km boundaries in design.md.
    """

    import csv

    counts: dict[str, int] = dict.fromkeys(MILEAGE_BUCKETS_ORDER, 0)
    with _FIXTURE_PATH.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            v = row["RIDA"].strip()
            rida: int | None = int(v) if v else None
            if rida is None:
                counts["Unknown"] += 1
            elif rida < 50_000:
                counts["<50k"] += 1
            elif rida < 100_000:
                counts["50-100k"] += 1
            elif rida < 200_000:
                counts["100-200k"] += 1
            elif rida < 300_000:
                counts["200-300k"] += 1
            elif rida < 500_000:
                counts["300-500k"] += 1
            else:
                counts[">500k"] += 1
    return counts


# Late import so the constant lives next to its consumers — same pattern as
# the T04 ``_EXPECTED_YEAR_BUCKETS`` literal above.
from app.modules.vehicles.stats import MILEAGE_BUCKETS_ORDER  # noqa: E402


@pytest.mark.asyncio
async def test_stats_by_mileage_populated_returns_7_buckets_in_order(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3 — items list is byte-exactly the 7-label sequence in
    ``MILEAGE_BUCKETS_ORDER`` order, including zero-count buckets, with
    per-bucket counts matching a Python-computed reference over the
    fixture.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_MILEAGE)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert len(items) == 7, f"items must be exactly 7 entries; got {len(items)}"

    # Byte-exact ordering: the 7 buckets MUST appear in
    # ``MILEAGE_BUCKETS_ORDER`` order even when some are zero-count.
    actual_buckets = [item["bucket"] for item in items]
    assert actual_buckets == list(MILEAGE_BUCKETS_ORDER), (
        f"mileage buckets must be in MILEAGE_BUCKETS_ORDER; got {actual_buckets!r}"
    )

    # Per-bucket counts match the stdlib oracle over the fixture.
    expected = _expected_mileage_counts_from_fixture()
    actual_by_bucket = {item["bucket"]: item["count"] for item in items}
    assert actual_by_bucket == expected, (
        f"per-bucket counts mismatch fixture oracle: expected {expected!r}, "
        f"got {actual_by_bucket!r}"
    )

    # Sanity: total across buckets must equal the 29 fixture rows
    # (T03 fixture refresh — LADA NIVA tier-3 row added).
    assert sum(item["count"] for item in items) == 29


@pytest.mark.asyncio
async def test_stats_by_mileage_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3 — empty-DB → 404 with byte-exact body (mirrors T04)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_MILEAGE)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-4 — /stats/age-mileage-matrix populated + empty-DB tests (T06).
# ---------------------------------------------------------------------------
#
# REQ-4 acceptance pins the matrix to ``len(items) == 42`` (= 7 age x 6
# mileage). The inner mileage axis is ``MILEAGE_BUCKETS_ORDER`` minus the
# trailing ``"Unknown"`` bucket — the spec's "7 x 6 = 42" arithmetic only
# closes when the ``"Unknown"`` mileage column is omitted from the wire
# payload. Outer loop = ``AGE_BUCKETS_ORDER`` (incl. ``"unknown"`` age row),
# inner loop = the 6 known mileage labels in their fixed order.

_STATS_AGE_MILEAGE_MATRIX = f"{_API}/vehicles/stats/age-mileage-matrix"

# 6-element inner axis = MILEAGE_BUCKETS_ORDER without the trailing
# ``"Unknown"`` so 7 age x 6 mileage = 42 (REQ-4 acceptance).
_MATRIX_MILEAGE_AXIS: tuple[str, ...] = (
    "<50k",
    "50-100k",
    "100-200k",
    "200-300k",
    "300-500k",
    ">500k",
)


@pytest.mark.asyncio
async def test_stats_age_mileage_matrix_populated_returns_42_cells(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 — items list is byte-exactly 42 cells covering the
    Cartesian product of ``AGE_BUCKETS_ORDER`` x 6 known mileage buckets,
    in stable outer=age / inner=mileage order, with sum(count) == fixture
    row count.
    """
    from app.modules.vehicles.stats import AGE_BUCKETS_ORDER

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_AGE_MILEAGE_MATRIX)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert len(items) == 42, (
        f"matrix must be exactly 42 cells (7 age x 6 mileage); got {len(items)}"
    )

    # Cartesian-product coverage — the 42 (age, mileage) tuples MUST be
    # exactly ``AGE_BUCKETS_ORDER x _MATRIX_MILEAGE_AXIS`` with no
    # duplicates and no extras (set comparison so order is checked
    # separately below).
    actual_pairs: set[tuple[str, str]] = {
        (item["age_bucket"], item["mileage_bucket"]) for item in items
    }
    expected_pairs: set[tuple[str, str]] = {
        (age, mileage) for age in AGE_BUCKETS_ORDER for mileage in _MATRIX_MILEAGE_AXIS
    }
    missing = expected_pairs - actual_pairs
    extra = actual_pairs - expected_pairs
    assert actual_pairs == expected_pairs, (
        f"matrix cells must cover full Cartesian product exactly once; "
        f"missing={missing!r}, extra={extra!r}"
    )

    # Stable ordering — outer loop = AGE_BUCKETS_ORDER, inner loop =
    # _MATRIX_MILEAGE_AXIS — so the first 6 items are all "<3 yrs",
    # the next 6 are all "3-5", etc.
    expected_sequence = [
        (age, mileage) for age in AGE_BUCKETS_ORDER for mileage in _MATRIX_MILEAGE_AXIS
    ]
    actual_sequence = [(item["age_bucket"], item["mileage_bucket"]) for item in items]
    assert actual_sequence == expected_sequence, (
        f"matrix order must be outer=AGE_BUCKETS_ORDER inner=_MATRIX_MILEAGE_AXIS; "
        f"got first 8 = {actual_sequence[:8]!r}"
    )

    # Sum of counts equals the fraction of fixture rows whose RIDA is NOT
    # NULL (Unknown mileage column is omitted from the matrix). Compute
    # the oracle from the fixture itself so future fixture edits re-derive
    # the expectation rather than drifting silently.
    expected_total = sum(
        1
        for count_bucket, count in _expected_mileage_counts_from_fixture().items()
        if count_bucket != "Unknown"
        for _ in range(count)
    )
    assert sum(item["count"] for item in items) == expected_total, (
        f"sum(count) must equal non-Unknown-mileage fixture rows = {expected_total}"
    )


@pytest.mark.asyncio
async def test_stats_age_mileage_matrix_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 — empty-DB → 404 with byte-exact body (mirrors T04 / T05)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_AGE_MILEAGE_MATRIX)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-5 — /stats/by-body-type populated + empty-DB tests (T07).
# ---------------------------------------------------------------------------
#
# Top-8 by count + a single ``"Other"`` rollup of the long tail + a final
# ``"Unknown"`` entry for rows with NULL ``KEB_PAVADINIMAS`` (only when its
# count > 0). Per T03 the fixture has ≥9 distinct body types so the
# ``"Other"`` rollup is exercised; the fixture has no NULL ``KEB_PAVADINIMAS``
# values so ``"Unknown"`` is OMITTED from the populated wire payload (REQ-5
# acceptance — "omit when zero").

_STATS_BY_BODY_TYPE = f"{_API}/vehicles/stats/by-body-type"


def _expected_body_type_counts_from_fixture() -> dict[str, int]:
    """Compute per-body-type counts by parsing the 28-row fixture.

    Pure-stdlib oracle — runs without a DB so the populated test asserts
    that the SQL helper's grouping on ``KEB_PAVADINIMAS`` is byte-identical
    to a Python ``Counter`` over the column.
    """

    import csv
    from collections import Counter

    counts: Counter[str] = Counter()
    with _FIXTURE_PATH.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            v = row["KEB_PAVADINIMAS"].strip()
            if v:
                counts[v] += 1
    return dict(counts)


@pytest.mark.asyncio
async def test_stats_by_body_type_populated_returns_top8_plus_other(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 — top-8 named buckets in count-desc order, then a single
    ``"Other"`` rollup of everything beyond the top 8. ``"Unknown"`` is
    OMITTED because the fixture has no NULL ``KEB_PAVADINIMAS`` rows.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_BODY_TYPE)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]

    # Fixture has 10 distinct body types, no NULLs → 8 named + 1 ``Other``
    # = 9 items total (no ``Unknown`` entry).
    assert len(items) == 9, f"expected 8 named + 1 Other (no Unknown); got {len(items)}"

    expected = _expected_body_type_counts_from_fixture()
    assert len(expected) >= 9, "fixture must have ≥9 distinct body types per T03"

    # First 8 items are the top-8 by count desc (using the actual
    # ``KEB_PAVADINIMAS`` string as the bucket label). Counts must be
    # monotonically non-increasing.
    named_items = items[:8]
    counts_in_order = [item["count"] for item in named_items]
    assert counts_in_order == sorted(counts_in_order, reverse=True), (
        f"first 8 items must be sorted by count desc; got {counts_in_order!r}"
    )

    # Bucket strings are pass-through ``KEB_PAVADINIMAS`` values (Lithuanian)
    # — every named bucket must come from the fixture's body-type set.
    fixture_body_types = set(expected)
    for item in named_items:
        assert item["bucket"] in fixture_body_types, (
            f"named bucket {item['bucket']!r} must come from fixture KEB_PAVADINIMAS set"
        )
        assert item["count"] == expected[item["bucket"]], (
            f"bucket {item['bucket']!r}: expected {expected[item['bucket']]}, "
            f"got {item['count']}"
        )

    # 9th item is the ``Other`` rollup — sum of every body type NOT in the
    # top-8 named list.
    other = items[8]
    assert other["bucket"] == "Other", f"9th item must be the Other rollup; got {other!r}"
    named_buckets = {item["bucket"] for item in named_items}
    expected_other_count = sum(
        count for bucket, count in expected.items() if bucket not in named_buckets
    )
    assert other["count"] == expected_other_count, (
        f"Other count must sum the long tail ({expected_other_count}); "
        f"got {other['count']}"
    )

    # ``Unknown`` is OMITTED — fixture has no NULL ``KEB_PAVADINIMAS`` rows
    # so the bucket count is zero and REQ-5 says "omit when zero".
    assert all(item["bucket"] != "Unknown" for item in items), (
        "Unknown must be OMITTED when its count is zero (REQ-5 acceptance)"
    )

    # Sanity: named + Other counts must equal the 29 fixture rows (no
    # NULL body types in the fixture; T03 added LADA NIVA with
    # ``KEB_PAVADINIMAS=Visureigis``).
    assert sum(item["count"] for item in items) == 29


@pytest.mark.asyncio
async def test_stats_by_body_type_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 — empty-DB → 404 with byte-exact body (mirrors T04 / T05 / T06)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_BODY_TYPE)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# T08 — ``/stats/avg-mileage-by-age`` populated + empty-DB tests (REQ-6).
# ---------------------------------------------------------------------------
#
# The populated test asserts:
#   * 7 items in :data:`AGE_BUCKETS_ORDER` order, INCLUDING zero-count
#     buckets (``avg_rida_km=None``, ``count_with_rida=0``).
#   * Each ``avg_rida_km`` matches a Python-computed reference (mean over
#     non-NULL ``RIDA`` rows in that bucket — fixture rows where ``RIDA``
#     is NULL are excluded from the mean and from ``count_with_rida``,
#     mirroring SQL ``AVG(RIDA)`` / ``COUNT(RIDA)`` semantics).
#   * ``count_with_rida`` is the number of contributing rows.
#   * ``avg_rida_km`` is ``None`` when ``count_with_rida == 0``.
#
# Age derivation mirrors :func:`services.derive_age_metrics` exactly:
# tier 1 = ``GAMYBOS_METAI``, tier 2 = ``PIRM_REG_DATA``, tier 3 =
# ``PIRM_REG_DATA_LT``, else NULL → ``"unknown"`` bucket. Snapshot pinned
# to 2026-01-01 so ``snapshot.year - source_year`` is deterministic.

_STATS_AVG_MILEAGE_BY_AGE = f"{_API}/vehicles/stats/avg-mileage-by-age"


def _expected_avg_mileage_by_age_from_fixture() -> dict[str, tuple[float | None, int]]:
    """Compute per-age-bucket ``(avg_rida_km, count_with_rida)`` from the fixture.

    Pure-stdlib oracle — runs without a DB so the populated test asserts
    that the SQL helper's ``AVG(RIDA) / COUNT(RIDA) GROUP BY age_bucket``
    is byte-identical to a Python mean+count over the column. Mirrors
    :func:`app.modules.vehicles.services.derive_age_metrics` for the age
    fallback ladder so the oracle stays in lockstep with the ingestion
    code path.
    """

    import csv
    from collections import defaultdict

    snap_year = _SNAPSHOT_YEAR

    def _bucket(age: int | None) -> str:
        if age is None:
            return "unknown"
        if age < 3:
            return "<3 yrs"
        if age <= 5:
            return "3-5"
        if age <= 10:
            return "6-10"
        if age <= 15:
            return "11-15"
        if age <= 20:
            return "16-20"
        return ">20"

    ridas: dict[str, list[int]] = defaultdict(list)
    # Pre-seed every bucket so zero-count buckets show up in the oracle
    # with an empty list (the populated assertion requires ALL 7 bucket
    # keys to be present).
    from app.modules.vehicles.stats import AGE_BUCKETS_ORDER

    for label in AGE_BUCKETS_ORDER:
        ridas[label] = []

    with _FIXTURE_PATH.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            gm = row["GAMYBOS_METAI"].strip()
            pr = row["PIRM_REG_DATA"].strip()
            prl = row["PIRM_REG_DATA_LT"].strip()
            if gm:
                age: int | None = snap_year - int(gm)
            elif pr:
                age = snap_year - int(pr.split("-")[0])
            elif prl:
                age = snap_year - int(prl.split("-")[0])
            else:
                age = None
            rida = row["RIDA"].strip()
            if rida:
                ridas[_bucket(age)].append(int(rida))

    out: dict[str, tuple[float | None, int]] = {}
    for label, values in ridas.items():
        if values:
            out[label] = (sum(values) / len(values), len(values))
        else:
            out[label] = (None, 0)
    return out


@pytest.mark.asyncio
async def test_stats_avg_mileage_by_age_populated_returns_7_buckets_with_avg(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6 — 7 items in :data:`AGE_BUCKETS_ORDER` order; each
    ``avg_rida_km`` matches a Python-computed mean over non-NULL ``RIDA``
    rows in that bucket; ``count_with_rida`` matches the contributing-row
    count; ``avg_rida_km`` is ``None`` for zero-count buckets.
    """
    from app.modules.vehicles.stats import AGE_BUCKETS_ORDER

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_AVG_MILEAGE_BY_AGE)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]

    # Exactly 7 items in fixed AGE_BUCKETS_ORDER (REQ-6 — zero-count
    # buckets are INCLUDED).
    assert len(items) == 7, f"expected 7 items in AGE_BUCKETS_ORDER; got {len(items)}"
    assert tuple(item["age_bucket"] for item in items) == AGE_BUCKETS_ORDER

    expected = _expected_avg_mileage_by_age_from_fixture()
    for item in items:
        bucket = item["age_bucket"]
        exp_avg, exp_count = expected[bucket]
        assert item["count_with_rida"] == exp_count, (
            f"{bucket}: count_with_rida expected {exp_count}, "
            f"got {item['count_with_rida']}"
        )
        if exp_avg is None:
            assert item["avg_rida_km"] is None, (
                f"{bucket}: avg_rida_km must be None when count_with_rida=0; "
                f"got {item['avg_rida_km']!r}"
            )
            assert item["count_with_rida"] == 0
        else:
            assert item["avg_rida_km"] is not None
            assert item["avg_rida_km"] == pytest.approx(exp_avg), (
                f"{bucket}: avg_rida_km expected {exp_avg}, got {item['avg_rida_km']}"
            )

    # Sanity: sum of count_with_rida across buckets equals the number of
    # fixture rows with non-NULL RIDA (the fixture has exactly one NULL
    # RIDA row — MITSUBISHI LANCER, row 25 — so 27 contribute).
    assert sum(item["count_with_rida"] for item in items) == 27, (
        "sum(count_with_rida) must equal fixture rows with non-NULL RIDA = 27"
    )


@pytest.mark.asyncio
async def test_stats_avg_mileage_by_age_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6 — empty-DB → 404 with byte-exact body (mirrors T04..T07)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_AVG_MILEAGE_BY_AGE)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# T09 — ``/stats/high-mileage-segments`` populated + empty-DB tests (REQ-7).
# ---------------------------------------------------------------------------
#
# The populated test asserts:
#   * ``len(items) == 20`` exactly — fixture has 21 qualifying ``(MARKE,
#     KOMERCINIS_PAV)`` pairs (rows 2..22) per T03 coverage 5, and the
#     LIMIT-20 cap drops the alphabetically-last pair (``VOLVO`` /
#     ``V70``).
#   * Sort order: ``count_high_mileage`` desc, tie-break ``marke`` asc,
#     then ``komercinis_pav`` asc. Every fixture pair is unique so each
#     ``count_high_mileage == 1`` and the entire 20-item slice is
#     determined by the ``(marke, komercinis_pav)`` ascending tie-break.
#   * Rows with ``RIDA <= 200_000`` are EXCLUDED from the aggregate (see
#     fixture rows 23 DACIA SANDERO 10k, 24 CHEVROLET CRUZE 75k, 25
#     SUZUKI SX4 150k, 26 MITSUBISHI LANCER NULL, 27 JEEP WRANGLER 180k,
#     28 ALFA ROMEO 159 30k, 29 PORSCHE CAYENNE 120k — all 7 must be
#     absent from the response).
#   * ``avg_rida_km`` and ``avg_age_years`` are computed within the
#     filtered subset only — for fixture's unique pairs each segment has
#     a single contributing row so ``avg_rida_km == that_row.RIDA`` and
#     ``avg_age_years == snapshot_year - GAMYBOS_METAI``.
#   * ``avg_age_years`` is ``None`` when every contributing row has NULL
#     ``vehicle_age_years``. The fixture has no high-mileage NULL-age
#     row by construction, so we additionally assert that the
#     SQL-level guard exists by spot-checking that every returned row
#     has a non-NULL ``avg_age_years`` (every high-mileage fixture row
#     has a non-NULL ``GAMYBOS_METAI``).

_STATS_HIGH_MILEAGE_SEGMENTS = f"{_API}/vehicles/stats/high-mileage-segments"

# Fixture-derived expected top-20 sequence (REQ-7). Each tuple is
# ``(marke, komercinis_pav, rida_km, gamybos_metai)`` — ordered by
# ``marke`` asc then ``komercinis_pav`` asc (count is uniformly 1 since
# every fixture pair is unique). VOLVO V70 is the 21st entry and gets
# dropped by the LIMIT-20 cap.
_EXPECTED_TOP_20: tuple[tuple[str, str, int, int], ...] = (
    ("AUDI", "A4", 250_000, 2018),
    ("BMW", "320", 280_000, 2015),
    ("CITROEN", "BERLINGO", 285_000, 2013),
    ("FIAT", "DUCATO", 305_000, 2010),
    ("FORD", "FOCUS", 240_000, 2017),
    ("HONDA", "CIVIC", 250_000, 2015),
    ("HYUNDAI", "I30", 220_000, 2019),
    ("KIA", "CEED", 230_000, 2016),
    ("MAZDA", "6", 330_000, 2012),
    ("MERCEDES-BENZ", "E220", 350_000, 2010),
    ("MINI", "COOPER", 215_000, 2018),
    ("NISSAN", "QASHQAI", 260_000, 2014),
    ("OPEL", "ASTRA", 410_000, 2006),
    ("PEUGEOT", "308", 290_000, 2011),
    ("RENAULT", "MEGANE", 270_000, 2014),
    ("SEAT", "LEON", 360_000, 2011),
    ("SKODA", "OCTAVIA", 310_000, 2013),
    ("SUBARU", "FORESTER", 540_000, 2007),
    ("TOYOTA", "AVENSIS", 380_000, 2008),
    ("VOLKSWAGEN", "PASSAT", 320_000, 2012),
)


@pytest.mark.asyncio
async def test_stats_high_mileage_segments_populated_returns_top_20(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7 — top-20 ``(marke, komercinis_pav)`` segments by
    ``count_high_mileage`` desc, tie-broken by ``marke`` asc and then
    ``komercinis_pav`` asc; rows with ``RIDA <= 200_000`` are excluded;
    ``avg_rida_km`` / ``avg_age_years`` are computed within the filtered
    subset only.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_HIGH_MILEAGE_SEGMENTS)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]

    # REQ-7 — fixture has 21 qualifying segments; LIMIT-20 cap drops
    # the alphabetically-last entry (``VOLVO`` / ``V70``).
    assert len(items) == 20, f"expected exactly 20 items, got {len(items)}"

    # Spot-check the LIMIT-20 cut: VOLVO V70 must NOT appear in the
    # response even though its RIDA (510_000) qualifies — sort by
    # ``marke`` asc places it at position 21, which the LIMIT drops.
    pairs = [(item["marke"], item["komercinis_pav"]) for item in items]
    assert ("VOLVO", "V70") not in pairs

    # Spot-check exclusions: every row with ``RIDA <= 200_000`` (or NULL
    # RIDA) is absent from the response.
    excluded_pairs = {
        ("DACIA", "SANDERO"),
        ("CHEVROLET", "CRUZE"),
        ("SUZUKI", "SX4"),
        ("MITSUBISHI", "LANCER"),
        ("JEEP", "WRANGLER"),
        ("ALFA ROMEO", "159"),
        ("PORSCHE", "CAYENNE"),
    }
    for excluded in excluded_pairs:
        assert excluded not in pairs, (
            f"{excluded} has RIDA <= 200_000 (or NULL) and must be excluded"
        )

    # Byte-exact ordered top-20 — sort = count desc, marke asc,
    # komercinis_pav asc. With every fixture pair unique each
    # count_high_mileage = 1, so the order is fully determined by the
    # (marke, komercinis_pav) ascending tie-break.
    for i, (item, exp) in enumerate(zip(items, _EXPECTED_TOP_20, strict=True)):
        exp_marke, exp_kpav, exp_rida, exp_gm = exp
        assert item["marke"] == exp_marke, (
            f"position {i}: marke expected {exp_marke!r}, got {item['marke']!r}"
        )
        assert item["komercinis_pav"] == exp_kpav, (
            f"position {i}: komercinis_pav expected {exp_kpav!r}, "
            f"got {item['komercinis_pav']!r}"
        )
        assert item["count_high_mileage"] == 1, (
            f"{exp_marke}/{exp_kpav}: each fixture pair is unique; "
            f"expected count_high_mileage=1, got {item['count_high_mileage']}"
        )
        # avg_rida_km is computed within the filtered subset; with one
        # contributing row per pair it equals that row's RIDA.
        assert item["avg_rida_km"] == pytest.approx(float(exp_rida)), (
            f"{exp_marke}/{exp_kpav}: avg_rida_km expected {exp_rida}, "
            f"got {item['avg_rida_km']}"
        )
        # avg_age_years = snapshot_year (2026) - GAMYBOS_METAI; every
        # fixture high-mileage row has a non-NULL GAMYBOS_METAI so
        # avg_age_years must be non-None for all 20 rows (this also
        # covers the SQL-level "ignore NULL" contract — if avg_age_years
        # were computed via a count-aware expression instead of
        # AVG(vehicle_age_years), zero-NULL inputs would still produce
        # the right result).
        expected_age = float(_SNAPSHOT_YEAR - exp_gm)
        assert item["avg_age_years"] is not None, (
            f"{exp_marke}/{exp_kpav}: avg_age_years must be non-None when "
            f"every contributing row has a known GAMYBOS_METAI"
        )
        assert item["avg_age_years"] == pytest.approx(expected_age), (
            f"{exp_marke}/{exp_kpav}: avg_age_years expected {expected_age}, "
            f"got {item['avg_age_years']}"
        )


@pytest.mark.asyncio
async def test_stats_high_mileage_segments_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7 — empty-DB → 404 with byte-exact body (mirrors T04..T08)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_HIGH_MILEAGE_SEGMENTS)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T10 — Empty-DB-404 matrix for all 7 endpoints (REQ-1..REQ-7).
# ===========================================================================
#
# Parametrized regression-guard: a single test that hits each of the 7
# stats endpoints against a clean DB (no ``import_log`` rows) and asserts
# the byte-exact 404 contract pinned by the spec.  Each of T04..T09 ships
# its own empty-DB test that targets one endpoint individually; this
# matrix collapses the 7 endpoints into a single parametrized sweep so a
# future regression on any single endpoint can't slip past the gate just
# because someone forgot to update the per-task test.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoint",
    [
        _STATS_BY_PRODUCTION_YEAR,
        _STATS_BY_FIRST_LT_REG_YEAR,
        _STATS_BY_MILEAGE,
        _STATS_AGE_MILEAGE_MATRIX,
        _STATS_BY_BODY_TYPE,
        _STATS_AVG_MILEAGE_BY_AGE,
        _STATS_HIGH_MILEAGE_SEGMENTS,
    ],
    ids=[
        "by-production-year",
        "by-first-lt-reg-year",
        "by-mileage",
        "age-mileage-matrix",
        "by-body-type",
        "avg-mileage-by-age",
        "high-mileage-segments",
    ],
)
async def test_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    endpoint: str,
) -> None:
    """REQ-1..REQ-7 — every stats endpoint returns the same 404 body when
    no ``import_log`` rows exist.

    Byte-exact assertion on ``{"detail": "no snapshots ingested yet"}``
    so any drift in error wording (singular/plural, capitalization,
    punctuation) trips this matrix immediately.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(endpoint)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}

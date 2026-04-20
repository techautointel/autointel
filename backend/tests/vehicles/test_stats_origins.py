"""Tests for ``dashboard-import-origins`` (REQ-1..REQ-7).

This module is the single test entry-point for the
``dashboard-import-origins`` spec. Tasks T01..T08 progressively grow it.

T01 — schema-import smoke. Asserts the 13 new Pydantic shapes added to
``app.modules.vehicles.schemas`` for the 6 stats endpoints round-trip
through ``model_dump()`` with representative payloads. No routes /
services exercised yet — those land starting at T03.

T03 — REQ-1: ``GET /api/v1/vehicles/stats/by-origin``. Populated +
empty-DB-404 + explicit-non-existent-snapshot integration tests pinned
to ``snapshot_date=2026-01-01`` against the hand-rolled
``sample-origins.csv`` fixture (T01).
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
# ``create_all`` (mirrors the sibling test_age_mileage_stats.py harness).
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

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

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


# ===========================================================================
# T03 — /stats/by-origin (REQ-1) populated + empty-DB + non-existent-date.
# ===========================================================================
#
# The hand-rolled ``sample-origins.csv`` fixture (refreshed by polish-data-
# quality T02 to exercise ADR-0025 buckets) has 23 rows pinned to
# ``snapshot_date=2026-01-01`` and covers 18 distinct named ``KILMES_SALIS``
# codes (DEU=2, LTU=2, the other 16 singletons) plus 3 rows with empty
# ``KILMES_SALIS``. The top-15 + ``Other`` + ``Unknown`` rollup therefore
# splits as:
#
#   * Top-15 named buckets sum to 17 rows (DEU=2 + LTU=2 + 13 singletons).
#   * ``Other`` aggregates the remaining 3 named singletons → count=3.
#   * ``Unknown`` aggregates the 3 empty-``KILMES_SALIS`` rows → count=3.
#
# Total: 17 + 3 + 3 = 23, matching the fixture row count.

_API = "/api/v1"
_STATS_BY_ORIGIN = f"{_API}/vehicles/stats/by-origin"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-import-origins-stats-user@example.com"
_TEST_PASSWORD = "Vehicles-ImportOrigins-T03-Secret"

_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-origins.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)
_NON_EXISTENT_SNAPSHOT = date(2099, 12, 31)


# ---------------------------------------------------------------------------
# Shared httpx + login + ingest helpers — copied from the sibling
# test_age_mileage_stats.py module (same pattern as every integration-shaped
# test in this directory).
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
    """Ingest the 23-row sample-origins.csv fixture at 2026-01-01."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )


# ---------------------------------------------------------------------------
# REQ-1 — populated test.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_origin_populated_top15_plus_other_plus_unknown(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — top-15 named buckets sorted by count desc, then ``Other``,
    then ``Unknown``; the items list sums to the fixture row count.

    The refreshed ``sample-origins.csv`` fixture (polish-data-quality T02)
    has 18 distinct named ``KILMES_SALIS`` codes (DEU=2, LTU=2, the other
    16 each =1) plus 3 rows with empty ``KILMES_SALIS``. Expected
    response:

    * 15 named items (DEU first with count=2 — code-asc tiebreak vs.
      LTU=2, then LTU=2, then 13 singletons in tie-broken sort order).
    * One ``Other`` item with count=3 (the 3 named codes that fell
      outside the top-15).
    * One ``Unknown`` item with count=3 (the rows with empty
      ``KILMES_SALIS``).
    * Sum of all counts == 23 (the fixture row count).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_ORIGIN)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]

    # Length: 15 named + Other + Unknown == 17.
    assert len(items) == 17, (
        f"expected 15 named + Other + Unknown == 17 items; got {len(items)}"
    )

    codes = [item["kilmes_salis_code"] for item in items]

    # ``Other`` and ``Unknown`` must be the LAST two entries (in that
    # order — Other before Unknown).
    assert codes[-2] == "Other", f"second-to-last item must be Other; got {codes[-2]!r}"
    assert codes[-1] == "Unknown", f"last item must be Unknown; got {codes[-1]!r}"

    # The 15 named codes precede Other; ``DEU`` (count=2) sorts first by
    # code asc tiebreak vs. LTU (count=2).
    assert codes[0] == "DEU", f"top-1 code must be DEU; got {codes[0]!r}"
    assert items[0]["count"] == 2
    assert codes[1] == "LTU", f"top-2 code must be LTU; got {codes[1]!r}"
    assert items[1]["count"] == 2

    # ≥17 distinct origins exercised across the response (15 named codes
    # in items + Other + Unknown = 17 distinct buckets, but Other rolls
    # up 3 codes so 18 distinct named codes were seen by the SQL).
    distinct_codes = set(codes)
    assert len(distinct_codes) >= 17

    # Other rolls up the 3 named codes that fell outside the top-15.
    other = next(item for item in items if item["kilmes_salis_code"] == "Other")
    assert other["count"] == 3, f"Other must roll up 3 rows; got {other['count']}"

    # Unknown captures the 3 empty-KILMES_SALIS rows (OPEL ASTRA,
    # RENAULT CLIO, TOYOTA COROLLA per the refreshed fixture).
    unknown = next(item for item in items if item["kilmes_salis_code"] == "Unknown")
    assert unknown["count"] == 3, f"Unknown must be 3; got {unknown['count']}"

    # Total counts sum to the fixture row count (23).
    total = sum(item["count"] for item in items)
    assert total == 23, f"sum of counts must equal fixture row count 23; got {total}"

    # Top-15 named items are sorted by count desc — DEU=2 + LTU=2 lead,
    # every other top-15 entry has count==1.
    top_15_named = items[:15]
    counts = [item["count"] for item in top_15_named]
    assert counts == sorted(counts, reverse=True), (
        f"top-15 named items must be sorted by count desc; got {counts}"
    )


# ---------------------------------------------------------------------------
# REQ-1 — empty-DB-404 test.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_origin_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — empty-DB → 404 with byte-exact body.

    When no successful imports exist AND no explicit ``snapshot_date`` is
    supplied, the route must 404 with the project-standard byte-exact
    body ``{"detail": "no snapshots ingested yet"}`` (matches the
    fleet-overview-dashboard / dashboard-age-mileage 404 contract).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_ORIGIN)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-1 — explicit non-existent snapshot_date returns 200 with empty items.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_origin_non_existent_snapshot_returns_empty_items(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — explicit non-existent ``snapshot_date`` → 200 + empty items.

    ``resolve_snapshot_date`` passes an explicit date through verbatim
    without validating its existence. When the supplied date has zero
    matching rows in ``vehicle_snapshots``, the GROUP BY returns no rows
    and the rollup yields an empty ``items`` list (no Other, no Unknown).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        _STATS_BY_ORIGIN,
        params={"snapshot_date": _NON_EXISTENT_SNAPSHOT.isoformat()},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == _NON_EXISTENT_SNAPSHOT.isoformat()
    assert body["items"] == []


# ===========================================================================
# T04 — /stats/origin-by-year (REQ-2) populated + empty-DB.
# ===========================================================================
#
# The refreshed ``sample-origins.csv`` fixture (polish-data-quality T02) has
# 22 of 23 rows with non-null ``PIRM_REG_DATA_LT`` (the 23rd — NISSAN
# QASHQAI — has empty ``PIRM_REG_DATA_LT`` and is excluded from the year
# breakdown AND from the top-5 picker, which restricts on
# ``pirm_reg_data_lt IS NOT NULL``). With ``snapshot_date=2026-01-01`` the
# inclusive 20-year window is ``[2006, 2026]`` (21 entries) — every
# remaining fixture row falls inside the window. Per-row breakdown by year:
#
#   * 2008: JPN=1            -> Other: 1
#   * 2009: SWE=1            -> Other: 1
#   * 2010: LTU=1            -> Other: 1 (LTU not in top-5)
#   * 2011: ""=1 (empty)     -> Other: 1 (NULL/empty rolls into Other)
#   * 2013: CAN=1, POL=1     -> CAN: 1, Other: 1
#   * 2014: ITA=1, NOR=1     -> Other: 2
#   * 2015: DEU=1            -> DEU: 1
#   * 2017: DEU=1, ""=1      -> DEU: 1, Other: 1 (RENAULT empty-origin)
#   * 2018: GBR=1            -> Other: 1
#   * 2019: KOR=1            -> Other: 1
#   * 2021: ""=1 (empty)     -> Other: 1 (TOYOTA COROLLA empty-origin)
#   * 2024: AUS=1, CHE=1, CZE=1, ESP=1, FRA=1, NLD=1, ROU=1, USA=1
#                            -> AUS: 1, CHE: 1, CZE: 1, Other: 5
#
# Top-5 picker (NULL/empty KILMES_SALIS excluded AND NULL pirm_reg_data_lt
# excluded — so the NISSAN LTU passthrough row is filtered out and LTU has
# count=1 in this picker, not count=2): DEU=2 wins outright; ties at 1
# broken by code asc → AUS, CAN, CHE, CZE → top-5 = ["DEU", "AUS", "CAN",
# "CHE", "CZE"]. Years not enumerated above are zero-count buckets that
# must still be padded to the full top-5+Other key set.

_STATS_ORIGIN_BY_YEAR = f"{_API}/vehicles/stats/origin-by-year"

# Top-5 origins over the 20-year window for the fixture, in pinned order.
_FIXTURE_TOP5: list[str] = ["DEU", "AUS", "CAN", "CHE", "CZE"]

# Map of year -> per-bucket counts for the fixture; every year in
# ``[2006, 2026]`` not listed below must pad to all-zero.
_FIXTURE_YEAR_COUNTS: dict[int, dict[str, int]] = {
    2008: {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 1},
    2009: {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 1},
    2010: {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 1},
    2011: {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 1},
    2013: {"DEU": 0, "AUS": 0, "CAN": 1, "CHE": 0, "CZE": 0, "Other": 1},
    2014: {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 2},
    2015: {"DEU": 1, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 0},
    2017: {"DEU": 1, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 1},
    2018: {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 1},
    2019: {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 1},
    2021: {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 1},
    2024: {"DEU": 0, "AUS": 1, "CAN": 0, "CHE": 1, "CZE": 1, "Other": 5},
}


@pytest.mark.asyncio
async def test_stats_origin_by_year_populated_padded_window_and_top5_plus_other(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — all 21 year buckets present, every bucket carries the
    full top-5 + ``Other`` key set, per-year totals match the fixture.

    The 20-year window is ``[snapshot_year - 20, snapshot_year]`` = ``[2006,
    2026]`` (21 entries). Years where the fixture has no rows (e.g. 2007,
    2012, 2016, 2020, 2022, 2023, 2025, 2026) must still appear as zero-
    count rows so the stacked-area renders a stable x-axis. Origins outside
    the top-5 (including the empty-``KILMES_SALIS`` rows) all roll into
    ``Other``. The single fixture row with empty ``PIRM_REG_DATA_LT``
    (NISSAN QASHQAI) is excluded entirely (no year bucket).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BY_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["top_origins"] == _FIXTURE_TOP5

    items = body["items"]

    # 21-year window present even though the fixture only has rows in
    # ~10 distinct years (REQ-2 padding contract).
    assert len(items) == 21, (
        f"window must be exactly 21 entries (2006..2026); got {len(items)}"
    )

    # Years are ascending and span [2006, 2026] inclusive.
    years = [item["year"] for item in items]
    assert years == list(range(2006, 2027)), (
        f"years must be [2006..2026] ascending; got {years}"
    )

    # Stable key set across every year bucket = 5 top codes + ``Other``.
    expected_keys = {"DEU", "AUS", "CAN", "CHE", "CZE", "Other"}
    for item in items:
        assert set(item["counts"].keys()) == expected_keys, (
            f"year {item['year']} key set mismatch: {sorted(item['counts'].keys())}"
        )

    # Per-year totals match the fixture for known years; zero-count years
    # carry an all-zero counts mapping.
    by_year = {item["year"]: item["counts"] for item in items}
    for year, expected in _FIXTURE_YEAR_COUNTS.items():
        assert by_year[year] == expected, (
            f"year {year}: expected {expected}, got {by_year[year]}"
        )
    zero_years = set(range(2006, 2027)) - _FIXTURE_YEAR_COUNTS.keys()
    zero_cell = {"DEU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "CZE": 0, "Other": 0}
    for year in zero_years:
        assert by_year[year] == zero_cell, (
            f"year {year} must be all-zero; got {by_year[year]}"
        )

    # Sum across all year buckets equals the fixture row count minus the
    # NISSAN QASHQAI row excluded for empty PIRM_REG_DATA_LT (23 - 1 = 22).
    total = sum(sum(item["counts"].values()) for item in items)
    assert total == 22, f"sum of all per-year counts must equal 22; got {total}"


@pytest.mark.asyncio
async def test_stats_origin_by_year_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — empty-DB → 404 with byte-exact body."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BY_YEAR)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T05 — /stats/origin-by-county (REQ-3) populated + empty-DB.
# ===========================================================================
#
# Top-10 picker over the refreshed fixture (count desc, code asc tie-break):
# DEU=2 + LTU=2 win at count=2; the remaining 16 named singletons + 3 empty
# rows tie at count=1, so the 8 alphabetically earliest singletons fill the
# top-10 -> {DEU, LTU, AUS, CAN, CHE, CZE, ESP, FRA, GBR, ITA}. The test
# pins the SET of top-10 codes; the order is not load-bearing for REQ-3.
#
# Counties present in the fixture: VIL (12 rows), KAU (9 rows), KLA (2 rows).
# The (county, top-origin) cells with count > 0 are:
#   VIL: DEU=1, LTU=2, FRA=1, CHE=1, CAN=1, AUS=1   (6 distinct cells)
#   KAU: DEU=1, ITA=1, CZE=1                        (3 cells)
#   KLA: ESP=1, GBR=1                               (2 cells)
# Total non-zero cells in the top-10: 11.
#
# Origins outside the top-10 (JPN, NLD, POL, ROU, SWE, USA, KOR, NOR,
# empty) MUST be absent from ``items`` per REQ-3 — the heatmap drops the
# long tail entirely (no ``Other`` column, unlike REQ-1 / REQ-2).

_STATS_ORIGIN_BY_COUNTY = f"{_API}/vehicles/stats/origin-by-county"

_FIXTURE_TOP10: frozenset[str] = frozenset(
    {"DEU", "LTU", "AUS", "CAN", "CHE", "CZE", "ESP", "FRA", "GBR", "ITA"}
)

_FIXTURE_NON_TOP10: frozenset[str] = frozenset(
    {"JPN", "NLD", "POL", "ROU", "SWE", "USA", "KOR", "NOR", ""}
)

_FIXTURE_COUNTY_CELLS: dict[tuple[str, str], int] = {
    ("VIL", "DEU"): 1,
    ("VIL", "LTU"): 2,
    ("VIL", "FRA"): 1,
    ("VIL", "CHE"): 1,
    ("VIL", "CAN"): 1,
    ("VIL", "AUS"): 1,
    ("KAU", "DEU"): 1,
    ("KAU", "ITA"): 1,
    ("KAU", "CZE"): 1,
    ("KLA", "ESP"): 1,
    ("KLA", "GBR"): 1,
}

_FIXTURE_COUNTIES: frozenset[str] = frozenset({"VIL", "KAU", "KLA"})


@pytest.mark.asyncio
async def test_stats_origin_by_county_populated_top10_x_county_cells(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3 — top-10 origins x counties heatmap with non-zero cells.

    Asserts:

    * Each fixture (county, top-origin) cell appears with the expected
      count (cells with count == 0 may legitimately be omitted — the
      frontend treats absence as zero per REQ-3).
    * Origins outside the top-10 (JPN, NLD, POL, ROU, SWE, USA, KOR,
      NOR, empty) are absent from ``items``.
    * ``top_origins`` lists exactly the top-10 set (membership check;
      ordering is not load-bearing for the heatmap).
    * ``counties`` lists exactly the 3 counties present in the fixture
      (VIL, KAU, KLA), each with a non-NULL ``apskritis_code``.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BY_COUNTY)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"

    # ``top_origins`` must equal the top-10 set (membership; ordering
    # not load-bearing for the heatmap).
    assert set(body["top_origins"]) == _FIXTURE_TOP10, (
        f"top_origins set mismatch: {sorted(body['top_origins'])}"
    )
    assert len(body["top_origins"]) == 10

    # ``counties`` must list exactly the 3 fixture counties; each cell
    # carries an ``apskritis_code`` and an optional EN description.
    county_codes = {county["apskritis_code"] for county in body["counties"]}
    assert county_codes == _FIXTURE_COUNTIES, (
        f"counties set mismatch: {sorted(county_codes)}"
    )
    for county in body["counties"]:
        assert county["apskritis_code"] in _FIXTURE_COUNTIES
        # ``apskritis_description_en`` is nullable but the field must
        # exist.
        assert "apskritis_description_en" in county

    # Each fixture (county, top-origin) cell appears with the expected
    # count.
    items = body["items"]
    items_by_cell = {
        (item["apskritis_code"], item["kilmes_salis_code"]): item["count"]
        for item in items
    }
    for (county_code, origin_code), expected_count in _FIXTURE_COUNTY_CELLS.items():
        actual = items_by_cell.get((county_code, origin_code))
        assert actual == expected_count, (
            f"cell ({county_code}, {origin_code}): expected {expected_count}, "
            f"got {actual!r}"
        )

    # Origins outside the top-10 are absent from ``items``.
    seen_origins = {item["kilmes_salis_code"] for item in items}
    forbidden = seen_origins & _FIXTURE_NON_TOP10
    assert not forbidden, (
        f"items contains non-top-10 origins {sorted(forbidden)}; "
        f"REQ-3 says these must be excluded entirely"
    )

    # All cells reference a top-10 origin and a known county.
    for item in items:
        assert item["kilmes_salis_code"] in _FIXTURE_TOP10
        assert item["apskritis_code"] in _FIXTURE_COUNTIES
        assert item["count"] > 0, (
            f"non-zero contract violated for cell {item!r} — REQ-3 says "
            f"zero-count cells MAY be omitted; we never EMIT zeros"
        )

    # Every fixture-derived non-zero cell is represented; the response
    # MAY contain additional zero-count cells but we already filter for
    # >0 above so the equality is on the populated cell set.
    populated_cells = {cell for cell, count in items_by_cell.items() if count > 0}
    assert populated_cells == set(_FIXTURE_COUNTY_CELLS.keys()), (
        f"populated cells mismatch: "
        f"missing={set(_FIXTURE_COUNTY_CELLS.keys()) - populated_cells}, "
        f"unexpected={populated_cells - set(_FIXTURE_COUNTY_CELLS.keys())}"
    )


@pytest.mark.asyncio
async def test_stats_origin_by_county_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3 — empty-DB → 404 with byte-exact body."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BY_COUNTY)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T06 — /stats/brand-by-origin (REQ-4) populated + empty-DB.
# ===========================================================================
#
# Top-10 brands x top-5 origins + ``Other`` per brand (REQ-4). The
# refreshed ``sample-origins.csv`` fixture has 17 distinct brands; TOYOTA=3
# wins outright (rows JPN, AUS, empty); ties at count=2 (AUDI, SKODA,
# VOLKSWAGEN, VOLVO) are broken alphabetically, so the top-10 is:
#
#   TOYOTA=3, AUDI=2, SKODA=2, VOLKSWAGEN=2, VOLVO=2,
#   BMW=1, CHEVROLET=1, DACIA=1, FIAT=1, FORD=1.
#
# Top-5 origins globally (REQ-1 picker over the whole snapshot, NULL/empty
# excluded): DEU=2 + LTU=2 win at count=2; ties at 1 broken by code asc →
# AUS, CAN, CHE → top-5 = ["DEU", "LTU", "AUS", "CAN", "CHE"].
#
# Per-brand origin rollup (top-5 codes + ``Other``; ``Other`` aggregates
# everything outside the top-5 INCLUDING NULL/empty ``KILMES_SALIS``):
#
#   TOYOTA     total=3  DEU=0 LTU=0 AUS=1 CAN=0 CHE=0 Other=2  (JPN+empty)
#   AUDI       total=2  DEU=0 LTU=1 AUS=0 CAN=0 CHE=1 Other=0
#   SKODA      total=2  DEU=0 LTU=0 AUS=0 CAN=0 CHE=0 Other=2  (POL+CZE)
#   VOLKSWAGEN total=2  DEU=1 LTU=0 AUS=0 CAN=0 CHE=0 Other=1  (NLD)
#   VOLVO      total=2  DEU=0 LTU=0 AUS=0 CAN=0 CHE=0 Other=2  (SWE+NOR)
#   BMW        total=1  DEU=1 (rest 0)
#   CHEVROLET  total=1  Other=1 (USA)
#   DACIA      total=1  Other=1 (ROU)
#   FIAT       total=1  Other=1 (ITA)
#   FORD       total=1  CAN=1 (rest 0)
#
# Brands outside the top-10 (HYUNDAI, MINI, NISSAN, OPEL, PEUGEOT,
# RENAULT, SEAT — each with 1 row) are dropped — they fall outside the
# alpha-sorted top-10 1-count tier (HYUNDAI > FORD).

_STATS_BRAND_BY_ORIGIN = f"{_API}/vehicles/stats/brand-by-origin"

_FIXTURE_TOP5_ORIGINS: list[str] = ["DEU", "LTU", "AUS", "CAN", "CHE"]
_FIXTURE_BRAND_BY_ORIGIN_EXPECTED: dict[str, dict[str, int]] = {
    "TOYOTA": {"DEU": 0, "LTU": 0, "AUS": 1, "CAN": 0, "CHE": 0, "Other": 2},
    "AUDI": {"DEU": 0, "LTU": 1, "AUS": 0, "CAN": 0, "CHE": 1, "Other": 0},
    "SKODA": {"DEU": 0, "LTU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "Other": 2},
    "VOLKSWAGEN": {"DEU": 1, "LTU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "Other": 1},
    "VOLVO": {"DEU": 0, "LTU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "Other": 2},
    "BMW": {"DEU": 1, "LTU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "Other": 0},
    "CHEVROLET": {"DEU": 0, "LTU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "Other": 1},
    "DACIA": {"DEU": 0, "LTU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "Other": 1},
    "FIAT": {"DEU": 0, "LTU": 0, "AUS": 0, "CAN": 0, "CHE": 0, "Other": 1},
    "FORD": {"DEU": 0, "LTU": 0, "AUS": 0, "CAN": 1, "CHE": 0, "Other": 0},
}
_FIXTURE_BRAND_TOTALS: dict[str, int] = {
    "TOYOTA": 3,
    "AUDI": 2,
    "SKODA": 2,
    "VOLKSWAGEN": 2,
    "VOLVO": 2,
    "BMW": 1,
    "CHEVROLET": 1,
    "DACIA": 1,
    "FIAT": 1,
    "FORD": 1,
}


@pytest.mark.asyncio
async def test_stats_brand_by_origin_populated_top10_x_top5_plus_other(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 — populated: top-10 brands x top-5 origins + ``Other``.

    Asserts:

    * ``top_origins`` is the top-5 set (by count desc, code asc).
    * ``items`` is exactly 10 brands.
    * Every item's ``counts`` mapping has the SAME stable key set: the 5
      top-origin codes plus the literal key ``"Other"`` (REQ-4 stable
      key set contract).
    * Per-brand sums equal ``total``.
    * Items are sorted by ``total`` desc.
    * ``Nuasmeninta`` (had it been present) would pass through —
      asserted indirectly: no per-brand filtering is applied beyond
      top-10 selection.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BRAND_BY_ORIGIN)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["top_origins"] == _FIXTURE_TOP5_ORIGINS, (
        f"top_origins must equal {_FIXTURE_TOP5_ORIGINS}, got {body['top_origins']}"
    )

    items = body["items"]
    assert len(items) == 10, f"expected 10 brand items, got {len(items)}"

    # Stable key set across all per-brand counts mappings.
    expected_keys: frozenset[str] = frozenset([*_FIXTURE_TOP5_ORIGINS, "Other"])
    for item in items:
        assert frozenset(item["counts"].keys()) == expected_keys, (
            f"brand {item['marke_code']!r} has unexpected counts keys: "
            f"{sorted(item['counts'].keys())}"
        )

    # Per-brand sums equal ``total``.
    for item in items:
        bucket_sum = sum(item["counts"].values())
        assert bucket_sum == item["total"], (
            f"brand {item['marke_code']!r}: counts sum {bucket_sum} != total "
            f"{item['total']}"
        )

    # Sorted by ``total`` desc.
    totals = [item["total"] for item in items]
    assert totals == sorted(totals, reverse=True), (
        f"items must be sorted by total desc, got totals={totals}"
    )

    # Brand set must equal the expected top-10.
    brand_codes = {item["marke_code"] for item in items}
    assert brand_codes == set(_FIXTURE_BRAND_TOTALS.keys()), (
        f"brand set mismatch: missing="
        f"{set(_FIXTURE_BRAND_TOTALS.keys()) - brand_codes}, unexpected="
        f"{brand_codes - set(_FIXTURE_BRAND_TOTALS.keys())}"
    )

    # Per-brand totals + per-(brand, origin) cells.
    items_by_brand = {item["marke_code"]: item for item in items}
    for brand_code, expected_total in _FIXTURE_BRAND_TOTALS.items():
        item = items_by_brand[brand_code]
        assert item["total"] == expected_total, (
            f"brand {brand_code} total mismatch: expected {expected_total}, "
            f"got {item['total']}"
        )
        expected_counts = _FIXTURE_BRAND_BY_ORIGIN_EXPECTED[brand_code]
        for origin_code, expected_count in expected_counts.items():
            actual = item["counts"][origin_code]
            assert actual == expected_count, (
                f"brand {brand_code} origin {origin_code}: "
                f"expected {expected_count}, got {actual}"
            )


@pytest.mark.asyncio
async def test_stats_brand_by_origin_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 — empty-DB → 404 with byte-exact body."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BRAND_BY_ORIGIN)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T07 — /stats/avg-age-by-origin (REQ-5) populated + empty-DB.
# ===========================================================================
#
# Top-10 origins by row count over the refreshed fixture (count desc, code
# asc tie-break; NULL/empty ``KILMES_SALIS`` excluded entirely from the
# picker because Unknown is meaningless for an age-by-origin chart per
# REQ-5): DEU=2 + LTU=2 win at count=2; the 8 alphabetically earliest
# singletons fill the top-10 -> [DEU, LTU, AUS, CAN, CHE, CZE, ESP, FRA,
# GBR, ITA]. JPN is bumped out of the top-10 by LTU.
#
# ``vehicle_age_years`` is computed at ingest via the three-tier fallback
# (gamybos_metai → pirm_reg_data → pirm_reg_data_lt) against
# ``snapshot_date=2026-01-01``. Per row breakdown for the top-10 origins:
#
#   * DEU: VW PASSAT (gam=2015 → age=11), BMW 320 (gam=2017 → age=9)
#          mean = (11+9)/2 = 10.0
#   * LTU: AUDI A4 (gam=2010 → age=16), NISSAN QASHQAI (gam=2018 → age=8)
#          mean = (16+8)/2 = 12.0
#   * AUS: TOYOTA HILUX (gam=2016 → age=10) → 10.0
#   * CAN: FORD FOCUS (gam=2013 → age=13) → 13.0
#   * CHE: AUDI Q5 (gam empty → fallback PIRM_REG_DATA=2021-04-12 → age=5)
#          → 5.0
#   * CZE: SKODA FABIA (gam=2018 → age=8) → 8.0
#   * ESP: SEAT LEON (gam=2020 → age=6) → 6.0
#   * FRA: PEUGEOT 308 (gam=2019 → age=7) → 7.0
#   * GBR: MINI COOPER (gam=2018 → age=8) → 8.0
#   * ITA: FIAT PUNTO (gam=2014 → age=12) → 12.0
#
# The fixture has zero rows where every contributing row has NULL
# ``vehicle_age_years``, so no top-10 origin yields ``avg_age_years=null``
# in the populated test. The schema permits null and a schema round-trip
# test (T01) already exercises the null path.

_STATS_AVG_AGE_BY_ORIGIN = f"{_API}/vehicles/stats/avg-age-by-origin"

# Top-10 origins for REQ-5 are picked by count desc + code asc, identical
# to the REQ-3 picker (NULL/empty excluded). Pinned order: DEU=2 + LTU=2
# lead, then 8 alphabetically earliest count=1 codes.
_FIXTURE_AVG_AGE_TOP10: list[str] = [
    "DEU",
    "LTU",
    "AUS",
    "CAN",
    "CHE",
    "CZE",
    "ESP",
    "FRA",
    "GBR",
    "ITA",
]
_FIXTURE_AVG_AGE_COUNTS: dict[str, int] = {
    "DEU": 2,
    "LTU": 2,
    "AUS": 1,
    "CAN": 1,
    "CHE": 1,
    "CZE": 1,
    "ESP": 1,
    "FRA": 1,
    "GBR": 1,
    "ITA": 1,
}
_FIXTURE_AVG_AGE_VALUES: dict[str, float] = {
    "DEU": 10.0,
    "LTU": 12.0,
    "AUS": 10.0,
    "CAN": 13.0,
    "CHE": 5.0,
    "CZE": 8.0,
    "ESP": 6.0,
    "FRA": 7.0,
    "GBR": 8.0,
    "ITA": 12.0,
}


@pytest.mark.asyncio
async def test_stats_avg_age_by_origin_populated_top10_with_hand_computed_means(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 — populated: top-10 origins by count, mean age rounded to 1dp.

    Asserts:

    * ``items`` is exactly 10 entries (the top-10 origins by row count).
    * The set of codes equals the REQ-3 top-10 (NULL/empty excluded).
    * Items are sorted by ``count`` desc; DEU (count=2) is first.
    * Each ``avg_age_years`` matches a hand-computed reference rounded
      to 1 decimal place.
    * Per-origin ``count`` matches the fixture row count for that origin.

    Hand-computed reference: see the docstring block above for derivation.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_AVG_AGE_BY_ORIGIN)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]

    # Length: exactly 10 (top-10 picker; NULL/empty excluded).
    assert len(items) == 10, f"expected 10 items, got {len(items)}"

    # The set of codes equals the pinned top-10.
    codes = [item["kilmes_salis_code"] for item in items]
    assert set(codes) == set(_FIXTURE_AVG_AGE_TOP10), (
        f"top-10 set mismatch: {sorted(codes)}"
    )

    # Sorted by count desc (DEU=2 + LTU=2 lead via code-asc tiebreak;
    # the 8 singletons follow).
    counts = [item["count"] for item in items]
    assert counts == sorted(counts, reverse=True), (
        f"items must be sorted by count desc; got {counts}"
    )
    assert codes[0] == "DEU", f"top-1 code must be DEU; got {codes[0]!r}"
    assert items[0]["count"] == 2
    assert codes[1] == "LTU", f"top-2 code must be LTU; got {codes[1]!r}"
    assert items[1]["count"] == 2

    # Per-origin count + avg_age_years match hand-computed reference.
    items_by_code = {item["kilmes_salis_code"]: item for item in items}
    for code in _FIXTURE_AVG_AGE_TOP10:
        item = items_by_code[code]
        assert item["count"] == _FIXTURE_AVG_AGE_COUNTS[code], (
            f"origin {code} count mismatch: expected "
            f"{_FIXTURE_AVG_AGE_COUNTS[code]}, got {item['count']}"
        )
        assert item["avg_age_years"] == _FIXTURE_AVG_AGE_VALUES[code], (
            f"origin {code} avg_age_years mismatch: expected "
            f"{_FIXTURE_AVG_AGE_VALUES[code]}, got {item['avg_age_years']}"
        )


@pytest.mark.asyncio
async def test_stats_avg_age_by_origin_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 — empty-DB → 404 with byte-exact body."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_AVG_AGE_BY_ORIGIN)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T08 — /stats/origin-bloc-breakdown (REQ-6) populated + empty-DB.
# ===========================================================================
#
# Bucket assignment over the refreshed ``sample-origins.csv`` fixture
# (23 rows) under the OLD pre-ADR-0025 rule that is still in force at
# polish-data-quality T05 (the bloc-breakdown helper is rewritten in T06):
#
#   * Domestic — ``KILMES_SALIS == 'LTU'``: 2 rows (AUDI A4, NISSAN
#                QASHQAI).
#   * EU       — ``KILMES_SALIS`` IN the 26 ``EU_MEMBER_ISO3`` codes:
#                DEU=2, FRA=1, ITA=1, ESP=1, NLD=1, POL=1, CZE=1, ROU=1,
#                SWE=1 → 10 rows.
#   * Non-EU   — everything else (named, non-EU, non-LTU): USA=1, JPN=1,
#                KOR=1, GBR=1, CHE=1, NOR=1, CAN=1, AUS=1 → 8 rows.
#   * Unknown  — NULL/empty ``KILMES_SALIS``: 3 rows (OPEL ASTRA,
#                RENAULT CLIO, TOYOTA COROLLA).
#
# Total: 2 + 10 + 8 + 3 = 23 (matches fixture row count).
#
# T06 (rewrite of the Domestic CASE per ADR-0025) will flip these counts to
# {Domestic: 2, EU: 10, Non-EU: 10, Unknown: 1}: the 2 LTU rows above will
# route to Non-EU (Decision 4 — bare LTU passthrough is no longer Domestic),
# RENAULT CLIO + TOYOTA COROLLA will route to Domestic (PIRM_REG_DATA_LT
# present, KILMES_SALIS empty, PIRM_REG_DATA either empty or matching LT),
# and OPEL ASTRA will stay Unknown (PIRM_REG_DATA != PIRM_REG_DATA_LT and
# KILMES_SALIS empty). The fold-in count update lives in T06's boundary —
# for T05 we keep the OLD-rule counts so this file stays green against the
# helper still in force.

_STATS_ORIGIN_BLOC_BREAKDOWN = f"{_API}/vehicles/stats/origin-bloc-breakdown"

# polish-data-quality TODO(T06): flip to
# {"Domestic": 2, "EU": 10, "Non-EU": 10, "Unknown": 1} when the
# ADR-0025 ``_classify_origin_bloc()`` helper ships.
_FIXTURE_BLOC_COUNTS: dict[str, int] = {
    "Domestic": 2,
    "EU": 10,
    "Non-EU": 8,
    "Unknown": 3,
}


@pytest.mark.asyncio
async def test_stats_origin_bloc_breakdown_populated_four_buckets_fixed_order(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6 — populated: 4 buckets ALWAYS present in fixed order
    Domestic / EU / Non-EU / Unknown, even when count == 0.

    Asserts:

    * ``items`` has exactly 4 entries in the pinned order Domestic → EU
      → Non-EU → Unknown.
    * Per-bucket counts match the hand-computed reference derived from
      the bloc-rule decision tree against the fixture (OLD pre-ADR-0025
      rule still in force; polish-data-quality T06 flips the helper +
      bumps these counts).
    * Sum of counts equals the fixture row count (23).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BLOC_BREAKDOWN)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    assert len(items) == 4, f"expected 4 buckets, got {len(items)}"

    # Fixed order Domestic → EU → Non-EU → Unknown (always present even
    # when a bucket has zero rows; this fixture exercises all 4 buckets
    # with positive counts).
    blocs = [item["bloc"] for item in items]
    assert blocs == ["Domestic", "EU", "Non-EU", "Unknown"], (
        f"buckets must be in fixed order Domestic/EU/Non-EU/Unknown; got {blocs}"
    )

    # Per-bucket counts match the hand-computed bloc-rule reference.
    by_bloc = {item["bloc"]: item["count"] for item in items}
    for bloc, expected_count in _FIXTURE_BLOC_COUNTS.items():
        assert by_bloc[bloc] == expected_count, (
            f"bloc {bloc} count mismatch: expected {expected_count}, got {by_bloc[bloc]}"
        )

    # Sum across all 4 buckets equals the fixture row count (23).
    total = sum(item["count"] for item in items)
    assert total == 23, f"sum of bloc counts must equal 23; got {total}"


@pytest.mark.asyncio
async def test_stats_origin_bloc_breakdown_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6 — empty-DB → 404 with byte-exact body."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BLOC_BREAKDOWN)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}

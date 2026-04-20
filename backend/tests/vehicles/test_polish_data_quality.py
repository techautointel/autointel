"""Tests for ``polish-data-quality`` (REQ-1..REQ-7).

This module is the single test entry-point for the
``polish-data-quality`` spec. Tasks T01..T10 progressively grow it.

T01 — REQ-1 happy-path scaffold: assert the
``GET /api/v1/vehicles/stats/by-production-year`` endpoint buckets on
the DERIVED expression ``snapshot_date.year - vehicle_age_years``
(per ADR-0028) instead of raw ``GAMYBOS_METAI``. This test ships RED;
T04 lands the production rewrite that flips it GREEN.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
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

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_API = "/api/v1"
_STATS_BY_PRODUCTION_YEAR = f"{_API}/vehicles/stats/by-production-year"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-polish-data-quality-user@example.com"
_TEST_PASSWORD = "Vehicles-PolishDataQuality-T01-Secret"

# Pinned snapshot so the 30-year window + the derived bucket label
# ``str(snapshot_year - vehicle_age_years)`` is deterministic.
_SNAPSHOT_DATE = date(2026, 1, 1)
_SNAPSHOT_YEAR = 2026


# ---------------------------------------------------------------------------
# Shared httpx + login helpers — mirror of test_age_mileage_stats.py.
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


def _hash32(value: str) -> bytes:
    """Return a deterministic 32-byte SHA-256 digest for ``value``."""
    return hashlib.sha256(value.encode("utf-8")).digest()


async def _seed_two_synthetic_rows(session: AsyncSession) -> None:
    """Seed exactly 2 ``VehicleSnapshot`` rows + a succeeded ``ImportLog``.

    The two rows are crafted to expose the difference between the OLD
    bucketing rule (raw ``gamybos_metai``) and the NEW derived rule
    (``snapshot_year - vehicle_age_years`` per ADR-0028):

    * Row A: ``gamybos_metai=1990`` (old rule → ``">30 yrs"``) but
      ``vehicle_age_years=5`` resolved via ``'pirm_reg_data_lt'``
      → new rule → ``str(2026 - 5) = "2021"``.
    * Row B: ``gamybos_metai=2020`` (old rule → ``"2020"``) but
      ``vehicle_age_years=None`` and source=None
      → new rule → ``"Unknown"``.

    Both rows share the same pinned snapshot so the helper buckets
    them under a single resolved snapshot date.
    """

    h_a = _hash32("polish-row-A")
    h_b = _hash32("polish-row-B")

    session.add(
        VehicleSnapshot(
            marke="ROW_A",
            komercinis_pav="DERIVED_BUCKET_2021",
            gamybos_metai=1990,
            vehicle_age_years=5,
            vehicle_age_years_source="pirm_reg_data_lt",
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h_a,
            soft_identity_hash=h_a,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )
    session.add(
        VehicleSnapshot(
            marke="ROW_B",
            komercinis_pav="DERIVED_BUCKET_UNKNOWN",
            gamybos_metai=2020,
            vehicle_age_years=None,
            vehicle_age_years_source=None,
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h_b,
            soft_identity_hash=h_b,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )

    # ``resolve_snapshot_date`` reads ``import_log`` (NOT
    # ``vehicle_snapshots``) to find the latest succeeded snapshot.
    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-data-quality.csv",
            row_count_in=2,
            row_count_loaded=2,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )

    await session.commit()


# Byte-exact 33-label envelope per REQ-1 acceptance: 31 individual
# years in chronological order, then ``">30 yrs"``, then ``"Unknown"``.
_EXPECTED_YEAR_BUCKETS: tuple[str, ...] = tuple(
    [str(year) for year in range(_SNAPSHOT_YEAR - 30, _SNAPSHOT_YEAR + 1)]
    + [">30 yrs", "Unknown"]
)


# ---------------------------------------------------------------------------
# REQ-1 — RED test: bucketing on the derived expression.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_production_year_buckets_on_derived_field(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — production-year buckets are derived from
    ``snapshot_year - vehicle_age_years``, NOT raw ``gamybos_metai``
    (per ADR-0028).

    Seeds 2 synthetic rows on the pinned 2026-01-01 snapshot so the
    expected bucket labels are deterministic:

    * Row A: ``gamybos_metai=1990`` AND ``vehicle_age_years=5``
      (source ``'pirm_reg_data_lt'``). Under the OLD rule (group on
      raw ``gamybos_metai``) this row would land in ``">30 yrs"``.
      Under the NEW rule (ADR-0028) it MUST land in ``"2021"``
      (= 2026 - 5). The ``"1990"`` bucket MUST be empty.

    * Row B: ``gamybos_metai=2020`` AND ``vehicle_age_years=None``.
      Under the OLD rule this row would land in ``"2020"``. Under
      the NEW rule it MUST land in ``"Unknown"`` (the derived
      expression returns NULL when ``vehicle_age_years`` is NULL,
      and the histogram CASE routes NULL → ``"Unknown"``).

    Envelope-shape contract is preserved (33 items in the byte-stable
    ``[Y-30..Y, ">30 yrs", "Unknown"]`` sequence).

    This test ships RED on T01 — the production rewrite ships in T04.
    """

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_two_synthetic_rows(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    # Envelope: snapshot date echoed back + 33 items in fixed order.
    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert len(items) == 33, (
        f"items must be exactly 33 entries (31 years + '>30 yrs' + "
        f"'Unknown'); got {len(items)}"
    )
    assert [item["bucket"] for item in items] == list(_EXPECTED_YEAR_BUCKETS), (
        "bucket sequence must be byte-stable across rule changes per "
        "REQ-1 acceptance"
    )

    by_bucket = {item["bucket"]: item["count"] for item in items}

    # Row A — derived bucket "2021" (= 2026 - 5).
    assert by_bucket["2021"] == 1, (
        "Row A (vehicle_age_years=5, source='pirm_reg_data_lt') must "
        f"land in bucket '2021' under ADR-0028; got count {by_bucket['2021']}"
    )

    # Row B — NULL vehicle_age_years routes to "Unknown".
    assert by_bucket["Unknown"] == 1, (
        "Row B (vehicle_age_years=None, source=None) must land in "
        f"bucket 'Unknown' under ADR-0028; got count {by_bucket['Unknown']}"
    )

    # Regression guard: the OLD-rule buckets ("1990" for Row A,
    # "2020" for Row B) MUST be empty after the rewrite.
    assert by_bucket["1990"] == 0, (
        "Row A must NOT land in '1990' (its raw gamybos_metai) under "
        f"the derived rule; got count {by_bucket['1990']}"
    )
    assert by_bucket["2020"] == 0, (
        "Row B must NOT land in '2020' (its raw gamybos_metai) under "
        f"the derived rule; got count {by_bucket['2020']}"
    )

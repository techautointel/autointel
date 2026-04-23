"""Integration tests for ``GET /api/v1/vehicles/stats/registrations-by-month``
(feature-fleet-overview-trends REQ-1, REQ-3).

24-bucket trailing-window line-chart aggregate: for each month over the
trailing 24 months ending at the resolved snapshot's month, count rows
whose ``PIRM_REG_DATA_LT`` falls inside that month. NULL ``PIRM_REG_DATA_LT``
and out-of-window rows are excluded.

Coverage matrix (per ``docs/specs/feature-fleet-overview-trends/tasks.md``
§ T01 + § T02):

* **Happy path** (REQ-1): ingest the 17-row ``sample-stats.csv`` fixture
  (≥3 distinct months in window, ≥1 zero-fill month, ≥1 row outside
  the window, ≥1 NULL row); assert 24 buckets, chronological ASC order,
  last bucket = snapshot month, first bucket = snapshot month - 23,
  zero-fill where appropriate, exclusions honoured.
* **Empty DB** (REQ-3): no ingest; 404 byte-exact
  ``{"detail": "no snapshots ingested yet"}``.

Snapshot date pinned to ``2026-01-01`` for determinism — the trailing
24-month window is therefore ``2024-02-01 .. 2026-01-31``.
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


_API = "/api/v1"
_STATS_REG_BY_MONTH = f"{_API}/vehicles/stats/registrations-by-month"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-trends-user@example.com"
_TEST_PASSWORD = "Vehicles-Trends-T01-Secret"

# Pinned snapshot date — trailing 24-month window is 2024-02 .. 2026-01.
_SNAPSHOT_DATE = date(2026, 1, 1)
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-stats.csv"


# ---------------------------------------------------------------------------
# Shared test helpers — copied from sibling test files (test_stats_emissions,
# test_brand_model_stats).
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
    from app.main import app

    client = _build_client(async_db_session)
    try:
        yield client
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


async def _login(client: AsyncClient) -> None:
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
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )


# ---------------------------------------------------------------------------
# REQ-1 happy path: 24 chronologically-ordered buckets ending at snapshot
# month; zero-fill missing months; NULL + out-of-window excluded.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_registrations_by_month_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated → 24 buckets in chronological ASC order, zero-fill, NULL
    + out-of-window rows excluded.

    Fixture rows with PIRM_REG_DATA_LT inside the trailing 24-month window
    (2024-02 .. 2026-01):

    * 2024-02 — OPEL ASTRA (1)
    * 2024-03 — BMW X5 (1)
    * 2024-04 — PEUGEOT 308 (1)
    * 2024-09 — BMW 320 + AUDI A4 + TOYOTA YARIS + VOLVO XC60 (4)
    * 2024-12 — FORD FOCUS (1)
    * 2025-03 — TESLA MODEL3 (1)
    * 2025-06 — TOYOTA COROLLA (1)
    * 2025-08 — MERCEDES SPRINTER (1)
    * 2025-11 — RENAULT MEGANE (1)
    * 2025-12 — AUDI Q5 (1)
    * 2026-01 — BMW 118 + TESLA MODELY (2)

    Excluded:
    * LADA SAMARA — PIRM_REG_DATA_LT=2010-09-25 (out of window)
    * NISSAN QASHQAI — PIRM_REG_DATA_LT=NULL (excluded)

    Total in-window non-null = 15 rows; 11 distinct months populated;
    24 - 11 = 13 zero-fill months.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_REG_BY_MONTH)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]

    # Exactly 24 entries.
    assert len(items) == 24, f"items must have 24 entries; got {len(items)}"

    # Chronological ASC ordering on YYYY-MM (lexicographic suffices).
    months = [item["month"] for item in items]
    assert months == sorted(months), f"items must be chronologically ASC; got {months!r}"

    # First bucket = 2024-02 (snapshot month - 23); last = 2026-01.
    assert months[0] == "2024-02"
    assert months[-1] == "2026-01"

    # Per-bucket count assertions for the populated months.
    by_month = {item["month"]: item["count"] for item in items}
    assert by_month["2024-02"] == 1, by_month
    assert by_month["2024-03"] == 1, by_month
    assert by_month["2024-04"] == 1, by_month
    assert by_month["2024-09"] == 4, by_month
    assert by_month["2024-12"] == 1, by_month
    assert by_month["2025-03"] == 1, by_month
    assert by_month["2025-06"] == 1, by_month
    assert by_month["2025-08"] == 1, by_month
    assert by_month["2025-11"] == 1, by_month
    assert by_month["2025-12"] == 1, by_month
    assert by_month["2026-01"] == 2, by_month

    # Spot-check a few zero-fill months.
    assert by_month["2024-05"] == 0
    assert by_month["2024-07"] == 0
    assert by_month["2025-01"] == 0
    assert by_month["2025-09"] == 0

    # Total in-window non-null counts sum to 15.
    total = sum(item["count"] for item in items)
    assert total == 15, (
        f"sum of in-window counts must be 15 (NULL+OOW excluded); got {total}"
    )


# ---------------------------------------------------------------------------
# REQ-3 empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_registrations_by_month_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact (matches every other /vehicles/stats/* endpoint)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_REG_BY_MONTH)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}

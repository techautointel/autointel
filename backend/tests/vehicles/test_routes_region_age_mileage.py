"""Integration tests for ``GET /stats/region/{code}/age-mileage`` (REQ-1).

Lean coverage per spec:
* 1 happy path (county granularity, asserts shape + bucket labels).
* 1 essential edge: empty-DB + unknown-region 404 byte-exact bodies.

Reuses the ``sample-regional.csv`` fixture + login helpers from the
sibling ``test_regional.py`` module via direct copy — keeping the file
self-contained avoids a cross-test-module helper module that the rest of
the suite hasn't adopted.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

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
_REGION_PREFIX = f"{_API}/vehicles/stats/region"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-region-age-mileage-user@example.com"
_TEST_PASSWORD = "Vehicles-Drilldown-T01-Secret"

_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-regional.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


async def _seed_user(session: AsyncSession, *, email: str, password: str) -> User:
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
    assert 200 <= response.status_code < 300, response.text


async def _ingest_fixture(session: AsyncSession) -> None:
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )


@pytest.mark.asyncio
async def test_age_mileage_county_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 happy path: county granularity returns the matrix envelope."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_REGION_PREFIX}/VIL/age-mileage")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["region_code"] == "VIL"
    assert body["granularity"] == "county"

    items = body["items"]
    assert isinstance(items, list)
    assert len(items) >= 1, "expected at least one cell for VIL fixture rows"
    # Every cell carries exactly the 3-field envelope.
    for cell in items:
        assert set(cell.keys()) == {"age_bucket", "mileage_bucket", "count"}
        assert isinstance(cell["count"], int)
        assert cell["count"] >= 1, "zero-count cells must be omitted (REQ-1)"

    # Bucket labels match the ``dashboard-age-mileage`` decision sets.
    age_labels = {c["age_bucket"] for c in items}
    mileage_labels = {c["mileage_bucket"] for c in items}
    valid_age = {"<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"}
    valid_mileage = {
        "<50k",
        "50-100k",
        "100-200k",
        "200-300k",
        "300-500k",
        ">500k",
        "Unknown",
    }
    assert age_labels.issubset(valid_age), f"unexpected age labels: {age_labels}"
    assert mileage_labels.issubset(valid_mileage), (
        f"unexpected mileage labels: {mileage_labels}"
    )


@pytest.mark.asyncio
async def test_age_mileage_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_REGION_PREFIX}/VIL/age-mileage")
    assert response.status_code == 404
    assert response.json() == {"detail": "no snapshots ingested yet"}


@pytest.mark.asyncio
async def test_age_mileage_unknown_region_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Unknown region → 404 byte-exact ``{"detail": "unknown region"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_REGION_PREFIX}/ZZZ/age-mileage")
    assert response.status_code == 404
    assert response.json() == {"detail": "unknown region"}

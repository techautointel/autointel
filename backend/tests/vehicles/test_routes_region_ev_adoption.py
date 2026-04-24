"""Integration tests for ``GET /stats/region/{code}/ev-adoption`` (REQ-3)."""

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


_REGION_PREFIX = "/api/v1/vehicles/stats/region"
_LOGIN = "/api/v1/auth/login"
_TEST_EMAIL = "vehicles-region-ev-adoption-user@example.com"
_TEST_PASSWORD = "Vehicles-Drilldown-T03-Secret"
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-regional.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


async def _seed_user(session: AsyncSession) -> User:
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=_TEST_EMAIL, password=_TEST_PASSWORD))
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

    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")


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
        _LOGIN, data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD}
    )
    assert 200 <= response.status_code < 300, response.text


async def _ingest(session: AsyncSession) -> None:
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session, csv_path=_FIXTURE_PATH, snapshot_date=_SNAPSHOT_DATE
    )


@pytest.mark.asyncio
async def test_ev_adoption_county_happy_path(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    """REQ-3 happy path: 10 entries asc by year, ev_pct rounded to 4 dp."""
    await _seed_user(async_db_session)
    await _ingest(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_REGION_PREFIX}/VIL/ev-adoption")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["region_code"] == "VIL"
    assert body["granularity"] == "county"

    items = body["items"]
    assert len(items) == 10, "exactly 10 entries (snapshot_year - 9 .. snapshot_year)"
    years = [item["year"] for item in items]
    assert years == sorted(years), "asc by year"
    assert years[0] == 2017 and years[-1] == 2026
    for item in items:
        assert set(item.keys()) == {"year", "ev_pct", "ev_count", "total"}
        # ev_pct = ev_count / total (or 0.0 when total == 0), 4 dp.
        if item["total"] == 0:
            assert item["ev_pct"] == 0.0
            assert item["ev_count"] == 0
        else:
            expected = round(item["ev_count"] / item["total"], 4)
            assert item["ev_pct"] == expected


@pytest.mark.asyncio
async def test_ev_adoption_404s(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _login(http_client)

    empty = await http_client.get(f"{_REGION_PREFIX}/VIL/ev-adoption")
    assert empty.status_code == 404
    assert empty.json() == {"detail": "no snapshots ingested yet"}

    await _ingest(async_db_session)
    unknown = await http_client.get(f"{_REGION_PREFIX}/ZZZ/ev-adoption")
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "unknown region"}

"""Integration tests for ``GET /stats/region/{code}/fuel-mix`` (REQ-2)."""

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
_TEST_EMAIL = "vehicles-region-fuel-mix-user@example.com"
_TEST_PASSWORD = "Vehicles-Drilldown-T02-Secret"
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
async def test_fuel_mix_county_happy_path(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    """REQ-2 happy path: county granularity, sorted desc by count."""
    await _seed_user(async_db_session)
    await _ingest(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_REGION_PREFIX}/VIL/fuel-mix")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["region_code"] == "VIL"
    assert body["granularity"] == "county"

    items = body["items"]
    assert isinstance(items, list)
    assert len(items) >= 1
    for item in items:
        assert set(item.keys()) == {"fuel_category", "count"}
    counts = [item["count"] for item in items]
    assert counts == sorted(counts, reverse=True), "items must sort by count desc"


@pytest.mark.asyncio
async def test_fuel_mix_404s(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    """Empty DB + unknown region → byte-exact 404 bodies."""
    await _seed_user(async_db_session)
    await _login(http_client)

    empty = await http_client.get(f"{_REGION_PREFIX}/VIL/fuel-mix")
    assert empty.status_code == 404
    assert empty.json() == {"detail": "no snapshots ingested yet"}

    await _ingest(async_db_session)
    unknown = await http_client.get(f"{_REGION_PREFIX}/ZZZ/fuel-mix")
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "unknown region"}

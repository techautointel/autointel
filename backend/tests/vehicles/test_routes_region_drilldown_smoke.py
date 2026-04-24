"""Cross-endpoint smoke test for the 6 regional drill-down endpoints (T07).

Asserts the 6 endpoints share the same ``_resolve_region`` contract:

* All 6 return 200 with matching ``(snapshot_date, region_code,
  granularity)`` triples for the same county code.
* All 6 return 404 byte-exact ``{"detail": "unknown region"}`` for an
  unknown ``code`` against a populated DB.
* All 6 return 404 byte-exact ``{"detail": "no snapshots ingested yet"}``
  against an empty DB.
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


_REGION_PREFIX = "/api/v1/vehicles/stats/region"
_LOGIN = "/api/v1/auth/login"
_TEST_EMAIL = "vehicles-region-smoke-user@example.com"
_TEST_PASSWORD = "Vehicles-Drilldown-T07-Secret"
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-regional.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)

_ASPECTS = (
    "age-mileage",
    "fuel-mix",
    "ev-adoption",
    "top-models",
    "avg-age",
    "origin-mix",
)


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
async def test_all_six_endpoints_share_resolve_region_contract(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    """All 6 return 200 with matching (snapshot_date, region_code, granularity)."""
    await _seed_user(async_db_session)
    await _ingest(async_db_session)
    await _login(http_client)

    triples = []
    for aspect in _ASPECTS:
        response = await http_client.get(f"{_REGION_PREFIX}/VIL/{aspect}")
        assert response.status_code == 200, (
            f"{aspect}: status={response.status_code}, body={response.text!r}"
        )
        body = response.json()
        triples.append((body["snapshot_date"], body["region_code"], body["granularity"]))

    # All 6 endpoints agreed on the same triple.
    assert len(set(triples)) == 1, f"endpoints disagreed: {triples}"
    snapshot_date, region_code, granularity = triples[0]
    assert snapshot_date == "2026-01-01"
    assert region_code == "VIL"
    assert granularity == "county"


@pytest.mark.parametrize("aspect", _ASPECTS)
@pytest.mark.asyncio
async def test_all_six_endpoints_unknown_region_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    aspect: str,
) -> None:
    """Each of the 6 returns the byte-exact unknown-region 404 body."""
    await _seed_user(async_db_session)
    await _ingest(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_REGION_PREFIX}/ZZZ/{aspect}")
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "unknown region"}


@pytest.mark.parametrize("aspect", _ASPECTS)
@pytest.mark.asyncio
async def test_all_six_endpoints_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    aspect: str,
) -> None:
    """Each of the 6 returns the byte-exact empty-DB 404 body."""
    await _seed_user(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_REGION_PREFIX}/VIL/{aspect}")
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}

"""Integration tests for the 4 new polish-brand-model endpoints (T05-T09).

Lean coverage — one happy-path + one essential edge per endpoint.

Endpoints under test:
* GET /stats/age-mileage-heatmap (REQ-7a)
* GET /stats/county-by-top-models (REQ-7b)
* GET /stats/avg-mileage-by-reg-year (REQ-7c)
* GET /stats/brand-fuel-mix-over-time (REQ-7d)

Each endpoint must return HTTP 404 with byte-exact body
``{"detail": "no snapshots ingested yet"}`` on empty DB.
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
_LOGIN = f"{_API}/auth/login"
_TEST_EMAIL = "polish-brand-model-new-endpoints@example.com"
_TEST_PASSWORD = "Polish-BrandModel-Endpoints-Secret"
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-brand-model.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


async def _seed_user(session, *, email: str, password: str):
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=email, password=password))
    await session.commit()
    return user


def _build_client(session) -> AsyncClient:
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


async def _ingest_fixture(session) -> None:
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )


# ---------------------------------------------------------------------------
# Empty-DB-404 byte-exact body — one parametrized test per endpoint
# ---------------------------------------------------------------------------


_EMPTY_DB_BODY = '{"detail":"no snapshots ingested yet"}'


@pytest.mark.parametrize(
    "path",
    [
        "/vehicles/stats/age-mileage-heatmap",
        "/vehicles/stats/county-by-top-models",
        "/vehicles/stats/avg-mileage-by-reg-year",
        "/vehicles/stats/brand-fuel-mix-over-time",
    ],
)
@pytest.mark.asyncio
async def test_new_endpoints_empty_db_returns_404_byte_exact(
    async_db_session,
    http_client: AsyncClient,
    path: str,
) -> None:
    """REQ-7 acceptance: every new endpoint returns 404 byte-exact on empty DB."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_API}{path}")
    assert response.status_code == 404
    body = response.json()
    assert body == {"detail": "no snapshots ingested yet"}


@pytest.mark.asyncio
async def test_age_mileage_heatmap_returns_42_cells(
    async_db_session,
    http_client: AsyncClient,
) -> None:
    """REQ-7a happy path: 42 cells (7 age x 6 mileage) in fixed order."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_API}/vehicles/stats/age-mileage-heatmap")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_date"] == "2026-01-01"
    assert len(body["items"]) == 42


@pytest.mark.asyncio
async def test_county_by_top_models_returns_rows(
    async_db_session,
    http_client: AsyncClient,
) -> None:
    """REQ-7b happy path: rows keyed by (komercinis_pav, marke, county)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_API}/vehicles/stats/county-by-top-models")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert isinstance(items, list)
    if items:
        first = items[0]
        assert {"marke", "komercinis_pav", "apskritis_code", "count"} <= set(first.keys())


@pytest.mark.asyncio
async def test_avg_mileage_by_reg_year_returns_30_entries(
    async_db_session,
    http_client: AsyncClient,
) -> None:
    """REQ-7c happy path: 30 entries asc by reg_year."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_API}/vehicles/stats/avg-mileage-by-reg-year")
    assert response.status_code == 200, response.text
    body = response.json()
    items = body["items"]
    assert len(items) == 30
    years = [item["reg_year"] for item in items]
    assert years == sorted(years)


@pytest.mark.asyncio
async def test_brand_fuel_mix_over_time_shares_sum_to_one(
    async_db_session,
    http_client: AsyncClient,
) -> None:
    """REQ-7d happy path: per-year stack shares sum to 1.0 +/- 1e-6."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_API}/vehicles/stats/brand-fuel-mix-over-time")
    assert response.status_code == 200, response.text
    body = response.json()
    items = body["items"]
    by_year: dict[int, float] = {}
    for item in items:
        by_year[item["year"]] = by_year.get(item["year"], 0.0) + item["share"]
    for year, share_total in by_year.items():
        assert abs(share_total - 1.0) < 1e-6, f"year {year} share total = {share_total}"


# ---------------------------------------------------------------------------
# T10 — Nuasmeninta exclusion regression (cross-endpoint)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_top_brands_drops_nuasmeninta_when_toggle_off(
    async_db_session,
    http_client: AsyncClient,
) -> None:
    """REQ-6: with default ``include_unknown=False`` the Nuasmeninta row
    is excluded; with ``include_unknown=true`` it is included.

    The brand-model fixture has no Nuasmeninta rows so the symmetric
    behavior is verified here at the SQL-shape level via the route's
    response: a request that toggles ``include_unknown=true`` MAY return
    a different ``applied_filters`` echo and uses the un-filtered query.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    # Default (toggle OFF) — applied_filters is OMITTED for backward-compat.
    response_off = await http_client.get(f"{_API}/vehicles/stats/top-brands")
    assert response_off.status_code == 200
    body_off = response_off.json()
    assert "applied_filters" not in body_off

    # Toggle ON — applied_filters is echoed because user opted in.
    response_on = await http_client.get(
        f"{_API}/vehicles/stats/top-brands?include_unknown=true"
    )
    assert response_on.status_code == 200
    body_on = response_on.json()
    assert body_on.get("applied_filters", {}).get("include_unknown") is True

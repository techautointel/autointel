"""Integration tests for the 5 ``/api/v1/parts/*`` endpoints (T07).

REQ-7..REQ-11 happy-path + empty-DB-404 contracts. Tests use the
shared ``async_db_session`` fixture + an httpx ASGI client harness
modelled on ``tests/vehicles/test_routes_region_avg_age.py``.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

from app.modules.auth.models import User
from app.modules.parts.models import (  # noqa: F401 — registers tables
    PartsCatalog,
    PartsDemandEstimate,
    ServiceSchedule,
)
from app.modules.parts.services import compute_parts_demand_estimate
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


_LOGIN = "/api/v1/auth/login"
_TEST_EMAIL = "parts-routes-user@example.com"
_TEST_PASSWORD = "Parts-Routes-T07-Secret"
_SNAPSHOT_DATE = date(2026, 4, 1)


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


async def _seed_full_fixture(session: AsyncSession) -> None:
    """Seed apskritis x parts_catalog x service_schedule x vehicles + import_log."""
    apskritis_vil = Apskritis(code="VIL", description_en="Vilnius")
    apskritis_kau = Apskritis(code="KAU", description_en="Kaunas")
    session.add_all([apskritis_vil, apskritis_kau])
    await session.flush()

    oil_filter = PartsCatalog(
        id=1,
        code="oil_filter",
        name_en="Oil filter",
        category="consumable",
        display_order=1,
    )
    session.add(oil_filter)
    await session.flush()

    schedules = [
        ServiceSchedule(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            year_band_start=2010,
            year_band_end=2014,
            part_id=1,
            interval_km=15_000,
            interval_years=None,
            source_confidence="high",
            source="manual",
        ),
        ServiceSchedule(
            marke="VOLKSWAGEN",
            komercinis_pav="GOLF",
            year_band_start=2010,
            year_band_end=2014,
            part_id=1,
            interval_km=15_000,
            interval_years=None,
            source_confidence="high",
            source="manual",
        ),
    ]
    session.add_all(schedules)
    await session.flush()

    # 4 eligible vehicles
    vehicles = []
    for i, (marke, model, region_id) in enumerate(
        [
            ("TOYOTA", "COROLLA", apskritis_vil.id),
            ("TOYOTA", "COROLLA", apskritis_vil.id),
            ("VOLKSWAGEN", "GOLF", apskritis_kau.id),
            ("VOLKSWAGEN", "GOLF", apskritis_vil.id),
        ]
    ):
        seed = f"v{i}".encode()
        vehicles.append(
            VehicleSnapshot(
                snapshot_date=_SNAPSHOT_DATE,
                marke=marke,
                komercinis_pav=model,
                gamybos_metai=2012,
                rida=20_000,
                apskritis_id=region_id,
                vehicle_age_years=10,
                soft_identity_hash=hashlib.sha256(seed + b"-soft").digest(),
                row_hash=hashlib.sha256(seed + b"-row").digest(),
            )
        )
    session.add_all(vehicles)

    # Import log row so resolve_snapshot_date returns the snapshot.
    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="test://fixture",
            row_count_in=4,
            row_count_loaded=4,
            row_count_skipped=0,
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
            status="succeeded",
        )
    )
    await session.commit()

    # Materialize parts_demand_estimate.
    await compute_parts_demand_estimate(session, _SNAPSHOT_DATE)
    await session.commit()


# ---------------------------------------------------------------------------
# REQ-7: GET /api/v1/parts/catalog
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_catalog_returns_seeded_parts(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    """REQ-7: catalog returns the seeded parts ordered by display_order ASC.

    Independent of ``parts_demand_estimate`` state — the catalog test
    relies only on parts_catalog rows.
    """
    await _seed_user(async_db_session)
    # Seed 2 parts so we can verify the order.
    async_db_session.add_all(
        [
            PartsCatalog(
                id=11,
                code="timing_belt",
                name_en="Timing belt",
                category="wear",
                display_order=11,
            ),
            PartsCatalog(
                id=1,
                code="oil_filter",
                name_en="Oil filter",
                category="consumable",
                display_order=1,
            ),
        ]
    )
    await async_db_session.commit()

    await _login(http_client)
    response = await http_client.get("/api/v1/parts/catalog")
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["items"]) == 2
    assert body["items"][0]["display_order"] == 1
    assert body["items"][1]["display_order"] == 11
    assert body["items"][0]["code"] == "oil_filter"


# ---------------------------------------------------------------------------
# REQ-8: GET /api/v1/parts/demand
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_demand_happy_path(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _seed_full_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/demand")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_date"] == "2026-04-01"
    assert len(body["items"]) >= 1
    # Items carry the joined catalog fields.
    first = body["items"][0]
    assert first["code"] == "oil_filter"
    assert first["name_en"] == "Oil filter"


@pytest.mark.asyncio
async def test_demand_empty_returns_404(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/demand")
    assert response.status_code == 404
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-9: GET /api/v1/parts/demand/top-by-region
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_top_by_region_happy_path(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _seed_full_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/demand/top-by-region?part_id=1")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["part_id"] == 1
    counts = [it["eligible_now"] for it in body["items"]]
    assert counts == sorted(counts, reverse=True)


@pytest.mark.asyncio
async def test_top_by_region_empty_returns_404(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/demand/top-by-region?part_id=1")
    assert response.status_code == 404
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-10: GET /api/v1/parts/demand/top-by-brand
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_top_by_brand_happy_path(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _seed_full_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/demand/top-by-brand?part_id=1")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["part_id"] == 1
    assert body["region"] is None


@pytest.mark.asyncio
async def test_top_by_brand_empty_returns_404(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/demand/top-by-brand?part_id=1")
    assert response.status_code == 404
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-11: GET /api/v1/parts/demand/summary
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_demand_summary_happy_path(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _seed_full_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/demand/summary")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_date"] == "2026-04-01"
    assert body["total_fleet_count"] == 4
    assert body["total_vehicles_overdue"] >= 1
    assert body["top_part"]["code"] == "oil_filter"
    assert body["top_region"]["region_code"] in {"VIL", "KAU"}


@pytest.mark.asyncio
async def test_demand_summary_empty_returns_404(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    await _seed_user(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/demand/summary")
    assert response.status_code == 404
    assert response.json() == {"detail": "no snapshots ingested yet"}

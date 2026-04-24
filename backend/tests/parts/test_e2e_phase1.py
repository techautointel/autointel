"""End-to-end Phase-1 integration test (T14, REQ-16).

Single test that:

1. Seeds vehicle_snapshots + parts_catalog + service_schedule + apskritis +
   import_log for ``snapshot_date=2026-04-01``.
2. Invokes ``compute_parts_demand_estimate`` (the body the Celery task
   calls) directly to materialize ``parts_demand_estimate``.
3. Hits all 5 ``/api/v1/parts/*`` endpoints with httpx.AsyncClient and
   asserts the 200 happy-path contract.
4. Truncates ``parts_demand_estimate`` and re-hits all 5 endpoints,
   asserting the byte-exact 404 ``{"detail": "no snapshots ingested
   yet"}`` from each EXCEPT ``/catalog`` (which is independent of
   snapshot state).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.modules.auth.models import User
from app.modules.parts.models import (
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
_TEST_EMAIL = "parts-e2e-user@example.com"
_TEST_PASSWORD = "Parts-E2E-T14-Secret"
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


async def _seed_full_pipeline(session: AsyncSession) -> None:
    """50-vehicle / 4-brand / 3-region fixture."""
    apskritis_rows = [
        Apskritis(code="VIL", description_en="Vilnius"),
        Apskritis(code="KAU", description_en="Kaunas"),
        Apskritis(code="KLA", description_en="Klaipeda"),
    ]
    session.add_all(apskritis_rows)
    await session.flush()

    parts = [
        PartsCatalog(
            id=1,
            code="oil_filter",
            name_en="Oil filter",
            category="consumable",
            display_order=1,
        ),
        PartsCatalog(
            id=2,
            code="brake_fluid",
            name_en="Brake fluid",
            category="consumable",
            display_order=2,
        ),
    ]
    session.add_all(parts)
    await session.flush()

    schedules = []
    for marke, model in [
        ("TOYOTA", "COROLLA"),
        ("VOLKSWAGEN", "GOLF"),
        ("BMW", "320"),
        ("RENAULT", "MEGANE"),
    ]:
        schedules.append(
            ServiceSchedule(
                marke=marke,
                komercinis_pav=model,
                year_band_start=2010,
                year_band_end=2014,
                part_id=1,
                interval_km=15_000,
                interval_years=None,
                source_confidence="high",
                source="manual",
            )
        )
        schedules.append(
            ServiceSchedule(
                marke=marke,
                komercinis_pav=model,
                year_band_start=2010,
                year_band_end=2014,
                part_id=2,
                interval_km=None,
                interval_years=2,
                source_confidence="high",
                source="manual",
            )
        )
    session.add_all(schedules)
    await session.flush()

    # 50 vehicles spread across brand x region.
    vehicles = []
    counter = 0
    for marke, model in [
        ("TOYOTA", "COROLLA"),
        ("VOLKSWAGEN", "GOLF"),
        ("BMW", "320"),
        ("RENAULT", "MEGANE"),
    ]:
        for region_idx in range(3):
            apskritis = apskritis_rows[region_idx]
            for _ in range(4):
                seed = f"v{counter}".encode()
                vehicles.append(
                    VehicleSnapshot(
                        snapshot_date=_SNAPSHOT_DATE,
                        marke=marke,
                        komercinis_pav=model,
                        gamybos_metai=2012,
                        rida=20_000,
                        apskritis_id=apskritis.id,
                        vehicle_age_years=10,
                        soft_identity_hash=hashlib.sha256(seed + b"-soft").digest(),
                        row_hash=hashlib.sha256(seed + b"-row").digest(),
                    )
                )
                counter += 1
    session.add_all(vehicles)

    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="test://e2e-fixture",
            row_count_in=len(vehicles),
            row_count_loaded=len(vehicles),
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


@pytest.mark.asyncio
async def test_phase1_full_pipeline_e2e(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    """T14 e2e — all 5 endpoints + the empty-state 404 contract."""
    await _seed_user(async_db_session)
    await _seed_full_pipeline(async_db_session)
    await _login(http_client)

    # 1. /catalog — 2 items (matches our seed).
    catalog = await http_client.get("/api/v1/parts/catalog")
    assert catalog.status_code == 200, catalog.text
    assert len(catalog.json()["items"]) == 2

    # 2. /demand — items with code + name_en joined.
    demand = await http_client.get("/api/v1/parts/demand")
    assert demand.status_code == 200, demand.text
    body = demand.json()
    assert body["snapshot_date"] == "2026-04-01"
    assert all("code" in item and "name_en" in item for item in body["items"])

    # 3. /demand/top-by-region — sorted desc.
    top_region = await http_client.get("/api/v1/parts/demand/top-by-region?part_id=1")
    assert top_region.status_code == 200, top_region.text
    counts = [it["eligible_now"] for it in top_region.json()["items"]]
    assert counts == sorted(counts, reverse=True)

    # 4. /demand/top-by-brand — sorted desc.
    top_brand = await http_client.get("/api/v1/parts/demand/top-by-brand?part_id=1")
    assert top_brand.status_code == 200, top_brand.text
    counts = [it["eligible_now"] for it in top_brand.json()["items"]]
    assert counts == sorted(counts, reverse=True)

    # 5. /demand/summary — 4 KPI fields populated.
    summary = await http_client.get("/api/v1/parts/demand/summary")
    assert summary.status_code == 200, summary.text
    summary_body = summary.json()
    assert summary_body["total_fleet_count"] == 48  # 4 brands x 3 regions x 4
    assert summary_body["total_vehicles_overdue"] >= 1
    assert summary_body["top_part"] is not None
    assert summary_body["top_region"] is not None

    # ---- Empty-state path: truncate parts_demand_estimate ----
    await async_db_session.execute(delete(PartsDemandEstimate))
    await async_db_session.commit()

    # /catalog still works (independent of materialization).
    catalog2 = await http_client.get("/api/v1/parts/catalog")
    assert catalog2.status_code == 200
    assert len(catalog2.json()["items"]) == 2

    # The 4 demand-side endpoints all return 404 byte-exact.
    for url in [
        "/api/v1/parts/demand",
        "/api/v1/parts/demand/top-by-region?part_id=1",
        "/api/v1/parts/demand/top-by-brand?part_id=1",
        "/api/v1/parts/demand/summary",
    ]:
        resp = await http_client.get(url)
        assert resp.status_code == 404, f"{url}: {resp.status_code} {resp.text}"
        assert resp.json() == {"detail": "no snapshots ingested yet"}, url

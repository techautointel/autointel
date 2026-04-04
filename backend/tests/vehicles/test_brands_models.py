"""Integration tests for ``GET /api/v1/vehicles/brands`` (REQ-1) +
``GET /api/v1/vehicles/models`` (REQ-2) — dashboard-brand-model T02.

Drives the new lookup endpoints through ``httpx.AsyncClient(transport=
ASGITransport(app=app))`` against the testcontainer Postgres. Mirrors
the harness used by ``backend/tests/vehicles/test_fuel_emissions_stats.py``:
auth-cookie acquisition, DB-session override, login_rate_limiter no-op.

Coverage matrix (per ``docs/specs/dashboard-brand-model/tasks.md`` § T02):

* ``/brands`` populated → at least one brand from the fixture appears
  with the correct count; sorted by ``brand`` ASC (case-insensitive).
* ``/brands?prefix=B`` → only brands starting with ``B``
  (case-insensitive ``ILIKE 'B%'``).
* ``/brands`` ``prefix`` >40 chars → 422.
* ``/brands`` ``limit`` >500 → 422.
* ``/brands`` empty-DB → 404 byte-exact body
  ``{"detail": "no snapshots ingested yet"}``.
* ``/models?brand=BMW`` → only models for brand ``BMW`` in the fixture.
* ``/models`` without ``brand`` → 422.
* ``/models?brand=BMW&brand=AUDI`` → models for both brands; sorted by
  ``(brand ASC, model ASC)``.
* ``/models`` ``limit`` >1000 → 422.
* ``/models`` empty-DB → 404 byte-exact.
* Auth: unauthenticated → 401 (mirrors ``/snapshots/latest``).

Snapshot date is pinned to ``2026-01-01`` for determinism.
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
# ``create_all`` (mirrors the sibling test_fuel_emissions_stats.py harness).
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
_BRANDS = f"{_API}/vehicles/brands"
_MODELS = f"{_API}/vehicles/models"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-brand-model-lookups-user@example.com"
_TEST_PASSWORD = "Vehicles-BrandModel-T02-Secret"

# 15-row hand-crafted fixture authored in T01 (sibling task). Brand
# distribution: BMW (2), AUDI (2), TOYOTA (2), TESLA (2), VOLVO (2),
# MERCEDES (1), PEUGEOT (1), LADA (1), NISSAN (1), RENAULT (1) — 10
# distinct brands; well-bounded for the T02 lookup tests.
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-brand-model.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Shared test helpers — copied verbatim from the sibling-spec test module
# ``backend/tests/vehicles/test_fuel_emissions_stats.py``.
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
    """Ingest the 15-row sample-brand-model.csv fixture at 2026-01-01."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )


# ---------------------------------------------------------------------------
# Auth — unauthenticated callers get 401 BEFORE any other validation.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_brands_without_cookie_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """REQ-1 auth: GET ``/brands`` without a session cookie → 401."""
    response = await http_client.get(_BRANDS)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_models_without_cookie_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """REQ-2 auth: GET ``/models?brand=BMW`` without a session cookie → 401."""
    response = await http_client.get(f"{_MODELS}?brand=BMW")
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# REQ-1: ``/brands`` populated → distinct brands with counts, sorted ASC.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_brands_populated_returns_distinct_brands_with_counts(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with the 10 distinct brands + counts.

    Body shape: ``{snapshot_date, items: [{brand, count}, ...]}`` sorted
    ASC by ``brand`` (case-insensitive). Asserts the BMW entry has
    ``count == 2`` (X5 + 320) and that the sort order is alphabetical.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_BRANDS)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    assert len(items) == 10  # 10 distinct brands in the fixture

    for item in items:
        assert set(item.keys()) == {"brand", "count"}

    # Sort order: alphabetical ASC (case-insensitive).
    brand_names = [item["brand"] for item in items]
    assert brand_names == sorted(brand_names, key=str.lower), (
        f"brands must be sorted ASC case-insensitive, got {brand_names!r}"
    )

    # BMW has 2 rows in the fixture (X5 + 320).
    bmw_entries = [item for item in items if item["brand"] == "BMW"]
    assert len(bmw_entries) == 1
    assert bmw_entries[0]["count"] == 2


# ---------------------------------------------------------------------------
# REQ-1: ``prefix=B`` filter — case-insensitive ILIKE 'B%'.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_brands_prefix_filter_case_insensitive(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?prefix=B`` → only brands starting with ``B`` (case-insensitive).

    Fixture brands starting with B: ``BMW``. Lower-case ``b`` MUST behave
    identically (the prefix match is case-insensitive ILIKE).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_BRANDS}?prefix=B")
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert {item["brand"] for item in items} == {"BMW"}

    # Lower-case prefix MUST behave identically (ILIKE is case-insensitive).
    response_lower = await http_client.get(f"{_BRANDS}?prefix=b")
    assert response_lower.status_code == 200
    assert response_lower.json()["items"] == items


# ---------------------------------------------------------------------------
# REQ-9: prefix > 40 chars → 422 (validator enforces 0..40 length range).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_brands_prefix_over_40_chars_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?prefix`` >40 chars → 422 BEFORE SQL runs (REQ-9 acceptance #4)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    long_prefix = "X" * 41
    response = await http_client.get(f"{_BRANDS}?prefix={long_prefix}")
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# REQ-9: limit > 500 → 422 on /brands (cap is 500 per REQ-1 acceptance).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_brands_limit_over_500_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?limit=501`` → 422 (the cap is 500 per REQ-1 acceptance)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_BRANDS}?limit=501")
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# REQ-7 / REQ-9 empty-DB-404 — byte-exact body matches /snapshots/latest.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_brands_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_BRANDS)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-2: ``/models?brand=BMW`` → models constrained to BMW.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_models_single_brand_returns_only_that_brand(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?brand=BMW`` → only models registered under BMW in the fixture.

    BMW has 2 models (X5 + 320). Asserts both are returned with count==1
    each, and that no model from another brand leaks in.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_MODELS}?brand=BMW")
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    for item in items:
        assert set(item.keys()) == {"brand", "model", "count"}
        assert item["brand"] == "BMW"

    model_names = sorted(item["model"] for item in items)
    assert model_names == sorted(["X5", "320"])


# ---------------------------------------------------------------------------
# REQ-2: ``brand`` is REQUIRED — 422 when absent.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_models_without_brand_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``/models`` without the required ``brand`` query param → 422."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_MODELS)
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# REQ-2: multi-value ``brand`` — repeated query keys; sort (brand ASC, model ASC).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_models_multiple_brands_returns_union_sorted(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?brand=BMW&brand=AUDI`` → models for both brands; sorted by
    ``(brand ASC, model ASC)`` (case-insensitive)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_MODELS}?brand=BMW&brand=AUDI")
    assert response.status_code == 200, response.text
    items = response.json()["items"]

    # All items from one of the two brands.
    assert {item["brand"] for item in items} == {"AUDI", "BMW"}

    # Sort order: (brand ASC, model ASC).
    pairs = [(item["brand"], item["model"]) for item in items]
    assert pairs == sorted(pairs, key=lambda p: (p[0].lower(), p[1].lower())), (
        f"models must be sorted by (brand ASC, model ASC), got {pairs!r}"
    )


# ---------------------------------------------------------------------------
# REQ-9: limit > 1000 → 422 on /models (cap is 1000 per REQ-2 acceptance).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_models_limit_over_1000_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?limit=1001`` on ``/models`` → 422 (the cap is 1000)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_MODELS}?brand=BMW&limit=1001")
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_models_prefix_over_40_chars_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``/models`` prefix >40 chars → 422 (same length cap as ``/brands``)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    long_prefix = "X" * 41
    response = await http_client.get(f"{_MODELS}?brand=BMW&prefix={long_prefix}")
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# REQ-7 empty-DB-404 — same byte-exact body as /snapshots/latest.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_models_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_MODELS}?brand=BMW")
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# Models prefix filter — case-insensitive ILIKE.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_models_prefix_filter_narrows_results(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?brand=BMW&prefix=X`` → only models starting with ``X`` for BMW.

    BMW models in the fixture: X5 + 320. ``prefix=X`` must yield only X5.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_MODELS}?brand=BMW&prefix=X")
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert {item["model"] for item in items} == {"X5"}

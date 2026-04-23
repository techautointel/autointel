"""Integration tests for the ``limit`` widening of
``GET /api/v1/vehicles/stats/top-brands`` (feature-fleet-overview-trends
REQ-2).

Coverage matrix (per ``docs/specs/feature-fleet-overview-trends/tasks.md``
§ T03 + § T04):

* **Backward-compat regression** (REQ-2 acceptance #2 (a)): calling
  ``/stats/top-brands`` with NO ``limit`` query param returns the
  existing top-20 + ``Other`` envelope — byte-equivalent to the
  ``dashboard-brand-model`` REQ-3 contract. This test MUST pass against
  the pre-widening code (anchors the baseline) and continue passing
  after T04 widens the helper signature.
* **``limit=10`` happy path** (REQ-2 acceptance #2 (b)): calling
  ``?limit=10`` against a fixture with >10 distinct brands returns
  ≤11 entries with a final ``{"brand": "Other", "count": ...}`` row.
* **422 boundaries** (REQ-2 acceptance #2 (c)): ``limit=0`` and
  ``limit=21`` each return 422.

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
_STATS_TOP_BRANDS = f"{_API}/vehicles/stats/top-brands"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-trends-top-brands-user@example.com"
_TEST_PASSWORD = "Vehicles-Trends-T03-Secret"

# 17-row fixture with 12 distinct brands so the ``Other`` rollup at
# limit=10 fires (12 > 10 → final ``Other`` bucket sums brands 11..12).
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-stats.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Shared test helpers — copied from sibling test files.
# ---------------------------------------------------------------------------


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
# T03 — Backward-compat regression: NO ``limit`` query param → existing
# top-20 + ``Other`` contract byte-equivalent to ``dashboard-brand-model``
# REQ-3. Anchors the baseline before T04 widens the endpoint.
#
# Fixture has 12 distinct brands → ≤20, so ``Other`` is OMITTED at the
# default limit. Body keys are ``{"snapshot_date", "items"}`` byte-exact
# (no ``applied_filters`` because no filter axes populated).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_top_brands_no_limit_backward_compat(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """No-``limit`` call returns the existing top-20 + ``Other`` envelope.

    The 17-row sample-stats.csv fixture carries 12 distinct brands; under
    the default limit of 20, the response surfaces all 12 brands sorted
    by count desc and OMITS the ``Other`` row (≤20 distinct brands).
    The ``applied_filters`` envelope key is OMITTED (no filters
    supplied — ``response_model_exclude_defaults=True`` on the route).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_TOP_BRANDS)
    assert response.status_code == 200, response.text
    body = response.json()

    # Body keys are exactly the legacy 2-key envelope.
    assert set(body.keys()) == {"snapshot_date", "items"}, (
        f"no-filter /stats/top-brands must omit applied_filters; "
        f"got keys {sorted(body.keys())!r}"
    )
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # 12 distinct brands → 12 items, no Other.
    assert len(items) == 12
    assert len(items) <= 21
    brands = [item["brand"] for item in items]
    assert "Other" not in brands, (
        f"Other bucket MUST be omitted when ≤20 distinct brands match; got {brands!r}"
    )
    # Counts non-increasing.
    counts = [item["count"] for item in items]
    assert counts == sorted(counts, reverse=True), (
        f"items must be sorted by count desc; got {counts!r}"
    )


# ---------------------------------------------------------------------------
# T04 — limit=10 happy path: 11 entries (top-10 + ``Other``) when the
# fixture has 12 distinct brands. The final entry MUST be the ``Other``
# rollup carrying the sum of counts beyond rank 10.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_top_brands_limit_10_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?limit=10`` against a fixture with 12 distinct brands → 11 items
    with a final ``Other`` bucket summing rank-11 + rank-12 counts.

    Fixture brand counts (sample-stats.csv): BMW=3, AUDI=2, TOYOTA=2,
    TESLA=2, VOLVO=1, MERCEDES=1, PEUGEOT=1, LADA=1, NISSAN=1,
    RENAULT=1, FORD=1, OPEL=1. Top-10 by count desc captures 10 brands;
    the remaining 2 brands fold into the ``Other`` row whose count
    equals 1+1=2.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_TOP_BRANDS}?limit=10")
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 11, (
        f"limit=10 with >10 brands must yield 11 items; got {len(items)}"
    )
    assert items[-1]["brand"] == "Other", f"21st item must be Other; got {items[-1]!r}"
    # Top-10 sorted by count desc.
    counts = [item["count"] for item in items[:10]]
    assert counts == sorted(counts, reverse=True)
    # Other count = sum of rank-11 + rank-12 = 1+1 = 2.
    assert items[-1]["count"] == 2


# ---------------------------------------------------------------------------
# T04 — 422 boundaries on ``limit``.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_top_brands_limit_zero_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?limit=0`` returns 422 (Pydantic ge=1 boundary)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_TOP_BRANDS}?limit=0")
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_top_brands_limit_21_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?limit=21`` returns 422 (Pydantic le=20 boundary)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_TOP_BRANDS}?limit=21")
    assert response.status_code == 422, response.text

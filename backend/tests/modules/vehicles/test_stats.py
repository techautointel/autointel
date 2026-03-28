"""T01 — Integration tests for ``GET /api/v1/vehicles/stats/total`` (REQ-1, REQ-7).

Drives the new aggregate-stats read API for the Fleet Overview Dashboard
through ``httpx.AsyncClient(transport=ASGITransport(app=app))`` against
the testcontainer Postgres. Mirrors the harness used by
``backend/tests/modules/vehicles/test_routes.py`` (auth-cookie acquisition,
DB-session override, login_rate_limiter no-op) so the tests share the
same surface.

T01 ships **only** the ``/stats/total`` endpoint. T02 / T03 layer the
remaining 5 stats endpoints onto this same module + helpers.

Coverage matrix (T01):

* **Populated**: ingest the 10-row ``sample-stats.csv`` fixture; assert
  body shape + ``total_active`` / ``total_deregistered`` / ``total``
  match the fixture's split.
* **Empty DB**: no ingest; assert 404 with body
  ``{"detail": "no snapshots ingested yet"}`` (byte-exact match to
  ``/snapshots/latest``).
* **Auth**: GET without a session cookie → 401 (mirrors REQ-5).
* **Explicit ``snapshot_date``**: pin a non-existent date; 200 with all
  three counts == 0 (no 404 when explicitly pinned per the design's
  pre-resolved decision).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

# Module-scope imports register the tables on ``Base.metadata`` BEFORE the
# ``async_test_engine`` fixture runs ``create_all``.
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
_STATS_TOTAL = f"{_API}/vehicles/stats/total"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-stats-user@example.com"
_TEST_PASSWORD = "Vehicles-Stats-T01-Secret"

# The ~10-row hand-crafted CSV fixture lives next to this test module so
# it can be ingested via :func:`stream_ingest` against the testcontainer.
# Spread across the 6 dimensions per REQ-13: 2 categories (M1+N1), 2 fuels
# (Dyzelinas+Benzinas), both owner types, 2 counties (VIL+KAU), 4 distinct
# GAMYBOS_METAI values, 8 active (DAE_STATUSAS=T) + 2 deregistered (=N).
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-stats.csv"


# ---------------------------------------------------------------------------
# Shared test helpers (auth-cookie acquisition mirrors test_routes.py).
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


# ---------------------------------------------------------------------------
# REQ-1: populated DB → 200 with the fixture's active / deregistered / total split.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_total_returns_active_deregistered_total_after_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with the three counts matching the fixture's split.

    The fixture has 8 rows with ``DAE_STATUSAS = "T"`` (active) and 2 with
    ``DAE_STATUSAS = "N"`` (deregistered) for a total of 10 rows.
    """
    from app.modules.vehicles.services import stream_ingest

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_TOTAL)
    assert response.status_code == 200, response.text
    body = response.json()

    # Body shape per the StatsTotal schema.
    assert set(body.keys()) == {
        "snapshot_date",
        "total_active",
        "total_deregistered",
        "total",
    }
    assert body["snapshot_date"] == "2026-01-01"
    assert body["total_active"] == 8
    assert body["total_deregistered"] == 2
    assert body["total"] == 10


# ---------------------------------------------------------------------------
# REQ-7: empty DB (no snapshots ingested) → 404 with the byte-exact body.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_total_returns_404_when_no_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}``.

    The body MUST be byte-exact-equal to ``/snapshots/latest``'s 404
    body so the dashboard's ``/snapshots/latest`` 404-detection path can
    treat both endpoints uniformly.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_TOTAL)
    assert response.status_code == 404, response.text
    body = response.json()
    assert body == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# Auth: GET without a session cookie → 401 (mirrors /snapshots/latest).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_total_without_cookie_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """Calling GET ``/stats/total`` without an auth cookie → 401."""
    response = await http_client.get(_STATS_TOTAL)
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Explicit snapshot_date pin → 200 with zero counts (no 404 when explicit).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_total_explicit_nonexistent_snapshot_date_returns_zeros(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?snapshot_date=YYYY-MM-DD`` for a non-existent date → 200 with all zeros.

    Per the design's pre-resolved decision: when ``snapshot_date`` IS
    supplied but the snapshot has 0 rows (e.g. typo'd date), the endpoint
    returns 200 with zero counts (NOT 404). The explicit pin shifts the
    burden of existence-checking to the caller. 404 is reserved for the
    "no snapshots ingested yet" empty-state signal.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_TOTAL}?snapshot_date=2099-12-31")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_date"] == "2099-12-31"
    assert body["total_active"] == 0
    assert body["total_deregistered"] == 0
    assert body["total"] == 0

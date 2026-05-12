"""T06 — Read API ``GET /api/v1/ev/stations`` integration tests.

Cover REQ-6 acceptance:

1. Shape: ``Page[StationSummary]`` envelope (``items`` / ``total`` /
   ``page`` / ``page_size``); each item carries the REQ-6 acceptance
   fields (``id``, ``site_id``, ``operator_name``, ``address``,
   ``municipality``, ``county``, ``latitude``, ``longitude``,
   ``connector_count``, ``available_count``,
   ``latest_status_observed_at``).
2. Auth: anonymous request → 401 (no session cookie).
3. Filters: ``operator``, ``municipality``, ``county``,
   ``connector_type``, ``current_type`` exercised on the catalog
   fixture; multi-value via repeated query key.
4. ``status`` filter: latest-per-connector status filter — a station
   passes iff ANY connector's latest status matches.
5. ``bbox`` filter: ``bbox=minLng,minLat,maxLng,maxLat`` returns only
   stations inside the box.
6. Pagination math: ``page`` + ``page_size`` walk through the items
   correctly; ``page_size`` above the ``Page[T]`` cap returns 422.
7. Cache hit: two identical calls share a 60s-TTL Redis entry; the
   second call MUST NOT trigger the service function (spy via
   ``unittest.mock.patch.object`` on ``list_stations``).

Harness mirrors ``tests/parts/test_routes.py``: an ``async_db_session``
fixture seeds + commits, then an ``http_client`` fixture builds an
``httpx.AsyncClient`` against ``app.main.app`` with the DB dependency
overridden to share the same session.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

from app.modules.auth.models import User
from app.modules.ev_charging.models import (
    EvConnector,
    EvIngestionRun,
    EvStation,
    EvStatusSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_LOGIN = "/api/v1/auth/login"
_TEST_EMAIL = "ev-routes-user@example.com"
_TEST_PASSWORD = "Ev-Routes-T06-Secret"
_STATIONS_URL = "/api/v1/ev/stations"

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------


async def _seed_user(session: AsyncSession) -> User:
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=_TEST_EMAIL, password=_TEST_PASSWORD))
    await session.commit()
    return user


class _InMemoryRedis:
    """Minimal in-process stand-in for ``redis.asyncio.Redis``.

    Implements only the surface the routes consume: ``get`` and
    ``set(... ex=...)`` (the route uses ``client.set(key, value, ex=ttl)``
    not ``setex``). Stores bytes verbatim; ignores TTL (tests don't
    advance time). Lets the cache-hit test exercise the wrapper
    without needing a live Redis password.
    """

    def __init__(self) -> None:
        self._store: dict[str, bytes] = {}

    async def get(self, key: str) -> bytes | None:
        return self._store.get(key)

    async def set(
        self,
        key: str,
        value: bytes | str,
        *,
        ex: int | None = None,
    ) -> None:
        self._store[key] = value if isinstance(value, bytes) else value.encode()

    async def aclose(self) -> None:
        return None


def _build_client(
    session: AsyncSession, redis_stub: _InMemoryRedis | None = None
) -> AsyncClient:
    from app.core.db import get_db
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter

    # IMPORTANT: reference ``get_redis_cache`` via the routes module —
    # NOT via a fresh ``from app.core.redis import get_redis_cache``.
    # ``tests/core/test_redis_setup_integration.py`` does
    # ``sys.modules.pop("app.core.redis")`` between tests, which means
    # the module-level ``Depends(get_redis_cache)`` captured by the
    # route at import time is a DIFFERENT function object from what
    # a fresh import returns. The dependency_overrides dict is keyed
    # by ``id()`` of the original function, so we must use the same
    # binding the route closed over.
    from app.modules.ev_charging.routes import (
        get_redis_cache as route_get_redis_cache,
    )

    # One stub per client so the cache survives across requests within
    # a single test but is fresh per test.
    shared_stub = redis_stub if redis_stub is not None else _InMemoryRedis()

    async def _override_get_db():
        yield session

    async def _noop_rate_limit() -> None:
        return None

    async def _override_redis():
        yield shared_stub

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[login_rate_limiter] = _noop_rate_limit
    app.dependency_overrides[route_get_redis_cache] = _override_redis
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


# ---------------------------------------------------------------------------
# Catalog + status seed helpers
# ---------------------------------------------------------------------------


def _now_utc() -> datetime:
    return datetime.now(tz=UTC)


async def _seed_three_stations(session: AsyncSession) -> dict[str, int]:
    """Seed three stations covering distinct operators / municipalities /
    counties / connector types / current types / bbox positions.

    Returns a ``{"<site_id>": id}`` mapping for later assertions.
    """
    now = _now_utc()
    # Station 1 — Ignitis ON, Vilnius (centre lat=54.7, lng=25.27).
    s1 = EvStation(
        site_id="EGI-S-101",
        station_id="EGI-ST-101",
        operator_name="Ignitis ON",
        address="Konstitucijos pr. 1",
        municipality="Vilnius",
        county="Vilniaus apskritis",
        latitude=54.704954,
        longitude=25.272475,
        first_seen_at=now,
        last_seen_at=now,
    )
    # Station 2 — Eldrive, Kaunas (lat=54.9, lng=23.9).
    s2 = EvStation(
        site_id="EGI-S-102",
        station_id="EGI-ST-102",
        operator_name="Eldrive",
        address="Laisves al. 50",
        municipality="Kaunas",
        county="Kauno apskritis",
        latitude=54.898521,
        longitude=23.903597,
        first_seen_at=now,
        last_seen_at=now,
    )
    # Station 3 — Tesla, Klaipeda (lat=55.7, lng=21.1).
    s3 = EvStation(
        site_id="EGI-S-103",
        station_id="EGI-ST-103",
        operator_name="Tesla",
        address="Tilzes g. 1",
        municipality="Klaipeda",
        county="Klaipedos apskritis",
        latitude=55.703030,
        longitude=21.144539,
        first_seen_at=now,
        last_seen_at=now,
    )
    session.add_all([s1, s2, s3])
    await session.flush()

    # Connectors per station.
    c1a = EvConnector(
        station_id=s1.id,
        connector_index=1,
        connector_type="Type 2",
        current_type="AC",
        power_kw=Decimal("22.00"),
        voltage=230,
        amperage=32,
    )
    c1b = EvConnector(
        station_id=s1.id,
        connector_index=2,
        connector_type="CCS",
        current_type="DC",
        power_kw=Decimal("50.00"),
        voltage=400,
        amperage=125,
    )
    c2 = EvConnector(
        station_id=s2.id,
        connector_index=1,
        connector_type="Type 2",
        current_type="AC",
        power_kw=Decimal("11.00"),
        voltage=230,
        amperage=16,
    )
    c3 = EvConnector(
        station_id=s3.id,
        connector_index=1,
        connector_type="Tesla",
        current_type="DC",
        power_kw=Decimal("250.00"),
        voltage=480,
        amperage=500,
    )
    session.add_all([c1a, c1b, c2, c3])
    await session.flush()

    await session.commit()
    return {
        "EGI-S-101": s1.id,
        "EGI-S-102": s2.id,
        "EGI-S-103": s3.id,
        "c1a": c1a.id,
        "c1b": c1b.id,
        "c2": c2.id,
        "c3": c3.id,
    }


async def _seed_status_snapshots(
    session: AsyncSession,
    connector_ids: dict[str, int],
) -> None:
    """Seed status snapshots covering the latest-per-connector edges.

    - c1a (Ignitis/Type 2/AC): latest = AVAILABLE.
    - c1b (Ignitis/CCS/DC): latest = OCCUPIED (older AVAILABLE).
    - c2 (Eldrive/Type 2/AC): latest = OUT_OF_SERVICE.
    - c3 (Tesla/Tesla/DC): NO status rows (test the LEFT-JOIN path).
    """
    now = _now_utc()
    older = now - timedelta(hours=1)

    run = EvIngestionRun(
        started_at=now,
        finished_at=now,
        source_url="test://status-seed",
        feed_kind="status",
        status_rows_inserted=0,
    )
    session.add(run)
    await session.flush()

    snapshots = [
        # c1a: older AVAILABLE then latest AVAILABLE.
        EvStatusSnapshot(
            connector_id=connector_ids["c1a"],
            status="AVAILABLE",
            observed_at=older,
            ingestion_run_id=run.id,
        ),
        EvStatusSnapshot(
            connector_id=connector_ids["c1a"],
            status="AVAILABLE",
            observed_at=now,
            ingestion_run_id=run.id,
        ),
        # c1b: older AVAILABLE then latest OCCUPIED.
        EvStatusSnapshot(
            connector_id=connector_ids["c1b"],
            status="AVAILABLE",
            observed_at=older,
            ingestion_run_id=run.id,
        ),
        EvStatusSnapshot(
            connector_id=connector_ids["c1b"],
            status="OCCUPIED",
            observed_at=now,
            ingestion_run_id=run.id,
        ),
        # c2: latest OUT_OF_SERVICE.
        EvStatusSnapshot(
            connector_id=connector_ids["c2"],
            status="OUT_OF_SERVICE",
            observed_at=now,
            ingestion_run_id=run.id,
        ),
    ]
    session.add_all(snapshots)
    await session.commit()


# ---------------------------------------------------------------------------
# REQ-6 #2: anonymous → 401
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stations_anonymous_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """REQ-6 / Constraints: anonymous request → 401."""
    response = await http_client.get(_STATIONS_URL)
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# REQ-6 #1: shape — Page envelope + 11 fields per StationSummary
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stations_shape_page_envelope(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: Page[StationSummary] envelope + 11 fields per item."""
    await _seed_user(async_db_session)
    ids = await _seed_three_stations(async_db_session)
    await _seed_status_snapshots(async_db_session, ids)
    await _login(http_client)

    response = await http_client.get(_STATIONS_URL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body.keys()) == {"items", "total", "page", "page_size"}
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 50

    # Each item carries the 11 acceptance fields.
    expected_keys = {
        "id",
        "site_id",
        "operator_name",
        "address",
        "municipality",
        "county",
        "latitude",
        "longitude",
        "connector_count",
        "available_count",
        "latest_status_observed_at",
    }
    for item in body["items"]:
        assert set(item.keys()) == expected_keys

    # Pin one station's computed counts: Ignitis ON has 2 connectors,
    # 1 AVAILABLE (c1a) + 1 OCCUPIED (c1b) → available_count == 1.
    by_site = {it["site_id"]: it for it in body["items"]}
    assert by_site["EGI-S-101"]["connector_count"] == 2
    assert by_site["EGI-S-101"]["available_count"] == 1
    # Tesla has 1 connector with NO status rows → available_count == 0
    # and latest_status_observed_at is None.
    assert by_site["EGI-S-103"]["connector_count"] == 1
    assert by_site["EGI-S-103"]["available_count"] == 0
    assert by_site["EGI-S-103"]["latest_status_observed_at"] is None


# ---------------------------------------------------------------------------
# REQ-6 #3: filters — operator / municipality / county / connector_type /
#                     current_type, multi-value via repeated key
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stations_filter_operator_single(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATIONS_URL}?operator=Ignitis ON")
    assert response.status_code == 200, response.text
    sites = [it["site_id"] for it in response.json()["items"]]
    assert sites == ["EGI-S-101"]


@pytest.mark.asyncio
async def test_stations_filter_operator_multi(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: multi-value filters via repeated query key."""
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATIONS_URL}?operator=Ignitis ON&operator=Eldrive"
    )
    assert response.status_code == 200, response.text
    sites = sorted(it["site_id"] for it in response.json()["items"])
    assert sites == ["EGI-S-101", "EGI-S-102"]


@pytest.mark.asyncio
async def test_stations_filter_municipality(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATIONS_URL}?municipality=Kaunas")
    assert response.status_code == 200, response.text
    sites = [it["site_id"] for it in response.json()["items"]]
    assert sites == ["EGI-S-102"]


@pytest.mark.asyncio
async def test_stations_filter_county(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATIONS_URL}?county=Klaipedos apskritis")
    assert response.status_code == 200, response.text
    sites = [it["site_id"] for it in response.json()["items"]]
    assert sites == ["EGI-S-103"]


@pytest.mark.asyncio
async def test_stations_filter_connector_type(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """A station passes iff ANY connector has the matching type."""
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    # Two stations have a Type 2 connector (Ignitis ON + Eldrive).
    response = await http_client.get(f"{_STATIONS_URL}?connector_type=Type 2")
    assert response.status_code == 200, response.text
    sites = sorted(it["site_id"] for it in response.json()["items"])
    assert sites == ["EGI-S-101", "EGI-S-102"]


@pytest.mark.asyncio
async def test_stations_filter_current_type(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """A station passes iff ANY connector matches the current_type."""
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    # DC: Ignitis ON (CCS connector) + Tesla.
    response = await http_client.get(f"{_STATIONS_URL}?current_type=DC")
    assert response.status_code == 200, response.text
    sites = sorted(it["site_id"] for it in response.json()["items"])
    assert sites == ["EGI-S-101", "EGI-S-103"]


# ---------------------------------------------------------------------------
# REQ-6 #4: status filter — station passes if ANY connector's latest matches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stations_filter_status_latest_match(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: ``status`` filter applies the latest per-connector status.

    - c1a's latest is AVAILABLE → station EGI-S-101 passes.
    - c1b's latest is OCCUPIED (older was AVAILABLE — must NOT match).
    - c2's latest is OUT_OF_SERVICE.
    - c3 has no status rows.

    Therefore ``status=AVAILABLE`` returns ONLY EGI-S-101; ``status=
    OCCUPIED`` returns only EGI-S-101 too (c1b's latest OCCUPIED counts
    at the station level); ``status=OUT_OF_SERVICE`` returns EGI-S-102.
    """
    await _seed_user(async_db_session)
    ids = await _seed_three_stations(async_db_session)
    await _seed_status_snapshots(async_db_session, ids)
    await _login(http_client)

    # AVAILABLE → only EGI-S-101.
    response = await http_client.get(f"{_STATIONS_URL}?status=AVAILABLE")
    assert response.status_code == 200, response.text
    sites = sorted(it["site_id"] for it in response.json()["items"])
    assert sites == ["EGI-S-101"]

    # OCCUPIED → only EGI-S-101 (c1b's latest is OCCUPIED).
    response = await http_client.get(f"{_STATIONS_URL}?status=OCCUPIED")
    assert response.status_code == 200, response.text
    sites = sorted(it["site_id"] for it in response.json()["items"])
    assert sites == ["EGI-S-101"]

    # OUT_OF_SERVICE → only EGI-S-102.
    response = await http_client.get(f"{_STATIONS_URL}?status=OUT_OF_SERVICE")
    assert response.status_code == 200, response.text
    sites = sorted(it["site_id"] for it in response.json()["items"])
    assert sites == ["EGI-S-102"]


# ---------------------------------------------------------------------------
# REQ-6 #5: bbox filter — minLng,minLat,maxLng,maxLat
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stations_filter_bbox(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: ``bbox=24.0,54.0,25.5,55.0`` returns only stations inside.

    - EGI-S-101 (54.7, 25.27) → inside.
    - EGI-S-102 (54.9, 23.9) → lng below minLng → outside.
    - EGI-S-103 (55.7, 21.1) → both lat and lng outside.
    """
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATIONS_URL}?bbox=24.0,54.0,25.5,55.0")
    assert response.status_code == 200, response.text
    sites = [it["site_id"] for it in response.json()["items"]]
    assert sites == ["EGI-S-101"]


# ---------------------------------------------------------------------------
# REQ-6 #6: pagination math + page_size cap
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stations_pagination(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: page=1, page_size=2 returns 2 of 3 stations; page=2 returns 1."""
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    page_1 = await http_client.get(f"{_STATIONS_URL}?page=1&page_size=2")
    assert page_1.status_code == 200, page_1.text
    body_1 = page_1.json()
    assert body_1["total"] == 3
    assert body_1["page"] == 1
    assert body_1["page_size"] == 2
    assert len(body_1["items"]) == 2

    page_2 = await http_client.get(f"{_STATIONS_URL}?page=2&page_size=2")
    assert page_2.status_code == 200, page_2.text
    body_2 = page_2.json()
    assert body_2["total"] == 3
    assert body_2["page"] == 2
    assert body_2["page_size"] == 2
    assert len(body_2["items"]) == 1

    # No overlap across pages.
    page_1_sites = {it["site_id"] for it in body_1["items"]}
    page_2_sites = {it["site_id"] for it in body_2["items"]}
    assert page_1_sites.isdisjoint(page_2_sites)
    assert page_1_sites | page_2_sites == {"EGI-S-101", "EGI-S-102", "EGI-S-103"}


@pytest.mark.asyncio
async def test_stations_page_size_too_large_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: ``page_size > 200`` is rejected per ``Page[T]`` semantics.

    ``Page[T]`` declares ``page_size: int = Field(ge=1, le=100)``; the
    route's Query validator pins the same cap so the API returns 422
    without ever reaching the service.
    """
    await _seed_user(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATIONS_URL}?page_size=500")
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# REQ-6 #7: Redis cache wrapper — second identical call MUST NOT hit DB
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stations_cache_hit_skips_service_call(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: the route caches Page payload in Redis (TTL=60s).

    Two identical calls: the service function ``list_stations`` is
    invoked exactly ONCE; the second call returns the cached blob
    without re-hitting the DB.
    """
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    from app.modules.ev_charging import services as ev_services

    real = ev_services.list_stations
    spy = AsyncMock(side_effect=real)

    with patch.object(ev_services, "list_stations", spy):
        # First call: cache miss → service invoked once.
        r1 = await http_client.get(_STATIONS_URL)
        assert r1.status_code == 200, r1.text
        # Second identical call: cache hit → service NOT re-invoked.
        r2 = await http_client.get(_STATIONS_URL)
        assert r2.status_code == 200, r2.text
        assert r1.json() == r2.json()

        # The route consults the cache before delegating to the
        # service; second identical call must short-circuit.
        assert spy.await_count == 1

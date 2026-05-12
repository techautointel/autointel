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

import contextlib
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


def _station_detail_url(station_id: int | str) -> str:
    """Build the ``/api/v1/ev/stations/{id}`` URL for the detail route (T07)."""
    return f"/api/v1/ev/stations/{station_id}"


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


# ---------------------------------------------------------------------------
# T07 — REQ-7 station detail (`GET /api/v1/ev/stations/{id}`)
# ---------------------------------------------------------------------------
#
# The selectors below use the ``_stations_id`` infix so the
# ``-k "stations_id"`` filter from the T07 Accept check matches only
# these cases. Each test name follows the
# ``test_stations_id_<scenario>`` pattern to stay both readable and
# selectable.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stations_id_anonymous_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """REQ-7 / Constraints: anonymous detail request → 401."""
    response = await http_client.get(_station_detail_url(1))
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_stations_id_missing_returns_404_with_byte_exact_detail(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7: unknown ``{id}`` → 404 with ``{"detail": "station not found"}``.

    The body MUST be byte-exact per spec acceptance — the openapi-ts
    client's error mapping relies on this.
    """
    await _seed_user(async_db_session)
    await _login(http_client)

    response = await http_client.get(_station_detail_url(999999))
    assert response.status_code == 404
    assert response.json() == {"detail": "station not found"}


@pytest.mark.asyncio
async def test_stations_id_shape_byte_exact_keys(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7: response JSON shape matches the literal in the spec.

    Top-level keys: ``id``, ``site_id``, ``station_id``,
    ``operator_name``, ``operator_phone``, ``operator_url``, ``address``,
    ``municipality``, ``county``, ``latitude``, ``longitude``,
    ``last_updated``, ``connectors``.

    Each connector carries: ``id``, ``connector_index``,
    ``connector_type``, ``power_kw``, ``current_type``, ``voltage``,
    ``amperage``, ``latest_status``, ``latest_status_observed_at``,
    ``recent_history``. Each ``recent_history`` row carries: ``status``,
    ``observed_at``.
    """
    await _seed_user(async_db_session)
    ids = await _seed_three_stations(async_db_session)
    await _seed_status_snapshots(async_db_session, ids)
    await _login(http_client)

    station_id = ids["EGI-S-101"]
    response = await http_client.get(_station_detail_url(station_id))
    assert response.status_code == 200, response.text
    body = response.json()

    expected_top_keys = {
        "id",
        "site_id",
        "station_id",
        "operator_name",
        "operator_phone",
        "operator_url",
        "address",
        "municipality",
        "county",
        "latitude",
        "longitude",
        "last_updated",
        "connectors",
    }
    assert set(body.keys()) == expected_top_keys

    assert body["id"] == station_id
    assert body["site_id"] == "EGI-S-101"
    assert body["station_id"] == "EGI-ST-101"
    assert body["operator_name"] == "Ignitis ON"
    assert body["address"] == "Konstitucijos pr. 1"
    assert body["municipality"] == "Vilnius"
    assert body["county"] == "Vilniaus apskritis"
    assert body["latitude"] == 54.704954
    assert body["longitude"] == 25.272475

    # Two connectors per the fixture (c1a + c1b).
    assert len(body["connectors"]) == 2
    # Connectors are ordered by ``connector_index`` ascending so the
    # frontend can render them deterministically.
    indices = [c["connector_index"] for c in body["connectors"]]
    assert indices == sorted(indices)

    expected_connector_keys = {
        "id",
        "connector_index",
        "connector_type",
        "power_kw",
        "current_type",
        "voltage",
        "amperage",
        "latest_status",
        "latest_status_observed_at",
        "recent_history",
    }
    for connector in body["connectors"]:
        assert set(connector.keys()) == expected_connector_keys
        # Each recent_history row carries exactly two fields.
        for row in connector["recent_history"]:
            assert set(row.keys()) == {"status", "observed_at"}

    # Latest status per connector is surfaced verbatim from the latest
    # snapshot — c1a's latest is AVAILABLE; c1b's latest is OCCUPIED.
    by_index = {c["connector_index"]: c for c in body["connectors"]}
    assert by_index[1]["latest_status"] == "AVAILABLE"
    assert by_index[2]["latest_status"] == "OCCUPIED"
    # Each connector has 2 historical rows in the fixture seed.
    assert len(by_index[1]["recent_history"]) == 2
    assert len(by_index[2]["recent_history"]) == 2


@pytest.mark.asyncio
async def test_stations_id_connector_without_status_returns_nulls(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7: a connector with NO status rows surfaces null latest +
    empty ``recent_history``.

    Station EGI-S-103 (Tesla) has one connector and no snapshots in the
    fixture seed — exercises the LEFT-JOIN edge.
    """
    await _seed_user(async_db_session)
    ids = await _seed_three_stations(async_db_session)
    await _seed_status_snapshots(async_db_session, ids)
    await _login(http_client)

    station_id = ids["EGI-S-103"]
    response = await http_client.get(_station_detail_url(station_id))
    assert response.status_code == 200, response.text
    body = response.json()

    assert len(body["connectors"]) == 1
    connector = body["connectors"][0]
    assert connector["latest_status"] is None
    assert connector["latest_status_observed_at"] is None
    assert connector["recent_history"] == []


@pytest.mark.asyncio
async def test_stations_id_recent_history_capped_at_20_desc(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7: ``recent_history`` is capped at the 20 most-recent rows
    per connector, ordered ``observed_at DESC``.

    Seed station EGI-S-101's connector c1a with 25 status rows at
    distinct observed_at offsets; assert exactly 20 rows are returned
    and they correspond to the 20 most recent.
    """
    await _seed_user(async_db_session)
    ids = await _seed_three_stations(async_db_session)
    await _login(http_client)

    # Fresh ingestion-run audit row so the FK is satisfied.
    run = EvIngestionRun(
        started_at=_now_utc(),
        finished_at=_now_utc(),
        source_url="test://recent-history-seed",
        feed_kind="status",
        status_rows_inserted=0,
    )
    async_db_session.add(run)
    await async_db_session.flush()

    base = _now_utc()
    snapshots = [
        EvStatusSnapshot(
            connector_id=ids["c1a"],
            status=f"STATUS-{i:02d}",
            # Older rows have larger negative offsets — STATUS-24 is the
            # MOST recent (i=24 → now); STATUS-00 is the OLDEST.
            observed_at=base - timedelta(minutes=24 - i),
            ingestion_run_id=run.id,
        )
        for i in range(25)
    ]
    async_db_session.add_all(snapshots)
    await async_db_session.commit()

    station_id = ids["EGI-S-101"]
    response = await http_client.get(_station_detail_url(station_id))
    assert response.status_code == 200, response.text
    body = response.json()

    by_index = {c["connector_index"]: c for c in body["connectors"]}
    history = by_index[1]["recent_history"]

    # Capped at 20.
    assert len(history) == 20

    # Ordered observed_at DESC.
    observed_at_values = [row["observed_at"] for row in history]
    assert observed_at_values == sorted(observed_at_values, reverse=True)

    # The 20 rows are the MOST RECENT 20 — STATUS-05 .. STATUS-24
    # (oldest five — STATUS-00..STATUS-04 — are dropped).
    statuses = [row["status"] for row in history]
    assert statuses[0] == "STATUS-24"  # most recent
    assert statuses[-1] == "STATUS-05"  # 20th-most-recent
    assert "STATUS-04" not in statuses
    assert "STATUS-00" not in statuses


@pytest.mark.asyncio
async def test_stations_id_cache_hit_skips_service_call(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7: detail route caches the response in Redis with TTL=60s.

    Two identical GETs: ``get_station`` is invoked exactly ONCE; the
    second call returns the cached blob without re-hitting the DB.
    Mirrors the T06 ``list_stations`` cache spy pattern.
    """
    await _seed_user(async_db_session)
    ids = await _seed_three_stations(async_db_session)
    await _login(http_client)

    from app.modules.ev_charging import services as ev_services

    real = ev_services.get_station
    spy = AsyncMock(side_effect=real)

    with patch.object(ev_services, "get_station", spy):
        url = _station_detail_url(ids["EGI-S-101"])
        r1 = await http_client.get(url)
        assert r1.status_code == 200, r1.text
        r2 = await http_client.get(url)
        assert r2.status_code == 200, r2.text
        assert r1.json() == r2.json()
        assert spy.await_count == 1


# ---------------------------------------------------------------------------
# T08 — REQ-8 + REQ-9 stats endpoints
# ---------------------------------------------------------------------------
#
# Cover the four stats routes:
#
# - ``/stats/summary`` — REQ-8 KPI payload (status-derived; cache TTL 60s).
# - ``/stats/by-operator`` — REQ-9 bucket payload (catalog-only; cache TTL 600s).
# - ``/stats/by-municipality`` — REQ-9 bucket payload (catalog-only; cache TTL 600s).
# - ``/stats/by-connector-type`` — REQ-9 bucket payload (catalog-only; cache TTL 600s).
#
# Each test name uses the ``test_stats_<route>_<scenario>`` pattern so the
# selectors are unambiguous.
# ---------------------------------------------------------------------------


_STATS_SUMMARY_URL = "/api/v1/ev/stats/summary"
_STATS_BY_OPERATOR_URL = "/api/v1/ev/stats/by-operator"
_STATS_BY_MUNICIPALITY_URL = "/api/v1/ev/stats/by-municipality"
_STATS_BY_CONNECTOR_TYPE_URL = "/api/v1/ev/stats/by-connector-type"


@pytest.mark.asyncio
async def test_stats_summary_anonymous_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """REQ-8 / Constraints: anonymous request → 401."""
    response = await http_client.get(_STATS_SUMMARY_URL)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_stats_summary_shape_and_values(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-8: ``GET /stats/summary`` returns the KPI payload.

    The seed fixture has 3 stations + 4 connectors:
    - c1a (AC, 22 kW) latest AVAILABLE
    - c1b (DC, 50 kW) latest OCCUPIED
    - c2 (AC, 11 kW) latest OUT_OF_SERVICE
    - c3 (DC, 250 kW) — no status rows

    Expectations:
    - ``station_count`` == 3
    - ``connector_count`` == 4
    - ``ac_count`` == 2, ``dc_count`` == 2
    - ``fastest_charger_kw`` == 250.0
    - ``pct_available`` = (1 AVAILABLE) / (3 connectors with any status) =
      33.3 to one decimal
    - ``top_operators`` sorted by station_count desc
    """
    await _seed_user(async_db_session)
    ids = await _seed_three_stations(async_db_session)
    await _seed_status_snapshots(async_db_session, ids)
    await _login(http_client)

    response = await http_client.get(_STATS_SUMMARY_URL)
    assert response.status_code == 200, response.text
    body = response.json()

    expected_keys = {
        "station_count",
        "connector_count",
        "pct_available",
        "ac_count",
        "dc_count",
        "fastest_charger_kw",
        "top_operators",
    }
    assert set(body.keys()) == expected_keys

    assert body["station_count"] == 3
    assert body["connector_count"] == 4
    assert body["ac_count"] == 2
    assert body["dc_count"] == 2
    assert body["fastest_charger_kw"] == 250.0
    # 1 AVAILABLE / 3 connectors-with-status = 33.333.. → 33.3
    assert body["pct_available"] == 33.3

    # top_operators: each station has a distinct operator (3 stations,
    # 3 operators), so each operator has station_count=1 and the list
    # is capped at 10. Sorted desc by station_count, but ties left in
    # any deterministic order — assert just the count + payload keys.
    assert isinstance(body["top_operators"], list)
    assert len(body["top_operators"]) == 3
    for entry in body["top_operators"]:
        assert set(entry.keys()) == {"operator_name", "station_count"}


@pytest.mark.asyncio
async def test_stats_summary_pct_available_zero_when_no_status_rows(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-8: ``pct_available = 0.0`` when no status snapshots exist."""
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    # Intentionally skip the status-snapshot seed.
    await _login(http_client)

    response = await http_client.get(_STATS_SUMMARY_URL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pct_available"] == 0.0


@pytest.mark.asyncio
async def test_stats_by_operator_shape_and_sort(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``GET /stats/by-operator`` returns sorted bucket rows.

    Three distinct operators in the fixture; each carries one station.
    Ignitis ON has 2 connectors, Eldrive 1, Tesla 1 → sorted by
    ``connector_count desc`` so Ignitis ON is first.
    """
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_OPERATOR_URL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body.keys()) == {"items"}

    items = body["items"]
    assert len(items) == 3
    # Each item carries the common bucket shape.
    for item in items:
        assert set(item.keys()) == {
            "operator_name",
            "station_count",
            "connector_count",
        }

    # Sorted by connector_count desc — Ignitis ON (2 connectors) first.
    assert items[0]["operator_name"] == "Ignitis ON"
    assert items[0]["connector_count"] == 2
    assert items[0]["station_count"] == 1


@pytest.mark.asyncio
async def test_stats_by_municipality_shape_and_sort(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``GET /stats/by-municipality`` shape + sort.

    Three distinct municipalities; Vilnius (Ignitis ON) is first
    because its station has 2 connectors.
    """
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_MUNICIPALITY_URL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body.keys()) == {"items"}

    items = body["items"]
    assert len(items) == 3
    for item in items:
        assert set(item.keys()) == {
            "municipality",
            "station_count",
            "connector_count",
        }

    assert items[0]["municipality"] == "Vilnius"
    assert items[0]["connector_count"] == 2


@pytest.mark.asyncio
async def test_stats_by_connector_type_shape_and_sort(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``GET /stats/by-connector-type`` shape + sort.

    Fixture connectors: 2 x Type 2, 1 x CCS, 1 x Tesla -> Type 2 first.
    """
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_CONNECTOR_TYPE_URL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body.keys()) == {"items"}

    items = body["items"]
    # 3 distinct connector_type values: Type 2 (2 connectors), CCS (1),
    # Tesla (1).
    assert len(items) == 3
    for item in items:
        assert set(item.keys()) == {
            "connector_type",
            "station_count",
            "connector_count",
        }
    assert items[0]["connector_type"] == "Type 2"
    assert items[0]["connector_count"] == 2


@pytest.mark.asyncio
async def test_stats_by_operator_null_bucket_collapses_to_unknown(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: a NULL ``operator_name`` collapses to ``"Unknown"`` in the bucket key.

    Seed a 4th station with ``operator_name=NULL`` + one connector; the
    response must surface a row with ``operator_name == "Unknown"``.
    """
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)

    now = _now_utc()
    no_op_station = EvStation(
        site_id="EGI-S-200",
        station_id="EGI-ST-200",
        operator_name=None,
        latitude=55.0,
        longitude=24.0,
        first_seen_at=now,
        last_seen_at=now,
    )
    async_db_session.add(no_op_station)
    await async_db_session.flush()
    no_op_connector = EvConnector(
        station_id=no_op_station.id,
        connector_index=1,
        connector_type="Type 2",
        current_type="AC",
        power_kw=Decimal("7.40"),
    )
    async_db_session.add(no_op_connector)
    await async_db_session.commit()

    await _login(http_client)

    response = await http_client.get(_STATS_BY_OPERATOR_URL)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    operator_names = [it["operator_name"] for it in items]
    assert "Unknown" in operator_names
    assert None not in operator_names


@pytest.mark.asyncio
async def test_stats_by_operator_anonymous_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001
    http_client: AsyncClient,
) -> None:
    """REQ-9 / Constraints: anonymous → 401 on /stats/by-operator."""
    response = await http_client.get(_STATS_BY_OPERATOR_URL)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_stats_by_municipality_anonymous_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001
    http_client: AsyncClient,
) -> None:
    """REQ-9 / Constraints: anonymous → 401 on /stats/by-municipality."""
    response = await http_client.get(_STATS_BY_MUNICIPALITY_URL)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_stats_by_connector_type_anonymous_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001
    http_client: AsyncClient,
) -> None:
    """REQ-9 / Constraints: anonymous → 401 on /stats/by-connector-type."""
    response = await http_client.get(_STATS_BY_CONNECTOR_TYPE_URL)
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# T08 — Cache TTL spies (status-derived = 60s; catalog-only = 600s)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_summary_cache_ttl_is_60s(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-8: ``/stats/summary`` Redis entry uses TTL = 60s.

    Spy on the in-memory Redis stub's ``set(... ex=...)`` to capture
    the TTL value used for the cache write. Status-derived endpoints
    use 60s per the spec cache table.
    """
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    # Reach inside the running test client's dependency-override to
    # grab the shared stub so we can spy on its ``set`` method.
    from app.main import app
    from app.modules.ev_charging.routes import (
        get_redis_cache as route_get_redis_cache,
    )

    override = app.dependency_overrides[route_get_redis_cache]
    # ``override`` is the async generator factory; iterate once to get
    # the shared stub instance.
    agen = override()
    stub = await agen.__anext__()
    with contextlib.suppress(StopAsyncIteration):
        await agen.__anext__()

    set_calls: list[tuple[tuple, dict]] = []
    real_set = stub.set

    async def spy_set(key, value, *, ex=None):
        set_calls.append(((key, value), {"ex": ex}))
        return await real_set(key, value, ex=ex)

    stub.set = spy_set  # type: ignore[method-assign]

    response = await http_client.get(_STATS_SUMMARY_URL)
    assert response.status_code == 200, response.text

    # At least one cache write happened with TTL 60s.
    assert any(call[1]["ex"] == 60 for call in set_calls), (
        f"REQ-8: expected ex=60 in {set_calls!r}"
    )


@pytest.mark.asyncio
async def test_stats_by_operator_cache_ttl_is_600s(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``/stats/by-operator`` Redis entry uses TTL = 600s (10 min).

    Catalog-only endpoints — no status join — use the longer 10-min
    TTL per the spec cache table.
    """
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    from app.main import app
    from app.modules.ev_charging.routes import (
        get_redis_cache as route_get_redis_cache,
    )

    override = app.dependency_overrides[route_get_redis_cache]
    agen = override()
    stub = await agen.__anext__()
    with contextlib.suppress(StopAsyncIteration):
        await agen.__anext__()

    set_calls: list[tuple[tuple, dict]] = []
    real_set = stub.set

    async def spy_set(key, value, *, ex=None):
        set_calls.append(((key, value), {"ex": ex}))
        return await real_set(key, value, ex=ex)

    stub.set = spy_set  # type: ignore[method-assign]

    response = await http_client.get(_STATS_BY_OPERATOR_URL)
    assert response.status_code == 200, response.text

    assert any(call[1]["ex"] == 600 for call in set_calls), (
        f"REQ-9: expected ex=600 in {set_calls!r}"
    )


@pytest.mark.asyncio
async def test_stats_by_municipality_cache_ttl_is_600s(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``/stats/by-municipality`` Redis entry uses TTL = 600s."""
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    from app.main import app
    from app.modules.ev_charging.routes import (
        get_redis_cache as route_get_redis_cache,
    )

    override = app.dependency_overrides[route_get_redis_cache]
    agen = override()
    stub = await agen.__anext__()
    with contextlib.suppress(StopAsyncIteration):
        await agen.__anext__()

    set_calls: list[tuple[tuple, dict]] = []
    real_set = stub.set

    async def spy_set(key, value, *, ex=None):
        set_calls.append(((key, value), {"ex": ex}))
        return await real_set(key, value, ex=ex)

    stub.set = spy_set  # type: ignore[method-assign]

    response = await http_client.get(_STATS_BY_MUNICIPALITY_URL)
    assert response.status_code == 200, response.text

    assert any(call[1]["ex"] == 600 for call in set_calls), (
        f"REQ-9: expected ex=600 in {set_calls!r}"
    )


@pytest.mark.asyncio
async def test_stats_by_connector_type_cache_ttl_is_600s(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``/stats/by-connector-type`` Redis entry uses TTL = 600s."""
    await _seed_user(async_db_session)
    await _seed_three_stations(async_db_session)
    await _login(http_client)

    from app.main import app
    from app.modules.ev_charging.routes import (
        get_redis_cache as route_get_redis_cache,
    )

    override = app.dependency_overrides[route_get_redis_cache]
    agen = override()
    stub = await agen.__anext__()
    with contextlib.suppress(StopAsyncIteration):
        await agen.__anext__()

    set_calls: list[tuple[tuple, dict]] = []
    real_set = stub.set

    async def spy_set(key, value, *, ex=None):
        set_calls.append(((key, value), {"ex": ex}))
        return await real_set(key, value, ex=ex)

    stub.set = spy_set  # type: ignore[method-assign]

    response = await http_client.get(_STATS_BY_CONNECTOR_TYPE_URL)
    assert response.status_code == 200, response.text

    assert any(call[1]["ex"] == 600 for call in set_calls), (
        f"REQ-9: expected ex=600 in {set_calls!r}"
    )


# ---------------------------------------------------------------------------
# T09 — Backend integration: 401 matrix + cross-endpoint end-to-end flow
# ---------------------------------------------------------------------------
#
# T09 boundary is intentionally narrow: this test module is the only
# allowed code surface for T09. The matrix below pins REQ-7 / Constraints
# (every ``/api/v1/ev/*`` endpoint is auth-gated; anonymous → 401) in a
# single parametrized row so any future endpoint addition that forgets
# the auth dependency trips the matrix as well as the per-endpoint test.
#
# The end-to-end flow test exercises REQ-3 / REQ-4 / REQ-6 / REQ-7 /
# REQ-8 / REQ-9 in a single pass:
#
#   1. ``ingest_catalog(catalog-sample.xml)`` populates ``ev_station`` +
#      ``ev_connector`` from the vendored DATEX II fixture.
#   2. ``ingest_status(status-sample.xml)`` appends per-connector
#      snapshots referencing the freshly-ingested connectors.
#   3. Each of the 6 read endpoints is invoked exactly once via the
#      in-process ``AsyncClient``; the assertion budget is shape + at
#      least one non-empty row per endpoint.
#
# Final-gate findings (row counts, cache observations, any unexpected
# warnings) land in ``docs/specs/ev-charging-infrastructure/notes.md``
# under "### T09 notes" after this test goes green.
# ---------------------------------------------------------------------------


CATALOG_FIXTURE = FIXTURES_DIR / "catalog-sample.xml"
STATUS_FIXTURE = FIXTURES_DIR / "status-sample.xml"


_EV_AUTH_GATED_ENDPOINTS: tuple[tuple[str, str], ...] = (
    ("/api/v1/ev/stations", "GET /api/v1/ev/stations"),
    ("/api/v1/ev/stations/1", "GET /api/v1/ev/stations/{id}"),
    ("/api/v1/ev/stats/summary", "GET /api/v1/ev/stats/summary"),
    ("/api/v1/ev/stats/by-operator", "GET /api/v1/ev/stats/by-operator"),
    ("/api/v1/ev/stats/by-municipality", "GET /api/v1/ev/stats/by-municipality"),
    (
        "/api/v1/ev/stats/by-connector-type",
        "GET /api/v1/ev/stats/by-connector-type",
    ),
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [path for path, _label in _EV_AUTH_GATED_ENDPOINTS],
    ids=[label for _path, label in _EV_AUTH_GATED_ENDPOINTS],
)
async def test_ev_endpoints_anonymous_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
    path: str,
) -> None:
    """T09 / REQ-7 / Constraints: every ``/api/v1/ev/*`` endpoint is auth-gated.

    Parametrized over all 6 read endpoints (3 GROUP BY stats, the KPI
    summary, the stations list, the station detail). Anonymous request
    (no session cookie set on the client) MUST return 401. The matrix
    is the load-bearing pin for the auth contract — any new endpoint
    that forgets ``Depends(current_active_user)`` trips here.
    """
    response = await http_client.get(path)
    assert response.status_code == 401, (
        f"{path} returned {response.status_code} (body={response.text!r}); "
        "expected 401 for anonymous access"
    )


@pytest.mark.asyncio
async def test_t09_end_to_end_flow_catalog_status_then_six_endpoints(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """T09 end-to-end flow:

    1. ``ingest_catalog(catalog-sample.xml)`` populates the catalog
       tables from the vendored DATEX II fragment (3 stations, 7
       connectors).
    2. ``ingest_status(status-sample.xml)`` appends per-connector
       status snapshots referencing the freshly-ingested connectors
       (7 rows; the fixture covers all 5 known statuses plus one
       unknown ``BUSY``).
    3. Each of the 6 read endpoints is invoked exactly once; the
       assertion budget is shape + at least one non-empty row per
       endpoint.

    Mirrors REQ-3 / REQ-4 / REQ-6 / REQ-7 / REQ-8 / REQ-9 in a single
    integration sweep — the backend final-gate per the T09 task brief.
    """
    from app.modules.ev_charging.services import ingest_catalog, ingest_status

    # 1. Ingest catalog → 3 stations, 7 connectors.
    await _seed_user(async_db_session)
    catalog_result = await ingest_catalog(async_db_session, CATALOG_FIXTURE)
    assert catalog_result.stations_seen == 3, (
        f"catalog ingest stations_seen={catalog_result.stations_seen!r}; expected 3"
    )
    assert catalog_result.connectors_seen == 7, (
        f"catalog ingest connectors_seen={catalog_result.connectors_seen!r}; expected 7"
    )

    # 2. Ingest status → 7 rows (catalog-sample.xml has 7 connectors
    #    spread over the 3 stations and the status-sample.xml fixture
    #    publishes a status row per connector).
    status_result = await ingest_status(async_db_session, STATUS_FIXTURE)
    assert status_result.status_rows_inserted == 7, (
        f"status ingest rows_inserted={status_result.status_rows_inserted!r}; expected 7"
    )

    await _login(http_client)

    # 3a. /stations — paginated list.
    r_stations = await http_client.get("/api/v1/ev/stations")
    assert r_stations.status_code == 200, r_stations.text
    body = r_stations.json()
    assert set(body.keys()) == {"items", "total", "page", "page_size"}
    assert body["total"] == 3, body
    assert len(body["items"]) >= 1
    # Each item carries the 11 acceptance fields.
    sample = body["items"][0]
    assert {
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
    } <= set(sample.keys())

    # 3b. /stations/{id} — pick a real id from the list above.
    station_id = body["items"][0]["id"]
    r_detail = await http_client.get(f"/api/v1/ev/stations/{station_id}")
    assert r_detail.status_code == 200, r_detail.text
    detail = r_detail.json()
    assert detail["id"] == station_id
    assert len(detail["connectors"]) >= 1
    # At least one connector has a latest_status surfaced from the
    # status ingest (the status fixture published a row per connector).
    assert any(c["latest_status"] is not None for c in detail["connectors"]), (
        "expected at least one connector with a non-null latest_status; "
        f"connectors={detail['connectors']!r}"
    )

    # 3c. /stats/summary — KPI payload.
    r_summary = await http_client.get("/api/v1/ev/stats/summary")
    assert r_summary.status_code == 200, r_summary.text
    summary = r_summary.json()
    assert summary["station_count"] == 3, summary
    assert summary["connector_count"] == 7, summary
    # At least one connector reports AVAILABLE in the status fixture
    # (station 101 connector 1 + station 103 connector 2), so
    # pct_available > 0.0.
    assert summary["pct_available"] > 0.0, summary
    assert isinstance(summary["top_operators"], list)
    assert len(summary["top_operators"]) >= 1

    # 3d. /stats/by-operator — bucket sorted by connector_count desc.
    r_op = await http_client.get("/api/v1/ev/stats/by-operator")
    assert r_op.status_code == 200, r_op.text
    op_items = r_op.json()["items"]
    assert len(op_items) >= 1
    # Ignitis ON has 3 connectors → first when sorted by connector_count.
    assert op_items[0]["connector_count"] >= 1
    # The catalog fixture preserves "  Ignitis ON  " whitespace verbatim;
    # the bucket key is the verbatim operator_name.
    assert op_items[0]["operator_name"] is not None

    # 3e. /stats/by-municipality.
    r_muni = await http_client.get("/api/v1/ev/stats/by-municipality")
    assert r_muni.status_code == 200, r_muni.text
    muni_items = r_muni.json()["items"]
    assert len(muni_items) >= 1
    assert muni_items[0]["municipality"] is not None
    assert muni_items[0]["connector_count"] >= 1

    # 3f. /stats/by-connector-type.
    r_ct = await http_client.get("/api/v1/ev/stats/by-connector-type")
    assert r_ct.status_code == 200, r_ct.text
    ct_items = r_ct.json()["items"]
    assert len(ct_items) >= 1
    assert ct_items[0]["connector_type"] is not None
    assert ct_items[0]["connector_count"] >= 1

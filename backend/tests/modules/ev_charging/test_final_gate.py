"""T18 — Final-gate cross-REQ integration test for ``ev-charging-infrastructure``.

This is the spec's **executable contract** per the data-ingestion-tp T13
pattern: a single integration test (one fixture, multiple top-level
``@pytest.mark.asyncio`` cases) that exercises every backend REQ via
observable behaviour. It is the last gate before the spec is declared
complete; subsequent feature specs build on the schema, ingestion,
endpoints, and Celery wiring verified here.

Coverage matrix (one assertion block per REQ):

* **REQ-1**: 4 ev_charging tables (``ev_station``, ``ev_connector``,
  ``ev_status_snapshot``, ``ev_ingestion_run``) are present in the live
  test schema (queried via ``pg_tables``).
* **REQ-2**: 7 indexes are present in the live test schema (queried via
  ``pg_indexes``) — 4 on ``ev_station`` (operator_name, municipality,
  county, lat_lng), 2 on ``ev_connector`` (connector_type, current_type),
  1 on ``ev_status_snapshot`` (connector_id, observed_at).
* **REQ-3**: ingesting the catalog fixture twice keeps ``ev_station`` /
  ``ev_connector`` row counts unchanged on the second run (idempotency
  via ``raw_xml_hash`` skip path).
* **REQ-4**: ingesting the status fixture twice grows ``ev_status_snapshot``
  row counts each time (append-only).
* **REQ-4 / REQ-5**: ``prune_status_snapshots`` deletes ONLY rows older
  than the retention window (e.g. 30 days).
* **REQ-5**: ``celery_app.conf.beat_schedule`` contains exactly the 3
  EV entries (``ingest_ev_catalog``, ``ingest_ev_status``,
  ``prune_ev_status_snapshots``) and each ``task=`` reference resolves
  to a real callable on the Celery app.
* **REQ-6**: ``GET /api/v1/ev/stations`` returns a ``Page[StationSummary]``
  envelope with the 11 acceptance fields per item.
* **REQ-7**: ``GET /api/v1/ev/stations/{id}`` returns the byte-exact
  detail shape (top-level + connectors + recent_history).
* **REQ-8**: ``GET /api/v1/ev/stats/summary`` returns the KPI payload
  with the 7 acceptance keys.
* **REQ-9**: each of the 3 bucket endpoints (``by-operator`` /
  ``by-municipality`` / ``by-connector-type``) returns ``{"items": [...]}``
  with the common bucket shape.
* **REQ-7 / Constraints**: every one of the 5 endpoints returns 401 for
  anonymous requests.
* **REQ-18**: this test, plus the per-task suites, IS the test matrix.

Test seam: same harness as ``test_routes.py`` / ``test_services.py`` —
service-layer ``ingest_catalog`` / ``ingest_status`` direct calls bypass
the CLI; the ``http_client`` fixture overrides ``get_db`` so the
request-scoped session matches the assertions, and overrides
``get_redis_cache`` to an in-process stub so the cache wrapper is
exercised without a live Redis password.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text

from app.modules.auth.models import User
from app.modules.ev_charging.models import (
    EvConnector,
    EvIngestionRun,
    EvStation,
    EvStatusSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Fixture paths
# ---------------------------------------------------------------------------

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CATALOG_FIXTURE = FIXTURES_DIR / "catalog-sample.xml"
STATUS_FIXTURE = FIXTURES_DIR / "status-sample.xml"


# ---------------------------------------------------------------------------
# Auth / harness
# ---------------------------------------------------------------------------

_LOGIN = "/api/v1/auth/login"
_TEST_EMAIL = "ev-final-gate-user@example.com"
_TEST_PASSWORD = "Ev-Final-Gate-T18-Secret"

_STATIONS_URL = "/api/v1/ev/stations"


def _station_detail_url(station_id: int) -> str:
    return f"/api/v1/ev/stations/{station_id}"


_STATS_SUMMARY_URL = "/api/v1/ev/stats/summary"
_STATS_BY_OPERATOR_URL = "/api/v1/ev/stats/by-operator"
_STATS_BY_MUNICIPALITY_URL = "/api/v1/ev/stats/by-municipality"
_STATS_BY_CONNECTOR_TYPE_URL = "/api/v1/ev/stats/by-connector-type"


_ALL_EV_GET_ENDPOINTS: tuple[str, ...] = (
    _STATIONS_URL,
    "/api/v1/ev/stations/1",  # 401 fires before the row lookup
    _STATS_SUMMARY_URL,
    _STATS_BY_OPERATOR_URL,
    _STATS_BY_MUNICIPALITY_URL,
    _STATS_BY_CONNECTOR_TYPE_URL,
)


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

    Mirrors ``tests/modules/ev_charging/test_routes.py::_InMemoryRedis`` —
    implements only the surface the routes consume (``get`` + ``set(...,
    ex=...)``). Lets the test exercise the cache wrapper without needing
    a live Redis instance.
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


def _build_client(session: AsyncSession) -> AsyncClient:
    from app.core.db import get_db
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter
    from app.modules.ev_charging.routes import (
        get_redis_cache as route_get_redis_cache,
    )

    stub = _InMemoryRedis()

    async def _override_get_db():
        yield session

    async def _noop_rate_limit() -> None:
        return None

    async def _override_redis():
        yield stub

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
# REQ-1 — all 4 ev_charging tables exist in the live test schema
# ---------------------------------------------------------------------------

_EV_TABLE_NAMES: tuple[str, ...] = (
    "ev_station",
    "ev_connector",
    "ev_status_snapshot",
    "ev_ingestion_run",
)


@pytest.mark.asyncio
async def test_req1_all_ev_charging_tables_present(
    async_db_session: AsyncSession,
) -> None:
    """REQ-1: all 4 ev_charging tables exist in the live test schema.

    Queried via ``pg_tables`` so the assertion observes the actual
    database schema (the same source-of-truth Alembic / production
    consults). Mirrors the data-ingestion-tp T13 pattern.
    """
    rows = (
        (
            await async_db_session.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"
                )
            )
        )
        .scalars()
        .all()
    )
    present = set(rows)
    missing = set(_EV_TABLE_NAMES) - present
    assert not missing, (
        f"REQ-1: missing ev_charging tables in test schema: {sorted(missing)!r}. "
        f"Present subset: {sorted(present & set(_EV_TABLE_NAMES))!r}"
    )


# ---------------------------------------------------------------------------
# REQ-2 — all 7 ev_charging indexes exist in the live test schema
# ---------------------------------------------------------------------------

# Names match the ORM declarations in models.py __table_args__ — the
# migration's create_index calls stay in lockstep with these names.
_EV_INDEX_NAMES: tuple[str, ...] = (
    # ev_station (4)
    "ix_ev_station_operator_name",
    "ix_ev_station_municipality",
    "ix_ev_station_county",
    "ix_ev_station_lat_lng",
    # ev_connector (2)
    "ix_ev_connector_connector_type",
    "ix_ev_connector_current_type",
    # ev_status_snapshot (1)
    "ix_ev_status_snapshot_connector_observed",
)


@pytest.mark.asyncio
async def test_req2_all_ev_charging_indexes_present(
    async_db_session: AsyncSession,
) -> None:
    """REQ-2: all 7 v1 indexes present (queried via ``pg_indexes``).

    Four on ``ev_station`` (operator_name, municipality, county,
    lat_lng), two on ``ev_connector`` (connector_type, current_type),
    one on ``ev_status_snapshot`` ((connector_id, observed_at)). No
    speculative indexes.
    """
    rows = (
        (
            await async_db_session.execute(
                text(
                    "SELECT indexname FROM pg_indexes WHERE tablename IN "
                    "('ev_station','ev_connector','ev_status_snapshot',"
                    "'ev_ingestion_run')"
                )
            )
        )
        .scalars()
        .all()
    )
    present = set(rows)
    missing = set(_EV_INDEX_NAMES) - present
    assert not missing, (
        f"REQ-2: missing ev_charging indexes in test schema: "
        f"{sorted(missing)!r}. Present: {sorted(present)!r}"
    )


# ---------------------------------------------------------------------------
# REQ-3 — catalog ingest is idempotent (re-ingest unchanged row counts)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req3_catalog_ingest_is_idempotent_on_second_run(
    async_db_session: AsyncSession,
) -> None:
    """REQ-3 acceptance: re-ingesting the same catalog leaves row counts
    unchanged (``raw_xml_hash`` skip path), but emits a fresh
    ``ev_ingestion_run`` audit row per call.
    """
    from app.modules.ev_charging.services import ingest_catalog

    first = await ingest_catalog(async_db_session, CATALOG_FIXTURE)
    second = await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    # Both runs see the same parser output (the fixture is static).
    assert first.stations_seen == 3
    assert second.stations_seen == 3
    assert first.connectors_seen == 7
    assert second.connectors_seen == 7

    # First run: 0 hash-skips (all rows freshly INSERTed). Second run:
    # every station's raw_xml_hash matched → 3 skips.
    assert first.stations_skipped == 0
    assert second.stations_skipped == 3

    # DB row counts unchanged across runs.
    station_count = await async_db_session.scalar(
        select(func.count()).select_from(EvStation)
    )
    connector_count = await async_db_session.scalar(
        select(func.count()).select_from(EvConnector)
    )
    assert station_count == 3
    assert connector_count == 7

    # One ev_ingestion_run row per call.
    run_count = await async_db_session.scalar(
        select(func.count()).select_from(EvIngestionRun)
    )
    assert run_count == 2


# ---------------------------------------------------------------------------
# REQ-4 — status ingest is APPEND-ONLY (row counts grow each run)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req4_status_ingest_is_append_only_on_second_run(
    async_db_session: AsyncSession,
) -> None:
    """REQ-4 acceptance: ingesting the status fixture twice grows
    ``ev_status_snapshot`` row counts each run (append-only). The
    catalog fixture is ingested first so the connector FKs resolve.
    """
    from app.modules.ev_charging.services import ingest_catalog, ingest_status

    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    first = await ingest_status(async_db_session, STATUS_FIXTURE)
    after_first = await async_db_session.scalar(
        select(func.count()).select_from(EvStatusSnapshot)
    )
    assert first.status_rows_inserted == 7
    assert after_first == 7

    second = await ingest_status(async_db_session, STATUS_FIXTURE)
    after_second = await async_db_session.scalar(
        select(func.count()).select_from(EvStatusSnapshot)
    )
    # Append-only: the second run adds 7 more rows on top of the 7
    # already there → 14 total. Unlike the catalog ingest, status
    # ingest never short-circuits or upserts.
    assert second.status_rows_inserted == 7
    assert after_second == 14


# ---------------------------------------------------------------------------
# REQ-4 / REQ-5 — prune deletes only rows older than the retention window
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req4_prune_deletes_only_rows_older_than_retention_window(
    async_db_session: AsyncSession,
) -> None:
    """REQ-5 acceptance: ``prune_status_snapshots(retention_days=30)``
    deletes only rows with ``observed_at < now() - 30 days``.

    Seed three snapshots — at ``now()``, ``now() - 29d``, ``now() - 31d``
    — against a single connector. After the prune only the 31-day-old
    row is gone.
    """
    from app.modules.ev_charging.services import (
        ingest_catalog,
        prune_status_snapshots,
    )

    await ingest_catalog(async_db_session, CATALOG_FIXTURE)
    # Grab the first connector + ingestion run to satisfy the FKs.
    connector_id = await async_db_session.scalar(select(EvConnector.id))
    assert connector_id is not None

    run = EvIngestionRun(
        started_at=datetime.now(tz=UTC),
        finished_at=datetime.now(tz=UTC),
        source_url="test://prune-seed",
        feed_kind="status",
        status_rows_inserted=0,
    )
    async_db_session.add(run)
    await async_db_session.flush()

    now = datetime.now(tz=UTC)
    fresh = EvStatusSnapshot(
        connector_id=connector_id,
        status="AVAILABLE",
        observed_at=now,
        ingestion_run_id=run.id,
    )
    edge = EvStatusSnapshot(
        connector_id=connector_id,
        status="OCCUPIED",
        observed_at=now - timedelta(days=29),
        ingestion_run_id=run.id,
    )
    old = EvStatusSnapshot(
        connector_id=connector_id,
        status="REMOVED",
        observed_at=now - timedelta(days=31),
        ingestion_run_id=run.id,
    )
    async_db_session.add_all([fresh, edge, old])
    await async_db_session.commit()

    deleted = await prune_status_snapshots(async_db_session, retention_days=30)
    assert deleted == 1, (
        f"REQ-5: prune must delete exactly the 1 row older than 30 days; "
        f"reported {deleted!r} deletions"
    )

    remaining_statuses = sorted(
        (
            await async_db_session.execute(
                select(EvStatusSnapshot.status).where(
                    EvStatusSnapshot.connector_id == connector_id
                )
            )
        )
        .scalars()
        .all()
    )
    # 31-day-old REMOVED row is gone; the two newer rows survive.
    assert remaining_statuses == ["AVAILABLE", "OCCUPIED"]


# ---------------------------------------------------------------------------
# REQ-5 — Celery beat schedule has exactly 3 EV entries
# ---------------------------------------------------------------------------


def test_req5_celery_beat_schedule_has_three_ev_entries() -> None:
    """REQ-5 acceptance: the beat schedule contains exactly the 3 EV
    entries: ``ingest_ev_catalog`` (every 6h), ``ingest_ev_status``
    (every 5min), ``prune_ev_status_snapshots`` (daily). Each ``task=``
    reference resolves to a real callable on the Celery app.
    """
    from app.core.celery import celery_app

    schedule = celery_app.conf.beat_schedule
    expected_entries = {
        "ingest_ev_catalog": "girena.ev_charging.ingest_catalog",
        "ingest_ev_status": "girena.ev_charging.ingest_status",
        "prune_ev_status_snapshots": "girena.ev_charging.prune_status_snapshots",
    }
    for entry_key, expected_task_name in expected_entries.items():
        assert entry_key in schedule, (
            f"REQ-5: beat schedule missing entry {entry_key!r}; "
            f"found keys: {sorted(schedule.keys())!r}"
        )
        entry = schedule[entry_key]
        assert entry["task"] == expected_task_name, (
            f"REQ-5: beat entry {entry_key!r} references "
            f"{entry['task']!r}; expected {expected_task_name!r}"
        )

    # Force-import the tasks module so each ``task=`` reference is
    # registered on the Celery app (autodiscovery already wires this at
    # boot; the explicit import is belt-and-braces).
    celery_app.loader.import_default_modules()
    import app.modules.ev_charging.tasks  # noqa: F401

    for entry_key, expected_task_name in expected_entries.items():
        assert expected_task_name in celery_app.tasks, (
            f"REQ-5: beat entry {entry_key!r} references "
            f"{expected_task_name!r} which is NOT registered on the "
            "Celery app (typo or missing autodiscovery wiring)"
        )


# ---------------------------------------------------------------------------
# REQ-6 / 7 / 8 / 9 — composite end-to-end flow: hit every endpoint once
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req6_7_8_9_end_to_end_flow_through_all_five_endpoints(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Cross-REQ flow: ingest catalog + status, then hit each of the 6
    read endpoints exactly once via the in-process test client. Assert
    shape per REQ-6/7/8/9 acceptance.

    Six endpoints because REQ-9 declares THREE bucket routes
    (by-operator, by-municipality, by-connector-type); plus REQ-6
    (list), REQ-7 (detail), REQ-8 (summary).
    """
    from app.modules.ev_charging.services import ingest_catalog, ingest_status

    await _seed_user(async_db_session)

    # Ingest the vendored fixtures end-to-end.
    catalog = await ingest_catalog(async_db_session, CATALOG_FIXTURE)
    assert catalog.stations_seen == 3
    assert catalog.connectors_seen == 7

    status = await ingest_status(async_db_session, STATUS_FIXTURE)
    assert status.status_rows_inserted == 7

    await _login(http_client)

    # REQ-6: list endpoint shape — Page envelope + 11 acceptance fields.
    r_stations = await http_client.get(_STATIONS_URL)
    assert r_stations.status_code == 200, r_stations.text
    body = r_stations.json()
    assert set(body.keys()) == {"items", "total", "page", "page_size"}
    assert body["total"] == 3
    assert body["page"] == 1
    expected_item_keys = {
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
        assert set(item.keys()) == expected_item_keys, (
            f"REQ-6: item keys mismatch: {set(item.keys())!r}"
        )

    # REQ-7: detail endpoint shape — top-level + connectors + recent_history.
    station_id = body["items"][0]["id"]
    r_detail = await http_client.get(_station_detail_url(station_id))
    assert r_detail.status_code == 200, r_detail.text
    detail = r_detail.json()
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
    assert set(detail.keys()) == expected_top_keys, (
        f"REQ-7: top-level keys mismatch: {set(detail.keys())!r}"
    )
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
    assert len(detail["connectors"]) >= 1
    for connector in detail["connectors"]:
        assert set(connector.keys()) == expected_connector_keys, (
            f"REQ-7: connector keys mismatch: {set(connector.keys())!r}"
        )
        for row in connector["recent_history"]:
            assert set(row.keys()) == {"status", "observed_at"}

    # REQ-7: a 404 path with the byte-exact detail body.
    r_404 = await http_client.get(_station_detail_url(999_999))
    assert r_404.status_code == 404
    assert r_404.json() == {"detail": "station not found"}

    # REQ-8: summary KPI payload — 7 acceptance keys.
    r_summary = await http_client.get(_STATS_SUMMARY_URL)
    assert r_summary.status_code == 200, r_summary.text
    summary = r_summary.json()
    expected_summary_keys = {
        "station_count",
        "connector_count",
        "pct_available",
        "ac_count",
        "dc_count",
        "fastest_charger_kw",
        "top_operators",
    }
    assert set(summary.keys()) == expected_summary_keys
    assert summary["station_count"] == 3
    assert summary["connector_count"] == 7
    # At least one connector reports AVAILABLE in the status fixture,
    # so pct_available > 0.0.
    assert summary["pct_available"] > 0.0
    for entry in summary["top_operators"]:
        assert set(entry.keys()) == {"operator_name", "station_count"}

    # REQ-9: 3 bucket endpoints — common shape + sorted by connector_count desc.
    for url, bucket_key in (
        (_STATS_BY_OPERATOR_URL, "operator_name"),
        (_STATS_BY_MUNICIPALITY_URL, "municipality"),
        (_STATS_BY_CONNECTOR_TYPE_URL, "connector_type"),
    ):
        response = await http_client.get(url)
        assert response.status_code == 200, response.text
        bucket_body = response.json()
        assert set(bucket_body.keys()) == {"items"}
        items = bucket_body["items"]
        assert len(items) >= 1
        for item in items:
            assert set(item.keys()) == {
                bucket_key,
                "station_count",
                "connector_count",
            }, f"REQ-9: bucket keys mismatch on {url}: {set(item.keys())!r}"
        # Sorted by connector_count desc.
        connector_counts = [it["connector_count"] for it in items]
        assert connector_counts == sorted(connector_counts, reverse=True), (
            f"REQ-9: {url} items not sorted by connector_count desc: {connector_counts!r}"
        )


# ---------------------------------------------------------------------------
# REQ-7 / Constraints — every endpoint returns 401 anonymous (5 routes;
# the 3 bucket routes share the same auth dep so the matrix asserts each
# explicitly).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _ALL_EV_GET_ENDPOINTS)
async def test_constraints_all_ev_endpoints_return_401_anonymous(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
    path: str,
) -> None:
    """REQ-7 / Constraints: every ``/api/v1/ev/*`` endpoint is auth-gated.

    Parametrized over all 6 paths (stations list + station detail + 4
    stats endpoints). Anonymous request (no session cookie) must return
    401. This is the load-bearing matrix pin — any new endpoint that
    forgets ``Depends(current_active_user)`` trips here.
    """
    response = await http_client.get(path)
    assert response.status_code == 401, (
        f"{path} returned {response.status_code} (body={response.text!r}); "
        "expected 401 for anonymous access"
    )

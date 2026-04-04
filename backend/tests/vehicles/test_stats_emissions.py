"""T02 + T03 — Integration tests for the emissions-widget stats endpoints
(fleet-overview-emissions-widgets REQ-1, REQ-2, REQ-3, REQ-4).

Drives the new aggregate-stats read API for the Powertrain + Emission-
Standard widgets through ``httpx.AsyncClient(transport=ASGITransport(app=app))``
against the testcontainer Postgres. Mirrors the harness used by
``backend/tests/modules/vehicles/test_stats.py``.

T02 ships ``/stats/by-powertrain``. T03 layers
``/stats/by-emission-standard`` plus an SQL/Python parity test
(``test_sql_python_parity_emission_standard``) onto this same module +
helpers — the parity test is **load-bearing** for the cross-dashboard
contract (``dashboard-fuel-emissions`` consumes both the SQL endpoint and
the Python helper, so SQL ↔ Python drift would silently break that
consumer).

Coverage matrix:

* **Populated** (T02 + T03): ingest the 14-row ``sample-emissions.csv``
  fixture; assert body shape, the FIXED 4-bucket order ``["BEV",
  "Hybrid", "ICE", "Unknown"]`` for powertrain, and the FIXED 8-bucket
  order ``["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5", "Euro 6",
  "Other", "Unknown"]`` for emission standard, per-bucket counts,
  zero-count buckets included.
* **Empty DB** (T02 + T03): no ingest; assert 404 with byte-exact body
  ``{"detail": "no snapshots ingested yet"}`` (matches
  ``/snapshots/latest`` per spec REQ-3).
* **Auth** (T02 + T03): GET without a session cookie → 401 (REQ-4).
* **SQL ↔ Python parity** (T03): for each row in the fixture, project
  the SQL ``CASE WHEN`` bucket label per row and compare to
  ``bucket_emission_standard(stored_value)`` from ``services.py``. The
  two implementations must agree on every row.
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
_STATS_BY_POWERTRAIN = f"{_API}/vehicles/stats/by-powertrain"
_STATS_BY_EMISSION_STANDARD = f"{_API}/vehicles/stats/by-emission-standard"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-emissions-user@example.com"
_TEST_PASSWORD = "Vehicles-Emissions-T02-Secret"

# 14-row hand-crafted fixture authored in T01. Spans all 4 powertrain
# buckets AND all 8 emission-standard buckets so a single ingest exercises
# both endpoints. T02 only asserts the powertrain split.
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-emissions.csv"


# ---------------------------------------------------------------------------
# Shared test helpers — copied from
# backend/tests/modules/vehicles/test_stats.py (auth-cookie acquisition,
# DB-session override, login_rate_limiter no-op).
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
# REQ-1 (powertrain populated): ingest fixture → 200 with 4 buckets in
# fixed order ``["BEV", "Hybrid", "ICE", "Unknown"]``, zero-count buckets
# INCLUDED.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_powertrain_populated_returns_4_buckets_in_fixed_order(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with exactly 4 buckets in FIXED order.

    The 14-row ``sample-emissions.csv`` fixture (T01) maps to:

    * ``BEV``     → 2 rows (TESLA MODEL3 + NISSAN LEAF; ELEKTRINE_TP=Y)
    * ``Hybrid``  → 2 rows (TOYOTA PRIUS + VOLVO XC60;
                              HIBRIDINES_TP_KATEGORIJA=P, ELEKTRINE_TP=N)
    * ``ICE``     → 8 rows (FIAT, RENAULT, PEUGEOT, OPEL, SKODA, BMW,
                              FORD, MERCEDES — DEGALAI set + neither EV
                              flag)
    * ``Unknown`` → 2 rows (LADA SAMARA: DEGALAI=``--``;
                              ZAZ 1102: all three relevant fields empty)

    Per REQ-1 acceptance the response items list is ALWAYS 4 items long
    in the fixed order ``["BEV", "Hybrid", "ICE", "Unknown"]`` — even if
    a bucket had zero rows in the snapshot it would STILL appear with
    ``count: 0`` (mirrors the ``stats_by_age`` stable-bucket rule). This
    test does not happen to have a zero-count bucket, but the order +
    bucket-count assertions are byte-exact regardless.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_POWERTRAIN)
    assert response.status_code == 200, response.text
    body = response.json()

    # Body shape per the StatsByPowertrain schema.
    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # Each item shape: only powertrain + count (no description_en).
    for item in items:
        assert set(item.keys()) == {"powertrain", "count"}

    # Byte-exact list comparison — fixed 4-element order, including
    # zero-count buckets if any. The four byte-exact bucket labels
    # (``BEV`` / ``Hybrid`` / ``ICE`` / ``Unknown``) are a cross-dashboard
    # contract — see spec § Constraints.
    assert items == [
        {"powertrain": "BEV", "count": 2},
        {"powertrain": "Hybrid", "count": 2},
        {"powertrain": "ICE", "count": 8},
        {"powertrain": "Unknown", "count": 2},
    ]
    # Sum of counts must equal fixture size.
    assert sum(item["count"] for item in items) == 14


# ---------------------------------------------------------------------------
# REQ-3 (powertrain empty DB): no successful imports yet AND no explicit
# pin → 404 with byte-exact body ``{"detail": "no snapshots ingested yet"}``.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_powertrain_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}`` (byte-exact).

    Mirrors ``/snapshots/latest`` so the dashboard's 404-detection path
    treats the new endpoint uniformly with the existing 6 stats endpoints.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_POWERTRAIN)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-4 (powertrain unauth): GET without a session cookie → 401.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_powertrain_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the engine + dep override
    http_client: AsyncClient,
) -> None:
    """No session cookie → 401 (auth gate via ``current_active_user``).

    Mirrors the auth contract of the 6 existing stats endpoints — every
    endpoint gated behind ``Depends(current_active_user)`` which emits
    401 itself when no valid session cookie is present.
    """
    response = await http_client.get(_STATS_BY_POWERTRAIN)
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# T03 — emission-standard endpoint coverage (REQ-2, REQ-3, REQ-4) + the
# load-bearing SQL/Python parity test that guards the cross-dashboard
# contract from ``services.bucket_emission_standard`` ↔ ``stats`` SQL drift.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_emission_standard_populated_returns_8_buckets_in_fixed_order(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with exactly 8 buckets in FIXED order.

    The 14-row ``sample-emissions.csv`` fixture (T01) maps ``TERSALU_LYGIS``
    values to:

    * ``Euro 1``  → 1 row (FIAT PANDA: ``EURO 1``)
    * ``Euro 2``  → 1 row (RENAULT MEGANE: ``EURO 2``)
    * ``Euro 3``  → 1 row (PEUGEOT 406: ``EURO 3``)
    * ``Euro 4``  → 1 row (OPEL VECTRA: ``EURO4`` — no whitespace,
                            validates ``^EURO\\s*4`` tolerates zero
                            whitespace)
    * ``Euro 5``  → 2 rows (VOLVO XC60 + SKODA FABIA: ``EURO 5``)
    * ``Euro 6``  → 2 rows (TOYOTA PRIUS ``EURO6 AP`` collapses into
                            ``Euro 6`` per the cross-dashboard contract +
                            BMW X5 ``EURO 6``)
    * ``Other``   → 3 rows (TESLA MODEL3 ``STAGE V``, FORD FOCUS ``EEV``,
                            ZAZ 1102 ``Pre-Euro``)
    * ``Unknown`` → 3 rows (NISSAN LEAF empty, MERCEDES SPRINTER ``--``,
                            LADA SAMARA empty — all collapsed to NULL by
                            the ingest's ``_str_or_none`` helper, then
                            bucketed by the SQL ``IS NULL`` branch)

    Per REQ-2 acceptance the items list is ALWAYS 8 items long in the
    fixed order ``["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5",
    "Euro 6", "Other", "Unknown"]`` — even if a bucket had zero rows it
    would STILL appear with ``count: 0`` (mirrors the ``stats_by_age``
    stable-bucket rule). This test does not happen to have a zero-count
    bucket, but the order + bucket-count assertions are byte-exact
    regardless. The eight byte-exact bucket labels are a cross-dashboard
    contract — see spec § Constraints.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_EMISSION_STANDARD)
    assert response.status_code == 200, response.text
    body = response.json()

    # Body shape per the StatsByEmissionStandard schema.
    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # Each item shape: only emission_standard + count (no description_en).
    for item in items:
        assert set(item.keys()) == {"emission_standard", "count"}

    # Byte-exact list comparison — fixed 8-element order, including
    # zero-count buckets if any. The eight byte-exact bucket labels
    # (``Euro 1`` .. ``Euro 6`` / ``Other`` / ``Unknown``) are a
    # cross-dashboard contract — see spec § Constraints.
    assert items == [
        {"emission_standard": "Euro 1", "count": 1},
        {"emission_standard": "Euro 2", "count": 1},
        {"emission_standard": "Euro 3", "count": 1},
        {"emission_standard": "Euro 4", "count": 1},
        {"emission_standard": "Euro 5", "count": 2},
        {"emission_standard": "Euro 6", "count": 2},
        {"emission_standard": "Other", "count": 3},
        {"emission_standard": "Unknown", "count": 3},
    ]
    # Sum of counts must equal fixture size.
    assert sum(item["count"] for item in items) == 14


@pytest.mark.asyncio
async def test_stats_by_emission_standard_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}`` (byte-exact).

    Mirrors ``/snapshots/latest`` so the dashboard's 404-detection path
    treats the new endpoint uniformly with the existing 7 stats endpoints.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_EMISSION_STANDARD)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


@pytest.mark.asyncio
async def test_stats_by_emission_standard_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the engine + dep override
    http_client: AsyncClient,
) -> None:
    """No session cookie → 401 (auth gate via ``current_active_user``).

    Mirrors the auth contract of the 7 existing stats endpoints — every
    endpoint gated behind ``Depends(current_active_user)`` which emits
    401 itself when no valid session cookie is present.
    """
    response = await http_client.get(_STATS_BY_EMISSION_STANDARD)
    assert response.status_code == 401, response.text


@pytest.mark.asyncio
async def test_sql_python_parity_emission_standard(
    async_db_session: AsyncSession,
    http_client: AsyncClient,  # noqa: ARG001 — kept to share the fixture's auth wiring
) -> None:
    """Per-row SQL ``CASE WHEN`` bucket label MUST match the Python helper.

    For every row in ``sample-emissions.csv``, project the SQL bucket
    label via the same CASE expression used by
    :func:`app.modules.vehicles.stats.stats_by_emission_standard` and
    compare to :func:`app.modules.vehicles.services.bucket_emission_standard`
    over the stored ``tersalu_lygis`` value. Both implementations MUST
    agree on every row — guards the cross-dashboard contract from drift
    between the SQL aggregate (consumed by the
    ``/stats/by-emission-standard`` endpoint) and the Python helper
    (imported by ``dashboard-fuel-emissions``).

    Implementation note: the test imports the **internal** SQL CASE
    factory ``_emission_standard_bucket_expr`` from ``stats.py`` to
    guarantee per-row parity uses the **same** SQL expression the
    endpoint uses for its GROUP BY — sidestepping the risk of an
    inline-rewritten test-only CASE drifting from the production CASE.
    """
    from sqlalchemy import select

    from app.modules.vehicles.services import (
        bucket_emission_standard,
        stream_ingest_legacy,
    )
    from app.modules.vehicles.stats import _emission_standard_bucket_expr

    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )

    sql_bucket = _emission_standard_bucket_expr(VehicleSnapshot.tersalu_lygis).label(
        "sql_bucket"
    )
    # ``vehicle_snapshots`` has a composite PK (snapshot_date, row_hash);
    # there is no ``id`` column. Order by ``row_hash`` for a deterministic
    # row sequence in the failure-message tuple — order is purely
    # diagnostic, the parity check is a per-row equality.
    stmt = select(
        VehicleSnapshot.row_hash,
        VehicleSnapshot.tersalu_lygis,
        sql_bucket,
    ).order_by(VehicleSnapshot.row_hash)
    result = await async_db_session.execute(stmt)

    rows = list(result.all())
    # Sanity: the fixture has 14 rows and the ingest must have stored
    # all of them — otherwise the parity check below silently passes.
    assert len(rows) == 14, f"expected 14 rows ingested, got {len(rows)}"

    mismatches: list[tuple[str | None, str, str]] = []
    for row in rows:
        python_bucket = bucket_emission_standard(row.tersalu_lygis)
        if row.sql_bucket != python_bucket:
            mismatches.append((row.tersalu_lygis, row.sql_bucket, python_bucket))
    assert not mismatches, (
        f"SQL/Python emission-standard bucket drift on {len(mismatches)} rows "
        f"(stored_value, sql_bucket, python_bucket): {mismatches!r}"
    )

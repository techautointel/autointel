"""T09 — Integration tests for ``GET /api/v1/vehicles/snapshots`` (REQ-8).

Drives the vehicles read API through ``httpx.AsyncClient(transport=
ASGITransport(app=app))`` against the testcontainer Postgres. Mirrors
the harness used by ``backend/tests/modules/settings/test_routes.py``:

* Seeds users via ``UserManager.create`` so ``current_active_user`` can
  resolve a real user behind a session cookie.
* Overrides ``app.core.db.get_db`` so request-scoped sessions yield the
  test session (the same one the assertions inspect AND the same one
  ``stream_ingest_legacy`` writes through).
* Overrides ``login_rate_limiter`` to a no-op (in-memory bucket would
  otherwise persist across parametrized runs).
* Loads fixtures via ``stream_ingest_legacy`` directly (NOT the CLI) — bypasses
  ``CliRunner`` thread-pool / event-loop issues documented in the auth
  T10 notes.

Coverage matrix:

* **Empty DB**: GET returns an empty Page with ``total=0``.
* **Single snapshot loaded**: GET returns one item with the correct
  ``snapshot_date`` + ``row_count`` + ``imported_at`` + ``status``.
* **Two snapshots loaded**: GET returns two items, sorted newest-first
  by default (per the resolver-helper contract).
* **Pagination caps**: ``page_size > 100`` → 422 from
  :class:`app.core.pagination.TableQuery`.
* **Sort whitelist**: ``sort=invalid_column`` → 422.
* **Auth**: GET without a session cookie → 401 (REQ-5 mirror).
* **OpenAPI**: ``/api/v1/vehicles/snapshots`` is exposed with a ``get``
  operation tagged ``["vehicles"]``.

Test scope: T09 ships ONLY the ``/snapshots`` route. The
``/snapshots/latest`` and ``/lookups/{table}`` routes land in T10/T11.
"""

from __future__ import annotations

from datetime import date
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
    from collections.abc import Callable
    from pathlib import Path

    from sqlalchemy.ext.asyncio import AsyncSession


_API = "/api/v1"
_SNAPSHOTS = f"{_API}/vehicles/snapshots"
_SNAPSHOTS_LATEST = f"{_API}/vehicles/snapshots/latest"
_LOOKUPS = f"{_API}/vehicles/lookups"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-routes-user@example.com"
_TEST_PASSWORD = "Vehicles-T09-Secret"


# ---------------------------------------------------------------------------
# Shared test helpers (auth-cookie acquisition mirrors settings/test_routes).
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
# REQ-8: empty DB → 200 with an empty Page envelope.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_snapshots_returns_empty_page_when_no_ingests(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 200 + ``{items: [], total: 0, page: 1, page_size: 25}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_SNAPSHOTS)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"] == []
    assert body["total"] == 0
    assert body["page"] == 1
    assert body["page_size"] == 25


# ---------------------------------------------------------------------------
# REQ-8: single snapshot loaded → 200 with one item carrying the right shape.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_snapshots_returns_one_item_after_single_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """One ingested snapshot → 200 with one ``SnapshotSummary`` item.

    Asserts: ``snapshot_date``, ``row_count``, ``imported_at`` (ISO-8601),
    ``status='succeeded'``. ``row_count`` reflects the actual landed-row
    count (the fixture has one in-file duplicate so loaded == n_rows-1).
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    csv_path, n_rows = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )
    await _login(http_client)

    response = await http_client.get(_SNAPSHOTS)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["page"] == 1
    assert body["page_size"] == 25
    assert len(body["items"]) == 1

    item = body["items"][0]
    # The fixture has one in-file Passat duplicate that ON CONFLICT skips,
    # so row_count_loaded = n_rows - 1.
    assert item["snapshot_date"] == "2026-01-01"
    assert item["row_count"] == n_rows - 1
    assert item["status"] == "succeeded"
    assert isinstance(item["imported_at"], str)
    # Sanity: the ISO-8601 timestamp parses.
    from datetime import datetime as _dt

    _dt.fromisoformat(item["imported_at"].replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# REQ-8: two snapshots loaded → 200 with two items, newest-first by default.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_snapshots_returns_two_items_sorted_newest_first(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """Two snapshots → 200 with two items in descending ``snapshot_date`` order."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    jan_csv, _ = tp_fixture_csv(name="jan.csv")
    apr_csv, _ = tp_fixture_csv(name="apr.csv")
    await stream_ingest_legacy(
        async_db_session, csv_path=jan_csv, snapshot_date=date(2026, 1, 1)
    )
    await stream_ingest_legacy(
        async_db_session, csv_path=apr_csv, snapshot_date=date(2026, 4, 1)
    )
    await _login(http_client)

    response = await http_client.get(_SNAPSHOTS)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2

    # Default sort is newest-first per the resolver-helper contract.
    dates = [item["snapshot_date"] for item in body["items"]]
    assert dates == ["2026-04-01", "2026-01-01"], (
        f"Expected newest-first by default; got {dates!r}"
    )


# ---------------------------------------------------------------------------
# REQ-8 + table-foundation: pagination + sort whitelist semantics.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_snapshots_page_size_over_max_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``page_size=200`` exceeds the 100-cap → 422 (TableQuery validator)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_SNAPSHOTS}?page_size=200")
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_list_snapshots_invalid_sort_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``sort=not_a_column`` → 422 with ``detail`` naming the offender."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_SNAPSHOTS}?sort=not_a_column")
    assert response.status_code == 422, response.text
    body = response.json()
    # The pagination dependency surfaces a string in ``detail`` naming the
    # offending column (mirrors ``app/core/pagination.py`` semantics).
    assert "not_a_column" in str(body.get("detail", ""))


# ---------------------------------------------------------------------------
# REQ-8: explicit ascending sort (``sort=snapshot_date`` → oldest first).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_snapshots_explicit_ascending_sort_oldest_first(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """``sort=snapshot_date`` (no leading dash) → oldest-first ordering."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    jan_csv, _ = tp_fixture_csv(name="jan.csv")
    apr_csv, _ = tp_fixture_csv(name="apr.csv")
    await stream_ingest_legacy(
        async_db_session, csv_path=jan_csv, snapshot_date=date(2026, 1, 1)
    )
    await stream_ingest_legacy(
        async_db_session, csv_path=apr_csv, snapshot_date=date(2026, 4, 1)
    )
    await _login(http_client)

    response = await http_client.get(f"{_SNAPSHOTS}?sort=snapshot_date")
    assert response.status_code == 200, response.text
    body = response.json()
    dates = [item["snapshot_date"] for item in body["items"]]
    assert dates == ["2026-01-01", "2026-04-01"], (
        f"Expected oldest-first with explicit asc sort; got {dates!r}"
    )


# ---------------------------------------------------------------------------
# REQ-5 mirror: GET without session cookie → 401.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_snapshots_without_cookie_returns_401(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Calling GET with no auth cookie → 401 (current_active_user enforcement).

    Mirrors ``tests/modules/settings/test_routes.py``'s REQ-5 cases —
    pre/post DB-state checks confirm the rejected request neither reads
    nor writes ``vehicle_snapshots`` (the auth gate fires before the
    handler runs at all).
    """
    from sqlalchemy import func, select

    pre = await async_db_session.execute(
        select(func.count()).select_from(VehicleSnapshot)
    )
    assert pre.scalar_one() == 0

    response = await http_client.get(_SNAPSHOTS)
    assert response.status_code == 401

    async_db_session.expire_all()
    post = await async_db_session.execute(
        select(func.count()).select_from(VehicleSnapshot)
    )
    assert post.scalar_one() == 0, "401 GET must not insert any vehicle_snapshots row"


# ---------------------------------------------------------------------------
# OpenAPI surface — REQ-6 / REQ-8 contract docs.
# ---------------------------------------------------------------------------


def test_openapi_exposes_vehicles_snapshots_with_get_operation() -> None:
    """OpenAPI advertises GET ``/api/v1/vehicles/snapshots`` tagged ``vehicles``."""
    from app.main import app

    paths = app.openapi()["paths"]
    assert "/api/v1/vehicles/snapshots" in paths, (
        "vehicles router must mount /api/v1/vehicles/snapshots; available: "
        f"{sorted(paths.keys())!r}"
    )
    operations = paths["/api/v1/vehicles/snapshots"]
    assert "get" in operations
    assert operations["get"]["tags"] == ["vehicles"]


# ===========================================================================
# T10 — REQ-11: GET /api/v1/vehicles/snapshots/latest
# ===========================================================================
#
# Returns a pointer to the most-recent successfully-ingested snapshot. The
# body shape is the :class:`LatestSnapshotPointer` schema declared in T09:
# ``{snapshot_date, row_count, imported_at}``. 404 with body
# ``{"detail": "no snapshots ingested yet"}`` when no successful imports
# exist. Auth: requires ``current_active_user``.


@pytest.mark.asyncio
async def test_latest_snapshot_returns_404_when_no_ingests(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 with ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_SNAPSHOTS_LATEST)
    assert response.status_code == 404, response.text
    body = response.json()
    assert body == {"detail": "no snapshots ingested yet"}


@pytest.mark.asyncio
async def test_latest_snapshot_returns_pointer_after_single_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """Single succeeded snapshot → 200 with the LatestSnapshotPointer body shape."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    csv_path, n_rows = tp_fixture_csv()
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_SNAPSHOTS_LATEST)
    assert response.status_code == 200, response.text
    body = response.json()

    # Body shape per LatestSnapshotPointer (snapshot_date, row_count, imported_at).
    assert set(body.keys()) == {"snapshot_date", "row_count", "imported_at"}
    assert body["snapshot_date"] == "2026-01-01"
    # The fixture has one in-file Passat duplicate that ON CONFLICT skips,
    # so row_count_loaded = n_rows - 1 (matches the /snapshots row_count).
    assert body["row_count"] == n_rows - 1
    assert isinstance(body["imported_at"], str)
    # Sanity: ISO-8601 timestamp parses.
    from datetime import datetime as _dt

    _dt.fromisoformat(body["imported_at"].replace("Z", "+00:00"))


@pytest.mark.asyncio
async def test_latest_snapshot_returns_max_date_with_two_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """Two succeeded snapshots → returns the one with the maximum ``snapshot_date``."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    jan_csv, _ = tp_fixture_csv(name="jan.csv")
    apr_csv, _ = tp_fixture_csv(name="apr.csv")
    await stream_ingest_legacy(
        async_db_session, csv_path=jan_csv, snapshot_date=date(2026, 1, 1)
    )
    await stream_ingest_legacy(
        async_db_session, csv_path=apr_csv, snapshot_date=date(2026, 4, 1)
    )
    await _login(http_client)

    response = await http_client.get(_SNAPSHOTS_LATEST)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_date"] == "2026-04-01", (
        f"Expected the LATEST (max) snapshot_date; got {body['snapshot_date']!r}"
    )


@pytest.mark.asyncio
async def test_latest_snapshot_skips_failed_imports(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """Failed import for a later date → endpoint returns the earlier succeeded one.

    REQ-11 acceptance: ``snapshot_date`` whose ``import_log.status='succeeded'``.
    A ``failed`` row carrying a more-recent ``snapshot_date`` MUST NOT shadow
    the successful one. We seed an explicit ``failed`` row directly into
    ``import_log`` (rather than triggering a real failure) to keep the test
    scoped + deterministic.
    """
    from datetime import UTC, datetime

    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    # Successful Jan snapshot — should win.
    jan_csv, _ = tp_fixture_csv(name="jan.csv")
    await stream_ingest_legacy(
        async_db_session, csv_path=jan_csv, snapshot_date=date(2026, 1, 1)
    )

    # A "failed" Apr import_log row (later snapshot_date, but unsuccessful).
    # Synthetic source_file_path — the row never references a real file
    # (the import never ran), and we deliberately use a non-/tmp path so
    # ruff S108 doesn't flag a tempfile lookalike.
    failed = ImportLog(
        snapshot_date=date(2026, 4, 1),
        source_file_path="synthetic://failed-test-fixture",
        status="failed",
        started_at=datetime.now(tz=UTC),
        finished_at=datetime.now(tz=UTC),
        row_count_in=0,
        row_count_loaded=0,
        row_count_skipped=0,
        error_summary="synthetic failure for test",
    )
    async_db_session.add(failed)
    await async_db_session.commit()

    await _login(http_client)
    response = await http_client.get(_SNAPSHOTS_LATEST)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_date"] == "2026-01-01", (
        "Failed Apr import must NOT win — only succeeded imports are eligible. "
        f"Got {body['snapshot_date']!r}"
    )


@pytest.mark.asyncio
async def test_latest_snapshot_without_cookie_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """Calling GET ``/snapshots/latest`` without an auth cookie → 401."""
    response = await http_client.get(_SNAPSHOTS_LATEST)
    assert response.status_code == 401


def test_openapi_exposes_vehicles_snapshots_latest_with_get_operation() -> None:
    """OpenAPI advertises GET ``/snapshots/latest`` tagged ``vehicles``."""
    from app.main import app

    paths = app.openapi()["paths"]
    assert "/api/v1/vehicles/snapshots/latest" in paths, (
        "vehicles router must mount /api/v1/vehicles/snapshots/latest; available: "
        f"{sorted(paths.keys())!r}"
    )
    operations = paths["/api/v1/vehicles/snapshots/latest"]
    assert "get" in operations
    assert operations["get"]["tags"] == ["vehicles"]


# ===========================================================================
# T11 — REQ-9: GET /api/v1/vehicles/lookups/{table}
# ===========================================================================
#
# Returns ``Page[LookupRow]`` with the contents of the named lookup table.
# ``{table}`` is whitelisted to one of the 13 known lookup-table names; an
# unknown name returns 404 (NOT 422 — REST treats it as "no resource at this
# path"). Sort whitelist: ``code``, ``sort_order``. Filter whitelist: empty.
# Auth: requires ``current_active_user``.
#
# Tests assert ONLY on ``code`` (NOT ``id``) per risk register #2 — lookup-row
# IDs are non-deterministic across test runs.


@pytest.mark.asyncio
async def test_lookup_known_empty_table_returns_empty_page(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Known table with no data → 200 + empty Page envelope."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_LOOKUPS}/degalai")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"] == []
    assert body["total"] == 0
    assert body["page"] == 1
    assert body["page_size"] == 25


@pytest.mark.asyncio
async def test_lookup_returns_auto_discovered_codes_after_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """Known table after ingest → 200 with auto-discovered codes (REQ-9 / REQ-3)."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    csv_path, _ = tp_fixture_csv()
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    # ``degalai`` (fuel-type) lookup should carry the codes the fixture
    # writes: ``Dyzelinas`` / ``Benzinas`` / ``--``. The auto-discover
    # logic in T05's ``get_or_create_lookup`` populates this on ingest.
    response = await http_client.get(f"{_LOOKUPS}/degalai")
    assert response.status_code == 200, response.text
    body = response.json()
    codes = {item["code"] for item in body["items"]}
    assert "Dyzelinas" in codes
    assert "Benzinas" in codes
    # Per risk-register #2: assert ONLY on ``code`` — IDs are non-deterministic.
    for item in body["items"]:
        # ``id`` is intentionally absent from the public LookupRow schema.
        assert "id" not in item
        assert set(item.keys()) == {
            "code",
            "description_en",
            "description_lt",
            "sort_order",
        }


@pytest.mark.asyncio
async def test_lookup_kategorija_klase_returns_vehicle_categories(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """``GET /lookups/kategorija_klase`` returns vehicle-category codes."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    csv_path, _ = tp_fixture_csv()
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(f"{_LOOKUPS}/kategorija_klase")
    assert response.status_code == 200, response.text
    body = response.json()
    codes = {item["code"] for item in body["items"]}
    # The fixture covers M1, L3e, N1, N3 vehicle categories.
    assert {"M1", "L3e", "N1", "N3"}.issubset(codes)


@pytest.mark.asyncio
async def test_lookup_default_sort_is_alphabetical_by_code(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """Default ordering is alphabetical by ``code`` (per task description)."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    csv_path, _ = tp_fixture_csv()
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(f"{_LOOKUPS}/kategorija_klase")
    assert response.status_code == 200, response.text
    body = response.json()
    codes = [item["code"] for item in body["items"]]
    assert codes == sorted(codes), (
        f"Default sort must be alphabetical by code; got {codes!r}"
    )


@pytest.mark.asyncio
async def test_lookup_explicit_sort_by_code_is_alphabetical(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """``?sort=code`` → alphabetical ascending order."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    csv_path, _ = tp_fixture_csv()
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(f"{_LOOKUPS}/kategorija_klase?sort=code")
    assert response.status_code == 200, response.text
    body = response.json()
    codes = [item["code"] for item in body["items"]]
    assert codes == sorted(codes)


@pytest.mark.asyncio
async def test_lookup_pagination_splits_results_across_pages(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Lookup with >25 distinct codes paginates: page=1 → 25, page=2 → rest.

    The ``apskritis`` (county) lookup is auto-populated, so we seed it
    directly with 30 distinct codes to exercise the pagination boundary.
    """
    from app.modules.vehicles.models import Apskritis as _Apskritis

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    # Seed 30 distinct codes ("aaa" ... well, code-001 ... code-030 sorted).
    for i in range(30):
        async_db_session.add(_Apskritis(code=f"code-{i:03d}"))
    await async_db_session.commit()

    await _login(http_client)

    page1 = await http_client.get(f"{_LOOKUPS}/apskritis?page=1")
    assert page1.status_code == 200, page1.text
    body1 = page1.json()
    assert body1["total"] == 30
    assert body1["page"] == 1
    assert body1["page_size"] == 25
    assert len(body1["items"]) == 25

    page2 = await http_client.get(f"{_LOOKUPS}/apskritis?page=2")
    assert page2.status_code == 200, page2.text
    body2 = page2.json()
    assert body2["total"] == 30
    assert body2["page"] == 2
    assert body2["page_size"] == 25
    assert len(body2["items"]) == 5

    # Pages don't overlap.
    page1_codes = {item["code"] for item in body1["items"]}
    page2_codes = {item["code"] for item in body2["items"]}
    assert not (page1_codes & page2_codes)
    assert page1_codes | page2_codes == {f"code-{i:03d}" for i in range(30)}


@pytest.mark.asyncio
async def test_lookup_invalid_sort_column_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?sort=description_en`` is NOT in the lookup sort whitelist → 422.

    Sort whitelist is ``{code, sort_order}``. ``description_en`` would be
    a reasonable thing to sort by but isn't whitelisted in v1; the
    pagination dependency surfaces the offending column in ``detail``.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_LOOKUPS}/degalai?sort=description_en")
    assert response.status_code == 422, response.text
    body = response.json()
    assert "description_en" in str(body.get("detail", ""))


@pytest.mark.asyncio
async def test_lookup_unknown_table_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Unknown table name → 404 (NOT 422, NOT 500).

    The whitelist is enforced at the route layer BEFORE the query runs so
    a caller cannot probe arbitrary table names.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_LOOKUPS}/not_a_table")
    assert response.status_code == 404, response.text


@pytest.mark.asyncio
async def test_lookup_sql_injection_attempt_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """SQL-injection-shaped path param → 404 (whitelist rejects, no SQL runs).

    Per the task's CRITICAL whitelist requirement: a path like
    ``/lookups/degalai;DROP TABLE users;`` must NOT match the whitelist
    (the literal string isn't one of the 13 known table names) and the
    route MUST short-circuit with 404 — not a 500 from an attempted query
    and not a 200 with empty data.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    # The semicolons + spaces + DROP keyword are URL-encoded by httpx,
    # but the path param decodes to the raw string the whitelist sees.
    response = await http_client.get(f"{_LOOKUPS}/degalai;DROP TABLE users;")
    assert response.status_code == 404, (
        f"SQL-injection path must 404 from whitelist rejection — got "
        f"{response.status_code}: {response.text!r}"
    )


@pytest.mark.asyncio
async def test_lookup_without_cookie_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """Calling GET ``/lookups/{table}`` without an auth cookie → 401."""
    response = await http_client.get(f"{_LOOKUPS}/degalai")
    assert response.status_code == 401


def test_openapi_exposes_vehicles_lookup_with_get_operation() -> None:
    """OpenAPI advertises GET ``/lookups/{table}`` tagged ``vehicles``."""
    from app.main import app

    paths = app.openapi()["paths"]
    assert "/api/v1/vehicles/lookups/{table}" in paths, (
        "vehicles router must mount /api/v1/vehicles/lookups/{table}; available: "
        f"{sorted(paths.keys())!r}"
    )
    operations = paths["/api/v1/vehicles/lookups/{table}"]
    assert "get" in operations
    assert operations["get"]["tags"] == ["vehicles"]

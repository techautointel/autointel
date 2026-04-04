"""Integration tests for ``GET /api/v1/vehicles/search`` —
dashboard-brand-model T07 (REQ-8).

Drives the cursor-paginated search endpoint through
``httpx.AsyncClient(transport=ASGITransport(app=app))`` against the
testcontainer Postgres. Mirrors the harness used by sibling
brand-model tests: auth-cookie acquisition, DB-session override,
login_rate_limiter no-op.

Coverage matrix (per ``docs/specs/dashboard-brand-model/tasks.md`` § T07):

* Populated, no filters → every fixture row returned within page bounds;
  response shape is ``Page[VehicleSearchRow]`` (``items``, ``total``,
  ``page``, ``page_size``).
* ``brand=<X>`` → only rows where ``MARKE = X``.
* ``sort=gamybos_metai`` → ascending year order.
* ``sort=-gamybos_metai`` → descending year.
* Cursor next-page round-trip: page 1 → page 2 has no overlap (offset-
  based via the ``Page.page`` envelope; spec calls it "cursor" loosely
  but the existing :class:`app.core.pagination.Page` is offset-keyed).
* ``page_size=200`` → 422 (cap is 50 per spec REQ-8 — tighter than the
  ``app/core/pagination.py`` default of 100).
* ``page_size=50`` → 200 with up to 50 rows.
* Sort whitelist enforced: ``sort=marke`` OK, ``sort=description_en``
  → 422.
* Filter that excludes everything → 200 with ``items: []`` and
  ``total: 0`` (NOT 404). The empty-result-with-data is a different
  state from the empty-DB state.
* Empty-DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``.
* Auth: unauthenticated → 401 (mirrors ``/snapshots/latest``).

Snapshot date is pinned to ``2026-01-01`` for determinism (matches the
15-row fixture authored at T01).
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
# ``create_all``.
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
_SEARCH = f"{_API}/vehicles/search"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-brand-model-search-user@example.com"
_TEST_PASSWORD = "Vehicles-BrandModel-T07-Secret"

# Reuse the 15-row T01 fixture (10 distinct brands, both statuses, 3
# counties, 3 fuels — covers every search filter narrowing path).
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-brand-model.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)
_FIXTURE_ROW_COUNT = 15

# The 8 fields of :class:`VehicleSearchRow` per spec REQ-8 acceptance
# (these are the result-row keys; 7 of them map to UI columns —
# ``snapshot_date`` is constant per request).
_SEARCH_ROW_KEYS = {
    "snapshot_date",
    "marke",
    "komercinis_pav",
    "gamybos_metai",
    "degalai_code",
    "apskritis_code",
    "rida",
    "dae_statusas_code",
}


# ---------------------------------------------------------------------------
# Shared test helpers — copied verbatim from the sibling brand-model tests.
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
# Populated happy-path: response shape is Page[VehicleSearchRow].
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_populated_no_filters_returns_page_envelope_with_all_fixture_rows(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """No filters → response is ``Page[VehicleSearchRow]``; ``total`` equals
    the fixture row count; first-page items carry the 8 keys per REQ-8.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_SEARCH)
    assert response.status_code == 200, response.text
    body = response.json()

    # Page envelope shape — fields from app/core/pagination.Page[T].
    assert set(body.keys()) == {"items", "total", "page", "page_size"}, (
        f"response must be the Page[T] envelope; got keys {sorted(body.keys())!r}"
    )
    assert body["total"] == _FIXTURE_ROW_COUNT
    assert body["page"] == 1
    assert body["page_size"] == 25  # default per TableQuery
    items = body["items"]
    # Default page_size 25 >= 15 fixture rows → all returned in page 1.
    assert len(items) == _FIXTURE_ROW_COUNT

    # Every item carries the 8 VehicleSearchRow fields.
    for item in items:
        assert set(item.keys()) == _SEARCH_ROW_KEYS, (
            f"row must carry the 8 VehicleSearchRow keys; got {sorted(item.keys())!r}"
        )
        assert item["snapshot_date"] == "2026-01-01"


# ---------------------------------------------------------------------------
# Filter-aware: brand=BMW narrows to BMW rows only.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_brand_filter_narrows_to_only_matching_marke_rows(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?brand=BMW`` constrains the underlying SELECT to ``MARKE = 'BMW'``.

    Fixture has 2 BMW rows (X5 + 320). Items list MUST contain only those
    two rows; ``total`` MUST be 2.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?brand=BMW")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    items = body["items"]
    assert len(items) == 2
    assert {item["marke"] for item in items} == {"BMW"}
    assert {item["komercinis_pav"] for item in items} == {"X5", "320"}


# ---------------------------------------------------------------------------
# Sort whitelist: gamybos_metai ascending / descending.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_sort_gamybos_metai_ascending_year_order(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?sort=gamybos_metai`` orders results by year ascending.

    Fixture has rows from 1991 (LADA) up to 2025 (TESLA MODELY). Each
    successive row's ``gamybos_metai`` MUST be >= its predecessor's.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?sort=gamybos_metai")
    assert response.status_code == 200, response.text
    body = response.json()
    years = [item["gamybos_metai"] for item in body["items"]]
    assert years == sorted(years), (
        f"items must be sorted by gamybos_metai ASC; got {years!r}"
    )
    # Earliest fixture row (LADA SAMARA, 1991) is first.
    assert years[0] == 1991


@pytest.mark.asyncio
async def test_search_sort_minus_gamybos_metai_descending_year_order(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?sort=-gamybos_metai`` orders results by year descending."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?sort=-gamybos_metai")
    assert response.status_code == 200, response.text
    body = response.json()
    years = [item["gamybos_metai"] for item in body["items"]]
    assert years == sorted(years, reverse=True), (
        f"items must be sorted by gamybos_metai DESC; got {years!r}"
    )
    # Newest fixture row (TESLA MODELY, 2025) is first.
    assert years[0] == 2025


# ---------------------------------------------------------------------------
# Cursor (offset) next-page round-trip: page 1 → page 2 with no overlap.
# Uses page_size=8 to force the 15-row fixture across two pages.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_page_two_has_no_overlap_with_page_one(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Page 1 (page_size=8) returns 8 rows; page 2 returns the remaining
    7 rows; the two sets are disjoint by (marke, komercinis_pav).

    Sort is pinned to ``marke`` so the ordering is stable across the two
    requests (without an explicit sort, ``items`` order is undefined).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    # Page 1 — first 8 rows sorted by marke ASC.
    page_one = await http_client.get(f"{_SEARCH}?sort=marke&page=1&page_size=8")
    assert page_one.status_code == 200, page_one.text
    body_one = page_one.json()
    assert body_one["page"] == 1
    assert body_one["page_size"] == 8
    assert body_one["total"] == _FIXTURE_ROW_COUNT
    items_one = body_one["items"]
    assert len(items_one) == 8

    # Page 2 — remaining 7 rows, same sort.
    page_two = await http_client.get(f"{_SEARCH}?sort=marke&page=2&page_size=8")
    assert page_two.status_code == 200, page_two.text
    body_two = page_two.json()
    assert body_two["page"] == 2
    assert body_two["page_size"] == 8
    assert body_two["total"] == _FIXTURE_ROW_COUNT
    items_two = body_two["items"]
    assert len(items_two) == 7

    # No overlap — keyed by (marke, komercinis_pav) since the fixture has
    # multiple rows per brand.
    keys_one = {(it["marke"], it["komercinis_pav"]) for it in items_one}
    keys_two = {(it["marke"], it["komercinis_pav"]) for it in items_two}
    assert keys_one.isdisjoint(keys_two), (
        "page 1 and page 2 must have NO row overlap; "
        f"page1={sorted(keys_one)!r}, page2={sorted(keys_two)!r}"
    )
    assert len(keys_one | keys_two) == _FIXTURE_ROW_COUNT


# ---------------------------------------------------------------------------
# page_size cap: 50 OK, 200 → 422 (REQ-8 spec cap).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_page_size_50_returns_200(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?page_size=50`` is at the cap → 200 with up to 50 rows."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?page_size=50")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["page_size"] == 50
    # Only 15 rows in the fixture.
    assert len(body["items"]) == _FIXTURE_ROW_COUNT


@pytest.mark.asyncio
async def test_search_page_size_200_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?page_size=200`` exceeds the spec cap of 50 → 422 BEFORE SQL runs.

    The cap is tighter than the default ``app/core/pagination.TableQuery``
    upper bound of 100; the ``/search`` route ships a subclass with
    ``page_size: int = Field(default=25, le=50)``.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?page_size=200")
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# Sort whitelist: marke OK, description_en → 422.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_sort_marke_returns_200(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?sort=marke`` is in the whitelist → 200 with marke ASC ordering."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?sort=marke")
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_search_sort_description_en_not_in_whitelist_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?sort=description_en`` is NOT in the spec whitelist
    ``{marke, komercinis_pav, gamybos_metai, rida}`` → 422 from
    ``table_query`` dependency BEFORE SQL runs.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?sort=description_en")
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# Filter that excludes everything: 200 with items=[] and total=0 (NOT 404).
# Distinct from the empty-DB state — there IS data, but no row matches.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_filter_excludes_everything_returns_200_with_empty_items(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """A brand that doesn't exist in the fixture → 200 with ``items: []``
    and ``total: 0`` — NOT 404.

    The 404 contract applies to the empty-DB state (no snapshot ingested);
    a populated snapshot whose filter excludes every row returns the
    Page[T] envelope unchanged with empty items.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?brand=DOESNOTEXIST")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"] == []
    assert body["total"] == 0
    assert body["page"] == 1


# ---------------------------------------------------------------------------
# Empty-DB-404 — byte-exact body matches /snapshots/latest contract.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_empty_db_returns_404_byte_exact(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``.

    Mirrors every other ``/vehicles/*`` endpoint's empty-DB contract so
    the frontend's empty-state detection path treats every endpoint
    uniformly.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_SEARCH)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# Auth: unauthenticated → 401 (mirrors /snapshots/latest).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the DB session into the http_client
    http_client: AsyncClient,
) -> None:
    """No session cookie → 401 from current_active_user dependency."""
    # NB: do NOT call _login — the rest of the test path is purposefully
    # auth-less so we exercise the auth gate.
    response = await http_client.get(_SEARCH)
    assert response.status_code == 401, response.text

"""T04 — Integration tests for ``POST /api/v1/vehicles/query`` (REQ-3).

Realizes spec REQ-3 (paginated row + aggregations response shape) at the
HTTP boundary. Drives the new POST endpoint through
``httpx.AsyncClient(transport=ASGITransport(app=app))`` against the
testcontainer Postgres. Mirrors the harness used by
``backend/tests/modules/vehicles/test_routes.py`` and
``backend/tests/modules/vehicles/test_stats.py`` (auth-cookie acquisition,
DB-session override, login_rate_limiter no-op).

Coverage matrix (per ``docs/specs/fleet-database/tasks.md`` § T04):

1. Unauthenticated POST → 401.
2. Authenticated empty-DB POST (no snapshots ingested) → 404 with body
   ``{"detail": "no snapshots ingested yet"}`` (byte-exact match to
   ``/snapshots/latest`` + the ``/stats/*`` endpoints).
3. Authenticated happy path with a small fixture → 200 with the full
   response shape (``snapshot_date``, ``applied_filters``, ``total``,
   ``aggregations``, ``items``, ``page``, ``page_size``, ``total_pages``).
4. Unknown filter key (``{"unknown": {"in": ["X"]}}``) → 422 with the
   offending key in the body (Pydantic ``extra="forbid"`` on
   :class:`FilterSpec`).
5. Unsupported operator on known key (``{"gamybos_metai": {"contains":
   "20"}}``) → 422.
6. Out-of-bound ``gamybos_metai`` (``{"gamybos_metai": {"gte": 1899}}``)
   → 422.
7. Unknown aggregation name (``["total", "unknown_agg"]``) → 422.
8. ``page_size > 100`` → 422 (Pydantic-bound validator on the request
   envelope).
9. Default sort applied when omitted: ``sort`` defaults to
   ``-gamybos_metai`` and the returned rows are ordered desc by year.
10. Aggregations not requested are NOT in the response (the
    ``aggregations`` dict has only the keys from the request list).

Fixture-seeding mirrors :mod:`tests.modules.vehicles.test_queries` — the
queries / route layer is independent of the ingest path, so direct ORM
construction makes the fixture composition explicit and the test SQL
surface-driven.
"""

from __future__ import annotations

import hashlib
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
    from sqlalchemy.ext.asyncio import AsyncSession


_API = "/api/v1"
_QUERY = f"{_API}/vehicles/query"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-query-route-user@example.com"
_TEST_PASSWORD = "Vehicles-Query-T04-Secret"


# Pinned snapshot date (NOT today()) — keeps the test deterministic
# across CI runs. Mirrors the convention in test_queries.py.
_SNAPSHOT = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Shared test helpers (auth-cookie acquisition mirrors test_stats.py).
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
# Fixture seeding — mirrors tests/modules/vehicles/test_queries.py.
# 13 vehicles spanning 3 makes / 4 fuel categories / 2 counties / years
# 2018-2025 / 2 dae_statusas codes. Seeds the 4 lookup tables + a
# succeeded ``ImportLog`` row so :func:`resolve_snapshot_date` surfaces
# ``_SNAPSHOT`` as the latest.
# ---------------------------------------------------------------------------


def _hash32(value: str) -> bytes:
    """Return a deterministic 32-byte SHA-256 digest for ``value``."""
    return hashlib.sha256(value.encode("utf-8")).digest()


def _row(
    marke: str,
    fuel: str,
    county: str,
    year: int,
    status: str,
    model: str,
    rida: int,
    galia: int,
) -> dict[str, object]:
    return {
        "marke": marke,
        "fuel_category": fuel,
        "apskritis_code": county,
        "gamybos_metai": year,
        "dae_statusas_code": status,
        "komercinis_pav": model,
        "rida": rida,
        "galia": galia,
    }


_FIXTURE_ROWS: list[dict[str, object]] = [
    # 5 BMWs spanning all 4 fuel categories.
    _row("BMW", "diesel", "VIL", 2025, "T", "320d", 12000, 140),
    _row("BMW", "diesel", "KAU", 2024, "T", "520d", 28000, 165),
    _row("BMW", "petrol", "KAU", 2023, "T", "330i", 35000, 190),
    _row("BMW", "electric", "VIL", 2022, "T", "i4", 18000, 250),
    _row("BMW", "hybrid", "VIL", 2021, "T", "330e", 45000, 215),
    # 4 AUDIs spanning all 4 fuel categories.
    _row("AUDI", "diesel", "VIL", 2020, "T", "A4", 80000, 110),
    _row("AUDI", "petrol", "KAU", 2019, "N", "A6", 150000, 200),
    _row("AUDI", "electric", "VIL", 2024, "T", "Q4 e-tron", 9000, 230),
    _row("AUDI", "hybrid", "KAU", 2018, "N", "Q5 TFSI e", 90000, 220),
    # 4 Mercedes spanning diesel/petrol/electric.
    _row("MERCEDES-BENZ", "diesel", "KAU", 2025, "T", "E 220 d", 5000, 145),
    _row("MERCEDES-BENZ", "petrol", "VIL", 2023, "T", "C 200", 22000, 150),
    _row("MERCEDES-BENZ", "petrol", "KAU", 2022, "N", "GLE 350", 75000, 190),
    _row("MERCEDES-BENZ", "electric", "VIL", 2021, "T", "EQC", 30000, 300),
]


async def _seed_lookup_tables(session: AsyncSession) -> dict[str, dict[str, int]]:
    apskritis_rows = [
        Apskritis(code="VIL", description_en="Vilnius"),
        Apskritis(code="KAU", description_en="Kaunas"),
    ]
    dae_statusas_rows = [
        DaeStatusas(code="T", description_en="Active"),
        DaeStatusas(code="N", description_en="Deregistered"),
    ]
    kategorija_klase_rows = [
        KategorijaKlase(code="M1", description_en="Passenger car"),
        KategorijaKlase(code="N1", description_en="Light commercial"),
    ]
    vald_tipas_rows = [
        ValdTipas(code="Fizinis", description_en="Natural person"),
        ValdTipas(code="Juridinis", description_en="Legal person"),
    ]

    for row in (
        *apskritis_rows,
        *dae_statusas_rows,
        *kategorija_klase_rows,
        *vald_tipas_rows,
    ):
        session.add(row)
    await session.flush()

    return {
        "apskritis": {r.code: r.id for r in apskritis_rows},
        "dae_statusas": {r.code: r.id for r in dae_statusas_rows},
        "kategorija_klase": {r.code: r.id for r in kategorija_klase_rows},
        "vald_tipas": {r.code: r.id for r in vald_tipas_rows},
    }


async def _seed_fixture(session: AsyncSession) -> None:
    """Seed lookup tables + 13 ``VehicleSnapshot`` rows + a succeeded
    ``ImportLog`` so the route's default-snapshot path resolves to
    ``_SNAPSHOT``.
    """
    lookups = await _seed_lookup_tables(session)
    kk_id = lookups["kategorija_klase"]["M1"]
    vt_id = lookups["vald_tipas"]["Fizinis"]

    for idx, row in enumerate(_FIXTURE_ROWS):
        marke = str(row["marke"])
        komercinis_pav = str(row["komercinis_pav"])
        h = _hash32(f"{idx}|{marke}|{komercinis_pav}")
        session.add(
            VehicleSnapshot(
                marke=marke,
                komercinis_pav=komercinis_pav,
                gamybos_metai=int(row["gamybos_metai"]),  # type: ignore[arg-type]
                rida=int(row["rida"]),  # type: ignore[arg-type]
                galia=int(row["galia"]),  # type: ignore[arg-type]
                fuel_category=str(row["fuel_category"]),
                apskritis_id=lookups["apskritis"][str(row["apskritis_code"])],
                dae_statusas_id=lookups["dae_statusas"][str(row["dae_statusas_code"])],
                kategorija_klase_id=kk_id,
                vald_tipas_id=vt_id,
                snapshot_date=_SNAPSHOT,
                row_hash=h,
                soft_identity_hash=h,
                soft_identity_collision_count=1,
                is_anonymized=False,
            )
        )

    from datetime import UTC, datetime

    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT,
            source_file_path="/test/fixture.csv",
            row_count_in=len(_FIXTURE_ROWS),
            row_count_loaded=len(_FIXTURE_ROWS),
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )

    await session.flush()


# ===========================================================================
# Test 1 — Unauthenticated POST → 401.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_without_cookie_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """Calling POST ``/vehicles/query`` without an auth cookie → 401.

    The auth gate (``current_active_user``) fires before the handler
    runs at all, so no DB read or write happens.
    """
    response = await http_client.post(
        _QUERY,
        json={"filters": {}, "aggregations": []},
    )
    assert response.status_code == 401


# ===========================================================================
# Test 2 — Authenticated empty-DB POST → 404 with byte-exact body.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_returns_404_when_no_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}``.

    The body MUST be byte-exact-equal to ``/snapshots/latest`` + the
    ``/stats/*`` endpoints so the dashboard's empty-state detection
    path can treat every endpoint uniformly.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={"filters": {}, "aggregations": []},
    )
    assert response.status_code == 404, response.text
    body = response.json()
    assert body == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# Test 3 — Authenticated happy path returns full response shape.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_happy_path_returns_full_response_shape(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Authenticated POST against a populated fixture → 200 with every
    response key present.

    Asserts every required top-level key from REQ-3:
    ``snapshot_date``, ``applied_filters``, ``total``, ``aggregations``,
    ``items``, ``page``, ``page_size``, ``total_pages``.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={
            "filters": {},
            "aggregations": [
                "total",
                "by_marke_top_20",
                "by_fuel_category",
                "by_apskritis",
            ],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()

    expected_keys = {
        "snapshot_date",
        "applied_filters",
        "total",
        "aggregations",
        "items",
        "page",
        "page_size",
        "total_pages",
    }
    assert set(body.keys()) == expected_keys

    # Snapshot defaulted to the seeded ``_SNAPSHOT``.
    assert body["snapshot_date"] == "2026-01-01"
    # Total = full fixture row count.
    assert body["total"] == 13
    # Default pagination math: 13 rows / 25 per page → 1 total page.
    assert body["page"] == 1
    assert body["page_size"] == 25
    assert body["total_pages"] == 1
    # All 13 rows fit on the single page.
    assert len(body["items"]) == 13

    # Aggregations dict carries all 4 requested keys.
    aggs = body["aggregations"]
    assert "total" in aggs
    assert "by_marke_top_20" in aggs
    assert "by_fuel_category" in aggs
    assert "by_apskritis" in aggs
    # ``aggregations.total`` mirrors top-level total.
    assert aggs["total"] == 13


# ===========================================================================
# Test 4 — Unknown filter key → 422 with offending key in body.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_unknown_filter_key_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Posting ``{"unknown": {"in": ["X"]}}`` → 422 with the offending key.

    Driven by ``model_config = ConfigDict(extra="forbid")`` on
    :class:`FilterSpec` (T01) — the route layer doesn't need to do
    anything; FastAPI surfaces the Pydantic ValidationError as 422.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={"filters": {"unknown": {"in": ["X"]}}, "aggregations": []},
    )
    assert response.status_code == 422, response.text
    # The offending key surfaces in the error body. FastAPI's default
    # 422 envelope is ``{"detail": [{"loc": [...], ...}]}``; the unknown
    # key appears either in the ``loc`` path or the message body.
    body_text = response.text
    assert "unknown" in body_text


# ===========================================================================
# Test 5 — Unsupported operator on known key → 422.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_unsupported_operator_on_known_key_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``{"gamybos_metai": {"contains": "20"}}`` → 422.

    ``gamybos_metai`` is a range dimension; ``contains`` is not in its
    allowed-operator set. T01's typed sub-model union enforces this at
    Pydantic validation time.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={
            "filters": {"gamybos_metai": {"contains": "20"}},
            "aggregations": [],
        },
    )
    assert response.status_code == 422, response.text


# ===========================================================================
# Test 6 — Out-of-bound `gamybos_metai` → 422.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_out_of_bound_gamybos_metai_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``{"gamybos_metai": {"gte": 1899}}`` → 422 (1900 ≤ v ≤ 2100)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={
            "filters": {"gamybos_metai": {"gte": 1899}},
            "aggregations": [],
        },
    )
    assert response.status_code == 422, response.text


# ===========================================================================
# Test 7 — Unknown aggregation name → 422 with offending name.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_unknown_aggregation_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Posting ``["total", "unknown_agg"]`` → 422 with ``unknown_agg``
    in the body.

    The route layer translates the orchestrator's ``ValueError`` (from
    the registry KeyError) into HTTP 422 with the offending name.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={
            "filters": {},
            "aggregations": ["total", "unknown_agg"],
        },
    )
    assert response.status_code == 422, response.text
    body_text = response.text
    assert "unknown_agg" in body_text


# ===========================================================================
# Test 8 — page_size > 100 → 422.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_page_size_over_max_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``page_size=200`` → 422 (Pydantic-bound validator on the request envelope)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={
            "filters": {},
            "aggregations": [],
            "page_size": 200,
        },
    )
    assert response.status_code == 422, response.text


# ===========================================================================
# Test 9 — Default sort applied when omitted: rows in desc-year order.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_default_sort_is_descending_year(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Omitting ``sort`` defaults to ``-gamybos_metai`` and the returned
    ``items`` are non-increasing in ``gamybos_metai``.

    Fixture spans 2018-2025; first row should be 2025, last should be 2018.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={"filters": {}, "aggregations": []},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    years = [item["gamybos_metai"] for item in body["items"]]
    assert all(isinstance(y, int) for y in years)
    assert years == sorted(years, reverse=True)
    assert years[0] == 2025
    assert years[-1] == 2018


# ===========================================================================
# Test 10 — Aggregations not requested are NOT in the response.
# ===========================================================================


@pytest.mark.asyncio
async def test_query_omitted_aggregations_not_in_response(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Requesting ``["total"]`` → only ``total`` appears in
    ``aggregations``; the other 3 registry entries are NOT computed
    and are absent from the response JSON.

    REQ-4 acceptance: aggregations not requested must not be present.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={"filters": {}, "aggregations": ["total"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    aggs = body["aggregations"]
    # ``total`` is present; the other 3 omitted aggregations are absent
    # (Pydantic ``exclude_none=True`` on :class:`FleetAggregates` drops
    # the unset fields).
    assert "total" in aggs
    assert "by_marke_top_20" not in aggs
    assert "by_fuel_category" not in aggs
    assert "by_apskritis" not in aggs


# ===========================================================================
# T12 — End-to-end integration test covering REQ-1..REQ-4 in one POST
# (filter + all 4 aggregations + pagination + sort).
# ===========================================================================
#
# Single happy-path POST that exercises every backend layer the spec
# describes:
#
#   * REQ-1: ``FilterSpec`` validates the multi-dimension request body
#     (``marke.in`` + ``gamybos_metai.{gte,lte}``).
#   * REQ-2: ``build_where_clause`` translates the spec into a
#     SQLAlchemy WHERE that filters rows + aggregations identically.
#   * REQ-3: ``query_vehicles`` orchestrator returns the documented
#     envelope shape (``snapshot_date``, ``applied_filters``, ``total``,
#     ``aggregations``, ``items``, ``page``, ``page_size``,
#     ``total_pages``) with pagination + sort applied.
#   * REQ-4: all four named aggregations (``total``,
#     ``by_marke_top_20``, ``by_fuel_category``, ``by_apskritis``) are
#     computed against the filtered universe in one POST; canonical
#     fuel-category bucket order is preserved.
#
# Filter math against the shared fixture (13 rows seeded by
# :func:`_seed_fixture`):
#
#   * BMW rows (5): years 2025, 2024, 2023, 2022, 2021 — all in [2020,2025].
#   * AUDI rows (4): years 2020 (A4 / VIL / diesel), 2019 (A6 / KAU / petrol),
#     2024 (Q4 e-tron / VIL / electric), 2018 (Q5 TFSI e / KAU / hybrid).
#     Only 2020 + 2024 are in [2020,2025] → 2 AUDI rows pass the filter.
#   * Total filtered count: 5 + 2 = 7.
#   * by_apskritis: VIL = 5 (4 BMW + 1 AUDI), KAU = 2 (1 BMW + 1 AUDI) →
#     2 rows in count-desc order.
#   * by_fuel_category: diesel = 3 (BMW 320d + BMW 520d + AUDI A4),
#     petrol = 1 (BMW 330i), electric = 2 (BMW i4 + AUDI Q4 e-tron),
#     hybrid = 1 (BMW 330e). Padded to 8 canonical buckets: no_engine,
#     electric, hybrid, diesel, petrol, petrol_gas, ice_unspecified,
#     unknown.
#   * Items (page=1, page_size=5, sort=-gamybos_metai): top 5 by year
#     desc → 2025 (BMW 320d), 2024 (BMW 520d), 2024 (AUDI Q4 e-tron),
#     2023 (BMW 330i), 2022 (BMW i4).


@pytest.mark.asyncio
async def test_end_to_end_filter_aggregations_pagination(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """End-to-end: filter + 4 aggregations + pagination + sort in one POST.

    Exercises REQ-1 (FilterSpec validation), REQ-2 (where-clause),
    REQ-3 (envelope shape + pagination + sort) and REQ-4 (all four
    aggregations against the filtered universe) through the public
    HTTP boundary.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={
            "filters": {
                "marke": {"in": ["BMW", "AUDI"]},
                "gamybos_metai": {"gte": 2020, "lte": 2025},
            },
            "aggregations": [
                "total",
                "by_marke_top_20",
                "by_fuel_category",
                "by_apskritis",
            ],
            "page": 1,
            "page_size": 5,
            "sort": "-gamybos_metai",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()

    # ---- envelope shape (REQ-3) -------------------------------------------
    assert set(body.keys()) == {
        "snapshot_date",
        "applied_filters",
        "total",
        "aggregations",
        "items",
        "page",
        "page_size",
        "total_pages",
    }
    assert body["snapshot_date"] == "2026-01-01"
    assert body["applied_filters"] == {
        "marke": {"in": ["BMW", "AUDI"]},
        "gamybos_metai": {"gte": 2020, "lte": 2025},
    }
    assert body["page"] == 1
    assert body["page_size"] == 5

    # ---- filtered total (REQ-2 wiring through to REQ-3) -------------------
    # Computed above: 5 BMW + 2 AUDI in [2020,2025] = 7.
    assert body["total"] == 7
    # ceil(7 / 5) = 2.
    assert body["total_pages"] == 2

    # ---- aggregations envelope (REQ-4) ------------------------------------
    aggs = body["aggregations"]
    assert set(aggs.keys()) == {
        "total",
        "by_marke_top_20",
        "by_fuel_category",
        "by_apskritis",
    }
    # ``aggregations.total`` mirrors top-level total (single source of truth).
    assert aggs["total"] == body["total"]
    assert aggs["total"] == 7

    # ---- by_marke_top_20: 2 rows (BMW=5, AUDI=2) in count-desc order ------
    by_marke = aggs["by_marke_top_20"]
    assert len(by_marke) == 2
    assert by_marke[0] == {"marke": "BMW", "count": 5}
    assert by_marke[1] == {"marke": "AUDI", "count": 2}
    # Strict count-desc ordering.
    counts = [row["count"] for row in by_marke]
    assert counts == sorted(counts, reverse=True)

    # ---- by_fuel_category: 8 canonical buckets in canonical order ---------
    # Pads zero-count buckets per REQ-4 acceptance + matches the
    # ``stats_by_fuel`` convention shared with fuel-category-derivation.
    by_fuel = aggs["by_fuel_category"]
    assert len(by_fuel) == 8
    fuel_categories = [row["fuel_category"] for row in by_fuel]
    assert fuel_categories == [
        "no_engine",
        "electric",
        "hybrid",
        "diesel",
        "petrol",
        "petrol_gas",
        "ice_unspecified",
        "unknown",
    ]
    # Per-bucket counts derived from the filtered fixture.
    fuel_counts = {row["fuel_category"]: row["count"] for row in by_fuel}
    assert fuel_counts == {
        "no_engine": 0,
        "electric": 2,
        "hybrid": 1,
        "diesel": 3,
        "petrol": 1,
        "petrol_gas": 0,
        "ice_unspecified": 0,
        "unknown": 0,
    }
    # Every bucket carries a non-empty English description.
    assert all(row["fuel_category_description_en"] for row in by_fuel)

    # ---- by_apskritis: ≤ 10 rows in count-desc order ----------------------
    by_apskritis = aggs["by_apskritis"]
    assert len(by_apskritis) <= 10
    assert len(by_apskritis) == 2
    apskritis_counts = {row["apskritis_code"]: row["count"] for row in by_apskritis}
    assert apskritis_counts == {"VIL": 5, "KAU": 2}
    # Strict count-desc ordering on the by_apskritis rows.
    by_apskritis_counts = [row["count"] for row in by_apskritis]
    assert by_apskritis_counts == sorted(by_apskritis_counts, reverse=True)

    # ---- items: page_size=5 ordered desc by gamybos_metai (REQ-3 + REQ-10)
    items = body["items"]
    assert len(items) == 5
    years = [item["gamybos_metai"] for item in items]
    assert years == sorted(years, reverse=True)
    # First row is the 2025 BMW 320d (the only 2025 BMW + no 2025 AUDI).
    assert years[0] == 2025
    assert items[0]["marke"] == "BMW"
    assert items[0]["komercinis_pav"] == "320d"
    # Every returned item must satisfy both filter dimensions.
    for item in items:
        assert item["marke"] in {"BMW", "AUDI"}
        assert item["gamybos_metai"] is not None
        assert 2020 <= item["gamybos_metai"] <= 2025


# ===========================================================================
# HOTFIX REGRESSION — apskritis_code filter + by_apskritis aggregation
# ===========================================================================
#
# Bug: combining the ``apskritis_code`` filter with the ``by_apskritis``
# aggregation triggered SQLAlchemy auto-correlation in the EXISTS subquery
# emitted by :func:`build_where_clause` for the ``apskritis_code`` filter.
# The outer aggregation joins ``apskritis``; the inner EXISTS also
# referenced ``apskritis``; SQLAlchemy auto-correlated the inner away,
# leaving the inner SELECT with no FROM clause → ``InvalidRequestError``
# bubbled out as HTTP 500.
#
# Pre-fix: this POST returned 500.
# Post-fix: this POST returns 200 with the expected ``by_apskritis`` rows
# scoped to the filtered universe.
#
# T12 didn't catch this because its filter combined ``marke`` + ``gamybos_metai``
# (no FK-keyed dim), so no EXISTS-on-apskritis collided with the
# aggregation's outer join.


@pytest.mark.asyncio
async def test_query_apskritis_code_filter_with_by_apskritis_aggregation(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Regression — POST with ``apskritis_code`` filter AND ``by_apskritis``
    aggregation MUST return 200 (was 500 pre-fix due to SQLAlchemy
    auto-correlation collision in the EXISTS subquery for the FK filter).

    Filter: ``apskritis_code.in = ["KAU"]`` against the shared 13-row
    fixture restricts the universe to Kaunas-county vehicles only.
    Per ``_FIXTURE_ROWS``: 6 rows in KAU (BMW 520d, BMW 330i,
    AUDI A6, AUDI Q5 TFSI e, MERCEDES-BENZ E 220 d, MERCEDES-BENZ GLE 350).

    The ``by_apskritis`` aggregation against this filtered universe must
    yield exactly one bucket — ``{"apskritis_code": "KAU", "count": 6}``.
    The aggregation's outer ``LEFT JOIN apskritis`` co-existing with the
    filter's inner ``EXISTS (SELECT 1 FROM apskritis_1 ...)`` is the
    structural collision the hotfix resolves via :func:`aliased`.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(
        _QUERY,
        json={
            "filters": {"apskritis_code": {"in": ["KAU"]}},
            "aggregations": ["total", "by_apskritis"],
        },
    )

    # Pre-fix: 500 InvalidRequestError. Post-fix: 200 with KAU-only counts.
    assert response.status_code == 200, response.text
    body = response.json()

    # Filtered total: 6 KAU rows in the seeded fixture.
    assert body["total"] == 6
    # All returned items are KAU vehicles (filter applied to row query too).
    assert all(item["apskritis_code"] == "KAU" for item in body["items"])

    aggs = body["aggregations"]
    assert aggs["total"] == 6
    by_apskritis = aggs["by_apskritis"]
    # Exactly one bucket — KAU. (The filter excludes VIL entirely, so
    # ``by_apskritis``'s GROUP BY collapses to a single row.)
    assert len(by_apskritis) == 1
    assert by_apskritis[0]["apskritis_code"] == "KAU"
    assert by_apskritis[0]["count"] == 6

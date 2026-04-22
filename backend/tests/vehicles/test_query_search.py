"""Tests for ``polish-fleet-database`` REQ-1..REQ-5 (free-text search).

Covers the new ``q`` axis on ``FilterSpec`` end-to-end against
``POST /api/v1/vehicles/query``:

* REQ-1: ``q="bmw"`` filters rows where ``MARKE`` or ``KOMERCINIS_PAV``
  contains the substring (case-insensitive, two-column OR).
* REQ-2: empty / whitespace-only ``q`` collapses to "no extra
  predicate" — same row set as a request without ``q``.
* REQ-3: search composes with the existing dimension predicates
  (logical AND); a disjoint search + filter returns HTTP 200 with
  ``items=[]``, ``total=0`` (NOT 404).
* REQ-5: ``%``, ``_``, ``\\`` in ``q`` are treated as literals (escaped
  via :func:`_escape_ilike_literal`) — ``q="100%"`` does NOT match
  every row.
* :func:`_escape_ilike_literal` unit test — alphanumerics passthrough,
  empty-string passthrough, all 3 metacharacters backslash-escaped.

Mirror of ``test_polish_data_quality.py`` for the httpx + login
harness; the synthetic snapshot is small (≤ 5 rows) so each test is
self-contained.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

from app.modules.auth.models import User
from app.modules.vehicles.filters import FilterSpec, _escape_ilike_literal
from app.modules.vehicles.models import (  # noqa: F401 — registers tables on Base.metadata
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

_TEST_EMAIL = "vehicles-search-user@example.com"
_TEST_PASSWORD = "Vehicles-Search-T01-Secret"

_SNAPSHOT_DATE = date(2026, 1, 1)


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


def _hash32(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def _row(
    *,
    marke: str,
    komercinis_pav: str,
    fuel_category: str = "Dyzelinas",
    label: str | None = None,
) -> VehicleSnapshot:
    """Build a synthetic ``VehicleSnapshot`` with the minimal NOT-NULL set."""
    h = _hash32(label or f"{marke}|{komercinis_pav}|{fuel_category}")
    return VehicleSnapshot(
        marke=marke,
        komercinis_pav=komercinis_pav,
        fuel_category=fuel_category,
        snapshot_date=_SNAPSHOT_DATE,
        row_hash=h,
        soft_identity_hash=h,
        soft_identity_collision_count=1,
        is_anonymized=False,
    )


async def _seed_search_fixture(session: AsyncSession) -> None:
    """Seed 4 rows that exercise the REQ-1 / REQ-3 / REQ-5 contracts.

    * Row B1 — ``MARKE='BMW'`` (matches q='bmw' on MARKE column).
    * Row B2 — ``MARKE='OPEL'``, ``KOMERCINIS_PAV='BMW-rebadge X1'``
      (matches q='bmw' on KOMERCINIS_PAV column — the 2nd OR branch).
    * Row A1 — ``MARKE='AUDI'`` (does NOT match q='bmw' on either col).
    * Row P1 — ``MARKE='100%'``, ``KOMERCINIS_PAV='Heritage'`` (the
      literal ``%`` row for the REQ-5 escape test).
    """
    session.add(_row(marke="BMW", komercinis_pav="X3", label="row-B1"))
    session.add(_row(marke="OPEL", komercinis_pav="BMW-rebadge X1", label="row-B2"))
    session.add(
        _row(
            marke="AUDI",
            komercinis_pav="A4",
            fuel_category="Benzinas",
            label="row-A1",
        )
    )
    session.add(_row(marke="100%", komercinis_pav="Heritage", label="row-P1"))

    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-fleet-database.csv",
            row_count_in=4,
            row_count_loaded=4,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )

    await session.commit()


def _query_body(
    *,
    filters: dict | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    return {
        "filters": filters or {},
        "aggregations": ["total"],
        "page": page,
        "page_size": page_size,
        "sort": "-gamybos_metai",
    }


# ---------------------------------------------------------------------------
# REQ-1 — happy path: q='bmw' returns the 2 BMW-matching rows.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_q_substring_match(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_search_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(_QUERY, json=_query_body(filters={"q": "bmw"}))
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["total"] == 2, (
        f"q='bmw' must return exactly 2 rows (BMW.X3 + OPEL.BMW-rebadge), "
        f"got total={body['total']}"
    )
    returned_pairs = {(item["marke"], item["komercinis_pav"]) for item in body["items"]}
    assert returned_pairs == {("BMW", "X3"), ("OPEL", "BMW-rebadge X1")}


# ---------------------------------------------------------------------------
# REQ-2 — empty / whitespace q normalises to "unset"; same row set as no q.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_q_empty_normalisation(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_search_fixture(async_db_session)
    await _login(http_client)

    # Baseline: no q at all.
    baseline = await http_client.post(_QUERY, json=_query_body())
    assert baseline.status_code == 200
    baseline_total = baseline.json()["total"]
    assert baseline_total == 4, (
        f"baseline must see all 4 fixture rows, got {baseline_total}"
    )

    for q_value in ("", "   ", "\t  \n"):
        r = await http_client.post(_QUERY, json=_query_body(filters={"q": q_value}))
        assert r.status_code == 200
        assert r.json()["total"] == baseline_total, (
            f"q={q_value!r} must yield same total as no-q baseline "
            f"({baseline_total}), got {r.json()['total']}"
        )


# ---------------------------------------------------------------------------
# REQ-3 — search composes with filters (logical AND).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_q_composes_with_filter(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_search_fixture(async_db_session)
    await _login(http_client)

    # q='bmw' AND fuel_category='Dyzelinas' — both BMW rows satisfy
    # fuel_category=Dyzelinas (the AUDI row is Benzinas, the 100% row
    # is Dyzelinas but doesn't match 'bmw').
    response = await http_client.post(
        _QUERY,
        json=_query_body(
            filters={"q": "bmw", "fuel_category": {"in": ["Dyzelinas"]}},
        ),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2, (
        f"q='bmw' AND fuel=Dyzelinas must match the 2 BMW-substring rows, "
        f"got {body['total']}"
    )


@pytest.mark.asyncio
async def test_query_q_disjoint_filter_returns_empty(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_search_fixture(async_db_session)
    await _login(http_client)

    # Search that hits no rows — must return 200 with items=[], NOT 404.
    response = await http_client.post(
        _QUERY,
        json=_query_body(filters={"q": "zzznomatch"}),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"] == []
    assert body["total"] == 0


# ---------------------------------------------------------------------------
# REQ-5 — special-character escaping.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_q_percent_is_literal(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_search_fixture(async_db_session)
    await _login(http_client)

    # If `%` were treated as a wildcard, q='100%' would match every row
    # (since the surrounding `%...%` ILIKE pattern collapses to `.*`).
    # With the escape applied, only rows whose MARKE or KOMERCINIS_PAV
    # literally contains '100%' match — exactly 1 fixture row.
    response = await http_client.post(_QUERY, json=_query_body(filters={"q": "100%"}))
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1, (
        f"q='100%' must match the literal-100% row only, NOT every row; "
        f"got total={body['total']}"
    )
    items = body["items"]
    assert len(items) == 1
    assert items[0]["marke"] == "100%"


@pytest.mark.asyncio
async def test_query_q_underscore_is_literal(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    # Seed 2 rows: one with literal `a_b`, one with `axb`. q='a_b' must
    # match only the literal one.
    session = async_db_session
    session.add(_row(marke="a_b", komercinis_pav="literal", label="row-U1"))
    session.add(_row(marke="axb", komercinis_pav="wildcard-shaped", label="row-U2"))
    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-fleet-database-underscore.csv",
            row_count_in=2,
            row_count_loaded=2,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )
    await session.commit()
    await _login(http_client)

    response = await http_client.post(_QUERY, json=_query_body(filters={"q": "a_b"}))
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["marke"] == "a_b"


# ---------------------------------------------------------------------------
# REQ-5 — _escape_ilike_literal helper unit test.
# ---------------------------------------------------------------------------


def test_escape_ilike_literal_alphanumerics_passthrough() -> None:
    assert _escape_ilike_literal("bmw") == "bmw"
    assert _escape_ilike_literal("Audi A4") == "Audi A4"
    assert _escape_ilike_literal("") == ""


def test_escape_ilike_literal_metachars_backslash_escaped() -> None:
    assert _escape_ilike_literal("100%") == "100\\%"
    assert _escape_ilike_literal("a_b") == "a\\_b"
    # Backslash MUST be escaped first so subsequent inserts aren't doubled.
    assert _escape_ilike_literal("a\\b") == "a\\\\b"
    # Combined: backslash then percent.
    assert _escape_ilike_literal("\\%_") == "\\\\\\%\\_"


# ---------------------------------------------------------------------------
# REQ-1 regression — extra="forbid" still rejects unknown keys.
# ---------------------------------------------------------------------------


def test_filter_spec_extra_forbid_with_q_field() -> None:
    """Adding ``q`` MUST NOT widen the spec — unknown keys still 422."""
    from pydantic import ValidationError

    # ``q`` is now valid.
    spec = FilterSpec.model_validate({"q": "bmw"})
    assert spec.q == "bmw"

    # An unknown key is still rejected.
    with pytest.raises(ValidationError):
        FilterSpec.model_validate({"q": "bmw", "totally_unknown_key": "x"})


# ---------------------------------------------------------------------------
# REQ-4 — every returned row carries the 5 (+2 Wave-1) keys by name.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_row_projection_includes_new_fields(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Every row in the response carries the 5 new + 2 Wave-1 keys.

    Null values are permitted on every column (the synthetic fixture
    rows leave most optional fields unset); the contract being tested
    is KEY PRESENCE, not value content.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_search_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.post(_QUERY, json=_query_body())
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert items, "fixture must yield at least one row"

    required_keys = {
        # 3 NEW from this spec
        "kilmes_salis",
        "keb_pavadinimas",
        "vehicle_age_years",
        # 2 already present from v1 (regression-pinned)
        "rida",
        "fuel_category",
        # 2 Wave-1
        "production_year_derived",
        "vehicle_age_years_source",
    }
    for row in items:
        missing = required_keys - row.keys()
        assert not missing, (
            f"row missing required REQ-4 keys: {missing!r}; got keys={list(row.keys())}"
        )

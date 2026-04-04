"""End-to-end integration test — dashboard-brand-model T15.

Final guardrail asserting all 19 REQs are wired together correctly.
The earlier per-feature test files cover REQ-1..REQ-9 + REQ-18 in
isolation; this test exercises the cross-cutting interactions:

* Ingest the 15-row ``sample-brand-model.csv`` fixture (T01).
* Authenticated GET on ``/brands`` → seeded brand surfaces.
* GET on ``/models?brand=<seeded>`` → models for that brand.
* GET on ``/stats/top-brands?brand=<seeded>`` → constrained to seeded
  brand; ``applied_filters`` echoes correctly.
* GET on ``/stats/top-models?brand=<seeded>`` → models constrained.
* GET on ``/stats/by-year?brand=<seeded>`` → 31 buckets, narrowed.
* GET on ``/stats/by-region?brand=<seeded>&region=KAU`` → single county
  returned.
* GET on ``/stats/by-fuel?brand=<seeded>&fuel=<X>`` → single fuel
  returned.
* **Backward-compat regression** (REQ-7): same ``/stats/by-fuel`` call
  WITHOUT filters returns the no-filter shape (no ``applied_filters``
  key on the wire).
* GET on ``/search?brand=<seeded>&sort=gamybos_metai&page_size=5`` →
  page-1 returns ≤5 rows constrained to seeded brand, sorted.
* GET on ``/search`` with ``page=2`` → page-2 round-trips correctly
  (no overlap with page 1).
* GET on every endpoint with no fixture (empty DB) → 404 byte-exact.

Plus REQ-9 cross-endpoint matrix — every 422 case fired against every
filter-aware endpoint:

* ``year_from > year_to`` → 422.
* 201-element ``brand`` list → 422.
* ``status=X`` → 422.
* ``prefix`` >40 chars → 422 on ``/brands``, ``/models``.
* ``limit`` >500 → 422 on ``/brands``; ``>1000`` → 422 on ``/models``.
* ``page_size=200`` on ``/search`` → 422.

REQ-18 (the ``/snapshots/latest`` empty-DB-404 byte-exact contract)
threads through every endpoint's empty-DB branch. This file does not
re-validate the snapshots/latest endpoint itself — that's covered in
the snapshots integration tests — but it pins the byte-exact body for
each of the 8 brand-model endpoints.

Snapshot date pinned to ``2026-01-01`` per fixture (mirrors every
sibling brand-model test).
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
# ``create_all`` (mirrors the sibling brand-model test harness).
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
_BRANDS = f"{_API}/vehicles/brands"
_MODELS = f"{_API}/vehicles/models"
_STATS_TOP_BRANDS = f"{_API}/vehicles/stats/top-brands"
_STATS_TOP_MODELS = f"{_API}/vehicles/stats/top-models"
_STATS_BY_YEAR = f"{_API}/vehicles/stats/by-year"
_STATS_BY_REGION = f"{_API}/vehicles/stats/by-region"
_STATS_BY_FUEL = f"{_API}/vehicles/stats/by-fuel"
_SEARCH = f"{_API}/vehicles/search"
_LOGIN = f"{_API}/auth/login"

# The 5 filter-aware stats endpoints owned by the brand-model dashboard.
# Used by the REQ-9 422 matrix tests so the byte-exact contract stays
# uniform across the entire filter-aware surface (extended with /search
# at each parametrise site).
_FILTER_AWARE_STATS_ENDPOINTS: tuple[str, ...] = (
    _STATS_TOP_BRANDS,
    _STATS_TOP_MODELS,
    _STATS_BY_YEAR,
    _STATS_BY_REGION,
    _STATS_BY_FUEL,
)

_TEST_EMAIL = "vehicles-brand-model-e2e-user@example.com"
_TEST_PASSWORD = "Vehicles-BrandModel-T15-Secret"

# 15-row hand-crafted T01 fixture. Brand distribution:
#   BMW(2)/AUDI(2)/TOYOTA(2)/TESLA(2)/VOLVO(2)/MERCEDES(1)/PEUGEOT(1)/
#   LADA(1)/NISSAN(1)/RENAULT(1) = 10 distinct brands.
# BMW has 2 rows: BMW X5 (Dyzelinas, KAU, 2017) + BMW 320 (Benzinas,
# VIL, 2020). The seeded-brand exercises every cross-endpoint filter
# axis: ``brand=BMW&region=KAU`` → 1 row (X5); ``brand=BMW&fuel=Dyzelinas``
# → 1 row (X5).
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-brand-model.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)
_FIXTURE_ROW_COUNT = 15

# The seeded brand the e2e flow walks through. BMW has 2 fixture rows
# (X5 + 320) so each downstream endpoint can verify constrained narrowing
# vs. the unfiltered baseline.
_SEEDED_BRAND = "BMW"

# Empty-DB 404 byte-exact body — every brand-model endpoint MUST surface
# this exact JSON (mirrors ``/snapshots/latest`` per spec § REQ-18).
_EMPTY_DB_BODY = {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# Shared test helpers — copied verbatim from the sibling brand-model
# integration test files (test_brands_models.py / test_brand_model_search.py).
# Kept self-contained so the e2e file runs without depending on the harness
# of any one sibling.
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


# ===========================================================================
# Cross-cutting end-to-end happy-path: walk all 8 endpoints back-to-back.
# ===========================================================================


@pytest.mark.asyncio
async def test_e2e_seeded_brand_threads_through_every_endpoint(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """One ingestion → 8 endpoint round-trips with cross-cutting assertions.

    The flow seeds a known brand via ``/brands``, follows it through
    ``/models``, the 5 filter-aware ``/stats/*`` endpoints, and the
    ``/search`` paginated endpoint — pinning that the
    ``BrandModelFilters`` envelope wires the same ``brand`` axis through
    every surface.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    # -------------------------------------------------------------------
    # /brands — seed the known brand. Asserts BMW surfaces with count 2.
    # -------------------------------------------------------------------
    brands_response = await http_client.get(_BRANDS)
    assert brands_response.status_code == 200, brands_response.text
    brands_body = brands_response.json()
    brand_lookup = {item["brand"]: item["count"] for item in brands_body["items"]}
    assert _SEEDED_BRAND in brand_lookup, (
        f"seeded brand {_SEEDED_BRAND!r} must surface; got {sorted(brand_lookup)!r}"
    )
    assert brand_lookup[_SEEDED_BRAND] == 2

    # -------------------------------------------------------------------
    # /models?brand=BMW — returns BMW's 2 models (X5, 320).
    # -------------------------------------------------------------------
    models_response = await http_client.get(f"{_MODELS}?brand={_SEEDED_BRAND}")
    assert models_response.status_code == 200, models_response.text
    models_body = models_response.json()
    bmw_models = {item["model"] for item in models_body["items"]}
    assert bmw_models == {"X5", "320"}, (
        f"/models?brand=BMW must return BMW's 2 models; got {sorted(bmw_models)!r}"
    )
    # Every row's brand must be BMW.
    assert all(item["brand"] == _SEEDED_BRAND for item in models_body["items"])

    # -------------------------------------------------------------------
    # /stats/top-brands?brand=BMW — constrained; applied_filters echoes.
    # -------------------------------------------------------------------
    top_brands_response = await http_client.get(
        f"{_STATS_TOP_BRANDS}?brand={_SEEDED_BRAND}"
    )
    assert top_brands_response.status_code == 200, top_brands_response.text
    top_brands_body = top_brands_response.json()
    assert top_brands_body["snapshot_date"] == "2026-01-01"
    top_brands_items = top_brands_body["items"]
    assert len(top_brands_items) == 1
    assert top_brands_items[0]["brand"] == _SEEDED_BRAND
    assert top_brands_items[0]["count"] == 2
    # applied_filters echo carries the populated brand axis + snapshot_date.
    assert "applied_filters" in top_brands_body
    top_brands_applied = top_brands_body["applied_filters"]
    assert top_brands_applied.get("brand") == [_SEEDED_BRAND]
    assert top_brands_applied.get("snapshot_date") == "2026-01-01"

    # -------------------------------------------------------------------
    # /stats/top-models?brand=BMW — constrained to BMW's 2 (brand, model)
    # pairs.
    # -------------------------------------------------------------------
    top_models_response = await http_client.get(
        f"{_STATS_TOP_MODELS}?brand={_SEEDED_BRAND}"
    )
    assert top_models_response.status_code == 200, top_models_response.text
    top_models_body = top_models_response.json()
    top_models_items = top_models_body["items"]
    assert len(top_models_items) == 2
    assert {item["model"] for item in top_models_items} == {"X5", "320"}
    assert all(item["brand"] == _SEEDED_BRAND for item in top_models_items)
    assert top_models_body["applied_filters"].get("brand") == [_SEEDED_BRAND]

    # -------------------------------------------------------------------
    # /stats/by-year?brand=BMW — 31 buckets preserved; counts narrowed.
    # BMW X5 (2017) + BMW 320 (2020) → only those 2 buckets non-zero.
    # -------------------------------------------------------------------
    by_year_response = await http_client.get(f"{_STATS_BY_YEAR}?brand={_SEEDED_BRAND}")
    assert by_year_response.status_code == 200, by_year_response.text
    by_year_body = by_year_response.json()
    by_year_items = by_year_body["items"]
    assert len(by_year_items) == 31, (
        f"31-bucket invariant preserved under brand filter; got {len(by_year_items)}"
    )
    by_year_map = {item["year_bucket"]: item["count"] for item in by_year_items}
    assert by_year_map["2017"] == 1, "BMW X5 (2017) must surface"
    assert by_year_map["2020"] == 1, "BMW 320 (2020) must surface"
    # Every other bucket is zero in the BMW-only view.
    for bucket, count in by_year_map.items():
        if bucket in {"2017", "2020"}:
            continue
        assert count == 0, f"non-BMW year bucket {bucket!r} must be 0; got {count}"
    assert by_year_body["applied_filters"].get("brand") == [_SEEDED_BRAND]

    # -------------------------------------------------------------------
    # /stats/by-region?brand=BMW&region=KAU — single county. Of BMW's 2
    # rows, only X5 is in KAU; 320 is in VIL. The AND-combine yields a
    # single-item KAU bucket with count 1.
    # -------------------------------------------------------------------
    by_region_response = await http_client.get(
        f"{_STATS_BY_REGION}?brand={_SEEDED_BRAND}&region=KAU"
    )
    assert by_region_response.status_code == 200, by_region_response.text
    by_region_body = by_region_response.json()
    by_region_items = by_region_body["items"]
    assert len(by_region_items) == 1, (
        f"brand=BMW&region=KAU AND-combines to single county; got {len(by_region_items)}"
    )
    assert by_region_items[0]["apskritis_code"] == "KAU"
    assert by_region_items[0]["count"] == 1, (
        f"KAU x BMW must be 1 row (X5); got {by_region_items[0]['count']}"
    )
    by_region_applied = by_region_body["applied_filters"]
    assert by_region_applied.get("brand") == [_SEEDED_BRAND]
    assert by_region_applied.get("region") == ["KAU"]

    # -------------------------------------------------------------------
    # /stats/by-fuel?brand=BMW&fuel=Dyzelinas — Of BMW's 2 rows, only
    # X5 is Dyzelinas (320 is Benzinas). The 8-bucket invariant holds;
    # only the diesel bucket carries the count.
    # -------------------------------------------------------------------
    by_fuel_filtered_response = await http_client.get(
        f"{_STATS_BY_FUEL}?brand={_SEEDED_BRAND}&fuel=Dyzelinas"
    )
    assert by_fuel_filtered_response.status_code == 200, by_fuel_filtered_response.text
    by_fuel_filtered_body = by_fuel_filtered_response.json()
    by_fuel_items = by_fuel_filtered_body["items"]
    # 8-bucket fixed-order invariant survives every filter.
    assert len(by_fuel_items) == 8
    by_fuel_map = {item["fuel_category"]: item["count"] for item in by_fuel_items}
    assert by_fuel_map["diesel"] == 1, (
        f"BMW x Dyzelinas → 1 row (X5); got {by_fuel_map['diesel']}"
    )
    # Every other bucket is zero in the AND-combined view.
    for bucket, count in by_fuel_map.items():
        if bucket == "diesel":
            continue
        assert count == 0, f"non-diesel bucket {bucket!r} must be 0; got {count}"
    by_fuel_applied = by_fuel_filtered_body["applied_filters"]
    assert by_fuel_applied.get("brand") == [_SEEDED_BRAND]
    assert by_fuel_applied.get("fuel") == ["Dyzelinas"]
    assert by_fuel_applied.get("snapshot_date") == "2026-01-01"

    # -------------------------------------------------------------------
    # REQ-7 backward-compat regression: same /stats/by-fuel call WITHOUT
    # any filters returns the no-filter envelope shape — body keys are
    # exactly {snapshot_date, items}, with NO ``applied_filters`` key on
    # the wire (default empty dict excluded via
    # ``response_model_exclude_defaults=True`` on the route).
    # -------------------------------------------------------------------
    by_fuel_unfiltered_response = await http_client.get(_STATS_BY_FUEL)
    assert by_fuel_unfiltered_response.status_code == 200, (
        by_fuel_unfiltered_response.text
    )
    by_fuel_unfiltered_body = by_fuel_unfiltered_response.json()
    assert set(by_fuel_unfiltered_body.keys()) == {"snapshot_date", "items"}, (
        "REQ-7 backward-compat: no-filter /stats/by-fuel must omit "
        "``applied_filters`` from the JSON wire shape; got keys "
        f"{sorted(by_fuel_unfiltered_body.keys())!r}"
    )
    assert by_fuel_unfiltered_body["snapshot_date"] == "2026-01-01"
    # The 8 fixed buckets are still present in the no-filter envelope.
    assert len(by_fuel_unfiltered_body["items"]) == 8

    # -------------------------------------------------------------------
    # /search?brand=BMW&sort=gamybos_metai&page_size=5 — page 1 returns
    # ≤5 rows, all BMW, sorted by year ASC. (BMW only has 2 rows, so
    # the response carries 2 items — well under the cap.)
    # -------------------------------------------------------------------
    search_filtered_response = await http_client.get(
        f"{_SEARCH}?brand={_SEEDED_BRAND}&sort=gamybos_metai&page_size=5"
    )
    assert search_filtered_response.status_code == 200, search_filtered_response.text
    search_filtered_body = search_filtered_response.json()
    assert search_filtered_body["page"] == 1
    assert search_filtered_body["page_size"] == 5
    assert search_filtered_body["total"] == 2  # BMW row count
    search_filtered_items = search_filtered_body["items"]
    assert len(search_filtered_items) == 2
    assert len(search_filtered_items) <= 5  # page-size cap respected
    # All rows are BMW.
    assert all(item["marke"] == _SEEDED_BRAND for item in search_filtered_items)
    # Sorted by year ASC: X5 (2017) before 320 (2020).
    years_filtered = [item["gamybos_metai"] for item in search_filtered_items]
    assert years_filtered == sorted(years_filtered), (
        f"items must be sorted by gamybos_metai ASC; got {years_filtered!r}"
    )
    assert years_filtered[0] == 2017, "BMW X5 (2017) is first"

    # -------------------------------------------------------------------
    # /search page=2 round-trip: with page_size=8, the 15-row fixture
    # splits into page 1 (8 rows) + page 2 (7 rows) — disjoint by
    # (marke, komercinis_pav). Sort pinned to ``marke`` so ordering is
    # stable across the two requests. (Spec wording calls pagination
    # "cursor-based" but the existing app/core/pagination.Page[T] is
    # offset-keyed — see T07 notes.)
    # -------------------------------------------------------------------
    page_one_response = await http_client.get(f"{_SEARCH}?sort=marke&page=1&page_size=8")
    assert page_one_response.status_code == 200, page_one_response.text
    page_one_body = page_one_response.json()
    assert page_one_body["page"] == 1
    assert page_one_body["page_size"] == 8
    assert page_one_body["total"] == _FIXTURE_ROW_COUNT
    page_one_items = page_one_body["items"]
    assert len(page_one_items) == 8

    page_two_response = await http_client.get(f"{_SEARCH}?sort=marke&page=2&page_size=8")
    assert page_two_response.status_code == 200, page_two_response.text
    page_two_body = page_two_response.json()
    assert page_two_body["page"] == 2
    assert page_two_body["page_size"] == 8
    assert page_two_body["total"] == _FIXTURE_ROW_COUNT
    page_two_items = page_two_body["items"]
    assert len(page_two_items) == 7

    # No overlap between page 1 and page 2 — keyed by (marke, komercinis_pav).
    keys_one = {(it["marke"], it["komercinis_pav"]) for it in page_one_items}
    keys_two = {(it["marke"], it["komercinis_pav"]) for it in page_two_items}
    assert keys_one.isdisjoint(keys_two), (
        "page 1 and page 2 must have NO row overlap; "
        f"page1={sorted(keys_one)!r}, page2={sorted(keys_two)!r}"
    )
    assert len(keys_one | keys_two) == _FIXTURE_ROW_COUNT


# ===========================================================================
# Empty-DB-404 byte-exact contract — every brand-model endpoint MUST
# return ``{"detail": "no snapshots ingested yet"}`` when no data has been
# ingested. ``/search`` is the one exception: a populated snapshot whose
# filter excludes every row returns 200 with empty items (covered in T07);
# but with NO snapshot ingested at all, /search returns the 404 byte-exact.
# REQ-18 ``/snapshots/latest`` shape threaded through every dashboard
# endpoint.
# ===========================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "qs"),
    [
        # /brands needs no qs; /models requires the brand param.
        (_BRANDS, ""),
        (_MODELS, "?brand=BMW"),
        (_STATS_TOP_BRANDS, ""),
        (_STATS_TOP_MODELS, ""),
        (_STATS_BY_YEAR, ""),
        (_STATS_BY_REGION, ""),
        (_STATS_BY_FUEL, ""),
        (_SEARCH, ""),
    ],
)
async def test_every_endpoint_empty_db_returns_404_byte_exact(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    path: str,
    qs: str,
) -> None:
    """REQ-18: empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``.

    Every brand-model endpoint MUST surface the same body so the
    frontend's empty-state detection treats the surface uniformly
    (per spec REQ-16).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{path}{qs}")
    assert response.status_code == 404, response.text
    assert response.json() == _EMPTY_DB_BODY, (
        f"empty-DB body for {path!r} must match the byte-exact shape; "
        f"got {response.json()!r}"
    )


# ===========================================================================
# REQ-9 cross-endpoint 422 matrix — every applicable 422 case fired
# against every filter-aware endpoint. The matrix locks the wiring at
# the HTTP boundary across the whole brand-model surface.
# ===========================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("path", (*_FILTER_AWARE_STATS_ENDPOINTS, _SEARCH))
async def test_year_inversion_returns_422_on_every_filter_aware_endpoint(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    path: str,
) -> None:
    """REQ-9: ``year_from > year_to`` → 422 across every filter-aware
    endpoint. The Pydantic ``model_validator(mode="after")`` on
    ``BrandModelFilters`` enforces the inversion check before SQL runs.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{path}?year_from=2020&year_to=2010")
    assert response.status_code == 422, (
        f"endpoint {path!r} must reject year inversion with 422; "
        f"got {response.status_code}: {response.text!r}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("path", (*_FILTER_AWARE_STATS_ENDPOINTS, _SEARCH))
async def test_brand_list_over_200_returns_422_on_every_filter_aware_endpoint(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    path: str,
) -> None:
    """REQ-9: 201-element ``brand`` list → 422 across every filter-aware
    endpoint. The ``Field(max_length=200)`` constraint on
    ``BrandModelFilters.brand`` enforces the cap before SQL runs.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    qs = "&".join(f"brand=v{i}" for i in range(201))
    response = await http_client.get(f"{path}?{qs}")
    assert response.status_code == 422, (
        f"endpoint {path!r} must reject 201-element brand list with 422; "
        f"got {response.status_code}: {response.text!r}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("path", (*_FILTER_AWARE_STATS_ENDPOINTS, _SEARCH))
async def test_bad_status_returns_422_on_every_filter_aware_endpoint(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    path: str,
) -> None:
    """REQ-9: ``status=X`` → 422 across every filter-aware endpoint.

    The ``Literal["T", "N"] | None`` annotation on ``BrandModelFilters.status``
    rejects unknown values at the Pydantic validator before SQL runs.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{path}?status=X")
    assert response.status_code == 422, (
        f"endpoint {path!r} must reject status=X with 422; "
        f"got {response.status_code}: {response.text!r}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "qs"),
    [
        # ``/brands`` accepts ``prefix`` directly; ``/models`` requires a
        # ``brand`` so we add it alongside the long ``prefix``.
        (_BRANDS, "?prefix={prefix}"),
        (_MODELS, "?brand=BMW&prefix={prefix}"),
    ],
)
async def test_prefix_over_40_chars_returns_422_on_lookup_endpoints(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    path: str,
    qs: str,
) -> None:
    """REQ-9: ``prefix`` >40 chars → 422 on ``/brands`` and ``/models``.

    The ``Query(default=None, max_length=40)`` constraint on the lookup-
    endpoint signatures enforces the cap before SQL runs.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    long_prefix = "X" * 41
    response = await http_client.get(f"{path}{qs.format(prefix=long_prefix)}")
    assert response.status_code == 422, (
        f"endpoint {path!r} must reject 41-char prefix with 422; "
        f"got {response.status_code}: {response.text!r}"
    )


@pytest.mark.asyncio
async def test_brands_limit_over_500_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``/brands?limit=501`` → 422 (cap is 500 per REQ-1)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_BRANDS}?limit=501")
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_models_limit_over_1000_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``/models?limit=1001`` → 422 (cap is 1000 per REQ-2)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_MODELS}?brand=BMW&limit=1001")
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_search_page_size_over_50_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-9: ``/search?page_size=200`` → 422 (cap is 50 per REQ-8 — tighter
    than the default ``app/core/pagination.TableQuery`` upper bound of 100).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_SEARCH}?page_size=200")
    assert response.status_code == 422, response.text

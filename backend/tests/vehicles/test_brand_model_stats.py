"""Integration tests for ``GET /api/v1/vehicles/stats/by-fuel`` filter
extension — dashboard-brand-model T03 (REQ-7 + backward-compat).

This module covers the FIRST filter-aware aggregate sequenced under the
brand-model dashboard's REQ-3..REQ-7 family. T03 EXTENDS the existing
``/stats/by-fuel`` endpoint (originally shipped by
``fleet-overview-dashboard`` REQ-3 and reshaped under
``fuel-category-derivation`` REQ-5) with the 7-axis ``BrandModelFilters``
``Depends(...)`` plus an optional ``applied_filters`` envelope key.

Coverage matrix (per ``docs/specs/dashboard-brand-model/tasks.md`` § T03):

* **Backward-compat regression** (REQ-7): ``/stats/by-fuel`` with NO
  filters returns the legacy 8-bucket envelope WITHOUT ``applied_filters``
  in the response keys. The Fleet Overview test
  (``backend/tests/modules/vehicles/test_stats.py``) MUST still pass
  unchanged. This file's no-filter test asserts the same byte-exact set
  of body keys (``{"snapshot_date", "items"}``) so the contract stays
  pinned in BOTH suites.
* **Filter-aware**: ``/stats/by-fuel?fuel=Dyzelinas`` constrains the
  underlying SQL to rows whose ``DEGALAI`` lookup-FK code matches
  ``Dyzelinas``; all those rows bucket as ``diesel`` per the
  ``compute_fuel_category`` precedence ladder, so the response surfaces
  only the ``diesel`` bucket with non-zero count (the other 7 fixed
  buckets remain present with ``count=0``).
* **``applied_filters`` echo**: a filtered call returns
  ``applied_filters`` carrying the resolved filter values + the
  ``snapshot_date`` (``filters.model_dump(exclude_none=True)`` plus
  the resolved snapshot date).
* **REQ-9 422 cases at the route layer**: ``year_from > year_to``,
  ``brand`` list >200, ``status="X"`` — all 422 BEFORE SQL runs.
* **Empty-DB-404 byte-exact**: same body shape as every other
  ``/vehicles/*`` endpoint.

Snapshot date is pinned to ``2026-01-01`` for determinism.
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
# ``create_all`` (mirrors the sibling test_brands_models.py harness).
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
_STATS_BY_FUEL = f"{_API}/vehicles/stats/by-fuel"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-brand-model-stats-user@example.com"
_TEST_PASSWORD = "Vehicles-BrandModel-T03-Secret"

# Reuse the 15-row fixture authored at T01 — covers Dyzelinas / Benzinas /
# BEV (empty-DEGALAI + ELEKTRINE_TP=Y) so the filter-aware test has a
# meaningful narrowing path.
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-brand-model.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)

# Mirror of ``app.modules.vehicles.stats._FUEL_CATEGORY_BUCKETS_ORDER`` —
# the 8-bucket fixed order that ``StatsByFuel.items`` returns. Reading
# the constant verbatim here is intentional: if the production constant
# drifts, this test fails and surfaces the mismatch.
_FUEL_CATEGORY_BUCKETS_ORDER = (
    "no_engine",
    "electric",
    "hybrid",
    "diesel",
    "petrol",
    "petrol_gas",
    "ice_unspecified",
    "unknown",
)


# ---------------------------------------------------------------------------
# Shared test helpers — copied verbatim from the sibling-task test module
# ``backend/tests/vehicles/test_brands_models.py`` (T02).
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
# REQ-7 backward-compat regression: no-filter ``/stats/by-fuel`` returns the
# legacy 8-bucket envelope WITHOUT ``applied_filters`` in the response
# keys. Mirrors the byte-exact assertion in the Fleet Overview test
# (``backend/tests/modules/vehicles/test_stats.py``) so any drift surfaces
# in BOTH suites.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_fuel_no_filter_omits_applied_filters_key(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """No-filter call → body keys are ``{snapshot_date, items}`` byte-exact.

    The ``applied_filters`` envelope key is OMITTED from the response when
    no filters are supplied (default empty dict is excluded via
    ``response_model_exclude_defaults=True`` on the route). This preserves
    backward compatibility with the Fleet Overview test that asserts
    ``set(body.keys()) == {"snapshot_date", "items"}``.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FUEL)
    assert response.status_code == 200, response.text
    body = response.json()

    # The byte-exact set assertion that locks the no-filter shape.
    assert set(body.keys()) == {"snapshot_date", "items"}, (
        "no-filter /stats/by-fuel must omit applied_filters; "
        f"got keys {sorted(body.keys())!r}"
    )
    assert body["snapshot_date"] == "2026-01-01"

    # Items envelope unchanged — 8 fixed buckets in the canonical order.
    items = body["items"]
    assert len(items) == 8
    assert [item["fuel_category"] for item in items] == list(_FUEL_CATEGORY_BUCKETS_ORDER)


# ---------------------------------------------------------------------------
# REQ-7 filter-aware: ``?fuel=Dyzelinas`` narrows the underlying SQL to
# rows whose DEGALAI code is Dyzelinas; those rows all bucket as ``diesel``
# via ``compute_fuel_category``'s precedence ladder. The response keeps
# the 8 fixed buckets (zero-count buckets ARE INCLUDED per
# fuel-category-derivation REQ-5) but only ``diesel`` carries the count.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_fuel_with_fuel_filter_narrows_to_diesel_bucket(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?fuel=Dyzelinas`` constrains rows to DEGALAI=Dyzelinas; all those
    rows bucket as ``diesel`` per the precedence ladder. The other 7
    buckets remain present with ``count=0`` (REQ-7 + fuel-category-
    derivation REQ-5 stable-bucket rule).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_FUEL}?fuel=Dyzelinas")
    assert response.status_code == 200, response.text
    body = response.json()

    # The 8-bucket fixed-order rule still holds — items list never collapses.
    items = body["items"]
    assert len(items) == 8
    assert [item["fuel_category"] for item in items] == list(_FUEL_CATEGORY_BUCKETS_ORDER)

    by_bucket = {item["fuel_category"]: item["count"] for item in items}
    # Fixture has 6 Dyzelinas rows: BMW X5, AUDI Q5, VOLVO XC60, VOLVO V70,
    # MERCEDES SPRINTER, RENAULT MEGANE — all bucket as ``diesel``.
    assert by_bucket["diesel"] == 6
    # Every other bucket is zero in the filtered view.
    for bucket in _FUEL_CATEGORY_BUCKETS_ORDER:
        if bucket == "diesel":
            continue
        assert by_bucket[bucket] == 0, (
            f"non-diesel bucket {bucket!r} must be 0 under fuel=Dyzelinas, "
            f"got {by_bucket[bucket]}"
        )


# ---------------------------------------------------------------------------
# REQ-7 ``applied_filters`` echo: a filtered call returns the
# ``applied_filters`` envelope key carrying the resolved filter values
# (snapshot_date + the populated axes via ``model_dump(exclude_none=True)``).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_fuel_filtered_response_includes_applied_filters_echo(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Filtered call → ``applied_filters`` carries the resolved filter
    values + the resolved ``snapshot_date``.

    The echo lets the frontend render filter chips without a second
    round-trip (per spec REQ-3..REQ-7). When the call carries ``fuel=Dyzelinas``,
    the echo MUST surface ``"fuel": ["Dyzelinas"]`` and the resolved
    ``snapshot_date``. Empty list axes are not echoed (Pydantic default
    factory is excluded via ``model_dump(exclude_none=True)`` on the
    populated-only payload).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_FUEL}?fuel=Dyzelinas")
    assert response.status_code == 200, response.text
    body = response.json()

    assert "applied_filters" in body, (
        "filtered /stats/by-fuel must include applied_filters echo; "
        f"got keys {sorted(body.keys())!r}"
    )
    applied = body["applied_filters"]
    assert applied.get("fuel") == ["Dyzelinas"]
    # Resolved snapshot date is echoed back in the filter envelope.
    assert applied.get("snapshot_date") == "2026-01-01"


# ---------------------------------------------------------------------------
# REQ-9 422 matrix at the route layer — year inversion / list >200 / bad
# status. All three MUST return 422 BEFORE any SQL runs. Validation is
# delegated to the ``BrandModelFilters`` Pydantic model authored at T01;
# this test pins the wiring at the HTTP boundary.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_fuel_year_inversion_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?year_from=2020&year_to=2010`` → 422 (year-range invertion)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_BY_FUEL}?year_from=2020&year_to=2010",
    )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_stats_by_fuel_brand_list_over_200_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """201-element ``brand`` list → 422 (list >200 rejected by the
    ``BrandModelFilters`` validator).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    # Build a ``?brand=v0&brand=v1&...&brand=v200`` query string with
    # exactly 201 entries — one over the cap.
    qs = "&".join(f"brand=v{i}" for i in range(201))
    response = await http_client.get(f"{_STATS_BY_FUEL}?{qs}")
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_stats_by_fuel_bad_status_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?status=X`` → 422 (Literal["T", "N"] rejects unknown values)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_FUEL}?status=X")
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# REQ-7 empty-DB-404 — byte-exact body matches /snapshots/latest contract.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_fuel_empty_db_returns_404_byte_exact(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FUEL)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T04 — /stats/top-brands + /stats/top-models (REQ-3, REQ-4).
# ===========================================================================
#
# These two endpoints share the ``BrandModelFilters`` envelope contract
# established at T03 (filter-aware narrowing + ``applied_filters`` echo +
# REQ-9 422 boundaries) and add the ``Other``-bucket roll-up rule:
#
# * ``/stats/top-brands``: ``GROUP BY marke ORDER BY count DESC LIMIT 21``.
#   If ≥21 distinct brands match the filter, the 21st row collapses into
#   ``{"brand": "Other", "count": <sum-of-counts-from-rank-21+>}``.
#   When ≤20 distinct brands match, the ``Other`` bucket is OMITTED.
# * ``/stats/top-models``: same shape, but ``GROUP BY marke,
#   komercinis_pav LIMIT 16`` and the ``Other`` row uses both
#   ``marke="Other"`` AND ``komercinis_pav="Other"``.
#
# Coverage matrix per ``docs/specs/dashboard-brand-model/tasks.md`` § T04:
#
# * top-brands populated, no filters → fixture brands sorted by count
#   desc; ≤21 items.
# * ``Other`` OMITTED when ≤20 distinct brands match (the 15-row fixture
#   has 10 distinct brands → ``Other`` MUST be absent).
# * ``Other`` PRESENT when >20 brands match — synthesised by ingesting
#   21 distinct brands inline into a separate snapshot.
# * ``applied_filters`` echo present on both endpoints when filtered.
# * top-models populated → top-15 (brand, model) pairs sorted desc.
# * ``brand=BMW`` filter constrains both endpoints.
# * Empty-DB → 404 byte-exact on both.

_STATS_TOP_BRANDS = f"{_API}/vehicles/stats/top-brands"
_STATS_TOP_MODELS = f"{_API}/vehicles/stats/top-models"


# Brands present in the 15-row fixture, expected sort order by count
# desc with ties broken by some stable order. Counts:
#   BMW=2, AUDI=2, TOYOTA=2, TESLA=2, VOLVO=2,
#   MERCEDES=1, PEUGEOT=1, LADA=1, NISSAN=1, RENAULT=1
# 10 distinct brands → ``Other`` bucket MUST be absent.
_FIXTURE_DISTINCT_BRANDS = 10


@pytest.mark.asyncio
async def test_stats_top_brands_populated_no_filters_sorted_desc_and_no_other_bucket(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated, no filters → fixture brands sorted by count desc; ≤21
    items; ``Other`` OMITTED (10 distinct brands → no roll-up).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_TOP_BRANDS)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    # 10 distinct brands → at most 21 items, no ``Other`` row.
    assert len(items) == _FIXTURE_DISTINCT_BRANDS
    assert len(items) <= 21
    brands = [item["brand"] for item in items]
    assert "Other" not in brands, (
        f"Other bucket MUST be omitted when <=20 distinct brands match; got {brands!r}"
    )
    # Counts are non-increasing.
    counts = [item["count"] for item in items]
    assert counts == sorted(counts, reverse=True), (
        f"items must be sorted by count desc; got {counts!r}"
    )
    # Top brands all have count 2; the rest count 1.
    assert max(counts) == 2
    assert min(counts) == 1


@pytest.mark.asyncio
async def test_stats_top_brands_no_filters_omits_applied_filters_key(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """No-filter call → body keys are ``{snapshot_date, items}`` byte-exact.

    The ``applied_filters`` envelope key is OMITTED when no filters are
    supplied (default empty dict excluded via
    ``response_model_exclude_defaults=True`` on the route). Mirrors the
    T03 backward-compat invariant.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_TOP_BRANDS)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}, (
        "no-filter /stats/top-brands must omit applied_filters; "
        f"got keys {sorted(body.keys())!r}"
    )


@pytest.mark.asyncio
async def test_stats_top_brands_filter_brand_bmw_constrains_response(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?brand=BMW`` filter → only BMW row in response, with
    ``applied_filters`` echo carrying the populated axis.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_TOP_BRANDS}?brand=BMW")
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 1
    assert items[0]["brand"] == "BMW"
    assert items[0]["count"] == 2

    assert "applied_filters" in body
    applied = body["applied_filters"]
    assert applied.get("brand") == ["BMW"]
    assert applied.get("snapshot_date") == "2026-01-01"


@pytest.mark.asyncio
async def test_stats_top_brands_other_bucket_present_when_over_20_distinct_brands(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Synthesise 21 distinct brands inline → 21st item is ``Other`` whose
    count equals the sum of counts beyond rank 20.

    The fixture itself only has 10 brands so ``Other`` would never trigger;
    we directly INSERT 21 distinct ``VehicleSnapshot`` rows with simple
    ``B00..B20`` brand codes and varying counts so the rank-20 cutoff is
    deterministic. The other-bucket roll-up rule (REQ-3 acceptance) MUST
    fire whenever the filter resolves to >20 distinct brands.
    """
    import hashlib
    from datetime import date as _date

    from app.modules.vehicles.models import VehicleSnapshot as _VS

    snapshot_date = _date(2025, 1, 1)
    # Build 21 brands; assign counts B00=21, B01=20, ..., B20=1 — all
    # distinct so rank-ordering is unambiguous and the rank-21 brand
    # (B20) has count 1 so the Other bucket is the smallest. ``row_hash``
    # is part of the composite PK so we synthesise a deterministic SHA-256
    # per (rank, copy_index) pair to avoid PK collisions.
    rows: list[_VS] = []
    for rank in range(21):
        count_for_brand = 21 - rank  # B00=21, ..., B20=1
        brand = f"B{rank:02d}"
        for copy_idx in range(count_for_brand):
            row_hash = hashlib.sha256(
                f"top-brands-other-{rank}-{copy_idx}".encode()
            ).digest()
            soft_id_hash = hashlib.sha256(
                f"top-brands-other-soft-{rank}-{copy_idx}".encode()
            ).digest()
            rows.append(
                _VS(
                    snapshot_date=snapshot_date,
                    row_hash=row_hash,
                    soft_identity_hash=soft_id_hash,
                    marke=brand,
                )
            )
    async_db_session.add_all(rows)
    await async_db_session.commit()

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_TOP_BRANDS}?snapshot_date=2025-01-01",
    )
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    # 21 entries: 20 distinct brands + 1 Other.
    assert len(items) == 21
    assert items[-1]["brand"] == "Other", f"21st item must be Other; got {items[-1]!r}"
    # Top-20 brands are B00..B19 (rank 0..19) with counts 21..2.
    top_20 = items[:20]
    assert [it["brand"] for it in top_20] == [f"B{i:02d}" for i in range(20)]
    assert [it["count"] for it in top_20] == list(range(21, 1, -1))
    # Other row's count = sum of counts beyond rank 20 = just B20=1.
    assert items[-1]["count"] == 1


@pytest.mark.asyncio
async def test_stats_top_brands_year_inversion_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?year_from=2020&year_to=2010`` → 422."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_TOP_BRANDS}?year_from=2020&year_to=2010",
    )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_stats_top_brands_empty_db_returns_404_byte_exact(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_TOP_BRANDS)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# /stats/top-models — top-15 (brand, model) pairs sorted desc.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_top_models_populated_no_filters_sorted_desc(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated, no filters → top-15 (brand, model) pairs sorted by count
    desc. Fixture has 15 distinct (brand, model) pairs each with count 1
    so all 15 surface and ``Other`` is OMITTED.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_TOP_MODELS)
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    # 15 distinct (brand, model) pairs in fixture; all surface; no Other.
    assert len(items) == 15
    assert all(it["brand"] != "Other" for it in items)
    assert all(it["model"] != "Other" for it in items)
    # All have count 1 (each row is unique).
    assert all(it["count"] == 1 for it in items)
    # Sorted by count desc.
    counts = [it["count"] for it in items]
    assert counts == sorted(counts, reverse=True)


@pytest.mark.asyncio
async def test_stats_top_models_filter_brand_bmw_constrains_response(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?brand=BMW`` → only BMW (brand, model) pairs surface (X5, 320)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_TOP_MODELS}?brand=BMW")
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    # BMW has 2 distinct models: X5 and 320.
    assert len(items) == 2
    assert {it["model"] for it in items} == {"X5", "320"}
    assert all(it["brand"] == "BMW" for it in items)

    assert "applied_filters" in body
    applied = body["applied_filters"]
    assert applied.get("brand") == ["BMW"]
    assert applied.get("snapshot_date") == "2026-01-01"


@pytest.mark.asyncio
async def test_stats_top_models_no_filters_omits_applied_filters_key(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """No-filter call → body keys are ``{snapshot_date, items}`` byte-exact."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_TOP_MODELS)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}, (
        f"no-filter /stats/top-models must omit applied_filters; "
        f"got keys {sorted(body.keys())!r}"
    )


@pytest.mark.asyncio
async def test_stats_top_models_empty_db_returns_404_byte_exact(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_TOP_MODELS)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T05 — /stats/by-year (REQ-5, fixed 31-bucket layout).
# ===========================================================================
#
# Per spec REQ-5, the response items list is ALWAYS exactly 31 entries in
# fixed order:
#
#   * 30 individual years from ``[snapshot_year - 29 .. snapshot_year]`` —
#     most-recent first (so the chart renders 2026, 2025, ..., 1997 in that
#     order). Buckets with ``count == 0`` ARE INCLUDED so the bar chart
#     stays stable.
#   * A final ``">30 yrs"`` catch-all bucket aggregating BOTH:
#       - rows with NULL ``GAMYBOS_METAI``,
#       - rows with year < ``snapshot_year - 29`` (older than 30 years).
#
# Snapshot date is pinned to ``2026-01-01`` so the 30-yr window is
# ``[1997..2026]``. The 15-row fixture's LADA SAMARA row (1991) is the
# only entry < 1997, so the ``">30 yrs"`` bucket carries count 1 and the
# remaining 14 rows distribute across years 2002, 2010, 2014, 2015, 2016,
# 2017, 2018, 2019, 2020, 2022, 2023, 2024 (x2), 2025.
#
# Filter narrowing: ``?brand=BMW`` reduces counts (only BMW X5 (2017) +
# BMW 320 (2020) remain) but the 31-bucket order is preserved verbatim —
# the helper post-pads zero-count buckets like ``stats_by_age``'s 7-bucket
# pattern.
#
# Coverage matrix per ``docs/specs/dashboard-brand-model/tasks.md`` § T05:
#
# * Populated → byte-exact 31-bucket label list (most-recent first, ending
#   with ``">30 yrs"``).
# * Zero-count buckets included.
# * NULL ``gamybos_metai`` AND year < snapshot-29 BOTH bucket as
#   ``">30 yrs"``; fixture's LADA SAMARA (1991) covers the year branch;
#   we synthesise a NULL-year row inline to cover the NULL branch.
# * ``brand=BMW`` filter narrows counts but preserves 31 buckets.
# * Empty-DB → 404 byte-exact.

_STATS_BY_YEAR = f"{_API}/vehicles/stats/by-year"

# Mirror of the snapshot year used in the fixture. The expected bucket
# labels are derived deterministically from this constant so any drift in
# fixture pinning or helper logic surfaces here.
_SNAPSHOT_YEAR = 2026

# Byte-exact expected bucket label list — most-recent first, then
# ``">30 yrs"`` catch-all. 30 individual years + 1 catch-all = 31 entries.
_EXPECTED_YEAR_BUCKETS: tuple[str, ...] = tuple(
    [str(year) for year in range(_SNAPSHOT_YEAR, _SNAPSHOT_YEAR - 30, -1)] + [">30 yrs"]
)


@pytest.mark.asyncio
async def test_stats_by_year_populated_returns_31_buckets_in_fixed_order(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated → response items list is byte-exactly 31 entries in fixed
    order: 30 individual years (most-recent first) + ``">30 yrs"`` catch-all.

    The byte-exact list comparison on
    ``[item["year_bucket"] for item in body["items"]]`` is the load-bearing
    invariant for this REQ — any drift in label format or order surfaces
    immediately.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert len(items) == 31, f"items must be exactly 31 entries; got {len(items)}"

    # Byte-exact list comparison locks both label format and order.
    actual_buckets = [item["year_bucket"] for item in items]
    assert actual_buckets == list(_EXPECTED_YEAR_BUCKETS), (
        "year buckets must be 30 individual years (most-recent first) plus "
        f'">30 yrs"; got {actual_buckets!r}'
    )


@pytest.mark.asyncio
async def test_stats_by_year_zero_count_buckets_included(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Buckets with ``count == 0`` ARE INCLUDED.

    The 15-row fixture only populates ~13 distinct in-window years; the
    remaining ~17 individual-year buckets MUST still be present with
    ``count = 0`` so the chart renders all 31 slots.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    by_bucket = {item["year_bucket"]: item["count"] for item in body["items"]}

    # Years populated by the fixture (snapshot 2026):
    populated_years = {
        "2025": 1,  # TESLA MODELY
        "2024": 2,  # TOYOTA COROLLA + TESLA MODEL3
        "2023": 1,  # NISSAN LEAF
        "2022": 1,  # TOYOTA PRIUS
        "2020": 1,  # BMW 320
        "2019": 1,  # AUDI A4
        "2018": 1,  # VOLVO XC60
        "2017": 1,  # BMW X5
        "2016": 1,  # MERCEDES SPRINTER
        "2015": 1,  # AUDI Q5
        "2014": 1,  # RENAULT MEGANE
        "2010": 1,  # VOLVO V70
        "2002": 1,  # PEUGEOT 406
    }
    for year, expected in populated_years.items():
        assert by_bucket[year] == expected, (
            f"year {year} expected {expected}, got {by_bucket[year]}"
        )

    # Zero-count buckets MUST be present for every other in-window year.
    for year_int in range(_SNAPSHOT_YEAR - 29, _SNAPSHOT_YEAR + 1):
        year = str(year_int)
        if year in populated_years:
            continue
        assert year in by_bucket, f"in-window year bucket {year!r} missing from response"
        assert by_bucket[year] == 0, (
            f"unpopulated in-window year {year} must have count=0; got {by_bucket[year]}"
        )


@pytest.mark.asyncio
async def test_stats_by_year_old_year_buckets_into_over_30_yrs(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Rows with ``GAMYBOS_METAI < snapshot_year - 29`` go to ``">30 yrs"``.

    Fixture's LADA SAMARA (1991) is the only row older than ``2026 - 29 =
    1997``; the catch-all bucket therefore carries count 1.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    by_bucket = {item["year_bucket"]: item["count"] for item in body["items"]}
    assert by_bucket[">30 yrs"] == 1, (
        "LADA SAMARA (1991) must collapse into the >30 yrs catch-all; "
        f"got count {by_bucket['>30 yrs']}"
    )


@pytest.mark.asyncio
async def test_stats_by_year_null_year_buckets_into_over_30_yrs(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """NULL ``GAMYBOS_METAI`` rows ALSO collapse into ``">30 yrs"``.

    Spec REQ-5: "NULL ``gamybos_metai`` rows AND rows with year <
    ``snapshot_year - 29`` BOTH go to ``">30 yrs"``." We synthesise a row
    with ``gamybos_metai=None`` at a separate snapshot date so the catch-all
    count surfaces independently of the fixture's LADA SAMARA branch.
    """
    import hashlib
    from datetime import date as _date

    from app.modules.vehicles.models import VehicleSnapshot as _VS

    snapshot_date = _date(2024, 1, 1)
    rows: list[_VS] = []
    # 3 rows with NULL gamybos_metai → all bucket as ">30 yrs".
    for idx in range(3):
        row_hash = hashlib.sha256(f"by-year-null-{idx}".encode()).digest()
        soft_id_hash = hashlib.sha256(f"by-year-null-soft-{idx}".encode()).digest()
        rows.append(
            _VS(
                snapshot_date=snapshot_date,
                row_hash=row_hash,
                soft_identity_hash=soft_id_hash,
                marke=f"BRAND{idx}",
                gamybos_metai=None,
            )
        )
    # 1 row with year well inside the window so it gets its own non-zero
    # bucket; ensures the catch-all is NOT just "everything".
    row_hash = hashlib.sha256(b"by-year-inwindow").digest()
    soft_id_hash = hashlib.sha256(b"by-year-inwindow-soft").digest()
    rows.append(
        _VS(
            snapshot_date=snapshot_date,
            row_hash=row_hash,
            soft_identity_hash=soft_id_hash,
            marke="INWINDOW",
            gamybos_metai=2020,
        )
    )
    async_db_session.add_all(rows)
    await async_db_session.commit()

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_YEAR}?snapshot_date=2024-01-01")
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 31, "31-bucket invariant holds for any snapshot"
    # Snapshot 2024 → window [1995..2024]; ">30 yrs" carries 3 NULL rows.
    by_bucket = {item["year_bucket"]: item["count"] for item in items}
    assert by_bucket[">30 yrs"] == 3, (
        f"3 NULL-year rows must collapse into >30 yrs; got {by_bucket['>30 yrs']}"
    )
    # Sanity: 2020 bucket carries the in-window row.
    assert by_bucket["2020"] == 1
    # Most-recent-first ordering for the 2024 snapshot.
    expected_buckets = [str(y) for y in range(2024, 1994, -1)] + [">30 yrs"]
    assert [it["year_bucket"] for it in items] == expected_buckets


@pytest.mark.asyncio
async def test_stats_by_year_brand_filter_narrows_counts_preserves_31_buckets(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?brand=BMW`` narrows the count distribution but preserves the
    31-bucket fixed order.

    Fixture has 2 BMW rows: BMW X5 (2017) + BMW 320 (2020). Under
    ``brand=BMW`` the response items list MUST still be 31 entries; only
    the 2017 + 2020 buckets carry non-zero counts; ``applied_filters``
    echoes the populated axis.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_YEAR}?brand=BMW")
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    # 31-bucket invariant preserved under any filter.
    assert len(items) == 31
    actual_buckets = [item["year_bucket"] for item in items]
    assert actual_buckets == list(_EXPECTED_YEAR_BUCKETS)

    by_bucket = {item["year_bucket"]: item["count"] for item in items}
    assert by_bucket["2020"] == 1, "BMW 320 (2020) must surface"
    assert by_bucket["2017"] == 1, "BMW X5 (2017) must surface"
    # Every other bucket is zero in the BMW-only view.
    for label in _EXPECTED_YEAR_BUCKETS:
        if label in {"2017", "2020"}:
            continue
        assert by_bucket[label] == 0, (
            f"non-BMW bucket {label!r} must be 0 under brand=BMW; got {by_bucket[label]}"
        )

    assert "applied_filters" in body
    applied = body["applied_filters"]
    assert applied.get("brand") == ["BMW"]
    assert applied.get("snapshot_date") == "2026-01-01"


@pytest.mark.asyncio
async def test_stats_by_year_no_filters_omits_applied_filters_key(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """No-filter call → body keys are ``{snapshot_date, items}`` byte-exact.

    Mirrors T03/T04 backward-compat: the empty default ``applied_filters: {}``
    is excluded via ``response_model_exclude_defaults=True`` on the route.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}, (
        "no-filter /stats/by-year must omit applied_filters; "
        f"got keys {sorted(body.keys())!r}"
    )


@pytest.mark.asyncio
async def test_stats_by_year_empty_db_returns_404_byte_exact(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_YEAR)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T06 — /stats/by-region (REQ-6, filter-aware lookup-FK aggregate).
# ===========================================================================
#
# Mirrors the existing ``stats_by_county`` shape verbatim — a
# ``LEFT JOIN`` through ``apskritis`` returning ``apskritis_code`` +
# ``apskritis_description_en`` + ``count`` per row, sorted by ``count``
# desc. Adds the brand-model filter envelope (``BrandModelFilters`` 7-axis
# narrowing + ``applied_filters`` echo + REQ-9 422 boundaries) on top.
#
# Coverage matrix per ``docs/specs/dashboard-brand-model/tasks.md`` § T06:
#
# * Populated, no filters → per-``apskritis`` counts sorted by count desc;
#   shape is ``apskritis_code`` + ``apskritis_description_en`` + ``count``.
#   NULL FK rows collapse into the ``"Unknown"`` bucket only when N>0.
# * ``?region=KAU`` reduces the response to a single-item list with
#   ``apskritis_code == "KAU"``.
# * ``?region=KAU&fuel=Dyzelinas`` AND-combines correctly.
# * ``applied_filters`` echo present on filtered calls; OMITTED on
#   no-filter calls (mirrors T03/T04/T05 envelope).
# * Empty-DB → 404 byte-exact.
#
# Fixture distribution (from sample-brand-model.csv, snapshot 2026-01-01):
#   KAU: 6 rows (BMW X5, TOYOTA COROLLA, VOLVO XC60, VOLVO V70,
#                LADA SAMARA, RENAULT MEGANE)
#   VIL: 6 rows (BMW 320, AUDI A4, TOYOTA PRIUS, TESLA MODEL3,
#                MERCEDES SPRINTER, PEUGEOT 406)
#   KLA: 3 rows (AUDI Q5, TESLA MODELY, NISSAN LEAF)
#   No NULL ``apskritis`` rows in the fixture → no ``"Unknown"`` bucket
#   on the no-filter populated path.

_STATS_BY_REGION = f"{_API}/vehicles/stats/by-region"


@pytest.mark.asyncio
async def test_stats_by_region_populated_no_filters_sorted_desc_with_lookup_join_shape(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated, no filters → per-``apskritis`` counts sorted by count desc.

    Each item carries ``apskritis_code`` + ``apskritis_description_en`` +
    ``count``. The 15-row fixture has 3 distinct counties (KAU=6, VIL=6,
    KLA=3) with no NULL FKs, so the ``"Unknown"`` bucket is OMITTED and
    items length is exactly 3.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_REGION)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert len(items) == 3, f"expected 3 distinct counties; got {len(items)}"

    # Each row has the lookup-FK shape (apskritis_code +
    # apskritis_description_en + count) — no other keys.
    for item in items:
        assert set(item.keys()) == {
            "apskritis_code",
            "apskritis_description_en",
            "count",
        }, f"row keys must match lookup-FK shape; got {sorted(item.keys())!r}"

    # Sort by count desc; ties between KAU=6 and VIL=6 are stable but
    # either ordering is acceptable per spec ("sorted by count desc").
    counts = [item["count"] for item in items]
    assert counts == sorted(counts, reverse=True), (
        f"items must be sorted by count desc; got {counts!r}"
    )

    by_code = {item["apskritis_code"]: item["count"] for item in items}
    assert by_code == {"KAU": 6, "VIL": 6, "KLA": 3}
    # No ``"Unknown"`` bucket on the no-filter populated path (no NULL FKs).
    assert "Unknown" not in by_code


@pytest.mark.asyncio
async def test_stats_by_region_no_filters_omits_applied_filters_key(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """No-filter call → body keys are ``{snapshot_date, items}`` byte-exact.

    Mirrors T03/T04/T05 backward-compat: the empty default
    ``applied_filters: {}`` is excluded via
    ``response_model_exclude_defaults=True`` on the route.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_REGION)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}, (
        "no-filter /stats/by-region must omit applied_filters; "
        f"got keys {sorted(body.keys())!r}"
    )


@pytest.mark.asyncio
async def test_stats_by_region_with_region_filter_narrows_to_single_county(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?region=KAU`` → single-item list with ``apskritis_code == "KAU"``.

    The filter constrains the underlying SQL via the
    ``BrandModelFilters.region`` axis (``apskritis.code IN ('KAU')``); the
    response surfaces only the KAU bucket.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_REGION}?region=KAU")
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 1, f"region=KAU must return single item; got {len(items)}"
    assert items[0]["apskritis_code"] == "KAU"
    assert items[0]["count"] == 6


@pytest.mark.asyncio
async def test_stats_by_region_with_region_and_fuel_filter_and_combines(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?region=KAU&fuel=Dyzelinas`` AND-combines.

    Of KAU's 6 rows, 4 are Dyzelinas (BMW X5, VOLVO XC60, VOLVO V70,
    RENAULT MEGANE) — TOYOTA COROLLA is Benzinas and LADA SAMARA is
    Benzinas. So the response surfaces only the KAU bucket with count 4.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_BY_REGION}?region=KAU&fuel=Dyzelinas",
    )
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 1
    assert items[0]["apskritis_code"] == "KAU"
    assert items[0]["count"] == 4, (
        f"KAU x Dyzelinas must AND-combine to 4 rows; got {items[0]['count']}"
    )

    # ``applied_filters`` echo carries BOTH populated axes.
    applied = body["applied_filters"]
    assert applied.get("region") == ["KAU"]
    assert applied.get("fuel") == ["Dyzelinas"]
    assert applied.get("snapshot_date") == "2026-01-01"


@pytest.mark.asyncio
async def test_stats_by_region_filtered_response_includes_applied_filters_echo(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Filtered call → ``applied_filters`` carries the resolved filter
    values + the resolved ``snapshot_date``.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_REGION}?region=KAU")
    assert response.status_code == 200, response.text
    body = response.json()

    assert "applied_filters" in body
    applied = body["applied_filters"]
    assert applied.get("region") == ["KAU"]
    assert applied.get("snapshot_date") == "2026-01-01"


@pytest.mark.asyncio
async def test_stats_by_region_empty_db_returns_404_byte_exact(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 byte-exact ``{"detail": "no snapshots ingested yet"}``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_REGION)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}

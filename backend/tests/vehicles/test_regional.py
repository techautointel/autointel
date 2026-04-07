"""Integration tests for the Regional Distribution dashboard endpoints.

T01 of ``dashboard-regional`` ships the FIRST endpoint of the family:
``GET /api/v1/vehicles/stats/regional/by-region?granularity=county``.
Subsequent tasks (T04..T07) layer the remaining 4 endpoints onto this
file.

The URL prefix ``/stats/regional/`` is intentional and segregates this
file's endpoints from the SHARED ``/stats/by-county`` (fleet-overview
REQ-5) and ``/stats/by-region`` (dashboard-brand-model REQ-6) routes —
the planner re-prefixed the new endpoints to avoid the path collision
with the brand-model router that is matched first by Starlette
regardless of query-param shape (see ``notes.md`` § T01 for the full
investigation).

Coverage matrix (per ``docs/specs/dashboard-regional/tasks.md`` § T01):

* Happy-path county granularity → per-``apskritis`` counts sorted desc;
  shape is ``region_code`` + ``region_description_en`` + ``count``.

The 14-row ``sample-regional.csv`` fixture at the sibling
``fixtures/`` directory carries 3 distinct counties (KAU=6, VIL=5,
KLA=3), 5 distinct municipalities (with ≥1 in
``URBAN_MUNICIPALITIES`` and ≥2 outside), 8 distinct brands, both
owner types, and ≥3 distinct ``vehicle_age_years`` values — wide
enough to satisfy REQ-14's hand-crafted-fixture acceptance for every
endpoint shipped under this spec, not just T01.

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
# ``create_all`` (mirrors the sibling test_brand_model_stats.py harness).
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
_STATS_BY_REGION = f"{_API}/vehicles/stats/regional/by-region"
_STATS_REGIONAL_COMPOSITION = f"{_API}/vehicles/stats/regional/composition"
_STATS_REGION_BRANDS_PREFIX = f"{_API}/vehicles/stats/region"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-regional-stats-user@example.com"
_TEST_PASSWORD = "Vehicles-Regional-T01-Secret"

_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-regional.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Shared test helpers — copied verbatim from the sibling-task test module
# ``backend/tests/vehicles/test_brand_model_stats.py``.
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
    """Ingest the 14-row sample-regional.csv fixture at 2026-01-01."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )


# ===========================================================================
# T01 — /stats/regional/by-region?granularity=county happy path (REQ-1).
# ===========================================================================
#
# Fixture distribution (sample-regional.csv, snapshot 2026-01-01):
#   KAU: 6 rows (BMW 320, TOYOTA COROLLA, VOLVO XC60, VOLVO V70,
#                LADA SAMARA, RENAULT MEGANE)
#   VIL: 5 rows (BMW X5, AUDI A4, TOYOTA PRIUS, TESLA MODEL3,
#                MERCEDES SPRINTER)
#   KLA: 3 rows (AUDI Q5, TESLA MODELY, NISSAN LEAF)
#   No NULL ``apskritis`` rows in the fixture → no ``"Unknown"`` bucket
#   on the no-filter populated path.


@pytest.mark.asyncio
async def test_by_region_county_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1: county granularity returns per-``apskritis`` counts sorted desc.

    Response shape: ``{snapshot_date, granularity: "county",
    items: [{region_code, region_description_en, count}, ...]}`` sorted
    by ``count`` desc. Every county in the fixture appears with the
    correct count; no ``"Unknown"`` bucket (the fixture has no NULL
    ``APSKRITIS`` rows).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_REGION}?granularity=county")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["granularity"] == "county"

    items = body["items"]
    assert len(items) == 3, f"expected 3 distinct counties; got {len(items)}"

    # Each row carries the lookup-FK shape (region_code +
    # region_description_en + count) — no other keys.
    for item in items:
        assert set(item.keys()) == {
            "region_code",
            "region_description_en",
            "count",
        }, f"row keys must match regional shape; got {sorted(item.keys())!r}"

    # Sorted by count desc — KAU=6 > VIL=5 > KLA=3 (no ties).
    counts = [item["count"] for item in items]
    assert counts == sorted(counts, reverse=True), (
        f"items must be sorted by count desc; got {counts!r}"
    )

    by_code = {item["region_code"]: item["count"] for item in items}
    assert by_code == {"KAU": 6, "VIL": 5, "KLA": 3}
    # No ``"Unknown"`` bucket (fixture has no NULL ``apskritis_id`` rows).
    assert "Unknown" not in by_code


# ===========================================================================
# T02 — URBAN_MUNICIPALITIES canonical 5-entry frozenset (REQ-4 / spec
# § Pre-resolved decision 4 + Constraints "Hardcoded urban classification").
# ===========================================================================
#
# The constant lives in ``backend/app/modules/vehicles/services.py`` and is
# the SINGLE source of truth for urban-vs-rural classification across the
# regional endpoints (T07 wires it into ``stats_region_composition``).
# Drift trips this test by design: any future change to the canonical
# 5-string set is meant to flow through a spec/refine cycle.


def test_urban_municipalities_membership() -> None:
    """REQ-4: URBAN_MUNICIPALITIES is a 5-entry frozenset matching verbatim.

    Asserts (a) the export is a ``frozenset`` (immutable; safe to share
    across requests), (b) ``len() == 5`` (no off-by-one drift), and (c)
    set-equality against the canonical 5-string set — exactly these 5
    strings byte-exact (ASCII + Lithuanian diacritics), no more, no fewer.
    The casing matches ``savivaldybe.code`` lookup rows verbatim — the
    urban classifier compares without normalisation.
    """
    from app.modules.vehicles.services import URBAN_MUNICIPALITIES

    assert isinstance(URBAN_MUNICIPALITIES, frozenset), (
        f"URBAN_MUNICIPALITIES must be a frozenset; got {type(URBAN_MUNICIPALITIES)!r}"
    )
    actual_len = len(URBAN_MUNICIPALITIES)
    assert actual_len == 5, (
        f"URBAN_MUNICIPALITIES must have exactly 5 entries; got {actual_len}"
    )
    canonical = frozenset(
        {
            "Vilniaus m. sav.",
            "Kauno m. sav.",
            "Klaipėdos m. sav.",
            "Šiaulių m. sav.",
            "Panevėžio m. sav.",
        }
    )
    assert canonical == URBAN_MUNICIPALITIES


# ===========================================================================
# T04 — /stats/regional/by-region?granularity=municipality happy path (REQ-2),
# invalid-granularity 422, and empty-DB 404 (REQ-6 for this endpoint).
# ===========================================================================
#
# Fixture distribution by ``savivaldybe`` (sample-regional.csv,
# snapshot 2026-01-01) — 7 distinct municipalities, all non-NULL:
#   Vilniaus m. sav.: 4 rows  (urban)
#   Kauno m. sav.: 4 rows     (urban)
#   Klaipėdos m. sav.: 2 rows (urban)
#   Trakų r. sav.: 1 row      (rural)
#   Prienų r. sav.: 1 row     (rural)
#   Kaišiadorių r. sav.: 1 row (rural)
#   Kretingos r. sav.: 1 row  (rural)
#
# Total = 14 rows; no NULL ``SAVIVALDYBE`` rows in the fixture, so no
# ``"Unknown"`` bucket on the populated municipality path.


@pytest.mark.asyncio
async def test_by_region_municipality_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2: municipality granularity returns per-``savivaldybe`` counts.

    Response shape: ``{snapshot_date, granularity: "municipality",
    items: [{region_code, region_description_en, count}, ...]}`` sorted
    by ``count`` desc. Every municipality in the fixture appears with
    the correct count; no ``"Unknown"`` bucket (the fixture has no NULL
    ``SAVIVALDYBE`` rows).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_REGION}?granularity=municipality")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["granularity"] == "municipality"

    items = body["items"]
    assert len(items) == 7, f"expected 7 distinct municipalities; got {len(items)}"

    # Each row carries the granularity-neutral lookup shape.
    for item in items:
        assert set(item.keys()) == {
            "region_code",
            "region_description_en",
            "count",
        }, f"row keys must match regional shape; got {sorted(item.keys())!r}"

    # Sorted by count desc (ties allowed).
    counts = [item["count"] for item in items]
    assert counts == sorted(counts, reverse=True), (
        f"items must be sorted by count desc; got {counts!r}"
    )

    by_code = {item["region_code"]: item["count"] for item in items}
    assert by_code == {
        "Vilniaus m. sav.": 4,
        "Kauno m. sav.": 4,
        "Klaipėdos m. sav.": 2,
        "Trakų r. sav.": 1,
        "Prienų r. sav.": 1,
        "Kaišiadorių r. sav.": 1,
        "Kretingos r. sav.": 1,
    }
    # No ``"Unknown"`` bucket (fixture has no NULL ``SAVIVALDYBE`` rows).
    assert "Unknown" not in by_code


@pytest.mark.asyncio
async def test_by_region_invalid_granularity_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2: invalid ``granularity`` value → 422 from FastAPI literal validation.

    The route's ``Literal["county", "municipality"]`` annotation makes
    422 the user-facing surface for invalid input — pydantic rejects
    the request before the handler is invoked, so no DB state is
    required to assert the contract (login is still needed because the
    auth dependency runs before query-param validation in FastAPI's
    dependency-resolution order; we seed/login the same way as the
    happy-path test).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_BY_REGION}?granularity=foo")
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_by_region_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: empty DB → 404 with byte-exact ``"no snapshots ingested yet"``.

    Mirrors the empty-DB-404 contract shipped by every
    ``/stats/*`` endpoint family. No ingestion is performed; the user
    is seeded only to satisfy the auth gate. Both the
    ``granularity=county`` AND ``granularity=municipality`` paths
    surface the same envelope — both branches honour the contract.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    for granularity in ("county", "municipality"):
        response = await http_client.get(f"{_STATS_BY_REGION}?granularity={granularity}")
        assert response.status_code == 404, (
            f"granularity={granularity!r}: expected 404, got "
            f"{response.status_code}: {response.text!r}"
        )
        assert response.json() == {"detail": "no snapshots ingested yet"}, (
            f"granularity={granularity!r}: detail body must be byte-exact"
        )


# ===========================================================================
# T05 — /stats/regional/composition (REQ-5): single GROUP BY for the two
# ranking widgets (corporate-concentration + avg-age) with NO N+1 fan-out.
# ===========================================================================
#
# Per-county expected payload (sample-regional.csv, snapshot 2026-01-01):
#
#   KAU: total=6, juridinis=1   → juridinis_pct=0.1667
#        ages [6, 2, 8, 16, 35, 12]            → avg=13.1667
#   KLA: total=3, juridinis=2   → juridinis_pct=0.6667
#        ages [11, 1, 3]                       → avg=5.0
#   VIL: total=5, juridinis=3   → juridinis_pct=0.6
#        ages [9, 7, 4, 2, 10]                 → avg=6.4
#
# Per-municipality expected payload (subset checked by tests):
#
#   Kaišiadorių r. sav.: total=1, juridinis=0 → 0.0; ages [12]      → 12.0
#   Kauno m. sav.:       total=4, juridinis=1 → 0.25; ages [6,2,8,16]→ 8.0
#   Klaipėdos m. sav.:   total=2, juridinis=2 → 1.0; ages [11,1]    → 6.0
#   Kretingos r. sav.:   total=1, juridinis=0 → 0.0; ages [3]       → 3.0
#   Prienų r. sav.:      total=1, juridinis=0 → 0.0; ages [35]      → 35.0
#   Trakų r. sav.:       total=1, juridinis=1 → 1.0; ages [10]      → 10.0
#   Vilniaus m. sav.:    total=4, juridinis=2 → 0.5; ages [9,7,4,2] → 5.5
#
# All ages computed via ``snapshot_date.year - GAMYBOS_METAI`` (the
# tier-1 source of ``vehicle_age_years``); the fixture sets
# ``GAMYBOS_METAI`` non-NULL on every row so the AVG denominator equals
# the bucket's ``total``.
#
# Items are returned in ``region_code`` ascending order (REQ-5 — the
# client sorts client-side for the ranking display); ``juridinis_pct``
# is rounded to 4 decimals (REQ-5 acceptance), 0.0 when total == 0.
# ``avg_vehicle_age_years`` is null when no non-NULL ``vehicle_age_years``
# rows exist in a bucket (none in this fixture; the dedicated empty-bucket
# behaviour is asserted in the explicit-pin / empty-DB tests).


@pytest.mark.asyncio
async def test_regional_composition_all_county_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 (county): one item per county, juridinis_pct + avg_age math.

    Asserts the response shape ``{snapshot_date, granularity: "county",
    items: [{region_code, region_description_en, total, juridinis,
    juridinis_pct, avg_vehicle_age_years}, ...]}``, items returned in
    ``region_code`` ascending order (3 counties: KAU, KLA, VIL), and
    the per-region math is correct for every county in the fixture.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_REGIONAL_COMPOSITION}?granularity=county")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["granularity"] == "county"

    items = body["items"]
    assert len(items) == 3, f"expected 3 distinct counties; got {len(items)}"

    # Each row carries the composition shape verbatim.
    expected_keys = {
        "region_code",
        "region_description_en",
        "total",
        "juridinis",
        "juridinis_pct",
        "avg_vehicle_age_years",
    }
    for item in items:
        assert set(item.keys()) == expected_keys, (
            f"row keys must match composition shape; got {sorted(item.keys())!r}"
        )

    # Items returned in region_code ascending — KAU, KLA, VIL.
    codes = [item["region_code"] for item in items]
    assert codes == sorted(codes), (
        f"items must be sorted by region_code asc; got {codes!r}"
    )
    assert codes == ["KAU", "KLA", "VIL"]

    by_code = {item["region_code"]: item for item in items}

    # KAU: 6 rows, 1 juridinis (Audi A6 / row 8), juridinis_pct=1/6.
    kau = by_code["KAU"]
    assert kau["total"] == 6
    assert kau["juridinis"] == 1
    assert kau["juridinis_pct"] == pytest.approx(0.1667, abs=1e-4)
    # Ages: [6, 2, 8, 16, 35, 12] → avg=13.1667.
    assert kau["avg_vehicle_age_years"] == pytest.approx(13.1667, abs=1e-3)

    # KLA: 3 rows, 2 juridinis, juridinis_pct=2/3=0.6667.
    kla = by_code["KLA"]
    assert kla["total"] == 3
    assert kla["juridinis"] == 2
    assert kla["juridinis_pct"] == pytest.approx(0.6667, abs=1e-4)
    # Ages: [11, 1, 3] → avg=5.0.
    assert kla["avg_vehicle_age_years"] == pytest.approx(5.0, abs=1e-3)

    # VIL: 5 rows, 3 juridinis, juridinis_pct=3/5=0.6.
    vil = by_code["VIL"]
    assert vil["total"] == 5
    assert vil["juridinis"] == 3
    assert vil["juridinis_pct"] == pytest.approx(0.6, abs=1e-4)
    # Ages: [9, 7, 4, 2, 10] → avg=6.4.
    assert vil["avg_vehicle_age_years"] == pytest.approx(6.4, abs=1e-3)


@pytest.mark.asyncio
async def test_regional_composition_all_municipality_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 (municipality): one item per municipality, asc-by-code.

    Asserts the same envelope as the county test for the 7 distinct
    municipalities in the fixture, with per-row juridinis_pct +
    avg_vehicle_age_years math validated for at least 2 buckets per
    REQ-5 acceptance.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_REGIONAL_COMPOSITION}?granularity=municipality"
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["granularity"] == "municipality"

    items = body["items"]
    assert len(items) == 7, f"expected 7 distinct municipalities; got {len(items)}"

    # Items returned in region_code ascending order — Lithuanian-locale
    # ordering is database-dependent; we assert plain lexicographic asc
    # over the 7 strings (Postgres' default text collation matches
    # Python's str < operator for these ASCII-prefix-distinct names).
    codes = [item["region_code"] for item in items]
    assert codes == sorted(codes), (
        f"items must be sorted by region_code asc; got {codes!r}"
    )

    by_code = {item["region_code"]: item for item in items}
    assert set(by_code.keys()) == {
        "Vilniaus m. sav.",
        "Kauno m. sav.",
        "Klaipėdos m. sav.",
        "Trakų r. sav.",
        "Prienų r. sav.",
        "Kaišiadorių r. sav.",
        "Kretingos r. sav.",
    }

    # Spot-check 2 buckets per REQ-5 acceptance (≥2 regions).

    # Vilniaus m. sav.: 4 rows, 2 juridinis → 0.5; ages [9, 7, 4, 2] → 5.5.
    vlnu = by_code["Vilniaus m. sav."]
    assert vlnu["total"] == 4
    assert vlnu["juridinis"] == 2
    assert vlnu["juridinis_pct"] == pytest.approx(0.5, abs=1e-4)
    assert vlnu["avg_vehicle_age_years"] == pytest.approx(5.5, abs=1e-3)

    # Klaipėdos m. sav.: 2 rows, 2 juridinis → 1.0; ages [11, 1] → 6.0.
    klp = by_code["Klaipėdos m. sav."]
    assert klp["total"] == 2
    assert klp["juridinis"] == 2
    assert klp["juridinis_pct"] == pytest.approx(1.0, abs=1e-4)
    assert klp["avg_vehicle_age_years"] == pytest.approx(6.0, abs=1e-3)

    # Single-row Prienų r. sav.: 1 row, 0 juridinis → 0.0; age [35] → 35.0.
    prn = by_code["Prienų r. sav."]
    assert prn["total"] == 1
    assert prn["juridinis"] == 0
    assert prn["juridinis_pct"] == pytest.approx(0.0, abs=1e-4)
    assert prn["avg_vehicle_age_years"] == pytest.approx(35.0, abs=1e-3)

    # No NULL-municipality rows → no Unknown bucket.
    assert "Unknown" not in by_code


@pytest.mark.asyncio
async def test_regional_composition_all_invalid_granularity_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5: invalid ``granularity`` value → 422 from FastAPI literal validation.

    Mirrors the by-region invalid-granularity contract — the route's
    ``Literal["county", "municipality"]`` annotation surfaces 422 BEFORE
    the handler runs.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_REGIONAL_COMPOSITION}?granularity=foo")
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_regional_composition_all_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 / REQ-6: empty DB → 404 ``"no snapshots ingested yet"``.

    Mirrors the empty-DB-404 contract on every other ``/stats/*``
    endpoint family. Both granularity branches surface the same
    envelope.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    for granularity in ("county", "municipality"):
        response = await http_client.get(
            f"{_STATS_REGIONAL_COMPOSITION}?granularity={granularity}"
        )
        assert response.status_code == 404, (
            f"granularity={granularity!r}: expected 404, got "
            f"{response.status_code}: {response.text!r}"
        )
        assert response.json() == {"detail": "no snapshots ingested yet"}, (
            f"granularity={granularity!r}: detail body must be byte-exact"
        )


# ===========================================================================
# T06 — /stats/region/{region_code}/brands (REQ-3): top-10 brands per region.
# ===========================================================================
#
# Granularity inference: ``region_code`` is looked up first in
# ``apskritis.code``, then in the free-text ``vehicle_snapshots.savivaldybe``
# column (no ``Savivaldybe`` lookup table — see T04 notes for the rationale).
# Ambiguous codes (somehow present in both) prefer county per REQ-3.
# Unknown codes (in neither) → 404 ``"region not found"``.
#
# Fixture distribution by ``MARKE`` per region (sample-regional.csv):
#
#   County granularity:
#     KAU (6 rows): BMW=1, TOYOTA=1, VOLVO=2, LADA=1, RENAULT=1 → 5 brands
#     VIL (5 rows): BMW=1, AUDI=1, TOYOTA=1, TESLA=1, MERCEDES=1 → 5 brands
#     KLA (3 rows): AUDI=1, TESLA=1, NISSAN=1 → 3 brands
#
#   Municipality granularity (subset checked by tests):
#     Vilniaus m. sav. (4 rows): BMW=1, AUDI=1, TOYOTA=1, TESLA=1 → 4 brands
#     Kauno m. sav.    (4 rows): BMW=1, TOYOTA=1, VOLVO=2 → 3 brands
#     Klaipėdos m. sav. (2 rows): AUDI=1, TESLA=1 → 2 brands
#     Trakų r. sav.    (1 row): MERCEDES=1 → 1 brand
#
# Every region has < 10 distinct brands, so the LIMIT 10 boundary is
# trivially satisfied; the ≤10-items contract is asserted directly.


@pytest.mark.asyncio
async def test_region_brands_county_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3: county-coded region returns top-brands list, granularity inferred.

    Asserts (a) the response shape ``{snapshot_date, region_code,
    granularity: "county", items: [{marke, count}, ...]}``, (b) ≤10
    items, (c) sorted by ``count`` desc, (d) every brand in the
    fixture-county appears with the correct count.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_REGION_BRANDS_PREFIX}/KAU/brands")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["region_code"] == "KAU"
    assert body["granularity"] == "county"

    items = body["items"]
    assert len(items) <= 10, f"expected ≤10 items, got {len(items)}"
    assert len(items) == 5, f"KAU has 5 distinct brands; got {len(items)}"

    # Each row carries only ``marke`` + ``count``.
    for item in items:
        assert set(item.keys()) == {"marke", "count"}, (
            f"row keys must be {{marke, count}}; got {sorted(item.keys())!r}"
        )

    # Sorted by count desc — VOLVO=2 leads, others tie at 1.
    counts = [item["count"] for item in items]
    assert counts == sorted(counts, reverse=True), (
        f"items must be sorted by count desc; got {counts!r}"
    )
    by_marke = {item["marke"]: item["count"] for item in items}
    assert by_marke == {
        "VOLVO": 2,
        "BMW": 1,
        "TOYOTA": 1,
        "LADA": 1,
        "RENAULT": 1,
    }


@pytest.mark.asyncio
async def test_region_brands_municipality_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3: municipality-coded region returns top-brands, granularity inferred.

    A municipality code (e.g. ``"Vilniaus m. sav."``) does NOT appear in
    the ``apskritis`` lookup, but DOES appear as the free-text
    ``vehicle_snapshots.savivaldybe`` column → granularity inference
    selects ``"municipality"`` and dispatches the per-municipality query.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    # URL-encode the LT name spaces / dots — httpx handles the encoding
    # for us when the segment is passed via params= but we want to keep
    # the URL shape close to the wire format.
    response = await http_client.get(
        f"{_STATS_REGION_BRANDS_PREFIX}/Vilniaus m. sav./brands",
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["region_code"] == "Vilniaus m. sav."
    assert body["granularity"] == "municipality"

    items = body["items"]
    assert len(items) <= 10
    assert len(items) == 4, f"Vilniaus m. sav. has 4 distinct brands; got {len(items)}"

    by_marke = {item["marke"]: item["count"] for item in items}
    assert by_marke == {"BMW": 1, "AUDI": 1, "TOYOTA": 1, "TESLA": 1}


@pytest.mark.asyncio
async def test_region_brands_unknown_region_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3: unknown ``region_code`` → 404 byte-exact ``"region not found"``.

    A code that matches NEITHER ``apskritis.code`` NOR any value in
    ``vehicle_snapshots.savivaldybe`` for the resolved snapshot raises
    a 404 with the byte-exact ``"region not found"`` detail body.
    Empty-DB-404 is asserted by a separate test below.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_REGION_BRANDS_PREFIX}/ZZZ/brands")
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "region not found"}


@pytest.mark.asyncio
async def test_region_brands_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6 (per endpoint): empty DB → 404 ``"no snapshots ingested yet"``.

    The empty-DB envelope takes precedence over the unknown-region
    envelope: when no snapshot has been ingested at all, every region
    code is unknown by definition, but the contract surfaces the
    ``"no snapshots ingested yet"`` body shipped by every other
    ``/stats/*`` endpoint family.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_REGION_BRANDS_PREFIX}/KAU/brands")
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T07 — /stats/region/{region_code}/composition (REQ-4): urban/rural +
# owner-type split + avg vehicle age per region.
# ===========================================================================
#
# Lookup-then-dispatch pattern (mirrors T06): ``region_code`` is looked
# up first in ``apskritis.code``; if it hits, the county branch sums
# urban/rural across the snapshot rows in that county by classifying
# each row's ``savivaldybe`` against ``URBAN_MUNICIPALITIES``. Otherwise
# the helper checks whether any row in the snapshot has
# ``savivaldybe == region_code``; if so, the municipality branch
# classifies the whole region as urban (when the code is in
# ``URBAN_MUNICIPALITIES``) or rural. If neither lookup hits → 404
# byte-exact ``"region not found"``. Empty-DB → 404 byte-exact
# ``"no snapshots ingested yet"`` (precedes the unknown-region check).
#
# Fixture distribution by region (sample-regional.csv, snapshot 2026-01-01):
#
#   County KAU (6 rows):
#     - Kauno m. sav. (urban, 4 rows): BMW=Fizinis age 6, TOYOTA=Fizinis
#       age 2, VOLVO=Juridinis age 8, VOLVO=Fizinis age 16
#     - Prienų r. sav. (rural, 1 row): LADA=Fizinis age 35
#     - Kaišiadorių r. sav. (rural, 1 row): RENAULT=Fizinis age 12
#     → urban=4, rural=2; fizinis=5, juridinis=1; ages: 6,2,8,16,35,12
#       sum=79 mean=13.166666… (no NULLs, all rows carry production_year)
#
#   County VIL (5 rows):
#     - Vilniaus m. sav. (urban, 4): BMW=Fizinis 9, AUDI=Juridinis 7,
#       TOYOTA=Fizinis 4, TESLA=Juridinis 2
#     - Trakų r. sav. (rural, 1): MERCEDES=Juridinis 10
#     → urban=4, rural=1; fizinis=2, juridinis=3; ages 9,7,4,2,10
#       sum=32 mean=6.4
#
#   County KLA (3 rows):
#     - Klaipėdos m. sav. (urban, 2): AUDI=Juridinis 11, TESLA=Juridinis 1
#     - Kretingos r. sav. (rural, 1): NISSAN=Fizinis 3
#     → urban=2, rural=1; fizinis=1, juridinis=2; ages 11,1,3 sum=15 mean=5.0
#
#   Municipality Vilniaus m. sav. (urban, 4 rows):
#     all 4 urban; fizinis=2, juridinis=2; ages 9,7,4,2 mean=5.5
#
#   Municipality Trakų r. sav. (rural, 1 row):
#     all 1 rural; fizinis=0, juridinis=1; age 10 → mean=10.0
#
# Every row in the fixture carries a non-NULL VALD_TIPAS, so the
# ``unknown`` owner-type bucket is omitted from every payload — the
# spec contract is asserted by the dedicated municipality / county
# tests (response body MUST NOT contain an ``unknown`` key when the
# bucket is empty).


@pytest.mark.asyncio
async def test_region_composition_county_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: county-coded region returns urban/rural + owner-type + avg-age.

    For ``KAU`` (county): urban = sum across ``Kauno m. sav.`` (the urban
    municipality inside KAU) = 4; rural = ``Prienų r. sav.`` + ``Kaišiadorių
    r. sav.`` = 2. Owner type fizinis=5, juridinis=1, no NULLs → no
    ``unknown`` key. avg_vehicle_age_years = 79/6 = 13.166… (4-decimal-
    rounded by the helper for stable wire-format).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_REGION_BRANDS_PREFIX}/KAU/composition",
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"
    assert body["region_code"] == "KAU"
    assert body["granularity"] == "county"

    assert body["urban_rural"] == {"urban": 4, "rural": 2}, (
        f"KAU urban/rural split must be 4/2; got {body['urban_rural']!r}"
    )

    # Owner type: 5 fizinis + 1 juridinis. No NULL VALD_TIPAS rows in the
    # fixture → ``unknown`` key MUST be absent (response_model_exclude_defaults).
    assert body["owner_type"] == {"fizinis": 5, "juridinis": 1}, (
        f"KAU owner_type must be {{fizinis: 5, juridinis: 1}}; got {body['owner_type']!r}"
    )
    assert "unknown" not in body["owner_type"], (
        f"unknown key must be absent when bucket is empty; got {body['owner_type']!r}"
    )

    # avg_vehicle_age_years = (6+2+8+16+35+12) / 6 = 79/6 ≈ 13.1667.
    assert body["avg_vehicle_age_years"] == pytest.approx(79 / 6, abs=1e-4), (
        f"KAU avg_vehicle_age_years must be 79/6; got {body['avg_vehicle_age_years']!r}"
    )


@pytest.mark.asyncio
async def test_region_composition_urban_municipality_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: urban municipality (in URBAN_MUNICIPALITIES) → all urban.

    ``Vilniaus m. sav.`` is in the canonical 5-entry set, so a
    municipality-coded request resolves to ``granularity="municipality"``
    and EVERY row in that municipality is classified urban.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_REGION_BRANDS_PREFIX}/Vilniaus m. sav./composition",
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["region_code"] == "Vilniaus m. sav."
    assert body["granularity"] == "municipality"

    # All 4 rows urban (the municipality itself is in URBAN_MUNICIPALITIES).
    assert body["urban_rural"] == {"urban": 4, "rural": 0}

    # 2 fizinis + 2 juridinis, no NULL → no ``unknown`` key.
    assert body["owner_type"] == {"fizinis": 2, "juridinis": 2}
    assert "unknown" not in body["owner_type"]

    # ages 9,7,4,2 → mean 5.5
    assert body["avg_vehicle_age_years"] == pytest.approx(5.5, abs=1e-4)


@pytest.mark.asyncio
async def test_region_composition_rural_municipality_happy_path(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: rural municipality (NOT in URBAN_MUNICIPALITIES) → all rural.

    ``Trakų r. sav.`` is outside the 5-entry urban set, so the entire
    municipality classifies rural.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_REGION_BRANDS_PREFIX}/Trakų r. sav./composition",
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["region_code"] == "Trakų r. sav."
    assert body["granularity"] == "municipality"

    # All 1 row rural.
    assert body["urban_rural"] == {"urban": 0, "rural": 1}

    # 0 fizinis + 1 juridinis. ``fizinis: 0`` is the model default →
    # response_model_exclude_defaults strips it. The juridinis count is 1
    # (truthy default override). The ``unknown`` key is absent (no NULL).
    assert body["owner_type"].get("juridinis") == 1
    assert "unknown" not in body["owner_type"]
    # ``fizinis`` may or may not appear (=0 is the default); both shapes
    # honour the contract because the client treats absent-or-zero
    # identically.
    assert body["owner_type"].get("fizinis", 0) == 0

    # age 10 → mean 10.0
    assert body["avg_vehicle_age_years"] == pytest.approx(10.0, abs=1e-4)


@pytest.mark.asyncio
async def test_region_composition_unknown_region_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: unknown ``region_code`` → 404 byte-exact ``"region not found"``."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_REGION_BRANDS_PREFIX}/ZZZ/composition",
    )
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "region not found"}


@pytest.mark.asyncio
async def test_region_composition_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6 (per endpoint): empty DB → 404 ``"no snapshots ingested yet"``.

    Empty-DB envelope precedes the unknown-region envelope: when no
    snapshot is ingested yet, every region code is unknown by definition,
    but the contract surfaces the ``"no snapshots ingested yet"`` body
    shipped by every other ``/stats/*`` endpoint family.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(
        f"{_STATS_REGION_BRANDS_PREFIX}/KAU/composition",
    )
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ===========================================================================
# T16 — Cross-endpoint integration smoke (REQ-14): auth-401 across all 5
# routes, explicit-pin parity for the 2 list endpoints, and the
# defensive ``juridinis_pct`` total==0 edge case.
# ===========================================================================
#
# These tests are CROSS-CUTTING (one assertion shape applied to every
# endpoint owned by the spec) rather than per-endpoint behaviour — the
# per-endpoint contracts ship in T01/T04/T05/T06/T07. T16 only adds:
#
# 1. ``test_unauthenticated_returns_401_on_each_regional_endpoint`` — one
#    parametrized test against all 5 owned routes. No session cookie is
#    set; ``current_active_user`` short-circuits with 401 before any
#    handler runs. Mirrors the auth-gate pattern used by sibling test
#    modules (e.g. ``test_brand_model_search.py``'s
#    ``test_search_unauthenticated_returns_401``).
#
# 2. ``test_explicit_snapshot_date_pin_to_nonexistent_returns_200_with_empty_items`` —
#    one parametrized test against the 2 ``/stats/regional/*`` LIST
#    endpoints. ``?snapshot_date=2099-01-01`` against an empty DB returns
#    200 with ``items: []`` (NOT 404). Mirrors fleet-overview-dashboard
#    REQ-11's explicit-pin contract: the 404 envelope is reserved for
#    "no snapshots ingested yet" (caller did NOT pin AND no snapshots
#    exist) — once the caller pins a date, the burden of existence
#    checking shifts to them. The 2 ``/stats/region/{code}/*`` drill-down
#    endpoints have a different contract on a non-existent snapshot
#    (every region code is unknown → 404 ``"region not found"``) so they
#    are excluded from this test.
#
# 3. ``test_juridinis_pct_zero_when_total_zero`` — REQ-5 acceptance edge
#    case: ``juridinis_pct = 0.0`` when ``total == 0`` (server-rounded,
#    no division-by-zero). The composition GROUP BY can never emit a
#    bucket with ``total == 0`` (empty groups are filtered) so the
#    contract lives in :func:`regional._juridinis_pct` and is exercised
#    by calling the helper directly. The complementary
#    ``juridinis=0/total>0`` path (rural single-row municipality) is
#    already covered by T05's per-bucket math; this test pins the
#    ``total == 0`` defensive branch explicitly so a future refactor
#    that drops the ``if total == 0: return 0.0`` guard trips a test.

# All 5 owned regional endpoints, in REQ order (REQ-1, REQ-2, REQ-5,
# REQ-3, REQ-4). The two list endpoints are parametrized over both
# granularity values so the auth gate is asserted on the user-facing
# URL shape; the drill-down endpoints carry a region_code in the path.
_OWNED_REGIONAL_ENDPOINTS: tuple[str, ...] = (
    f"{_STATS_BY_REGION}?granularity=county",
    f"{_STATS_BY_REGION}?granularity=municipality",
    f"{_STATS_REGIONAL_COMPOSITION}?granularity=county",
    f"{_STATS_REGION_BRANDS_PREFIX}/KAU/brands",
    f"{_STATS_REGION_BRANDS_PREFIX}/KAU/composition",
)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _OWNED_REGIONAL_ENDPOINTS)
async def test_unauthenticated_returns_401_on_each_regional_endpoint(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the DB session into the http_client
    http_client: AsyncClient,
    path: str,
) -> None:
    """REQ-14: auth gate fires BEFORE any other validation on every owned route.

    No session cookie is set (no call to :func:`_login`) — the
    ``current_active_user`` dependency short-circuits with 401 before
    the handler runs. Asserted byte-uniform across all 5 endpoints
    owned by the spec so the dashboard's auth-redirect path treats
    every endpoint uniformly. Path includes ``granularity`` query param
    on the two list endpoints so the assertion is anchored at the
    user-facing URL shape (the auth dep runs before query-param
    validation in FastAPI's resolution order).
    """
    response = await http_client.get(path)
    assert response.status_code == 401, (
        f"{path}: expected 401 without session cookie, got "
        f"{response.status_code}: {response.text!r}"
    )


# Both list endpoints owned by the spec — these honour the
# fleet-overview-dashboard explicit-pin contract (200 + empty items on
# a snapshot-date pin to a date with no rows). The ``/stats/region/{code}/*``
# drill-downs are NOT included here: an explicit pin to a date with no
# rows surfaces the unknown-region 404 because every region code is
# unknown by definition when no rows exist.
_OWNED_LIST_ENDPOINTS: tuple[str, ...] = (
    _STATS_BY_REGION,
    _STATS_REGIONAL_COMPOSITION,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _OWNED_LIST_ENDPOINTS)
async def test_explicit_snapshot_date_pin_to_nonexistent_returns_200_with_empty_items(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    path: str,
) -> None:
    """REQ-14: explicit ``?snapshot_date=2099-01-01`` against an empty DB → 200.

    Mirrors fleet-overview-dashboard REQ-11: the 404 ``"no snapshots
    ingested yet"`` envelope is reserved for callers who did NOT pin a
    date AND no snapshots exist. Once the caller pins an explicit
    ``snapshot_date``, :func:`services.resolve_snapshot_date` returns it
    verbatim and the route happily executes against an empty rowset →
    200 with ``items: []`` and the pinned date echoed in
    ``snapshot_date``. Granularity defaults to ``"county"``; the
    contract is identical for ``"municipality"`` (already covered by
    T04/T05's empty-DB-404 tests on the no-pin path).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(path, params={"snapshot_date": "2099-01-01"})
    assert response.status_code == 200, (
        f"{path}: expected 200 with explicit pin, got "
        f"{response.status_code}: {response.text!r}"
    )
    body = response.json()
    assert body["snapshot_date"] == "2099-01-01", (
        f"{path}: expected snapshot_date echo '2099-01-01', got {body!r}"
    )
    assert body["items"] == [], (
        f"{path}: expected items: [] on pin to nonexistent snapshot, got {body!r}"
    )


def test_juridinis_pct_zero_when_total_zero() -> None:
    """REQ-5: ``juridinis_pct == 0.0`` when ``total == 0`` (no division-by-zero).

    The server-side display-rounding helper :func:`regional._juridinis_pct`
    returns ``0.0`` when ``total == 0`` (defensive — the GROUP BY can
    never emit a bucket with ``total == 0`` since empty groups are
    filtered, but the contract is explicit). The per-bucket math
    asserted in T05 exercises the ``total > 0`` branches; this test
    pins the ``total == 0`` defensive branch so a future refactor that
    drops the ``if total == 0`` guard trips a test rather than leaking
    a ``ZeroDivisionError``.

    Also asserts the round-trip is stable for representative non-zero
    inputs (1/3 → 0.3333, 2/3 → 0.6667) — the same 4-decimal rounding
    rule that the wire format depends on.
    """
    from app.modules.vehicles.regional import _juridinis_pct

    # The defensive branch — total == 0 must never raise ZeroDivisionError.
    assert _juridinis_pct(0, 0) == 0.0
    # Sanity: juridinis > 0 with total == 0 is a logically impossible
    # input (you can't have juridinis without any rows) but the helper
    # MUST still degrade gracefully — also returns 0.0, never crashes.
    assert _juridinis_pct(5, 0) == 0.0

    # Non-zero inputs — same 4-decimal rounding the wire format relies on.
    assert _juridinis_pct(1, 3) == 0.3333
    assert _juridinis_pct(2, 3) == 0.6667
    assert _juridinis_pct(3, 6) == 0.5
    assert _juridinis_pct(0, 5) == 0.0  # juridinis=0 with total>0 → 0/N=0.0

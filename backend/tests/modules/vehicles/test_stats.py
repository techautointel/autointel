"""T01 — Integration tests for ``GET /api/v1/vehicles/stats/total`` (REQ-1, REQ-7).

Drives the new aggregate-stats read API for the Fleet Overview Dashboard
through ``httpx.AsyncClient(transport=ASGITransport(app=app))`` against
the testcontainer Postgres. Mirrors the harness used by
``backend/tests/modules/vehicles/test_routes.py`` (auth-cookie acquisition,
DB-session override, login_rate_limiter no-op) so the tests share the
same surface.

T01 ships **only** the ``/stats/total`` endpoint. T02 / T03 layer the
remaining 5 stats endpoints onto this same module + helpers.

Coverage matrix (T01):

* **Populated**: ingest the 10-row ``sample-stats.csv`` fixture; assert
  body shape + ``total_active`` / ``total_deregistered`` / ``total``
  match the fixture's split.
* **Empty DB**: no ingest; assert 404 with body
  ``{"detail": "no snapshots ingested yet"}`` (byte-exact match to
  ``/snapshots/latest``).
* **Auth**: GET without a session cookie → 401 (mirrors REQ-5).
* **Explicit ``snapshot_date``**: pin a non-existent date; 200 with all
  three counts == 0 (no 404 when explicitly pinned per the design's
  pre-resolved decision).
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
_STATS_TOTAL = f"{_API}/vehicles/stats/total"
_STATS_BY_CATEGORY = f"{_API}/vehicles/stats/by-category"
_STATS_BY_FUEL = f"{_API}/vehicles/stats/by-fuel"
_STATS_BY_OWNER_TYPE = f"{_API}/vehicles/stats/by-owner-type"
_STATS_BY_COUNTY = f"{_API}/vehicles/stats/by-county"
_STATS_BY_AGE = f"{_API}/vehicles/stats/by-age"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-stats-user@example.com"
_TEST_PASSWORD = "Vehicles-Stats-T01-Secret"

# The ~10-row hand-crafted CSV fixture lives next to this test module so
# it can be ingested via :func:`stream_ingest_legacy` against the testcontainer.
# Spread across the 6 dimensions per REQ-13: 2 categories (M1+N1), 2 fuels
# (Dyzelinas+Benzinas), both owner types, 2 counties (VIL+KAU), 4 distinct
# GAMYBOS_METAI values, 8 active (DAE_STATUSAS=T) + 2 deregistered (=N).
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-stats.csv"


# ---------------------------------------------------------------------------
# Shared test helpers (auth-cookie acquisition mirrors test_routes.py).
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
# REQ-1: populated DB → 200 with the fixture's active / deregistered / total split.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_total_returns_active_deregistered_total_after_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with the three counts matching the fixture's split.

    The fixture has 8 rows with ``DAE_STATUSAS = "T"`` (active) and 2 with
    ``DAE_STATUSAS = "N"`` (deregistered) for a total of 10 rows.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_TOTAL)
    assert response.status_code == 200, response.text
    body = response.json()

    # Body shape per the StatsTotal schema.
    assert set(body.keys()) == {
        "snapshot_date",
        "total_active",
        "total_deregistered",
        "total",
    }
    assert body["snapshot_date"] == "2026-01-01"
    assert body["total_active"] == 8
    assert body["total_deregistered"] == 2
    assert body["total"] == 10


# ---------------------------------------------------------------------------
# REQ-7: empty DB (no snapshots ingested) → 404 with the byte-exact body.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_total_returns_404_when_no_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}``.

    The body MUST be byte-exact-equal to ``/snapshots/latest``'s 404
    body so the dashboard's ``/snapshots/latest`` 404-detection path can
    treat both endpoints uniformly.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_TOTAL)
    assert response.status_code == 404, response.text
    body = response.json()
    assert body == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# Auth: GET without a session cookie → 401 (mirrors /snapshots/latest).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_total_without_cookie_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires DB override
    http_client: AsyncClient,
) -> None:
    """Calling GET ``/stats/total`` without an auth cookie → 401."""
    response = await http_client.get(_STATS_TOTAL)
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Explicit snapshot_date pin → 200 with zero counts (no 404 when explicit).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_total_explicit_nonexistent_snapshot_date_returns_zeros(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """``?snapshot_date=YYYY-MM-DD`` for a non-existent date → 200 with all zeros.

    Per the design's pre-resolved decision: when ``snapshot_date`` IS
    supplied but the snapshot has 0 rows (e.g. typo'd date), the endpoint
    returns 200 with zero counts (NOT 404). The explicit pin shifts the
    burden of existence-checking to the caller. 404 is reserved for the
    "no snapshots ingested yet" empty-state signal.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(f"{_STATS_TOTAL}?snapshot_date=2099-12-31")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_date"] == "2099-12-31"
    assert body["total_active"] == 0
    assert body["total_deregistered"] == 0
    assert body["total"] == 0


# ---------------------------------------------------------------------------
# T02 — REQ-2 / REQ-3 / REQ-4: by-category / by-fuel / by-owner-type endpoints.
#
# All three follow the same shape:
#   {"snapshot_date": "YYYY-MM-DD",
#    "items": [{"<dim>_code": str, "<dim>_description_en": str | null,
#               "count": int}, ...]}
# sorted by ``count`` desc. ``by-owner-type`` OMITS ``description_en`` per
# REQ-4 acceptance — only ``vald_tipas_code`` + ``count``.
#
# NULL-FK collapse rule (REQ-2 acceptance): rows whose lookup-FK column is
# NULL aggregate into a single ``{"<dim>_code": "Unknown",
# "<dim>_description_en": null, "count": N}`` entry — only included when
# N > 0. The fixture has no NULL FKs in any of the three dimensions, so
# the populated tests assert the absence of an "Unknown" bucket.
#
# Empty-DB tests reuse the ``/snapshots/latest``-byte-exact 404 contract
# established in T01 (REQ-7).
# ---------------------------------------------------------------------------


# REQ-2: populated → 200 with per-KATEGORIJA_KLASE counts sorted desc.


@pytest.mark.asyncio
async def test_stats_by_category_returns_per_category_counts_after_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with per-category counts sorted desc.

    Fixture split: M1 = 9 rows, N1 = 1 row. Items are returned sorted
    desc by ``count``, so M1 must come first. No NULL ``kategorija_klase_id``
    rows in the fixture → NO ``Unknown`` bucket appears.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_CATEGORY)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # 2 categories present in the fixture (M1, N1) — no Unknown bucket.
    assert len(items) == 2
    # Each item shape: code + description_en + count.
    for item in items:
        assert set(item.keys()) == {
            "kategorija_klase_code",
            "kategorija_klase_description_en",
            "count",
        }
    # Sort order: count desc.
    assert items[0]["kategorija_klase_code"] == "M1"
    assert items[0]["count"] == 9
    assert items[1]["kategorija_klase_code"] == "N1"
    assert items[1]["count"] == 1
    # Counts sum to fixture size (REQ-2 acceptance).
    assert sum(item["count"] for item in items) == 10
    # No Unknown bucket since fixture has no NULL FKs.
    assert all(item["kategorija_klase_code"] != "Unknown" for item in items)


# REQ-7: empty DB → 404 + byte-exact body for /stats/by-category.


@pytest.mark.asyncio
async def test_stats_by_category_returns_404_when_no_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}`` (byte-exact)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_CATEGORY)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# REQ-5 (fuel-category-derivation): populated → 200 with per-fuel-category
# counts. Endpoint groups by the derived ``fuel_category`` column (8-bucket
# closed set) instead of the raw ``degalai_id`` lookup-FK. Items list MUST
# always be 8 entries in the FIXED bucket order, including zero-count
# buckets, mirroring the stable-bucket pattern from ``stats_by_age`` /
# ``stats_by_powertrain`` / ``stats_by_emission_standard``.


# Frozen bucket order — load-bearing: the response items list MUST be
# returned in this exact order with all 8 items present. Mirrors
# ``stats._FUEL_CATEGORY_BUCKETS_ORDER``. Reading the constant verbatim
# here is intentional — if the production constant ever drifts, this
# test fails and surfaces the mismatch.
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

# Canonical English descriptions per bucket — frozen at T01 of
# fuel-category-derivation in ``services._FUEL_CATEGORY_DESCRIPTIONS``.
# Asserted verbatim so the API contract surfaces drift loudly.
_FUEL_CATEGORY_DESCRIPTIONS_EXPECTED = {
    "no_engine": "No engine (trailer)",
    "electric": "Pure electric",
    "hybrid": "Hybrid",
    "diesel": "Diesel",
    "petrol": "Petrol",
    "petrol_gas": "Petrol / gas",
    "ice_unspecified": "ICE — fuel unspecified",
    "unknown": "Unknown",
}


@pytest.mark.asyncio
async def test_stats_by_fuel_returns_per_fuel_category_counts_after_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with per-fuel-category counts (REQ-5).

    Fixture split: 5 ``DEGALAI=Dyzelinas`` rows → ``diesel`` bucket and
    5 ``DEGALAI=Benzinas`` rows → ``petrol`` bucket via
    ``compute_fuel_category``'s precedence ladder. The remaining 6
    buckets are EMPTY in this fixture and MUST appear with ``count=0`` —
    fuel-category-derivation REQ-5 + design.md fixed-bucket-order rule.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FUEL)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # All 8 buckets included in fixed order — zero-count buckets appear
    # with count=0 so the chart renders 8 stable slots regardless of
    # snapshot state (REQ-5 + design § "Stats endpoint").
    assert len(items) == 8
    assert [item["fuel_category"] for item in items] == list(_FUEL_CATEGORY_BUCKETS_ORDER)

    # Schema shape: every row has exactly 3 keys with the new field names.
    # ``fuel_category_description_en`` is NON-nullable here because every
    # one of the 8 buckets has a canonical description in
    # ``_FUEL_CATEGORY_DESCRIPTIONS`` (REQ-5).
    for item in items:
        assert set(item.keys()) == {
            "fuel_category",
            "fuel_category_description_en",
            "count",
        }
        assert isinstance(item["fuel_category_description_en"], str)
        assert (
            item["fuel_category_description_en"]
            == _FUEL_CATEGORY_DESCRIPTIONS_EXPECTED[item["fuel_category"]]
        )

    # Counts: the 5 Dyzelinas + 5 Benzinas fixture rows bucket to diesel
    # + petrol respectively; everything else is empty.
    by_bucket = {item["fuel_category"]: item["count"] for item in items}
    assert by_bucket == {
        "no_engine": 0,
        "electric": 0,
        "hybrid": 0,
        "diesel": 5,
        "petrol": 5,
        "petrol_gas": 0,
        "ice_unspecified": 0,
        "unknown": 0,
    }
    assert sum(item["count"] for item in items) == 10


@pytest.mark.asyncio
async def test_stats_by_fuel_returns_8_bucket_distribution(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tmp_path,
) -> None:
    """Per-bucket regression (REQ-5 / REQ-6 acceptance): 8 fixture rows
    each landing in a DISTINCT fuel_category bucket → response surfaces
    all 8 buckets with count=1.

    Builds an inline CSV with 8 hand-crafted rows, each engineered to
    trigger exactly one branch of the precedence ladder. Confirms the
    SQL ``GROUP BY fuel_category`` end-to-end correctly differentiates
    every bucket via the live ingest path (which writes
    ``fuel_category`` per ``compute_fuel_category``).
    """
    import csv

    from app.modules.vehicles.services import stream_ingest_legacy

    # Reuse the canonical 66-column header from ``sample-stats.csv`` so
    # the inline fixture matches the schema the legacy ingest expects.
    with _FIXTURE_PATH.open(encoding="utf-8", newline="") as f:
        header_line = next(csv.reader(f))

    csv_path = tmp_path / "by-fuel-8-buckets.csv"

    # 8 rows, one per bucket. Each row sets only the columns required to
    # trigger its target branch + the foreign-key minima the ingest
    # auto-creates lookups for. ``KILMES_SALIS`` / ``DAE_STATUSAS`` /
    # ``VALD_TIPAS`` / ``APSKRITIS`` set so the lookup-resolver path
    # doesn't trip. ``GAMYBOS_METAI`` / ``RIDA`` / ``PIRM_REG_DATA*``
    # left blank — irrelevant for the by-fuel test.
    rows: list[dict[str, str]] = [
        # Bucket 1: no_engine — KATEGORIJA_KLASE in (O1..O4).
        {
            "MARKE": "SCHMITZ",
            "KOMERCINIS_PAV": "TRAILER",
            "KATEGORIJA_KLASE": "O2",
            # No DEGALAI / DARBINIS_TURIS — defaults to no_engine.
            "DAE_STATUSAS": "T",
            "KILMES_SALIS": "DEU",
            "VALD_TIPAS": "Juridinis",
            "APSKRITIS": "VIL",
        },
        # Bucket 2: electric — ELEKTRINE_TP=Y.
        {
            "MARKE": "TESLA",
            "KOMERCINIS_PAV": "MODEL3",
            "KATEGORIJA_KLASE": "M1",
            "ELEKTRINE_TP": "Y",
            "DAE_STATUSAS": "T",
            "KILMES_SALIS": "USA",
            "VALD_TIPAS": "Fizinis",
            "APSKRITIS": "VIL",
        },
        # Bucket 3: hybrid — HIBRIDINES_TP_KATEGORIJA non-null.
        {
            "MARKE": "TOYOTA",
            "KOMERCINIS_PAV": "PRIUS",
            "KATEGORIJA_KLASE": "M1",
            "HIBRIDINES_TP_KATEGORIJA": "NOVC-HEV",
            "DAE_STATUSAS": "T",
            "KILMES_SALIS": "JPN",
            "VALD_TIPAS": "Fizinis",
            "APSKRITIS": "VIL",
        },
        # Bucket 4: diesel — DEGALAI=Dyzelinas, no other signals.
        {
            "MARKE": "VW",
            "KOMERCINIS_PAV": "PASSAT",
            "KATEGORIJA_KLASE": "M1",
            "DEGALAI": "Dyzelinas",
            "DAE_STATUSAS": "T",
            "KILMES_SALIS": "DEU",
            "VALD_TIPAS": "Fizinis",
            "APSKRITIS": "VIL",
        },
        # Bucket 5: petrol — DEGALAI=Benzinas.
        {
            "MARKE": "RENAULT",
            "KOMERCINIS_PAV": "CLIO",
            "KATEGORIJA_KLASE": "M1",
            "DEGALAI": "Benzinas",
            "DAE_STATUSAS": "T",
            "KILMES_SALIS": "FRA",
            "VALD_TIPAS": "Fizinis",
            "APSKRITIS": "VIL",
        },
        # Bucket 6: petrol_gas — DEGALAI substring matches "Dujos".
        {
            "MARKE": "DACIA",
            "KOMERCINIS_PAV": "DUSTER",
            "KATEGORIJA_KLASE": "M1",
            "DEGALAI": "Suskystintos_dujos",
            "DAE_STATUSAS": "T",
            "KILMES_SALIS": "ROU",
            "VALD_TIPAS": "Fizinis",
            "APSKRITIS": "VIL",
        },
        # Bucket 7: ice_unspecified — DARBINIS_TURIS > 0, no clean DEGALAI.
        {
            "MARKE": "LADA",
            "KOMERCINIS_PAV": "NIVA",
            "KATEGORIJA_KLASE": "M1",
            "DARBINIS_TURIS": "1690",
            # No DEGALAI / no electric / no hybrid signal.
            "DAE_STATUSAS": "T",
            "KILMES_SALIS": "RUS",
            "VALD_TIPAS": "Fizinis",
            "APSKRITIS": "VIL",
        },
        # Bucket 8: unknown — no signals at all (just the FK minima).
        {
            "MARKE": "MYSTERY",
            "KOMERCINIS_PAV": "MACHINE",
            "KATEGORIJA_KLASE": "M1",
            "DAE_STATUSAS": "T",
            "KILMES_SALIS": "XXX",
            "VALD_TIPAS": "Fizinis",
            "APSKRITIS": "VIL",
        },
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(header_line)
        for overrides in rows:
            writer.writerow([overrides.get(col, "") for col in header_line])

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FUEL)
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 8
    by_bucket = {item["fuel_category"]: item["count"] for item in items}
    # Every bucket has exactly 1 row from the inline fixture.
    assert by_bucket == dict.fromkeys(_FUEL_CATEGORY_BUCKETS_ORDER, 1)


# REQ-7: empty DB → 404 + byte-exact body for /stats/by-fuel.


@pytest.mark.asyncio
async def test_stats_by_fuel_returns_404_when_no_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}`` (byte-exact)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FUEL)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# REQ-4: populated → 200 with per-VALD_TIPAS counts; description_en OMITTED.


@pytest.mark.asyncio
async def test_stats_by_owner_type_returns_per_owner_type_counts_after_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with per-owner-type counts sorted desc.

    Fixture split: Fizinis = 6, Juridinis = 4. Items sorted by count desc.
    Per REQ-4 the response items OMIT ``description_en`` — only
    ``vald_tipas_code`` + ``count``. No NULL FK rows → no Unknown bucket.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_OWNER_TYPE)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    assert len(items) == 2
    # Each item is exactly {vald_tipas_code, count} — NO description_en.
    for item in items:
        assert set(item.keys()) == {"vald_tipas_code", "count"}
    # Sort order: count desc → Fizinis (6) before Juridinis (4).
    assert items[0]["vald_tipas_code"] == "Fizinis"
    assert items[0]["count"] == 6
    assert items[1]["vald_tipas_code"] == "Juridinis"
    assert items[1]["count"] == 4
    # Counts sum to fixture size.
    assert sum(item["count"] for item in items) == 10
    assert all(item["vald_tipas_code"] != "Unknown" for item in items)


# REQ-7: empty DB → 404 + byte-exact body for /stats/by-owner-type.


@pytest.mark.asyncio
async def test_stats_by_owner_type_returns_404_when_no_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}`` (byte-exact)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_OWNER_TYPE)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# T03 — REQ-5 / REQ-6: by-county / by-age endpoints.
#
# ``by-county`` mirrors T02's lookup-FK-joined shape (LEFT JOIN through
# ``apskritis``; rows with NULL ``apskritis_id`` collapse into a single
# ``Unknown`` bucket — only emitted when N > 0). Items are sorted by
# ``count`` desc and zero-count buckets are OMITTED (no row in the
# response means no rows in the snapshot for that county).
#
# ``by-age`` is its own pattern — no lookup join; the bucket label is
# computed from the materialized ``vehicle_age_years`` column via a
# ``CASE WHEN`` expression. Per REQ-6 acceptance the items list is
# ALWAYS 7 items long in the FIXED order
# ``["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]`` —
# zero-count buckets ARE INCLUDED so the client can render a stable
# 7-bar chart. Asserted via byte-exact list comparison.
#
# Empty-DB tests reuse the ``/snapshots/latest``-byte-exact 404 contract
# established in T01 (REQ-7).
# ---------------------------------------------------------------------------


# REQ-5: populated → 200 with per-APSKRITIS counts sorted desc.


@pytest.mark.asyncio
async def test_stats_by_county_returns_per_county_counts_after_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with per-county counts sorted desc.

    Fixture split: VIL = 6 rows (VW, BMW, AUDI, RENAULT, OPEL, SKODA),
    KAU = 4 rows (TOYOTA, MERCEDES, FORD, PEUGEOT). Items returned sorted
    desc by ``count``. The ``apskritis`` lookup rows are auto-created at
    ingest with ``description_en=NULL``; the test asserts they pass
    through as ``None`` (not omitted, not stringified).
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_COUNTY)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # 2 counties present in the fixture (VIL, KAU) — no Unknown bucket.
    assert len(items) == 2
    for item in items:
        assert set(item.keys()) == {
            "apskritis_code",
            "apskritis_description_en",
            "count",
        }
    # Sort order: count desc → VIL (6) before KAU (4).
    assert items[0]["apskritis_code"] == "VIL"
    assert items[0]["count"] == 6
    assert items[0]["apskritis_description_en"] is None
    assert items[1]["apskritis_code"] == "KAU"
    assert items[1]["count"] == 4
    assert items[1]["apskritis_description_en"] is None
    # Counts sum to fixture size (REQ-5 acceptance).
    assert sum(item["count"] for item in items) == 10
    # No Unknown bucket since fixture has no NULL FKs.
    assert all(item["apskritis_code"] != "Unknown" for item in items)


# REQ-7: empty DB → 404 + byte-exact body for /stats/by-county.


@pytest.mark.asyncio
async def test_stats_by_county_returns_404_when_no_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}`` (byte-exact)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_COUNTY)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# REQ-6: populated → 200 with the 7 fixed age buckets in FIXED order.


@pytest.mark.asyncio
async def test_stats_by_age_returns_7_fixed_buckets_in_order_after_ingest(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Populated fixture → 200 with all 7 buckets in FIXED order.

    Fixture has GAMYBOS_METAI ∈ {2016, 2018, 2019, 2020, 2022} with
    snapshot_date = 2026-01-01, so ``vehicle_age_years`` ∈ {10, 8, 7, 6, 4}:

    * ``<3 yrs`` → 0
    * ``3-5``    → 2 (RENAULT 2022 + PEUGEOT 2022)
    * ``6-10``   → 8 (everything else: 2016, 2018x2, 2019x2, 2020x3)
    * ``11-15``  → 0
    * ``16-20``  → 0
    * ``>20``    → 0
    * ``unknown``→ 0 (no NULL gamybos_metai in fixture)

    Per REQ-6 acceptance the response items list is ALWAYS 7 items long
    in this fixed order — zero-count buckets are INCLUDED. Asserted via
    byte-exact list comparison.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=_FIXTURE_PATH, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_AGE)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # Each item shape: only age_bucket + count (no description_en).
    for item in items:
        assert set(item.keys()) == {"age_bucket", "count"}
    # Byte-exact list comparison — fixed order, zero-count buckets included.
    assert items == [
        {"age_bucket": "<3 yrs", "count": 0},
        {"age_bucket": "3-5", "count": 2},
        {"age_bucket": "6-10", "count": 8},
        {"age_bucket": "11-15", "count": 0},
        {"age_bucket": "16-20", "count": 0},
        {"age_bucket": ">20", "count": 0},
        {"age_bucket": "unknown", "count": 0},
    ]
    # Sum of counts must equal fixture size.
    assert sum(item["count"] for item in items) == 10


# REQ-7: empty DB → 404 + byte-exact body for /stats/by-age.


@pytest.mark.asyncio
async def test_stats_by_age_returns_404_when_no_snapshots(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """Empty DB → 404 + ``{"detail": "no snapshots ingested yet"}`` (byte-exact)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_AGE)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# vehicle-age-fallback T06 — cross-REQ regression test.
#
# Proves the 3-tier fallback hierarchy from REQ-1 flows all the way through
# the dashboard's ``/stats/by-age`` aggregate: a row with ONLY
# ``PIRM_REG_DATA_LT`` populated (the lowest-precision tier, used as
# last-resort fallback) MUST land in the correct age bucket — NOT in the
# ``unknown`` bucket as it would have under the strict-``GAMYBOS_METAI``
# semantic this spec partially supersedes (see spec.md § "Decision:
# fallback hierarchy + companion source column").
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_by_age_includes_fallback_derived_ages(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tmp_path: Path,
) -> None:
    """A ``PIRM_REG_DATA_LT``-only row lands in the correct age bucket.

    Builds a 1-row CSV with ``GAMYBOS_METAI=""``, ``PIRM_REG_DATA=""``,
    ``PIRM_REG_DATA_LT="2018-05-01"`` and snapshot date ``2026-01-01`` so
    the row's effective age is ``2026 - 2018 = 8`` (tier-3 fallback fires).
    Calls ``GET /stats/by-age`` and asserts:

    * The row counts in the ``6-10`` bucket (NOT ``unknown``) — proves
      the SQL ``CASE WHEN`` in the migration backfill matches the
      Python if/elif fallback ladder for this tier.
    * The ``unknown`` bucket count is ``0`` — proves the row did NOT
      fall through to the residual.

    This is the cross-REQ regression test for the spec: it pins REQ-1
    (fallback) + REQ-3 (backfill) + REQ-6 (dashboard semantics) together
    via a single end-to-end assertion. Without the fallback, this row
    would appear in the ``unknown`` bucket and the test would fail.
    """
    import csv

    from app.modules.vehicles.services import stream_ingest_legacy

    # Reuse the canonical 66-column header from ``sample-stats.csv`` so
    # the inline fixture matches the schema the legacy ingest expects.
    with _FIXTURE_PATH.open(encoding="utf-8", newline="") as f:
        header_line = next(csv.reader(f))

    csv_path = tmp_path / "by-age-fallback-row.csv"
    # Build a single row with only PIRM_REG_DATA_LT populated. All other
    # columns blank to stay schema-clean. Required minima (M1 category /
    # Benzinas fuel / DAE_STATUSAS / VALD_TIPAS / APSKRITIS / RIDA) are
    # set so the foreign-key auto-creation paths don't trip.
    row_overrides: dict[str, str] = {
        "MARKE": "BMW",
        "KOMERCINIS_PAV": "318d",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Dyzelinas",
        "RIDA": "100000",
        "GAMYBOS_METAI": "",  # tier-1 source absent
        "PIRM_REG_DATA": "",  # tier-2 source absent
        "PIRM_REG_DATA_LT": "2018-05-01",  # tier-3 source — age 8
        "DAE_STATUSAS": "T",
        "KILMES_SALIS": "DEU",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "VIL",
    }
    row = [row_overrides.get(col, "") for col in header_line]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(header_line)
        writer.writerow(row)

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_AGE)
    assert response.status_code == 200, response.text
    body = response.json()
    items = body["items"]

    # Locate the buckets by label (order is fixed per REQ-6 but the
    # assertion is shape-agnostic to keep this regression focused on the
    # FALLBACK behaviour, not the bucket-ordering contract that
    # ``test_stats_by_age_returns_7_fixed_buckets_in_order_after_ingest``
    # already pins).
    by_bucket = {item["age_bucket"]: item["count"] for item in items}

    # Tier-3 fallback fired: age=8 → ``6-10`` bucket (NOT ``unknown``).
    assert by_bucket["6-10"] == 1, (
        f"PIRM_REG_DATA_LT-only row must land in 6-10 bucket via tier-3 "
        f"fallback; got distribution: {by_bucket!r}"
    )
    # Critically: NOT in unknown. Without the fallback, this is where
    # the row would have landed under the strict-GAMYBOS_METAI semantic.
    assert by_bucket["unknown"] == 0, (
        f"PIRM_REG_DATA_LT-only row must NOT fall through to 'unknown' — "
        f"the 3-tier fallback hierarchy is broken; distribution: "
        f"{by_bucket!r}"
    )
    # Single-row fixture: total count across all buckets is 1.
    assert sum(item["count"] for item in items) == 1

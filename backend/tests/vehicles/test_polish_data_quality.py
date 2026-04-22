"""Tests for ``polish-data-quality`` (REQ-1..REQ-7).

This module is the single test entry-point for the
``polish-data-quality`` spec. Tasks T01..T10 progressively grow it.

T01 — REQ-1 happy-path scaffold: assert the
``GET /api/v1/vehicles/stats/by-production-year`` endpoint buckets on
the DERIVED expression ``snapshot_date.year - vehicle_age_years``
(per ADR-0028) instead of raw ``GAMYBOS_METAI``. This test ships RED;
T04 lands the production rewrite that flips it GREEN.
"""

from __future__ import annotations

import csv
import hashlib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

# Module-scope imports register the lookup + snapshot tables on
# ``Base.metadata`` BEFORE the ``async_test_engine`` fixture runs
# ``create_all`` (mirrors the sibling test_age_mileage_stats.py harness).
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
from app.modules.vehicles.services import EU_MEMBER_ISO3

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_API = "/api/v1"
_STATS_BY_PRODUCTION_YEAR = f"{_API}/vehicles/stats/by-production-year"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-polish-data-quality-user@example.com"
_TEST_PASSWORD = "Vehicles-PolishDataQuality-T01-Secret"

# Pinned snapshot so the 30-year window + the derived bucket label
# ``str(snapshot_year - vehicle_age_years)`` is deterministic.
_SNAPSHOT_DATE = date(2026, 1, 1)
_SNAPSHOT_YEAR = 2026


# ---------------------------------------------------------------------------
# Shared httpx + login helpers — mirror of test_age_mileage_stats.py.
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


def _hash32(value: str) -> bytes:
    """Return a deterministic 32-byte SHA-256 digest for ``value``."""
    return hashlib.sha256(value.encode("utf-8")).digest()


async def _seed_two_synthetic_rows(session: AsyncSession) -> None:
    """Seed exactly 2 ``VehicleSnapshot`` rows + a succeeded ``ImportLog``.

    The two rows are crafted to expose the difference between the OLD
    bucketing rule (raw ``gamybos_metai``) and the NEW derived rule
    (``snapshot_year - vehicle_age_years`` per ADR-0028):

    * Row A: ``gamybos_metai=1990`` (old rule → ``">30 yrs"``) but
      ``vehicle_age_years=5`` resolved via ``'pirm_reg_data_lt'``
      → new rule → ``str(2026 - 5) = "2021"``.
    * Row B: ``gamybos_metai=2020`` (old rule → ``"2020"``) but
      ``vehicle_age_years=None`` and source=None
      → new rule → ``"Unknown"``.

    Both rows share the same pinned snapshot so the helper buckets
    them under a single resolved snapshot date.
    """

    h_a = _hash32("polish-row-A")
    h_b = _hash32("polish-row-B")

    session.add(
        VehicleSnapshot(
            marke="ROW_A",
            komercinis_pav="DERIVED_BUCKET_2021",
            gamybos_metai=1990,
            vehicle_age_years=5,
            vehicle_age_years_source="pirm_reg_data_lt",
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h_a,
            soft_identity_hash=h_a,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )
    session.add(
        VehicleSnapshot(
            marke="ROW_B",
            komercinis_pav="DERIVED_BUCKET_UNKNOWN",
            gamybos_metai=2020,
            vehicle_age_years=None,
            vehicle_age_years_source=None,
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h_b,
            soft_identity_hash=h_b,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )

    # ``resolve_snapshot_date`` reads ``import_log`` (NOT
    # ``vehicle_snapshots``) to find the latest succeeded snapshot.
    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-data-quality.csv",
            row_count_in=2,
            row_count_loaded=2,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )

    await session.commit()


# Byte-exact 33-label envelope per REQ-1 acceptance: 31 individual
# years in chronological order, then ``">30 yrs"``, then ``"Unknown"``.
_EXPECTED_YEAR_BUCKETS: tuple[str, ...] = tuple(
    [str(year) for year in range(_SNAPSHOT_YEAR - 30, _SNAPSHOT_YEAR + 1)]
    + [">30 yrs", "Unknown"]
)


# ---------------------------------------------------------------------------
# REQ-1 — RED test: bucketing on the derived expression.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_production_year_buckets_on_derived_field(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — production-year buckets are derived from
    ``snapshot_year - vehicle_age_years``, NOT raw ``gamybos_metai``
    (per ADR-0028).

    Seeds 2 synthetic rows on the pinned 2026-01-01 snapshot so the
    expected bucket labels are deterministic:

    * Row A: ``gamybos_metai=1990`` AND ``vehicle_age_years=5``
      (source ``'pirm_reg_data_lt'``). Under the OLD rule (group on
      raw ``gamybos_metai``) this row would land in ``">30 yrs"``.
      Under the NEW rule (ADR-0028) it MUST land in ``"2021"``
      (= 2026 - 5). The ``"1990"`` bucket MUST be empty.

    * Row B: ``gamybos_metai=2020`` AND ``vehicle_age_years=None``.
      Under the OLD rule this row would land in ``"2020"``. Under
      the NEW rule it MUST land in ``"Unknown"`` (the derived
      expression returns NULL when ``vehicle_age_years`` is NULL,
      and the histogram CASE routes NULL → ``"Unknown"``).

    Envelope-shape contract is preserved (33 items in the byte-stable
    ``[Y-30..Y, ">30 yrs", "Unknown"]`` sequence).

    This test ships RED on T01 — the production rewrite ships in T04.
    """

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_two_synthetic_rows(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    # Envelope: snapshot date echoed back + 33 items in fixed order.
    assert body["snapshot_date"] == "2026-01-01"
    items = body["items"]
    assert len(items) == 33, (
        f"items must be exactly 33 entries (31 years + '>30 yrs' + "
        f"'Unknown'); got {len(items)}"
    )
    assert [item["bucket"] for item in items] == list(_EXPECTED_YEAR_BUCKETS), (
        "bucket sequence must be byte-stable across rule changes per REQ-1 acceptance"
    )

    by_bucket = {item["bucket"]: item["count"] for item in items}

    # Row A — derived bucket "2021" (= 2026 - 5).
    assert by_bucket["2021"] == 1, (
        "Row A (vehicle_age_years=5, source='pirm_reg_data_lt') must "
        f"land in bucket '2021' under ADR-0028; got count {by_bucket['2021']}"
    )

    # Row B — NULL vehicle_age_years routes to "Unknown".
    assert by_bucket["Unknown"] == 1, (
        "Row B (vehicle_age_years=None, source=None) must land in "
        f"bucket 'Unknown' under ADR-0028; got count {by_bucket['Unknown']}"
    )

    # Regression guard: the OLD-rule buckets MUST be empty after the
    # rewrite. Row A's raw ``gamybos_metai=1990`` is below the 30-year
    # window (Y-30 = 1996), so under the OLD rule it would have collapsed
    # into ``">30 yrs"`` (NOT a literal ``"1990"`` bucket — that label
    # isn't in the histogram). Row B's raw ``gamybos_metai=2020`` IS in
    # the window, so under the OLD rule it would have landed in
    # ``"2020"``.
    assert by_bucket[">30 yrs"] == 0, (
        "Row A must NOT land in '>30 yrs' (its raw gamybos_metai=1990 "
        f"under the OLD rule) under the derived rule; got count "
        f"{by_bucket['>30 yrs']}"
    )
    assert by_bucket["2020"] == 0, (
        "Row B must NOT land in '2020' (its raw gamybos_metai) under "
        f"the derived rule; got count {by_bucket['2020']}"
    )


# ---------------------------------------------------------------------------
# REQ-1 — T04: envelope shape, derived-bucket distinctness, empty-DB-404.
# ---------------------------------------------------------------------------
#
# These three tests join the original T01 RED test
# (``test_production_year_buckets_on_derived_field``) once T04 ships the
# production rewrite of :func:`stats_by_production_year` to GROUP BY the
# derived expression ``snapshot_date.year - vehicle_age_years``. All four
# tests then go GREEN under the new rule.


@pytest.mark.asyncio
async def test_production_year_envelope_shape_unchanged(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — envelope shape is byte-stable under the rule change.

    The response items list MUST always be exactly 33 entries in the
    chronological ``[Y-30..Y, ">30 yrs", "Unknown"]`` sequence (per
    REQ-1 acceptance), regardless of whether the helper buckets on raw
    ``gamybos_metai`` (pre-ADR-0028) or the derived expression
    ``snapshot_year - vehicle_age_years`` (post-ADR-0028). This test
    seeds the same 2 synthetic rows used by the T01 RED test and
    asserts envelope shape ALONE — the bucket-distribution semantics
    are exercised by the sibling tests.
    """

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _seed_two_synthetic_rows(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    assert len(items) == 33, (
        f"items must be exactly 33 entries (31 years + '>30 yrs' + "
        f"'Unknown'); got {len(items)}"
    )
    assert [item["bucket"] for item in items] == list(_EXPECTED_YEAR_BUCKETS), (
        "bucket sequence must be byte-stable across rule changes per REQ-1 acceptance"
    )

    # Every item MUST carry an integer ``count`` — the post-fill in
    # :func:`_stats_by_year_histogram` populates zero-count buckets so
    # the chart renders 33 stable slots.
    for item in items:
        assert isinstance(item["count"], int), (
            f"item['count'] must be int; got {type(item['count']).__name__} for "
            f"bucket {item['bucket']!r}"
        )


@pytest.mark.asyncio
async def test_production_year_distinctness(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — load-bearing assertion that the helper buckets on the
    derived expression, NOT raw ``gamybos_metai``.

    Seeds a single row with ``gamybos_metai=2010`` (would land in
    ``"2010"`` under the OLD rule — well inside the 30-year window
    so the regression guard reads from a real bucket label) AND
    ``vehicle_age_years=8`` (lands in ``"2018"`` under the NEW rule,
    since ``2026 - 8 = 2018``). The assertion that ``"2018"`` carries
    count=1 — regardless of the raw ``gamybos_metai`` value — is the
    distinctness pin proving ADR-0028 is in force.
    """

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    h = _hash32("polish-distinctness-row")
    async_db_session.add(
        VehicleSnapshot(
            marke="DISTINCTNESS",
            komercinis_pav="DERIVED_BUCKET_2018",
            # Raw column carries 2010 — would bucket into "2010" under
            # the OLD rule (in-window). The NEW rule ignores this and
            # reads ``vehicle_age_years`` instead.
            gamybos_metai=2010,
            vehicle_age_years=8,
            vehicle_age_years_source="gamybos_metai",
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h,
            soft_identity_hash=h,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )
    async_db_session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-distinctness.csv",
            row_count_in=1,
            row_count_loaded=1,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )
    await async_db_session.commit()

    await _login(http_client)

    response = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    by_bucket = {item["bucket"]: item["count"] for item in body["items"]}

    # NEW-rule expectation — bucket derived from
    # ``snapshot_year - vehicle_age_years = 2026 - 8 = 2018``.
    assert by_bucket["2018"] == 1, (
        "row with vehicle_age_years=8 (snapshot_year=2026) must land in "
        f"derived bucket '2018' under ADR-0028; got count {by_bucket['2018']}"
    )

    # Regression guard — the OLD-rule bucket "2010" (raw gamybos_metai)
    # MUST be empty.
    assert by_bucket["2010"] == 0, (
        "row must NOT land in '2010' (its raw gamybos_metai) under the "
        f"derived rule; got count {by_bucket['2010']}"
    )

    # And ``"Unknown"`` must be empty too — vehicle_age_years is not NULL.
    assert by_bucket["Unknown"] == 0, (
        "row with non-NULL vehicle_age_years must NOT land in 'Unknown'; "
        f"got count {by_bucket['Unknown']}"
    )


@pytest.mark.asyncio
async def test_production_year_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 — empty-DB-404 contract is preserved across the rule change.

    Byte-exact ``{"detail": "no snapshots ingested yet"}`` body when no
    successful imports exist (same shape as the sibling
    :func:`test_stats_by_production_year_empty_db_returns_404` in
    ``test_age_mileage_stats.py``). The 404-vs-200 boundary lives at
    the route layer (``services.resolve_snapshot_date`` returning
    ``None`` triggers the ``HTTPException``); the bucket helper
    rewrite in T04 must not perturb this contract.
    """

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_BY_PRODUCTION_YEAR)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-6 — fixture-shape contract: ``sample-origins.csv`` covers all 4
# ADR-0025 buckets + the LTU-passthrough edge (Decision 4).
# ---------------------------------------------------------------------------

# Resolve the fixture path relative to this test module so the test runs
# regardless of the CWD pytest is invoked from.
_ORIGINS_FIXTURE_PATH: Path = (
    Path(__file__).resolve().parent / "fixtures" / "sample-origins.csv"
)


def _classify_origin_bloc_py(row: dict[str, str]) -> str:
    """Pure-Python mirror of the ADR-0025 4-bucket SQL CASE.

    Keeps the predicate evaluation in lock-step with the
    ``_classify_origin_bloc`` SQL helper that ships in T06; this test
    intentionally encodes the rule independently so the fixture refresh
    in T02 can be verified WITHOUT depending on T06's production code.
    """

    pirm_reg_data_lt = row.get("PIRM_REG_DATA_LT", "") or ""
    pirm_reg_data = row.get("PIRM_REG_DATA", "") or ""
    kilmes_salis = row.get("KILMES_SALIS", "") or ""

    # Domestic (top-down): LT-side reg present, no contradicting
    # foreign reg, no foreign-origin signal.
    domestic_predicate = (
        bool(pirm_reg_data_lt)
        and (not pirm_reg_data or pirm_reg_data == pirm_reg_data_lt)
        and (kilmes_salis == "")
    )
    if domestic_predicate:
        return "Domestic"

    if kilmes_salis in EU_MEMBER_ISO3:
        return "EU"

    # Non-EU covers the bare ``'LTU'`` passthrough per Decision 4.
    if kilmes_salis != "":
        return "Non-EU"

    return "Unknown"


def test_origins_fixture_covers_all_blocs() -> None:
    """REQ-6 — ``sample-origins.csv`` must exercise every ADR-0025 branch.

    Asserts (via stdlib CSV parse, no DB):
    * ≥1 row classifies into each of ``Domestic``, ``EU``, ``Non-EU``,
      ``Unknown`` under the ADR-0025 4-bucket rule.
    * ≥1 row carries ``KILMES_SALIS='LTU'`` so the Decision-4
      LTU-passthrough edge is covered. The LTU row(s) MUST classify
      into ``Non-EU`` (not Domestic, not EU) — that's the whole point
      of pinning the edge: a bare ``LTU`` without a Lithuanian-side
      registration date cannot assert Domestic.
    * Row count stays scannable (≤30) per tasks.md guidance.
    * 69-column publisher header is preserved verbatim.
    """

    assert _ORIGINS_FIXTURE_PATH.exists(), f"fixture missing at {_ORIGINS_FIXTURE_PATH}"

    # ``utf-8-sig`` strips a stray BOM if a future regen ever adds one;
    # the ingestion pipeline tolerates both.
    with _ORIGINS_FIXTURE_PATH.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = reader.fieldnames or []
        rows = list(reader)

    # Header contract — preserve the publisher's 69-column shape.
    assert len(fieldnames) == 69, (
        f"sample-origins.csv must keep the publisher's 69-column header; "
        f"got {len(fieldnames)} columns"
    )
    for required in ("PIRM_REG_DATA_LT", "PIRM_REG_DATA", "KILMES_SALIS"):
        assert required in fieldnames, (
            f"sample-origins.csv header is missing required column {required!r}"
        )

    # Bucket coverage — ≥1 row per ADR-0025 bucket.
    by_bucket: dict[str, int] = {
        "Domestic": 0,
        "EU": 0,
        "Non-EU": 0,
        "Unknown": 0,
    }
    for row in rows:
        bucket = _classify_origin_bloc_py(row)
        by_bucket[bucket] += 1

    assert by_bucket["Domestic"] >= 1, (
        "sample-origins.csv must contain ≥1 row that classifies into "
        "Domestic under ADR-0025 (PIRM_REG_DATA_LT set, no contradicting "
        f"PIRM_REG_DATA, KILMES_SALIS empty); got {by_bucket}"
    )
    assert by_bucket["EU"] >= 1, (
        f"sample-origins.csv must contain ≥1 EU row; got {by_bucket}"
    )
    assert by_bucket["Non-EU"] >= 1, (
        f"sample-origins.csv must contain ≥1 Non-EU row; got {by_bucket}"
    )
    assert by_bucket["Unknown"] >= 1, (
        f"sample-origins.csv must contain ≥1 Unknown row; got {by_bucket}"
    )

    # Decision-4 edge: ≥1 LTU passthrough row exists, AND every LTU row
    # classifies as Non-EU (NOT Domestic, NOT EU). The presence pin
    # alone wouldn't catch a regression where someone inadvertently
    # paired LTU with a PIRM_REG_DATA_LT that flipped Domestic — so we
    # assert the resulting bucket explicitly.
    ltu_rows = [r for r in rows if (r.get("KILMES_SALIS") or "") == "LTU"]
    assert ltu_rows, (
        "sample-origins.csv must contain ≥1 row with KILMES_SALIS='LTU' "
        "to exercise the Decision-4 LTU-passthrough edge"
    )
    for ltu_row in ltu_rows:
        bucket = _classify_origin_bloc_py(ltu_row)
        assert bucket == "Non-EU", (
            f"every LTU row must classify into Non-EU per Decision 4; "
            f"row marke={ltu_row.get('MARKE')!r} got {bucket!r}"
        )

    # The LTU-passthrough edge proper: ≥1 LTU row with NO LT-side
    # registration date. This is the row shape that makes Decision 4
    # load-bearing — without ``PIRM_REG_DATA_LT`` we cannot assert
    # Domestic, so the helper falls through to Non-EU on
    # ``KILMES_SALIS != ''``.
    ltu_passthrough_rows = [r for r in ltu_rows if not (r.get("PIRM_REG_DATA_LT") or "")]
    assert ltu_passthrough_rows, (
        "sample-origins.csv must contain ≥1 row with KILMES_SALIS='LTU' "
        "AND empty PIRM_REG_DATA_LT — the actual LTU-passthrough shape "
        "Decision 4 is meant to exercise"
    )

    # Scannability guard — keep the fixture below the planner's ≤30
    # row ceiling so reviewers can audit it by eye.
    assert len(rows) <= 30, (
        f"sample-origins.csv has {len(rows)} data rows; tasks.md caps "
        f"the fixture at ≤30 to keep it scannable"
    )


# ---------------------------------------------------------------------------
# REQ-6 — fixture-shape contract: ``sample-age-mileage.csv`` covers all 3
# source tiers of the vehicle-age-fallback derivation (T03).
# ---------------------------------------------------------------------------

# Resolve relative to this module so the test runs from any CWD.
_AGE_MILEAGE_FIXTURE_PATH: Path = (
    Path(__file__).resolve().parent / "fixtures" / "sample-age-mileage.csv"
)


def _vehicle_age_years_source_py(row: dict[str, str]) -> str | None:
    """Pure-Python mirror of the 3-tier ``vehicle_age_years`` fallback.

    Mirrors :func:`app.modules.vehicles.services.compute_derived_columns`'s
    tier ladder so the fixture-shape assertion stays in lock-step with the
    ingestion code path WITHOUT importing it (keeps the test stdlib-only,
    no DB):

    * Tier 1: non-NULL ``GAMYBOS_METAI`` → ``"gamybos_metai"``.
    * Tier 2: NULL ``GAMYBOS_METAI`` + non-NULL ``PIRM_REG_DATA``
      → ``"pirm_reg_data"``.
    * Tier 3: NULL ``GAMYBOS_METAI`` + NULL ``PIRM_REG_DATA`` + non-NULL
      ``PIRM_REG_DATA_LT`` → ``"pirm_reg_data_lt"``.
    * Else: ``None`` (Unknown tier — surfaces as ``vehicle_age_years
      IS NULL`` in the snapshot row).
    """

    gamybos_metai = (row.get("GAMYBOS_METAI") or "").strip()
    pirm_reg_data = (row.get("PIRM_REG_DATA") or "").strip()
    pirm_reg_data_lt = (row.get("PIRM_REG_DATA_LT") or "").strip()

    if gamybos_metai:
        return "gamybos_metai"
    if pirm_reg_data:
        return "pirm_reg_data"
    if pirm_reg_data_lt:
        return "pirm_reg_data_lt"
    return None


def test_age_mileage_fixture_covers_source_tiers() -> None:
    """REQ-6 — ``sample-age-mileage.csv`` must exercise every source tier.

    Asserts (via stdlib CSV parse, no DB) that the 3-tier
    ``vehicle_age_years`` fallback ladder defined in
    :func:`app.modules.vehicles.services.compute_derived_columns` covers
    all 3 branches when applied row-by-row to the fixture:

    * ≥1 row resolving to ``vehicle_age_years_source = 'gamybos_metai'``
      (non-NULL ``GAMYBOS_METAI``).
    * ≥1 row resolving to ``'pirm_reg_data'`` (NULL ``GAMYBOS_METAI`` +
      non-NULL ``PIRM_REG_DATA``).
    * ≥1 row resolving to ``'pirm_reg_data_lt'`` (NULL ``GAMYBOS_METAI``
      + NULL ``PIRM_REG_DATA`` + non-NULL ``PIRM_REG_DATA_LT``).

    This is the row shape T08's row-projection test and T04's
    derived-bucket test depend on; if a future fixture refresh accidentally
    drops a tier, the regression surfaces here BEFORE the integration
    suite spends a DB-round-trip to discover it.

    Plus the existing-fixture invariants the sibling
    ``test_age_mileage_stats.py`` module pins (T03 of the
    ``dashboard-age-mileage`` spec):

    * 69-column publisher header preserved verbatim.
    * Row count stays within the planner's ≤30 ceiling.
    """

    assert _AGE_MILEAGE_FIXTURE_PATH.exists(), (
        f"fixture missing at {_AGE_MILEAGE_FIXTURE_PATH}"
    )

    with _AGE_MILEAGE_FIXTURE_PATH.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = reader.fieldnames or []
        rows = list(reader)

    # Header contract — preserve the publisher's 69-column shape.
    assert len(fieldnames) == 69, (
        f"sample-age-mileage.csv must keep the publisher's 69-column header; "
        f"got {len(fieldnames)} columns"
    )
    for required in ("GAMYBOS_METAI", "PIRM_REG_DATA", "PIRM_REG_DATA_LT"):
        assert required in fieldnames, (
            f"sample-age-mileage.csv header is missing required column {required!r}"
        )

    # Source-tier coverage — ≥1 row per of the 3 fallback branches.
    sources = [_vehicle_age_years_source_py(row) for row in rows]
    by_source: dict[str | None, int] = {
        "gamybos_metai": 0,
        "pirm_reg_data": 0,
        "pirm_reg_data_lt": 0,
        None: 0,
    }
    for src in sources:
        by_source[src] = by_source.get(src, 0) + 1

    assert by_source["gamybos_metai"] >= 1, (
        "sample-age-mileage.csv must contain ≥1 row resolving to "
        f"'gamybos_metai' (non-NULL GAMYBOS_METAI); got {by_source}"
    )
    assert by_source["pirm_reg_data"] >= 1, (
        "sample-age-mileage.csv must contain ≥1 row resolving to "
        "'pirm_reg_data' (NULL GAMYBOS_METAI + non-NULL PIRM_REG_DATA); "
        f"got {by_source}"
    )
    assert by_source["pirm_reg_data_lt"] >= 1, (
        "sample-age-mileage.csv must contain ≥1 row resolving to "
        "'pirm_reg_data_lt' (NULL GAMYBOS_METAI + NULL PIRM_REG_DATA + "
        f"non-NULL PIRM_REG_DATA_LT); got {by_source}"
    )

    # Scannability guard — keep the fixture below the ≤30 row ceiling
    # the sibling test_age_mileage_stats.py module's T03 also pins.
    assert len(rows) <= 30, (
        f"sample-age-mileage.csv has {len(rows)} data rows; the fixture "
        f"is capped at ≤30 to keep it scannable"
    )


# ---------------------------------------------------------------------------
# REQ-4 — T06: ``_classify_origin_bloc()`` helper rewrite (ADR-0025).
# ---------------------------------------------------------------------------
#
# The 4 tests below pin the new ADR-0025 4-bucket rule against the refreshed
# 23-row ``sample-origins.csv`` fixture (T02). They join the sibling
# ``test_stats_origin_bloc_breakdown_*`` tests in ``test_stats_origins.py``
# (which keep the OLD-rule expected-counts table until T06's helper rewrite
# flips them — see the ``TODO(T06)`` marker on ``_FIXTURE_BLOC_COUNTS``).
#
# Expected post-T06 distribution against the 23-row fixture:
#     Domestic = 2  (RENAULT CLIO, TOYOTA COROLLA — PIRM_REG_DATA_LT
#                    populated, KILMES_SALIS empty, PIRM_REG_DATA either
#                    empty or matching LT)
#     EU       = 10 (DEU=2, FRA=1, ITA=1, ESP=1, NLD=1, POL=1, CZE=1,
#                    ROU=1, SWE=1)
#     Non-EU   = 10 (USA=1, JPN=1, KOR=1, GBR=1, CHE=1, NOR=1, CAN=1,
#                    AUS=1, plus the 2 LTU rows AUDI A4 + NISSAN QASHQAI
#                    that route here under Decision 4)
#     Unknown  = 1  (only OPEL ASTRA — its PIRM_REG_DATA mismatches
#                    PIRM_REG_DATA_LT so the Domestic predicate fails,
#                    and KILMES_SALIS is empty so the EU/Non-EU predicates
#                    also fail)
#     Total    = 23 (matches fixture row count).

_STATS_ORIGIN_BLOC_BREAKDOWN = f"{_API}/vehicles/stats/origin-bloc-breakdown"


async def _ingest_origins_fixture(session: AsyncSession) -> None:
    """Ingest the 23-row sample-origins.csv fixture at the pinned snapshot."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_ORIGINS_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )


@pytest.mark.asyncio
async def test_origin_bloc_breakdown_domestic_nonzero(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 — Domestic count > 0 against the refreshed fixture (regression
    guard against the pre-ADR-0025 zero-Domestic state).

    Under the OLD rule (``KILMES_SALIS == 'LTU'`` → Domestic) the original
    20-row fixture had 0 LTU rows so Domestic was permanently 0; the
    pre-ADR-0025 helper produced an unusable bloc breakdown for the donut.
    Under the new rule the refreshed 23-row fixture has 2 rows
    (RENAULT CLIO, TOYOTA COROLLA) that classify into Domestic via the
    registration-date predicate.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_origins_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BLOC_BREAKDOWN)
    assert response.status_code == 200, response.text
    body = response.json()

    by_bloc = {item["bloc"]: item["count"] for item in body["items"]}
    assert by_bloc["Domestic"] > 0, (
        "Domestic count must be > 0 under ADR-0025; got "
        f"{by_bloc['Domestic']} (regression: pre-ADR-0025 helper produced "
        "permanently 0 Domestic for the original fixture)"
    )
    # Stronger pin against the hand-computed reference in this module's
    # header comment so accidental fixture drift is caught here too.
    assert by_bloc["Domestic"] == 2, (
        f"Domestic count must equal 2 (RENAULT CLIO + TOYOTA COROLLA); "
        f"got {by_bloc['Domestic']}"
    )


@pytest.mark.asyncio
async def test_origin_bloc_breakdown_ltu_routes_to_non_eu(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 — Decision 4: bare ``KILMES_SALIS='LTU'`` (no
    ``PIRM_REG_DATA_LT``) routes to ``Non-EU``, NOT ``Domestic``.

    Seeds a single synthetic row that exercises the LTU-passthrough edge
    in isolation (no fixture ingest, no other rows competing for the
    bucket counts) so the assertion is unambiguous: the row MUST land
    in Non-EU = 1 and Domestic = 0.

    Under the OLD pre-ADR-0025 rule (``KILMES_SALIS == 'LTU'`` →
    Domestic) this row would have landed in Domestic; ADR-0025
    Decision 4 explicitly inverts that behavior because a bare
    ``'LTU'`` value without a Lithuanian-side registration date cannot
    be asserted as truly domestic — the publisher's data shape suggests
    the row is a Lithuanian-registered import whose origin column is
    a passthrough echo of the registration country.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    h = _hash32("polish-bloc-ltu-passthrough")
    async_db_session.add(
        VehicleSnapshot(
            marke="LTU_PASSTHROUGH",
            komercinis_pav="DECISION_4",
            kilmes_salis="LTU",
            # No LT-side registration date — this is the load-bearing
            # shape: bare LTU, nothing to pin Domestic on.
            pirm_reg_data_lt=None,
            pirm_reg_data=date(2018, 4, 15),
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h,
            soft_identity_hash=h,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )
    async_db_session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-bloc-ltu-passthrough.csv",
            row_count_in=1,
            row_count_loaded=1,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )
    await async_db_session.commit()

    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BLOC_BREAKDOWN)
    assert response.status_code == 200, response.text
    body = response.json()

    by_bloc = {item["bloc"]: item["count"] for item in body["items"]}

    # Load-bearing assertion: LTU passthrough → Non-EU per Decision 4.
    assert by_bloc["Non-EU"] == 1, (
        "bare LTU row (no PIRM_REG_DATA_LT) must route to Non-EU per "
        f"ADR-0025 Decision 4; got Non-EU count {by_bloc['Non-EU']}"
    )
    # Regression guard against the OLD ``KILMES_SALIS == 'LTU'`` →
    # Domestic shortcut.
    assert by_bloc["Domestic"] == 0, (
        "bare LTU row must NOT route to Domestic under ADR-0025; got "
        f"Domestic count {by_bloc['Domestic']}"
    )
    # Sanity: the other 2 buckets are empty too — only one row seeded.
    assert by_bloc["EU"] == 0, f"EU bucket must be empty; got count {by_bloc['EU']}"
    assert by_bloc["Unknown"] == 0, (
        f"Unknown bucket must be empty; got count {by_bloc['Unknown']}"
    )


@pytest.mark.asyncio
async def test_origin_bloc_breakdown_envelope_unchanged(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 — envelope is byte-stable: 4 items in fixed order
    ``Domestic / EU / Non-EU / Unknown``.

    The helper rewrite must not perturb the response shape — the donut
    chart depends on the 4-slice layout being deterministic regardless
    of bucket counts (zero-count buckets STAY in the response per the
    ``_BLOC_ORDER`` post-pad logic in
    :func:`stats_origin_bloc_breakdown`).

    Seeds the populated 23-row fixture so all 4 buckets carry positive
    counts under the ADR-0025 rule + double-checks the per-bucket
    totals against the hand-computed reference table in this module's
    header comment.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _ingest_origins_fixture(async_db_session)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BLOC_BREAKDOWN)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    assert len(items) == 4, f"items must be exactly 4 entries; got {len(items)}"

    blocs = [item["bloc"] for item in items]
    assert blocs == ["Domestic", "EU", "Non-EU", "Unknown"], (
        f"buckets must be in fixed order Domestic/EU/Non-EU/Unknown; got {blocs}"
    )

    # Every count must be a non-negative int (the post-pad fills missing
    # buckets with 0; the SQL aggregate returns positive ints for the
    # populated buckets).
    for item in items:
        assert isinstance(item["count"], int), (
            f"item['count'] must be int; got {type(item['count']).__name__} "
            f"for bucket {item['bloc']!r}"
        )
        assert item["count"] >= 0, (
            f"item['count'] must be >= 0; got {item['count']} for bucket {item['bloc']!r}"
        )

    # Hand-computed expected counts under the ADR-0025 rule (see the
    # module-level header comment for the per-row derivation).
    by_bloc = {item["bloc"]: item["count"] for item in items}
    assert by_bloc == {
        "Domestic": 2,
        "EU": 10,
        "Non-EU": 10,
        "Unknown": 1,
    }, f"per-bucket counts mismatch under ADR-0025; got {by_bloc}"

    total = sum(item["count"] for item in items)
    assert total == 23, f"sum of bloc counts must equal 23; got {total}"


@pytest.mark.asyncio
async def test_origin_bloc_breakdown_empty_db_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 — empty-DB → 404 with byte-exact body, contract preserved.

    The helper rewrite must not perturb the route-layer 404-vs-200
    boundary. ``services.resolve_snapshot_date`` returning ``None``
    triggers an ``HTTPException(404)`` BEFORE the bucket helper is
    called, so the contract is shape-stable across the rule change.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_STATS_ORIGIN_BLOC_BREAKDOWN)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


# ---------------------------------------------------------------------------
# REQ-2 — T08: ``POST /vehicles/query`` row projection adds
# ``production_year_derived`` (computed from ``snapshot_year -
# vehicle_age_years``) + ``vehicle_age_years_source`` (raw passthrough),
# while raw ``gamybos_metai`` STAYS in the row dict untouched (Decision 3 —
# AI/ML downstream may want the publisher's raw column).
# ---------------------------------------------------------------------------

_VEHICLES_QUERY = f"{_API}/vehicles/query"


@pytest.mark.asyncio
async def test_row_projection_source_gamybos_metai(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — row whose 3-tier fallback resolves to ``'gamybos_metai'``
    surfaces ``production_year_derived = snapshot_year - vehicle_age_years``
    AND ``vehicle_age_years_source = 'gamybos_metai'`` AND the raw
    ``gamybos_metai`` column passes through unchanged (Decision 3).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    h = _hash32("polish-row-projection-tier1")
    async_db_session.add(
        VehicleSnapshot(
            marke="TIER1",
            komercinis_pav="ROW_PROJECTION_GAMYBOS_METAI",
            gamybos_metai=2018,
            vehicle_age_years=8,
            vehicle_age_years_source="gamybos_metai",
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h,
            soft_identity_hash=h,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )
    async_db_session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-row-projection-tier1.csv",
            row_count_in=1,
            row_count_loaded=1,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )
    await async_db_session.commit()

    await _login(http_client)

    response = await http_client.post(
        _VEHICLES_QUERY,
        json={"filters": {}, "aggregations": [], "page": 1, "page_size": 50},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 1, f"expected 1 row; got {len(items)}"
    row = items[0]

    # ADR-0028 derived fields surfaced on the row.
    assert row["production_year_derived"] == _SNAPSHOT_YEAR - 8 == 2018, (
        "production_year_derived must equal snapshot_year - vehicle_age_years "
        f"(= {_SNAPSHOT_YEAR} - 8 = 2018); got {row['production_year_derived']!r}"
    )
    assert row["vehicle_age_years_source"] == "gamybos_metai", (
        "vehicle_age_years_source must be 'gamybos_metai' for the tier-1 row; "
        f"got {row['vehicle_age_years_source']!r}"
    )

    # Decision 3 — raw ``gamybos_metai`` passes through untouched.
    assert row["gamybos_metai"] == 2018, (
        "raw gamybos_metai must pass through unchanged per Decision 3 "
        f"(AI/ML downstream may want the publisher's raw column); "
        f"got {row['gamybos_metai']!r}"
    )


@pytest.mark.asyncio
async def test_row_projection_source_pirm_reg_data_lt(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — row whose 3-tier fallback resolves to the tier-3 source
    ``'pirm_reg_data_lt'`` surfaces the ADR-0028 derived fields without
    perturbing the raw ``gamybos_metai`` value.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    h = _hash32("polish-row-projection-tier3")
    async_db_session.add(
        VehicleSnapshot(
            marke="TIER3",
            komercinis_pav="ROW_PROJECTION_PIRM_REG_DATA_LT",
            # Raw column carries an out-of-window value (1990) that the
            # OLD rule would have bucketed differently — keeps the
            # passthrough assertion load-bearing.
            gamybos_metai=1990,
            vehicle_age_years=5,
            vehicle_age_years_source="pirm_reg_data_lt",
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h,
            soft_identity_hash=h,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )
    async_db_session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-row-projection-tier3.csv",
            row_count_in=1,
            row_count_loaded=1,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )
    await async_db_session.commit()

    await _login(http_client)

    response = await http_client.post(
        _VEHICLES_QUERY,
        json={"filters": {}, "aggregations": [], "page": 1, "page_size": 50},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 1, f"expected 1 row; got {len(items)}"
    row = items[0]

    assert row["production_year_derived"] == _SNAPSHOT_YEAR - 5 == 2021, (
        "production_year_derived must equal snapshot_year - vehicle_age_years "
        f"(= {_SNAPSHOT_YEAR} - 5 = 2021); got {row['production_year_derived']!r}"
    )
    assert row["vehicle_age_years_source"] == "pirm_reg_data_lt", (
        "vehicle_age_years_source must be 'pirm_reg_data_lt' for the tier-3 row; "
        f"got {row['vehicle_age_years_source']!r}"
    )

    # Decision 3 — raw ``gamybos_metai`` passes through unchanged even
    # when the derived bucket diverges from it.
    assert row["gamybos_metai"] == 1990, (
        "raw gamybos_metai must pass through unchanged per Decision 3; "
        f"got {row['gamybos_metai']!r}"
    )


@pytest.mark.asyncio
async def test_row_projection_null_tier(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 — row with NULL ``vehicle_age_years`` (Unknown tier) carries
    ``production_year_derived = None`` AND ``vehicle_age_years_source =
    None`` AND the raw ``gamybos_metai`` value passes through.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    h = _hash32("polish-row-projection-null")
    async_db_session.add(
        VehicleSnapshot(
            marke="NULL_TIER",
            komercinis_pav="ROW_PROJECTION_NULL",
            gamybos_metai=2020,
            vehicle_age_years=None,
            vehicle_age_years_source=None,
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h,
            soft_identity_hash=h,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )
    async_db_session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="/test/polish-row-projection-null.csv",
            row_count_in=1,
            row_count_loaded=1,
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )
    await async_db_session.commit()

    await _login(http_client)

    response = await http_client.post(
        _VEHICLES_QUERY,
        json={"filters": {}, "aggregations": [], "page": 1, "page_size": 50},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    items = body["items"]
    assert len(items) == 1, f"expected 1 row; got {len(items)}"
    row = items[0]

    # NOTE: the route uses ``response_model_exclude_none=True`` so
    # NULL-valued fields drop from the JSON payload entirely. The
    # ``.get(...)`` guards make the assertions tolerant of either
    # behavior (key absent OR explicitly null) — both serializations
    # carry the same wire-level meaning to the frontend.
    assert row.get("production_year_derived") is None, (
        "production_year_derived must be None/absent when vehicle_age_years "
        f"is NULL; got {row.get('production_year_derived')!r}"
    )
    assert row.get("vehicle_age_years_source") is None, (
        "vehicle_age_years_source must be None/absent for the Unknown tier; "
        f"got {row.get('vehicle_age_years_source')!r}"
    )

    # Decision 3 — raw ``gamybos_metai`` passes through unchanged on the
    # NULL-tier row too.
    assert row["gamybos_metai"] == 2020, (
        "raw gamybos_metai must pass through unchanged per Decision 3 "
        f"even on the NULL-tier row; got {row['gamybos_metai']!r}"
    )


# ---------------------------------------------------------------------------
# T10 — End-to-end integration test exercising REQ-1, REQ-2, REQ-4 against
# both refreshed fixtures on two distinct snapshot dates in a single run.
# ---------------------------------------------------------------------------
#
# REQ-5 / REQ-6 / REQ-7 coverage notes:
#
# * REQ-5 (other origin endpoints stay raw-``KILMES_SALIS``) is covered by
#   T05's regression sweep against the refreshed fixture in
#   ``test_stats_origins.py``; this end-to-end test does NOT re-hit those
#   5 endpoints.
# * REQ-6 (fixture-shape contract) is covered by T02 + T03's
#   ``test_origins_fixture_covers_all_blocs`` and
#   ``test_age_mileage_fixture_covers_source_tiers`` above; this
#   end-to-end test inherits the fixture invariants by reusing the same
#   files.
# * REQ-7 (regression) is covered by ``make check-backend`` at the
#   end-of-spec gate (the lean-mode protocol runs the full backend gate
#   on T10).


# Distinct snapshot date for the origins fixture so the integration test
# can scope each request to one fixture by passing ``?snapshot_date=`` /
# the request-body ``snapshot_date`` field. Picked one month earlier so
# the date arithmetic is unambiguous; ``resolve_snapshot_date``'s
# default-to-latest path is irrelevant here because the test pins both
# dates explicitly.
_ORIGINS_SNAPSHOT_DATE = date(2025, 12, 1)


async def _ingest_age_mileage_fixture(
    session: AsyncSession,
    *,
    snapshot_date: date,
) -> None:
    """Ingest the 29-row sample-age-mileage.csv fixture at the pinned snapshot."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_AGE_MILEAGE_FIXTURE_PATH,
        snapshot_date=snapshot_date,
    )


async def _ingest_origins_fixture_at(
    session: AsyncSession,
    *,
    snapshot_date: date,
) -> None:
    """Ingest the 23-row sample-origins.csv fixture at a custom snapshot."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_ORIGINS_FIXTURE_PATH,
        snapshot_date=snapshot_date,
    )


def _compute_reference_buckets(
    rows: list[dict[str, str]],
    *,
    snapshot_year: int,
) -> dict[str, int]:
    """Pure-Python reference for REQ-1's derived-bucket distribution.

    Mirrors the SQL rule shipped in T04: bucket on ``snapshot_year -
    vehicle_age_years`` where ``vehicle_age_years`` itself is resolved
    via the 3-tier fallback ladder (T03's
    :func:`_vehicle_age_years_source_py`). NULL rows route to ``"Unknown"``;
    rows older than ``snapshot_year - 30`` collapse into ``">30 yrs"``.

    Returns the populated buckets only (zero-count buckets are omitted —
    the caller post-pads against the canonical 33-label envelope).
    """

    def _row_age(row: dict[str, str]) -> int | None:
        gamybos_metai = (row.get("GAMYBOS_METAI") or "").strip()
        pirm_reg_data = (row.get("PIRM_REG_DATA") or "").strip()
        pirm_reg_data_lt = (row.get("PIRM_REG_DATA_LT") or "").strip()
        if gamybos_metai:
            return snapshot_year - int(gamybos_metai)
        if pirm_reg_data:
            return snapshot_year - int(pirm_reg_data[:4])
        if pirm_reg_data_lt:
            return snapshot_year - int(pirm_reg_data_lt[:4])
        return None

    counts: dict[str, int] = {}
    for row in rows:
        age = _row_age(row)
        if age is None:
            label = "Unknown"
        else:
            production_year = snapshot_year - age
            if production_year < snapshot_year - 30:
                label = ">30 yrs"
            else:
                label = str(production_year)
        counts[label] = counts.get(label, 0) + 1
    return counts


@pytest.mark.asyncio
async def test_polish_data_quality_end_to_end(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """T10 — end-to-end: REQ-1 + REQ-2 + REQ-4 in one run against both fixtures.

    Seeds BOTH refreshed fixtures on two distinct snapshot dates so each
    REQ assertion is scoped cleanly to the fixture that exercises it:

    * ``sample-age-mileage.csv`` at ``2026-01-01`` — drives REQ-1
      (production-year histogram against the age-mileage row shape) and
      REQ-2 (row-projection ``production_year_derived`` +
      ``vehicle_age_years_source``).
    * ``sample-origins.csv`` at ``2025-12-01`` — drives REQ-4
      (origin-bloc breakdown).

    The test ALSO seeds one synthetic NULL-tier row at the age-mileage
    snapshot so REQ-2's "at least one row has source == null" assertion
    is testable against the fixture (which has no NULL-tier rows by
    design — every row hits at least one of the 3 fallback tiers per
    T03's fixture-shape contract).

    REQ-5 / REQ-6 / REQ-7 coverage is delegated to other tests + the
    end-of-spec gate (see module-level comment block above).
    """

    # ------------------------------------------------------------------
    # Setup — seed user, ingest both fixtures, append the synthetic NULL
    # row for REQ-2 tier coverage.
    # ------------------------------------------------------------------
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    await _ingest_age_mileage_fixture(
        async_db_session,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await _ingest_origins_fixture_at(
        async_db_session,
        snapshot_date=_ORIGINS_SNAPSHOT_DATE,
    )

    # Synthetic NULL-tier row at the age-mileage snapshot — gives REQ-2
    # a row whose ``vehicle_age_years_source`` IS NULL (the fixture
    # itself only covers tiers 1-3 per T03's source-tier contract).
    h_null = _hash32("polish-end-to-end-null-tier")
    async_db_session.add(
        VehicleSnapshot(
            marke="E2E_NULL",
            komercinis_pav="END_TO_END_NULL_TIER",
            gamybos_metai=2019,
            vehicle_age_years=None,
            vehicle_age_years_source=None,
            snapshot_date=_SNAPSHOT_DATE,
            row_hash=h_null,
            soft_identity_hash=h_null,
            soft_identity_collision_count=1,
            is_anonymized=False,
        )
    )
    await async_db_session.commit()

    await _login(http_client)

    # ------------------------------------------------------------------
    # REQ-1 — GET /stats/by-production-year against age-mileage snapshot.
    # ------------------------------------------------------------------
    response = await http_client.get(
        _STATS_BY_PRODUCTION_YEAR,
        params={"snapshot_date": _SNAPSHOT_DATE.isoformat()},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["snapshot_date"] == _SNAPSHOT_DATE.isoformat()
    items = body["items"]
    assert len(items) == 33, (
        f"REQ-1: items must be exactly 33 entries (31 years + '>30 yrs' + "
        f"'Unknown'); got {len(items)}"
    )
    assert [item["bucket"] for item in items] == list(_EXPECTED_YEAR_BUCKETS), (
        "REQ-1: bucket sequence must be byte-stable"
    )

    # Build the Python-computed reference from the raw CSV. The 29 fixture
    # rows + 1 synthetic NULL row = 30 rows. The synthetic row contributes
    # +1 to ``Unknown``.
    with _AGE_MILEAGE_FIXTURE_PATH.open(encoding="utf-8-sig", newline="") as fh:
        fixture_rows = list(csv.DictReader(fh))
    reference = _compute_reference_buckets(fixture_rows, snapshot_year=_SNAPSHOT_YEAR)
    reference["Unknown"] = reference.get("Unknown", 0) + 1  # +synthetic

    by_bucket = {item["bucket"]: item["count"] for item in items}

    # Every populated reference bucket must match the API's count exactly.
    for label, expected in reference.items():
        assert by_bucket[label] == expected, (
            f"REQ-1: bucket {label!r} expected count {expected} from "
            f"Python reference; got {by_bucket[label]} from API"
        )

    # All other buckets must be zero (the post-pad invariant).
    for label, count in by_bucket.items():
        if label not in reference:
            assert count == 0, (
                f"REQ-1: bucket {label!r} must be zero-padded "
                f"(no fixture row resolves to it); got {count}"
            )

    # The total count across populated buckets must match seeded rows.
    seeded_rows = len(fixture_rows) + 1  # +synthetic NULL row
    assert sum(by_bucket.values()) == seeded_rows, (
        f"REQ-1: sum of bucket counts must equal seeded rows ({seeded_rows}); "
        f"got {sum(by_bucket.values())}"
    )

    # Unknown bucket guard — the task description says "small (< 5% of
    # fixture)". The fixture itself has 0 NULL-tier rows; only the
    # synthetic row contributes, so Unknown == 1 / 30 = 3.3%.
    assert by_bucket["Unknown"] < 0.05 * seeded_rows + 1, (
        f"REQ-1: Unknown bucket must be small (< 5% of fixture); "
        f"got {by_bucket['Unknown']} of {seeded_rows} seeded rows"
    )

    # ------------------------------------------------------------------
    # REQ-2 — POST /vehicles/query against age-mileage snapshot.
    # ------------------------------------------------------------------
    query_response = await http_client.post(
        _VEHICLES_QUERY,
        json={
            "filters": {},
            "aggregations": [],
            "page": 1,
            "page_size": 100,  # > seeded rows so pagination doesn't truncate
            "snapshot_date": _SNAPSHOT_DATE.isoformat(),
        },
    )
    assert query_response.status_code == 200, query_response.text
    query_body = query_response.json()

    query_items = query_body["items"]
    assert len(query_items) == seeded_rows, (
        f"REQ-2: query must return all seeded rows ({seeded_rows}); "
        f"got {len(query_items)}"
    )

    # Every row carries ``gamybos_metai`` unchanged in name + type.
    # ``polish-fleet-database`` flipped the route to
    # ``response_model_exclude_unset=True`` (NOT ``exclude_none``) so
    # legitimately-NULL row columns are PRESENT with a ``null`` value
    # — REQ-4 of that spec mandates key presence on every row. The
    # type guard here therefore branches on the value, not key
    # presence.
    sources_seen: set[str | None] = set()
    for row in query_items:
        # Raw ``gamybos_metai`` MUST pass through (Decision 3). The
        # key is always present under the new exclude-unset rule;
        # values may be ``None`` (e.g. the LADA fixture row whose
        # publisher value is missing) or an integer.
        gamybos = row["gamybos_metai"]
        if gamybos is not None:
            assert isinstance(gamybos, int), (
                f"REQ-2: gamybos_metai must be int when present; "
                f"got {type(gamybos).__name__} on row "
                f"marke={row.get('marke')!r}"
            )

        # Source tier — drop NULLs into the set as ``None`` so the
        # 3-tier-coverage assertion below treats absent + null
        # identically.
        sources_seen.add(row.get("vehicle_age_years_source"))

        # ``production_year_derived`` shape — int when source is
        # non-NULL, None/absent when source is NULL.
        source = row.get("vehicle_age_years_source")
        derived = row.get("production_year_derived")
        if source is None:
            assert derived is None, (
                f"REQ-2: production_year_derived must be None/absent when "
                f"source is None; got {derived!r} on row "
                f"marke={row.get('marke')!r}"
            )
        else:
            assert isinstance(derived, int), (
                f"REQ-2: production_year_derived must be int when source "
                f"is set; got {derived!r} on row marke={row.get('marke')!r}"
            )

    # 3-tier + NULL coverage — the fixture's tier-1/2/3 rows + the
    # synthetic NULL row together cover every branch of Decision 3 +
    # the 3-tier fallback.
    assert "gamybos_metai" in sources_seen, (
        f"REQ-2: at least one row must carry source='gamybos_metai'; "
        f"got sources {sources_seen!r}"
    )
    assert "pirm_reg_data_lt" in sources_seen, (
        f"REQ-2: at least one row must carry source='pirm_reg_data_lt'; "
        f"got sources {sources_seen!r}"
    )
    assert None in sources_seen, (
        f"REQ-2: at least one row must carry source=None (NULL tier); "
        f"got sources {sources_seen!r}"
    )

    # ------------------------------------------------------------------
    # REQ-4 — GET /stats/origin-bloc-breakdown against origins snapshot.
    # ------------------------------------------------------------------
    bloc_response = await http_client.get(
        _STATS_ORIGIN_BLOC_BREAKDOWN,
        params={"snapshot_date": _ORIGINS_SNAPSHOT_DATE.isoformat()},
    )
    assert bloc_response.status_code == 200, bloc_response.text
    bloc_body = bloc_response.json()

    assert bloc_body["snapshot_date"] == _ORIGINS_SNAPSHOT_DATE.isoformat()
    bloc_items = bloc_body["items"]
    assert len(bloc_items) == 4, (
        f"REQ-4: items must be exactly 4 entries; got {len(bloc_items)}"
    )
    assert [item["bloc"] for item in bloc_items] == [
        "Domestic",
        "EU",
        "Non-EU",
        "Unknown",
    ], (
        f"REQ-4: blocs must be in fixed order Domestic/EU/Non-EU/Unknown; "
        f"got {[item['bloc'] for item in bloc_items]}"
    )

    by_bloc = {item["bloc"]: item["count"] for item in bloc_items}

    # Domestic count > 0 — regression guard against the pre-ADR-0025
    # zero-Domestic state.
    assert by_bloc["Domestic"] > 0, (
        f"REQ-4: Domestic count must be > 0 under ADR-0025; got {by_bloc['Domestic']}"
    )

    # LTU-passthrough rows route to Non-EU, NOT Domestic (Decision 4).
    # Re-classify every fixture row in pure Python to find the LTU rows
    # AND assert that none of them slipped into Domestic. The fixture's
    # 2 Domestic rows (RENAULT CLIO + TOYOTA COROLLA) carry empty
    # KILMES_SALIS so the reverse implication also holds: no Domestic
    # row carries KILMES_SALIS=='LTU'.
    with _ORIGINS_FIXTURE_PATH.open(encoding="utf-8-sig", newline="") as fh:
        origins_rows = list(csv.DictReader(fh))
    ltu_rows = [r for r in origins_rows if (r.get("KILMES_SALIS") or "") == "LTU"]
    assert ltu_rows, (
        "REQ-4: refreshed fixture must contain ≥1 LTU-passthrough row "
        "(precondition for Decision 4 coverage)"
    )
    for row in ltu_rows:
        bucket = _classify_origin_bloc_py(row)
        assert bucket == "Non-EU", (
            f"REQ-4: LTU-passthrough row marke={row.get('MARKE')!r} must "
            f"classify into Non-EU per Decision 4; got {bucket!r}"
        )

    # Stronger pin against the hand-computed reference table in this
    # module's REQ-4 header comment — the integration test should fail
    # loudly if any future fixture refresh accidentally drifts the bloc
    # distribution.
    assert by_bloc == {
        "Domestic": 2,
        "EU": 10,
        "Non-EU": 10,
        "Unknown": 1,
    }, f"REQ-4: per-bucket counts mismatch under ADR-0025; got {by_bloc}"

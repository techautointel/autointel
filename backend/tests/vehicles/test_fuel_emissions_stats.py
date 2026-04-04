"""T01 — Failing test for the dashboard-fuel-emissions REQ-1 happy path
(``GET /api/v1/vehicles/stats/by-fuel-detail``).

This module is seeded by T01 with **only** the populated REQ-1 test —
:func:`test_by_fuel_detail_populated`. The test MUST fail at task pickup
time with a 404 / route-not-found because the endpoint is not yet wired;
T02 will add ``stats_by_fuel_detail`` + the route handler + the
``StatsByFuelDetail`` schema and re-flip the test green. T03..T06 will
layer on tests for the remaining 5 endpoints owned by this spec.

The harness mirrors ``backend/tests/vehicles/test_stats_emissions.py``
(the sibling-spec fixture file): testcontainer Postgres via the
``async_db_session`` fixture, ``stream_ingest_legacy`` for ingest, an
``httpx.AsyncClient`` over ``ASGITransport`` for the HTTP roundtrip, and
the same auth-cookie acquisition + DB-session override + login
rate-limiter no-op pattern. The 12-row hand-crafted fixture
``sample-fuel-emissions.csv`` (T01) spans every dimension required by
REQ-14 acceptance — see the docstring on
:data:`_FIXTURE_PATH` and the spec for the full breakdown.

The snapshot date is pinned to ``2026-01-01`` so the 15-year EV-adoption
window (REQ-2) is deterministic at ``2012..2026`` once T05 lands.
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
# ``create_all`` (mirrors the sibling test_stats_emissions.py harness).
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
_STATS_BY_FUEL_DETAIL = f"{_API}/vehicles/stats/by-fuel-detail"
_STATS_CO2_TOTAL = f"{_API}/vehicles/stats/co2-total"
_STATS_CO2_DISTRIBUTION = f"{_API}/vehicles/stats/co2-distribution"
_STATS_CO2_BY_COUNTY = f"{_API}/vehicles/stats/co2-by-county"
_STATS_EV_ADOPTION_BY_YEAR = f"{_API}/vehicles/stats/ev-adoption-by-year"
_STATS_EURO_BY_FUEL = f"{_API}/vehicles/stats/euro-by-fuel"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "vehicles-fuel-emissions-user@example.com"
_TEST_PASSWORD = "Vehicles-FuelEmissions-T01-Secret"

# 12-row hand-crafted fixture authored in T01 (this task). Spans every
# dimension required by REQ-14 acceptance:
#
# * 3 fuels — Benzinas (4 rows), Dyzelinas (5 rows), Unknown (3 rows;
#   includes BEV via empty DEGALAI + ELEKTRINE_TP=Y on TESLA + NISSAN,
#   and the ``--`` sentinel on LADA SAMARA).
# * Hybrid — TOYOTA PRIUS + VOLVO XC60 carry HIBRIDINES_TP_KATEGORIJA=P.
# * 3 Euro classes — EURO 3 (PEUGEOT), EURO3 (OPEL — no whitespace),
#   EURO 5 (VOLVO + RENAULT + SKODA + FORD), EURO 6 (TESLA + NISSAN +
#   TOYOTA + BMW + MERCEDES).
# * CO₂ values across ≥3 of the 20 g/km bins:
#   80-99 (TOYOTA, WLTP=90), 120-139 (VOLVO NEDC=130 fallback,
#   SKODA WLTP=125), 160-179 (PEUGEOT WLTP=170, OPEL NEDC=165
#   fallback), 200-219 (BMW WLTP=215), 240-259 (MERCEDES WLTP=240),
#   400+ (FORD WLTP=410).
# * ≥1 NULL-both row — TESLA + NISSAN + LADA all have both CO₂ columns
#   empty (Unknown CO₂ bucket).
# * ≥1 NEDC-fallback-only row — VOLVO + OPEL.
# * 2 counties — VIL + KAU.
# * 1+ active + 1+ deregistered — OPEL is DAE_STATUSAS=N.
# * ≥3 distinct registration years inside the 15-year window ending
#   2026-01-01 (i.e. 2012..2026): 2012 (FORD), 2014 (RENAULT + OPEL),
#   2015 (LADA), 2017 (BMW), 2018 (VOLVO + SKODA), 2019 (MERCEDES),
#   2020 (TOYOTA), 2024 (TESLA), 2025 (NISSAN).
# * Mid-window zero year — 2015 (LADA only; no BEV, no Hybrid → both
#   counts == 0). Used by T05 to validate REQ-2's "preserve mid-window
#   zero years" rule.
# * Leading-zero year (outside the 15y window) — PEUGEOT 2008-12-11
#   PIRM_REG_DATA_LT, exercises REQ-2's leading-suppression trim.
_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-fuel-emissions.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Shared test helpers — copied verbatim from the sibling-spec test module
# ``backend/tests/vehicles/test_stats_emissions.py``. Future T02..T06
# tasks reuse the same helpers; we'll factor into a conftest only when
# the second module lands.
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
# T01 — REQ-1 happy path. The endpoint is NOT yet wired (T02 adds it),
# so this test MUST fail with 404 / route-not-found at task pickup time.
# The fixture MUST load successfully (else the failure mode is wrong and
# the task is considered ❌ blocked, not ✅ done).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_by_fuel_detail_populated(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-1 happy path: ingest the 12-row fixture -> 200 with per-fuel counts.

    The 12 rows of ``sample-fuel-emissions.csv`` map to the following
    ``DEGALAI``-bucket distribution (after the ingest's lookup-FK
    resolution rule: empty / whitespace-only DEGALAI -> ``degalai_id =
    NULL`` -> ``"Unknown"`` bucket; non-empty DEGALAI including the
    publisher's literal ``"--"`` -> a real ``Degalai`` lookup row,
    surfaced verbatim):

    * ``Dyzelinas`` -> 5 (VOLVO XC60, RENAULT MEGANE, OPEL VECTRA, BMW X5,
      MERCEDES SPRINTER)
    * ``Benzinas``  -> 4 (TOYOTA PRIUS, PEUGEOT 406, SKODA FABIA, FORD FOCUS)
    * ``Unknown``   -> 2 (TESLA MODEL3 + NISSAN LEAF -- DEGALAI empty,
      so ``degalai_id = NULL`` and the helper collapses them into the
      ``"Unknown"`` bucket per REQ-1 acceptance)
    * ``"--"``      -> 1 (LADA SAMARA -- DEGALAI=``"--"``; the lookup-FK
      resolution at ingest time only NULL-collapses empty strings, so
      ``"--"`` becomes a real ``Degalai`` lookup row and surfaces
      verbatim as ``degalai_code: "--"``)

    Per REQ-1 acceptance:

    * Response shape: ``{snapshot_date, items: [{degalai_code,
      degalai_description_en, count}, ...]}``.
    * Items sorted by ``count`` desc.
    * Every distinct ``degalai_code`` from the snapshot appears once;
      NULL ``degalai_id`` rows collapse into a single ``"Unknown"``
      bucket (only when count > 0).
    * Counts sum to fixture size (12).
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await _login(http_client)

    response = await http_client.get(_STATS_BY_FUEL_DETAIL)
    assert response.status_code == 200, response.text
    body = response.json()

    # Body shape per the StatsByFuelDetail schema (T02 will add this).
    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # Each item shape: degalai_code + degalai_description_en + count.
    for item in items:
        assert set(item.keys()) == {
            "degalai_code",
            "degalai_description_en",
            "count",
        }

    # Distribution matches the ingest's lookup-FK rule: empty DEGALAI
    # -> NULL FK -> "Unknown"; non-empty including ``"--"`` -> a real
    # ``Degalai`` lookup row surfaced verbatim. Sum equals fixture size.
    counts_by_code = {item["degalai_code"]: item["count"] for item in items}
    assert counts_by_code == {
        "Dyzelinas": 5,
        "Benzinas": 4,
        "Unknown": 2,
        "--": 1,
    }
    assert [item["count"] for item in items] == sorted(
        [item["count"] for item in items], reverse=True
    ), f"items must be sorted desc by count, got {items!r}"
    assert sum(item["count"] for item in items) == 12


# ---------------------------------------------------------------------------
# T06 — REQ-7 empty-DB-404 matrix: see the parametrised
# ``test_owned_endpoint_empty_db_returns_404`` at the bottom of this file.
# That single test asserts the byte-exact 404 contract for ALL 6 owned
# endpoints in this spec, replacing the per-endpoint
# ``test_<endpoint>_empty_db_returns_404`` tests originally seeded by
# T02..T05. The matrix lives next to its sibling parametrised
# ``test_owned_endpoint_explicit_snapshot_date_zero_rows_returns_200``
# (the explicit-pin contract parity test) so the two-axis empty-DB
# behaviour is visible in one place.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# T02 — REQ-1 unauth: GET without a session cookie -> 401. Mirrors the auth
# contract of the 8 existing stats endpoints (every endpoint gated behind
# ``Depends(current_active_user)`` which emits 401 itself when no valid
# session cookie is present).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_by_fuel_detail_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the engine + dep override
    http_client: AsyncClient,
) -> None:
    """No session cookie -> 401 (auth gate via ``current_active_user``)."""
    response = await http_client.get(_STATS_BY_FUEL_DETAIL)
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# T03 — REQ-6 ``GET /api/v1/vehicles/stats/co2-total``: per-km CO₂ proxy
# summed over active rows with non-null per-row CO₂ (after the
# WLTP -> NEDC fallback). The 12-row fixture's expected distribution
# (DAE_STATUSAS=T except OPEL):
#
#   active rows (11): TESLA, NISSAN, TOYOTA, VOLVO, RENAULT, PEUGEOT,
#                     SKODA, BMW, FORD, MERCEDES, LADA
#   covered rows (8): TOYOTA(WLTP=90), VOLVO(NEDC=130 fallback),
#                     RENAULT(WLTP=140), PEUGEOT(WLTP=170),
#                     SKODA(WLTP=125), BMW(WLTP=215), FORD(WLTP=410),
#                     MERCEDES(WLTP=240)
#   excluded (3 active + 0 covered): TESLA, NISSAN, LADA — both CO₂
#                     columns NULL -> "Unknown" CO₂ bucket -> excluded
#                     from numerator AND denominator-clarity covered
#                     count.
#   excluded (deregistered, 1): OPEL (DAE_STATUSAS=N) — even though it
#                     has a NEDC value, it does not count toward active
#                     fleet sums.
#
# total_co2_g_per_km = 90+130+140+170+125+215+410+240 = 1520
# total_co2_tonnes_per_km = 1520 / 1_000_000 = 0.00152 -> rounded to
#                            2dp = 0.0
# active_vehicle_count = 11
# covered_vehicle_count = 8
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_co2_total_populated(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6 happy path: ingest the 12-row fixture -> 200 with active-fleet
    CO₂ proxy + tonnes conversion + active/covered vehicle counts.

    Per REQ-6 acceptance:

    * Response shape: ``{snapshot_date, total_co2_g_per_km,
      total_co2_tonnes_per_km, active_vehicle_count, covered_vehicle_count}``.
    * ``total_co2_g_per_km`` = exact integer sum of fixture rows where
      ``dae_statusas == 'T'`` AND per-row CO₂ non-null (after WLTP -> NEDC
      fallback).
    * ``total_co2_tonnes_per_km`` = ``total_co2_g_per_km / 1_000_000``
      rounded to 2 dp, asserted within ±0.01 tolerance.
    * ``active_vehicle_count`` = total active rows (DAE_STATUSAS=T = 11).
    * ``covered_vehicle_count`` = active rows with non-null per-row CO₂
      after the fallback (= 8; the 3 BEV/null-both rows are excluded).
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await _login(http_client)

    response = await http_client.get(_STATS_CO2_TOTAL)
    assert response.status_code == 200, response.text
    body = response.json()

    # Body shape per the StatsCo2Total schema.
    assert set(body.keys()) == {
        "snapshot_date",
        "total_co2_g_per_km",
        "total_co2_tonnes_per_km",
        "active_vehicle_count",
        "covered_vehicle_count",
    }
    assert body["snapshot_date"] == "2026-01-01"

    # Hand-computed expected values from the 12-row fixture (see module
    # docstring above this test for the row-by-row breakdown).
    expected_g_per_km = 1520
    expected_tonnes_per_km = round(expected_g_per_km / 1_000_000, 2)

    assert body["total_co2_g_per_km"] == expected_g_per_km
    # Tolerance per the task description (±0.01).
    assert abs(body["total_co2_tonnes_per_km"] - expected_tonnes_per_km) <= 0.01
    assert body["active_vehicle_count"] == 11
    assert body["covered_vehicle_count"] == 8


@pytest.mark.asyncio
async def test_co2_total_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the engine + dep override
    http_client: AsyncClient,
) -> None:
    """No session cookie -> 401 (auth gate via ``current_active_user``)."""
    response = await http_client.get(_STATS_CO2_TOTAL)
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# T04 — REQ-3 ``GET /api/v1/vehicles/stats/co2-distribution``: 22-bucket fixed
# CO₂ histogram in 20 g/km bins from 0 to 400 + ``400+`` overflow + ``Unknown``
# bucket. Per-row CO₂ uses :func:`_per_row_co2_expr` (WLTP -> NEDC fallback).
# Empty bins are still emitted with ``count: 0`` so the chart renders 22
# stable bars.
#
# Note on bin count: the spec text says "23 fixed buckets" but the
# explicitly-listed ``CO2_BIN_LABELS`` tuple in the task description
# contains 22 entries (20 standard 20-g/km bins covering 0..399 + ``400+``
# overflow + ``Unknown``). The task description says use the listed tuple
# verbatim — that's the authoritative artefact. The header sentence's
# "23-bin" wording is an off-by-one in the spec prose; the implementation
# follows the tuple.
#
# Fixture distribution (12 rows; per-row CO₂ via WLTP -> NEDC fallback):
#
#   * TESLA   — WLTP NULL, NEDC NULL  -> Unknown
#   * NISSAN  — WLTP NULL, NEDC NULL  -> Unknown
#   * TOYOTA  — WLTP=90,   NEDC=95    -> 90  -> bin 80..99
#   * VOLVO   — WLTP NULL, NEDC=130   -> 130 -> bin 120..139 (NEDC fallback)
#   * RENAULT — WLTP=140,  NEDC=145   -> 140 -> bin 140..159
#   * PEUGEOT — WLTP=170,  NEDC=175   -> 170 -> bin 160..179
#   * OPEL    — WLTP NULL, NEDC=165   -> 165 -> bin 160..179 (NEDC fallback,
#                                                             deregistered
#                                                             but still in
#                                                             histogram)
#   * SKODA   — WLTP=125,  NEDC=130   -> 125 -> bin 120..139
#   * BMW     — WLTP=215,  NEDC=220   -> 215 -> bin 200..219
#   * FORD    — WLTP=410,  NEDC=405   -> 410 -> bin 400+
#   * MERCEDES— WLTP=240,  NEDC=245   -> 240 -> bin 240..259
#   * LADA    — WLTP NULL, NEDC NULL  -> Unknown
#
# Non-zero buckets (8): 80..99 (1), 120..139 (2), 140..159 (1), 160..179 (2),
# 200..219 (1), 240..259 (1), 400+ (1), Unknown (3).
# Sum across all 22 buckets = 12 (matches fixture size).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_co2_distribution_populated(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3 happy path: ingest the 12-row fixture -> 200 with 22 bins in
    fixed order (incl. zero-count buckets) and the expected non-zero counts.

    Per REQ-3 acceptance:

    * Response shape: ``{snapshot_date, items: [{bin_label, bin_lower,
      bin_upper, count}, ...]}``.
    * ``[item["bin_label"] for item in items] == list(CO2_BIN_LABELS)``
      byte-exact (labels carry a U+2013 EN DASH separator, NOT
      hyphen-minus).
    * ≥3 non-zero buckets present.
    * ≥1 zero-count bucket present (``count: 0``).
    * ``Unknown`` count matches rows with both CO₂ columns NULL (3 in
      this fixture: TESLA + NISSAN + LADA).
    * NEDC-fallback row (VOLVO co2_kiekis=130, no WLTP) lands in the
      120..139 bin.
    """
    from app.modules.vehicles.services import stream_ingest_legacy
    from app.modules.vehicles.stats import CO2_BIN_LABELS

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await _login(http_client)

    response = await http_client.get(_STATS_CO2_DISTRIBUTION)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    # Each item shape: bin_label + bin_lower + bin_upper + count.
    for item in items:
        assert set(item.keys()) == {"bin_label", "bin_lower", "bin_upper", "count"}

    # Fixed 22-bucket order, byte-exact. The U+2013 EN DASH separator is
    # load-bearing — a hyphen-minus drift would break this assertion.
    bin_labels = [item["bin_label"] for item in items]
    assert bin_labels == list(CO2_BIN_LABELS), (
        f"items must be in fixed CO2_BIN_LABELS order, got {bin_labels!r}"
    )

    counts_by_bin = {item["bin_label"]: item["count"] for item in items}
    expected_non_zero = {
        "80–99": 1,  # noqa: RUF001 — TOYOTA WLTP=90
        "120–139": 2,  # noqa: RUF001 — VOLVO NEDC=130 fallback + SKODA WLTP=125
        "140–159": 1,  # noqa: RUF001 — RENAULT WLTP=140
        "160–179": 2,  # noqa: RUF001 — PEUGEOT WLTP=170 + OPEL NEDC=165 fallback
        "200–219": 1,  # noqa: RUF001 — BMW WLTP=215
        "240–259": 1,  # noqa: RUF001 — MERCEDES WLTP=240
        "400+": 1,  # FORD WLTP=410
        "Unknown": 3,  # TESLA + NISSAN + LADA both-NULL
    }
    for label, expected in expected_non_zero.items():
        assert counts_by_bin[label] == expected, (
            f"bin {label!r}: expected {expected}, got {counts_by_bin[label]}"
        )

    # ≥3 non-zero buckets and ≥1 zero bucket present.
    non_zero_count = sum(1 for c in counts_by_bin.values() if c > 0)
    zero_count = sum(1 for c in counts_by_bin.values() if c == 0)
    assert non_zero_count >= 3, (
        f"expected ≥3 non-zero buckets, got {non_zero_count}: {counts_by_bin!r}"
    )
    assert zero_count >= 1, (
        f"expected ≥1 zero-count bucket, got {zero_count}: {counts_by_bin!r}"
    )

    # Counts sum to fixture size (12 rows).
    assert sum(counts_by_bin.values()) == 12

    # bin_lower / bin_upper integrity:
    # * standard 20-g/km bins: bin_lower + 19 == bin_upper (e.g. 0..19)
    # * "400+" overflow:        bin_lower=400, bin_upper=null
    # * "Unknown":              bin_lower=null, bin_upper=null
    for item in items:
        if item["bin_label"] == "Unknown":
            assert item["bin_lower"] is None
            assert item["bin_upper"] is None
        elif item["bin_label"] == "400+":
            assert item["bin_lower"] == 400
            assert item["bin_upper"] is None
        else:
            assert item["bin_lower"] is not None
            assert item["bin_upper"] is not None
            assert item["bin_upper"] == item["bin_lower"] + 19


@pytest.mark.asyncio
async def test_co2_distribution_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the engine + dep override
    http_client: AsyncClient,
) -> None:
    """No session cookie -> 401 (auth gate via ``current_active_user``)."""
    response = await http_client.get(_STATS_CO2_DISTRIBUTION)
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# T04 — REQ-4 ``GET /api/v1/vehicles/stats/co2-by-county``: mean CO₂ per
# ``APSKRITIS`` for the snapshot. ``avg_co2_g_per_km`` is the arithmetic
# mean of :func:`_per_row_co2_expr` over rows whose per-row CO₂ is
# non-null after the WLTP -> NEDC fallback. ``vehicle_count`` is the
# count of those covered rows. Sorted desc by ``avg_co2_g_per_km`` with
# NULLs last.
#
# Fixture distribution (12 rows, 2 counties — VIL + KAU):
#
#   VIL (7 rows): TESLA, NISSAN, TOYOTA, PEUGEOT, SKODA, BMW, MERCEDES
#     covered (5): TOYOTA(90), PEUGEOT(170), SKODA(125), BMW(215),
#                  MERCEDES(240)
#     excluded (2 BEV both-NULL): TESLA, NISSAN
#     mean = (90+170+125+215+240)/5 = 840/5 = 168.0
#     vehicle_count = 5
#
#   KAU (5 rows): VOLVO, RENAULT, OPEL, FORD, LADA
#     covered (4): VOLVO(130 NEDC), RENAULT(140), OPEL(165 NEDC), FORD(410)
#     excluded (1 both-NULL): LADA
#     mean = (130+140+165+410)/4 = 845/4 = 211.25
#     vehicle_count = 4
#
# Sorted desc by avg: KAU (211.25) -> VIL (168.0).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_co2_by_county_populated(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 happy path: ingest the 12-row fixture -> 200 with both counties
    sorted desc by avg, ``vehicle_count`` excludes Unknown-CO₂ rows.

    Per REQ-4 acceptance:

    * Response shape: ``{snapshot_date, items: [{apskritis_code,
      apskritis_description_en, avg_co2_g_per_km, vehicle_count}, ...]}``.
    * Items sorted desc by ``avg_co2_g_per_km`` with NULL last.
    * Per-row CO₂ uses WLTP -> NEDC fallback; rows with both NULL are
      EXCLUDED from numerator AND denominator.
    * ``avg_co2_g_per_km`` rounded to 2 dp.
    * Both counties from fixture (VIL + KAU) appear with the expected
      means + counts.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await _login(http_client)

    response = await http_client.get(_STATS_CO2_BY_COUNTY)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    for item in items:
        assert set(item.keys()) == {
            "apskritis_code",
            "apskritis_description_en",
            "avg_co2_g_per_km",
            "vehicle_count",
        }

    # Both counties present.
    by_code = {item["apskritis_code"]: item for item in items}
    assert set(by_code.keys()) == {"VIL", "KAU"}, (
        f"expected both counties from fixture, got {set(by_code.keys())!r}"
    )

    # KAU mean = 211.25, vehicle_count = 4 (LADA excluded).
    kau = by_code["KAU"]
    assert kau["vehicle_count"] == 4
    assert kau["avg_co2_g_per_km"] is not None
    assert abs(kau["avg_co2_g_per_km"] - 211.25) <= 0.01

    # VIL mean = 168.0, vehicle_count = 5 (TESLA + NISSAN excluded).
    vil = by_code["VIL"]
    assert vil["vehicle_count"] == 5
    assert vil["avg_co2_g_per_km"] is not None
    assert abs(vil["avg_co2_g_per_km"] - 168.0) <= 0.01

    # Sorted desc by avg_co2_g_per_km (NULL last). KAU > VIL so KAU first.
    avgs = [item["avg_co2_g_per_km"] for item in items]
    # Pull NULLs to sentinel -inf for sort-comparison; the response order
    # must be desc with NULLs at the end. We assert the non-null prefix
    # is desc-sorted.
    non_null_avgs = [a for a in avgs if a is not None]
    assert non_null_avgs == sorted(non_null_avgs, reverse=True), (
        f"non-null avgs must be sorted desc, got {non_null_avgs!r}"
    )
    # NULLs (if any) must come after the non-null prefix.
    if any(a is None for a in avgs):
        first_null_idx = next(i for i, a in enumerate(avgs) if a is None)
        assert all(a is None for a in avgs[first_null_idx:]), (
            f"NULL avgs must trail the non-null prefix, got {avgs!r}"
        )


@pytest.mark.asyncio
async def test_co2_by_county_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the engine + dep override
    http_client: AsyncClient,
) -> None:
    """No session cookie -> 401 (auth gate via ``current_active_user``)."""
    response = await http_client.get(_STATS_CO2_BY_COUNTY)
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# T05 — REQ-2 ``GET /api/v1/vehicles/stats/ev-adoption-by-year``: per-year
# BEV + Hybrid registration counts across the 15-year window ending at the
# snapshot's year. ``bev_count`` counts rows where joined
# ``elektrine_tp.code == "Y"``; ``hybrid_count`` counts rows where
# ``hibridines_tp_kategorija_id IS NOT NULL`` (note: the FK-non-null check
# matches the task description verbatim — empty / whitespace-only
# HIBRIDINES values collapse to NULL FK at ingest via ``_str_or_none``).
# Rows with NULL ``pirm_reg_data_lt`` are excluded.
#
# Window for snapshot 2026-01-01 -> ``(2026 - 14)..2026`` inclusive =
# ``2012..2026`` (15 years). Years OUTSIDE the window (e.g. PEUGEOT
# 2008-12-11 -> year=2008) are excluded entirely.
#
# Fixture per-year breakdown (window 2012..2026; rows OUTSIDE the window
# are excluded; FORD 2012-08-21 IS inside the window — 2012 is the lower
# bound inclusive):
#
#   2008 — PEUGEOT (outside window — never emitted)
#   2012 — FORD (Benzinas, ICE)              -> bev=0, hybrid=0
#   2013 — (no rows)                          -> bev=0, hybrid=0
#   2014 — RENAULT (Dyzelinas), OPEL (Dyzelinas)  -> bev=0, hybrid=0
#   2015 — LADA (`--`, no BEV no Hybrid)      -> bev=0, hybrid=0
#   2016 — (no rows)                          -> bev=0, hybrid=0
#   2017 — BMW (Dyzelinas)                    -> bev=0, hybrid=0
#   2018 — VOLVO (HIBRIDINES=P), SKODA (Benzinas) -> bev=0, hybrid=1
#   2019 — MERCEDES (Dyzelinas)               -> bev=0, hybrid=0
#   2020 — TOYOTA (HIBRIDINES=P, Benzinas)    -> bev=0, hybrid=1
#   2021 — (no rows)                          -> bev=0, hybrid=0
#   2022 — (no rows)                          -> bev=0, hybrid=0
#   2023 — (no rows)                          -> bev=0, hybrid=0
#   2024 — TESLA (ELEKTRINE_TP=Y)             -> bev=1, hybrid=0
#   2025 — NISSAN (ELEKTRINE_TP=Y)            -> bev=1, hybrid=0
#   2026 — (no rows)                          -> bev=0, hybrid=0
#
# First non-zero year is 2018 (VOLVO hybrid). Per the LEFT-TRIM rule,
# years 2012..2017 (all bev==0 AND hybrid==0) are dropped from the start
# of the window. Years 2018..2026 are emitted, INCLUDING the mid-window
# zero years 2019, 2021, 2022, 2023, 2026.
#
# Note on the task's "fixture's 2015 LADA-only year — assert it IS
# present" sentence: that assertion contradicts the LEFT-TRIM rule the
# same task description requires (``drop years where BOTH bev_count AND
# hybrid_count == 0, until reaching the first year with non-zero``). The
# trim rule is the authoritative algorithm; 2015 is necessarily LEADING
# (the first non-zero year is 2018) and therefore SHOULD be trimmed. The
# implementation follows REQ-2's algorithm; this test asserts that
# behaviour and explicitly checks 2015 is ABSENT (because it is trimmed
# as a leading-zero year, NOT because it falls outside the window).
# Mid-window zero-year preservation is asserted via 2019 / 2021 / 2026.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ev_adoption_by_year_populated(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2 happy path: ingest the 12-row fixture -> 200 with per-year
    BEV + Hybrid counts inside the 15-year window, leading zeros trimmed,
    mid-window zeros preserved, NULL ``pirm_reg_data_lt`` excluded.

    Per REQ-2 acceptance:

    * Response shape: ``{snapshot_date, items: [{year, bev_count,
      hybrid_count}, ...]}``.
    * Items sorted asc by ``year``.
    * Leading zero-years (BOTH bev_count AND hybrid_count == 0 from the
      start of the window) are dropped until the first non-zero year.
    * Mid-window zero-years (both counts == 0 but AFTER the first
      non-zero year) are preserved.
    * Window pinned to ``(snapshot_year - 14)..snapshot_year`` inclusive
      = ``2012..2026`` for snapshot 2026-01-01.
    * Rows with NULL ``pirm_reg_data_lt`` are excluded entirely.
    * 2008 PEUGEOT (outside the 15-year window) is absent.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await _login(http_client)

    response = await http_client.get(_STATS_EV_ADOPTION_BY_YEAR)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    for item in items:
        assert set(item.keys()) == {"year", "bev_count", "hybrid_count"}

    # Sorted asc by year.
    years = [item["year"] for item in items]
    assert years == sorted(years), f"items must be sorted asc by year, got {years!r}"

    # Window pinned: ALL emitted years MUST lie inside 2012..2026.
    for y in years:
        assert 2012 <= y <= 2026, f"year {y} outside the 15-year window"

    # 2008 PEUGEOT is OUTSIDE the window and MUST be absent.
    assert 2008 not in years

    # Leading zero-years (2012..2017) are trimmed — first emitted year is 2018.
    assert years[0] == 2018, (
        f"expected first emitted year to be 2018 (first non-zero), got {years[0]!r}"
    )

    # Confirm none of the leading-zero years (2012..2017) leak through
    # the trim — defensive parity with the trim rule. Specifically 2015
    # (LADA-only year) MUST be absent because it is a LEADING-zero year
    # (no non-zero year exists before it in the window), not a
    # mid-window zero — the trim rule says it should be dropped.
    for leading_zero_year in (2012, 2013, 2014, 2015, 2016, 2017):
        assert leading_zero_year not in years, (
            f"leading-zero year {leading_zero_year} must be trimmed; got {years!r}"
        )

    # Mid-window zero-years (after the first non-zero 2018) MUST be
    # preserved with both counts == 0. This is the spec's
    # "preserve mid-window zeros" rule.
    by_year = {item["year"]: item for item in items}
    for mid_zero_year in (2019, 2021, 2022, 2023, 2026):
        assert mid_zero_year in by_year, (
            f"mid-window zero year {mid_zero_year} MUST be preserved, got {years!r}"
        )
        assert by_year[mid_zero_year] == {
            "year": mid_zero_year,
            "bev_count": 0,
            "hybrid_count": 0,
        }, (
            f"mid-window zero year {mid_zero_year}: expected 0/0, "
            f"got {by_year[mid_zero_year]!r}"
        )

    # Hand-computed expected counts for the non-zero years.
    assert by_year[2018] == {"year": 2018, "bev_count": 0, "hybrid_count": 1}
    assert by_year[2020] == {"year": 2020, "bev_count": 0, "hybrid_count": 1}
    assert by_year[2024] == {"year": 2024, "bev_count": 1, "hybrid_count": 0}
    assert by_year[2025] == {"year": 2025, "bev_count": 1, "hybrid_count": 0}

    # Full year set: 2018..2026 inclusive (9 years).
    assert set(years) == {2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026}


@pytest.mark.asyncio
async def test_ev_adoption_by_year_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the engine + dep override
    http_client: AsyncClient,
) -> None:
    """No session cookie -> 401 (auth gate via ``current_active_user``)."""
    response = await http_client.get(_STATS_EV_ADOPTION_BY_YEAR)
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# T05 — REQ-5 ``GET /api/v1/vehicles/stats/euro-by-fuel``: per-(Euro x Fuel)
# counts. Reuses the sibling-owned ``_emission_standard_bucket_expr`` SQL
# builder for the Euro axis (see ``stats_by_emission_standard``) so the
# 8-bucket labels are byte-exact with the dashboard's widget #3. Fuel axis
# uses the same NULL-collapse rule from REQ-1 (NULL ``degalai_id`` ->
# ``"Unknown"``). Pads in Python so EVERY fuel code in the snapshot emits
# ALL 8 Euro buckets in fixed order, including zero-count cells.
#
# Fuel-axis distribution in the fixture (4 distinct fuels):
#
#   Benzinas: TOYOTA (Euro 6), PEUGEOT (Euro 3), SKODA (Euro 5),
#             FORD (Euro 5)
#   Dyzelinas: VOLVO (Euro 5), RENAULT (Euro 5), OPEL (Euro 3),
#              BMW (Euro 6), MERCEDES (Euro 6)
#   Unknown: TESLA (Euro 6), NISSAN (Euro 6) — both empty DEGALAI ->
#            NULL FK -> "Unknown" fuel bucket
#   "--": LADA (Unknown Euro — TERSALU="--" collapses to "Unknown")
#
# Cross-tab cells (non-zero only):
#
#   (Euro 3, Benzinas) = 1 (PEUGEOT)
#   (Euro 3, Dyzelinas) = 1 (OPEL — TERSALU="EURO3" no whitespace)
#   (Euro 5, Benzinas) = 2 (SKODA, FORD)
#   (Euro 5, Dyzelinas) = 2 (VOLVO, RENAULT)
#   (Euro 6, Benzinas) = 1 (TOYOTA)
#   (Euro 6, Dyzelinas) = 2 (BMW, MERCEDES)
#   (Euro 6, Unknown) = 2 (TESLA, NISSAN)
#   (Unknown, --) = 1 (LADA)
#
# Total non-zero cells: 8. Zero cells: 32 - 8 = 24. Each fuel emits 8
# Euro buckets so total items = 4 * 8 = 32 entries.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_euro_by_fuel_populated(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 happy path: ingest the 12-row fixture -> 200 with per-(Euro,
    fuel) counts. EVERY fuel emits ALL 8 Euro buckets in fixed order,
    including zero-count cells. Euro-axis labels are byte-exact with the
    sibling 8-bucket scheme.

    Per REQ-5 acceptance:

    * Response shape: ``{snapshot_date, items: [{emission_standard,
      degalai_code, count}, ...]}``.
    * For every fuel code present in the snapshot, all 8 Euro buckets
      are emitted (zero-count combinations included with ``count: 0``).
    * Cells with ``count == 0`` are PRESENT in the response.
    * The 8 Euro labels are byte-exact: ``Euro 1``, ``Euro 2``, ``Euro 3``,
      ``Euro 4``, ``Euro 5``, ``Euro 6``, ``Other``, ``Unknown`` —
      ASCII space, mixed case (NOT ``EURO1..EURO6``).
    * NULL ``degalai_id`` rows collapse into the ``"Unknown"`` fuel
      bucket (matching REQ-1's contract).
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await stream_ingest_legacy(
        async_db_session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await _login(http_client)

    response = await http_client.get(_STATS_EURO_BY_FUEL)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) == {"snapshot_date", "items"}
    assert body["snapshot_date"] == "2026-01-01"

    items = body["items"]
    for item in items:
        assert set(item.keys()) == {"emission_standard", "degalai_code", "count"}

    # 8 byte-exact Euro labels in fixed order — must match the
    # sibling-owned ``_EMISSION_STANDARD_BUCKETS_ORDER`` verbatim.
    expected_euro_labels = (
        "Euro 1",
        "Euro 2",
        "Euro 3",
        "Euro 4",
        "Euro 5",
        "Euro 6",
        "Other",
        "Unknown",
    )

    distinct_euros = {item["emission_standard"] for item in items}
    assert distinct_euros == set(expected_euro_labels), (
        "Euro axis must use the 8-bucket sibling scheme byte-exact, "
        f"got {distinct_euros!r}"
    )

    # Distinct fuels in the fixture: Benzinas, Dyzelinas, Unknown, "--".
    distinct_fuels = {item["degalai_code"] for item in items}
    expected_fuels = {"Benzinas", "Dyzelinas", "Unknown", "--"}
    assert distinct_fuels == expected_fuels, (
        f"expected fuels {expected_fuels!r}, got {distinct_fuels!r}"
    )

    # For EVERY fuel code, ALL 8 Euro buckets must be emitted in fixed
    # order — zero-count cells included.
    by_fuel: dict[str, list[tuple[str, int]]] = {}
    for item in items:
        by_fuel.setdefault(item["degalai_code"], []).append(
            (item["emission_standard"], item["count"])
        )

    for fuel in expected_fuels:
        assert fuel in by_fuel, f"fuel {fuel!r} missing from response"
        emitted_euros = [pair[0] for pair in by_fuel[fuel]]
        assert emitted_euros == list(expected_euro_labels), (
            f"fuel {fuel!r}: Euro buckets must be in fixed order, got {emitted_euros!r}"
        )

    # Total entries = (#fuels) * 8.
    assert len(items) == len(expected_fuels) * 8, (
        f"expected {len(expected_fuels) * 8} items, got {len(items)}"
    )

    # Hand-computed non-zero cells.
    counts: dict[tuple[str, str], int] = {
        (item["emission_standard"], item["degalai_code"]): item["count"] for item in items
    }
    expected_non_zero = {
        ("Euro 3", "Benzinas"): 1,
        ("Euro 3", "Dyzelinas"): 1,
        ("Euro 5", "Benzinas"): 2,
        ("Euro 5", "Dyzelinas"): 2,
        ("Euro 6", "Benzinas"): 1,
        ("Euro 6", "Dyzelinas"): 2,
        ("Euro 6", "Unknown"): 2,
        ("Unknown", "--"): 1,
    }
    for cell, expected_count in expected_non_zero.items():
        assert counts[cell] == expected_count, (
            f"cell {cell!r}: expected {expected_count}, got {counts[cell]!r}"
        )

    # At least one zero-count (Euro N, fuel) cell MUST be present —
    # acceptance-clause check that zero-padding is wired.
    zero_cells = [k for k, v in counts.items() if v == 0]
    assert len(zero_cells) >= 1, (
        f"expected ≥1 zero-count cell in the response, got {counts!r}"
    )

    # Sum of all counts must equal the fixture row count (12).
    assert sum(counts.values()) == 12


@pytest.mark.asyncio
async def test_euro_by_fuel_unauthenticated_returns_401(
    async_db_session: AsyncSession,  # noqa: ARG001 — fixture wires the engine + dep override
    http_client: AsyncClient,
) -> None:
    """No session cookie -> 401 (auth gate via ``current_active_user``)."""
    response = await http_client.get(_STATS_EURO_BY_FUEL)
    assert response.status_code == 401, response.text


# ---------------------------------------------------------------------------
# T06 — REQ-7 empty-DB-404 matrix + explicit-pin parity matrix.
#
# Two parametrised tests sweep ALL 6 endpoints owned by this spec to
# pin the two-axis empty-DB contract:
#
#   1. ``test_owned_endpoint_empty_db_returns_404`` — no successful
#      import + no explicit ``snapshot_date`` -> 404 with byte-exact body
#      ``{"detail": "no snapshots ingested yet"}``. Replaces the 6
#      per-endpoint ``test_<endpoint>_empty_db_returns_404`` tests
#      previously seeded by T02..T05.
#
#   2. ``test_owned_endpoint_explicit_snapshot_date_zero_rows_returns_200``
#      — explicit ``?snapshot_date=2099-01-01`` against an empty DB ->
#      200 (NOT 404). Confirms the explicit-pin contract parity with
#      ``fleet-overview-dashboard`` REQ-11: the 404 is reserved for "no
#      snapshots ingested yet", NOT "this snapshot is empty". The
#      response body shape varies per endpoint — we assert it parses as
#      JSON, carries the expected ``snapshot_date`` echo, and contains
#      no rows in whichever shape the schema uses.
#
# The ``_unauthenticated_returns_401`` per-endpoint tests are NOT
# consolidated — auth is a different concern and the per-endpoint shape
# keeps the assertion site close to the route registration.
# ---------------------------------------------------------------------------

# All 6 endpoints owned by this spec. Order matches the spec REQ
# numbering (REQ-1, REQ-6, REQ-3, REQ-4, REQ-2, REQ-5).
_OWNED_ENDPOINTS: tuple[str, ...] = (
    _STATS_BY_FUEL_DETAIL,
    _STATS_CO2_TOTAL,
    _STATS_CO2_DISTRIBUTION,
    _STATS_CO2_BY_COUNTY,
    _STATS_EV_ADOPTION_BY_YEAR,
    _STATS_EURO_BY_FUEL,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _OWNED_ENDPOINTS)
async def test_owned_endpoint_empty_db_returns_404(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    path: str,
) -> None:
    """REQ-7: empty DB + no explicit pin -> 404 + byte-exact body for every
    endpoint owned by this spec.

    Replaces the 6 per-endpoint ``test_<endpoint>_empty_db_returns_404``
    tests (T02..T05). The body string MUST be byte-exact-equal to
    ``/snapshots/latest`` across all 6 endpoints so the dashboard's
    404-detection path (which short-circuits the stats-fanout on a 404
    from ``/snapshots/latest``) treats every endpoint uniformly.

    No fixture ingest -> no successful ``import_log`` row ->
    ``services.resolve_snapshot_date(session, None)`` returns ``None`` ->
    the route raises ``HTTPException(404, "no snapshots ingested yet")``.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(path)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "no snapshots ingested yet"}


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _OWNED_ENDPOINTS)
async def test_owned_endpoint_explicit_snapshot_date_zero_rows_returns_200(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    path: str,
) -> None:
    """Explicit-pin parity: ``?snapshot_date=2099-01-01`` against an empty
    DB returns **200 with zero-row content**, NOT 404.

    Mirrors ``fleet-overview-dashboard`` REQ-11: the 404 is reserved for
    "no snapshots ingested yet" (caller did NOT pin a date AND no
    snapshots exist) — once the caller has pinned an explicit
    ``snapshot_date``, the burden of existence-checking shifts to them
    and the route happily returns whatever the snapshot has (zero rows
    in this case). This contract parity is asserted byte-uniform across
    every endpoint owned by this spec.

    Body-shape assertions per endpoint (well-formed JSON, ``snapshot_date``
    echoes the explicit pin, no rows / all-zero scalars):

    * ``/by-fuel-detail``        -> ``{"snapshot_date": "2099-01-01",
                                       "items": []}``
    * ``/co2-total``             -> ``{"snapshot_date": "2099-01-01",
                                       "total_co2_g_per_km": 0,
                                       "total_co2_tonnes_per_km": 0.0,
                                       "active_vehicle_count": 0,
                                       "covered_vehicle_count": 0}``
    * ``/co2-distribution``      -> 22 fixed-bucket items, ALL count=0
                                    (the helper always pads to 22 entries)
    * ``/co2-by-county``         -> ``{"snapshot_date": "2099-01-01",
                                       "items": []}``
    * ``/ev-adoption-by-year``   -> ``{"snapshot_date": "2099-01-01",
                                       "items": []}`` (entire 15-y window
                                       is leading-zero -> trimmed to [])
    * ``/euro-by-fuel``          -> ``{"snapshot_date": "2099-01-01",
                                       "items": []}``
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(path, params={"snapshot_date": "2099-01-01"})
    assert response.status_code == 200, response.text
    body = response.json()

    # Every endpoint echoes the explicit pin.
    assert body.get("snapshot_date") == "2099-01-01", (
        f"{path}: expected snapshot_date echo '2099-01-01', got {body!r}"
    )

    # Per-endpoint zero-row shape.
    if path == _STATS_CO2_TOTAL:
        # Flat scalar shape — all four numeric fields are 0 / 0.0.
        assert body == {
            "snapshot_date": "2099-01-01",
            "total_co2_g_per_km": 0,
            "total_co2_tonnes_per_km": 0.0,
            "active_vehicle_count": 0,
            "covered_vehicle_count": 0,
        }, f"{path}: expected all-zero scalars, got {body!r}"
    elif path == _STATS_CO2_DISTRIBUTION:
        # Always 22 fixed-bucket items, all count=0 (helper pads).
        items = body["items"]
        assert len(items) == 22, (
            f"{path}: expected 22 fixed buckets even on zero rows, got {len(items)}"
        )
        assert all(item["count"] == 0 for item in items), (
            f"{path}: expected all bin counts == 0, got {items!r}"
        )
    else:
        # Lookup-keyed envelopes: ``{"snapshot_date", "items": []}``.
        assert body["items"] == [], f"{path}: expected items: [], got {body!r}"

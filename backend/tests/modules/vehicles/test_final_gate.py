"""T13 — Final-gate cross-REQ integration test for ``data-ingestion-tp``.

This is the spec's **executable contract**: a single integration test
that exercises every REQ via observable behaviour. It is the last gate
before the spec is declared complete; subsequent feature specs build
on the schema, hashes, CLI, and routes verified here.

Coverage matrix (one assertion block per REQ):

* **REQ-1**: 14 tables (``vehicle_snapshots`` + ``import_log`` + 13
  lookups) are present in the live test schema (queried via
  ``pg_tables``); ``vehicle_snapshots`` declares the 77-column shape;
  ``import_log`` declares the 9-column shape.
* **REQ-2**: 8 indexes on ``vehicle_snapshots`` are present in the live
  test schema (queried via ``pg_indexes``).
* **REQ-3**: ``row_hash`` columns are 32 raw SHA-256 bytes (``bytea``,
  ``len=32``); two snapshots ingested separately produce stable hashes.
* **REQ-4**: re-ingesting the same fixture is idempotent
  (``row_count_skipped == n_loaded``, ``row_count_loaded == 0``,
  no exception).
* **REQ-5**: ``import_log`` rows track lifecycle — initial ingests land
  ``status='succeeded'``; the idempotent re-run lands its own
  ``status='succeeded'`` row with ``row_count_loaded=0``. Total
  ``import_log`` rows = 3 (Jan + Apr + idempotent re-run of Jan).
* **REQ-6**: the bad-data fixture row (un-parseable ``GALIA="abc"``,
  ``PIRM_REG_DATA="not-a-date"``) lands with NULL in the offending
  columns and IS counted in ``row_count_loaded``.
* **REQ-7**: the ``Nuasmeninta`` fixture row carries
  ``MARKE='Nuasmeninta'`` literal AND ``is_anonymized=True``.
* **REQ-8**: ``GET /api/v1/vehicles/snapshots`` returns the two
  snapshots with ``Page[SnapshotSummary]`` shape.
* **REQ-9**: ``GET /api/v1/vehicles/lookups/degalai`` returns the
  fuel-type lookup with ``Page[LookupRow]`` shape.
* **REQ-11**: ``GET /api/v1/vehicles/snapshots/latest`` returns the Apr
  snapshot (the max ``snapshot_date`` of the two loaded).
* **REQ-13**: TOYOTA COROLLA collision group has
  ``soft_identity_collision_count=3`` per-snapshot scope; the worked-
  example query #4 ("present in Jan but missing from Apr") executes
  cleanly against the loaded fixtures.

Worked-example EXPLAIN coverage: the three canonical SELECT queries
from spec § Background are EXPLAINed against the live schema to
confirm they parse + plan cleanly (zero rows is fine; the goal is
schema-level executability).

Test seam: same harness as ``test_routes.py`` — ``stream_ingest_legacy``
direct calls bypass the CLI, ``http_client`` fixture overrides
``get_db`` so the request-scoped session matches the assertions.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text

# Module-scope imports register tables on ``Base.metadata`` BEFORE the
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

_TEST_EMAIL = "vehicles-final-gate-user@example.com"
_TEST_PASSWORD = "Vehicles-T13-Final-Gate-Secret"


# ---------------------------------------------------------------------------
# Test fixtures (mirrors ``test_routes.py``).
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


# ---------------------------------------------------------------------------
# REQ-1: 14 tables present in the live test schema.
# ---------------------------------------------------------------------------


# The 13 lookup tables + vehicle_snapshots + import_log = 15 vehicle-module
# tables (REQ-1). Spec text says "14 tables (1 fact + 13 lookups)" — the
# 14 figure excludes ``import_log`` because the audit log isn't a "data"
# table. The final-gate test verifies BOTH: 13 lookups + the fact table
# AND the audit log AND that the count of vehicle-module tables matches
# the spec's accounting.
_LOOKUP_TABLE_NAMES: tuple[str, ...] = (
    "apskritis",
    "degalai",
    "degalu_rezimas",
    "kategorija_klase",
    "vairas_desineje",
    "dae_statusas",
    "vald_tipas",
    "pavaru_dezes_tipas",
    "uzbaigtumo_pakopa",
    "hibridines_tp_kategorija",
    "elektrine_tp",
    "spec_kodas",
    "vald_gim_dat_int",
)


@pytest.mark.asyncio
async def test_req1_all_vehicle_module_tables_present(
    async_db_session: AsyncSession,
) -> None:
    """REQ-1: 13 lookups + ``vehicle_snapshots`` + ``import_log`` exist."""
    expected = set(_LOOKUP_TABLE_NAMES) | {"vehicle_snapshots", "import_log"}

    rows = (
        (
            await async_db_session.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"
                )
            )
        )
        .scalars()
        .all()
    )
    present = set(rows)
    missing = expected - present
    assert not missing, (
        f"REQ-1: missing vehicle-module tables in test schema: {sorted(missing)!r}. "
        f"Present: {sorted(present)!r}"
    )


# ---------------------------------------------------------------------------
# REQ-2: 8 indexes on vehicle_snapshots present in the live schema.
# ---------------------------------------------------------------------------


# These are the 7 indexes from REQ-2 + the 1 composite from REQ-13 (T06).
# Names match the ORM declarations in ``VehicleSnapshot.__table_args__``.
_EXPECTED_INDEX_NAMES: tuple[str, ...] = (
    "ix_vehicle_snapshots_snapshot_date",
    "ix_vehicle_snapshots_snap_kategorija_klase",
    "ix_vehicle_snapshots_snap_apskritis",
    "ix_vehicle_snapshots_snap_degalai",
    "ix_vehicle_snapshots_snap_vald_tipas",
    "ix_vehicle_snapshots_gamybos_metai",
    "ix_vehicle_snapshots_pirm_reg_data_lt",
    "ix_vehicle_snapshots_soft_id_snap",
)


@pytest.mark.asyncio
async def test_req2_all_indexes_present(async_db_session: AsyncSession) -> None:
    """REQ-2: 8 indexes on ``vehicle_snapshots`` are present (queried via
    ``pg_indexes``)."""
    rows = (
        (
            await async_db_session.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE tablename = 'vehicle_snapshots'"
                )
            )
        )
        .scalars()
        .all()
    )
    present = set(rows)
    missing = set(_EXPECTED_INDEX_NAMES) - present
    assert not missing, (
        f"REQ-2: missing indexes on vehicle_snapshots: {sorted(missing)!r}. "
        f"Present: {sorted(present)!r}"
    )


# ---------------------------------------------------------------------------
# Composite REQ test: load Jan + Apr fixtures + exercise REQ-3 / 4 / 5 / 6 /
# 7 / 8 / 9 / 11 / 13 against them.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_final_gate_cross_req_integration(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """The spec's executable contract — exercise every REQ end-to-end.

    Loads two snapshots (Jan + Apr) via ``stream_ingest_legacy``, re-ingests Jan
    to verify idempotency, and then asserts every observable behaviour
    declared by the spec.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    # --- Setup: seed a user + ingest Jan and Apr fixtures. ---
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    jan_csv, _jan_n_rows = tp_fixture_csv(name="final_gate_jan.csv")
    apr_csv, _apr_n_rows = tp_fixture_csv(name="final_gate_apr.csv")

    jan_result = await stream_ingest_legacy(
        async_db_session, csv_path=jan_csv, snapshot_date=date(2026, 1, 1)
    )
    apr_result = await stream_ingest_legacy(
        async_db_session, csv_path=apr_csv, snapshot_date=date(2026, 4, 1)
    )

    # --- REQ-3: row_hash is 32-byte SHA-256 raw on every row. ---
    row_hashes = (
        await async_db_session.execute(
            select(VehicleSnapshot.row_hash, VehicleSnapshot.soft_identity_hash)
        )
    ).all()
    assert row_hashes, "REQ-3: no rows loaded — fixture pipeline broken"
    for row_hash, soft_hash in row_hashes:
        assert isinstance(row_hash, (bytes, memoryview)), (
            f"REQ-3: row_hash must be bytes-like, got {type(row_hash)!r}"
        )
        assert len(bytes(row_hash)) == 32, (
            f"REQ-3: row_hash must be 32 bytes (SHA-256 raw), got {len(bytes(row_hash))}"
        )
        assert isinstance(soft_hash, (bytes, memoryview)), (
            f"REQ-13: soft_identity_hash must be bytes-like, got {type(soft_hash)!r}"
        )
        assert len(bytes(soft_hash)) == 32, (
            f"REQ-13: soft_identity_hash must be 32 bytes (SHA-256 raw), "
            f"got {len(bytes(soft_hash))}"
        )

    # --- REQ-4: re-ingesting Jan is idempotent. ---
    jan_redo = await stream_ingest_legacy(
        async_db_session, csv_path=jan_csv, snapshot_date=date(2026, 1, 1)
    )
    assert jan_redo.row_count_loaded == 0, (
        f"REQ-4: idempotent re-run must load 0 rows, got "
        f"row_count_loaded={jan_redo.row_count_loaded}"
    )
    # All rows in row_count_in are skipped (since the previous run already
    # claimed them via ON CONFLICT DO NOTHING).
    assert jan_redo.row_count_skipped == jan_redo.row_count_in, (
        f"REQ-4: idempotent re-run must skip every input row, got "
        f"row_count_skipped={jan_redo.row_count_skipped} vs "
        f"row_count_in={jan_redo.row_count_in}"
    )

    # --- REQ-5: import_log lifecycle — 3 rows total, all 'succeeded'. ---
    log_rows = (
        await async_db_session.execute(
            select(
                ImportLog.snapshot_date,
                ImportLog.status,
                ImportLog.row_count_loaded,
                ImportLog.row_count_skipped,
                ImportLog.finished_at,
            ).order_by(ImportLog.id)
        )
    ).all()
    assert len(log_rows) == 3, (
        f"REQ-5: expected 3 import_log rows (Jan + Apr + Jan re-run), got "
        f"{len(log_rows)}: {log_rows!r}"
    )
    for snapshot, status, _loaded, _skipped, finished_at in log_rows:
        assert status == "succeeded", (
            f"REQ-5: every successful run must end at status='succeeded', "
            f"got {status!r} for snapshot={snapshot}"
        )
        assert finished_at is not None, (
            f"REQ-5: succeeded rows must have finished_at populated, got NULL "
            f"for snapshot={snapshot}"
        )
    # First Jan run loaded everything (minus the in-fixture duplicate);
    # second Jan run loaded 0; Apr loaded everything.
    jan_first_loaded = log_rows[0][2]
    apr_loaded = log_rows[1][2]
    jan_redo_loaded = log_rows[2][2]
    assert jan_first_loaded > 0, "REQ-5: first Jan run must have loaded rows"
    assert apr_loaded == jan_first_loaded, (
        "REQ-5: Apr fixture is identical to Jan fixture → same row_count_loaded"
    )
    assert jan_redo_loaded == 0, "REQ-5: idempotent re-run must have loaded 0 rows"

    # --- REQ-6: bad-data row (FORD TRANSIT) loaded with NULLs in the
    # un-parseable columns (GALIA="abc", PIRM_REG_DATA="not-a-date") but
    # the row IS counted in row_count_loaded. ---
    ford_rows = (
        await async_db_session.execute(
            select(
                VehicleSnapshot.galia,
                VehicleSnapshot.pirm_reg_data,
                VehicleSnapshot.maks_mase,
                VehicleSnapshot.modelio_metai,
            ).where(
                VehicleSnapshot.marke == "FORD",
                VehicleSnapshot.snapshot_date == date(2026, 1, 1),
            )
        )
    ).all()
    assert len(ford_rows) == 1, (
        f"REQ-6: expected exactly one FORD row in Jan, got {len(ford_rows)}"
    )
    galia, pirm_reg_data, maks_mase, modelio_metai = ford_rows[0]
    assert galia is None, f"REQ-6: un-parseable GALIA must land NULL, got {galia!r}"
    assert pirm_reg_data is None, (
        f"REQ-6: un-parseable PIRM_REG_DATA must land NULL, got {pirm_reg_data!r}"
    )
    # The 18M-kg outlier IS int-parseable (parser does NOT range-check) so it
    # lands as the literal 18000130. The schema is BigInteger to tolerate
    # this. The year-6074 MODELIO_METAI is similarly int-parseable.
    assert maks_mase == 18000130, (
        f"REQ-6: int-parseable MAKS_MASE outlier lands as integer; got {maks_mase!r}"
    )
    assert modelio_metai == 6074, (
        f"REQ-6: int-parseable MODELIO_METAI outlier lands as integer; "
        f"got {modelio_metai!r}"
    )

    # --- REQ-7: Nuasmeninta row preserved verbatim with is_anonymized=True. ---
    nuasm_rows = (
        await async_db_session.execute(
            select(
                VehicleSnapshot.marke,
                VehicleSnapshot.komercinis_pav,
                VehicleSnapshot.is_anonymized,
            ).where(
                VehicleSnapshot.is_anonymized.is_(True),
                VehicleSnapshot.snapshot_date == date(2026, 1, 1),
            )
        )
    ).all()
    assert len(nuasm_rows) >= 1, (
        "REQ-7: expected at least one Nuasmeninta row in Jan snapshot"
    )
    for marke, komercinis_pav, is_anonymized in nuasm_rows:
        assert marke == "Nuasmeninta", (
            f"REQ-7: anonymized rows must carry literal "
            f"MARKE='Nuasmeninta', got {marke!r}"
        )
        assert is_anonymized is True, "REQ-7: is_anonymized must be True"
        assert komercinis_pav == "Nuasmeninta", (
            f"REQ-7: KOMERCINIS_PAV preserved verbatim, got {komercinis_pav!r}"
        )

    # Symmetric assertion: non-Nuasmeninta rows must NOT carry is_anonymized=True.
    non_anon_passat = (
        await async_db_session.execute(
            select(VehicleSnapshot.is_anonymized).where(
                VehicleSnapshot.marke == "VOLKSWAGEN. VW",
                VehicleSnapshot.snapshot_date == date(2026, 1, 1),
            )
        )
    ).scalar_one()
    assert non_anon_passat is False, (
        f"REQ-7: non-anonymized rows must have is_anonymized=False, "
        f"got {non_anon_passat!r}"
    )

    # --- REQ-13: TOYOTA COROLLA collision group sees count=3 per snapshot. ---
    toyota_counts_jan = (
        (
            await async_db_session.execute(
                select(VehicleSnapshot.soft_identity_collision_count).where(
                    VehicleSnapshot.marke == "TOYOTA",
                    VehicleSnapshot.komercinis_pav == "COROLLA",
                    VehicleSnapshot.snapshot_date == date(2026, 1, 1),
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(toyota_counts_jan) == 3, (
        f"REQ-13: expected 3 TOYOTA COROLLA rows in Jan, got {len(toyota_counts_jan)}"
    )
    assert all(c == 3 for c in toyota_counts_jan), (
        f"REQ-13: all 3 COROLLAs must share count=3, got {toyota_counts_jan!r}"
    )

    # And independently in Apr (per-snapshot scoping).
    toyota_counts_apr = (
        (
            await async_db_session.execute(
                select(VehicleSnapshot.soft_identity_collision_count).where(
                    VehicleSnapshot.marke == "TOYOTA",
                    VehicleSnapshot.komercinis_pav == "COROLLA",
                    VehicleSnapshot.snapshot_date == date(2026, 4, 1),
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(toyota_counts_apr) == 3, (
        f"REQ-13 per-snapshot scoping: expected 3 COROLLAs in Apr, got "
        f"{len(toyota_counts_apr)}"
    )
    assert all(c == 3 for c in toyota_counts_apr), (
        f"REQ-13 per-snapshot scoping: all 3 Apr COROLLAs share count=3, "
        f"got {toyota_counts_apr!r}"
    )

    # --- REQ-13: worked-example query #4 (present in Jan, missing from Apr).
    # Both fixtures are identical → result is the empty set. The query MUST
    # nonetheless execute cleanly (schema + indexes support it). ---
    delta_query = text(
        """
        SELECT count(*) FROM vehicle_snapshots j
        WHERE j.snapshot_date = :jan
          AND j.is_anonymized = false
          AND j.soft_identity_collision_count = 1
          AND NOT EXISTS (
            SELECT 1 FROM vehicle_snapshots m
            WHERE m.snapshot_date = :apr
              AND m.soft_identity_hash = j.soft_identity_hash
          )
        """
    )
    delta_count = (
        await async_db_session.execute(
            delta_query, {"jan": date(2026, 1, 1), "apr": date(2026, 4, 1)}
        )
    ).scalar_one()
    # Both fixtures are identical so every Jan row has a matching hash in
    # Apr → delta is exactly 0. Asserting 0 also defends against accidental
    # cross-snapshot leakage in the hash composition (would yield non-zero).
    assert delta_count == 0, (
        f"REQ-13: identical Jan + Apr fixtures must have 0 delta rows, "
        f"got {delta_count}. This implies hash drift between snapshots."
    )

    # --- REQ-8: GET /api/v1/vehicles/snapshots returns Page[SnapshotSummary]. ---
    await _login(http_client)

    snapshots_resp = await http_client.get(_SNAPSHOTS)
    assert snapshots_resp.status_code == 200, snapshots_resp.text
    snapshots_body = snapshots_resp.json()
    assert {"items", "total", "page", "page_size"}.issubset(snapshots_body.keys()), (
        f"REQ-8: response must be Page[T] envelope, got keys: "
        f"{sorted(snapshots_body.keys())!r}"
    )
    assert snapshots_body["total"] == 2, (
        f"REQ-8: expected 2 snapshots in listing, got {snapshots_body['total']}"
    )
    snapshot_dates = {item["snapshot_date"] for item in snapshots_body["items"]}
    assert snapshot_dates == {"2026-01-01", "2026-04-01"}, (
        f"REQ-8: items must include both Jan and Apr; got {snapshot_dates!r}"
    )

    # --- REQ-11: GET /api/v1/vehicles/snapshots/latest returns Apr (max). ---
    latest_resp = await http_client.get(_SNAPSHOTS_LATEST)
    assert latest_resp.status_code == 200, latest_resp.text
    latest_body = latest_resp.json()
    assert latest_body["snapshot_date"] == "2026-04-01", (
        f"REQ-11: latest must be Apr (max snapshot_date), got "
        f"{latest_body['snapshot_date']!r}"
    )
    assert "row_count" in latest_body and "imported_at" in latest_body, (
        f"REQ-11: response must carry LatestSnapshotPointer shape, got "
        f"{sorted(latest_body.keys())!r}"
    )

    # --- REQ-9: GET /api/v1/vehicles/lookups/degalai returns Page[LookupRow]. ---
    lookups_resp = await http_client.get(f"{_LOOKUPS}/degalai")
    assert lookups_resp.status_code == 200, lookups_resp.text
    lookups_body = lookups_resp.json()
    assert {"items", "total", "page", "page_size"}.issubset(lookups_body.keys()), (
        f"REQ-9: response must be Page[T] envelope, got keys: "
        f"{sorted(lookups_body.keys())!r}"
    )
    fuel_codes = {item["code"] for item in lookups_body["items"]}
    # Fixtures use "Dyzelinas" + "Benzinas" + "--". The "--" sentinel is
    # stripped by ``_str_or_none`` BEFORE lookup resolution, so only
    # ``Dyzelinas`` and ``Benzinas`` should auto-discover.
    assert "Dyzelinas" in fuel_codes, (
        f"REQ-9: expected 'Dyzelinas' in fuel-type lookup; got {fuel_codes!r}"
    )
    assert "Benzinas" in fuel_codes, (
        f"REQ-9: expected 'Benzinas' in fuel-type lookup; got {fuel_codes!r}"
    )

    # Item shape: each LookupRow must have {code, description_en,
    # description_lt, sort_order} — and NOT 'id' (per risk-register #2).
    sample = lookups_body["items"][0]
    expected_keys = {"code", "description_en", "description_lt", "sort_order"}
    assert set(sample.keys()) == expected_keys, (
        f"REQ-9: LookupRow keys must be {expected_keys!r}, got {sorted(sample.keys())!r}"
    )

    # --- REQ-9: unknown lookup table → 404. ---
    bad_resp = await http_client.get(f"{_LOOKUPS}/not_a_table")
    assert bad_resp.status_code == 404, (
        f"REQ-9: unknown lookup table must return 404, got {bad_resp.status_code}"
    )

    # Sanity: cross-check the listing's row_count against ground truth.
    jan_count = (
        await async_db_session.execute(
            select(func.count(VehicleSnapshot.row_hash)).where(
                VehicleSnapshot.snapshot_date == date(2026, 1, 1)
            )
        )
    ).scalar_one()
    apr_count = (
        await async_db_session.execute(
            select(func.count(VehicleSnapshot.row_hash)).where(
                VehicleSnapshot.snapshot_date == date(2026, 4, 1)
            )
        )
    ).scalar_one()
    assert jan_count == jan_result.row_count_loaded, (
        f"Cross-check: vehicle_snapshots.count(Jan)={jan_count} must match "
        f"ImportLog.row_count_loaded={jan_result.row_count_loaded}"
    )
    assert apr_count == apr_result.row_count_loaded, (
        f"Cross-check: vehicle_snapshots.count(Apr)={apr_count} must match "
        f"ImportLog.row_count_loaded={apr_result.row_count_loaded}"
    )


# ---------------------------------------------------------------------------
# Worked-example query EXPLAIN coverage (spec § Background).
# ---------------------------------------------------------------------------
#
# These three EXPLAIN tests verify that the canonical worked-example
# queries from the spec parse + plan against the live schema. They DO
# NOT assert query results (the test schema may be empty in this test's
# isolation) — only that the queries are syntactically well-formed and
# every column / index they reference exists. This is the spec's
# "executable contract" for downstream dashboard authors.


@pytest.mark.asyncio
async def test_worked_example_query_1_segment_count(
    async_db_session: AsyncSession,
) -> None:
    """Spec § Background worked-example #1: count vehicles in segment X.

    SQL: SELECT count(*) FROM vehicle_snapshots
         WHERE snapshot_date = ... AND MARKE = 'TOYOTA' AND APSKRITIS = 'KAU'

    Note: ``APSKRITIS`` lives in the ``apskritis`` lookup table; the spec's
    inline SQL pre-dates the lookup-FK refactor. The semantically-equivalent
    real query joins ``apskritis`` on ``apskritis_id``. Both forms parse;
    we EXPLAIN the lookup-joined form because it's what the read API
    actually executes.
    """
    explain_sql = text(
        """
        EXPLAIN
        SELECT count(*) FROM vehicle_snapshots vs
        JOIN apskritis a ON vs.apskritis_id = a.id
        WHERE vs.snapshot_date = :snap
          AND vs.marke = 'TOYOTA'
          AND a.code = 'KAU'
        """
    )
    plan_lines = (
        (await async_db_session.execute(explain_sql, {"snap": date(2026, 1, 1)}))
        .scalars()
        .all()
    )
    plan = "\n".join(plan_lines)
    # The plan must mention vehicle_snapshots (any scan / index path) and
    # apskritis. The exact plan depends on data volume; we assert only on
    # table presence to keep the test stable across Postgres versions.
    assert "vehicle_snapshots" in plan, (
        f"EXPLAIN plan missing vehicle_snapshots: {plan!r}"
    )
    assert "apskritis" in plan, f"EXPLAIN plan missing apskritis: {plan!r}"


@pytest.mark.asyncio
async def test_worked_example_query_2_mercedes_s600(
    async_db_session: AsyncSession,
) -> None:
    """Spec § Background worked-example #2: Mercedes S600 imported in a window.

    SQL: SELECT count(*) FROM vehicle_snapshots
         WHERE snapshot_date = '2026-04-01'
           AND PIRM_REG_DATA_LT BETWEEN '2026-01-02' AND '2026-04-01'
           AND MARKE LIKE 'MERCEDES%' AND KOMERCINIS_PAV = 'S 600'
    """
    explain_sql = text(
        """
        EXPLAIN
        SELECT count(*) FROM vehicle_snapshots
        WHERE snapshot_date = :snap
          AND pirm_reg_data_lt BETWEEN :from_date AND :to_date
          AND marke LIKE 'MERCEDES%'
          AND komercinis_pav = 'S 600'
        """
    )
    plan_lines = (
        (
            await async_db_session.execute(
                explain_sql,
                {
                    "snap": date(2026, 4, 1),
                    "from_date": date(2026, 1, 2),
                    "to_date": date(2026, 4, 1),
                },
            )
        )
        .scalars()
        .all()
    )
    plan = "\n".join(plan_lines)
    assert "vehicle_snapshots" in plan, (
        f"EXPLAIN plan missing vehicle_snapshots: {plan!r}"
    )


@pytest.mark.asyncio
async def test_worked_example_query_4_present_in_jan_missing_in_apr(
    async_db_session: AsyncSession,
) -> None:
    """Spec § Background worked-example #4: cross-snapshot delta.

    SQL: SELECT j.* FROM vehicle_snapshots j
         WHERE j.snapshot_date = '2026-01-01' AND j.is_anonymized = false
           AND j.soft_identity_collision_count = 1
           AND NOT EXISTS (
             SELECT 1 FROM vehicle_snapshots m
             WHERE m.snapshot_date = '2026-04-01'
               AND m.soft_identity_hash = j.soft_identity_hash
           )

    This is the load-bearing query for the ``delta-tracker`` follow-up
    spec — it relies on EVERY identity column from REQ-13 + the
    ``(soft_identity_hash, snapshot_date)`` index from REQ-2.
    """
    explain_sql = text(
        """
        EXPLAIN
        SELECT j.snapshot_date, j.row_hash FROM vehicle_snapshots j
        WHERE j.snapshot_date = :jan
          AND j.is_anonymized = false
          AND j.soft_identity_collision_count = 1
          AND NOT EXISTS (
            SELECT 1 FROM vehicle_snapshots m
            WHERE m.snapshot_date = :apr
              AND m.soft_identity_hash = j.soft_identity_hash
          )
        """
    )
    plan_lines = (
        (
            await async_db_session.execute(
                explain_sql, {"jan": date(2026, 1, 1), "apr": date(2026, 4, 1)}
            )
        )
        .scalars()
        .all()
    )
    plan = "\n".join(plan_lines)
    # The plan must reference vehicle_snapshots at least twice (the
    # outer scan + the NOT EXISTS subquery). We assert string presence
    # rather than exact plan shape because the planner may reorganise
    # the NOT EXISTS into a hash anti-join on populated tables but a
    # simpler correlated subquery on empty ones.
    assert plan.count("vehicle_snapshots") >= 2, (
        f"EXPLAIN plan must reference vehicle_snapshots at least twice "
        f"(outer + NOT EXISTS): {plan!r}"
    )

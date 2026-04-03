"""T05 — Integration tests for the vehicles CLI ``ingest`` command.

Coverage matrix (REQ-3, REQ-4, REQ-5, REQ-6, REQ-7):

* **Happy path**: invoke the Typer CLI via ``CliRunner`` against the
  testcontainer Postgres, route the CLI's ``_SESSION_FACTORY`` seam to
  the test session. Assert the snapshot row count, the ``import_log``
  row at ``status='succeeded'`` with correct counters, and that all 13
  lookup tables auto-populated.
* **Idempotency (REQ-4)**: a second invocation against the same fixture
  reports ``row_count_skipped == row_count_in`` and
  ``row_count_loaded == 0``. Exit code 0; no exception raised.
* **import_log lifecycle (REQ-5)**: a forced exception path lands the
  log row at ``status='failed'`` with ``error_summary`` populated.
* **REQ-6**: the bad-data row is loaded with ``NULL`` in the
  un-parseable typed columns (``galia``, ``pirm_reg_data``) but with
  the un-affected fields preserved; the row IS counted in
  ``row_count_loaded``.
* **REQ-7**: the ``Nuasmeninta`` row's ``MARKE`` is the literal string
  ``"Nuasmeninta"``; ``is_anonymized = True`` on that row only.
* **Lookup auto-discover**: each of the 13 lookup tables has rows after
  the run, and a second run does NOT duplicate them.

Test seam: the CLI exposes ``_SESSION_FACTORY`` (a zero-arg
async-context-manager factory) which defaults to ``app.core.db.async_session``
in production. We override it with a factory that yields the test's
``async_db_session`` so the CLI's transactions land in the test schema
and rollback at teardown.

Async coroutine direct-invocation (mirroring the auth CLI test pattern):
the happy-path / idempotency / failure-path tests invoke the CLI's async
helper ``_stream_and_log`` directly rather than via ``CliRunner.invoke``
because ``CliRunner`` spawns a fresh thread + event loop per call, which
breaks the testcontainer asyncpg pool. The ``--help`` / argv-parse
shape is exercised separately via ``CliRunner`` since that path doesn't
touch the DB.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import func, select
from typer.testing import CliRunner

# Module-scope imports so Base.metadata is populated before
# ``async_test_engine`` runs ``create_all``.
from app.modules.auth.models import SessionToken, User  # noqa: F401
from app.modules.vehicles.models import (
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


_ALL_LOOKUP_MODELS = (
    Apskritis,
    Degalai,
    DeguluRezimas,
    KategorijaKlase,
    VairasDesineje,
    DaeStatusas,
    ValdTipas,
    PavaruDezesTipas,
    UzbaigtumoPakopa,
    HibridinesTpKategorija,
    ElektrineTp,
    SpecKodas,
    ValdGimDatInt,
)


def _session_factory_for(async_db_session: AsyncSession):
    """Return a zero-arg async-context-manager factory wrapping the test
    session so the CLI's ``async with session_factory() as session`` block
    yields the same test-bound session.
    """
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    return _factory


# ---------------------------------------------------------------------------
# CLI shape / argv-parsing tests (no DB).
# ---------------------------------------------------------------------------


def test_cli_help_lists_ingest_subcommand() -> None:
    """``python -m app.modules.vehicles.cli --help`` shows the ``ingest``
    subcommand with ``--csv`` and ``--snapshot-date`` options."""
    from app.modules.vehicles import cli as cli_module

    runner = CliRunner()
    result = runner.invoke(cli_module.app, ["--help"])
    assert result.exit_code == 0, result.output
    assert "ingest" in result.output


def test_cli_ingest_help_lists_options() -> None:
    """``ingest --help`` advertises the two required options."""
    from app.modules.vehicles import cli as cli_module

    runner = CliRunner()
    result = runner.invoke(cli_module.app, ["ingest", "--help"])
    assert result.exit_code == 0, result.output
    assert "--csv" in result.output
    assert "--snapshot-date" in result.output


# ---------------------------------------------------------------------------
# Happy-path / idempotency / lookup auto-discover (REQ-3, REQ-4, REQ-7).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_ingest_legacy_happy_path_loads_all_rows(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-3 / REQ-7: ingest the fixture and assert the snapshot is loaded."""
    from app.modules.vehicles import cli as cli_module
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, n_rows = tp_fixture_csv()
    cli_module._SESSION_FACTORY = _session_factory_for(async_db_session)

    snapshot_date = date(2026, 1, 1)
    result = await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # Two of the fixture rows are intentional duplicates (rows 1+2 — the
    # canonical Passat appears twice to exercise REQ-4 ON CONFLICT). So
    # row_count_in == n_rows but row_count_loaded == n_rows - 1.
    assert result.row_count_in == n_rows
    assert result.row_count_loaded == n_rows - 1
    assert result.row_count_skipped == 1

    # Snapshot rows in DB.
    stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )
    actual_count = (await async_db_session.execute(stmt)).scalar_one()
    assert actual_count == n_rows - 1


@pytest.mark.asyncio
async def test_stream_ingest_legacy_writes_succeeded_import_log(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-5: import_log row exists with status='succeeded' and counters."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, n_rows = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)

    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    log_rows = (
        (
            await async_db_session.execute(
                select(ImportLog).where(ImportLog.snapshot_date == snapshot_date)
            )
        )
        .scalars()
        .all()
    )
    assert len(log_rows) == 1
    log = log_rows[0]
    assert log.status == "succeeded"
    assert log.row_count_in == n_rows
    assert log.row_count_loaded == n_rows - 1
    assert log.row_count_skipped == 1
    assert log.finished_at is not None
    assert log.started_at is not None
    assert log.error_summary is None
    assert str(csv_path) == log.source_file_path


@pytest.mark.asyncio
async def test_stream_ingest_legacy_idempotent_on_second_run(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-4: a second ingest reports row_count_skipped == row_count_in."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, n_rows = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)

    first = await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )
    second = await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # First run loads (n_rows - 1) due to the in-fixture duplicate.
    assert first.row_count_loaded == n_rows - 1
    # Second run skips ALL rows (every row already present).
    assert second.row_count_loaded == 0
    assert second.row_count_skipped == n_rows
    assert second.row_count_in == n_rows

    # Snapshot count is unchanged (no duplicates inserted).
    stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )
    count = (await async_db_session.execute(stmt)).scalar_one()
    assert count == n_rows - 1


@pytest.mark.asyncio
async def test_stream_ingest_legacy_populates_all_lookup_tables(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-3: each of the 13 lookup tables has rows after the run."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )

    for model in _ALL_LOOKUP_MODELS:
        stmt = select(func.count()).select_from(model)
        count = (await async_db_session.execute(stmt)).scalar_one()
        assert count > 0, f"lookup table {model.__tablename__} is empty after ingest"


@pytest.mark.asyncio
async def test_stream_ingest_legacy_does_not_duplicate_lookup_rows_on_rerun(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """A second ingest does NOT duplicate lookup rows (REQ-3 cache + ON CONFLICT)."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)

    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )
    counts_after_first = {}
    for model in _ALL_LOOKUP_MODELS:
        stmt = select(func.count()).select_from(model)
        counts_after_first[model.__tablename__] = (
            await async_db_session.execute(stmt)
        ).scalar_one()

    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    for model in _ALL_LOOKUP_MODELS:
        stmt = select(func.count()).select_from(model)
        count_after_second = (await async_db_session.execute(stmt)).scalar_one()
        assert count_after_second == counts_after_first[model.__tablename__], (
            f"{model.__tablename__}: {counts_after_first[model.__tablename__]} → "
            f"{count_after_second} (duplicates created on re-run)"
        )


@pytest.mark.asyncio
async def test_stream_ingest_legacy_apskritis_has_expected_codes(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-3 lookup auto-discover: ``apskritis`` has the codes from the fixture."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=date(2026, 1, 1)
    )

    codes = (await async_db_session.execute(select(Apskritis.code))).scalars().all()
    assert "VIL" in codes
    assert "KAU" in codes
    # SIA appears in row 9 of the fixture; KLA in row 13.
    assert "SIA" in codes
    assert "KLA" in codes


# ---------------------------------------------------------------------------
# REQ-6: bad-data tolerance.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_ingest_legacy_nullifies_unparseable_columns(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-6: un-parseable int/date land as NULL; row is still inserted."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # The bad-data fixture row has MARKE=FORD with the un-parseable values.
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "FORD",
    )
    rows = (await async_db_session.execute(stmt)).scalars().all()
    assert len(rows) == 1
    row = rows[0]

    # Un-parseable typed columns are NULL.
    assert row.galia is None  # GALIA = "abc" — un-parseable int
    assert row.pirm_reg_data is None  # = "not-a-date" — un-parseable date

    # The 18M-kg outlier IS parseable as int; the parser does NOT range-check.
    # Verifies the documented behaviour from spec § "Pre-resolved decisions" #1
    # (parsers null out only on TYPE failures, not on range outliers).
    assert row.maks_mase == 18000130
    assert row.modelio_metai == 6074

    # Un-affected fields retain their values.
    assert row.komercinis_pav == "TRANSIT"
    assert row.pirm_reg_data_lt == date(2020, 3, 15)


# ---------------------------------------------------------------------------
# REQ-7: Nuasmeninta pass-through + is_anonymized derivation.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_ingest_legacy_marks_anonymized_rows(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-7 + REQ-13: ``MARKE = 'Nuasmeninta'`` rows have is_anonymized=True
    and the literal string is stored verbatim."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # Anonymized row.
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "Nuasmeninta",
    )
    rows = (await async_db_session.execute(stmt)).scalars().all()
    assert len(rows) == 1
    assert rows[0].marke == "Nuasmeninta"
    assert rows[0].is_anonymized is True

    # Non-anonymized rows have is_anonymized=False.
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "VOLKSWAGEN. VW",
    )
    vw_rows = (await async_db_session.execute(stmt)).scalars().all()
    assert len(vw_rows) == 1
    assert vw_rows[0].is_anonymized is False


# ---------------------------------------------------------------------------
# Derived columns + identity columns shape.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_ingest_legacy_computes_derived_columns(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-3 / REQ-1: the 3 derived columns are populated per row."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # The Passat: GAMYBOS_METAI=2016, snapshot 2026-01-01, PIRM_REG_DATA
    # 2016-01-18, PIRM_REG_DATA_LT 2024-11-18 → vehicle_age_years=10,
    # imported_as_used=True (PIRM_REG_DATA < PIRM_REG_DATA_LT).
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "VOLKSWAGEN. VW",
    )
    row = (await async_db_session.execute(stmt)).scalars().one()
    assert row.vehicle_age_years == 10
    assert row.imported_as_used is True

    # Tesla row: PIRM_REG_DATA == PIRM_REG_DATA_LT → imported_as_used=False.
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "TESLA",
    )
    tesla = (await async_db_session.execute(stmt)).scalars().one()
    assert tesla.imported_as_used is False


@pytest.mark.asyncio
async def test_stream_ingest_legacy_populates_vehicle_age_years_source(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """vehicle-age-fallback REQ-4 (legacy ingest path).

    The legacy `stream_ingest_legacy` pipeline must populate
    ``vehicle_age_years_source`` per row, picking the right tier from the
    3-tier fallback hierarchy in ``compute_derived_columns``. Asserts
    coverage on all 3 source tiers via three fixture rows:

    * **tier 1 — gamybos_metai**: VW Passat row has ``GAMYBOS_METAI=2016``
      so the source is ``'gamybos_metai'`` and
      ``vehicle_age_years = 2026 - 2016 = 10``.
    * **tier 2 — pirm_reg_data**: INFINITI Q50 row has ``GAMYBOS_METAI=""``
      and ``PIRM_REG_DATA=2019-04-01`` so the source is ``'pirm_reg_data'``
      and ``vehicle_age_years = 2026 - 2019 = 7``.
    * **tier 3 — pirm_reg_data_lt**: JAGUAR XF row has ``GAMYBOS_METAI=""``
      and ``PIRM_REG_DATA=""`` and ``PIRM_REG_DATA_LT=2018-05-01`` so the
      source is ``'pirm_reg_data_lt'`` and
      ``vehicle_age_years = 2026 - 2018 = 8``.
    * **tier 4 — all sources NULL**: OPEL ASTRA row has none of the three
      sources populated, so source is ``None`` and ``vehicle_age_years``
      is also ``None`` (the residual ~0.5%-of-fleet that lands in the
      ``"unknown"`` age bucket).
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # tier 1 — gamybos_metai (production year wins).
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "VOLKSWAGEN. VW",
    )
    passat = (await async_db_session.execute(stmt)).scalars().one()
    assert passat.vehicle_age_years_source == "gamybos_metai"
    assert passat.vehicle_age_years == 10

    # tier 2 — pirm_reg_data (first registration anywhere).
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "INFINITI",
    )
    infiniti = (await async_db_session.execute(stmt)).scalars().one()
    assert infiniti.vehicle_age_years_source == "pirm_reg_data"
    assert infiniti.vehicle_age_years == 7

    # tier 3 — pirm_reg_data_lt (last-resort: first LT registration).
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "JAGUAR",
    )
    jaguar = (await async_db_session.execute(stmt)).scalars().one()
    assert jaguar.vehicle_age_years_source == "pirm_reg_data_lt"
    assert jaguar.vehicle_age_years == 8

    # tier 4 — all sources NULL → both age and source are NULL.
    stmt = select(VehicleSnapshot).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "OPEL",
    )
    opel = (await async_db_session.execute(stmt)).scalars().one()
    assert opel.vehicle_age_years_source is None
    assert opel.vehicle_age_years is None


@pytest.mark.asyncio
async def test_stream_ingest_legacy_populates_identity_columns(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-13: every row has soft_identity_hash + is_anonymized set; the
    collision_count is initialised (T06 corrects it)."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    rows = (
        (
            await async_db_session.execute(
                select(VehicleSnapshot).where(
                    VehicleSnapshot.snapshot_date == snapshot_date
                )
            )
        )
        .scalars()
        .all()
    )

    for row in rows:
        assert isinstance(row.soft_identity_hash, bytes)
        assert len(row.soft_identity_hash) == 32
        assert isinstance(row.row_hash, bytes)
        assert len(row.row_hash) == 32
        assert row.is_anonymized in (True, False)
        # T05 stub initialises to 1; T06 will correct via the second pass.
        # We don't assert a specific value here because T05's stub is
        # allowed to leave it at the default 1 OR run a no-op pass.
        assert row.soft_identity_collision_count >= 1


@pytest.mark.asyncio
async def test_stream_ingest_legacy_lc_motorcycle_loads_correctly(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """The L3e motorcycle fixture row loads with the right kategorija_klase FK."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    stmt = (
        select(VehicleSnapshot, KategorijaKlase.code)
        .join(
            KategorijaKlase,
            VehicleSnapshot.kategorija_klase_id == KategorijaKlase.id,
        )
        .where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.marke == "YAMAHA",
        )
    )
    result = (await async_db_session.execute(stmt)).first()
    assert result is not None
    snapshot_row, klase_code = result
    assert klase_code == "L3e"
    assert snapshot_row.darbinis_turis == 689


# ---------------------------------------------------------------------------
# REQ-5: import_log failure path.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_ingest_legacy_failure_writes_failed_import_log(
    async_db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """REQ-5: an exception mid-stream lands the log row at status='failed'
    with error_summary populated."""
    from app.modules.vehicles.services import stream_ingest_legacy

    # Point at a non-existent CSV path so stream_ingest_legacy fails fast on open().
    bogus_path = tmp_path / "does-not-exist.csv"
    snapshot_date = date(2026, 1, 1)

    with pytest.raises(FileNotFoundError):
        await stream_ingest_legacy(
            async_db_session,
            csv_path=bogus_path,
            snapshot_date=snapshot_date,
        )

    log_rows = (
        (
            await async_db_session.execute(
                select(ImportLog).where(ImportLog.snapshot_date == snapshot_date)
            )
        )
        .scalars()
        .all()
    )
    assert len(log_rows) == 1
    log = log_rows[0]
    assert log.status == "failed"
    assert log.error_summary is not None
    assert log.error_summary  # non-empty
    assert log.finished_at is not None


# ---------------------------------------------------------------------------
# CLI end-to-end via the CliRunner (smoke — exercises argv parsing + the
# _SESSION_FACTORY wiring all the way through `_run_async`).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cli_ingest_via_runner_succeeds(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """``CliRunner.invoke(["ingest", ...])`` exits 0 + writes data.

    This test exercises the CLI's legacy-loader path end-to-end (the
    new CLI default routes through the T03 ``stream_ingest`` stub which
    raises ``NotImplementedError`` until T04..T07 fill in the body, so
    until T08 lands the only working CLI path is ``--legacy``).

    After T08, drop ``--legacy`` and the CLI default will work again.
    """
    from app.modules.vehicles import cli as cli_module

    csv_path, n_rows = tp_fixture_csv()
    cli_module._SESSION_FACTORY = _session_factory_for(async_db_session)

    runner = CliRunner()
    result = runner.invoke(
        cli_module.app,
        [
            "ingest",
            "--csv",
            str(csv_path),
            "--snapshot-date",
            "2026-01-01",
            "--legacy",
        ],
    )
    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    assert result.exit_code == 0, result.output

    stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == date(2026, 1, 1))
    )
    count = (await async_db_session.execute(stmt)).scalar_one()
    assert count == n_rows - 1


# ---------------------------------------------------------------------------
# fuel-category-derivation T05 — REQ-4 legacy-path fuel_category wiring.
# ---------------------------------------------------------------------------
#
# Mirrors the perf-path test in ``test_stream_ingest_perf.py``. The shared
# ``_build_row_dict`` invokes ``compute_fuel_category`` and writes the
# resulting ``(fuel_category, fuel_category_source)`` pair to the row dict;
# this end-to-end test pins that contract on the legacy ingest path.
#
# Bucket coverage (5 of 8 buckets — the 3 not exercised here are
# ``electric`` via galia_elektr fallback, ``petrol_gas``, and ``unknown``;
# those are exhaustively covered by ``test_parsers.py`` and
# ``test_fuel_category_migration.py``):
#
# * ``diesel``           — VW Passat (DEGALAI='Dyzelinas')
# * ``electric``         — Tesla MODEL 3 (ELEKTRINE_TP='Y')
# * ``hybrid``           — Lexus RX 450h (HIBRIDINES_TP_KATEGORIJA='NOVC-HEV')
# * ``no_engine``        — Schmitz S.CS trailer (KATEGORIJA_KLASE='O3')
# * ``ice_unspecified``  — Lada Niva (DEGALAI='--' AND DARBINIS_TURIS=1690)


@pytest.mark.asyncio
async def test_stream_ingest_legacy_populates_fuel_category(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """fuel-category-derivation REQ-4 (legacy ingest path).

    The legacy ``stream_ingest_legacy`` pipeline must populate
    ``fuel_category`` + ``fuel_category_source`` per row, picking the
    correct bucket from the 8-bucket precedence ladder in
    ``compute_fuel_category``. Asserts coverage on five representative
    buckets via fixture rows:

    * **diesel** — VW Passat (DEGALAI='Dyzelinas') →
      bucket=``diesel``, source=``degalai``.
    * **electric** — Tesla MODEL 3 (ELEKTRINE_TP='Y' precedes the
      stray HIBRIDINES_TP_KATEGORIJA='OVC-HEV'; tier 2 wins) →
      bucket=``electric``, source=``elektrine_tp``.
    * **hybrid** — Lexus RX 450h (HIBRIDINES_TP_KATEGORIJA='NOVC-HEV',
      DEGALAI='Benzinas' precedence-edge bait — hybrid still wins
      over diesel/petrol tiers) →
      bucket=``hybrid``, source=``hibridines_tp_kategorija``.
    * **no_engine** — Schmitz trailer (KATEGORIJA_KLASE='O3' precedes
      the stray DARBINIS_TURIS=2000 ice_unspecified bait; tier 1 wins) →
      bucket=``no_engine``, source=``kategorija_klase``.
    * **ice_unspecified** — Lada Niva (DEGALAI='--' → no clean label,
      DARBINIS_TURIS=1690 → engine present) →
      bucket=``ice_unspecified``, source=``darbinis_turis``.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    expected = {
        "VOLKSWAGEN. VW": ("diesel", "degalai"),
        "TESLA": ("electric", "elektrine_tp"),
        "LEXUS": ("hybrid", "hibridines_tp_kategorija"),
        "SCHMITZ": ("no_engine", "kategorija_klase"),
        "LADA": ("ice_unspecified", "darbinis_turis"),
    }
    for marke, (cat, src) in expected.items():
        stmt = select(VehicleSnapshot).where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.marke == marke,
        )
        row = (await async_db_session.execute(stmt)).scalars().one()
        assert row.fuel_category == cat, (
            f"{marke}: expected fuel_category={cat!r}; got {row.fuel_category!r}"
        )
        assert row.fuel_category_source == src, (
            f"{marke}: expected fuel_category_source={src!r}; "
            f"got {row.fuel_category_source!r}"
        )

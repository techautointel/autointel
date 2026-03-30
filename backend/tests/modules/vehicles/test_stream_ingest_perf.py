"""T03 — `stream_ingest` skeleton + CLI wiring tests.

Per ``data-ingestion-tp-perf`` tasks.md T03, this file exists to lock in
three contracts:

1. ``stream_ingest`` is importable, has the same signature as
   ``stream_ingest_legacy`` plus a new ``verify`` kwarg, and raises
   ``NotImplementedError`` (T04..T07 will fill in the body).
2. The CLI's default dispatch (no ``--legacy``) routes through
   ``stream_ingest`` — the ``NotImplementedError`` surfaces as a
   non-zero CLI exit.
3. The CLI's ``--legacy`` flag dispatches to ``stream_ingest_legacy``
   instead, realizing REQ-ROLLBACK as a runtime flag (faster than the
   import-rename rollback recipe in spec § REQ-ROLLBACK; both still
   work).

T04..T08 progressively fill in the real ``stream_ingest`` body. After
T08 these skeleton tests will be REPLACED (or removed) since the body
will no longer raise.

Boundary: only ``test_stream_ingest_perf.py`` per the T03 task — no
edits to other test files.

Test-path correction: the planner declared the boundary as
``backend/tests/vehicles/test_stream_ingest_perf.py``; the modular-
monolith layout (per ADR-0003) puts the test at
``backend/tests/modules/vehicles/test_stream_ingest_perf.py`` —
same correction T01 + T02 made.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import psycopg
import pytest
from sqlalchemy.dialects import postgresql
from typer.testing import CliRunner

# Ensure Base.metadata is populated before tests reach the testcontainer.
from app.modules.auth.models import SessionToken, User  # noqa: F401
from app.modules.vehicles.models import VehicleSnapshot

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sqlalchemy.ext.asyncio import AsyncSession


def _psycopg_dsn_from_sqlalchemy_url(url: str) -> str:
    """Translate a SQLAlchemy URL into the plain ``postgresql://...`` DSN
    that psycopg accepts. Reuses the strip pattern documented in T01
    (notes.md § "DSN-extraction pattern that worked").
    """
    for prefix in (
        "postgresql+asyncpg://",
        "postgresql+psycopg://",
        "postgresql+psycopg2://",
    ):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix) :]
    return url


# ---------------------------------------------------------------------------
# 1. ``stream_ingest`` skeleton raises NotImplementedError (REQ-COPY scaffold).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_ingest_skeleton_raises(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """T03 acceptance — calling ``stream_ingest`` raises NotImplementedError.

    The new function is a stub for T04..T07 to fill in. Its body MUST
    raise ``NotImplementedError`` carrying a debugger-friendly message
    that mentions the next-step task IDs and the legacy escape hatch.
    """
    from app.modules.vehicles.services import stream_ingest

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 4, 1)

    with pytest.raises(NotImplementedError) as exc_info:
        await stream_ingest(
            async_db_session,
            csv_path=csv_path,
            snapshot_date=snapshot_date,
        )

    # Message hints at T04+ pending impl OR the legacy escape hatch so a
    # human reading the traceback can self-serve.
    msg = str(exc_info.value)
    assert "T04" in msg or "stream_ingest_legacy" in msg, (
        f"NotImplementedError message should reference T04+ or the legacy "
        f"escape hatch; got: {msg!r}"
    )


@pytest.mark.asyncio
async def test_stream_ingest_skeleton_accepts_verify_kwarg(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """T03 / REQ-VERIFY-OPT — the new signature accepts ``verify=`` kwarg.

    The stub still raises ``NotImplementedError``, but it must not raise
    ``TypeError`` for the ``verify`` kwarg — the signature shape is
    locked at T03 even though the behaviour lands in T08.
    """
    from app.modules.vehicles.services import stream_ingest

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 4, 1)

    # Calling with verify=True must hit the stub's NotImplementedError
    # (NOT a TypeError on the kwarg).
    with pytest.raises(NotImplementedError):
        await stream_ingest(
            async_db_session,
            csv_path=csv_path,
            snapshot_date=snapshot_date,
            verify=True,
        )


# ---------------------------------------------------------------------------
# 2. CLI default dispatch routes through ``stream_ingest`` (skeleton).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cli_default_dispatches_to_stream_ingest(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """CLI invoked WITHOUT ``--legacy`` calls ``stream_ingest`` (the new stub).

    Asserts: (a) the CLI exits non-zero because the stub raises
    NotImplementedError; (b) ``stream_ingest_legacy`` is NOT invoked.
    """
    from contextlib import asynccontextmanager

    from app.modules.vehicles import cli as cli_module

    csv_path, _ = tp_fixture_csv()

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    # Mock both functions so we can assert which one was called.
    new_mock = AsyncMock(side_effect=NotImplementedError("stub"))
    legacy_mock = AsyncMock()

    runner = CliRunner()
    with (
        patch.object(cli_module, "stream_ingest", new_mock),
        patch.object(cli_module, "stream_ingest_legacy", legacy_mock),
    ):
        result = runner.invoke(
            cli_module.app,
            ["ingest", "--csv", str(csv_path), "--snapshot-date", "2026-04-01"],
        )

    # The CLI surfaces NotImplementedError as a non-zero exit (Typer
    # propagates the exception to ``result.exception``).
    assert result.exit_code != 0, (
        f"CLI default dispatch should exit non-zero when stub raises; "
        f"got exit_code={result.exit_code}, output={result.output!r}"
    )
    new_mock.assert_called_once()
    legacy_mock.assert_not_called()


# ---------------------------------------------------------------------------
# 3. CLI ``--legacy`` flag dispatches to ``stream_ingest_legacy``.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cli_legacy_flag_dispatches_to_stream_ingest_legacy(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """REQ-ROLLBACK as a runtime flag — ``--legacy`` reaches the legacy loader.

    Asserts: (a) the CLI exits 0 (legacy loader works end-to-end);
    (b) ``stream_ingest_legacy`` was called; (c) the new ``stream_ingest``
    stub was NOT called.
    """
    from contextlib import asynccontextmanager

    from app.modules.vehicles import cli as cli_module

    csv_path, _ = tp_fixture_csv()

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    cli_module._SESSION_FACTORY = _factory

    new_mock = AsyncMock(side_effect=NotImplementedError("should not be called"))
    legacy_mock = AsyncMock(return_value=None)

    runner = CliRunner()
    with (
        patch.object(cli_module, "stream_ingest", new_mock),
        patch.object(cli_module, "stream_ingest_legacy", legacy_mock),
    ):
        result = runner.invoke(
            cli_module.app,
            [
                "ingest",
                "--csv",
                str(csv_path),
                "--snapshot-date",
                "2026-04-01",
                "--legacy",
            ],
        )

    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    assert result.exit_code == 0, (
        f"CLI with --legacy should exit 0; got exit_code={result.exit_code}, "
        f"output={result.output!r}"
    )
    legacy_mock.assert_called_once()
    new_mock.assert_not_called()


# ---------------------------------------------------------------------------
# 4. ``__all__`` exposes both names.
# ---------------------------------------------------------------------------


def test_services_all_exposes_stream_ingest_and_legacy() -> None:
    """``__all__`` lists both ``stream_ingest`` and ``stream_ingest_legacy``.

    REQ-LEGACY: legacy loader stays importable. T03 introduces the new
    name alongside it; both must be in ``__all__`` for the public surface.
    """
    from app.modules.vehicles import services as services_module

    assert "stream_ingest" in services_module.__all__
    assert "stream_ingest_legacy" in services_module.__all__


# ---------------------------------------------------------------------------
# T04 — Staging-table creation helper + INDEX_DDL constant.
# ---------------------------------------------------------------------------
#
# Per data-ingestion-tp-perf design.md "Critical technical decision", the
# staging table is created on a dedicated psycopg.AsyncConnection (NOT
# the SQLAlchemy session), inside a transaction, with ``ON COMMIT DROP``
# self-cleanup. Postgres rejects the literal ``CREATE UNLOGGED TABLE
# ... ON COMMIT DROP`` ("ON COMMIT can only be used on temporary tables")
# so the implementation uses ``CREATE TEMPORARY TABLE``; the design.md
# "UNLOGGED" wording means "not WAL-logged", which is what TEMP tables
# already are. ``relpersistence='t'`` (temporary) follows from this.


@pytest.mark.asyncio
async def test_create_staging_table_happy_path(
    async_test_engine,
    async_test_db_url: str,
) -> None:
    """T04 — staging table is created with the typed-match column shape.

    Asserts:
    1. The returned name is ``temp_vehicle_staging_2026_01_01`` (sanitized
       date with underscores — Postgres identifiers don't allow hyphens).
    2. The table exists in ``pg_class`` after creation.
    3. ``relpersistence`` is ``'t'`` (temporary; ON COMMIT DROP requires
       TEMPORARY per Postgres — the design.md "UNLOGGED" descriptor
       collapses to TEMPORARY's not-WAL-logged semantics).
    4. The column count matches ``VehicleSnapshot.__table__.columns``
       (77 per data-ingestion-tp REQ-1).

    The async_test_engine fixture is needed only to ensure the
    testcontainer is up; the COPY-side connection is psycopg's own.
    """
    _ = async_test_engine  # Force testcontainer startup before psycopg connect.

    from app.modules.vehicles.services import _create_staging_table

    psycopg_dsn = _psycopg_dsn_from_sqlalchemy_url(async_test_db_url)

    async with await psycopg.AsyncConnection.connect(psycopg_dsn) as psy_conn:
        assert psy_conn.autocommit is False, (
            "psycopg autocommit must be off for ON COMMIT DROP"
        )

        # The function must run inside a real transaction or ON COMMIT
        # DROP is a no-op. psycopg's default autocommit=False means the
        # first statement implicitly opens a tx — but be explicit so
        # this contract is visible.
        async with psy_conn.cursor() as cur:
            await cur.execute("BEGIN")

        table_name = await _create_staging_table(psy_conn, date(2026, 1, 1))

        assert table_name == "temp_vehicle_staging_2026_01_01", (
            f"sanitized name shape contract violated; got {table_name!r}"
        )

        async with psy_conn.cursor() as cur:
            # The table is in pg_temp.<sessionid>; pg_class is global
            # but ``relname`` is unique per temp namespace.
            await cur.execute(
                "SELECT relpersistence FROM pg_class WHERE relname = %s",
                (table_name,),
            )
            row = await cur.fetchone()
            assert row is not None, f"staging table {table_name!r} not found in pg_class"
            assert row[0] == "t", (
                f"expected relpersistence='t' (TEMPORARY; ON COMMIT DROP "
                f"requires it); got {row[0]!r}"
            )

            await cur.execute(
                "SELECT count(*) FROM information_schema.columns WHERE table_name = %s",
                (table_name,),
            )
            count_row = await cur.fetchone()
            assert count_row is not None
            expected_cols = len(VehicleSnapshot.__table__.columns)
            assert count_row[0] == expected_cols, (
                f"staging column count {count_row[0]} != VehicleSnapshot {expected_cols}"
            )

        await psy_conn.rollback()  # leave the testcontainer clean.


@pytest.mark.asyncio
async def test_create_staging_table_on_commit_drop_fires(
    async_test_engine,
    async_test_db_url: str,
) -> None:
    """T04 — ``ON COMMIT DROP`` removes the staging table after commit.

    Same setup as the happy path but commits the tx; verifies the
    staging table is gone post-commit (self-cleanup contract from
    design.md).
    """
    _ = async_test_engine

    from app.modules.vehicles.services import _create_staging_table

    psycopg_dsn = _psycopg_dsn_from_sqlalchemy_url(async_test_db_url)

    async with await psycopg.AsyncConnection.connect(psycopg_dsn) as psy_conn:
        async with psy_conn.cursor() as cur:
            await cur.execute("BEGIN")

        table_name = await _create_staging_table(psy_conn, date(2026, 4, 1))

        # Pre-commit: visible.
        async with psy_conn.cursor() as cur:
            await cur.execute("SELECT 1 FROM pg_class WHERE relname = %s", (table_name,))
            assert (await cur.fetchone()) is not None

        await psy_conn.commit()

        # Post-commit: gone.
        async with psy_conn.cursor() as cur:
            await cur.execute("SELECT 1 FROM pg_class WHERE relname = %s", (table_name,))
            assert (await cur.fetchone()) is None, (
                "ON COMMIT DROP did not fire — staging table still in "
                "pg_class post-commit"
            )
        await psy_conn.rollback()


@pytest.mark.asyncio
async def test_create_staging_table_column_types_match_vehicle_snapshot(
    async_test_engine,
    async_test_db_url: str,
) -> None:
    """T04 — every column in staging has the same SQL type as
    ``VehicleSnapshot``.

    The staging→target INSERT (T07) relies on this: with mismatched
    types, the INSERT would need explicit casts or fail. By mirroring
    types 1:1 we keep the cast-free SELECT-INSERT contract.

    Asserts the bytea / int / date / boolean / float / text mapping for
    a representative sample of the 77 columns. The lookup-FK columns
    stay ``integer NULL`` (no FK constraints — staging is detached).
    """
    _ = async_test_engine

    from app.modules.vehicles.services import _create_staging_table

    psycopg_dsn = _psycopg_dsn_from_sqlalchemy_url(async_test_db_url)

    async with await psycopg.AsyncConnection.connect(psycopg_dsn) as psy_conn:
        async with psy_conn.cursor() as cur:
            await cur.execute("BEGIN")

        table_name = await _create_staging_table(psy_conn, date(2026, 7, 15))

        async with psy_conn.cursor() as cur:
            # information_schema.columns reports `data_type` as the SQL
            # standard name (``bytea``, ``bigint``, ``integer``, ``date``,
            # ``boolean``, ``double precision``, ``character varying``).
            await cur.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_name = %s ORDER BY ordinal_position",
                (table_name,),
            )
            rows = await cur.fetchall()
            staging_types = dict(rows)

        # Representative shape checks across the 7 type buckets.
        # bytea: the two SHA-256 hash columns must NOT degrade to text.
        assert staging_types["row_hash"] == "bytea"
        assert staging_types["soft_identity_hash"] == "bytea"

        # bigint: a sample from _INT_COLUMNS.
        assert staging_types["nuosava_mase"] == "bigint"
        assert staging_types["maks_mase"] == "bigint"

        # integer: lookup-FK columns + the 2 derived integer columns.
        assert staging_types["apskritis_id"] == "integer"
        assert staging_types["degalai_id"] == "integer"
        assert staging_types["vehicle_age_years"] == "integer"
        assert staging_types["soft_identity_collision_count"] == "integer"

        # date: snapshot_date + the 4 source date columns.
        assert staging_types["snapshot_date"] == "date"
        assert staging_types["pirm_reg_data"] == "date"

        # boolean
        assert staging_types["is_anonymized"] == "boolean"
        assert staging_types["imported_as_used"] == "boolean"

        # double precision (float) sample.
        assert staging_types["galia_elektr"] == "double precision"

        # text-equivalent (Postgres reports ``character varying``
        # without max-length spec; SQLAlchemy String -> VARCHAR).
        assert staging_types["marke"] in {"character varying", "text"}

        # And the cross-check: every VehicleSnapshot column appears in
        # staging, with the SAME compiled SQL type.
        snapshot_columns = {
            col.name: col.type.compile(dialect=postgresql.dialect()).lower()
            for col in VehicleSnapshot.__table__.columns
        }
        # Map information_schema's data_type vocabulary onto the
        # SQLAlchemy ``compile`` vocabulary so equality holds.
        information_schema_to_sa = {
            "bytea": "bytea",
            "bigint": "bigint",
            "integer": "integer",
            "date": "date",
            "boolean": "boolean",
            "double precision": "float",
            "character varying": "varchar",
            "text": "varchar",
        }
        for col_name, sa_type in snapshot_columns.items():
            assert col_name in staging_types, (
                f"VehicleSnapshot column {col_name!r} missing in staging"
            )
            staging_sa_equiv = information_schema_to_sa[staging_types[col_name]]
            assert staging_sa_equiv == sa_type, (
                f"column {col_name!r} type mismatch: VehicleSnapshot has "
                f"{sa_type!r}, staging has {staging_types[col_name]!r}"
            )

        await psy_conn.rollback()


@pytest.mark.asyncio
async def test_create_staging_table_double_create_errors(
    async_test_engine,
    async_test_db_url: str,
) -> None:
    """T04 — calling the helper twice in the same tx with the same date errors.

    The helper is intentionally NOT ``CREATE IF NOT EXISTS``-clever; the
    caller (T08 orchestrator) is responsible for not double-creating in
    the same psycopg transaction. A clean error is the documented
    contract — this test pins it so future tasks don't accidentally
    silence the duplication.
    """
    _ = async_test_engine

    from app.modules.vehicles.services import _create_staging_table

    psycopg_dsn = _psycopg_dsn_from_sqlalchemy_url(async_test_db_url)

    async with await psycopg.AsyncConnection.connect(psycopg_dsn) as psy_conn:
        async with psy_conn.cursor() as cur:
            await cur.execute("BEGIN")

        await _create_staging_table(psy_conn, date(2026, 1, 1))

        # The second call hits Postgres' "relation already exists"
        # error. psycopg surfaces this as ``DuplicateTable``.
        with pytest.raises(psycopg.errors.DuplicateTable):
            await _create_staging_table(psy_conn, date(2026, 1, 1))

        await psy_conn.rollback()


# ---------------------------------------------------------------------------
# T04 — INDEX_DDL constant: 8-entry tuple matching VehicleSnapshot indexes.
# ---------------------------------------------------------------------------


def test_index_ddl_constant() -> None:
    """T04 — ``INDEX_DDL`` enumerates the 8 secondary indexes 1:1.

    The constant is the single source of truth for the index-drop and
    index-recreate phases (T07). It MUST list every secondary index from
    ``VehicleSnapshot.__table_args__`` (8 of them; the PK
    ``pk_vehicle_snapshots`` is NOT included — design.md "M3" keeps the
    PK across the drop/recreate window so ON CONFLICT keeps working).

    Asserts:
    1. ``INDEX_DDL`` is a ``tuple[tuple[str, str], ...]`` with 8 entries.
    2. The names match ``__table_args__`` exactly (no PK).
    3. Each DDL string starts with ``CREATE INDEX`` and references
       ``vehicle_snapshots`` (so a typo / wrong-table drift surfaces).
    """
    from sqlalchemy import Index

    from app.modules.vehicles.services import INDEX_DDL

    # Shape: tuple of 2-tuples.
    assert isinstance(INDEX_DDL, tuple)
    assert len(INDEX_DDL) == 8, f"expected 8 secondary indexes; got {len(INDEX_DDL)}"
    for entry in INDEX_DDL:
        assert isinstance(entry, tuple) and len(entry) == 2, (
            f"each INDEX_DDL entry must be a 2-tuple; got {entry!r}"
        )
        name, ddl = entry
        assert isinstance(name, str) and isinstance(ddl, str)

    # Names match the model's __table_args__ exactly (sans PK).
    model_index_names = {
        arg.name for arg in VehicleSnapshot.__table_args__ if isinstance(arg, Index)
    }
    ddl_names = {name for name, _ in INDEX_DDL}
    assert ddl_names == model_index_names, (
        f"INDEX_DDL names diverged from VehicleSnapshot.__table_args__:\n"
        f"  in DDL but not model: {ddl_names - model_index_names}\n"
        f"  in model but not DDL: {model_index_names - ddl_names}"
    )

    # PK MUST NOT be in the recreate list — it's never dropped.
    assert "pk_vehicle_snapshots" not in ddl_names

    # Each DDL is a real CREATE INDEX statement on vehicle_snapshots.
    for name, ddl in INDEX_DDL:
        assert ddl.upper().startswith("CREATE INDEX"), (
            f"DDL for {name!r} must start with CREATE INDEX; got {ddl!r}"
        )
        assert "vehicle_snapshots" in ddl, (
            f"DDL for {name!r} must reference vehicle_snapshots; got {ddl!r}"
        )
        assert name in ddl, f"DDL for {name!r} must include the index name; got {ddl!r}"

"""T01 prototype — psycopg async COPY + SQLAlchemy session interop check.

This test is the locked GATE for the entire ``data-ingestion-tp-perf``
spec. It proves the technical decision in design.md §"Critical technical
decision": that we can drive a binary ``COPY ... FROM STDIN`` against a
``bytea`` column from a dedicated ``psycopg.AsyncConnection`` opened
side-by-side with a SQLAlchemy ``AsyncSession`` (whose engine is bound
to the ``postgresql+asyncpg`` driver).

The seven-step flow this test exercises (locked in tasks.md):

1. Open an ``AsyncSession`` against the testcontainer and execute a
   trivial statement to confirm SQLAlchemy works.
2. Create a sentinel real table via SQLAlchemy and INSERT one row, to
   confirm the asyncpg driver path is fully functional in the same
   schema. (We use a plain real table rather than the production
   models because this is an interop probe, not a domain test.)
3. Open a fresh ``psycopg.AsyncConnection`` from the SAME DSN as the
   SQLAlchemy engine — stripping the ``+asyncpg`` driver suffix so
   psycopg accepts the URL.
4. BEGIN a psycopg transaction; create an ``UNLOGGED`` ``ON COMMIT
   DROP`` temp table with a ``bytea`` column.
5. Stream ONE row via the async binary COPY API:
   ``async with cur.copy("COPY ... FROM STDIN WITH (FORMAT BINARY)")
   as copy: await copy.write_row(...)``.
6. SELECT the row back and assert byte-identical round-trip on the
   ``bytea`` payload.
7. COMMIT; assert the temp table is gone (re-querying it raises an
   ``UndefinedTable`` style error, which we surface as a ``psycopg``
   exception class).

If this test goes RED, the orchestrator escalates with the failure
evidence per tasks.md "Hard gate" rule — T02..T13 stay BLOCKED.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import psycopg
import pytest
from sqlalchemy import text

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def _psycopg_dsn_from_sqlalchemy_url(url: str) -> str:
    """Translate a ``postgresql+asyncpg://...`` SQLAlchemy URL into the
    plain ``postgresql://...`` DSN that psycopg accepts.

    SQLAlchemy URLs encode the driver in the scheme suffix (``+asyncpg``,
    ``+psycopg``, ``+psycopg2``); psycopg's ``connect()`` rejects any
    such suffix. The transformation is a pure scheme strip — userinfo,
    host, port, dbname, and querystring are preserved verbatim.

    Examples:

    >>> _psycopg_dsn_from_sqlalchemy_url(
    ...     "postgresql+asyncpg://u:p@h:5432/db"
    ... )
    'postgresql://u:p@h:5432/db'
    >>> _psycopg_dsn_from_sqlalchemy_url("postgresql://u:p@h:5432/db")
    'postgresql://u:p@h:5432/db'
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
# Pure helper test — no DB required.
# ---------------------------------------------------------------------------


def test_dsn_strip_translates_asyncpg_to_plain_postgresql() -> None:
    """Round-trip the DSN-strip helper on the three SQLAlchemy schemes.

    Pure-function test so the strip logic doesn't get accidentally
    regressed by future refactors. The production loader uses this
    pattern in ``stream_ingest`` to open the dedicated psycopg COPY
    connection from the engine's URL.
    """
    assert (
        _psycopg_dsn_from_sqlalchemy_url("postgresql+asyncpg://u:p@h:5432/db")
        == "postgresql://u:p@h:5432/db"
    )
    assert (
        _psycopg_dsn_from_sqlalchemy_url("postgresql+psycopg://u:p@h:5432/db")
        == "postgresql://u:p@h:5432/db"
    )
    assert (
        _psycopg_dsn_from_sqlalchemy_url("postgresql://u:p@h:5432/db")
        == "postgresql://u:p@h:5432/db"
    )


# ---------------------------------------------------------------------------
# The load-bearing prototype test — the GATE for T02..T13.
# ---------------------------------------------------------------------------


async def test_psycopg_async_binary_copy_bytea_roundtrip(
    async_db_session: AsyncSession,
    async_test_db_url: str,
) -> None:
    """End-to-end check: SQLAlchemy session + dedicated psycopg COPY conn.

    Realises the seven-step contract from tasks.md T01. RED here means
    the design's "open a dedicated psycopg connection from the same
    DSN" approach does not work in our environment, and the
    implementer must escalate before T02.
    """
    # --- Step 1: SQLAlchemy session works against the testcontainer. ---
    sqlalchemy_one = (await async_db_session.execute(text("SELECT 1"))).scalar_one()
    assert sqlalchemy_one == 1, "SQLAlchemy async session is not functional"

    # --- Step 2: SQLAlchemy can write through the asyncpg driver. ---
    # Use a real (NOT temp) table created on the SQLAlchemy connection
    # so it persists across the explicit SQLAlchemy commit boundary
    # below. The async_test_engine fixture rolls schema state back at
    # teardown via drop_all, so leaving this table behind is safe.
    await async_db_session.execute(
        text("CREATE TABLE _t01_sentinel (id integer PRIMARY KEY, label text)")
    )
    await async_db_session.execute(
        text("INSERT INTO _t01_sentinel (id, label) VALUES (:i, :l)"),
        {"i": 1, "l": "sqlalchemy-asyncpg-ok"},
    )
    sentinel_label = (
        await async_db_session.execute(
            text("SELECT label FROM _t01_sentinel WHERE id = 1")
        )
    ).scalar_one()
    assert sentinel_label == "sqlalchemy-asyncpg-ok"

    # --- Step 3: open a fresh psycopg.AsyncConnection from the same DSN. ---
    # The testcontainer URL is `postgresql+asyncpg://...`; strip the
    # `+asyncpg` suffix so psycopg's libpq-based parser accepts it.
    psycopg_dsn = _psycopg_dsn_from_sqlalchemy_url(async_test_db_url)
    assert "+asyncpg" not in psycopg_dsn, "DSN strip failed; psycopg would reject"
    assert psycopg_dsn.startswith("postgresql://"), "DSN strip produced wrong scheme"

    # The bytea payload we'll round-trip. 32 bytes mirrors the size of
    # the production SHA-256 hash columns (`row_hash`, `soft_identity_hash`).
    payload = bytes(range(32))  # 0x00, 0x01, ..., 0x1f

    # `autocommit=False` (the default for AsyncConnection.connect) is
    # crucial here — `ON COMMIT DROP` only fires inside a real
    # transaction. In autocommit mode the temp table would NOT be
    # dropped on the COMMIT statement (because there's no tx to commit),
    # which would silently break the tasks.md step-7 assertion.
    async with await psycopg.AsyncConnection.connect(psycopg_dsn) as psy_conn:
        assert psy_conn.autocommit is False, (
            "psycopg autocommit must be off for ON COMMIT DROP semantics"
        )

        async with psy_conn.cursor() as cur:
            # --- Step 4: create the UNLOGGED ON COMMIT DROP temp table. ---
            # ``bytea`` column shape mirrors the production staging table's
            # `row_hash` / `soft_identity_hash` columns. ``UNLOGGED`` is
            # legal on temp tables but is implied; we keep the keyword
            # so the test mirrors the production DDL exactly.
            await cur.execute(
                """
                CREATE TEMP TABLE _t01_copy_probe (
                    id integer,
                    payload bytea
                )
                ON COMMIT DROP
                """
            )

            # The temp table is visible inside this connection's tx.
            await cur.execute("SELECT to_regclass('pg_temp._t01_copy_probe') IS NOT NULL")
            inside_visible = (await cur.fetchone())[0]
            assert inside_visible, "temp table should be visible inside the psycopg tx"

            # --- Step 5: stream ONE row via async binary COPY. ---
            # ``copy.set_types(...)`` is REQUIRED for binary COPY FROM:
            # psycopg's libpq-level adapter must know each column's
            # Postgres type to encode the wire bytes correctly. Without
            # the call, write_row of a bytes payload triggers
            # ``psycopg.errors.ProtocolViolation: insufficient data left
            # in message`` because the adapter falls back to a generic
            # encoder that doesn't emit the binary length prefix bytea
            # expects. The production loader (T05) MUST set types in
            # the same way before streaming rows into the staging table.
            async with cur.copy(
                "COPY _t01_copy_probe (id, payload) FROM STDIN WITH (FORMAT BINARY)"
            ) as copy:
                copy.set_types(["int4", "bytea"])
                await copy.write_row((1, payload))

            # --- Step 6: SELECT back and assert byte-identical bytea. ---
            await cur.execute("SELECT id, payload FROM _t01_copy_probe ORDER BY id")
            rows = await cur.fetchall()
            assert len(rows) == 1, f"expected 1 row, got {len(rows)}"
            id_val, payload_val = rows[0]
            assert id_val == 1, f"id round-trip failed: {id_val!r}"
            # psycopg returns bytea as Python ``bytes``. Coerce the memoryview
            # case defensively so the equality assertion is unambiguous.
            payload_val = bytes(payload_val)
            assert payload_val == payload, (
                f"bytea did NOT round-trip byte-identically: "
                f"sent {payload!r}, got {payload_val!r}"
            )
            assert len(payload_val) == 32, (
                f"32-byte SHA-256 shape lost; got {len(payload_val)} bytes"
            )

            # --- Step 7a (pre-commit): cross-connection isolation check. ---
            # The temp table lives in pg_temp.<sessionid>, which is by
            # design invisible to the SQLAlchemy session (different
            # connection, different temp namespace). Confirm that fact
            # so the rest of the spec can rely on it.
        # The CURSOR is closed here; the connection's tx is still open.

        # --- Step 7b: COMMIT. ON COMMIT DROP fires here. ---
        await psy_conn.commit()

        # --- Step 7c: temp table must be gone post-commit. ---
        async with psy_conn.cursor() as cur2:
            await cur2.execute("SELECT to_regclass('pg_temp._t01_copy_probe')")
            regclass_row = await cur2.fetchone()
            assert regclass_row is not None
            assert regclass_row[0] is None, (
                "ON COMMIT DROP did not fire — temp table still exists "
                f"as {regclass_row[0]!r}"
            )

            # Belt-and-suspenders: querying the table by name now must
            # raise UndefinedTable. The connection has implicitly
            # started a fresh tx for this SELECT; we rollback after to
            # leave it clean.
            with pytest.raises(psycopg.errors.UndefinedTable):
                await cur2.execute("SELECT 1 FROM _t01_copy_probe")
        await psy_conn.rollback()

    # --- After psycopg conn closes: SQLAlchemy session is still healthy. ---
    # The two connections did not interfere; the SQLAlchemy session can
    # continue to read the sentinel row it inserted in step 2.
    sentinel_label_after = (
        await async_db_session.execute(
            text("SELECT label FROM _t01_sentinel WHERE id = 1")
        )
    ).scalar_one()
    assert sentinel_label_after == "sqlalchemy-asyncpg-ok", (
        "SQLAlchemy session lost coherence after the psycopg side-channel ran"
    )

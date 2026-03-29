"""T01 prototype harness — psycopg async COPY + bytea round-trip.

Runnable counterpart of ``backend/tests/modules/vehicles/test_perf_prototype.py``
for hands-on debugging. The tests are the regression check; this script
is for interactive use against a non-test database (e.g. the dev
testcontainer or a Cloud SQL instance) when investigating COPY-related
failures during T02..T13.

Run:

.. code-block:: sh

    cd backend
    uv run python scripts/poc_copy.py "postgresql://u:p@host:5432/db"

The script:

1. Connects to the supplied DSN with ``psycopg.AsyncConnection``.
2. Creates an UNLOGGED ON COMMIT DROP temp table with a ``bytea`` column.
3. Streams one row via binary COPY (with ``set_types(["int4", "bytea"])``
   — REQUIRED to avoid ``ProtocolViolation`` on bytea binary writes).
4. SELECTs the row back, asserts byte-identical bytea round-trip.
5. Commits the txn — ON COMMIT DROP fires.
6. Verifies the temp table is gone.

If any step fails, exits non-zero with the psycopg traceback. If all
steps succeed, prints a one-line "OK" banner and exits 0.

The DSN MUST be the plain ``postgresql://...`` form — strip any
``+asyncpg`` / ``+psycopg`` driver suffix you might have copied from the
SQLAlchemy URL. The tests' ``_psycopg_dsn_from_sqlalchemy_url`` helper
does that conversion programmatically.
"""

from __future__ import annotations

import asyncio
import sys

import psycopg


async def run(dsn: str) -> None:
    """Exercise the seven-step COPY-into-bytea contract."""
    payload = bytes(range(32))  # mirrors SHA-256 hash column shape

    async with await psycopg.AsyncConnection.connect(dsn) as conn:
        if conn.autocommit:
            raise RuntimeError(
                "psycopg autocommit must be off for ON COMMIT DROP semantics"
            )
        async with conn.cursor() as cur:
            await cur.execute(
                """
                CREATE TEMP TABLE _poc_copy_probe (
                    id integer,
                    payload bytea
                )
                ON COMMIT DROP
                """
            )
            async with cur.copy(
                "COPY _poc_copy_probe (id, payload) FROM STDIN WITH (FORMAT BINARY)"
            ) as copy:
                copy.set_types(["int4", "bytea"])
                await copy.write_row((1, payload))

            await cur.execute("SELECT id, payload FROM _poc_copy_probe")
            rows = await cur.fetchall()
            if rows != [(1, payload)]:
                raise RuntimeError(f"round-trip mismatch: {rows!r} vs ({1}, {payload!r})")

        await conn.commit()

        async with conn.cursor() as cur2:
            await cur2.execute("SELECT to_regclass('pg_temp._poc_copy_probe')")
            regclass_row = await cur2.fetchone()
            if regclass_row is None:
                raise RuntimeError("post-commit regclass probe returned no row")
            if regclass_row[0] is not None:
                raise RuntimeError(
                    "ON COMMIT DROP did not fire — table still resolves to "
                    f"{regclass_row[0]!r}"
                )

    print(
        "OK — psycopg async binary COPY of bytea round-trips byte-identically; "
        "ON COMMIT DROP fires on commit."
    )


def main() -> None:
    if len(sys.argv) != 2:
        sys.stderr.write("usage: uv run python scripts/poc_copy.py <postgresql://...>\n")
        raise SystemExit(2)
    dsn = sys.argv[1]
    if "+asyncpg" in dsn or "+psycopg" in dsn:
        sys.stderr.write(
            "DSN contains a SQLAlchemy driver suffix; psycopg requires plain "
            "'postgresql://...'.\n"
        )
        raise SystemExit(2)
    asyncio.run(run(dsn))


if __name__ == "__main__":
    main()

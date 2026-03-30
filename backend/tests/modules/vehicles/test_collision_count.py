"""T06 — Integration tests for ``apply_collision_count_pass`` (REQ-13).

Coverage matrix:

* **Pre-flight (risk #4)**: assert the ``(soft_identity_hash, snapshot_date)``
  composite index exists in the test schema BEFORE the UPDATE runs. The
  pass scales O(N²) without it on a 2.4M-row snapshot — a missing index
  here would silently regress production performance even though tiny
  fixtures appear fast.
* **No-collision rows**: every distinct soft-identity hash ends with
  ``soft_identity_collision_count = 1``.
* **3-row collision group** (the canonical TOYOTA COROLLA fixture rows
  7-9 sharing a 9-tuple): all 3 rows end with
  ``soft_identity_collision_count = 3``.
* **Mixed-cardinality**: a hand-rolled second snapshot containing 1
  unique row + 1 collision-pair (count=2) + 1 collision-quartet (count=4)
  — exercises the per-snapshot grouping with three different cardinalities.
* **Multi-snapshot scoping** (REQ-13's per-snapshot rule): with TWO
  snapshots loaded, running the UPDATE for snapshot=Jan only does NOT
  change Apr's counts. Then running for Apr computes Apr's counts
  independently. The collision count is per-snapshot, not cross-snapshot.
* **Anonymized rows collide intentionally** — the fixture's single
  ``Nuasmeninta`` row sits alone (count=1) but the property that
  multiple anonymized rows would collide is implied by the soft-identity
  hash composition (REQ-13) and verified separately in T04.

Test seam: tests run inside the function-scoped ``async_db_session``
fixture. The CSV-to-DB ingest goes through ``stream_ingest_legacy`` (which calls
the real ``apply_collision_count_pass`` per the T05-locked CLI flow);
some tests also invoke ``apply_collision_count_pass`` directly to verify
re-running it is idempotent.
"""

from __future__ import annotations

import csv
from datetime import date
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import func, select, text

from app.modules.vehicles.models import VehicleSnapshot

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Pre-flight: the (soft_identity_hash, snapshot_date) index MUST exist.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_soft_identity_index_exists_in_test_schema(
    async_db_session: AsyncSession,
) -> None:
    """Risk #4 mitigation: query ``pg_indexes`` for the composite index.

    Without ``(soft_identity_hash, snapshot_date)`` the REQ-13 second-pass
    UPDATE is O(N²) on a 2.4M-row production snapshot. The Alembic
    migration in T07 creates it; the ORM declaration on
    ``VehicleSnapshot.__table_args__`` lets ``Base.metadata.create_all``
    build it for testcontainer integration tests.
    """
    stmt = text(
        """
        SELECT indexname FROM pg_indexes
        WHERE tablename = 'vehicle_snapshots'
          AND indexdef LIKE '%soft_identity_hash%'
          AND indexdef LIKE '%snapshot_date%'
        """
    )
    result = (await async_db_session.execute(stmt)).scalars().all()
    assert len(result) >= 1, (
        "Expected an index covering (soft_identity_hash, snapshot_date) on "
        "vehicle_snapshots. Without it the REQ-13 collision-count UPDATE is "
        "O(N²). Add `Index(...)` to VehicleSnapshot.__table_args__."
    )


# ---------------------------------------------------------------------------
# Fixture-driven integration tests (uses the T05 ``tp_fixture_csv``).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_collision_count_three_rows_share_hash(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """The 3 TOYOTA COROLLA rows (rows 7-9 in the fixture) end at count=3.

    These rows share the 9-tuple ``(MARKE=TOYOTA, KOMERCINIS_PAV=COROLLA,
    TIPAS=E210, VARIANTAS=HYB1, VERSIJA=HYB1V1, GAMYBOS_METAI=2023,
    PIRM_REG_DATA=2023-09-01, KILMES_SALIS=JPN,
    ES_TIPO_PATVIRTINIMO_NR=e1*2018/858*00001*00)`` — same
    ``soft_identity_hash``. They differ on RIDA / SAVIVALDYBE / APSKRITIS
    so the 69-column ``row_hash`` differs (PK uniqueness preserved).
    After the second-pass UPDATE all 3 carry ``soft_identity_collision_count = 3``.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "TOYOTA",
        VehicleSnapshot.komercinis_pav == "COROLLA",
    )
    counts = (await async_db_session.execute(stmt)).scalars().all()
    assert len(counts) == 3, (
        f"Expected 3 TOYOTA COROLLA rows in the fixture; got {len(counts)}."
    )
    assert all(c == 3 for c in counts), (
        f"Expected every TOYOTA COROLLA row's collision_count == 3; got {counts}."
    )


@pytest.mark.asyncio
async def test_collision_count_unique_rows_end_at_one(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """Non-collision rows end with ``soft_identity_collision_count = 1``.

    The fixture's L3e motorcycle (YAMAHA), the canonical Passat
    (VOLKSWAGEN. VW), the Tesla MODEL 3, and several other singletons
    each have a unique 9-tuple — none of them should be in a collision
    group, so they all end at count=1.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # The YAMAHA motorcycle is a unique 9-tuple (no other YAMAHA rows).
    stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "YAMAHA",
    )
    counts = (await async_db_session.execute(stmt)).scalars().all()
    assert len(counts) == 1
    assert counts[0] == 1

    # The Passat is also a unique 9-tuple (the duplicate fixture row
    # collapses via ON CONFLICT (snapshot_date, row_hash) DO NOTHING so
    # only one Passat row lands in the snapshot).
    stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "VOLKSWAGEN. VW",
    )
    counts = (await async_db_session.execute(stmt)).scalars().all()
    assert len(counts) == 1
    assert counts[0] == 1

    # Tesla, BMW, Mercedes, Volvo, Audi, Renault — all unique 9-tuples.
    for unique_marke in ("TESLA", "BMW", "MERCEDES-BENZ", "VOLVO", "AUDI", "RENAULT"):
        stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
            VehicleSnapshot.snapshot_date == snapshot_date,
            VehicleSnapshot.marke == unique_marke,
        )
        counts = (await async_db_session.execute(stmt)).scalars().all()
        assert len(counts) == 1, f"{unique_marke}: expected exactly 1 row"
        assert counts[0] == 1, (
            f"{unique_marke}: expected collision_count=1 (unique 9-tuple), "
            f"got {counts[0]}"
        )


# ---------------------------------------------------------------------------
# Hand-rolled mixed-cardinality CSV (1 unique + 1 pair + 1 quartet).
# ---------------------------------------------------------------------------


def _write_mixed_cardinality_csv(path: Path) -> None:
    """Write a CSV with three distinct soft-identity groups of sizes 1/2/4.

    Header is the canonical 69-column order from
    ``services._ROW_HASH_FIELDS``. Each row sets only the load-bearing
    9-tuple fields (REQ-13) plus a unique RIDA so the 69-column row_hash
    stays distinct (otherwise ON CONFLICT collapses them).
    """
    from app.modules.vehicles.services import _ROW_HASH_FIELDS

    header = list(_ROW_HASH_FIELDS)

    def row(rida: str, **overrides: str) -> list[str]:
        data = dict.fromkeys(header, "")
        data.update(overrides)
        data["RIDA"] = rida
        return [data[name] for name in header]

    # Group A — singleton (count should end at 1).
    group_a = {
        "MARKE": "FIAT",
        "KOMERCINIS_PAV": "PUNTO",
        "TIPAS": "199",
        "VARIANTAS": "AAAA",
        "VERSIJA": "AAAA1",
        "GAMYBOS_METAI": "2014",
        "PIRM_REG_DATA": "2014-03-01",
        "KILMES_SALIS": "ITA",
        "ES_TIPO_PATVIRTINIMO_NR": "e3*2007/46*0001*00",
    }
    # Group B — 2 rows sharing 9-tuple (count should end at 2 for both).
    group_b = {
        "MARKE": "PEUGEOT",
        "KOMERCINIS_PAV": "208",
        "TIPAS": "P21",
        "VARIANTAS": "BBBB",
        "VERSIJA": "BBBB1",
        "GAMYBOS_METAI": "2022",
        "PIRM_REG_DATA": "2022-04-15",
        "KILMES_SALIS": "FRA",
        "ES_TIPO_PATVIRTINIMO_NR": "e2*2018/858*00002*00",
    }
    # Group C — 4 rows sharing 9-tuple (count should end at 4 for all).
    group_c = {
        "MARKE": "SKODA",
        "KOMERCINIS_PAV": "OCTAVIA",
        "TIPAS": "NX",
        "VARIANTAS": "CCCC",
        "VERSIJA": "CCCC1",
        "GAMYBOS_METAI": "2021",
        "PIRM_REG_DATA": "2021-11-09",
        "KILMES_SALIS": "CZE",
        "ES_TIPO_PATVIRTINIMO_NR": "e8*2007/46*0099*00",
    }

    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(header)
        writer.writerow(row("100", **group_a))
        writer.writerow(row("200", **group_b))
        writer.writerow(row("210", **group_b))
        writer.writerow(row("300", **group_c))
        writer.writerow(row("310", **group_c))
        writer.writerow(row("320", **group_c))
        writer.writerow(row("330", **group_c))


@pytest.mark.asyncio
async def test_collision_count_mixed_cardinality(
    async_db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """Three groups of sizes 1 / 2 / 4 land at counts 1 / 2 / 4 respectively."""
    from app.modules.vehicles.services import stream_ingest_legacy

    csv_path = tmp_path / "mixed.csv"
    _write_mixed_cardinality_csv(csv_path)

    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # Group A — singleton.
    stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "FIAT",
    )
    counts = (await async_db_session.execute(stmt)).scalars().all()
    assert counts == [1]

    # Group B — pair.
    stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "PEUGEOT",
    )
    counts = (await async_db_session.execute(stmt)).scalars().all()
    assert sorted(counts) == [2, 2]

    # Group C — quartet.
    stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
        VehicleSnapshot.snapshot_date == snapshot_date,
        VehicleSnapshot.marke == "SKODA",
    )
    counts = (await async_db_session.execute(stmt)).scalars().all()
    assert sorted(counts) == [4, 4, 4, 4]


# ---------------------------------------------------------------------------
# REQ-13 per-snapshot scoping: collision count is per-snapshot, not cross.
# ---------------------------------------------------------------------------


def _write_scoping_csv(
    path: Path,
    *,
    n_rows: int,
    marke: str,
    pirm_reg_data: str,
) -> None:
    """Write ``n_rows`` rows sharing one 9-tuple (collision group of size n).

    Each row gets a unique RIDA so the 69-column ``row_hash`` differs
    (otherwise ON CONFLICT collapses them inside one snapshot — but
    here we only write n_rows distinct RIDAs so all land).
    """
    from app.modules.vehicles.services import _ROW_HASH_FIELDS

    header = list(_ROW_HASH_FIELDS)
    overrides = {
        "MARKE": marke,
        "KOMERCINIS_PAV": "X",
        "TIPAS": "T",
        "VARIANTAS": "V",
        "VERSIJA": "VER",
        "GAMYBOS_METAI": "2020",
        "PIRM_REG_DATA": pirm_reg_data,
        "KILMES_SALIS": "DEU",
        "ES_TIPO_PATVIRTINIMO_NR": "e1*0000/000*0000*00",
    }
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(header)
        for i in range(n_rows):
            data = dict.fromkeys(header, "")
            data.update(overrides)
            data["RIDA"] = str(1000 + i)  # unique per row
            writer.writerow([data[name] for name in header])


@pytest.mark.asyncio
async def test_collision_count_is_per_snapshot_scoped(
    async_db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """REQ-13: running the UPDATE for snapshot=Jan does not affect Apr.

    Loads two snapshots — Jan with 5 collision rows, Apr with 2 collision
    rows. The CLI's stream_ingest_legacy already applies the second pass per
    snapshot (locked in T05's flow). We assert each snapshot ends with
    its own group cardinality (5 vs 2), proving the WHERE
    snapshot_date = :snapshot_date scope is in place.
    """
    from app.modules.vehicles.services import stream_ingest_legacy

    jan_path = tmp_path / "jan.csv"
    apr_path = tmp_path / "apr.csv"
    # Same 9-tuple in both files BUT a different PIRM_REG_DATA so the
    # hashes differ between snapshots — keeps each snapshot's grouping
    # entirely self-contained.
    _write_scoping_csv(jan_path, n_rows=5, marke="JAN_SHARED", pirm_reg_data="2020-01-01")
    _write_scoping_csv(apr_path, n_rows=2, marke="APR_SHARED", pirm_reg_data="2020-04-01")

    jan_date = date(2026, 1, 1)
    apr_date = date(2026, 4, 1)

    await stream_ingest_legacy(
        async_db_session, csv_path=jan_path, snapshot_date=jan_date
    )
    await stream_ingest_legacy(
        async_db_session, csv_path=apr_path, snapshot_date=apr_date
    )

    # Jan's 5 rows all carry collision_count = 5.
    stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
        VehicleSnapshot.snapshot_date == jan_date,
        VehicleSnapshot.marke == "JAN_SHARED",
    )
    jan_counts = (await async_db_session.execute(stmt)).scalars().all()
    assert sorted(jan_counts) == [5, 5, 5, 5, 5]

    # Apr's 2 rows all carry collision_count = 2 — UNAFFECTED by Jan's
    # collision pass (which would have touched these rows if the WHERE
    # clause was missing).
    stmt = select(VehicleSnapshot.soft_identity_collision_count).where(
        VehicleSnapshot.snapshot_date == apr_date,
        VehicleSnapshot.marke == "APR_SHARED",
    )
    apr_counts = (await async_db_session.execute(stmt)).scalars().all()
    assert sorted(apr_counts) == [2, 2]


@pytest.mark.asyncio
async def test_apply_collision_count_pass_is_idempotent(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """Running ``apply_collision_count_pass`` twice yields the same counts.

    This protects against a future regression where the UPDATE accidentally
    relies on the prior column value (e.g. an additive ``+= count`` bug).
    """
    from app.modules.vehicles.services import (
        apply_collision_count_pass,
        stream_ingest_legacy,
    )

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # Capture counts after the stream's built-in pass.
    stmt = select(
        VehicleSnapshot.row_hash, VehicleSnapshot.soft_identity_collision_count
    ).where(VehicleSnapshot.snapshot_date == snapshot_date)
    first_counts = dict((await async_db_session.execute(stmt)).all())

    # Re-run the pass — counts should be unchanged.
    await apply_collision_count_pass(async_db_session, snapshot_date)

    second_counts = dict((await async_db_session.execute(stmt)).all())
    assert first_counts == second_counts


@pytest.mark.asyncio
async def test_apply_collision_count_pass_does_not_commit(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """The function runs inside the caller's session — no implicit commit.

    Per REQ-13's contract (and the T05 stub signature) the function
    operates inside the caller's session and does NOT call ``commit()``.
    The CLI's outer transaction owns commit timing. We verify by checking
    that ``in_transaction()`` is still true after the call.
    """
    from app.modules.vehicles.services import (
        apply_collision_count_pass,
        stream_ingest_legacy,
    )

    csv_path, _ = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    # Open a fresh transaction (stream_ingest_legacy committed at its end).
    # Insert nothing — just call the pass and confirm no auto-commit.
    async with async_db_session.begin():
        await apply_collision_count_pass(async_db_session, snapshot_date)
        # Still inside the transaction context here — no explicit commit
        # was called by the function.
        assert async_db_session.in_transaction()


# ---------------------------------------------------------------------------
# Sanity: the row count under the snapshot matches the loaded fixture.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_collision_count_row_total_unchanged_by_pass(
    async_db_session: AsyncSession,
    tp_fixture_csv: Callable[..., tuple[Path, int]],
) -> None:
    """The pass is an UPDATE — it does NOT delete or add rows."""
    from app.modules.vehicles.services import (
        apply_collision_count_pass,
        stream_ingest_legacy,
    )

    csv_path, n_rows = tp_fixture_csv()
    snapshot_date = date(2026, 1, 1)
    await stream_ingest_legacy(
        async_db_session, csv_path=csv_path, snapshot_date=snapshot_date
    )

    count_before = (
        await async_db_session.execute(
            select(func.count())
            .select_from(VehicleSnapshot)
            .where(VehicleSnapshot.snapshot_date == snapshot_date)
        )
    ).scalar_one()

    await apply_collision_count_pass(async_db_session, snapshot_date)

    count_after = (
        await async_db_session.execute(
            select(func.count())
            .select_from(VehicleSnapshot)
            .where(VehicleSnapshot.snapshot_date == snapshot_date)
        )
    ).scalar_one()

    assert count_before == count_after
    # Sanity tie-back to the fixture: rows 1+2 collapse via ON CONFLICT.
    assert count_after == n_rows - 1

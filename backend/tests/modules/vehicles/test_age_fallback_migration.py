"""T03 — Backfill correctness for the vehicle-age-fallback Alembic migration.

The migration adds ``vehicle_age_years_source`` (Text NULL) to
``vehicle_snapshots`` AND backfills BOTH ``vehicle_age_years`` and
``vehicle_age_years_source`` for every existing row via a single SQL
``UPDATE ... CASE WHEN`` statement. This test verifies the SQL semantics
end-to-end on the testcontainer Postgres without invoking
``alembic.command`` (so the test stays fast and independent of the
revision-id discovery dance).

Coverage matrix (REQ-3 + REQ-6 acceptance):

* All 8 (``gamybos_metai`` x ``pirm_reg_data`` x ``pirm_reg_data_lt``)
  presence combinations represented as hand-crafted rows.
* Pre-migration sentinel values on ``vehicle_age_years`` /
  ``vehicle_age_years_source`` are deliberately wrong (-999 /
  ``'pre-migration-marker'``) so a passing post-state proves the UPDATE
  actually overwrote them rather than the row happening to match
  expected output by chance.
* The CASE-WHEN branch order is verified against
  ``compute_derived_columns``' Python if/elif ladder line-by-line via
  the source-priority assertions.
* Row count before == row count after (REQ-6 acceptance: no data loss).
* DOWN-direction test: after applying UP, run the DOWN UPDATE + DROP
  COLUMN and assert ``vehicle_age_years`` for rows where
  ``gamybos_metai IS NULL`` is now NULL again, restoring the strict
  pre-migration semantic per REQ-2 acceptance.

The test imports the UP / DOWN SQL bodies as module-level constants
from the migration revision file so the byte sequence executed by the
test matches what Alembic runs in production. A drift between the two
forms surfaces as a red test, not a silent data discrepancy between
backfilled rows and freshly-ingested rows.
"""

from __future__ import annotations

import importlib
import pathlib
from datetime import date
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Resolve the migration revision file by glob and import its SQL constants.
# ---------------------------------------------------------------------------

_BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[3]
_VERSIONS_DIR = _BACKEND_ROOT / "alembic" / "versions"


def _find_age_fallback_migration() -> pathlib.Path:
    """Return the single age-fallback migration file."""
    candidates = sorted(_VERSIONS_DIR.glob("*_vehicle_age_fallback_source_column.py"))
    assert len(candidates) == 1, (
        f"Expected exactly one age-fallback migration, found {candidates!r}"
    )
    return candidates[0]


def _import_migration_module():
    """Import the migration revision module so its module-level constants
    (``UP_BACKFILL_SQL`` / ``DOWN_BACKFILL_SQL``) are accessible by name.

    Imports via the file path's stem so a future revision-id rebase
    doesn't require touching this test.
    """
    path = _find_age_fallback_migration()
    spec = importlib.util.spec_from_file_location(  # type: ignore[attr-defined]
        f"alembic_age_fallback_{path.stem}", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)  # type: ignore[attr-defined]
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def migration_module():
    """Import the migration module once per test module."""
    return _import_migration_module()


# ---------------------------------------------------------------------------
# Hand-crafted fixture rows covering all 8 source-presence combinations.
# ---------------------------------------------------------------------------
#
# snapshot_date is fixed to 2026-01-01 so the year arithmetic
# (snapshot_year - source_year) is non-trivial across all 3 tiers.
#
# Each row carries a unique ``rida`` integer so the row_hash differs and
# we can identify rows in assertions without relying on PK ordering. The
# row_hash itself is just ``bytes(32)`` shifted by the row index — the
# test does not exercise the production hashing logic, only the UPDATE.
#
# Field columns left at NULL on a given row mean "this source tier is
# absent on that row"; the (gamybos_metai, pirm_reg_data,
# pirm_reg_data_lt) combination chosen for each row is documented in
# the inline comment.

_SNAPSHOT_DATE = date(2026, 1, 1)

# Fixture rows as a list of dicts. ``expected_age`` and
# ``expected_source`` capture the post-UPDATE expected values per row so
# the assertion section reads as a truth-table.
#
# The 8 distinct (gamybos_metai present?, pirm_reg_data present?,
# pirm_reg_data_lt present?) buckets, in order:
# 1. (T, T, T) — all three present, gamybos_metai wins.
# 2. (T, T, F) — gamybos + pirm_reg_data, gamybos_metai wins.
# 3. (T, F, T) — gamybos + pirm_reg_data_lt, gamybos_metai wins.
# 4. (T, F, F) — gamybos only.
# 5. (F, T, T) — pirm_reg_data + pirm_reg_data_lt, pirm_reg_data wins.
# 6. (F, T, F) — pirm_reg_data only.
# 7. (F, F, T) — pirm_reg_data_lt only.
# 8. (F, F, F) — all absent → both columns NULL.
#
# A 9th & 10th row are added with cross-year-boundary edge cases (a
# pirm_reg_data dated late-2025 still produces age=1 since both years
# differ; a pirm_reg_data_lt dated 2026 itself produces age=0).

_FIXTURE_ROWS = [
    # 1. (T, T, T) — gamybos wins.
    {
        "rida": 1,
        "gamybos_metai": 2018,
        "pirm_reg_data": date(2019, 6, 1),
        "pirm_reg_data_lt": date(2020, 3, 15),
        "expected_age": 8,  # 2026 - 2018
        "expected_source": "gamybos_metai",
    },
    # 2. (T, T, F).
    {
        "rida": 2,
        "gamybos_metai": 2010,
        "pirm_reg_data": date(2012, 1, 1),
        "pirm_reg_data_lt": None,
        "expected_age": 16,
        "expected_source": "gamybos_metai",
    },
    # 3. (T, F, T).
    {
        "rida": 3,
        "gamybos_metai": 2005,
        "pirm_reg_data": None,
        "pirm_reg_data_lt": date(2008, 5, 5),
        "expected_age": 21,
        "expected_source": "gamybos_metai",
    },
    # 4. (T, F, F).
    {
        "rida": 4,
        "gamybos_metai": 2000,
        "pirm_reg_data": None,
        "pirm_reg_data_lt": None,
        "expected_age": 26,
        "expected_source": "gamybos_metai",
    },
    # 5. (F, T, T) — pirm_reg_data wins (gamybos absent).
    {
        "rida": 5,
        "gamybos_metai": None,
        "pirm_reg_data": date(2015, 4, 10),
        "pirm_reg_data_lt": date(2017, 8, 3),
        "expected_age": 11,  # 2026 - 2015
        "expected_source": "pirm_reg_data",
    },
    # 6. (F, T, F).
    {
        "rida": 6,
        "gamybos_metai": None,
        "pirm_reg_data": date(2020, 7, 1),
        "pirm_reg_data_lt": None,
        "expected_age": 6,
        "expected_source": "pirm_reg_data",
    },
    # 7. (F, F, T) — pirm_reg_data_lt wins (only fallback).
    {
        "rida": 7,
        "gamybos_metai": None,
        "pirm_reg_data": None,
        "pirm_reg_data_lt": date(2014, 11, 30),
        "expected_age": 12,
        "expected_source": "pirm_reg_data_lt",
    },
    # 8. (F, F, F) — all absent, both columns NULL.
    {
        "rida": 8,
        "gamybos_metai": None,
        "pirm_reg_data": None,
        "pirm_reg_data_lt": None,
        "expected_age": None,
        "expected_source": None,
    },
    # 9. Cross-year-boundary edge: pirm_reg_data in late 2025 → age 1.
    {
        "rida": 9,
        "gamybos_metai": None,
        "pirm_reg_data": date(2025, 12, 31),
        "pirm_reg_data_lt": None,
        "expected_age": 1,  # year(2026) - year(2025) = 1
        "expected_source": "pirm_reg_data",
    },
    # 10. Same-year-as-snapshot: pirm_reg_data_lt in 2026 → age 0.
    {
        "rida": 10,
        "gamybos_metai": None,
        "pirm_reg_data": None,
        "pirm_reg_data_lt": date(2026, 1, 1),
        "expected_age": 0,
        "expected_source": "pirm_reg_data_lt",
    },
]


# ---------------------------------------------------------------------------
# Helpers to set up the schema in the testcontainer DB.
# ---------------------------------------------------------------------------


async def _add_age_source_column_if_missing(session: AsyncSession) -> None:
    """Ensure ``vehicle_age_years_source`` exists on the testcontainer
    schema before the UP backfill runs.

    The fixture-side ``Base.metadata.create_all`` already creates this
    column from the ORM declaration (T02 added it), so this is a
    defensive no-op when the column is present and an ADD when it is
    not. The migration's UP body in production runs ``op.add_column``
    BEFORE the UPDATE — we mirror that ordering here so the fixture's
    starting state matches "head minus this revision" semantics.
    """
    result = await session.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'vehicle_snapshots' "
            "AND column_name = 'vehicle_age_years_source'"
        )
    )
    if result.first() is None:
        await session.execute(
            text(
                "ALTER TABLE vehicle_snapshots "
                "ADD COLUMN vehicle_age_years_source TEXT NULL"
            )
        )


async def _insert_fixture_rows(session: AsyncSession) -> None:
    """Insert the 10 hand-crafted fixture rows with sentinel pre-migration
    values on the columns the UPDATE is supposed to overwrite.

    Sentinel values:
    - ``vehicle_age_years = -999`` (a value the production UPDATE would
      never produce — proves the row was actually rewritten).
    - ``vehicle_age_years_source = 'pre-migration-marker'`` (similarly
      outside the closed value set ``{'gamybos_metai', 'pirm_reg_data',
      'pirm_reg_data_lt', NULL}``).

    Identity / metadata columns get filler values just sufficient to
    satisfy NOT NULL constraints. The 32-byte ``row_hash`` and
    ``soft_identity_hash`` are generated from the ``rida`` index so each
    row is unique on the (snapshot_date, row_hash) PK.
    """
    for row in _FIXTURE_ROWS:
        rida = row["rida"]
        # Build distinct 32-byte BYTEA values so PK uniqueness holds.
        row_hash_hex = f"{rida:064x}"
        soft_hash_hex = f"{rida + 100:064x}"

        await session.execute(
            text(
                """
                INSERT INTO vehicle_snapshots (
                    snapshot_date, row_hash, soft_identity_hash,
                    is_anonymized, soft_identity_collision_count,
                    rida, gamybos_metai, pirm_reg_data, pirm_reg_data_lt,
                    vehicle_age_years, vehicle_age_years_source
                ) VALUES (
                    :snapshot_date,
                    decode(:row_hash, 'hex'),
                    decode(:soft_hash, 'hex'),
                    false, 1,
                    :rida, :gamybos_metai, :pirm_reg_data, :pirm_reg_data_lt,
                    -999, 'pre-migration-marker'
                )
                """
            ),
            {
                "snapshot_date": _SNAPSHOT_DATE,
                "row_hash": row_hash_hex,
                "soft_hash": soft_hash_hex,
                "rida": rida,
                "gamybos_metai": row["gamybos_metai"],
                "pirm_reg_data": row["pirm_reg_data"],
                "pirm_reg_data_lt": row["pirm_reg_data_lt"],
            },
        )


# ---------------------------------------------------------------------------
# Test 1: UP backfill correctness — age + source per row, all 10 buckets.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_up_backfill_sets_age_and_source_per_row(
    async_db_session: AsyncSession,
    migration_module,
) -> None:
    """REQ-3 + REQ-6: the UP backfill ``UPDATE`` produces correct
    ``(vehicle_age_years, vehicle_age_years_source)`` for every fixture row
    AND row count is unchanged.
    """
    await _add_age_source_column_if_missing(async_db_session)
    await _insert_fixture_rows(async_db_session)

    count_before = (
        await async_db_session.execute(text("SELECT count(*) FROM vehicle_snapshots"))
    ).scalar_one()
    assert count_before == len(_FIXTURE_ROWS)

    # Run the UP backfill exactly as the migration does in production.
    await async_db_session.execute(text(migration_module.UP_BACKFILL_SQL))

    # Pull back the (rida, age, source) tuple per row for assertion.
    rows = (
        await async_db_session.execute(
            text(
                "SELECT rida, vehicle_age_years, vehicle_age_years_source "
                "FROM vehicle_snapshots ORDER BY rida"
            )
        )
    ).all()

    actual = {r[0]: (r[1], r[2]) for r in rows}
    expected = {
        row["rida"]: (row["expected_age"], row["expected_source"])
        for row in _FIXTURE_ROWS
    }
    assert actual == expected, (
        f"UP backfill produced wrong (age, source) per row.\n"
        f"  expected: {expected!r}\n"
        f"  actual:   {actual!r}"
    )

    # REQ-6 acceptance: no data loss.
    count_after = (
        await async_db_session.execute(text("SELECT count(*) FROM vehicle_snapshots"))
    ).scalar_one()
    assert count_after == count_before


# ---------------------------------------------------------------------------
# Test 2: UP backfill overwrites the sentinel pre-migration values.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_up_backfill_overwrites_sentinel_values(
    async_db_session: AsyncSession,
    migration_module,
) -> None:
    """Defensive: the sentinel pre-migration values (-999 /
    'pre-migration-marker') MUST be gone after the UPDATE.

    A future regression where the CASE-WHEN forgets a tier would leave
    rows with the marker still set, and the per-row truth-table test
    above might still pass by coincidence (e.g. if the new value
    happened to match -999 mathematically). This test pins the
    overwrite property explicitly.
    """
    await _add_age_source_column_if_missing(async_db_session)
    await _insert_fixture_rows(async_db_session)

    await async_db_session.execute(text(migration_module.UP_BACKFILL_SQL))

    sentinels = (
        await async_db_session.execute(
            text(
                "SELECT count(*) FROM vehicle_snapshots "
                "WHERE vehicle_age_years = -999 "
                "OR vehicle_age_years_source = 'pre-migration-marker'"
            )
        )
    ).scalar_one()
    assert sentinels == 0, (
        f"{sentinels} rows still hold pre-migration sentinel values "
        "after UP backfill — the UPDATE did not overwrite all rows."
    )


# ---------------------------------------------------------------------------
# Test 3: DOWN backfill restores strict-gamybos_metai semantic.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_down_backfill_restores_strict_gamybos_semantic(
    async_db_session: AsyncSession,
    migration_module,
) -> None:
    """REQ-2 acceptance: after applying UP then DOWN, the schema is in a
    shape the previous Alembic head expects.

    Specifically:
    - rows where ``gamybos_metai IS NOT NULL`` keep
      ``vehicle_age_years = snapshot_year - gamybos_metai``;
    - rows where ``gamybos_metai IS NULL`` have ``vehicle_age_years = NULL``
      regardless of which tier the UP step had filled it from;
    - the ``vehicle_age_years_source`` column is dropped by the DOWN
      ``DROP COLUMN`` step (verified by the column-disappearance check).
    """
    await _add_age_source_column_if_missing(async_db_session)
    await _insert_fixture_rows(async_db_session)

    # UP first to bring the table into the post-fallback shape.
    await async_db_session.execute(text(migration_module.UP_BACKFILL_SQL))

    # Sanity: the pirm_reg_data-only row (rida=6, age=6, gamybos NULL)
    # is currently populated. Down should null it out.
    sanity = (
        await async_db_session.execute(
            text("SELECT vehicle_age_years FROM vehicle_snapshots WHERE rida = 6")
        )
    ).scalar_one()
    assert sanity == 6

    # Run the DOWN UPDATE first — restores strict semantic.
    await async_db_session.execute(text(migration_module.DOWN_BACKFILL_SQL))

    rows = (
        await async_db_session.execute(
            text(
                "SELECT rida, gamybos_metai, vehicle_age_years "
                "FROM vehicle_snapshots ORDER BY rida"
            )
        )
    ).all()
    for rida, gamybos_metai, age in rows:
        if gamybos_metai is None:
            assert age is None, (
                f"DOWN UPDATE left vehicle_age_years={age!r} on rida={rida} "
                f"where gamybos_metai IS NULL — strict semantic violated."
            )
        else:
            assert age == _SNAPSHOT_DATE.year - gamybos_metai, (
                f"DOWN UPDATE produced wrong age on rida={rida} "
                f"(gamybos_metai={gamybos_metai}, got age={age})"
            )

    # Then drop the column (mirrors the migration's DOWN ordering:
    # UPDATE first, then DROP COLUMN).
    await async_db_session.execute(
        text("ALTER TABLE vehicle_snapshots DROP COLUMN vehicle_age_years_source")
    )

    column_present = (
        await async_db_session.execute(
            text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'vehicle_snapshots' "
                "AND column_name = 'vehicle_age_years_source'"
            )
        )
    ).first()
    assert column_present is None, (
        "vehicle_age_years_source column should be gone after DOWN."
    )


# ---------------------------------------------------------------------------
# Test 4: migration file structural / text assertions.
# ---------------------------------------------------------------------------


def test_migration_file_has_required_structure() -> None:
    """The migration file ships the 4 required pieces:

    1. ``UP_BACKFILL_SQL`` module-level constant.
    2. ``DOWN_BACKFILL_SQL`` module-level constant.
    3. An ``op.add_column('vehicle_snapshots', ...)`` adding the new
       Text NULL column in ``upgrade()``.
    4. An ``op.drop_column('vehicle_snapshots', 'vehicle_age_years_source')``
       call in ``downgrade()``.
    """
    text_body = _find_age_fallback_migration().read_text()

    assert "UP_BACKFILL_SQL" in text_body, (
        "Migration must expose UP_BACKFILL_SQL as a module-level constant "
        "so the test imports the same SQL the migration runs."
    )
    assert "DOWN_BACKFILL_SQL" in text_body, (
        "Migration must expose DOWN_BACKFILL_SQL as a module-level constant."
    )
    # Quote-style + whitespace agnostic: the migration file may be
    # ruff-formatted with double quotes and a multi-line call style.
    # Collapse runs of whitespace in the source text so the substring
    # match isn't sensitive to the formatter's choices.
    import re

    collapsed = re.sub(r"\s+", " ", text_body)
    assert (
        'op.add_column( "vehicle_snapshots",' in collapsed
        or 'op.add_column("vehicle_snapshots",' in collapsed
        or "op.add_column( 'vehicle_snapshots'," in collapsed
        or "op.add_column('vehicle_snapshots'," in collapsed
    ), "upgrade() must add the column via op.add_column."
    assert "vehicle_age_years_source" in text_body
    assert "sa.Text()" in text_body, (
        "Column type must be sa.Text() per REQ-2 (no Postgres ENUM)."
    )
    assert (
        'op.drop_column("vehicle_snapshots", "vehicle_age_years_source")' in collapsed
        or "op.drop_column('vehicle_snapshots', 'vehicle_age_years_source')" in collapsed
    ), "downgrade() must drop the column via op.drop_column."


def test_migration_up_sql_uses_three_tier_case_when(migration_module) -> None:
    """REQ-6 + design.md § 'Backfill SQL': the UP SQL's CASE-WHEN order
    MUST match ``compute_derived_columns``' if/elif ladder line-by-line:
    gamybos_metai → pirm_reg_data → pirm_reg_data_lt → NULL.
    """
    sql = migration_module.UP_BACKFILL_SQL

    # Expected anchor substrings (whitespace-flexible — we just confirm
    # the three branches and their order).
    gamybos_idx = sql.index("gamybos_metai IS NOT NULL")
    pirm_reg_idx = sql.index("pirm_reg_data IS NOT NULL")
    pirm_reg_lt_idx = sql.index("pirm_reg_data_lt IS NOT NULL")

    assert gamybos_idx < pirm_reg_idx < pirm_reg_lt_idx, (
        f"CASE-WHEN branches must be ordered "
        "gamybos_metai → pirm_reg_data → pirm_reg_data_lt; "
        f"got positions g={gamybos_idx} pr={pirm_reg_idx} prl={pirm_reg_lt_idx}"
    )

    # All three source-label literals must appear (the second CASE that
    # populates vehicle_age_years_source).
    for literal in ("'gamybos_metai'", "'pirm_reg_data'", "'pirm_reg_data_lt'"):
        assert literal in sql, f"Missing source label {literal!r} in UP SQL"

    # snapshot_date year extraction is per-row (not hard-coded).
    assert "EXTRACT(YEAR FROM snapshot_date)" in sql, (
        "REQ-3 acceptance: snapshot_year must be derived per row from "
        "EXTRACT(YEAR FROM snapshot_date)."
    )


def test_migration_down_sql_restores_strict_gamybos(migration_module) -> None:
    """The DOWN SQL must restore the strict pre-fallback semantic:
    ``vehicle_age_years = snapshot_year - gamybos_metai`` when
    ``gamybos_metai IS NOT NULL``, ELSE NULL.
    """
    sql = migration_module.DOWN_BACKFILL_SQL
    assert "gamybos_metai IS NOT NULL" in sql
    assert "ELSE NULL" in sql
    # The DOWN must not mention the other source columns — that would
    # mean the strict semantic isn't restored.
    assert "pirm_reg_data" not in sql, (
        "DOWN must restore strict-gamybos_metai semantic only — no fallback."
    )


def test_migration_chains_to_vehicles_revision() -> None:
    """The age-fallback migration MUST chain off ``a278cfc66b69`` (the
    vehicles ingestion migration) so the head linearises.
    """
    text_body = _find_age_fallback_migration().read_text()
    assert "down_revision" in text_body
    assert ("'a278cfc66b69'" in text_body) or ('"a278cfc66b69"' in text_body), (
        "down_revision must point at the vehicles-ingestion migration."
    )

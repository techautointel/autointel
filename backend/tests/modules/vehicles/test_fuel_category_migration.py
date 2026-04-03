"""T03 — Backfill correctness for the fuel-category-derivation Alembic migration.

The migration adds ``fuel_category`` (Text NULL) and ``fuel_category_source``
(Text NULL) to ``vehicle_snapshots`` AND backfills both columns for every
existing row via a single SQL ``UPDATE ... CASE WHEN`` statement that mirrors
``compute_fuel_category``'s if/elif precedence ladder line-by-line.

Coverage matrix (REQ-3 + REQ-6 acceptance):

* All 8 buckets represented as hand-crafted rows
  (``no_engine`` / ``electric`` / ``hybrid`` / ``diesel`` / ``petrol`` /
  ``petrol_gas`` / ``ice_unspecified`` / ``unknown``).
* Precedence edge cases per REQ-6 acceptance: trailer-with-displacement
  still buckets as ``no_engine``; EV-with-stray-DEGALAI still buckets as
  ``electric``; hybrid-with-clean-DEGALAI still buckets as ``hybrid``;
  pure-EV-by-power (``galia_elektr > 0``, displacement absent) still buckets
  as ``electric`` via ``galia_elektr`` source label.
* The Lithuanian-collation edge: a row whose DEGALAI lookup code is the
  literal ``'Gamtinės_dujos'`` (with the ``ė`` character) buckets as
  ``petrol_gas`` from the SQL backfill.
* Pre-migration sentinel values on both new columns
  (``'PRE-MIGRATION-SENTINEL'`` / ``'pre-migration-source'``) are deliberately
  outside the closed value set so a passing post-state proves the UPDATE
  actually overwrote them.
* Byte-equivalence (REQ-6): for every fixture row, the SQL backfill output
  matches ``compute_fuel_category(...)`` when invoked with the equivalent raw
  inputs. A drift between the two surfaces here as a red test, not a silent
  data discrepancy between backfilled rows and freshly-ingested rows.
* Row count before == row count after (REQ-6 acceptance: no data loss).
* DOWN-direction test: after applying UP, drop both columns and assert they
  no longer exist on the live DB schema (reflected from
  ``information_schema.columns``).

The test imports the ``UP_BACKFILL_SQL`` module-level constant from the
migration revision file so the byte sequence executed by the test matches
what Alembic runs in production. The DOWN logic is a literal pair of DROP
COLUMN operations the test invokes inline (no DOWN constant needed — the
migration's DOWN body is just the two ``op.drop_column`` calls).
"""

from __future__ import annotations

import importlib.util
import pathlib
from datetime import date
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import text

from app.modules.vehicles.services import compute_fuel_category

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Resolve the migration revision file by glob and import its SQL constants.
# ---------------------------------------------------------------------------

_BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[3]
_VERSIONS_DIR = _BACKEND_ROOT / "alembic" / "versions"


def _find_fuel_category_migration() -> pathlib.Path:
    """Return the single fuel-category-derivation migration file."""
    candidates = sorted(_VERSIONS_DIR.glob("*_fuel_category_derivation.py"))
    assert len(candidates) == 1, (
        f"Expected exactly one fuel-category migration, found {candidates!r}"
    )
    return candidates[0]


def _import_migration_module():
    """Import the migration revision module so its module-level constant
    (``UP_BACKFILL_SQL``) is accessible by name.

    Imports via the file path's stem so a future revision-id rebase doesn't
    require touching this test.
    """
    path = _find_fuel_category_migration()
    spec = importlib.util.spec_from_file_location(
        f"alembic_fuel_category_{path.stem}", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def migration_module():
    """Import the migration module once per test module."""
    return _import_migration_module()


# ---------------------------------------------------------------------------
# Hand-crafted fixture rows covering all 8 buckets + precedence edges.
# ---------------------------------------------------------------------------
#
# The ``raw`` dict captures the equivalent ``compute_fuel_category`` keyword
# arguments so the byte-equivalence test invokes the Python helper with the
# same logical inputs that the SQL backfill computes from the lookup-FK
# columns. The fixture row is materialised in ``vehicle_snapshots`` via the
# ``kategorija_klase_id`` / ``elektrine_tp_id`` / ``degalai_id`` /
# ``hibridines_tp_kategorija_id`` columns mapped from the ``raw`` codes by
# the lookup-table seed.
#
# ``rida`` carries a unique integer per row so each row has a distinct
# row_hash and PK identity.

_SNAPSHOT_DATE = date(2026, 1, 1)


# Lookup codes referenced by the SQL backfill — must be pre-seeded into
# the lookup tables so the JOINs resolve. Order is irrelevant; uniqueness
# matters per the lookup tables' UNIQUE(code) constraint.
_KATEGORIJA_KLASE_CODES: tuple[str, ...] = ("O1", "O2", "O3", "O4", "M1", "N1")
_ELEKTRINE_TP_CODES: tuple[str, ...] = ("Y", "N")
_DEGALAI_CODES: tuple[str, ...] = (
    "Dyzelinas",
    "Benzinas",
    "Suskystintos_dujos",
    "Gamtinės_dujos",
    "Benzinas / Dujos",
    "--",
)
_HIBRIDINES_CODES: tuple[str, ...] = ("NOVC-HEV", "OVC-HEV", "OVC-FCHV")


# Each fixture row is described by:
#   - case_id: short label for assertion failure output
#   - rida: unique int → distinct row_hash
#   - codes: dict of lookup codes (str|None) per FK column
#   - darbinis_turis / galia_elektr: numeric source-row inputs
#   - expected_category / expected_source: post-backfill values
_FIXTURE_ROWS: list[dict[str, Any]] = [
    # ---- Bucket 1: no_engine (trailers) ------------------------------------
    {
        "case_id": "1a-trailer-O1",
        "rida": 1,
        "kategorija_klase_code": "O1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": None,
        "darbinis_turis": None,
        "galia_elektr": None,
        "expected_category": "no_engine",
        "expected_source": "kategorija_klase",
    },
    {
        # Precedence edge: trailer with stray displacement still no_engine.
        "case_id": "1b-trailer-O2-with-displacement",
        "rida": 2,
        "kategorija_klase_code": "O2",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": None,
        "darbinis_turis": 2000,
        "galia_elektr": None,
        "expected_category": "no_engine",
        "expected_source": "kategorija_klase",
    },
    # ---- Bucket 2: electric via ELEKTRINE_TP=Y -----------------------------
    {
        "case_id": "2a-elektrine-Y",
        "rida": 3,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": "Y",
        "hibridines_tp_kategorija_code": None,
        "degalai_code": None,
        "darbinis_turis": None,
        "galia_elektr": None,
        "expected_category": "electric",
        "expected_source": "elektrine_tp",
    },
    {
        # Precedence edge: EV with stray DEGALAI=Benzinas still electric.
        "case_id": "2b-EV-with-stray-DEGALAI",
        "rida": 4,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": "Y",
        "hibridines_tp_kategorija_code": None,
        "degalai_code": "Benzinas",
        "darbinis_turis": None,
        "galia_elektr": None,
        "expected_category": "electric",
        "expected_source": "elektrine_tp",
    },
    # ---- Bucket 3: electric via GALIA_ELEKTR > 0 (no displacement) ---------
    {
        "case_id": "3a-galia-elektr-only",
        "rida": 5,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": None,
        "darbinis_turis": None,
        "galia_elektr": 150.0,
        "expected_category": "electric",
        "expected_source": "galia_elektr",
    },
    {
        # darbinis_turis = 0 (NOT positive) is still pure-EV via galia_elektr.
        "case_id": "3b-galia-elektr-with-zero-displacement",
        "rida": 6,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": None,
        "darbinis_turis": 0,
        "galia_elektr": 75.0,
        "expected_category": "electric",
        "expected_source": "galia_elektr",
    },
    # ---- Bucket 4: hybrid (HIBRIDINES_TP_KATEGORIJA non-null) --------------
    {
        "case_id": "4a-hybrid-NOVC-HEV",
        "rida": 7,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": "NOVC-HEV",
        "degalai_code": None,
        "darbinis_turis": None,
        "galia_elektr": None,
        "expected_category": "hybrid",
        "expected_source": "hibridines_tp_kategorija",
    },
    {
        # Precedence edge: hybrid with clean DEGALAI=Dyzelinas still hybrid.
        "case_id": "4b-hybrid-with-clean-DEGALAI",
        "rida": 8,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": "OVC-HEV",
        "degalai_code": "Dyzelinas",
        "darbinis_turis": 1968,
        "galia_elektr": None,
        "expected_category": "hybrid",
        "expected_source": "hibridines_tp_kategorija",
    },
    # ---- Bucket 5: diesel ---------------------------------------------------
    {
        "case_id": "5a-diesel",
        "rida": 9,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": "Dyzelinas",
        "darbinis_turis": 1968,
        "galia_elektr": None,
        "expected_category": "diesel",
        "expected_source": "degalai",
    },
    # ---- Bucket 6: petrol --------------------------------------------------
    {
        "case_id": "6a-petrol",
        "rida": 10,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": "Benzinas",
        "darbinis_turis": 1598,
        "galia_elektr": None,
        "expected_category": "petrol",
        "expected_source": "degalai",
    },
    # ---- Bucket 7: petrol_gas (substring / Lithuanian collation) -----------
    {
        "case_id": "7a-petrol-gas-suskystintos",
        "rida": 11,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": "Suskystintos_dujos",
        "darbinis_turis": 2000,
        "galia_elektr": None,
        "expected_category": "petrol_gas",
        "expected_source": "degalai",
    },
    {
        # Lithuanian-collation edge: 'Gamtinės_dujos' with the 'ė' character.
        "case_id": "7b-petrol-gas-gamtines-collation",
        "rida": 12,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": "Gamtinės_dujos",
        "darbinis_turis": 2000,
        "galia_elektr": None,
        "expected_category": "petrol_gas",
        "expected_source": "degalai",
    },
    {
        # Composite bi-fuel label "Benzinas / Dujos" hits %Dujos% LIKE.
        "case_id": "7c-petrol-gas-composite-bi-fuel",
        "rida": 13,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": "Benzinas / Dujos",
        "darbinis_turis": 1798,
        "galia_elektr": None,
        "expected_category": "petrol_gas",
        "expected_source": "degalai",
    },
    # ---- Bucket 8: ice_unspecified (positive displacement, no DEGALAI) -----
    {
        "case_id": "8a-ice-unspecified",
        "rida": 14,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": None,
        "darbinis_turis": 1968,
        "galia_elektr": None,
        "expected_category": "ice_unspecified",
        "expected_source": "darbinis_turis",
    },
    {
        # ICE with the publisher's "--" sentinel for DEGALAI still ICE.
        # ('--' is in the lookup as a code; the precedence ladder in the
        # SQL doesn't match it on Dyzelinas / Benzinas / *Dujos*, so it
        # falls through to darbinis_turis > 0.)
        "case_id": "8b-ice-unspecified-with-sentinel-DEGALAI",
        "rida": 15,
        "kategorija_klase_code": "M1",
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": "--",
        "darbinis_turis": 1598,
        "galia_elektr": None,
        "expected_category": "ice_unspecified",
        "expected_source": "darbinis_turis",
    },
    # ---- Bucket 9: unknown (no signal at all) ------------------------------
    {
        "case_id": "9a-unknown-empty-row",
        "rida": 16,
        "kategorija_klase_code": None,
        "elektrine_tp_code": None,
        "hibridines_tp_kategorija_code": None,
        "degalai_code": None,
        "darbinis_turis": None,
        "galia_elektr": None,
        "expected_category": "unknown",
        "expected_source": None,
    },
]


# ---------------------------------------------------------------------------
# Helpers to set up the schema in the testcontainer DB.
# ---------------------------------------------------------------------------


async def _add_fuel_columns_if_missing(session: AsyncSession) -> None:
    """Ensure ``fuel_category`` + ``fuel_category_source`` exist before the
    UP backfill runs.

    The fixture-side ``Base.metadata.create_all`` already creates these from
    the ORM declaration (T02 added them), so this is a defensive no-op when
    the columns are present and an ADD when they are not. The migration's
    UP body in production runs ``op.add_column`` BEFORE the UPDATE — we
    mirror that ordering here so the fixture's starting state matches
    "head minus this revision" semantics.
    """
    for col in ("fuel_category", "fuel_category_source"):
        result = await session.execute(
            text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'vehicle_snapshots' "
                "AND column_name = :col"
            ),
            {"col": col},
        )
        if result.first() is None:
            await session.execute(
                text(f"ALTER TABLE vehicle_snapshots ADD COLUMN {col} TEXT NULL")
            )


async def _seed_lookup_rows(session: AsyncSession) -> dict[str, dict[str, int]]:
    """Insert all lookup-table rows referenced by the fixture and return a
    nested ``{table_name: {code: id}}`` map for the row-INSERT step.

    Each lookup table follows the uniform ``id``/``code``/``description_en``/
    ``description_lt``/``sort_order`` shape; only ``code`` is NOT NULL so we
    insert the bare minimum.
    """
    lookups: dict[str, tuple[str, ...]] = {
        "kategorija_klase": _KATEGORIJA_KLASE_CODES,
        "elektrine_tp": _ELEKTRINE_TP_CODES,
        "degalai": _DEGALAI_CODES,
        "hibridines_tp_kategorija": _HIBRIDINES_CODES,
    }
    code_id_map: dict[str, dict[str, int]] = {}
    for table_name, codes in lookups.items():
        code_id_map[table_name] = {}
        for code in codes:
            # ``table_name`` is bound to a hardcoded literal from the
            # ``lookups`` dict above (NOT user input) — the f-string
            # interpolation is safe. Ruff's S608 rule flags any f-string
            # in a SQL context, so we silence it here with a narrow noqa.
            stmt = f"INSERT INTO {table_name} (code) VALUES (:code) RETURNING id"  # noqa: S608
            row = (await session.execute(text(stmt), {"code": code})).first()
            assert row is not None
            code_id_map[table_name][code] = row[0]
    return code_id_map


async def _insert_fixture_rows(
    session: AsyncSession, code_id_map: dict[str, dict[str, int]]
) -> None:
    """Insert the hand-crafted fixture rows with sentinel pre-migration
    values on the columns the UPDATE is supposed to overwrite.

    Sentinel values:
    - ``fuel_category = 'PRE-MIGRATION-SENTINEL'`` (deliberately outside the
      8-string closed whitelist).
    - ``fuel_category_source = 'pre-migration-source'`` (deliberately outside
      the 6-string closed whitelist).

    Identity / metadata columns get filler values just sufficient to
    satisfy NOT NULL constraints.
    """
    for row in _FIXTURE_ROWS:
        rida = row["rida"]
        row_hash_hex = f"{rida:064x}"
        soft_hash_hex = f"{rida + 1000:064x}"

        kk_code = row["kategorija_klase_code"]
        et_code = row["elektrine_tp_code"]
        dg_code = row["degalai_code"]
        htk_code = row["hibridines_tp_kategorija_code"]

        kk_id = code_id_map["kategorija_klase"][kk_code] if kk_code else None
        et_id = code_id_map["elektrine_tp"][et_code] if et_code else None
        dg_id = code_id_map["degalai"][dg_code] if dg_code else None
        htk_id = code_id_map["hibridines_tp_kategorija"][htk_code] if htk_code else None

        await session.execute(
            text(
                """
                INSERT INTO vehicle_snapshots (
                    snapshot_date, row_hash, soft_identity_hash,
                    is_anonymized, soft_identity_collision_count,
                    rida,
                    kategorija_klase_id, elektrine_tp_id,
                    degalai_id, hibridines_tp_kategorija_id,
                    darbinis_turis, galia_elektr,
                    fuel_category, fuel_category_source
                ) VALUES (
                    :snapshot_date,
                    decode(:row_hash, 'hex'),
                    decode(:soft_hash, 'hex'),
                    false, 1,
                    :rida,
                    :kk_id, :et_id,
                    :dg_id, :htk_id,
                    :darbinis_turis, :galia_elektr,
                    'PRE-MIGRATION-SENTINEL', 'pre-migration-source'
                )
                """
            ),
            {
                "snapshot_date": _SNAPSHOT_DATE,
                "row_hash": row_hash_hex,
                "soft_hash": soft_hash_hex,
                "rida": rida,
                "kk_id": kk_id,
                "et_id": et_id,
                "dg_id": dg_id,
                "htk_id": htk_id,
                "darbinis_turis": row["darbinis_turis"],
                "galia_elektr": row["galia_elektr"],
            },
        )


# ---------------------------------------------------------------------------
# Test 1: UP backfill correctness — category + source per row, all buckets.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_up_backfill_sets_fuel_category_and_source_per_row(
    async_db_session: AsyncSession,
    migration_module: Any,
) -> None:
    """REQ-3 + REQ-6: the UP backfill ``UPDATE`` produces correct
    ``(fuel_category, fuel_category_source)`` for every fixture row AND row
    count is unchanged.
    """
    await _add_fuel_columns_if_missing(async_db_session)
    code_id_map = await _seed_lookup_rows(async_db_session)
    await _insert_fixture_rows(async_db_session, code_id_map)

    count_before = (
        await async_db_session.execute(text("SELECT count(*) FROM vehicle_snapshots"))
    ).scalar_one()
    assert count_before == len(_FIXTURE_ROWS)

    # Run the UP backfill exactly as the migration does in production.
    await async_db_session.execute(text(migration_module.UP_BACKFILL_SQL))

    rows = (
        await async_db_session.execute(
            text(
                "SELECT rida, fuel_category, fuel_category_source "
                "FROM vehicle_snapshots ORDER BY rida"
            )
        )
    ).all()

    actual = {r[0]: (r[1], r[2]) for r in rows}
    expected = {
        row["rida"]: (row["expected_category"], row["expected_source"])
        for row in _FIXTURE_ROWS
    }
    assert actual == expected, (
        f"UP backfill produced wrong (category, source) per row.\n"
        f"  expected: {expected!r}\n"
        f"  actual:   {actual!r}"
    )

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
    migration_module: Any,
) -> None:
    """Defensive: the sentinel pre-migration values
    (``'PRE-MIGRATION-SENTINEL'`` / ``'pre-migration-source'``) MUST be gone
    after the UPDATE — both columns get fully overwritten on every row.
    """
    await _add_fuel_columns_if_missing(async_db_session)
    code_id_map = await _seed_lookup_rows(async_db_session)
    await _insert_fixture_rows(async_db_session, code_id_map)

    await async_db_session.execute(text(migration_module.UP_BACKFILL_SQL))

    sentinels = (
        await async_db_session.execute(
            text(
                "SELECT count(*) FROM vehicle_snapshots "
                "WHERE fuel_category = 'PRE-MIGRATION-SENTINEL' "
                "OR fuel_category_source = 'pre-migration-source'"
            )
        )
    ).scalar_one()
    assert sentinels == 0, (
        f"{sentinels} rows still hold pre-migration sentinel values after "
        "UP backfill — the UPDATE did not overwrite all rows."
    )


# ---------------------------------------------------------------------------
# Test 3: Byte-equivalence — SQL output == compute_fuel_category(...) output.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_up_backfill_matches_python_helper_byte_for_byte(
    async_db_session: AsyncSession,
    migration_module: Any,
) -> None:
    """REQ-6 byte-equivalence: for every fixture row, the post-UPDATE
    ``(fuel_category, fuel_category_source)`` MUST equal the pure-Python
    ``compute_fuel_category(...)`` output for the same logical inputs.

    This is the load-bearing parity check that pins the SQL CASE-WHEN
    ladder to the Python if/elif ladder. A future drift surfaces here as a
    red test, not a silent data discrepancy between backfilled rows and
    freshly-ingested rows.
    """
    await _add_fuel_columns_if_missing(async_db_session)
    code_id_map = await _seed_lookup_rows(async_db_session)
    await _insert_fixture_rows(async_db_session, code_id_map)

    await async_db_session.execute(text(migration_module.UP_BACKFILL_SQL))

    rows = (
        await async_db_session.execute(
            text(
                "SELECT rida, fuel_category, fuel_category_source "
                "FROM vehicle_snapshots ORDER BY rida"
            )
        )
    ).all()
    sql_outputs = {r[0]: (r[1], r[2]) for r in rows}

    for row in _FIXTURE_ROWS:
        python_category, python_source = compute_fuel_category(
            kategorija_klase_code=row["kategorija_klase_code"],
            elektrine_tp_code=row["elektrine_tp_code"],
            hibridines_tp_kategorija_code=row["hibridines_tp_kategorija_code"],
            degalai_code=row["degalai_code"],
            darbinis_turis=row["darbinis_turis"],
            galia_elektr=row["galia_elektr"],
        )
        sql_category, sql_source = sql_outputs[row["rida"]]
        assert (sql_category, sql_source) == (python_category, python_source), (
            f"Byte-equivalence violated on case {row['case_id']!r} "
            f"(rida={row['rida']}): SQL produced "
            f"({sql_category!r}, {sql_source!r}) but Python helper "
            f"produced ({python_category!r}, {python_source!r})."
        )


# ---------------------------------------------------------------------------
# Test 4: DOWN drops both columns.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_down_drops_both_fuel_columns(
    async_db_session: AsyncSession,
    migration_module: Any,
) -> None:
    """REQ-2 DOWN-direction: after applying UP and then dropping both
    columns (mirroring the migration's ``downgrade()``), both columns are
    gone from the live DB schema (verified via ``information_schema``,
    NOT the static ORM mapping).
    """
    await _add_fuel_columns_if_missing(async_db_session)
    code_id_map = await _seed_lookup_rows(async_db_session)
    await _insert_fixture_rows(async_db_session, code_id_map)

    await async_db_session.execute(text(migration_module.UP_BACKFILL_SQL))

    # Mirror the migration's downgrade(): drop both columns in reverse-
    # declaration order.
    await async_db_session.execute(
        text("ALTER TABLE vehicle_snapshots DROP COLUMN fuel_category_source")
    )
    await async_db_session.execute(
        text("ALTER TABLE vehicle_snapshots DROP COLUMN fuel_category")
    )

    for col in ("fuel_category", "fuel_category_source"):
        present = (
            await async_db_session.execute(
                text(
                    "SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = 'vehicle_snapshots' "
                    "AND column_name = :col"
                ),
                {"col": col},
            )
        ).first()
        assert present is None, f"{col} should be gone after DOWN."


# ---------------------------------------------------------------------------
# Test 5: migration file structural / text assertions.
# ---------------------------------------------------------------------------


def test_migration_file_has_required_structure() -> None:
    """The migration file ships the 4 required pieces:

    1. ``UP_BACKFILL_SQL`` module-level constant.
    2. Two ``op.add_column('vehicle_snapshots', ...)`` calls in
       ``upgrade()`` adding the new Text NULL columns.
    3. Two ``op.drop_column('vehicle_snapshots', ...)`` calls in
       ``downgrade()``.
    4. ``down_revision`` chains to the vehicle-age-fallback head
       (``4f0a9c75db47``).
    """
    text_body = _find_fuel_category_migration().read_text()

    assert "UP_BACKFILL_SQL" in text_body, (
        "Migration must expose UP_BACKFILL_SQL as a module-level constant "
        "so the test imports the same SQL the migration runs."
    )

    # Quote-style + whitespace agnostic structural matches.
    import re

    collapsed = re.sub(r"\s+", " ", text_body)
    for col in ("fuel_category", "fuel_category_source"):
        assert col in text_body, f"Migration must reference {col!r} column."
        assert (
            f'op.add_column( "vehicle_snapshots", sa.Column("{col}",' in collapsed
            or f'op.add_column("vehicle_snapshots", sa.Column("{col}",' in collapsed
        ), f"upgrade() must add {col} via op.add_column."
        assert (
            f'op.drop_column("vehicle_snapshots", "{col}")' in collapsed
            or f"op.drop_column('vehicle_snapshots', '{col}')" in collapsed
        ), f"downgrade() must drop {col} via op.drop_column."

    assert "sa.Text()" in text_body, (
        "Both new columns must be sa.Text() per REQ-2 (no Postgres ENUM)."
    )


def test_migration_chains_to_vehicle_age_fallback_revision() -> None:
    """The fuel-category-derivation migration MUST chain off the
    vehicle-age-fallback head (``4f0a9c75db47``) so the head linearises.
    """
    text_body = _find_fuel_category_migration().read_text()
    assert "down_revision" in text_body
    assert ('"4f0a9c75db47"' in text_body) or ("'4f0a9c75db47'" in text_body), (
        "down_revision must point at the vehicle-age-fallback migration."
    )


def test_migration_up_sql_uses_correct_case_when_order(migration_module: Any) -> None:
    """REQ-6 + design.md § 'Backfill SQL': the UP SQL's CASE-WHEN order
    MUST match ``compute_fuel_category``'s if/elif ladder line-by-line:
    no_engine → electric (elektrine_tp) → electric (galia_elektr) →
    hybrid → diesel → petrol → petrol_gas → ice_unspecified → unknown.

    We verify ordering by anchor-substring index positions inside the SQL
    string (whitespace-insensitive — the test only confirms each tier's
    distinguishing literal appears in the right relative order).
    """
    sql = migration_module.UP_BACKFILL_SQL

    # Anchor literals exclusive to each tier in branch-order.
    no_engine_idx = sql.index("'no_engine'")
    electric_first_idx = sql.index("'electric'")
    hybrid_idx = sql.index("'hybrid'")
    diesel_idx = sql.index("'diesel'")
    petrol_idx = sql.index("'petrol'")
    petrol_gas_idx = sql.index("'petrol_gas'")
    ice_idx = sql.index("'ice_unspecified'")
    unknown_idx = sql.index("'unknown'")

    assert (
        no_engine_idx
        < electric_first_idx
        < hybrid_idx
        < diesel_idx
        < petrol_idx
        < petrol_gas_idx
        < ice_idx
        < unknown_idx
    ), (
        "CASE-WHEN branches must be ordered "
        "no_engine → electric → hybrid → diesel → petrol → "
        "petrol_gas → ice_unspecified → unknown; got positions: "
        f"no_engine={no_engine_idx} electric={electric_first_idx} "
        f"hybrid={hybrid_idx} diesel={diesel_idx} petrol={petrol_idx} "
        f"petrol_gas={petrol_gas_idx} ice={ice_idx} unknown={unknown_idx}"
    )

    # All 6 source-label literals must appear (the second CASE that
    # populates fuel_category_source).
    for literal in (
        "'kategorija_klase'",
        "'elektrine_tp'",
        "'galia_elektr'",
        "'hibridines_tp_kategorija'",
        "'degalai'",
        "'darbinis_turis'",
    ):
        assert literal in sql, f"Missing source label {literal!r} in UP SQL"

    # Trailer code-set + the Lithuanian-collation gas substring must both
    # appear (load-bearing precedence anchors).
    for literal in ("'O1'", "'O2'", "'O3'", "'O4'", "Gamtinės_dujos"):
        assert literal in sql, f"Missing precedence anchor {literal!r} in UP SQL"

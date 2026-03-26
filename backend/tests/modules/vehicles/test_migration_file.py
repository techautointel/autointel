"""T07 — file-content asserts for the vehicles Alembic migration (REQ-1, REQ-2).

These tests inspect the migration file's *text* (NOT execute alembic) to
defend the schema contract from accidental drift if a future autogenerate
run rewrites or replaces the revision file. The acceptance criteria from
``docs/specs/data-ingestion-tp/tasks.md`` § T07 are encoded directly:

- 14 tables (13 lookup + ``vehicle_snapshots`` + ``import_log`` = 15 ORM
  classes; the spec/task description says "14 tables" because it counts the
  13 lookups as a single bucket — the assert here checks all 15
  ``op.create_table`` calls present).
- 8 explicit ``op.create_index`` calls — the 7 from REQ-2 + the
  ``(soft_identity_hash, snapshot_date)`` composite from REQ-13.
- Composite PK on ``vehicle_snapshots`` is ``(snapshot_date, row_hash)``.
- ``ImportLog.status`` enum literals materialize as a Postgres
  ``import_log_status`` enum.
- ``downgrade()`` exists and drops every table created by ``upgrade()``.

The migration file's exact name embeds an alembic-assigned hash; the test
discovers it by globbing ``alembic/versions/`` so a future rebase that
reassigns the revision id keeps the tests green without manual edits.
"""

from __future__ import annotations

import pathlib

import pytest

# Resolve repo-relative path: this file lives at
# backend/tests/modules/vehicles/test_migration_file.py — alembic versions
# are at backend/alembic/versions/. ``parents[3]`` lands at backend/.
_BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[3]
_VERSIONS_DIR = _BACKEND_ROOT / "alembic" / "versions"


def _find_vehicles_migration() -> pathlib.Path:
    """Return the single vehicles-ingestion migration file.

    Discovers by filename suffix so a future ``alembic revision`` rebase
    that reassigns the revision id keeps these tests green without manual
    rewrites.
    """
    candidates = sorted(_VERSIONS_DIR.glob("*_vehicles_ingestion_*.py"))
    if not candidates:
        # Fallback: any file mentioning "vehicles ingestion" in its docstring.
        # Catches a hypothetical future renaming convention.
        for path in _VERSIONS_DIR.glob("*.py"):
            if "vehicles ingestion" in path.read_text():
                candidates.append(path)
    assert len(candidates) == 1, (
        f"Expected exactly one vehicles-ingestion migration, found {candidates!r}"
    )
    return candidates[0]


@pytest.fixture(scope="module")
def migration_text() -> str:
    """Read the migration file once per module — the file is small."""
    return _find_vehicles_migration().read_text()


# ---------------------------------------------------------------------------
# Table-presence assertions (REQ-1)
# ---------------------------------------------------------------------------

# All 15 ORM classes the migration must materialize (13 lookups + the big
# vehicle_snapshots fact table + the import_log audit table).
EXPECTED_TABLES = (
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
    "vehicle_snapshots",
    "import_log",
)


@pytest.mark.parametrize("table_name", EXPECTED_TABLES)
def test_migration_creates_table(migration_text: str, table_name: str) -> None:
    """Every table the ORM declares MUST appear as a ``create_table`` call."""
    needle = f"op.create_table('{table_name}'"
    assert needle in migration_text, (
        f"missing create_table for {table_name!r}; snippet expected: {needle!r}"
    )


def test_migration_creates_exactly_15_tables(migration_text: str) -> None:
    """Hard-cap: no surprise additional tables in this migration.

    The 14-tables-in-the-task-description bucketing counts the 13 lookups as
    one bucket; the actual ``op.create_table`` count is 15 (13 + 2).
    """
    count = migration_text.count("op.create_table(")
    assert count == 15, f"expected 15 op.create_table calls, found {count}"


# ---------------------------------------------------------------------------
# Index-presence assertions (REQ-2 + REQ-13)
# ---------------------------------------------------------------------------

# The 8 indexes the spec mandates. Names match the ORM ``Index(...)``
# declarations in ``app/modules/vehicles/models.py`` so ``alembic check``
# reports zero drift.
EXPECTED_INDEXES = (
    # The 7 from REQ-2.
    "ix_vehicle_snapshots_snapshot_date",
    "ix_vehicle_snapshots_snap_kategorija_klase",
    "ix_vehicle_snapshots_snap_apskritis",
    "ix_vehicle_snapshots_snap_degalai",
    "ix_vehicle_snapshots_snap_vald_tipas",
    "ix_vehicle_snapshots_gamybos_metai",
    "ix_vehicle_snapshots_pirm_reg_data_lt",
    # The 1 from REQ-13 (cross-snapshot identity + collision-count UPDATE).
    "ix_vehicle_snapshots_soft_id_snap",
)


@pytest.mark.parametrize("index_name", EXPECTED_INDEXES)
def test_migration_creates_index(migration_text: str, index_name: str) -> None:
    """Every spec-mandated index MUST be created by the migration."""
    needle = f"'{index_name}'"
    assert f"op.create_index({needle}" in migration_text, (
        f"missing op.create_index for {index_name!r}"
    )


def test_migration_creates_exactly_8_indexes(migration_text: str) -> None:
    """Hard-cap: no speculative indexes (per spec § 'no additional speculative
    indexes (defer to dashboard specs)').
    """
    count = migration_text.count("op.create_index(")
    assert count == 8, f"expected 8 op.create_index calls, found {count}"


# ---------------------------------------------------------------------------
# Composite PK + identity columns on vehicle_snapshots (REQ-1, REQ-13)
# ---------------------------------------------------------------------------


def test_vehicle_snapshots_pk_is_snapshot_date_row_hash(migration_text: str) -> None:
    """REQ-1 acceptance: PK is ``(snapshot_date, row_hash)`` in that order.

    Locks ``ON CONFLICT (snapshot_date, row_hash) DO NOTHING`` semantics
    used by ``stream_ingest`` for REQ-4 idempotency.
    """
    assert "PrimaryKeyConstraint('snapshot_date', 'row_hash'" in migration_text


def test_vehicle_snapshots_has_soft_identity_hash_column(migration_text: str) -> None:
    """REQ-13: ``soft_identity_hash`` is ``LargeBinary(32)`` NOT NULL."""
    assert "'soft_identity_hash', sa.LargeBinary(length=32), nullable=False" in (
        migration_text
    )


def test_vehicle_snapshots_has_row_hash_column(migration_text: str) -> None:
    """REQ-1: ``row_hash`` is ``LargeBinary(32)`` NOT NULL."""
    assert "'row_hash', sa.LargeBinary(length=32), nullable=False" in migration_text


def test_vehicle_snapshots_has_is_anonymized_column(migration_text: str) -> None:
    """REQ-13: ``is_anonymized`` is Boolean NOT NULL."""
    assert "'is_anonymized', sa.Boolean(), nullable=False" in migration_text


def test_vehicle_snapshots_has_collision_count_column(migration_text: str) -> None:
    """REQ-13: ``soft_identity_collision_count`` is Integer NOT NULL.

    Default=1 is enforced at the ORM layer (Python-side default in
    ``models.py``) — the migration just declares the column as NOT NULL.
    """
    assert (
        "'soft_identity_collision_count', sa.Integer(), nullable=False" in migration_text
    )


def test_vehicle_snapshots_has_three_derived_columns(migration_text: str) -> None:
    """Spec § Pre-resolved decisions #1: 3 nullable derived columns."""
    assert "'vehicle_age_years', sa.Integer(), nullable=True" in migration_text
    assert "'years_on_lt_roads', sa.Integer(), nullable=True" in migration_text
    assert "'imported_as_used', sa.Boolean(), nullable=True" in migration_text


# ---------------------------------------------------------------------------
# import_log specifics (REQ-5)
# ---------------------------------------------------------------------------


def test_import_log_status_is_native_enum(migration_text: str) -> None:
    """REQ-5: status is the 3-state native Postgres enum."""
    assert (
        "sa.Enum('running', 'succeeded', 'failed', name='import_log_status')"
        in migration_text
    )


def test_import_log_started_at_has_now_default(migration_text: str) -> None:
    """REQ-5: ``started_at`` defaults to ``now()`` so the CLI doesn't have to
    materialize the timestamp Python-side.
    """
    assert "server_default=sa.text('now()')" in migration_text


def test_import_log_counters_default_to_zero(migration_text: str) -> None:
    """REQ-5: counters default to 0 so a partial-failure row still has
    sensible values when the in-flight transaction rolls back.
    """
    for counter in ("row_count_in", "row_count_loaded", "row_count_skipped"):
        assert (
            f"'{counter}', sa.Integer(), server_default='0', nullable=False"
            in migration_text
        )


# ---------------------------------------------------------------------------
# Downgrade path
# ---------------------------------------------------------------------------


def test_migration_has_downgrade(migration_text: str) -> None:
    """Rollback safety: every revision ships a working ``downgrade()``."""
    assert "def downgrade() -> None:" in migration_text


@pytest.mark.parametrize("table_name", EXPECTED_TABLES)
def test_downgrade_drops_table(migration_text: str, table_name: str) -> None:
    """Every table created in upgrade must be dropped in downgrade.

    Slices the file at ``def downgrade()`` so we don't false-positive on
    the upgrade body's table-name strings.
    """
    _, _, downgrade_body = migration_text.partition("def downgrade()")
    assert f"op.drop_table('{table_name}')" in downgrade_body, (
        f"downgrade does not drop {table_name!r}"
    )


@pytest.mark.parametrize("index_name", EXPECTED_INDEXES)
def test_downgrade_drops_index(migration_text: str, index_name: str) -> None:
    """Every index created in upgrade must be dropped in downgrade."""
    _, _, downgrade_body = migration_text.partition("def downgrade()")
    assert f"op.drop_index('{index_name}'" in downgrade_body, (
        f"downgrade does not drop index {index_name!r}"
    )


def test_downgrade_drops_lookups_after_vehicle_snapshots(migration_text: str) -> None:
    """FK ordering: ``vehicle_snapshots`` references the 13 lookups, so the
    downgrade must drop ``vehicle_snapshots`` BEFORE any lookup table.

    Asserts ``vehicle_snapshots`` appears in the downgrade body before each
    of the 13 lookup tables — the autogenerated reverse-FK order satisfies
    this naturally, but the test locks the contract.
    """
    _, _, downgrade_body = migration_text.partition("def downgrade()")
    vs_idx = downgrade_body.index("op.drop_table('vehicle_snapshots')")
    lookup_tables = [
        t for t in EXPECTED_TABLES if t not in ("vehicle_snapshots", "import_log")
    ]
    for lookup in lookup_tables:
        lookup_idx = downgrade_body.index(f"op.drop_table('{lookup}')")
        assert vs_idx < lookup_idx, (
            f"downgrade drops {lookup!r} before vehicle_snapshots — "
            "would violate FK on the lookup-id columns"
        )


# ---------------------------------------------------------------------------
# Revision-chain hygiene
# ---------------------------------------------------------------------------


def test_migration_chains_to_settings_revision(migration_text: str) -> None:
    """The vehicles migration MUST chain off the previous head
    (``7b7f2ebe1c9a`` — the user_settings revision) so the head linearises.

    A future migration in another spec will then chain off this one's
    revision id; locking the down-revision here surfaces accidental rebases.
    """
    assert "down_revision" in migration_text
    assert "'7b7f2ebe1c9a'" in migration_text


def test_migration_has_revision_id(migration_text: str) -> None:
    """The autogenerated ``revision: str = '<hash>'`` line MUST be present."""
    assert "revision: str = '" in migration_text

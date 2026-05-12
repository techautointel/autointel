"""T01 — file-content asserts for the ev_charging Alembic migration.

REQ-1: a single migration revision creates ``ev_station``, ``ev_connector``,
``ev_status_snapshot`` and ``ev_ingestion_run``.

REQ-2: the migration ships exactly 7 indexes.

Pre-resolved decision §7: status is free-form ``Text`` (no Postgres ENUM);
CHECK constraints live only on ``current_type`` (AC/DC) and ``feed_kind``
(catalog/status).

These tests inspect the migration file's *text* (NOT execute alembic) so
the schema contract is defended against accidental drift if a future
``--autogenerate`` run rewrites or replaces the revision file. The
file's exact name embeds an alembic-assigned hash; the test discovers
it by globbing ``alembic/versions/``.
"""

from __future__ import annotations

import pathlib

import pytest

# This file lives at backend/tests/modules/ev_charging/test_migration_file.py;
# parents[3] lands at backend/.
_BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[3]
_VERSIONS_DIR = _BACKEND_ROOT / "alembic" / "versions"


def _find_ev_migration() -> pathlib.Path:
    """Return the single ev_charging migration file.

    Discovers by filename suffix so a future ``alembic revision`` rebase
    keeps the tests green without manual rewrites.
    """
    candidates = sorted(_VERSIONS_DIR.glob("*_ev_charging.py"))
    if not candidates:
        # Fallback: any version file with "ev_charging" in its docstring.
        for path in _VERSIONS_DIR.glob("*.py"):
            try:
                if "ev_charging" in path.read_text():
                    candidates.append(path)
            except OSError:
                continue
    assert len(candidates) == 1, (
        f"Expected exactly one ev_charging migration, found {candidates!r}"
    )
    return candidates[0]


@pytest.fixture(scope="module")
def migration_text() -> str:
    return _find_ev_migration().read_text()


# ---------------------------------------------------------------------------
# Table-presence (REQ-1) — exactly 4 create_table calls
# ---------------------------------------------------------------------------

EXPECTED_TABLES = (
    "ev_station",
    "ev_connector",
    "ev_status_snapshot",
    "ev_ingestion_run",
)


@pytest.mark.parametrize("table_name", EXPECTED_TABLES)
def test_migration_creates_table(migration_text: str, table_name: str) -> None:
    """REQ-1: every spec table appears as a ``create_table`` call."""
    needle = f"op.create_table('{table_name}'"
    assert needle in migration_text, (
        f"missing create_table for {table_name!r}; snippet expected: {needle!r}"
    )


def test_migration_creates_exactly_4_tables(migration_text: str) -> None:
    """Hard-cap: no surprise additional tables."""
    count = migration_text.count("op.create_table(")
    assert count == 4, f"expected 4 op.create_table calls, found {count}"


# ---------------------------------------------------------------------------
# Index-presence (REQ-2) — exactly 7 create_index calls
# ---------------------------------------------------------------------------

EXPECTED_INDEXES = (
    "ix_ev_station_operator_name",
    "ix_ev_station_municipality",
    "ix_ev_station_county",
    "ix_ev_station_lat_lng",
    "ix_ev_connector_connector_type",
    "ix_ev_connector_current_type",
    "ix_ev_status_snapshot_connector_observed",
)


@pytest.mark.parametrize("index_name", EXPECTED_INDEXES)
def test_migration_creates_index(migration_text: str, index_name: str) -> None:
    """REQ-2: every spec index ships in the migration.

    Tolerates whitespace between ``op.create_index(`` and the name literal
    so the autoformatter is free to split the call across lines.
    """
    import re

    pattern = re.compile(rf"op\.create_index\(\s*'{re.escape(index_name)}'")
    assert pattern.search(migration_text), f"missing op.create_index for {index_name!r}"


def test_migration_creates_exactly_7_indexes(migration_text: str) -> None:
    """Hard-cap: no speculative indexes (per REQ-2 acceptance)."""
    count = migration_text.count("op.create_index(")
    assert count == 7, f"expected 7 op.create_index calls, found {count}"


# ---------------------------------------------------------------------------
# CHECK constraints (Pre-resolved decision §7)
# ---------------------------------------------------------------------------


def test_migration_current_type_check_constraint(migration_text: str) -> None:
    """REQ-1: CHECK current_type IN ('AC','DC') on ev_connector."""
    assert "CheckConstraint" in migration_text
    assert "current_type" in migration_text
    # AC + DC literals appear together in the CheckConstraint body.
    assert "'AC'" in migration_text and "'DC'" in migration_text


def test_migration_feed_kind_check_constraint(migration_text: str) -> None:
    """REQ-1: CHECK feed_kind IN ('catalog','status') on ev_ingestion_run."""
    assert "feed_kind" in migration_text
    assert "'catalog'" in migration_text and "'status'" in migration_text


# ---------------------------------------------------------------------------
# UNIQUE constraint (REQ-1)
# ---------------------------------------------------------------------------


def test_migration_connector_unique_station_connector_index(
    migration_text: str,
) -> None:
    """REQ-1: UNIQUE (station_id, connector_index) on ev_connector.

    Tolerates whitespace inside the call so the autoformatter is free to
    split the constraint across multiple lines.
    """
    import re

    pattern = re.compile(r"UniqueConstraint\(\s*'station_id'\s*,\s*'connector_index'")
    assert pattern.search(migration_text), (
        "ev_connector missing UniqueConstraint('station_id', 'connector_index')"
    )


def test_migration_station_site_id_unique(migration_text: str) -> None:
    """REQ-1: ev_station.site_id is UNIQUE NOT NULL."""
    assert "sa.UniqueConstraint('site_id')" in migration_text or (
        "UniqueConstraint('site_id')" in migration_text
    )


# ---------------------------------------------------------------------------
# Downgrade path — reverse-FK order
# ---------------------------------------------------------------------------


def test_migration_has_downgrade(migration_text: str) -> None:
    """Rollback safety: every revision ships a ``downgrade()``."""
    assert "def downgrade() -> None:" in migration_text


@pytest.mark.parametrize("table_name", EXPECTED_TABLES)
def test_downgrade_drops_table(migration_text: str, table_name: str) -> None:
    """Every table created in upgrade must be dropped in downgrade."""
    _, _, downgrade_body = migration_text.partition("def downgrade()")
    assert f"op.drop_table('{table_name}')" in downgrade_body, (
        f"downgrade does not drop {table_name!r}"
    )


def test_downgrade_reverse_fk_order(migration_text: str) -> None:
    """FK ordering: status_snapshot must be dropped before its referenced
    parents (``ev_connector`` and ``ev_ingestion_run``); ``ev_connector``
    must be dropped before ``ev_station``.
    """
    _, _, downgrade_body = migration_text.partition("def downgrade()")
    idx_snapshot = downgrade_body.index("op.drop_table('ev_status_snapshot')")
    idx_run = downgrade_body.index("op.drop_table('ev_ingestion_run')")
    idx_connector = downgrade_body.index("op.drop_table('ev_connector')")
    idx_station = downgrade_body.index("op.drop_table('ev_station')")
    assert idx_snapshot < idx_run, (
        "ev_status_snapshot must be dropped before ev_ingestion_run (FK)"
    )
    assert idx_snapshot < idx_connector, (
        "ev_status_snapshot must be dropped before ev_connector (FK)"
    )
    assert idx_connector < idx_station, (
        "ev_connector must be dropped before ev_station (FK)"
    )


# ---------------------------------------------------------------------------
# Revision-chain hygiene
# ---------------------------------------------------------------------------


def test_migration_has_revision_id(migration_text: str) -> None:
    """The ``revision: str = '<hash>'`` line MUST be present."""
    assert "revision: str = '" in migration_text


def test_migration_down_revision_set(migration_text: str) -> None:
    """The migration MUST chain off the previous head so the head linearises."""
    assert "down_revision" in migration_text
    # The previous head as of this spec is ``c4a7e2d1b803`` (parts demand CI).
    assert "'c4a7e2d1b803'" in migration_text

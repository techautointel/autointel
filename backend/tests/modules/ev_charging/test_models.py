"""T01 — column-shape + index/CHECK/UNIQUE assertions on the EV-charging ORM.

REQ-1: ``ev_station``, ``ev_connector``, ``ev_status_snapshot`` and
``ev_ingestion_run`` are declared as SQLAlchemy 2.x models bound to
``app.core.db.Base``.

REQ-2: the v1 index set ships with the migration (mirrored on the ORM so
``Base.metadata.create_all`` builds them in the testcontainer).

These tests inspect ``Base.metadata`` directly so they run without a DB —
they would fail at import time if ``app.modules.ev_charging.models`` does
not register the expected classes on ``Base``.
"""

from __future__ import annotations

import pytest

# Module-scope import: forces the 4 ORM classes to register on
# ``Base.metadata`` before tests run.
from app.modules.ev_charging.models import (
    EvConnector,
    EvIngestionRun,
    EvStation,
    EvStatusSnapshot,
)

# ---------------------------------------------------------------------------
# Table names (REQ-1)
# ---------------------------------------------------------------------------


def test_table_names() -> None:
    """REQ-1: ORM table names match the spec literals."""
    assert EvStation.__tablename__ == "ev_station"
    assert EvConnector.__tablename__ == "ev_connector"
    assert EvStatusSnapshot.__tablename__ == "ev_status_snapshot"
    assert EvIngestionRun.__tablename__ == "ev_ingestion_run"


# ---------------------------------------------------------------------------
# ev_station column shape (REQ-1 acceptance)
# ---------------------------------------------------------------------------


_STATION_COLUMNS: dict[str, dict[str, object]] = {
    # name: {nullable, primary_key (optional), unique (optional)}
    "id": {"nullable": False, "primary_key": True},
    "site_id": {"nullable": False, "unique": True},
    "site_version": {"nullable": True},
    "station_id": {"nullable": False},
    "station_version": {"nullable": True},
    "operator_name": {"nullable": True},
    "operator_phone": {"nullable": True},
    "operator_url": {"nullable": True},
    "latitude": {"nullable": True},
    "longitude": {"nullable": True},
    "address": {"nullable": True},
    "municipality": {"nullable": True},
    "county": {"nullable": True},
    "last_updated": {"nullable": True},
    "first_seen_at": {"nullable": False},
    "last_seen_at": {"nullable": False},
    "raw_xml_hash": {"nullable": True},
}


@pytest.mark.parametrize("col_name,expected", list(_STATION_COLUMNS.items()))
def test_ev_station_column_shape(col_name: str, expected: dict[str, object]) -> None:
    """REQ-1: each ev_station column carries the spec nullable / unique shape."""
    cols = EvStation.__table__.columns
    assert col_name in cols, f"ev_station missing column {col_name!r}"
    col = cols[col_name]
    expected_nullable = expected["nullable"]
    assert col.nullable is expected_nullable, (
        f"ev_station.{col_name}.nullable: expected {expected_nullable!r}, "
        f"got {col.nullable!r}"
    )
    if expected.get("primary_key"):
        assert col.primary_key is True, f"ev_station.{col_name} should be PK"
    if expected.get("unique"):
        assert col.unique is True, f"ev_station.{col_name} should be UNIQUE"


def test_ev_station_no_unexpected_columns() -> None:
    """REQ-1: ev_station has exactly the spec columns — no drift."""
    actual = {c.name for c in EvStation.__table__.columns}
    expected = set(_STATION_COLUMNS)
    assert actual == expected, f"unexpected ev_station columns: {actual ^ expected}"


# ---------------------------------------------------------------------------
# ev_connector column shape + (station_id, connector_index) UNIQUE
# ---------------------------------------------------------------------------


_CONNECTOR_COLUMNS: dict[str, dict[str, object]] = {
    "id": {"nullable": False, "primary_key": True},
    "station_id": {"nullable": False},
    "connector_index": {"nullable": False},
    "connector_type": {"nullable": True},
    "power_kw": {"nullable": True},
    "current_type": {"nullable": True},
    "voltage": {"nullable": True},
    "amperage": {"nullable": True},
    "last_updated": {"nullable": True},
}


@pytest.mark.parametrize("col_name,expected", list(_CONNECTOR_COLUMNS.items()))
def test_ev_connector_column_shape(col_name: str, expected: dict[str, object]) -> None:
    """REQ-1: each ev_connector column carries the spec shape."""
    cols = EvConnector.__table__.columns
    assert col_name in cols, f"ev_connector missing column {col_name!r}"
    col = cols[col_name]
    assert col.nullable is expected["nullable"]
    if expected.get("primary_key"):
        assert col.primary_key is True


def test_ev_connector_station_id_fk() -> None:
    """REQ-1: station_id is a FK to ev_station.id ON DELETE CASCADE."""
    col = EvConnector.__table__.columns["station_id"]
    assert len(col.foreign_keys) == 1
    fk = next(iter(col.foreign_keys))
    assert fk.column.table.name == "ev_station"
    assert fk.column.name == "id"
    assert fk.ondelete == "CASCADE"


def test_ev_connector_unique_station_id_connector_index() -> None:
    """REQ-1: UNIQUE (station_id, connector_index) constraint present."""
    from sqlalchemy import UniqueConstraint

    uniques = [
        constraint
        for constraint in EvConnector.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    ]
    found = False
    for uq in uniques:
        col_names = tuple(c.name for c in uq.columns)
        if col_names == ("station_id", "connector_index"):
            found = True
            break
    assert found, "ev_connector missing UNIQUE(station_id, connector_index) constraint"


def test_ev_connector_current_type_check_constraint() -> None:
    """REQ-1: CHECK current_type IN ('AC','DC') OR IS NULL on the model."""
    from sqlalchemy import CheckConstraint

    checks = [
        c for c in EvConnector.__table__.constraints if isinstance(c, CheckConstraint)
    ]
    sqltexts = [str(c.sqltext) for c in checks]
    assert any("current_type" in t and "AC" in t and "DC" in t for t in sqltexts), (
        f"ev_connector missing CHECK constraint on current_type; saw {sqltexts!r}"
    )


# ---------------------------------------------------------------------------
# ev_status_snapshot column shape + FKs
# ---------------------------------------------------------------------------


_SNAPSHOT_COLUMNS: dict[str, dict[str, object]] = {
    "id": {"nullable": False, "primary_key": True},
    "connector_id": {"nullable": False},
    "status": {"nullable": False},
    "observed_at": {"nullable": False},
    "ingestion_run_id": {"nullable": False},
}


@pytest.mark.parametrize("col_name,expected", list(_SNAPSHOT_COLUMNS.items()))
def test_ev_status_snapshot_column_shape(
    col_name: str, expected: dict[str, object]
) -> None:
    """REQ-1: each ev_status_snapshot column carries the spec shape."""
    cols = EvStatusSnapshot.__table__.columns
    assert col_name in cols, f"ev_status_snapshot missing column {col_name!r}"
    col = cols[col_name]
    assert col.nullable is expected["nullable"]
    if expected.get("primary_key"):
        assert col.primary_key is True


def test_ev_status_snapshot_connector_id_fk_cascade() -> None:
    """REQ-1: connector_id → ev_connector.id ON DELETE CASCADE."""
    col = EvStatusSnapshot.__table__.columns["connector_id"]
    assert len(col.foreign_keys) == 1
    fk = next(iter(col.foreign_keys))
    assert fk.column.table.name == "ev_connector"
    assert fk.column.name == "id"
    assert fk.ondelete == "CASCADE"


def test_ev_status_snapshot_ingestion_run_fk() -> None:
    """REQ-1: ingestion_run_id → ev_ingestion_run.id (no cascade required)."""
    col = EvStatusSnapshot.__table__.columns["ingestion_run_id"]
    assert len(col.foreign_keys) == 1
    fk = next(iter(col.foreign_keys))
    assert fk.column.table.name == "ev_ingestion_run"
    assert fk.column.name == "id"


# ---------------------------------------------------------------------------
# ev_ingestion_run column shape + feed_kind CHECK
# ---------------------------------------------------------------------------


_RUN_COLUMNS: dict[str, dict[str, object]] = {
    "id": {"nullable": False, "primary_key": True},
    "started_at": {"nullable": False},
    "finished_at": {"nullable": True},
    "source_url": {"nullable": False},
    "feed_kind": {"nullable": False},
    "stations_seen": {"nullable": True},
    "connectors_seen": {"nullable": True},
    "status_rows_inserted": {"nullable": True},
    "error": {"nullable": True},
}


@pytest.mark.parametrize("col_name,expected", list(_RUN_COLUMNS.items()))
def test_ev_ingestion_run_column_shape(
    col_name: str, expected: dict[str, object]
) -> None:
    """REQ-1: each ev_ingestion_run column carries the spec shape."""
    cols = EvIngestionRun.__table__.columns
    assert col_name in cols, f"ev_ingestion_run missing column {col_name!r}"
    col = cols[col_name]
    assert col.nullable is expected["nullable"]
    if expected.get("primary_key"):
        assert col.primary_key is True


def test_ev_ingestion_run_feed_kind_check_constraint() -> None:
    """REQ-1: CHECK feed_kind IN ('catalog','status') on the model."""
    from sqlalchemy import CheckConstraint

    checks = [
        c for c in EvIngestionRun.__table__.constraints if isinstance(c, CheckConstraint)
    ]
    sqltexts = [str(c.sqltext) for c in checks]
    assert any("feed_kind" in t and "catalog" in t and "status" in t for t in sqltexts), (
        f"ev_ingestion_run missing CHECK constraint on feed_kind; saw {sqltexts!r}"
    )


# ---------------------------------------------------------------------------
# Indexes (REQ-2) — 7 indexes declared on the ORM so create_all builds them.
# ---------------------------------------------------------------------------


_EXPECTED_INDEXES: dict[str, set[str]] = {
    "ev_station": {
        "ix_ev_station_operator_name",
        "ix_ev_station_municipality",
        "ix_ev_station_county",
        "ix_ev_station_lat_lng",
    },
    "ev_connector": {
        "ix_ev_connector_connector_type",
        "ix_ev_connector_current_type",
    },
    "ev_status_snapshot": {
        "ix_ev_status_snapshot_connector_observed",
    },
}


@pytest.mark.parametrize(
    "table_cls,table_name,expected",
    [
        (EvStation, "ev_station", _EXPECTED_INDEXES["ev_station"]),
        (EvConnector, "ev_connector", _EXPECTED_INDEXES["ev_connector"]),
        (
            EvStatusSnapshot,
            "ev_status_snapshot",
            _EXPECTED_INDEXES["ev_status_snapshot"],
        ),
    ],
)
def test_indexes_present(table_cls: type, table_name: str, expected: set[str]) -> None:
    """REQ-2: the index set required by v1 ships on the ORM."""
    actual = {idx.name for idx in table_cls.__table__.indexes}
    assert expected <= actual, (
        f"{table_name} missing indexes {expected - actual}; saw {actual}"
    )


def test_total_index_count_is_seven() -> None:
    """REQ-2: hard-cap of 7 indexes (4 station + 2 connector + 1 snapshot)."""
    total = sum(
        len(cls.__table__.indexes)
        for cls in (EvStation, EvConnector, EvStatusSnapshot, EvIngestionRun)
    )
    assert total == 7, f"expected exactly 7 indexes across the 4 EV tables, got {total}"

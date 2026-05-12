"""EV charging bounded-context SQLAlchemy models (T01, REQ-1, REQ-2).

This module ships the 4 ORM classes for the data.gov.lt/datasets/1854
DATEX II v3 charging-infrastructure feeds:

- ``EvStation`` — site/station catalog row. Natural key ``site_id`` is
  UNIQUE NOT NULL so the catalog ingest can ``INSERT ... ON CONFLICT
  (site_id) DO UPDATE``. ``raw_xml_hash`` is the SHA-256 of the
  canonical bytes of the station's XML subtree; the catalog ingest
  skips the UPDATE (writes only ``last_seen_at``) when the hash is
  unchanged (REQ-3 idempotency seam).

- ``EvConnector`` — per-station connector row. Natural key
  ``(station_id, connector_index)`` is UNIQUE so the catalog ingest
  upserts on that tuple. ``current_type`` has a CHECK constraint
  enforcing ``IN ('AC','DC') OR IS NULL``; unknown values land as NULL
  per REQ-3 acceptance.

- ``EvStatusSnapshot`` — append-only per-connector status history. The
  ``(connector_id, observed_at DESC)`` index is partitioned-friendly so
  a future partitioning migration is non-breaking (REQ-2 acceptance).
  No CHECK on ``status`` — Pre-resolved decision §7 stores the value
  as free-form ``Text`` so the publisher can add new values without a
  migration.

- ``EvIngestionRun`` — per-ingest audit row. ``feed_kind`` carries a
  CHECK constraint enforcing ``IN ('catalog','status')``. The catalog
  ingest writes counters (``stations_seen`` / ``connectors_seen``); the
  status ingest writes ``status_rows_inserted``; uncaught exceptions
  truncate to 4 KB into ``error`` per REQ-3 / REQ-4 acceptance.

Indexes (REQ-2) are declared on the ORM so ``Base.metadata.create_all``
builds them in the testcontainer AND the Alembic migration's
``create_index`` calls stay in lockstep. The migration is the source of
truth for production; the ORM declaration mirrors it so ``alembic
check`` reports zero drift.

All tables bind to ``app.core.db.Base`` so ``Base.metadata`` is the
single registry Alembic + the test fixture's ``create_all`` consult
(per ADR-0005 / ADR-0017 module-shape convention).

Import discipline: this module imports ``app.core.db.Base`` and
SQLAlchemy ORM types only. **No DB connection or network side effects
at import time.**
"""

from __future__ import annotations

from datetime import (  # noqa: TC003 — runtime-resolved via SQLAlchemy Mapped
    datetime,
)
from decimal import Decimal  # noqa: TC003 — runtime-resolved via SQLAlchemy Mapped

from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    CheckConstraint,
    Double,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class EvStation(Base):
    """REQ-1: per-station catalog row.

    Natural key: ``site_id`` UNIQUE NOT NULL — the DATEX II publisher's
    stable identifier per Pre-resolved decision §11. ``station_id`` is
    NOT NULL but NOT unique on its own (a single ``site_id`` may host
    multiple stations in the publisher schema — confirmed against the
    live feed sample).

    Identity discipline: ``first_seen_at`` is set on INSERT only;
    ``last_seen_at`` is updated on every catalog ingest run regardless
    of hash-skip (REQ-3 acceptance).

    ``raw_xml_hash`` is the SHA-256 of the canonical bytes of the
    station's XML subtree. Catalog ingest compares the incoming hash
    to the stored value: on match, only ``last_seen_at`` is updated
    (cheap one-column UPDATE); on mismatch, the full row is upserted.
    """

    __tablename__ = "ev_station"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    site_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    site_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    station_id: Mapped[str] = mapped_column(Text, nullable=False)
    station_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    operator_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    operator_phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    operator_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    municipality: Mapped[str | None] = mapped_column(Text, nullable=True)
    county: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_updated: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    raw_xml_hash: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)

    # REQ-2 indexes — mirror the migration so ``Base.metadata.create_all``
    # builds them in the testcontainer.
    __table_args__ = (
        Index("ix_ev_station_operator_name", "operator_name"),
        Index("ix_ev_station_municipality", "municipality"),
        Index("ix_ev_station_county", "county"),
        Index("ix_ev_station_lat_lng", "latitude", "longitude"),
    )


class EvConnector(Base):
    """REQ-1: per-connector catalog row.

    Natural key: ``(station_id, connector_index)`` UNIQUE — the catalog
    ingest upserts on that tuple.

    ``current_type`` carries a CHECK constraint enforcing ``IN ('AC',
    'DC') OR IS NULL``. Unknown values arriving from the publisher
    land as NULL with one Logfire warning per unseen value per run
    (REQ-3 acceptance).

    ``power_kw`` uses ``NUMERIC(6,2)`` so the parser can round-trip the
    publisher's decimal kW values without floating-point drift.
    """

    __tablename__ = "ev_connector"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    station_id: Mapped[int] = mapped_column(
        ForeignKey("ev_station.id", ondelete="CASCADE"), nullable=False
    )
    connector_index: Mapped[int] = mapped_column(Integer, nullable=False)
    connector_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    power_kw: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    # Free-form Text; the CHECK below enforces the AC/DC whitelist.
    current_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    voltage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amperage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_updated: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "station_id",
            "connector_index",
            name="uq_ev_connector_station_connector_index",
        ),
        CheckConstraint(
            "current_type IN ('AC','DC') OR current_type IS NULL",
            name="ck_ev_connector_current_type",
        ),
        Index("ix_ev_connector_connector_type", "connector_type"),
        Index("ix_ev_connector_current_type", "current_type"),
    )


class EvStatusSnapshot(Base):
    """REQ-1: append-only per-connector status history.

    No CHECK on ``status`` — Pre-resolved decision §7 stores the value
    as free-form ``Text``. The application layer normalises against
    ``{AVAILABLE, OCCUPIED, OUT_OF_SERVICE, REMOVED, UNKNOWN}`` and
    persists any unseen value verbatim with a single Logfire warning
    per unseen value per ingest run (REQ-4 acceptance).

    The ``(connector_id, observed_at DESC)`` index is the latest-per-
    connector query workhorse and is partitioned-friendly so a future
    partitioning migration is non-breaking (REQ-2 acceptance).
    """

    __tablename__ = "ev_status_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    connector_id: Mapped[int] = mapped_column(
        ForeignKey("ev_connector.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    ingestion_run_id: Mapped[int] = mapped_column(
        ForeignKey("ev_ingestion_run.id"), nullable=False
    )

    __table_args__ = (
        Index(
            "ix_ev_status_snapshot_connector_observed",
            "connector_id",
            "observed_at",
        ),
    )


class EvIngestionRun(Base):
    """REQ-1: per-ingest audit row.

    Lifecycle:
    - catalog ingest: created at start with ``feed_kind='catalog'``,
      updated at finish with ``stations_seen``, ``connectors_seen``,
      ``finished_at`` (REQ-3).
    - status ingest: created with ``feed_kind='status'``, updated with
      ``status_rows_inserted`` + ``finished_at`` (REQ-4).
    - on uncaught exception: ``error`` populated (truncated to 4 KB at
      the service layer), ``finished_at`` set, exception re-raised.

    ``feed_kind`` carries a CHECK enforcing ``IN ('catalog','status')``.
    """

    __tablename__ = "ev_ingestion_run"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    feed_kind: Mapped[str] = mapped_column(Text, nullable=False)
    stations_seen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    connectors_seen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status_rows_inserted: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "feed_kind IN ('catalog','status')",
            name="ck_ev_ingestion_run_feed_kind",
        ),
    )


__all__ = [
    "EvConnector",
    "EvIngestionRun",
    "EvStation",
    "EvStatusSnapshot",
]

"""ev_charging: 4 tables + 7 indexes

Revision ID: 8f1a3c2e9b4d
Revises: c4a7e2d1b803
Create Date: 2026-05-12

T01 of ``ev-charging-infrastructure``: ship the schema for the
data.gov.lt/datasets/1854 DATEX II charging-infrastructure feeds in a
single migration revision.

Tables (REQ-1):

- ``ev_station`` — site/station catalog (UNIQUE ``site_id`` natural
  key; ``raw_xml_hash`` BYTEA for the idempotency-skip path).
- ``ev_connector`` — per-station connector rows; UNIQUE ``(station_id,
  connector_index)`` natural key; CHECK ``current_type IN ('AC','DC')
  OR IS NULL`` enforces the AC/DC whitelist while allowing unknown
  publisher values to land as NULL.
- ``ev_status_snapshot`` — append-only per-connector status history.
  Status column is free-form ``TEXT`` (no Postgres ENUM) per
  Pre-resolved decision #7 so the publisher can add new values
  without a migration.
- ``ev_ingestion_run`` — per-ingest audit row; CHECK ``feed_kind IN
  ('catalog','status')``.

Indexes (REQ-2): exactly 7, mirroring the ORM declarations in
``app.modules.ev_charging.models``:

- ``ix_ev_station_operator_name``
- ``ix_ev_station_municipality``
- ``ix_ev_station_county``
- ``ix_ev_station_lat_lng`` (composite ``(latitude, longitude)`` for
  bbox queries)
- ``ix_ev_connector_connector_type``
- ``ix_ev_connector_current_type``
- ``ix_ev_status_snapshot_connector_observed`` (composite
  ``(connector_id, observed_at)`` — partitioned-friendly shape so a
  future partitioning migration is non-breaking)

Downgrade order (reverse-FK): ``ev_status_snapshot`` → ``ev_ingestion_run``
→ ``ev_connector`` → ``ev_station``.

HUMAN-GATED by default per CLAUDE.md; the user's overnight grant
(``feedback_apply_migrations``) permits direct application in this loop.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '8f1a3c2e9b4d'
down_revision: str | Sequence[str] | None = 'c4a7e2d1b803'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create 4 tables + 7 indexes (REQ-1, REQ-2)."""
    op.create_table('ev_station',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('site_id', sa.Text(), nullable=False),
        sa.Column('site_version', sa.Text(), nullable=True),
        sa.Column('station_id', sa.Text(), nullable=False),
        sa.Column('station_version', sa.Text(), nullable=True),
        sa.Column('operator_name', sa.Text(), nullable=True),
        sa.Column('operator_phone', sa.Text(), nullable=True),
        sa.Column('operator_url', sa.Text(), nullable=True),
        sa.Column('latitude', sa.Double(), nullable=True),
        sa.Column('longitude', sa.Double(), nullable=True),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('municipality', sa.Text(), nullable=True),
        sa.Column('county', sa.Text(), nullable=True),
        sa.Column('last_updated', sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('first_seen_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('raw_xml_hash', sa.LargeBinary(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('site_id'),
    )

    op.create_table('ev_connector',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('station_id', sa.BigInteger(), nullable=False),
        sa.Column('connector_index', sa.Integer(), nullable=False),
        sa.Column('connector_type', sa.Text(), nullable=True),
        sa.Column('power_kw', sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column('current_type', sa.Text(), nullable=True),
        sa.Column('voltage', sa.Integer(), nullable=True),
        sa.Column('amperage', sa.Integer(), nullable=True),
        sa.Column('last_updated', sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['station_id'], ['ev_station.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'station_id',
            'connector_index',
            name='uq_ev_connector_station_connector_index',
        ),
        sa.CheckConstraint(
            "current_type IN ('AC','DC') OR current_type IS NULL",
            name='ck_ev_connector_current_type',
        ),
    )

    op.create_table('ev_ingestion_run',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('started_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('finished_at', sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('source_url', sa.Text(), nullable=False),
        sa.Column('feed_kind', sa.Text(), nullable=False),
        sa.Column('stations_seen', sa.Integer(), nullable=True),
        sa.Column('connectors_seen', sa.Integer(), nullable=True),
        sa.Column('status_rows_inserted', sa.Integer(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint(
            "feed_kind IN ('catalog','status')",
            name='ck_ev_ingestion_run_feed_kind',
        ),
    )

    op.create_table('ev_status_snapshot',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('connector_id', sa.BigInteger(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('observed_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('ingestion_run_id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['connector_id'], ['ev_connector.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['ingestion_run_id'], ['ev_ingestion_run.id']),
        sa.PrimaryKeyConstraint('id'),
    )

    # 7 indexes — names match the ORM ``Index(...)`` declarations so
    # ``alembic check`` reports zero drift.
    op.create_index('ix_ev_station_operator_name', 'ev_station', ['operator_name'])
    op.create_index('ix_ev_station_municipality', 'ev_station', ['municipality'])
    op.create_index('ix_ev_station_county', 'ev_station', ['county'])
    op.create_index('ix_ev_station_lat_lng', 'ev_station', ['latitude', 'longitude'])
    op.create_index('ix_ev_connector_connector_type', 'ev_connector', ['connector_type'])
    op.create_index('ix_ev_connector_current_type', 'ev_connector', ['current_type'])
    op.create_index(
        'ix_ev_status_snapshot_connector_observed',
        'ev_status_snapshot',
        ['connector_id', 'observed_at'],
    )


def downgrade() -> None:
    """Reverse upgrade — drop indexes then tables in reverse-FK order.

    DROP order: ``ev_status_snapshot`` (depends on ``ev_connector`` +
    ``ev_ingestion_run``) → ``ev_ingestion_run`` → ``ev_connector``
    (depends on ``ev_station``) → ``ev_station``.
    """
    op.drop_index(
        'ix_ev_status_snapshot_connector_observed',
        table_name='ev_status_snapshot',
    )
    op.drop_index('ix_ev_connector_current_type', table_name='ev_connector')
    op.drop_index('ix_ev_connector_connector_type', table_name='ev_connector')
    op.drop_index('ix_ev_station_lat_lng', table_name='ev_station')
    op.drop_index('ix_ev_station_county', table_name='ev_station')
    op.drop_index('ix_ev_station_municipality', table_name='ev_station')
    op.drop_index('ix_ev_station_operator_name', table_name='ev_station')

    op.drop_table('ev_status_snapshot')
    op.drop_table('ev_ingestion_run')
    op.drop_table('ev_connector')
    op.drop_table('ev_station')

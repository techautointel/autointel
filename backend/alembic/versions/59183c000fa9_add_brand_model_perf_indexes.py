"""add_brand_model_perf_indexes

Revision ID: 59183c000fa9
Revises: f4f825345ec7
Create Date: 2026-04-28 16:35:00.329540

Adds two composite indexes that flip the dashboard-brand-model
``/stats/top-brands`` and ``/stats/top-models`` queries from a
Parallel Seq Scan + HashAggregate plan to an Index Only Scan +
GroupAggregate plan against the 2.33M-row ``vehicle_snapshots``
table.

EXPLAIN ANALYZE measurements (cleanup pass, 2026-04-28):

* ``/stats/top-brands``: 351 ms cold -> 119 ms cold (3x improvement).
* ``/stats/top-models``: 511 ms cold -> 283 ms cold (~1.8x improvement).
* Both queries report ``Heap Fetches: 0`` after the index swap, so all
  visible-row data comes straight from the index pages.

Index choice rationale: the SQL helpers (``stats_top_brands`` /
``stats_top_models`` in ``app/modules/vehicles/stats.py``) filter by
``snapshot_date = :date AND marke IS NOT NULL`` (and additionally
``komercinis_pav IS NOT NULL`` for the models variant) and group by
``marke`` / ``(marke, komercinis_pav)``. A composite ``btree`` with the
date as the leading column lets Postgres skip straight to the snapshot
slice and aggregate via index-ordered group-by.

Both indexes are created with ``CONCURRENTLY`` via the autocommit block
so production deployments don't take a write lock on the snapshot
table during build (~30 s on 2.33M rows). This is the same pattern
the SQLAlchemy + Alembic docs recommend for non-blocking index builds.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "59183c000fa9"
down_revision: str | Sequence[str] | None = "f4f825345ec7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_vehicle_snapshots_snap_marke",
            "vehicle_snapshots",
            ["snapshot_date", "marke"],
            unique=False,
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_vehicle_snapshots_snap_marke_model",
            "vehicle_snapshots",
            ["snapshot_date", "marke", "komercinis_pav"],
            unique=False,
            postgresql_concurrently=True,
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.get_context().autocommit_block():
        op.drop_index(
            "ix_vehicle_snapshots_snap_marke_model",
            table_name="vehicle_snapshots",
            postgresql_concurrently=True,
        )
        op.drop_index(
            "ix_vehicle_snapshots_snap_marke",
            table_name="vehicle_snapshots",
            postgresql_concurrently=True,
        )

"""ai_generic_tools_indexes

Revision ID: d5d40605c2cd
Revises: 59183c000fa9
Create Date: 2026-04-29 15:18:16.599583

Adds three composite indexes that support the generic AI chat tools
shipped in `ai-chat-generic-tools` (T03–T06). Each tool's hot path
filters by `snapshot_date = :date` and adds one or two extra
predicates / group-by columns; without these indexes the tools fall
back to a Parallel Seq Scan + HashAggregate against the 2.33M-row
``vehicle_snapshots`` table, which is the perf risk called out in
design.md "Index planning".

Indexes:

* ``ix_vehicle_snapshots_snap_status_marke`` —
  ``(snapshot_date, dae_statusas_id, marke)``. Backs every tool
  variant that filters by registration status (``T``/``N``) and
  optionally narrows to a brand (``get_count``,
  ``get_top_by_metric``, ``get_distribution`` with
  ``status="T"``).
* ``ix_vehicle_snapshots_snap_pirm_reg_data_lt`` —
  ``(snapshot_date, pirm_reg_data_lt)``. Backs the date-range
  predicate ``pirm_reg_data_lt >= :reg_date_from`` used by
  recency-aware questions (Q10, Q11, Q13, Q20).
* ``ix_vehicle_snapshots_snap_keb_pavadinimas`` —
  ``(snapshot_date, keb_pavadinimas)``. Backs body-style
  group-by / predicate (Q5, Q9 family).

All three are built with ``CREATE INDEX CONCURRENTLY`` so production
deploys do NOT take a write lock on ``vehicle_snapshots`` during the
~30 s build. ``CONCURRENTLY`` requires that each statement run
**outside** an explicit transaction; we honour that by issuing each
``CREATE INDEX`` / ``DROP INDEX`` via ``op.execute(sa.text(...))``
inside ``op.get_context().autocommit_block()``, which suspends
alembic's per-migration transaction for the wrapped block.

Downgrade mirrors the upgrade by issuing ``DROP INDEX CONCURRENTLY``
for each index in reverse order.

Operational note (HUMAN-GATED per CLAUDE.md): this file is generated
by an agent but must be applied by the user via
``cd backend && uv run alembic upgrade head``. The agent does NOT
run ``alembic upgrade``.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5d40605c2cd"
down_revision: str | Sequence[str] | None = "59183c000fa9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema — add three composite indexes (CONCURRENTLY)."""
    with op.get_context().autocommit_block():
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY ix_vehicle_snapshots_snap_status_marke "
                "ON vehicle_snapshots (snapshot_date, dae_statusas_id, marke)"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY ix_vehicle_snapshots_snap_pirm_reg_data_lt "
                "ON vehicle_snapshots (snapshot_date, pirm_reg_data_lt)"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY ix_vehicle_snapshots_snap_keb_pavadinimas "
                "ON vehicle_snapshots (snapshot_date, keb_pavadinimas)"
            )
        )


def downgrade() -> None:
    """Downgrade schema — drop the three composite indexes (CONCURRENTLY)."""
    with op.get_context().autocommit_block():
        op.execute(
            sa.text(
                "DROP INDEX CONCURRENTLY IF EXISTS "
                "ix_vehicle_snapshots_snap_keb_pavadinimas"
            )
        )
        op.execute(
            sa.text(
                "DROP INDEX CONCURRENTLY IF EXISTS "
                "ix_vehicle_snapshots_snap_pirm_reg_data_lt"
            )
        )
        op.execute(
            sa.text(
                "DROP INDEX CONCURRENTLY IF EXISTS ix_vehicle_snapshots_snap_status_marke"
            )
        )

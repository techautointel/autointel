"""vehicle age fallback source column

Revision ID: 4f0a9c75db47
Revises: a278cfc66b69
Create Date: 2026-04-27 10:29:57.446939

This revision realises the ``vehicle-age-fallback`` spec (REQ-2 + REQ-3 +
REQ-6). It performs two orthogonal changes in a single Alembic step:

1. **Schema additive**: adds ``vehicle_age_years_source`` (Text, NULL) to
   ``vehicle_snapshots``. The companion column records which fallback
   tier supplied ``vehicle_age_years`` per row; values are drawn from the
   closed application-layer set
   ``{'gamybos_metai', 'pirm_reg_data', 'pirm_reg_data_lt', NULL}``.
   No Postgres ``ENUM`` is used (REQ-2 acceptance — the whitelist is
   enforced in the Python ``compute_derived_columns`` helper).

2. **Backfill UPDATE**: recomputes BOTH ``vehicle_age_years`` and
   ``vehicle_age_years_source`` for every existing row using the same
   three-tier fallback that the live ``compute_derived_columns`` helper
   implements. The SQL ``CASE WHEN`` branch order MUST match the
   Python if/elif ladder line-by-line (gamybos_metai →
   pirm_reg_data → pirm_reg_data_lt → NULL) — reviewer enforces this
   equivalence and the migration test in
   ``tests/modules/vehicles/test_age_fallback_migration.py`` pins it.

The UP and DOWN SQL bodies are exposed as module-level constants
(``UP_BACKFILL_SQL`` / ``DOWN_BACKFILL_SQL``) so the migration test
runs the byte-identical SQL that production runs — drift between the
two surfaces as a red test, not a silent data discrepancy.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4f0a9c75db47"
down_revision: str | Sequence[str] | None = "a278cfc66b69"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# ---------------------------------------------------------------------------
# Backfill SQL — exposed as module-level constants so the migration test
# imports the byte-identical strings the migration runs in production.
# Keep the CASE-WHEN order locked to the Python if/elif ladder in
# ``app.modules.vehicles.services.compute_derived_columns``:
#   1. gamybos_metai      → 'gamybos_metai'
#   2. pirm_reg_data.year → 'pirm_reg_data'
#   3. pirm_reg_data_lt.year → 'pirm_reg_data_lt'
#   4. else NULL
# ---------------------------------------------------------------------------

UP_BACKFILL_SQL = """
UPDATE vehicle_snapshots
SET
    vehicle_age_years = CASE
        WHEN gamybos_metai IS NOT NULL
            THEN EXTRACT(YEAR FROM snapshot_date)::int - gamybos_metai
        WHEN pirm_reg_data IS NOT NULL
            THEN EXTRACT(YEAR FROM snapshot_date)::int
                 - EXTRACT(YEAR FROM pirm_reg_data)::int
        WHEN pirm_reg_data_lt IS NOT NULL
            THEN EXTRACT(YEAR FROM snapshot_date)::int
                 - EXTRACT(YEAR FROM pirm_reg_data_lt)::int
        ELSE NULL
    END,
    vehicle_age_years_source = CASE
        WHEN gamybos_metai IS NOT NULL THEN 'gamybos_metai'
        WHEN pirm_reg_data IS NOT NULL THEN 'pirm_reg_data'
        WHEN pirm_reg_data_lt IS NOT NULL THEN 'pirm_reg_data_lt'
        ELSE NULL
    END
"""


# DOWN restores the strict pre-fallback ``vehicle_age_years`` semantic
# (gamybos_metai → snapshot_year - gamybos_metai, ELSE NULL). Note this
# does NOT mention ``pirm_reg_data`` or ``pirm_reg_data_lt`` — by design,
# the strict semantic ignores both fallbacks. The companion column drop
# happens AFTER this UPDATE so the schema returns to the previous head's
# expected shape.
DOWN_BACKFILL_SQL = """
UPDATE vehicle_snapshots
SET vehicle_age_years = CASE
    WHEN gamybos_metai IS NOT NULL
        THEN EXTRACT(YEAR FROM snapshot_date)::int - gamybos_metai
    ELSE NULL
END
"""


def upgrade() -> None:
    """Upgrade schema: add ``vehicle_age_years_source`` and backfill."""
    op.add_column(
        "vehicle_snapshots",
        sa.Column("vehicle_age_years_source", sa.Text(), nullable=True),
    )
    op.execute(UP_BACKFILL_SQL)


def downgrade() -> None:
    """Downgrade schema: restore strict semantic + drop the new column."""
    op.execute(DOWN_BACKFILL_SQL)
    op.drop_column("vehicle_snapshots", "vehicle_age_years_source")

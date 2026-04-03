"""fuel category derivation

Revision ID: f4f825345ec7
Revises: 4f0a9c75db47
Create Date: 2026-04-27 12:51:09.472322

This revision realises the ``fuel-category-derivation`` spec
(REQ-2 + REQ-3 + REQ-6). It performs two orthogonal changes in a single
Alembic step:

1. **Schema additive**: adds ``fuel_category`` (Text, NULL) and
   ``fuel_category_source`` (Text, NULL) to ``vehicle_snapshots``.
   ``fuel_category`` records the precedence-ladder bucket from
   ``compute_fuel_category``; values are drawn from the closed 8-string
   set ``{'no_engine', 'electric', 'hybrid', 'diesel', 'petrol',
   'petrol_gas', 'ice_unspecified', 'unknown'}``. ``fuel_category_source``
   records which signal in the precedence ladder fired; values are drawn
   from the closed 6-string set ``{'kategorija_klase', 'elektrine_tp',
   'galia_elektr', 'hibridines_tp_kategorija', 'degalai',
   'darbinis_turis', NULL}``. No Postgres ``ENUM`` is used (the whitelist
   is enforced at the application layer in ``compute_fuel_category``) —
   the precedence-ladder pattern is inherited from
   ``vehicle-age-fallback``.

2. **Backfill UPDATE**: a single ``UPDATE ... FROM (SELECT ... LEFT JOIN
   <lookup> ...) sub`` recomputes BOTH new columns for every existing row
   using the locked precedence ladder mirrored from
   ``compute_fuel_category``. The SQL ``CASE WHEN`` branch order MUST
   match the Python if/elif ladder line-by-line — reviewer enforces this
   equivalence and the migration test in
   ``tests/modules/vehicles/test_fuel_category_migration.py`` pins it via
   a byte-equivalence assertion (every fixture row's SQL output equals
   the Python helper output).

The UP SQL body is exposed as a module-level constant ``UP_BACKFILL_SQL``
so the migration test runs the byte-identical SQL that production runs
— drift between the two surfaces as a red test, not a silent data
discrepancy. The DOWN body is two ``op.drop_column`` calls; no
DOWN_BACKFILL_SQL constant is needed because the migration is purely
additive (no pre-existing column data needs restoration on rollback).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4f825345ec7"
down_revision: str | Sequence[str] | None = "4f0a9c75db47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# ---------------------------------------------------------------------------
# Backfill SQL — exposed as a module-level constant so the migration test
# imports the byte-identical string the migration runs in production.
# Keep the CASE-WHEN order locked to the Python if/elif ladder in
# ``app.modules.vehicles.services.compute_fuel_category``:
#   1. kategorija_klase code in ('O1','O2','O3','O4')   → 'no_engine'
#   2. elektrine_tp code = 'Y'                          → 'electric'
#   3. galia_elektr > 0 AND darbinis_turis IS NULL/0    → 'electric'
#   4. hibridines_tp_kategorija_id IS NOT NULL          → 'hybrid'
#   5. degalai code = 'Dyzelinas'                       → 'diesel'
#   6. degalai code = 'Benzinas'                        → 'petrol'
#   7. degalai code LIKE '%Dujos%' / '%Suskystintos_dujos%' /
#      '%Gamtinės_dujos%'                               → 'petrol_gas'
#   8. darbinis_turis > 0                               → 'ice_unspecified'
#   9. else                                             → 'unknown' / NULL source
#
# The subquery LEFT-JOINs each lookup table by id so the lookup CODES are
# accessible to the CASE-WHEN branches. Postgres' planner converts the
# JOINs to hash joins against the tiny lookup tables (≤30 rows total)
# — they're not nested-loop hot paths even on the 2.33M-row snapshot.
# ---------------------------------------------------------------------------

UP_BACKFILL_SQL = """
UPDATE vehicle_snapshots vs
SET
    fuel_category = sub.fuel_category,
    fuel_category_source = sub.fuel_category_source
FROM (
    SELECT
        vs2.snapshot_date,
        vs2.row_hash,
        CASE
            WHEN kk.code IN ('O1','O2','O3','O4') THEN 'no_engine'
            WHEN et.code = 'Y' THEN 'electric'
            WHEN vs2.galia_elektr IS NOT NULL
                 AND vs2.galia_elektr > 0
                 AND (vs2.darbinis_turis IS NULL OR vs2.darbinis_turis = 0)
                THEN 'electric'
            WHEN htk.code IS NOT NULL THEN 'hybrid'
            WHEN d.code = 'Dyzelinas' THEN 'diesel'
            WHEN d.code = 'Benzinas' THEN 'petrol'
            WHEN d.code LIKE '%Dujos%'
                 OR d.code LIKE '%Suskystintos_dujos%'
                 OR d.code LIKE '%Gamtinės_dujos%'
                THEN 'petrol_gas'
            WHEN vs2.darbinis_turis IS NOT NULL AND vs2.darbinis_turis > 0
                THEN 'ice_unspecified'
            ELSE 'unknown'
        END AS fuel_category,
        CASE
            WHEN kk.code IN ('O1','O2','O3','O4') THEN 'kategorija_klase'
            WHEN et.code = 'Y' THEN 'elektrine_tp'
            WHEN vs2.galia_elektr IS NOT NULL
                 AND vs2.galia_elektr > 0
                 AND (vs2.darbinis_turis IS NULL OR vs2.darbinis_turis = 0)
                THEN 'galia_elektr'
            WHEN htk.code IS NOT NULL THEN 'hibridines_tp_kategorija'
            WHEN d.code = 'Dyzelinas' OR d.code = 'Benzinas' THEN 'degalai'
            WHEN d.code LIKE '%Dujos%'
                 OR d.code LIKE '%Suskystintos_dujos%'
                 OR d.code LIKE '%Gamtinės_dujos%'
                THEN 'degalai'
            WHEN vs2.darbinis_turis IS NOT NULL AND vs2.darbinis_turis > 0
                THEN 'darbinis_turis'
            ELSE NULL
        END AS fuel_category_source
    FROM vehicle_snapshots vs2
    LEFT JOIN kategorija_klase kk ON kk.id = vs2.kategorija_klase_id
    LEFT JOIN elektrine_tp et ON et.id = vs2.elektrine_tp_id
    LEFT JOIN hibridines_tp_kategorija htk
        ON htk.id = vs2.hibridines_tp_kategorija_id
    LEFT JOIN degalai d ON d.id = vs2.degalai_id
) AS sub
WHERE vs.snapshot_date = sub.snapshot_date AND vs.row_hash = sub.row_hash
"""


def upgrade() -> None:
    """Upgrade schema: add the 2 new derived columns + backfill."""
    op.add_column(
        "vehicle_snapshots",
        sa.Column("fuel_category", sa.Text(), nullable=True),
    )
    op.add_column(
        "vehicle_snapshots",
        sa.Column("fuel_category_source", sa.Text(), nullable=True),
    )
    op.execute(UP_BACKFILL_SQL)


def downgrade() -> None:
    """Downgrade schema: drop both derived columns (additive-reversal)."""
    op.drop_column("vehicle_snapshots", "fuel_category_source")
    op.drop_column("vehicle_snapshots", "fuel_category")

"""parts demand projection confidence-interval columns (Phase 3)

Revision ID: c4a7e2d1b803
Revises: dbb0b277fd6d
Create Date: 2026-04-30

Adds 6 nullable Integer columns to ``parts_demand_estimate`` so Phase 3
can store per-window 80% confidence intervals derived from the cohort's
10th / 90th percentile annual km rates (per spec REQ-4):

    projected_3mo_lower, projected_3mo_upper,
    projected_6mo_lower, projected_6mo_upper,
    projected_12mo_lower, projected_12mo_upper

All six columns are nullable Integer; existing Phase 1 / Phase 2 rows
land with NULL on each (per spec § Pre-resolved decisions #6 — no
retroactive recompute, NULL is the explicit "not Phase 3" sentinel).

The columns sit alongside the legacy ``confidence_lower`` /
``confidence_upper`` (which Phase 1 populated with the placeholder
``floor(eligible_now * 0.85)`` / ``ceil(eligible_now * 1.15)`` band).
The legacy two columns stay; Phase 3+ snapshots will populate the new
six columns and the frontend's window-aware widget switches over to
those. A future spec may drop the legacy two once historical Phase 1+2
consumers are migrated.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4a7e2d1b803"
down_revision: str | Sequence[str] | None = "dbb0b277fd6d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_NEW_COLUMNS: tuple[str, ...] = (
    "projected_3mo_lower",
    "projected_3mo_upper",
    "projected_6mo_lower",
    "projected_6mo_upper",
    "projected_12mo_lower",
    "projected_12mo_upper",
)


def upgrade() -> None:
    """Add 6 nullable Integer columns; existing rows get NULL."""
    for col in _NEW_COLUMNS:
        op.add_column(
            "parts_demand_estimate",
            sa.Column(col, sa.Integer(), nullable=True),
        )


def downgrade() -> None:
    """Drop the 6 columns in reverse insert order for symmetry."""
    for col in reversed(_NEW_COLUMNS):
        op.drop_column("parts_demand_estimate", col)

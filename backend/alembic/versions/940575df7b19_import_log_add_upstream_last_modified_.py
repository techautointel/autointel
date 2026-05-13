"""import_log: add upstream_last_modified + upstream_etag

Revision ID: 940575df7b19
Revises: 8f1a3c2e9b4d
Create Date: 2026-05-13

T01 of ``regitra-auto-ingest``: extend the ``import_log`` audit table
with two nullable anchor columns the daily HEAD-compare beat task uses
to detect upstream change.

Columns (REQ-1):

- ``upstream_last_modified`` TIMESTAMPTZ NULL — the value of the
  publisher's ``Last-Modified`` response header for the run that
  produced this row, parsed via ``email.utils.parsedate_to_datetime``
  (UTC instant).
- ``upstream_etag`` TEXT NULL — the publisher's ``ETag`` response header
  verbatim (strong or weak ETag; persisted as opaque ASCII).

Both columns are NULL on historical rows produced by
``data-ingestion-tp`` + ``-perf`` (no ``server_default`` and no Python
``default`` on the ORM side) so the manual ``ingest`` CLI continues to
write NULL. Only the new ``regitra-pull`` / auto-ingest beat path
populates them (via a narrow post-``stream_ingest`` UPDATE issued from
``app.modules.vehicles.auto_ingest`` in T03).

No index, no constraint, no default — purely additive. Reversible via
``alembic downgrade -1`` (two ``op.drop_column`` calls in reverse order).

HUMAN-GATED by default per CLAUDE.md autonomous-loop policy; applied
directly inside T01 under the user's standing
``feedback_apply_migrations`` grant (overrides CLAUDE.md default for
this codebase) — same convention as ev-charging T01.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "940575df7b19"
down_revision: str | Sequence[str] | None = "8f1a3c2e9b4d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Append the two upstream-anchor columns to ``import_log`` (REQ-1)."""
    op.add_column(
        "import_log",
        sa.Column(
            "upstream_last_modified",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "import_log",
        sa.Column("upstream_etag", sa.String(), nullable=True),
    )


def downgrade() -> None:
    """Drop both columns in reverse declaration order."""
    op.drop_column("import_log", "upstream_etag")
    op.drop_column("import_log", "upstream_last_modified")

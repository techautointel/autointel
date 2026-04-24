"""parts_demand_foundation

Revision ID: dbb0b277fd6d
Revises: d5d40605c2cd
Create Date: 2026-04-29

This migration ships the AI-1 Phase 1 schema:

* ``parts_catalog`` — 15-row reference catalog (10 consumables + 5
  wear items). Stable ``display_order`` 1..15 (REQ-1).
* ``service_schedule`` — 450-row manually-curated catalog covering
  10 brands × 1 representative model × 3 year-bands × 15 parts. All
  rows ship with ``source='manual'`` per REQ-15. Hand-curated
  interval values cross-referenced against publicly available
  manufacturer service schedules; uncertain entries marked
  ``source_confidence='low'`` for Phase 5 admin review (REQ-2).
* ``parts_demand_estimate`` — materialization fact table refreshed
  by the Celery task after each ingest finalize. Three indexes per
  REQ-3.

Determinism: the seed payloads are exposed as module-level constants
(``PARTS_CATALOG_SEED`` / ``SERVICE_SCHEDULE_SEED``) so the migration
test imports the byte-identical row tuples that the migration's
``op.bulk_insert`` pushes into Postgres at upgrade time. ``upgrade
head → downgrade -1 → upgrade head`` produces identical row counts
and identical row contents (REQ-2 acceptance, migration determinism
test).

Downgrade order: DELETE ``parts_demand_estimate`` (no seed there;
just a clean wipe) → DELETE ``service_schedule`` seed →
DELETE ``parts_catalog`` seed → DROP ``parts_demand_estimate``
indexes → DROP all 3 tables in reverse FK order
(``parts_demand_estimate`` first, ``service_schedule`` second,
``parts_catalog`` last). DROP TABLE drops rows transitively but the
explicit DELETEs make the intent auditable per design.md "Risk:
Alembic migration is data-bearing".

HUMAN-GATED: per CLAUDE.md autonomous-loop policy + spec REQ-3, the
agent surfaces ``cd backend && uv run alembic upgrade head`` and the
operator runs it. The user's ``feedback_apply_migrations`` memory
overrides this for interactive sessions.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "dbb0b277fd6d"
down_revision: str | Sequence[str] | None = "d5d40605c2cd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# ---------------------------------------------------------------------------
# Seed payloads — exposed as module-level constants so the migration test
# can import the byte-identical row tuples that ship to Postgres.
# ---------------------------------------------------------------------------

# REQ-1: exactly 15 rows. ``display_order`` is 1..15 unique. Codes are
# lowercase snake_case. Categories are in ``{'consumable', 'wear'}``.
PARTS_CATALOG_SEED: list[dict] = [
    {
        "code": "oil_filter",
        "name_en": "Oil filter",
        "category": "consumable",
        "display_order": 1,
    },
    {
        "code": "air_filter",
        "name_en": "Air filter",
        "category": "consumable",
        "display_order": 2,
    },
    {
        "code": "cabin_filter",
        "name_en": "Cabin filter",
        "category": "consumable",
        "display_order": 3,
    },
    {
        "code": "oil_change",
        "name_en": "Oil change service",
        "category": "consumable",
        "display_order": 4,
    },
    {
        "code": "brake_pads_front",
        "name_en": "Brake pads (front)",
        "category": "consumable",
        "display_order": 5,
    },
    {
        "code": "brake_pads_rear",
        "name_en": "Brake pads (rear)",
        "category": "consumable",
        "display_order": 6,
    },
    {
        "code": "brake_fluid",
        "name_en": "Brake fluid",
        "category": "consumable",
        "display_order": 7,
    },
    {
        "code": "coolant",
        "name_en": "Coolant",
        "category": "consumable",
        "display_order": 8,
    },
    {
        "code": "spark_plugs",
        "name_en": "Spark plugs",
        "category": "consumable",
        "display_order": 9,
    },
    {
        "code": "wiper_blades",
        "name_en": "Wiper blades",
        "category": "consumable",
        "display_order": 10,
    },
    {
        "code": "timing_belt",
        "name_en": "Timing belt",
        "category": "wear",
        "display_order": 11,
    },
    {
        "code": "clutch",
        "name_en": "Clutch",
        "category": "wear",
        "display_order": 12,
    },
    {
        "code": "alternator",
        "name_en": "Alternator",
        "category": "wear",
        "display_order": 13,
    },
    {
        "code": "water_pump",
        "name_en": "Water pump",
        "category": "wear",
        "display_order": 14,
    },
    {
        "code": "brake_discs_front",
        "name_en": "Brake discs (front)",
        "category": "wear",
        "display_order": 15,
    },
]


# ---------------------------------------------------------------------------
# Service-schedule seed builder — 10 brands × 1 model × 3 year-bands × 15
# parts = 450 rows. Hand-curated interval values per part, with brand-
# specific overrides for known timing-chain vs timing-belt distinctions
# (Toyota / Honda / BMW often ship chains; Skoda / VW / Audi / Renault /
# Ford / Mercedes-Benz / Opel / Nissan vary by engine family — we use a
# single representative per brand and mark uncertain entries `low`).
# ---------------------------------------------------------------------------

# Generic interval defaults — per part, used when no brand-specific
# override applies. Cross-referenced against Toyota / VW / Mercedes
# manufacturer manuals + MotorEasy / HaynesPro free-tier.
_DEFAULT_INTERVALS: dict[str, tuple[int | None, int | None, str]] = {
    # part_code: (interval_km, interval_years, source_confidence)
    "oil_filter": (15_000, None, "high"),
    "air_filter": (30_000, None, "high"),
    "cabin_filter": (30_000, 2, "high"),
    "oil_change": (15_000, 1, "high"),
    "brake_pads_front": (50_000, None, "medium"),
    "brake_pads_rear": (70_000, None, "medium"),
    "brake_fluid": (None, 2, "high"),
    "coolant": (None, 5, "medium"),
    "spark_plugs": (60_000, None, "medium"),
    "wiper_blades": (None, 1, "high"),
    "timing_belt": (100_000, 6, "medium"),
    "clutch": (150_000, None, "low"),
    "alternator": (200_000, None, "low"),
    "water_pump": (120_000, None, "medium"),
    "brake_discs_front": (100_000, None, "medium"),
}

# Per-brand overrides where the default doesn't fit (e.g. Toyota / Honda /
# BMW timing chains, diesel-only models with longer service intervals).
# Keys are (marke, part_code) pairs. Values follow the same triple shape
# as ``_DEFAULT_INTERVALS``.
_BRAND_OVERRIDES: dict[tuple[str, str], tuple[int | None, int | None, str]] = {
    # TOYOTA — Corolla petrol uses timing chain (no replacement) and
    # platinum spark plugs (longer interval).
    ("TOYOTA", "timing_belt"): (200_000, 10, "low"),
    ("TOYOTA", "spark_plugs"): (100_000, None, "medium"),
    ("TOYOTA", "oil_change"): (15_000, 1, "high"),
    # BMW 320 — timing chain, longer brake-pad life on premium pads.
    ("BMW", "timing_belt"): (200_000, 10, "low"),
    ("BMW", "brake_pads_front"): (60_000, None, "medium"),
    ("BMW", "spark_plugs"): (90_000, None, "medium"),
    # MERCEDES-BENZ C-class — chain, longer service interval.
    ("MERCEDES-BENZ", "timing_belt"): (200_000, 10, "low"),
    ("MERCEDES-BENZ", "oil_change"): (20_000, 1, "medium"),
    # AUDI A4 — timing chain (recent generations), TFSI engine plug life.
    ("AUDI", "timing_belt"): (180_000, 10, "low"),
    ("AUDI", "spark_plugs"): (90_000, None, "medium"),
    # VOLKSWAGEN GOLF — timing belt typical, mark low confidence per
    # engine-family ambiguity.
    ("VOLKSWAGEN", "timing_belt"): (120_000, 6, "low"),
    # SKODA OCTAVIA — same VAG engines as VW Golf.
    ("SKODA", "timing_belt"): (120_000, 6, "low"),
    # RENAULT MEGANE — TCe engine family, belt-driven.
    ("RENAULT", "timing_belt"): (90_000, 5, "low"),
    # FORD FOCUS — Ecoboost has wet belt; mark low confidence due to
    # engine-family ambiguity.
    ("FORD", "timing_belt"): (100_000, 6, "low"),
    # OPEL ASTRA — chain on most recent gens; conservative overall.
    ("OPEL", "timing_belt"): (150_000, 8, "low"),
    # NISSAN QASHQAI — chain; spark plug interval shorter than VAG.
    ("NISSAN", "timing_belt"): (200_000, 10, "low"),
    ("NISSAN", "spark_plugs"): (60_000, None, "medium"),
}


# Brand × representative model used in the seed. Brand strings are
# uppercase to match the publisher's ``MARKE`` column convention (see
# ``backend/tests/vehicles/fixtures/sample-regional.csv``).
_BRAND_MODELS: list[tuple[str, str]] = [
    ("TOYOTA", "COROLLA"),
    ("VOLKSWAGEN", "GOLF"),
    ("SKODA", "OCTAVIA"),
    ("RENAULT", "MEGANE"),
    ("FORD", "FOCUS"),
    ("BMW", "320"),
    ("MERCEDES-BENZ", "C200"),
    ("AUDI", "A4"),
    ("OPEL", "ASTRA"),
    ("NISSAN", "QASHQAI"),
]

# Three 5-year bands (inclusive on both sides) per spec REQ-2 + Decision #3.
# The spec requires ``≥3`` bands per (brand, model) for ``≥400`` rows; we
# ship exactly three to land at the design-pinned 450 (10 × 3 × 15).
_YEAR_BANDS: list[tuple[int, int]] = [
    (2005, 2009),
    (2010, 2014),
    (2015, 2019),
]


def _build_service_schedule_seed() -> list[dict]:
    """Build the 450-row service-schedule seed deterministically.

    The function iterates brand×year_band×part in stable order so the
    seed payload is the byte-identical list across every invocation.
    Used both at migration time (via ``op.bulk_insert``) and in the
    determinism test.
    """
    out: list[dict] = []
    for marke, model in _BRAND_MODELS:
        for band_start, band_end in _YEAR_BANDS:
            for part in PARTS_CATALOG_SEED:
                code = part["code"]
                interval_km, interval_years, confidence = _BRAND_OVERRIDES.get(
                    (marke, code), _DEFAULT_INTERVALS[code]
                )
                out.append(
                    {
                        "marke": marke,
                        "komercinis_pav": model,
                        "year_band_start": band_start,
                        "year_band_end": band_end,
                        "part_code": code,  # resolved to part_id at INSERT time
                        "interval_km": interval_km,
                        "interval_years": interval_years,
                        "source_confidence": confidence,
                        "source": "manual",
                    }
                )
    return out


SERVICE_SCHEDULE_SEED: list[dict] = _build_service_schedule_seed()


# ---------------------------------------------------------------------------
# Upgrade / downgrade implementations.
# ---------------------------------------------------------------------------


def upgrade() -> None:
    """Create 3 tables + 3 indexes + bulk-insert seed rows (REQ-1, REQ-2, REQ-3)."""
    op.create_table(
        "parts_catalog",
        sa.Column(
            "id", sa.Integer(), autoincrement=True, nullable=False
        ),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("display_order"),
    )

    op.create_table(
        "service_schedule",
        sa.Column("marke", sa.Text(), nullable=False),
        sa.Column("komercinis_pav", sa.Text(), nullable=False),
        sa.Column("year_band_start", sa.Integer(), nullable=False),
        sa.Column("year_band_end", sa.Integer(), nullable=False),
        sa.Column("part_id", sa.Integer(), nullable=False),
        sa.Column("interval_km", sa.Integer(), nullable=True),
        sa.Column("interval_years", sa.Integer(), nullable=True),
        sa.Column("source_confidence", sa.Text(), nullable=False),
        sa.Column(
            "source",
            sa.Text(),
            nullable=False,
            server_default="manual",
        ),
        sa.ForeignKeyConstraint(["part_id"], ["parts_catalog.id"]),
        sa.PrimaryKeyConstraint(
            "marke",
            "komercinis_pav",
            "year_band_start",
            "year_band_end",
            "part_id",
            name="pk_service_schedule",
        ),
    )

    op.create_table(
        "parts_demand_estimate",
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("marke", sa.Text(), nullable=False),
        sa.Column("komercinis_pav", sa.Text(), nullable=False),
        sa.Column("region_code", sa.Text(), nullable=False),
        sa.Column("part_id", sa.Integer(), nullable=False),
        sa.Column("eligible_now", sa.Integer(), nullable=False),
        sa.Column("projected_3mo", sa.Integer(), nullable=False),
        sa.Column("projected_6mo", sa.Integer(), nullable=False),
        sa.Column("projected_12mo", sa.Integer(), nullable=False),
        sa.Column("mean_age_years", sa.Float(), nullable=True),
        sa.Column("mean_mileage_km", sa.Float(), nullable=True),
        sa.Column("confidence_lower", sa.Integer(), nullable=False),
        sa.Column("confidence_upper", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["part_id"], ["parts_catalog.id"]),
        sa.PrimaryKeyConstraint(
            "snapshot_date",
            "marke",
            "komercinis_pav",
            "region_code",
            "part_id",
            name="pk_parts_demand_estimate",
        ),
    )
    op.create_index(
        "ix_parts_demand_estimate_snap_part",
        "parts_demand_estimate",
        ["snapshot_date", "part_id"],
    )
    op.create_index(
        "ix_parts_demand_estimate_snap_region_part",
        "parts_demand_estimate",
        ["snapshot_date", "region_code", "part_id"],
    )
    op.create_index(
        "ix_parts_demand_estimate_snap_marke_part",
        "parts_demand_estimate",
        ["snapshot_date", "marke", "part_id"],
    )

    # Seed parts_catalog first so its PKs are visible for service_schedule FKs.
    parts_catalog_table = sa.table(
        "parts_catalog",
        sa.column("code", sa.Text()),
        sa.column("name_en", sa.Text()),
        sa.column("category", sa.Text()),
        sa.column("display_order", sa.Integer()),
    )
    op.bulk_insert(parts_catalog_table, PARTS_CATALOG_SEED)

    # Resolve part codes → part IDs via SELECT (deterministic by `code`,
    # not by INSERT order — the seed test asserts this).
    bind = op.get_bind()
    code_id_map = dict(
        bind.execute(
            sa.text("SELECT code, id FROM parts_catalog ORDER BY display_order")
        ).fetchall()
    )

    schedule_table = sa.table(
        "service_schedule",
        sa.column("marke", sa.Text()),
        sa.column("komercinis_pav", sa.Text()),
        sa.column("year_band_start", sa.Integer()),
        sa.column("year_band_end", sa.Integer()),
        sa.column("part_id", sa.Integer()),
        sa.column("interval_km", sa.Integer()),
        sa.column("interval_years", sa.Integer()),
        sa.column("source_confidence", sa.Text()),
        sa.column("source", sa.Text()),
    )
    schedule_payload = [
        {
            "marke": row["marke"],
            "komercinis_pav": row["komercinis_pav"],
            "year_band_start": row["year_band_start"],
            "year_band_end": row["year_band_end"],
            "part_id": code_id_map[row["part_code"]],
            "interval_km": row["interval_km"],
            "interval_years": row["interval_years"],
            "source_confidence": row["source_confidence"],
            "source": row["source"],
        }
        for row in SERVICE_SCHEDULE_SEED
    ]
    op.bulk_insert(schedule_table, schedule_payload)


def downgrade() -> None:
    """Reverse upgrade — DELETE seed rows then DROP all 3 tables.

    DELETE order: child tables first (``parts_demand_estimate`` has no
    seed but we wipe to drain any materialized rows for safety), then
    ``service_schedule`` (depends on ``parts_catalog`` via FK), then
    ``parts_catalog``. DROP TABLE order is reverse FK: drop dependents
    first.
    """
    op.execute("DELETE FROM parts_demand_estimate")
    op.execute("DELETE FROM service_schedule")
    op.execute("DELETE FROM parts_catalog")

    op.drop_index(
        "ix_parts_demand_estimate_snap_marke_part",
        table_name="parts_demand_estimate",
    )
    op.drop_index(
        "ix_parts_demand_estimate_snap_region_part",
        table_name="parts_demand_estimate",
    )
    op.drop_index(
        "ix_parts_demand_estimate_snap_part",
        table_name="parts_demand_estimate",
    )

    op.drop_table("parts_demand_estimate")
    op.drop_table("service_schedule")
    op.drop_table("parts_catalog")

"""Parts bounded-context SQLAlchemy models (T01).

Three tables ship in this module:

- ``PartsCatalog`` — 15-row reference catalog of parts (10 consumables +
  5 wear items). Each row carries a stable ``display_order`` 1..15 used
  by the dashboard for sorting (REQ-1).
- ``ServiceSchedule`` — manually-curated service-interval catalog,
  ~450 rows after T03's seed (10 brands x 1 model x 3 year-bands x 15
  parts). Composite PK ``(marke, komercinis_pav, year_band_start,
  year_band_end, part_id)``. The ``source`` column carries the
  Phase 2 seam — Phase 1 only writes ``'manual'`` rows; Phase 2 will
  INSERT additional rows with ``source='gemini'`` non-destructively
  (REQ-2, REQ-15).

  **Source-precedence rule** (Phase 2/5 contract — RECORDED HERE so
  future implementers don't have to re-derive it):
  ``manual_override > manual > gemini``. Phase 1 only ever writes
  ``source='manual'`` rows. Phase 2 will INSERT ``'gemini'`` rows but
  the composite PK ``(marke, komercinis_pav, year_band_start,
  year_band_end, part_id)`` does NOT include ``source``, so a Phase 2
  INSERT for an already-manual key is rejected by Postgres' PK
  constraint. Phase 5's admin-override feature will UPDATE existing
  rows with ``source='manual_override'``. Reading code that surfaces
  service-schedule rows MUST pick the highest-precedence source if
  multiple are ever produced.
- ``PartsDemandEstimate`` — materialized fact table refreshed by the
  Celery task after each ingest finalize. One row per
  ``(snapshot_date, marke, komercinis_pav, region_code, part_id)``
  tuple (REQ-3, REQ-4).

All three tables bind to ``app.core.db.Base`` so ``Base.metadata`` is
the single registry Alembic + the test fixture's ``create_all``
consult. Indexes on ``PartsDemandEstimate`` are declared on the ORM so
``Base.metadata.create_all`` builds them in the testcontainer (mirrors
``vehicle_snapshots`` index discipline).

Whitelist enforcement: ``PartsCatalog.category``,
``ServiceSchedule.source_confidence``, and ``ServiceSchedule.source``
use ``Text`` + an application-layer ``Literal[...]`` annotation — no
Postgres ``ENUM`` types. This matches the precedence-ladder pattern
inherited from ``vehicle-age-fallback`` /
``fuel-category-derivation``.
"""

from __future__ import annotations

from datetime import date  # noqa: TC003 — runtime-resolved by SQLAlchemy Mapped
from typing import Literal

from sqlalchemy import (
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

# Application-layer whitelists — enforced in the Alembic seed body and any
# future writer (Phase 2 Gemini lookup, Phase 5 admin override). No Postgres
# ENUM types are created; the column type stays ``Text`` per the
# fuel-category-derivation precedent.
PartsCategory = Literal["consumable", "wear"]
PARTS_CATEGORIES: tuple[PartsCategory, ...] = ("consumable", "wear")

ServiceScheduleSource = Literal["manual", "gemini", "manual_override"]
SERVICE_SCHEDULE_SOURCES: tuple[ServiceScheduleSource, ...] = (
    "manual",
    "gemini",
    "manual_override",
)

ServiceScheduleConfidence = Literal["high", "medium", "low"]
SERVICE_SCHEDULE_CONFIDENCES: tuple[ServiceScheduleConfidence, ...] = (
    "high",
    "medium",
    "low",
)


class PartsCatalog(Base):
    """REQ-1: 15-row reference catalog of parts the dashboard tracks.

    Seeded by the T03 Alembic migration with stable ``display_order``
    values 1..15 — the seed is deterministic (hardcoded values, not
    insertion-order-derived) so ``upgrade head → downgrade -1 →
    upgrade head`` produces byte-identical row contents.
    """

    __tablename__ = "parts_catalog"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name_en: Mapped[str] = mapped_column(Text, nullable=False)
    # Application-layer whitelist `{'consumable', 'wear'}` — no Postgres ENUM.
    category: Mapped[PartsCategory] = mapped_column(Text, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)


class ServiceSchedule(Base):
    """REQ-2: manually-curated service-interval catalog.

    Composite PK ``(marke, komercinis_pav, year_band_start,
    year_band_end, part_id)`` — note that ``source`` is **NOT** part of
    the PK. This is intentional: it means a Phase 2 ``source='gemini'``
    INSERT is rejected by Postgres when a ``source='manual'`` row
    already exists for the same key (Phase 1 / Phase 2 isolation
    guarantee per REQ-15).

    **Source-precedence rule** (Phase 2/5 contract): ``manual_override
    > manual > gemini``. Phase 1 only writes ``source='manual'`` rows.
    See module-docstring for full rationale.

    ``year_band_start`` and ``year_band_end`` are **inclusive on both
    sides** per spec § Pre-resolved decisions #3.

    ``interval_km`` is NULL when the part is time-only (e.g.
    brake_fluid, coolant, wiper_blades). ``interval_years`` is NULL
    when the part is mileage-only (e.g. brake_pads_front,
    timing_belt). Parts with both populated must satisfy *either*
    rule (OR predicate in REQ-4's eligibility SQL).
    """

    __tablename__ = "service_schedule"

    marke: Mapped[str] = mapped_column(Text, nullable=False)
    komercinis_pav: Mapped[str] = mapped_column(Text, nullable=False)
    year_band_start: Mapped[int] = mapped_column(Integer, nullable=False)
    year_band_end: Mapped[int] = mapped_column(Integer, nullable=False)
    part_id: Mapped[int] = mapped_column(ForeignKey("parts_catalog.id"), nullable=False)
    interval_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    interval_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Application-layer whitelist `{'high','medium','low'}` — no Postgres ENUM.
    source_confidence: Mapped[ServiceScheduleConfidence] = mapped_column(
        Text, nullable=False
    )
    # Application-layer whitelist `{'manual','gemini','manual_override'}`.
    # Default `'manual'` server-side so future writers that forget to set
    # the column still land in the Phase 1 bucket.
    source: Mapped[ServiceScheduleSource] = mapped_column(
        Text, nullable=False, default="manual", server_default="manual"
    )

    __table_args__ = (
        PrimaryKeyConstraint(
            "marke",
            "komercinis_pav",
            "year_band_start",
            "year_band_end",
            "part_id",
            name="pk_service_schedule",
        ),
    )


class PartsDemandEstimate(Base):
    """REQ-3: materialized fact table refreshed per ingest finalize.

    One row per ``(snapshot_date, marke, komercinis_pav, region_code,
    part_id)`` tuple. Refresh is idempotent (the Celery task DELETEs
    rows for the target ``snapshot_date`` BEFORE INSERTing — see
    ``parts.tasks.refresh_parts_demand_estimate`` and REQ-5).

    Phase 1 placeholder columns (per spec § Pre-resolved decisions
    #4 + #5):

    - ``projected_3mo`` / ``projected_6mo`` / ``projected_12mo`` are
      all SET equal to ``eligible_now``. Phase 3 will populate them
      with distinct mileage-projection values.
    - ``confidence_lower = floor(eligible_now * 0.85)``,
      ``confidence_upper = ceil(eligible_now * 1.15)``. Phase 3 will
      populate them from real cohort variance.

    Indexes (REQ-3) ship via ``__table_args__`` so
    ``Base.metadata.create_all`` builds them in the testcontainer
    AND the T03 Alembic migration's ``create_index`` calls are
    redundant-but-aligned.
    """

    __tablename__ = "parts_demand_estimate"

    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    marke: Mapped[str] = mapped_column(Text, nullable=False)
    komercinis_pav: Mapped[str] = mapped_column(Text, nullable=False)
    region_code: Mapped[str] = mapped_column(Text, nullable=False)
    part_id: Mapped[int] = mapped_column(ForeignKey("parts_catalog.id"), nullable=False)
    eligible_now: Mapped[int] = mapped_column(Integer, nullable=False)
    projected_3mo: Mapped[int] = mapped_column(Integer, nullable=False)
    projected_6mo: Mapped[int] = mapped_column(Integer, nullable=False)
    projected_12mo: Mapped[int] = mapped_column(Integer, nullable=False)
    mean_age_years: Mapped[float | None] = mapped_column(Float, nullable=True)
    mean_mileage_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_lower: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence_upper: Mapped[int] = mapped_column(Integer, nullable=False)
    # Phase 3 (REQ-4): per-window 80% confidence-interval columns derived from
    # the cohort's 10th / 90th percentile annual km rate. All six are nullable
    # Integer; Phase 1 / Phase 2 rows ship with NULL because no retroactive
    # recompute is performed (spec § Pre-resolved decisions #6).
    projected_3mo_lower: Mapped[int | None] = mapped_column(Integer, nullable=True)
    projected_3mo_upper: Mapped[int | None] = mapped_column(Integer, nullable=True)
    projected_6mo_lower: Mapped[int | None] = mapped_column(Integer, nullable=True)
    projected_6mo_upper: Mapped[int | None] = mapped_column(Integer, nullable=True)
    projected_12mo_lower: Mapped[int | None] = mapped_column(Integer, nullable=True)
    projected_12mo_upper: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        PrimaryKeyConstraint(
            "snapshot_date",
            "marke",
            "komercinis_pav",
            "region_code",
            "part_id",
            name="pk_parts_demand_estimate",
        ),
        Index(
            "ix_parts_demand_estimate_snap_part",
            "snapshot_date",
            "part_id",
        ),
        Index(
            "ix_parts_demand_estimate_snap_region_part",
            "snapshot_date",
            "region_code",
            "part_id",
        ),
        Index(
            "ix_parts_demand_estimate_snap_marke_part",
            "snapshot_date",
            "marke",
            "part_id",
        ),
    )


__all__ = [
    "PARTS_CATEGORIES",
    "SERVICE_SCHEDULE_CONFIDENCES",
    "SERVICE_SCHEDULE_SOURCES",
    "PartsCatalog",
    "PartsCategory",
    "PartsDemandEstimate",
    "ServiceSchedule",
    "ServiceScheduleConfidence",
    "ServiceScheduleSource",
]

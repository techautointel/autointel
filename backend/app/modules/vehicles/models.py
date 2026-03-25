"""Vehicles bounded-context SQLAlchemy models — T01 lookup tables (REQ-1).

This task ships the **13 lookup-table ORM classes** that the publisher's TP
(Transporto Priemonės) snapshot uses for low-cardinality enum-grade columns.
Each lookup table follows a uniform shape per `design.md` § "13 lookup
tables (uniform shape)":

- ``id`` — integer PK (auto-increment via SQLAlchemy's ``Integer`` PK default)
- ``code`` — string, NOT NULL, UNIQUE (the literal CSV string,
  e.g. ``"VIL"``, ``"Dyzelinas"``, ``"M1"``)
- ``description_en`` — nullable text (auto-discovered rows ship NULL;
  description backfill is a separate later spec)
- ``description_lt`` — nullable text
- ``sort_order`` — nullable integer (driven by future presentation needs)

All tables bind to ``Base`` from ``app.core.db`` so ``Base.metadata`` is
the one registry Alembic + the test fixture's ``create_all`` consult.

Scope of this module right now (T01):

- 13 lookup-table classes only. The big ``VehicleSnapshot`` table and
  ``ImportLog`` land in T02; ``alembic/env.py`` registration also lands
  in T02 (once the full models module compiles).

Import discipline: this module imports ``app.core.db.Base`` for metadata
registration and the SQLAlchemy ORM types only. **No DB connection or
network side effects at import time.**
"""

from __future__ import annotations

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class _LookupBase(Base):
    """Abstract base carrying the uniform shape shared by all 13 lookup tables.

    Marked ``__abstract__ = True`` so SQLAlchemy does NOT register a table
    for this class itself — only its concrete subclasses get tables. Each
    subclass overrides ``__tablename__`` (and nothing else); the column
    definitions are inherited verbatim so a single change here propagates
    to all 13 lookup tables.
    """

    __abstract__ = True

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # The literal CSV string (e.g. ``"VIL"``, ``"Dyzelinas"``, ``"M1"``).
    # Stored as TEXT-equivalent (no length cap) — codes are short but we
    # don't want to commit to a length now and discover a 33-char outlier
    # later in production data.
    code: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    description_en: Mapped[str | None] = mapped_column(String, nullable=True)
    description_lt: Mapped[str | None] = mapped_column(String, nullable=True)
    sort_order: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Apskritis(_LookupBase):
    """County lookup — values like ``"VIL"``, ``"KAU"`` (REQ-1)."""

    __tablename__ = "apskritis"


class Degalai(_LookupBase):
    """Fuel-type lookup — ``"Dyzelinas"``, ``"Benzinas"``, ``"--"`` (REQ-1)."""

    __tablename__ = "degalai"


class DeguluRezimas(_LookupBase):
    """Fuel-mode lookup — ``"M"``, ``"N"`` (REQ-1)."""

    __tablename__ = "degalu_rezimas"


class KategorijaKlase(_LookupBase):
    """Vehicle-category lookup — ``"M1"``, ``"L3e"``, etc. (REQ-1)."""

    __tablename__ = "kategorija_klase"


class VairasDesineje(_LookupBase):
    """Right-hand-drive flag lookup — ``"Y"`` / ``""`` (REQ-1)."""

    __tablename__ = "vairas_desineje"


class DaeStatusas(_LookupBase):
    """DAE-status lookup — ``"T"`` (allowed) / ``"N"`` (prohibited) (REQ-1)."""

    __tablename__ = "dae_statusas"


class ValdTipas(_LookupBase):
    """Holder-type lookup — ``"Fizinis"`` / ``"Juridinis"`` (REQ-1)."""

    __tablename__ = "vald_tipas"


class PavaruDezesTipas(_LookupBase):
    """Gearbox-type lookup — ``"NTST"``, ``"ATMTCT"`` (REQ-1)."""

    __tablename__ = "pavaru_dezes_tipas"


class UzbaigtumoPakopa(_LookupBase):
    """Completion-stage lookup — ``"Komplektinė"``, etc. (REQ-1)."""

    __tablename__ = "uzbaigtumo_pakopa"


class HibridinesTpKategorija(_LookupBase):
    """Hybrid-vehicle category lookup (REQ-1)."""

    __tablename__ = "hibridines_tp_kategorija"


class ElektrineTp(_LookupBase):
    """Pure-electric flag lookup — ``"Y"`` / ``"N"`` / ``""`` (REQ-1)."""

    __tablename__ = "elektrine_tp"


class SpecKodas(_LookupBase):
    """Special-purpose code lookup — ``"--"``, etc. (REQ-1)."""

    __tablename__ = "spec_kodas"


class ValdGimDatInt(_LookupBase):
    """Holder birth-date interval lookup — ``"1980-1984"``, etc. (REQ-1)."""

    __tablename__ = "vald_gim_dat_int"


__all__ = [
    "Apskritis",
    "DaeStatusas",
    "Degalai",
    "DeguluRezimas",
    "ElektrineTp",
    "HibridinesTpKategorija",
    "KategorijaKlase",
    "PavaruDezesTipas",
    "SpecKodas",
    "UzbaigtumoPakopa",
    "VairasDesineje",
    "ValdGimDatInt",
    "ValdTipas",
]

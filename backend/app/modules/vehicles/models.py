"""Vehicles bounded-context SQLAlchemy models (REQ-1, REQ-13).

This module ships the **15 ORM classes** for the publisher's TP
(Transporto Priemonės) snapshot:

- **13 lookup tables** (T01) — uniform ``id``/``code``/``description_en``/
  ``description_lt``/``sort_order`` shape, one per low-cardinality enum-grade
  column.
- **``VehicleSnapshot``** (T02) — the big fact table (69 source columns +
  6 derived + 3 identity + 2 metadata = 80 columns). PK is
  ``(snapshot_date, row_hash)`` so the same physical snapshot can be loaded
  multiple times idempotently and historical snapshots co-exist namespaced
  by ``snapshot_date``. Identity columns (``soft_identity_hash``,
  ``is_anonymized``, ``soft_identity_collision_count``) materialize REQ-13's
  cross-snapshot vehicle-tracking primitives. The ``vehicle-age-fallback``
  spec (T02) widened the derived-column set from 3 -> 4 by adding
  ``vehicle_age_years_source`` (Text NULL) — the companion column that
  records which fallback tier supplied ``vehicle_age_years``. The
  ``fuel-category-derivation`` spec (T02) widens it again from 4 -> 6 by
  adding ``fuel_category`` + ``fuel_category_source`` (Text NULL pair) —
  the precedence-ladder bucket and the source signal that fired for it.
- **``ImportLog``** (T02) — per-run audit row capturing
  start / finish timestamps, row counters, terminal status (running /
  succeeded / failed), and a single-line error summary on failure.

Column-name discipline: source-CSV column names land **lower-cased** as the
SQL column name (Postgres convention). The 3 publisher metadata typos
(``INDIVIDUAL_PATVIRTINIMO_NR``, ``DARBINIS_TURIS``, ``GALIOJIMO_LAIK``) use
the **data-file** spelling per spec § "Pre-resolved decisions" #3.

Type bucketing for ``VehicleSnapshot`` source columns follows
``docs/data-analysis/tp-parko-report.md``:
24 ``BigInteger`` · 6 ``Float`` · 4 ``Date`` · 13 lookup-FK ``Integer`` ·
22 high-cardinality ``String``.

All tables bind to ``Base`` from ``app.core.db`` so ``Base.metadata`` is the
one registry Alembic + the test fixture's ``create_all`` consult.

Indexes are **deliberately** not declared on the ORM classes here — REQ-2's
index set lands with the migration in T07. The exception (T06) is the
``(soft_identity_hash, snapshot_date)`` composite index needed for the
collision-count UPDATE pass; that goes in via a future T06 ``Index(...)``
declaration so ``Base.metadata.create_all`` builds it for tests.

Import discipline: this module imports ``app.core.db.Base`` and SQLAlchemy
ORM types only. **No DB connection or network side effects at import time.**
"""

from __future__ import annotations

from datetime import (
    date,  # noqa: TC003 — runtime-resolved via SQLAlchemy Mapped annotation
    datetime,  # noqa: TC003 — runtime-resolved via SQLAlchemy Mapped annotation
)
from typing import Literal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    PrimaryKeyConstraint,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

# REQ-5: ``import_log.status`` is a 3-state enum. Defined as a module-level
# Literal so route/service layers can reuse the type without re-stating the
# values. The actual SQL enum is materialized via ``Enum(*IMPORT_LOG_STATUSES,
# name="import_log_status", native_enum=True)`` on the ImportLog mapping.
ImportLogStatus = Literal["running", "succeeded", "failed"]
IMPORT_LOG_STATUSES: tuple[ImportLogStatus, ...] = ("running", "succeeded", "failed")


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


class VehicleSnapshot(Base):
    """The big fact table — one row per (snapshot, vehicle) (REQ-1, REQ-13).

    Storage model is **append-only per snapshot**: every row is namespaced by
    ``snapshot_date`` and we do NOT deduplicate identical rows across
    snapshots (a vehicle unchanged between Jan + Apr is stored twice). That
    keeps "as-of <date>" queries trivial — every read filters to a single
    ``snapshot_date``. The composite PK ``(snapshot_date, row_hash)`` plus
    ``INSERT ... ON CONFLICT DO NOTHING`` makes re-ingesting the same file
    idempotent (REQ-4).

    Column groups:

    1. **69 source columns** — verbatim names from ``docs/findings.md``,
       lower-cased, with the 3 typo-tolerated data-file spellings
       (``individual_patvirtinimo_nr`` / ``darbinis_turis`` /
       ``galiojimo_laik``). All nullable because the source CSV has many
       empty values; FK columns to lookups are also nullable for the same
       reason.
    2. **6 derived columns** (REQ-1, spec § Pre-resolved #1; widened to 4
       by ``vehicle-age-fallback`` REQ-1 / REQ-2; widened to 6 by
       ``fuel-category-derivation`` REQ-1 / REQ-2) — computed at ingest
       time, all nullable when the upstream signals are missing.
       ``vehicle_age_years_source`` records which fallback tier supplied
       ``vehicle_age_years`` per row; values are drawn from the closed
       set ``{'gamybos_metai', 'pirm_reg_data', 'pirm_reg_data_lt',
       NULL}`` enforced at the application layer (no Postgres ENUM).
       ``fuel_category`` is the precedence-ladder bucket from
       ``compute_fuel_category``; values are drawn from the closed
       8-string whitelist ``{'no_engine', 'electric', 'hybrid', 'diesel',
       'petrol', 'petrol_gas', 'ice_unspecified', 'unknown'}`` (NULL is
       semantically equivalent to ``'unknown'``). ``fuel_category_source``
       records which signal in the precedence ladder fired; values are
       drawn from the closed 6-string whitelist ``{'kategorija_klase',
       'elektrine_tp', 'galia_elektr', 'hibridines_tp_kategorija',
       'degalai', 'darbinis_turis', NULL}``. Both whitelists are
       enforced at the application layer (no Postgres ENUM) — the
       precedence-ladder pattern is inherited from
       ``vehicle-age-fallback``.
    3. **3 identity columns** (REQ-13) — ``soft_identity_hash`` (32-byte
       SHA-256 raw, NOT NULL), ``is_anonymized`` (boolean NOT NULL),
       ``soft_identity_collision_count`` (integer NOT NULL, default=1; the
       post-stream UPDATE pass overwrites the default with the real
       per-snapshot count).
    4. **2 metadata columns** — ``snapshot_date`` (Date NOT NULL) and
       ``row_hash`` (32-byte SHA-256 raw, NOT NULL), forming the composite PK.

    Indexes (REQ-2) ship with the T07 Alembic migration — NOT declared on
    this model.

    **Per-row read-shape contract (vehicle-age-fallback REQ-5).** Any
    current or future read endpoint that surfaces ``vehicle_age_years``
    on a per-row basis (e.g. the QB-1 dynamic query builder, a future
    per-vehicle detail endpoint, or any Pydantic row schema derived from
    this model) MUST also surface ``vehicle_age_years_source`` in the
    same response shape so precision-sensitive consumers can filter by
    fallback tier (e.g. AI-1 may train only on ``gamybos_metai``-derived
    ages). Aggregate endpoints (e.g. fleet-overview ``/stats/by-age``)
    are exempt — they intentionally collapse across tiers. Reviewers of
    future per-row endpoint specs enforce this contract against this
    docstring.
    """

    __tablename__ = "vehicle_snapshots"

    # --- Source columns: 22 strings (high-cardinality, no length cap) ---
    # Free-text identification fields that may carry the literal
    # "Nuasmeninta" string per the publisher's GDPR rule (REQ-7).
    marke: Mapped[str | None] = mapped_column(String, nullable=True)
    komercinis_pav: Mapped[str | None] = mapped_column(String, nullable=True)
    gamintojo_pav: Mapped[str | None] = mapped_column(String, nullable=True)
    gamintojo_pav_baz: Mapped[str | None] = mapped_column(String, nullable=True)
    tipas: Mapped[str | None] = mapped_column(String, nullable=True)
    variantas: Mapped[str | None] = mapped_column(String, nullable=True)
    versija: Mapped[str | None] = mapped_column(String, nullable=True)
    es_tipo_patvirtinimo_nr: Mapped[str | None] = mapped_column(String, nullable=True)
    nac_tipo_patvirtinimo_nr: Mapped[str | None] = mapped_column(String, nullable=True)
    # Typo-tolerated: data-file column is INDIVIDUAL_PATVIRTINIMO_NR
    # (metadata file says INVIDUAL_PATVIRTINIMO_NR — data wins).
    individual_patvirtinimo_nr: Mapped[str | None] = mapped_column(String, nullable=True)
    interpoliacija: Mapped[str | None] = mapped_column(String, nullable=True)
    kategorija_pilnai: Mapped[str | None] = mapped_column(String, nullable=True)
    keb_kodas: Mapped[str | None] = mapped_column(String, nullable=True)
    keb_pavadinimas: Mapped[str | None] = mapped_column(String, nullable=True)
    spec_pavadinimas: Mapped[str | None] = mapped_column(String, nullable=True)
    keb_kodas_es: Mapped[str | None] = mapped_column(String, nullable=True)
    eko_naujoves_kodas: Mapped[str | None] = mapped_column(String, nullable=True)
    tersalu_lygis: Mapped[str | None] = mapped_column(String, nullable=True)
    tersalu_norm_akto_nr: Mapped[str | None] = mapped_column(String, nullable=True)
    spalva: Mapped[str | None] = mapped_column(String, nullable=True)
    kilmes_salis: Mapped[str | None] = mapped_column(String, nullable=True)
    savivaldybe: Mapped[str | None] = mapped_column(String, nullable=True)

    # --- Source columns: 24 BigInteger (the per-row analysis report bucketing) ---
    # BigInteger because the dirty outliers in the source data go up to ~2e7
    # (e.g. an 18M-kg MAKS_MASE row). Even though valid values fit in Integer,
    # storing the malformed rows as NULL only happens in T03/T05 — the schema
    # has to tolerate the raw value if the parser ever lets one through.
    nuosava_mase: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    nuosava_mase_baz: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    maks_mase: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    maks_mase_f2: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    maks_mase_f5: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    bandomoji_mase: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Typo-tolerated: data-file column is DARBINIS_TURIS (metadata says DARB_TURIS).
    darbinis_turis: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    galia: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sukiu_sk: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    co2_kiekis: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    co2_kiekis_wltp: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    elektr_energ_sanaud_nedc: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )
    elektr_energ_sanaud_wltp_h: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )
    elektrine_rida_nedc: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    elektrine_rida_wltp_h: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ratu_baze: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tv_plotis1: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tv_plotis2: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    maks_greitis: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sedimu_vietu_sk: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    stovimu_vietu_sk: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    gamybos_metai: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    modelio_metai: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    rida: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    # --- Source columns: 6 Float ---
    galia_elektr: Mapped[float | None] = mapped_column(Float, nullable=True)
    co2_sumazejimas_nedc: Mapped[float | None] = mapped_column(Float, nullable=True)
    co2_sumazejimas_wltp: Mapped[float | None] = mapped_column(Float, nullable=True)
    elektr_energ_sanaud_wltp_e: Mapped[float | None] = mapped_column(Float, nullable=True)
    elektrine_rida_wltp_e: Mapped[float | None] = mapped_column(Float, nullable=True)
    galios_mases_sant: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- Source columns: 4 Date (galiojimo_laik is the typo-tolerated data-file name) ---
    pirm_reg_data: Mapped[date | None] = mapped_column(Date, nullable=True)
    pirm_reg_data_lt: Mapped[date | None] = mapped_column(Date, nullable=True)
    galiojimo_laik: Mapped[date | None] = mapped_column(Date, nullable=True)
    paskutines_reg_data: Mapped[date | None] = mapped_column(Date, nullable=True)

    # --- Source columns: 13 lookup-FK Integer ---
    # All nullable because the source CSV has many empty values per
    # docs/data-analysis/tp-parko-report.md.
    apskritis_id: Mapped[int | None] = mapped_column(
        ForeignKey("apskritis.id"), nullable=True
    )
    degalai_id: Mapped[int | None] = mapped_column(
        ForeignKey("degalai.id"), nullable=True
    )
    degalu_rezimas_id: Mapped[int | None] = mapped_column(
        ForeignKey("degalu_rezimas.id"), nullable=True
    )
    kategorija_klase_id: Mapped[int | None] = mapped_column(
        ForeignKey("kategorija_klase.id"), nullable=True
    )
    vairas_desineje_id: Mapped[int | None] = mapped_column(
        ForeignKey("vairas_desineje.id"), nullable=True
    )
    dae_statusas_id: Mapped[int | None] = mapped_column(
        ForeignKey("dae_statusas.id"), nullable=True
    )
    vald_tipas_id: Mapped[int | None] = mapped_column(
        ForeignKey("vald_tipas.id"), nullable=True
    )
    pavaru_dezes_tipas_id: Mapped[int | None] = mapped_column(
        ForeignKey("pavaru_dezes_tipas.id"), nullable=True
    )
    uzbaigtumo_pakopa_id: Mapped[int | None] = mapped_column(
        ForeignKey("uzbaigtumo_pakopa.id"), nullable=True
    )
    hibridines_tp_kategorija_id: Mapped[int | None] = mapped_column(
        ForeignKey("hibridines_tp_kategorija.id"), nullable=True
    )
    elektrine_tp_id: Mapped[int | None] = mapped_column(
        ForeignKey("elektrine_tp.id"), nullable=True
    )
    spec_kodas_id: Mapped[int | None] = mapped_column(
        ForeignKey("spec_kodas.id"), nullable=True
    )
    vald_gim_dat_int_id: Mapped[int | None] = mapped_column(
        ForeignKey("vald_gim_dat_int.id"), nullable=True
    )

    # --- Derived columns: 6 (spec § Pre-resolved decisions #1; widened to
    # 4 by vehicle-age-fallback REQ-1 / REQ-2; widened to 6 by
    # fuel-category-derivation REQ-1 / REQ-2) ---
    # All nullable when the corresponding source signals are missing.
    vehicle_age_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # vehicle-age-fallback REQ-1 / REQ-2: companion source column for
    # ``vehicle_age_years``. One of the closed set
    # ``{'gamybos_metai', 'pirm_reg_data', 'pirm_reg_data_lt', NULL}``.
    # NULL means all 3 source fields (GAMYBOS_METAI, PIRM_REG_DATA,
    # PIRM_REG_DATA_LT) were NULL on the row, so ``vehicle_age_years``
    # itself is also NULL. Whitelist enforced in
    # ``compute_derived_columns`` (Python layer) — no Postgres ENUM per
    # spec § REQ-2 acceptance.
    vehicle_age_years_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    # fuel-category-derivation REQ-1 / REQ-2: precedence-ladder bucket from
    # ``compute_fuel_category``. One of the closed 8-string set
    # ``{'no_engine', 'electric', 'hybrid', 'diesel', 'petrol',
    # 'petrol_gas', 'ice_unspecified', 'unknown'}`` or NULL. NULL is
    # semantically equivalent to ``'unknown'`` — both indicate no signal.
    # Whitelist enforced in ``compute_fuel_category`` (Python layer) — no
    # Postgres ENUM per the precedence-ladder pattern inherited from
    # ``vehicle-age-fallback``.
    fuel_category: Mapped[str | None] = mapped_column(Text, nullable=True)
    # fuel-category-derivation REQ-1 / REQ-2: companion source column for
    # ``fuel_category`` — which signal in the precedence ladder fired.
    # One of ``{'kategorija_klase', 'elektrine_tp', 'galia_elektr',
    # 'hibridines_tp_kategorija', 'degalai', 'darbinis_turis', NULL}``.
    # NULL means no signal at all (the row falls into the ``'unknown'``
    # bucket).
    fuel_category_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    years_on_lt_roads: Mapped[int | None] = mapped_column(Integer, nullable=True)
    imported_as_used: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # --- Identity columns: 3 (REQ-13) ---
    # SHA-256 raw bytes (32 bytes) — half the index size of hex per spec
    # § Pre-resolved decisions #5. The (soft_identity_hash, snapshot_date)
    # index is added by T06 / the T07 migration; not declared on this model
    # to keep the column-shape contract orthogonal to indexing.
    soft_identity_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    is_anonymized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # default=1 is correct at insert time (the row is the only known
    # representative of its 9-tuple in this snapshot). The post-stream
    # UPDATE pass per REQ-13 overwrites with the real per-hash count.
    soft_identity_collision_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1
    )

    # --- Metadata columns: 2 (snapshot_date + row_hash; together form the PK) ---
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    row_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)

    # Composite PK declared via __table_args__ so SQLAlchemy renders the PK
    # exactly as ``PRIMARY KEY (snapshot_date, row_hash)`` in column-declaration
    # order — needed for ON CONFLICT (snapshot_date, row_hash) DO NOTHING (REQ-4).
    #
    # T06: the ``(soft_identity_hash, snapshot_date)`` composite index is
    # declared on the ORM so ``Base.metadata.create_all`` builds it for
    # testcontainer integration tests. Without it the REQ-13 second-pass
    # UPDATE is O(N²) on a 2.4M-row snapshot. The T07 Alembic migration
    # creates this same index in production. Keeping it on the model means
    # the testcontainer schema mirrors production for performance-sensitive
    # operations (risk #4 in notes.md).
    # REQ-2: index set required by Level-1 dashboards. Declared on the ORM
    # so ``Base.metadata.create_all`` builds them in the testcontainer AND
    # ``alembic --autogenerate`` picks them up for the T07 migration with
    # zero drift. Index names match the migration (`pg_indexes.indexname`)
    # for unambiguous diagnostics.
    __table_args__ = (
        PrimaryKeyConstraint("snapshot_date", "row_hash", name="pk_vehicle_snapshots"),
        Index(
            "ix_vehicle_snapshots_soft_id_snap",
            "soft_identity_hash",
            "snapshot_date",
        ),
        Index("ix_vehicle_snapshots_snapshot_date", "snapshot_date"),
        Index(
            "ix_vehicle_snapshots_snap_kategorija_klase",
            "snapshot_date",
            "kategorija_klase_id",
        ),
        Index(
            "ix_vehicle_snapshots_snap_apskritis",
            "snapshot_date",
            "apskritis_id",
        ),
        Index(
            "ix_vehicle_snapshots_snap_degalai",
            "snapshot_date",
            "degalai_id",
        ),
        Index(
            "ix_vehicle_snapshots_snap_vald_tipas",
            "snapshot_date",
            "vald_tipas_id",
        ),
        Index("ix_vehicle_snapshots_gamybos_metai", "gamybos_metai"),
        Index("ix_vehicle_snapshots_pirm_reg_data_lt", "pirm_reg_data_lt"),
        # `dashboard-brand-model` perf — added by the cleanup pass after
        # EXPLAIN ANALYZE confirmed `(snapshot_date)` alone forces a
        # Parallel Seq Scan + HashAggregate for the top-brands /
        # top-models queries (351ms / 511ms cold against 2.33M rows).
        # The composite (snapshot_date, marke) and (snapshot_date, marke,
        # komercinis_pav) indexes flip both queries to Index Only Scans
        # with Heap Fetches=0, dropping cold latency to 119ms / 283ms
        # respectively.
        Index(
            "ix_vehicle_snapshots_snap_marke",
            "snapshot_date",
            "marke",
        ),
        Index(
            "ix_vehicle_snapshots_snap_marke_model",
            "snapshot_date",
            "marke",
            "komercinis_pav",
        ),
    )


class ImportLog(Base):
    """Per-ingest audit row (REQ-5).

    Lifecycle: ``stream_ingest`` writes one row with ``status='running'``
    before the first batch INSERT, then on success transitions it to
    ``status='succeeded'`` with the final counters and ``finished_at=now()``.
    On uncaught exception it lands at ``status='failed'`` with a single-line
    ``error_summary``.

    Stays append-only — no row is ever deleted; failed runs leave forensic
    breadcrumbs.
    """

    __tablename__ = "import_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    source_file_path: Mapped[str] = mapped_column(String, nullable=False)
    row_count_in: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    row_count_loaded: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    row_count_skipped: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Postgres-native enum (per CLAUDE.md / module convention) — the enum
    # name is unique-per-DB so we pin it explicitly.
    status: Mapped[ImportLogStatus] = mapped_column(
        Enum(*IMPORT_LOG_STATUSES, name="import_log_status", native_enum=True),
        nullable=False,
    )
    error_summary: Mapped[str | None] = mapped_column(String, nullable=True)
    # ``regitra-auto-ingest`` REQ-1: two nullable anchor columns the
    # auto-ingest service populates via a post-``stream_ingest`` UPDATE so
    # the next day's HEAD compare has an anchor. Historical rows (from
    # ``data-ingestion-tp`` + ``-perf``) stay NULL — no server_default and
    # no Python default so the manual ``ingest`` CLI keeps writing NULL.
    upstream_last_modified: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    upstream_etag: Mapped[str | None] = mapped_column(String, nullable=True)


__all__ = [
    "IMPORT_LOG_STATUSES",
    "Apskritis",
    "DaeStatusas",
    "Degalai",
    "DeguluRezimas",
    "ElektrineTp",
    "HibridinesTpKategorija",
    "ImportLog",
    "ImportLogStatus",
    "KategorijaKlase",
    "PavaruDezesTipas",
    "SpecKodas",
    "UzbaigtumoPakopa",
    "VairasDesineje",
    "ValdGimDatInt",
    "ValdTipas",
    "VehicleSnapshot",
]

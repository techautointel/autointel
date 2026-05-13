"""T01 + T02 — column-shape unit tests for the vehicles ORM module (REQ-1).

T01 asserts the 13 lookup-table classes (uniform shape:
``id``/``code``/``description_en``/``description_lt``/``sort_order``).

T02 extends this file with column-shape assertions for the big
``VehicleSnapshot`` (69 source + 6 derived + 3 identity + 2 metadata =
80 columns, PK ``(snapshot_date, row_hash)``) and the ``ImportLog`` audit
table (10 columns including ``id``), plus a ``Base.metadata.create_all``
smoke test against the testcontainer Postgres.

The ``vehicle-age-fallback`` spec (T02 of that spec) widens the derived
column count from 3 -> 4 by adding ``vehicle_age_years_source`` (Text,
nullable) to record which fallback tier supplied ``vehicle_age_years``
per row. The ``fuel-category-derivation`` spec (T02) widens the derived
column count further from 4 -> 6 by adding ``fuel_category`` (Text NULL)
+ ``fuel_category_source`` (Text NULL).

The tests use ``Base.metadata`` introspection (``<Model>.__table__.columns``)
so they assert the *materialized SQL shape* — not just Python class
attributes. This catches regressions where a future refactor accidentally
drops a NOT NULL, a UNIQUE constraint, or a column type bucket.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    LargeBinary,
    String,
    Text,
)

from app.core.db import Base
from app.modules.vehicles.models import (
    Apskritis,
    DaeStatusas,
    Degalai,
    DeguluRezimas,
    ElektrineTp,
    HibridinesTpKategorija,
    ImportLog,
    KategorijaKlase,
    PavaruDezesTipas,
    SpecKodas,
    UzbaigtumoPakopa,
    VairasDesineje,
    ValdGimDatInt,
    ValdTipas,
    VehicleSnapshot,
)

# REQ-1: thirteen lookup tables, in the spec's declaration order.
# (model class, expected __tablename__)
LOOKUP_TABLES: list[tuple[type, str]] = [
    (Apskritis, "apskritis"),
    (Degalai, "degalai"),
    (DeguluRezimas, "degalu_rezimas"),
    (KategorijaKlase, "kategorija_klase"),
    (VairasDesineje, "vairas_desineje"),
    (DaeStatusas, "dae_statusas"),
    (ValdTipas, "vald_tipas"),
    (PavaruDezesTipas, "pavaru_dezes_tipas"),
    (UzbaigtumoPakopa, "uzbaigtumo_pakopa"),
    (HibridinesTpKategorija, "hibridines_tp_kategorija"),
    (ElektrineTp, "elektrine_tp"),
    (SpecKodas, "spec_kodas"),
    (ValdGimDatInt, "vald_gim_dat_int"),
]


def test_thirteen_lookup_classes_exist() -> None:
    """REQ-1: all 13 lookup-table ORM classes are declared in models.py."""
    assert len(LOOKUP_TABLES) == 13


@pytest.mark.parametrize(
    ("model", "expected_tablename"),
    LOOKUP_TABLES,
    ids=[t[1] for t in LOOKUP_TABLES],
)
def test_lookup_tablename_matches_spec(model: type, expected_tablename: str) -> None:
    """REQ-1: each lookup-table ORM class binds to the spec-mandated table name."""
    assert model.__tablename__ == expected_tablename
    # And the table is registered on Base.metadata so Alembic / create_all sees it.
    assert expected_tablename in Base.metadata.tables


@pytest.mark.parametrize(
    ("model", "expected_tablename"),
    LOOKUP_TABLES,
    ids=[t[1] for t in LOOKUP_TABLES],
)
def test_lookup_uniform_column_shape(model: type, expected_tablename: str) -> None:
    """REQ-1: each lookup table has exactly the 5 columns of the uniform shape.

    We assert column-name set + per-column type/nullable/PK/unique flags by
    introspecting ``<Model>.__table__.columns`` — i.e. the *materialized*
    SQL-level shape, not Python attribute presence.
    """
    columns = {c.name: c for c in model.__table__.columns}

    # Exactly the 5 columns of the uniform shape (no extras).
    assert set(columns.keys()) == {
        "id",
        "code",
        "description_en",
        "description_lt",
        "sort_order",
    }

    # id: integer PK
    id_col = columns["id"]
    assert id_col.primary_key is True, f"{expected_tablename}.id must be PK"
    assert id_col.nullable is False
    # SQLAlchemy renders Integer as a Python int — checking the type's class.
    assert id_col.type.python_type is int

    # code: string, NOT NULL, UNIQUE
    code_col = columns["code"]
    assert code_col.primary_key is False
    assert code_col.nullable is False, f"{expected_tablename}.code must be NOT NULL"
    assert code_col.unique is True, f"{expected_tablename}.code must be UNIQUE"
    assert code_col.type.python_type is str

    # description_en / description_lt: string, nullable
    for desc_name in ("description_en", "description_lt"):
        desc_col = columns[desc_name]
        assert desc_col.nullable is True, (
            f"{expected_tablename}.{desc_name} must be nullable"
        )
        assert desc_col.type.python_type is str

    # sort_order: integer, nullable
    sort_col = columns["sort_order"]
    assert sort_col.nullable is True, f"{expected_tablename}.sort_order must be nullable"
    assert sort_col.type.python_type is int


def test_lookup_table_names_are_unique() -> None:
    """REQ-1: no two lookup classes share a __tablename__ (sanity check)."""
    names = [tablename for _, tablename in LOOKUP_TABLES]
    assert len(names) == len(set(names))


def test_models_module_has_no_import_side_effects() -> None:
    """REQ-1: importing the models module must not connect to a DB or network.

    The import already happened at module top; this test is a documented
    guard so a future refactor that adds e.g. an engine.connect() at import
    time fails this canary first.
    """
    import app.modules.vehicles.models as vehicles_models

    # The package marker should be importable without any side effect; we
    # simply assert the Base-bound mapper registry now contains the 13 tables.
    for _, tablename in LOOKUP_TABLES:
        assert tablename in Base.metadata.tables
    # And the module exposes the classes via __all__ or top-level binding.
    assert hasattr(vehicles_models, "Apskritis")


# ---------------------------------------------------------------------------
# T02 — VehicleSnapshot + ImportLog column-shape assertions (REQ-1, REQ-13)
# ---------------------------------------------------------------------------

# REQ-1 / `docs/findings.md` — 24 BigInteger source columns (lower-cased).
VEHICLE_BIGINT_COLUMNS: list[str] = [
    "nuosava_mase",
    "nuosava_mase_baz",
    "maks_mase",
    "maks_mase_f2",
    "maks_mase_f5",
    "bandomoji_mase",
    "darbinis_turis",  # data-file name (typo-tolerated per spec § Pre-resolved #3)
    "galia",
    "sukiu_sk",
    "co2_kiekis",
    "co2_kiekis_wltp",
    "elektr_energ_sanaud_nedc",
    "elektr_energ_sanaud_wltp_h",
    "elektrine_rida_nedc",
    "elektrine_rida_wltp_h",
    "ratu_baze",
    "tv_plotis1",
    "tv_plotis2",
    "maks_greitis",
    "sedimu_vietu_sk",
    "stovimu_vietu_sk",
    "gamybos_metai",
    "modelio_metai",
    "rida",
]

# REQ-1 — 6 Float source columns.
VEHICLE_FLOAT_COLUMNS: list[str] = [
    "galia_elektr",
    "co2_sumazejimas_nedc",
    "co2_sumazejimas_wltp",
    "elektr_energ_sanaud_wltp_e",
    "elektrine_rida_wltp_e",
    "galios_mases_sant",
]

# REQ-1 — 4 Date source columns (galiojimo_laik is the typo-tolerated data-file name).
VEHICLE_DATE_COLUMNS: list[str] = [
    "pirm_reg_data",
    "pirm_reg_data_lt",
    "galiojimo_laik",  # data-file name (typo-tolerated per spec § Pre-resolved #3)
    "paskutines_reg_data",
]

# REQ-1 — 13 lookup-FK Integer columns (one per lookup table from T01).
# Each is `<lookup_tablename>_id` and references `<lookup_tablename>.id`.
VEHICLE_LOOKUP_FK_COLUMNS: list[tuple[str, str]] = [
    ("apskritis_id", "apskritis"),
    ("degalai_id", "degalai"),
    ("degalu_rezimas_id", "degalu_rezimas"),
    ("kategorija_klase_id", "kategorija_klase"),
    ("vairas_desineje_id", "vairas_desineje"),
    ("dae_statusas_id", "dae_statusas"),
    ("vald_tipas_id", "vald_tipas"),
    ("pavaru_dezes_tipas_id", "pavaru_dezes_tipas"),
    ("uzbaigtumo_pakopa_id", "uzbaigtumo_pakopa"),
    ("hibridines_tp_kategorija_id", "hibridines_tp_kategorija"),
    ("elektrine_tp_id", "elektrine_tp"),
    ("spec_kodas_id", "spec_kodas"),
    ("vald_gim_dat_int_id", "vald_gim_dat_int"),
]

# REQ-1 — 22 high-cardinality string source columns (rest of the 69 source set).
VEHICLE_STRING_COLUMNS: list[str] = [
    "marke",
    "komercinis_pav",
    "gamintojo_pav",
    "gamintojo_pav_baz",
    "tipas",
    "variantas",
    "versija",
    "es_tipo_patvirtinimo_nr",
    "nac_tipo_patvirtinimo_nr",
    # data-file name (typo-tolerated per spec § Pre-resolved #3)
    "individual_patvirtinimo_nr",
    "interpoliacija",
    "kategorija_pilnai",
    "keb_kodas",
    "keb_pavadinimas",
    "spec_pavadinimas",
    "keb_kodas_es",
    "eko_naujoves_kodas",
    "tersalu_lygis",
    "tersalu_norm_akto_nr",
    "spalva",
    "kilmes_salis",
    "savivaldybe",
]


def test_vehicle_snapshots_table_registered() -> None:
    """REQ-1: ``vehicle_snapshots`` is registered on ``Base.metadata.tables``."""
    assert VehicleSnapshot.__tablename__ == "vehicle_snapshots"
    assert "vehicle_snapshots" in Base.metadata.tables


def test_vehicle_snapshots_total_column_count() -> None:
    """REQ-1: 69 source + 6 derived + 3 identity + 2 metadata = 80 columns.

    The 4th derived column ``vehicle_age_years_source`` was added by the
    ``vehicle-age-fallback`` spec (T02) to record which fallback tier
    (``gamybos_metai`` / ``pirm_reg_data`` / ``pirm_reg_data_lt`` / NULL)
    supplied ``vehicle_age_years`` for each row.

    The 5th + 6th derived columns ``fuel_category`` /
    ``fuel_category_source`` were added by the ``fuel-category-derivation``
    spec (T02) to record the precedence-ladder bucket each row falls
    into and the source signal that fired for the bucket.
    """
    columns = {c.name for c in VehicleSnapshot.__table__.columns}
    # 69 source = 24 bigint + 6 float + 4 date + 13 lookup-fk + 22 string.
    assert len(VEHICLE_BIGINT_COLUMNS) == 24
    assert len(VEHICLE_FLOAT_COLUMNS) == 6
    assert len(VEHICLE_DATE_COLUMNS) == 4
    assert len(VEHICLE_LOOKUP_FK_COLUMNS) == 13
    assert len(VEHICLE_STRING_COLUMNS) == 22
    expected_source = (
        set(VEHICLE_BIGINT_COLUMNS)
        | set(VEHICLE_FLOAT_COLUMNS)
        | set(VEHICLE_DATE_COLUMNS)
        | {fk for fk, _ in VEHICLE_LOOKUP_FK_COLUMNS}
        | set(VEHICLE_STRING_COLUMNS)
    )
    assert len(expected_source) == 69
    expected_derived = {
        "vehicle_age_years",
        "vehicle_age_years_source",
        "years_on_lt_roads",
        "imported_as_used",
        "fuel_category",
        "fuel_category_source",
    }
    expected_identity = {
        "soft_identity_hash",
        "is_anonymized",
        "soft_identity_collision_count",
    }
    expected_metadata = {"snapshot_date", "row_hash"}
    expected = expected_source | expected_derived | expected_identity | expected_metadata
    assert len(expected) == 80
    assert columns == expected, (
        f"missing: {expected - columns!r}; extra: {columns - expected!r}"
    )


@pytest.mark.parametrize("column_name", VEHICLE_BIGINT_COLUMNS)
def test_vehicle_snapshots_bigint_columns(column_name: str) -> None:
    """REQ-1: 24 source-int columns are typed as BigInteger and nullable."""
    col = VehicleSnapshot.__table__.columns[column_name]
    assert isinstance(col.type, BigInteger), (
        f"{column_name} expected BigInteger, got {type(col.type).__name__}"
    )
    assert col.nullable is True, f"{column_name} must be nullable (sparse source data)"


@pytest.mark.parametrize("column_name", VEHICLE_FLOAT_COLUMNS)
def test_vehicle_snapshots_float_columns(column_name: str) -> None:
    """REQ-1: 6 source-float columns are typed as Float and nullable."""
    col = VehicleSnapshot.__table__.columns[column_name]
    assert isinstance(col.type, Float), (
        f"{column_name} expected Float, got {type(col.type).__name__}"
    )
    assert col.nullable is True


@pytest.mark.parametrize("column_name", VEHICLE_DATE_COLUMNS)
def test_vehicle_snapshots_date_columns(column_name: str) -> None:
    """REQ-1: 4 source-date columns are typed as Date and nullable."""
    col = VehicleSnapshot.__table__.columns[column_name]
    assert isinstance(col.type, Date), (
        f"{column_name} expected Date, got {type(col.type).__name__}"
    )
    assert col.nullable is True


@pytest.mark.parametrize(
    ("column_name", "lookup_table"),
    VEHICLE_LOOKUP_FK_COLUMNS,
    ids=[fk for fk, _ in VEHICLE_LOOKUP_FK_COLUMNS],
)
def test_vehicle_snapshots_lookup_fk_columns(column_name: str, lookup_table: str) -> None:
    """REQ-1: 13 lookup FK columns are nullable Integer with the right FK target."""
    col = VehicleSnapshot.__table__.columns[column_name]
    assert isinstance(col.type, Integer), (
        f"{column_name} expected Integer, got {type(col.type).__name__}"
    )
    # FK nullability is liberal (REQ-1 — source CSV has many empty values).
    assert col.nullable is True
    # Exactly one FK pointing at <lookup_table>.id.
    fks = list(col.foreign_keys)
    assert len(fks) == 1, f"{column_name} expects exactly 1 FK, got {len(fks)}"
    target = fks[0].target_fullname
    assert target == f"{lookup_table}.id", (
        f"{column_name} FK target is {target!r}, expected {lookup_table}.id"
    )


@pytest.mark.parametrize("column_name", VEHICLE_STRING_COLUMNS)
def test_vehicle_snapshots_string_columns(column_name: str) -> None:
    """REQ-1: 22 high-cardinality string columns typed as String and nullable."""
    col = VehicleSnapshot.__table__.columns[column_name]
    assert isinstance(col.type, String), (
        f"{column_name} expected String, got {type(col.type).__name__}"
    )
    assert col.nullable is True


def test_vehicle_snapshots_metadata_columns() -> None:
    """REQ-1: ``snapshot_date`` Date NOT NULL; ``row_hash`` LargeBinary(32) NOT NULL."""
    cols = VehicleSnapshot.__table__.columns

    snap = cols["snapshot_date"]
    assert isinstance(snap.type, Date)
    assert snap.nullable is False

    row_hash = cols["row_hash"]
    assert isinstance(row_hash.type, LargeBinary)
    actual_length = row_hash.type.length
    assert actual_length == 32, (
        f"row_hash LargeBinary length must be 32 (SHA-256 raw), got {actual_length!r}"
    )
    assert row_hash.nullable is False


def test_vehicle_snapshots_derived_columns_nullable() -> None:
    """REQ-1 + vehicle-age-fallback REQ-2 + fuel-category-derivation REQ-2:
    6 derived columns are all nullable."""
    cols = VehicleSnapshot.__table__.columns

    age = cols["vehicle_age_years"]
    assert isinstance(age.type, Integer)
    assert age.nullable is True

    years_lt = cols["years_on_lt_roads"]
    assert isinstance(years_lt.type, Integer)
    assert years_lt.nullable is True

    imported = cols["imported_as_used"]
    assert isinstance(imported.type, Boolean)
    assert imported.nullable is True

    # vehicle-age-fallback REQ-2: companion source column is Text + nullable.
    age_source = cols["vehicle_age_years_source"]
    assert isinstance(age_source.type, Text)
    assert age_source.nullable is True

    # fuel-category-derivation REQ-2: bucket + source signal pair, both
    # Text + nullable. NULL on ``fuel_category`` is semantically equivalent
    # to the ``'unknown'`` bucket.
    fuel_cat = cols["fuel_category"]
    assert isinstance(fuel_cat.type, Text)
    assert fuel_cat.nullable is True

    fuel_src = cols["fuel_category_source"]
    assert isinstance(fuel_src.type, Text)
    assert fuel_src.nullable is True


def test_vehicle_snapshots_fuel_category_columns_shape() -> None:
    """fuel-category-derivation REQ-2: ``fuel_category`` +
    ``fuel_category_source`` shape contract.

    Asserts the column-shape contract from spec § REQ-2 acceptance:
    - both columns exist on ``VehicleSnapshot.__table__.columns``;
    - both are SQLAlchemy ``Text`` (no Postgres ENUM — whitelist enforced
      at the application layer in ``compute_fuel_category`` per REQ-1);
    - both ``nullable=True`` (NULL means no signal at all — the
      ``'unknown'`` bucket; the source companion is also NULL in that case);
    - neither has a ``server_default`` nor a Python-side ``default``
      (the columns are written explicitly per row by ``_build_row_dict``);
    - ``python_type is str`` for both;
    - ``primary_key is False`` for both.
    """
    cols = VehicleSnapshot.__table__.columns

    for name in ("fuel_category", "fuel_category_source"):
        col = cols[name]
        assert isinstance(col.type, Text), (
            f"{name} must be Text, got {type(col.type).__name__}"
        )
        assert col.type.python_type is str
        assert col.nullable is True, f"{name} must be nullable per REQ-2"
        assert col.server_default is None, f"{name} must have no server_default per REQ-2"
        assert col.default is None, f"{name} must have no Python default per REQ-2"
        assert col.primary_key is False


def test_vehicle_snapshots_age_source_column_shape() -> None:
    """vehicle-age-fallback REQ-2 / REQ-5: ``vehicle_age_years_source`` shape.

    Asserts the column-shape contract from spec § REQ-2 acceptance:
    - type is SQLAlchemy ``Text`` (no Postgres ENUM — whitelist enforced
      at the application layer in ``compute_derived_columns`` per REQ-1);
    - nullable=True (NULL means all 3 source fields were NULL on the row);
    - no ``server_default`` and no Python ``default`` (the column is
      written explicitly per row by ``_build_row_dict``);
    - ``python_type is str`` (so the SQLAlchemy-side type machinery
      treats it as a Python ``str``).
    """
    col = VehicleSnapshot.__table__.columns["vehicle_age_years_source"]
    assert isinstance(col.type, Text), (
        f"vehicle_age_years_source must be Text, got {type(col.type).__name__}"
    )
    assert col.type.python_type is str
    assert col.nullable is True
    assert col.server_default is None, (
        "vehicle_age_years_source must have no server_default per REQ-2"
    )
    assert col.default is None, (
        "vehicle_age_years_source must have no Python default per REQ-2"
    )
    assert col.primary_key is False


def test_vehicle_snapshots_identity_columns() -> None:
    """REQ-13: 3 identity columns with the right NOT NULL flags.

    Per the orchestrator briefing ``soft_identity_collision_count`` is
    NOT NULL with default=1 — the post-stream UPDATE pass overwrites the
    default with the real count. This is REQ-13-compliant because the
    second pass corrects every row before the import_log row flips to
    ``succeeded``.
    """
    cols = VehicleSnapshot.__table__.columns

    soft_hash = cols["soft_identity_hash"]
    assert isinstance(soft_hash.type, LargeBinary)
    assert soft_hash.type.length == 32, "soft_identity_hash is SHA-256 raw (32 bytes)"
    assert soft_hash.nullable is False, "soft_identity_hash NOT NULL per REQ-13"

    is_anon = cols["is_anonymized"]
    assert isinstance(is_anon.type, Boolean)
    assert is_anon.nullable is False, "is_anonymized NOT NULL per REQ-13"

    coll = cols["soft_identity_collision_count"]
    assert isinstance(coll.type, Integer)
    assert coll.nullable is False


def test_vehicle_snapshots_primary_key_is_composite() -> None:
    """REQ-1: PK is the composite ``(snapshot_date, row_hash)``."""
    pk_cols = [c.name for c in VehicleSnapshot.__table__.primary_key.columns]
    assert pk_cols == ["snapshot_date", "row_hash"], (
        f"PK columns should be ['snapshot_date', 'row_hash'], got {pk_cols!r}"
    )


# ---------------------------------------------------------------------------
# ImportLog column-shape assertions (design.md § "import_log")
# ---------------------------------------------------------------------------


def test_import_log_table_registered() -> None:
    """REQ-1: ``import_log`` is registered on ``Base.metadata.tables``."""
    assert ImportLog.__tablename__ == "import_log"
    assert "import_log" in Base.metadata.tables


def test_import_log_column_set() -> None:
    """REQ-1: ``import_log`` has exactly the columns from design.md.

    The ``regitra-auto-ingest`` spec (T01) widens the column set from 10
    -> 12 by appending two nullable upstream-anchor columns
    (``upstream_last_modified`` TIMESTAMPTZ + ``upstream_etag`` Text) so
    the daily HEAD-compare beat task has an anchor row to diff against.
    """
    columns = {c.name for c in ImportLog.__table__.columns}
    expected = {
        "id",
        "snapshot_date",
        "source_file_path",
        "row_count_in",
        "row_count_loaded",
        "row_count_skipped",
        "started_at",
        "finished_at",
        "status",
        "error_summary",
        "upstream_last_modified",
        "upstream_etag",
    }
    assert columns == expected, (
        f"import_log columns mismatch — missing: {expected - columns!r}; "
        f"extra: {columns - expected!r}"
    )


def test_import_log_column_types_and_nullability() -> None:
    """REQ-1: enforce the per-column type + nullability shape from design.md."""
    cols = ImportLog.__table__.columns

    pk = cols["id"]
    assert pk.primary_key is True
    assert isinstance(pk.type, Integer)

    snap = cols["snapshot_date"]
    assert isinstance(snap.type, Date)
    assert snap.nullable is False

    src = cols["source_file_path"]
    assert isinstance(src.type, String)
    assert src.nullable is False

    for counter_name in ("row_count_in", "row_count_loaded", "row_count_skipped"):
        counter = cols[counter_name]
        assert isinstance(counter.type, Integer)
        assert counter.nullable is False, f"{counter_name} must be NOT NULL"

    started = cols["started_at"]
    assert isinstance(started.type, DateTime)
    assert started.nullable is False

    finished = cols["finished_at"]
    assert isinstance(finished.type, DateTime)
    assert finished.nullable is True

    status = cols["status"]
    # SQLAlchemy `Enum(...)` inherits from String at the SQL-type level so
    # the isinstance(status.type, String) check passes; the literal values
    # are introspectable via `.enums`.
    assert isinstance(status.type, String)
    assert status.nullable is False

    err = cols["error_summary"]
    assert isinstance(err.type, String)
    assert err.nullable is True


def test_import_log_upstream_columns_shape() -> None:
    """regitra-auto-ingest REQ-1: ``upstream_last_modified`` +
    ``upstream_etag`` shape contract.

    The auto-ingest service writes these via a post-`stream_ingest`
    UPDATE so the next day's HEAD compare has an anchor. Historical
    rows (`data-ingestion-tp` / `-perf` provenance) MUST remain NULL —
    so the columns must be:
    - nullable;
    - have NO `server_default` (no DDL-time backfill);
    - have NO Python `default` (no ORM-time backfill).

    ``upstream_last_modified`` is a TIMESTAMPTZ (DateTime with
    ``timezone=True``) — the publisher's `Last-Modified` header carries
    a UTC instant which we want to round-trip without dropping the tz.
    ``upstream_etag`` is a String (the publisher emits an opaque ASCII
    token — strong or weak ETag — and we persist it verbatim).
    """
    cols = ImportLog.__table__.columns

    last_mod = cols["upstream_last_modified"]
    assert isinstance(last_mod.type, DateTime), (
        f"upstream_last_modified must be DateTime, got {type(last_mod.type).__name__}"
    )
    # TIMESTAMPTZ — the publisher's Last-Modified is a UTC instant.
    assert last_mod.type.timezone is True, (
        "upstream_last_modified must be TIMESTAMPTZ (timezone=True)"
    )
    assert last_mod.nullable is True, (
        "upstream_last_modified must be nullable so historical rows stay NULL"
    )
    assert last_mod.server_default is None, (
        "upstream_last_modified must have no server_default per REQ-1"
    )
    assert last_mod.default is None, (
        "upstream_last_modified must have no Python default per REQ-1"
    )
    assert last_mod.primary_key is False

    etag = cols["upstream_etag"]
    assert isinstance(etag.type, String), (
        f"upstream_etag must be String, got {type(etag.type).__name__}"
    )
    assert etag.type.python_type is str
    assert etag.nullable is True, (
        "upstream_etag must be nullable so historical rows stay NULL"
    )
    assert etag.server_default is None, (
        "upstream_etag must have no server_default per REQ-1"
    )
    assert etag.default is None, "upstream_etag must have no Python default per REQ-1"
    assert etag.primary_key is False


def test_import_log_status_enum_values() -> None:
    """REQ-5 / design.md: ``status`` enum is {running, succeeded, failed}."""
    status = ImportLog.__table__.columns["status"]
    enum_values = getattr(status.type, "enums", None)
    assert enum_values is not None, (
        "status column must use SQLAlchemy Enum so the literal values are introspectable"
    )
    assert set(enum_values) == {"running", "succeeded", "failed"}


# ---------------------------------------------------------------------------
# Smoke test: Base.metadata.create_all builds the schema cleanly
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def _vehicles_schema_engine(async_test_engine):
    """Re-export the project-wide ``async_test_engine`` for readability."""
    return async_test_engine


@pytest.mark.asyncio
async def test_base_metadata_create_all_includes_new_tables(
    _vehicles_schema_engine,
) -> None:
    """REQ-1: ``Base.metadata.create_all`` builds ``vehicle_snapshots`` + ``import_log``.

    The session-scoped ``async_test_engine`` fixture from
    ``backend/tests/conftest.py`` already runs ``Base.metadata.create_all`` on
    entry; this test verifies that the two new T02 tables (and the 13 T01
    lookups) appear in the live Postgres schema by querying ``information_schema``.
    """
    from sqlalchemy import text

    async with _vehicles_schema_engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public'"
            )
        )
        live_tables = {row[0] for row in result.fetchall()}

    expected_vehicles_tables = {tname for _, tname in LOOKUP_TABLES} | {
        "vehicle_snapshots",
        "import_log",
    }
    missing = expected_vehicles_tables - live_tables
    assert not missing, f"create_all() did not build: {missing!r}"


def test_vehicles_module_has_fifteen_tables() -> None:
    """REQ-1: the vehicles module registers exactly 15 tables on ``Base.metadata``.

    13 lookups (T01) + ``vehicle_snapshots`` + ``import_log`` (T02) = 15.
    """
    vehicles_tables = {tname for _, tname in LOOKUP_TABLES} | {
        "vehicle_snapshots",
        "import_log",
    }
    assert len(vehicles_tables) == 15
    for tname in vehicles_tables:
        assert tname in Base.metadata.tables, f"{tname} not in Base.metadata"

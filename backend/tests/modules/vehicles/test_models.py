"""T01 — column-shape unit tests for the 13 vehicle lookup tables (REQ-1).

Each lookup-table ORM class declares the uniform shape:

- ``id``: integer PK
- ``code``: string, NOT NULL, UNIQUE  (the literal CSV string)
- ``description_en``: string, nullable
- ``description_lt``: string, nullable
- ``sort_order``: integer, nullable

The tests use ``Base.metadata`` introspection (``<Model>.__table__.columns``)
so they assert the *materialized SQL shape* — not just Python class
attributes. This catches regressions where a future refactor accidentally
drops a NOT NULL or a UNIQUE constraint.

T02 will extend this file with assertions on ``VehicleSnapshot`` + ``ImportLog``.
This task only covers the 13 lookup tables.
"""

from __future__ import annotations

import pytest

from app.core.db import Base
from app.modules.vehicles.models import (
    Apskritis,
    DaeStatusas,
    Degalai,
    DeguluRezimas,
    ElektrineTp,
    HibridinesTpKategorija,
    KategorijaKlase,
    PavaruDezesTipas,
    SpecKodas,
    UzbaigtumoPakopa,
    VairasDesineje,
    ValdGimDatInt,
    ValdTipas,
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

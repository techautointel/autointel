"""Unit tests for ``app.modules.vehicles.filters.BrandModelFilters`` +
``_apply_brand_model_filters`` helper (dashboard-brand-model T01).

Realizes spec REQ-1 happy-path for the filter-input shape and the
REQ-9 422 matrix at the Pydantic-validator level (year inversion,
list >200, bad status). Lookup-endpoint-local ``prefix`` / ``limit``
validators land in T02 with the route, NOT here — see tasks.md § T01
description.

Coverage matrix (per ``docs/specs/dashboard-brand-model/tasks.md`` § T01):

1. Happy-path: a 7-dimension typical filter object validates +
   round-trips byte-equivalent through ``model_dump``.
2. ``year_from > year_to`` → ``ValidationError`` (FastAPI translates to
   HTTP 422).
3. Each list filter (``brand`` / ``model`` / ``region`` / ``fuel`` /
   ``owner_type``) with >200 entries → ``ValidationError``.
4. ``status`` outside ``{"T", "N"}`` → ``ValidationError`` (the
   ``Literal["T", "N"] | None`` annotation enforces).
5. Empty / partial filters validate fine.
6. ``_apply_brand_model_filters`` decorates a ``select(VehicleSnapshot)``
   with WHERE predicates for every populated dimension; an empty filter
   leaves the statement WHERE-less.

Tests stay pure — no DB connection, no network. The helper is a
stmt-transformation only.
"""

from __future__ import annotations

from datetime import date

import pytest
import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.modules.vehicles.filters import (
    BrandModelFilters,
    _apply_brand_model_filters,
)
from app.modules.vehicles.models import VehicleSnapshot


def _compile_sql(stmt: sa.Select) -> str:
    """Render a SQLAlchemy ``select(...)`` to literal-bind Postgres SQL.

    Used by the ``_apply_brand_model_filters`` tests so assertions can
    pin the WHERE-clause shape verbatim (column ref + operator + value).
    """

    return str(
        stmt.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )


# ---------------------------------------------------------------------------
# Happy-path: typical 7-dimension filter validates + round-trips
# ---------------------------------------------------------------------------


def test_brand_model_filters_seven_dimension_happy_path() -> None:
    """A realistic 7-dim filter (one entry per axis) round-trips through
    ``model_dump`` byte-equivalent — the filter is the canonical 422
    boundary, so this test pins the wire shape (key names match spec
    REQ-3..REQ-7's standard filter query string verbatim)."""

    payload = {
        "snapshot_date": date(2026, 1, 1),
        "brand": ["BMW"],
        "model": ["X5"],
        "year_from": 2015,
        "year_to": 2024,
        "region": ["KAU"],
        "fuel": ["Dyzelinas"],
        "owner_type": ["Fizinis"],
        "status": "T",
    }

    spec = BrandModelFilters.model_validate(payload)

    assert spec.snapshot_date == date(2026, 1, 1)
    assert spec.brand == ["BMW"]
    assert spec.model == ["X5"]
    assert spec.year_from == 2015
    assert spec.year_to == 2024
    assert spec.region == ["KAU"]
    assert spec.fuel == ["Dyzelinas"]
    assert spec.owner_type == ["Fizinis"]
    assert spec.status == "T"
    # Round-trip: the input keys survive verbatim (no rename, no alias).
    dumped = spec.model_dump(mode="json")
    assert dumped["brand"] == ["BMW"]
    assert dumped["status"] == "T"
    assert dumped["snapshot_date"] == "2026-01-01"


def test_brand_model_filters_empty_validates() -> None:
    """``BrandModelFilters()`` with no inputs is valid — every field is
    optional or list-defaulted-empty. The Fleet Overview backward-compat
    path (REQ-7 no-filter call) depends on this."""

    spec = BrandModelFilters()

    assert spec.snapshot_date is None
    assert spec.brand == []
    assert spec.model == []
    assert spec.year_from is None
    assert spec.year_to is None
    assert spec.region == []
    assert spec.fuel == []
    assert spec.owner_type == []
    assert spec.status is None


def test_brand_model_filters_partial_validates() -> None:
    """A subset of dimensions populated is also valid (no all-or-nothing
    constraint). Echoes the standard query-string contract."""

    spec = BrandModelFilters(brand=["AUDI", "BMW"], year_from=2020)

    assert spec.brand == ["AUDI", "BMW"]
    assert spec.year_from == 2020
    assert spec.year_to is None
    assert spec.fuel == []


# ---------------------------------------------------------------------------
# REQ-9 422 boundary: year inversion
# ---------------------------------------------------------------------------


def test_brand_model_filters_rejects_year_from_greater_than_year_to() -> None:
    """``year_from > year_to`` is a logical impossibility — the validator
    raises so FastAPI emits 422 before SQL can run (REQ-9 acceptance #1)."""

    with pytest.raises(ValidationError) as excinfo:
        BrandModelFilters(year_from=2026, year_to=2015)

    # The error message must mention the year fields so a UI client can
    # surface a useful diagnostic.
    msg = str(excinfo.value).lower()
    assert "year_from" in msg
    assert "year_to" in msg


def test_brand_model_filters_accepts_equal_year_bounds() -> None:
    """``year_from == year_to`` is the single-year case — must validate.
    Inclusive bounds per REQ-3..REQ-7 contract."""

    spec = BrandModelFilters(year_from=2024, year_to=2024)

    assert spec.year_from == 2024
    assert spec.year_to == 2024


def test_brand_model_filters_year_from_only_validates() -> None:
    """One-sided range with only ``year_from`` set is valid (no upper
    bound) — no cross-field check needed."""

    spec = BrandModelFilters(year_from=2015)

    assert spec.year_from == 2015
    assert spec.year_to is None


def test_brand_model_filters_year_to_only_validates() -> None:
    """One-sided range with only ``year_to`` set is valid."""

    spec = BrandModelFilters(year_to=2026)

    assert spec.year_from is None
    assert spec.year_to == 2026


# ---------------------------------------------------------------------------
# REQ-9 422 boundary: list >200 entries (per-axis)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "field_name",
    ["brand", "model", "region", "fuel", "owner_type"],
)
def test_brand_model_filters_rejects_list_over_200(field_name: str) -> None:
    """Each multi-value list filter caps at 200 entries (REQ-9 acceptance #2);
    >200 entries → ValidationError → 422 at the route layer.

    Asserted parametrically across all 5 list-valued axes so adding a
    new list field forces a deliberate test update."""

    payload = {field_name: [f"v{i}" for i in range(201)]}

    with pytest.raises(ValidationError):
        BrandModelFilters.model_validate(payload)


@pytest.mark.parametrize(
    "field_name",
    ["brand", "model", "region", "fuel", "owner_type"],
)
def test_brand_model_filters_accepts_list_at_200_boundary(field_name: str) -> None:
    """Boundary check: exactly 200 entries is still valid (the cap is
    inclusive). Asserts the off-by-one is on the right side."""

    payload = {field_name: [f"v{i}" for i in range(200)]}

    spec = BrandModelFilters.model_validate(payload)

    assert len(getattr(spec, field_name)) == 200


# ---------------------------------------------------------------------------
# REQ-9 422 boundary: status outside {"T", "N"}
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_value", ["X", "Y", "t", "n", "TN", "", "0"])
def test_brand_model_filters_rejects_unknown_status(bad_value: str) -> None:
    """``status`` is ``Literal["T", "N"] | None`` — anything else is a
    ValidationError → 422 (REQ-9 acceptance #3). Lower-case ``"t"`` /
    ``"n"`` are also rejected (Literal is case-sensitive)."""

    with pytest.raises(ValidationError):
        BrandModelFilters.model_validate({"status": bad_value})


@pytest.mark.parametrize("good_value", ["T", "N"])
def test_brand_model_filters_accepts_canonical_status(good_value: str) -> None:
    """Both canonical values pass; spec ships ``"T"`` (allowed on roads)
    and ``"N"`` (prohibited)."""

    spec = BrandModelFilters(status=good_value)  # type: ignore[arg-type]

    assert spec.status == good_value


# ---------------------------------------------------------------------------
# _apply_brand_model_filters — empty filter is a no-op
# ---------------------------------------------------------------------------


def test_apply_filters_empty_leaves_statement_untouched() -> None:
    """An empty ``BrandModelFilters`` (default ``include_unknown=False``)
    adds the polish-brand-model REQ-6 Nuasmeninta-exclusion predicate —
    that's the dashboard-default policy. To get a no-WHERE statement
    callers must opt-in via ``include_unknown=True`` (showing all rows
    including the publisher's anonymized identity rows)."""

    base_stmt = sa.select(VehicleSnapshot)
    # include_unknown=True: no axes populated AND user opts into the
    # raw row set — no WHERE clause is added.
    spec = BrandModelFilters(include_unknown=True)

    decorated = _apply_brand_model_filters(base_stmt, spec)

    base_sql = _compile_sql(base_stmt)
    decorated_sql = _compile_sql(decorated)
    assert decorated_sql == base_sql, (
        "empty filter (include_unknown=True) MUST leave the select untouched; "
        f"base={base_sql!r}, decorated={decorated_sql!r}"
    )


def test_apply_filters_default_excludes_nuasmeninta() -> None:
    """polish-brand-model REQ-6: ``include_unknown=False`` (the default)
    appends ``MARKE != 'Nuasmeninta'`` to the WHERE clause."""

    spec = BrandModelFilters()  # include_unknown defaults to False
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)
    sql = _compile_sql(stmt)
    assert "vehicle_snapshots.marke != 'Nuasmeninta'" in sql


# ---------------------------------------------------------------------------
# _apply_brand_model_filters — direct columns (marke, komercinis_pav,
# gamybos_metai range)
# ---------------------------------------------------------------------------


def test_apply_filters_brand_emits_marke_in_predicate() -> None:
    """``brand`` filter projects to a ``marke IN (...)`` predicate on
    ``vehicle_snapshots`` directly (no FK join — ``marke`` is a Text
    column on the fact table)."""

    spec = BrandModelFilters(brand=["BMW", "AUDI"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "vehicle_snapshots.marke IN ('BMW', 'AUDI')" in sql


def test_apply_filters_model_emits_komercinis_pav_in_predicate() -> None:
    """``model`` projects to ``komercinis_pav IN (...)`` — text column,
    same pattern as ``brand``."""

    spec = BrandModelFilters(model=["X5", "A4"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "vehicle_snapshots.komercinis_pav IN ('X5', 'A4')" in sql


def test_apply_filters_year_range_emits_inclusive_bounds() -> None:
    """``year_from`` / ``year_to`` project to ``gamybos_metai >= ... AND
    gamybos_metai <= ...`` — inclusive on both sides per REQ-3..REQ-7."""

    spec = BrandModelFilters(year_from=2015, year_to=2024)
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "vehicle_snapshots.gamybos_metai >= 2015" in sql
    assert "vehicle_snapshots.gamybos_metai <= 2024" in sql


def test_apply_filters_year_from_only_emits_single_bound() -> None:
    """One-sided range emits only the present bound (no implicit
    sentinel for the missing side)."""

    spec = BrandModelFilters(year_from=2020)
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "vehicle_snapshots.gamybos_metai >= 2020" in sql
    assert "<=" not in sql.split("gamybos_metai")[-1]


# ---------------------------------------------------------------------------
# _apply_brand_model_filters — FK-keyed dimensions (region, fuel,
# owner_type, status)
# ---------------------------------------------------------------------------


def test_apply_filters_region_emits_apskritis_fk_predicate() -> None:
    """``region`` projects to a predicate that references the
    ``apskritis`` lookup table by code (the spec ships ``code`` like
    ``"VIL"`` / ``"KAU"`` but ``vehicle_snapshots`` stores only the FK
    integer)."""

    spec = BrandModelFilters(region=["KAU", "VIL"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "apskritis" in sql
    assert "'KAU'" in sql
    assert "'VIL'" in sql


def test_apply_filters_fuel_emits_degalai_fk_predicate() -> None:
    """``fuel`` projects to a ``degalai`` lookup-table predicate."""

    spec = BrandModelFilters(fuel=["Dyzelinas"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "degalai" in sql
    assert "'Dyzelinas'" in sql


def test_apply_filters_fuel_category_emits_direct_column_predicate() -> None:
    """Production bug regression: ``fuel_category`` (the FilterModal-driven
    axis carrying the 8 derived buckets from ``fuel-category-derivation``)
    MUST hit ``vehicle_snapshots.fuel_category`` directly — NOT the FK
    lookup against ``Degalai.code``. The legacy ``fuel`` axis (above) keeps
    its FK semantics so existing ``?fuel=Dyzelinas`` URLs still work."""

    spec = BrandModelFilters(fuel_category=["diesel"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "vehicle_snapshots.fuel_category IN ('diesel')" in sql
    # Critical: the FK lookup table is NOT referenced by the predicate
    # (otherwise we would re-introduce the bug — derived bucket codes
    # never match raw ``Degalai.code`` values).
    fuel_cat_clause = sql.split("vehicle_snapshots.fuel_category")[1]
    assert "degalai" not in fuel_cat_clause.lower()


def test_apply_filters_owner_type_emits_vald_tipas_fk_predicate() -> None:
    """``owner_type`` projects to a ``vald_tipas`` lookup predicate."""

    spec = BrandModelFilters(owner_type=["Fizinis", "Juridinis"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "vald_tipas" in sql
    assert "'Fizinis'" in sql
    assert "'Juridinis'" in sql


def test_apply_filters_status_emits_dae_statusas_fk_predicate() -> None:
    """``status`` is single-valued — projects to a ``dae_statusas.code
    = '<value>'`` equality (no IN list)."""

    spec = BrandModelFilters(status="T")
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    assert "dae_statusas" in sql
    assert "'T'" in sql


# ---------------------------------------------------------------------------
# _apply_brand_model_filters — multi-dimension AND combination
# ---------------------------------------------------------------------------


def test_apply_filters_multi_dimension_anded() -> None:
    """Multiple dimensions AND-combine — a 4-axis filter emits 4 WHERE
    predicates (REQ-3..REQ-7 standard filter contract: all filters AND-
    combine)."""

    spec = BrandModelFilters(
        brand=["BMW"],
        year_from=2020,
        region=["KAU"],
        status="T",
    )
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    sql = _compile_sql(stmt)
    # All four predicates appear; AND-ing means every one must be present.
    assert "vehicle_snapshots.marke IN ('BMW')" in sql
    assert "vehicle_snapshots.gamybos_metai >= 2020" in sql
    assert "apskritis" in sql and "'KAU'" in sql
    assert "dae_statusas" in sql and "'T'" in sql


def test_apply_filters_no_dbio_at_import() -> None:
    """The helper is pure — building a select + applying filters does
    NOT touch a DB session. Smoke-test by calling it without any session
    or engine in scope; passing means no network/DB import-time side
    effects on the filter module."""

    spec = BrandModelFilters(brand=["BMW"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)

    # Compiling is a pure operation (just AST → SQL string).
    assert "BMW" in _compile_sql(stmt)

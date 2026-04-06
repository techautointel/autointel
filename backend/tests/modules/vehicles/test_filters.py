"""Unit tests for ``app.modules.vehicles.filters`` (fleet-database T01 + T02).

Realizes spec REQ-1 (validation matrix for the 14-key ``FilterSpec`` +
per-dimension operator whitelist) and REQ-2 (translation of a validated
spec to a SQLAlchemy ``WHERE``-clause). TDD RED → GREEN.

Coverage matrix (per ``docs/specs/fleet-database/tasks.md`` § T01):

1. Happy path per operator: ``in`` (marke), ``eq`` (dae_statusas_code),
   ``contains`` (komercinis_pav), ``gte`` + ``lte`` (gamybos_metai).
2. Reject unknown filter key — ``extra="forbid"`` boundary.
3. Reject unsupported operator on a known key
   (``gamybos_metai.contains`` is invalid).
4. Reject out-of-bound ``gamybos_metai`` (1899 too low; 2101 too high).
5. ``FilterSpec()`` empty validates fine.
6. Parametrised "extra-key" coverage to lock in the
   ``model_config = ConfigDict(extra="forbid")`` boundary.

T02 coverage (per ``docs/specs/fleet-database/tasks.md`` § T02):

- Per-operator ``build_where_clause`` SQL emission: ``in`` (marke),
  ``eq`` (dae_statusas_code, FK-keyed), ``contains`` (komercinis_pav),
  range ``gte``+``lte`` (gamybos_metai), single-bound date range
  (pirm_reg_data_lt).
- Multi-dimension conjunction at the top level.
- Empty ``FilterSpec()`` → ``sa.true()``.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.elements import ColumnElement

from app.modules.vehicles.filters import (
    ALLOWED_FILTER_KEYS,
    OPERATOR_REGISTRY,
    ContainsFilter,
    EqFilter,
    FilterSpec,
    InFilter,
    RangeFilter,
    build_where_clause,
)


def _compile_sql(expr: ColumnElement[bool]) -> str:
    """Compile a SQLAlchemy expression to literal-bind Postgres SQL.

    Used by the ``build_where_clause`` tests so assertions can pin the
    SQL substring verbatim (operator + value + lookup-table reference).
    """

    return str(
        expr.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )


# ---------------------------------------------------------------------------
# Sub-model happy-path coverage
# ---------------------------------------------------------------------------


def test_in_filter_uses_in_alias_in_json() -> None:
    """``InFilter`` accepts JSON key ``"in"`` (NOT ``"in_"``) via Field alias."""

    spec = InFilter.model_validate({"in": ["BMW", "AUDI"]})

    assert spec.model_dump(by_alias=True) == {"in": ["BMW", "AUDI"]}


def test_in_filter_rejects_in_underscore_key() -> None:
    """The Pythonic name ``in_`` MUST NOT be accepted as JSON input —
    the alias is the only valid key. ``populate_by_name=False`` keeps
    the wire shape honest."""

    with pytest.raises(ValidationError):
        InFilter.model_validate({"in_": ["BMW"]})


def test_eq_filter_happy_path() -> None:
    spec = EqFilter.model_validate({"eq": "T"})

    assert spec.eq == "T"


def test_contains_filter_happy_path() -> None:
    spec = ContainsFilter.model_validate({"contains": "M3"})

    assert spec.contains == "M3"


def test_range_filter_accepts_gte_only() -> None:
    spec = RangeFilter.model_validate({"gte": 2020})

    assert spec.gte == 2020
    assert spec.lte is None


def test_range_filter_accepts_lte_only() -> None:
    spec = RangeFilter.model_validate({"lte": 2026})

    assert spec.gte is None
    assert spec.lte == 2026


def test_range_filter_accepts_both_bounds() -> None:
    spec = RangeFilter.model_validate({"gte": 2020, "lte": 2026})

    assert spec.gte == 2020
    assert spec.lte == 2026


# ---------------------------------------------------------------------------
# FilterSpec — happy path per operator (T01 acceptance #1)
# ---------------------------------------------------------------------------


def test_filter_spec_in_operator_marke() -> None:
    """REQ-1 happy path: ``marke.in`` accepts an array of strings."""

    spec = FilterSpec.model_validate({"marke": {"in": ["BMW", "AUDI"]}})

    assert spec.marke is not None
    assert spec.marke.in_ == ["BMW", "AUDI"]


def test_filter_spec_eq_operator_dae_statusas_code() -> None:
    """REQ-1 happy path: ``dae_statusas_code.eq`` accepts a single string."""

    spec = FilterSpec.model_validate({"dae_statusas_code": {"eq": "T"}})

    assert spec.dae_statusas_code is not None
    assert spec.dae_statusas_code.eq == "T"


def test_filter_spec_contains_operator_komercinis_pav() -> None:
    """REQ-1 happy path: ``komercinis_pav.contains`` accepts a substring."""

    spec = FilterSpec.model_validate({"komercinis_pav": {"contains": "M3"}})

    assert spec.komercinis_pav is not None
    assert spec.komercinis_pav.contains == "M3"


def test_filter_spec_range_operator_gamybos_metai() -> None:
    """REQ-1 happy path: ``gamybos_metai.gte/lte`` accepts an int range."""

    spec = FilterSpec.model_validate({"gamybos_metai": {"gte": 2020, "lte": 2026}})

    assert spec.gamybos_metai is not None
    assert spec.gamybos_metai.gte == 2020
    assert spec.gamybos_metai.lte == 2026


def test_filter_spec_empty_validates() -> None:
    """REQ-1 acceptance #5: the empty spec is a valid universal-match input.

    The where-clause helper in T02 will translate this to ``sa.true()``;
    here we just assert the Pydantic shape accepts it.
    """

    spec = FilterSpec()

    assert spec.model_dump(exclude_none=True) == {}


def test_filter_spec_multi_dim_validates() -> None:
    """Combining two dimensions is valid — the AND-combination semantics
    are realized in T02's where-clause builder; this assertion only
    locks in that the Pydantic shape doesn't reject the combo."""

    spec = FilterSpec.model_validate(
        {
            "marke": {"in": ["BMW"]},
            "gamybos_metai": {"gte": 2020, "lte": 2026},
        }
    )

    assert spec.marke is not None
    assert spec.marke.in_ == ["BMW"]
    assert spec.gamybos_metai is not None
    assert spec.gamybos_metai.gte == 2020


# ---------------------------------------------------------------------------
# Reject unknown filter key — extra="forbid" boundary (T01 acceptance #2 / #6)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra_key",
    [
        "unknown_field",
        "MARKE",  # case-sensitive — the model uses snake_case names
        "make",  # human label, not the model field
        "random_typo",
        "vin",  # plausible but not in the v1 14-key set
    ],
)
def test_filter_spec_rejects_unknown_filter_key(extra_key: str) -> None:
    """REQ-1 acceptance: posting an unknown filter key raises
    ValidationError (the route layer translates this to HTTP 422 with
    the offending key in the body)."""

    with pytest.raises(ValidationError) as excinfo:
        FilterSpec.model_validate({extra_key: {"in": ["X"]}})

    # The 422-detail contract requires the offending key to be visible.
    assert extra_key in str(excinfo.value)


def test_filter_spec_extra_forbid_is_load_bearing() -> None:
    """The ``model_config = ConfigDict(extra="forbid")`` line is the
    REQ-1 422-on-unknown-key boundary. Asserting it directly here so
    a future "let's switch to extra='ignore' for compat" PR fails this
    test rather than silently breaking REQ-1."""

    assert FilterSpec.model_config.get("extra") == "forbid"


# ---------------------------------------------------------------------------
# Reject unsupported operator on a known key (T01 acceptance #3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dim", "bad_payload"),
    [
        # ``gamybos_metai`` accepts gte/lte ONLY — contains is invalid.
        ("gamybos_metai", {"contains": "20"}),
        # ``marke`` accepts ``in`` only — eq / contains / gte are wrong.
        ("marke", {"eq": "BMW"}),
        ("marke", {"contains": "BMW"}),
        # ``komercinis_pav`` accepts contains ONLY.
        ("komercinis_pav", {"in": ["M3"]}),
        ("komercinis_pav", {"eq": "M3"}),
        # ``dae_statusas_code`` accepts eq ONLY.
        ("dae_statusas_code", {"in": ["T"]}),
        ("dae_statusas_code", {"contains": "T"}),
        # ``rida`` / ``galia`` accept gte/lte only.
        ("rida", {"in": [10000]}),
        ("galia", {"contains": "100"}),
        # ``apskritis_code`` accepts in ONLY.
        ("apskritis_code", {"contains": "VIL"}),
    ],
)
def test_filter_spec_rejects_unsupported_operator(
    dim: str, bad_payload: dict[str, object]
) -> None:
    """REQ-1 acceptance: posting a supported key with an unsupported
    operator raises ValidationError (e.g., ``gamybos_metai.contains``)."""

    with pytest.raises(ValidationError):
        FilterSpec.model_validate({dim: bad_payload})


# ---------------------------------------------------------------------------
# Reject out-of-bound ``gamybos_metai`` (T01 acceptance #4)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"gte": 1899},
        {"lte": 2101},
        {"gte": 1700, "lte": 1800},
        {"gte": 0},
        {"lte": 9999},
    ],
)
def test_filter_spec_rejects_out_of_bound_gamybos_metai(
    payload: dict[str, int],
) -> None:
    """REQ-1 acceptance: ``gamybos_metai`` bounds enforce 1900 ≤ v ≤ 2100.
    Anything outside that window raises ValidationError."""

    with pytest.raises(ValidationError):
        FilterSpec.model_validate({"gamybos_metai": payload})


@pytest.mark.parametrize(
    "payload",
    [
        {"gte": 1900},
        {"lte": 2100},
        {"gte": 1900, "lte": 2100},
        {"gte": 2020, "lte": 2026},
    ],
)
def test_filter_spec_accepts_in_bound_gamybos_metai(
    payload: dict[str, int],
) -> None:
    """The 1900 / 2100 bounds are INCLUSIVE per the REQ-1 description
    ("``gamybos_metai.gte`` < 1900 or > 2100" is rejected — the
    boundary values themselves pass)."""

    spec = FilterSpec.model_validate({"gamybos_metai": payload})

    assert spec.gamybos_metai is not None


# ---------------------------------------------------------------------------
# OPERATOR_REGISTRY + ALLOWED_FILTER_KEYS contract (T01 design.md)
# ---------------------------------------------------------------------------


def test_allowed_filter_keys_is_14_dimension_whitelist() -> None:
    """The 14-key whitelist must match the spec verbatim. A future
    rename / addition / removal MUST come with a coordinated edit
    here so the contract remains explicit."""

    expected = frozenset(
        {
            "marke",
            "komercinis_pav",
            "kategorija_klase_code",
            "apskritis_code",
            "savivaldybe",
            "fuel_category",
            "vald_tipas_code",
            "dae_statusas_code",
            "kilmes_salis",
            "spalva",
            "gamybos_metai",
            "rida",
            "galia",
            "pirm_reg_data_lt",
        }
    )

    assert expected == ALLOWED_FILTER_KEYS


def test_operator_registry_covers_every_dimension() -> None:
    """Every key in ``ALLOWED_FILTER_KEYS`` MUST appear in the
    operator registry — and vice-versa, no extras."""

    assert set(OPERATOR_REGISTRY.keys()) == set(ALLOWED_FILTER_KEYS)


@pytest.mark.parametrize(
    ("dim", "expected_ops"),
    [
        ("marke", frozenset({"in"})),
        ("komercinis_pav", frozenset({"contains"})),
        ("kategorija_klase_code", frozenset({"in"})),
        ("apskritis_code", frozenset({"in"})),
        ("savivaldybe", frozenset({"in"})),
        ("fuel_category", frozenset({"in"})),
        ("vald_tipas_code", frozenset({"in", "eq"})),
        ("dae_statusas_code", frozenset({"eq"})),
        ("kilmes_salis", frozenset({"in"})),
        ("spalva", frozenset({"in"})),
        ("gamybos_metai", frozenset({"gte", "lte"})),
        ("rida", frozenset({"gte", "lte"})),
        ("galia", frozenset({"gte", "lte"})),
        ("pirm_reg_data_lt", frozenset({"gte", "lte"})),
    ],
)
def test_operator_registry_per_dim_contract(
    dim: str, expected_ops: frozenset[str]
) -> None:
    """Each dimension's operator-set is explicitly pinned so the
    spec REQ-1 14-dim x N-op matrix lives in one place."""

    assert OPERATOR_REGISTRY[dim] == expected_ops


# ---------------------------------------------------------------------------
# T02 — build_where_clause SQL emission (REQ-2)
# ---------------------------------------------------------------------------
#
# Each test below builds a ``FilterSpec`` with one or two dimensions
# active, calls :func:`build_where_clause` to produce a SQLAlchemy
# ``ColumnElement[bool]`` and compiles it to literal-bind Postgres SQL
# via :func:`_compile_sql`. Assertions pin the SQL substring verbatim
# (operator + value + lookup-table reference) — the test catches both
# correctness (right operator) and regression (wrong column / wrong
# lookup-FK shape).


def test_build_where_clause_empty_spec_returns_true() -> None:
    """REQ-2 acceptance: empty spec → ``sa.true()`` (matches every row).

    The compiled SQL on the Postgres dialect is the literal ``"true"``;
    callers (``query_vehicles`` in T03) feed this directly into a
    ``select(...).where(...)`` and Postgres folds it away at plan time.
    """

    spec = FilterSpec()
    sql = _compile_sql(build_where_clause(spec))

    assert sql.strip() == "true"


def test_build_where_clause_marke_in() -> None:
    """REQ-2 acceptance: ``marke.in = ["BMW", "AUDI"]`` →
    ``vehicle_snapshots.marke IN ('BMW', 'AUDI')``."""

    spec = FilterSpec.model_validate({"marke": {"in": ["BMW", "AUDI"]}})
    sql = _compile_sql(build_where_clause(spec))

    assert "vehicle_snapshots.marke IN ('BMW', 'AUDI')" in sql


def test_build_where_clause_komercinis_pav_contains() -> None:
    """REQ-2 acceptance: ``komercinis_pav.contains = "M3"`` → Postgres
    case-insensitive substring (``ILIKE '%M3%'``).

    Note: ``literal_binds=True`` on the Postgres dialect escapes the
    ``%`` percent literal as ``%%`` because the compiler reserves a
    single ``%`` for printf-style placeholders the DBAPI would
    interpolate. The on-the-wire SQL the driver actually sends is
    ``ILIKE '%M3%'`` — the doubled percents are a compile-time
    rendering artefact, NOT an extra literal Postgres sees. We assert
    the doubled form here because that's what
    ``str(expr.compile(...literal_binds=True))`` emits; the runtime
    behavior is unchanged.
    """

    spec = FilterSpec.model_validate({"komercinis_pav": {"contains": "M3"}})
    sql = _compile_sql(build_where_clause(spec))

    assert "vehicle_snapshots.komercinis_pav ILIKE '%%M3%%'" in sql


def test_build_where_clause_gamybos_metai_range() -> None:
    """REQ-2 acceptance: ``gamybos_metai.gte = 2020, lte = 2026`` →
    ``vehicle_snapshots.gamybos_metai >= 2020 AND
    vehicle_snapshots.gamybos_metai <= 2026``."""

    spec = FilterSpec.model_validate({"gamybos_metai": {"gte": 2020, "lte": 2026}})
    sql = _compile_sql(build_where_clause(spec))

    assert "vehicle_snapshots.gamybos_metai >= 2020" in sql
    assert "vehicle_snapshots.gamybos_metai <= 2026" in sql


def test_build_where_clause_gamybos_metai_gte_only() -> None:
    """A single-bound range emits only the ``>=`` predicate — the
    missing bound is NOT silently substituted with a sentinel."""

    spec = FilterSpec.model_validate({"gamybos_metai": {"gte": 2020}})
    sql = _compile_sql(build_where_clause(spec))

    assert "vehicle_snapshots.gamybos_metai >= 2020" in sql
    assert "<=" not in sql


def test_build_where_clause_pirm_reg_data_lt_gte_date() -> None:
    """REQ-2 acceptance: ``pirm_reg_data_lt.gte = "2024-01-01"`` →
    a date-typed predicate referencing the column verbatim. Pydantic
    coerces the ISO-string to a ``date`` object via ``RangeFilter``;
    SQLAlchemy renders it back as ``'2024-01-01'`` literal."""

    spec = FilterSpec.model_validate({"pirm_reg_data_lt": {"gte": "2024-01-01"}})
    sql = _compile_sql(build_where_clause(spec))

    assert "vehicle_snapshots.pirm_reg_data_lt >= '2024-01-01'" in sql


def test_build_where_clause_dae_statusas_code_eq_uses_lookup_fk() -> None:
    """REQ-2 acceptance: ``dae_statusas_code.eq = "T"`` resolves the
    lookup-FK predicate via an ``EXISTS`` scalar subquery against an
    aliased ``dae_statusas`` lookup (the hotfix-aliased shape — see
    notes.md § "Hotfix — auto-correlation collision"). The compiled SQL
    must reference both ``dae_statusas_1.code = 'T'`` and the FK-equality
    (``dae_statusas_1.id = vehicle_snapshots.dae_statusas_id``) so the
    predicate is correctly bound to the parent row AND immune to
    auto-correlation when the outer query also joins ``dae_statusas``."""

    spec = FilterSpec.model_validate({"dae_statusas_code": {"eq": "T"}})
    sql = _compile_sql(build_where_clause(spec))

    assert "dae_statusas_1.code = 'T'" in sql
    assert "dae_statusas_1.id = vehicle_snapshots.dae_statusas_id" in sql


def test_build_where_clause_apskritis_code_in_uses_lookup_fk() -> None:
    """FK-keyed ``in`` predicate: ``apskritis_code.in = ["VIL", "KAU"]``
    → ``EXISTS`` subquery referencing ``apskritis_1.code IN ('VIL', 'KAU')``
    bound to the parent row via the FK equality. The aliased table name
    (``apskritis_1`` not bare ``apskritis``) is the hotfix shape that
    bypasses SQLAlchemy auto-correlation when the outer query also joins
    ``apskritis``."""

    spec = FilterSpec.model_validate({"apskritis_code": {"in": ["VIL", "KAU"]}})
    sql = _compile_sql(build_where_clause(spec))

    assert "apskritis_1.code IN ('VIL', 'KAU')" in sql
    assert "apskritis_1.id = vehicle_snapshots.apskritis_id" in sql


def test_build_where_clause_kategorija_klase_code_in_uses_lookup_fk() -> None:
    """FK-keyed ``in`` predicate via aliased ``kategorija_klase`` lookup."""

    spec = FilterSpec.model_validate({"kategorija_klase_code": {"in": ["M1"]}})
    sql = _compile_sql(build_where_clause(spec))

    assert "kategorija_klase_1.code IN ('M1')" in sql
    assert "kategorija_klase_1.id = vehicle_snapshots.kategorija_klase_id" in sql


def test_build_where_clause_vald_tipas_code_eq_uses_lookup_fk() -> None:
    """FK-keyed union ``in | eq`` predicate via aliased ``vald_tipas``
    lookup — equality flavour."""

    spec = FilterSpec.model_validate({"vald_tipas_code": {"eq": "Fizinis"}})
    sql = _compile_sql(build_where_clause(spec))

    assert "vald_tipas_1.code = 'Fizinis'" in sql
    assert "vald_tipas_1.id = vehicle_snapshots.vald_tipas_id" in sql


def test_build_where_clause_vald_tipas_code_in_uses_lookup_fk() -> None:
    """FK-keyed union ``in | eq`` predicate via aliased ``vald_tipas``
    lookup — array-membership flavour."""

    spec = FilterSpec.model_validate(
        {"vald_tipas_code": {"in": ["Fizinis", "Juridinis"]}}
    )
    sql = _compile_sql(build_where_clause(spec))

    assert "vald_tipas_1.code IN ('Fizinis', 'Juridinis')" in sql


def test_build_where_clause_savivaldybe_in_is_direct_column() -> None:
    """``savivaldybe`` is a direct ``String`` column on
    ``vehicle_snapshots`` (NOT FK-keyed) — emits a plain ``IN`` predicate
    with no lookup-table reference."""

    spec = FilterSpec.model_validate({"savivaldybe": {"in": ["Vilniaus m."]}})
    sql = _compile_sql(build_where_clause(spec))

    assert "vehicle_snapshots.savivaldybe IN ('Vilniaus m.')" in sql


def test_build_where_clause_fuel_category_in_is_direct_column() -> None:
    """``fuel_category`` is a direct derived column on
    ``vehicle_snapshots`` populated by the
    ``fuel-category-derivation`` migration — NOT FK-keyed. Emits a
    plain ``IN`` predicate without joining a lookup table."""

    spec = FilterSpec.model_validate({"fuel_category": {"in": ["diesel", "petrol"]}})
    sql = _compile_sql(build_where_clause(spec))

    assert "vehicle_snapshots.fuel_category IN ('diesel', 'petrol')" in sql


def test_build_where_clause_multi_dim_combines_with_and() -> None:
    """REQ-2 acceptance: a multi-dimension spec emits a top-level ``AND``
    conjunction; each dimension's predicate is preserved verbatim."""

    spec = FilterSpec.model_validate(
        {
            "marke": {"in": ["BMW"]},
            "gamybos_metai": {"gte": 2020},
        }
    )
    sql = _compile_sql(build_where_clause(spec))

    assert "vehicle_snapshots.marke IN ('BMW')" in sql
    assert "vehicle_snapshots.gamybos_metai >= 2020" in sql
    # Both predicates are present and joined by AND at the top level.
    assert " AND " in sql


def test_build_where_clause_returns_column_element() -> None:
    """Type contract: the helper returns a SQLAlchemy ``ColumnElement``
    so the caller can pass it to ``select(...).where(...)`` directly."""

    spec = FilterSpec.model_validate({"marke": {"in": ["BMW"]}})
    expr = build_where_clause(spec)

    assert isinstance(expr, ColumnElement)


# ---------------------------------------------------------------------------
# HOTFIX REGRESSION — auto-correlation collision in FK-dim EXISTS subqueries
# ---------------------------------------------------------------------------
#
# Bug surfaced by manual browser-probe of POST /api/v1/vehicles/query when a
# request combined the ``apskritis_code`` filter with the ``by_apskritis``
# aggregation. The aggregation joins the ``apskritis`` table for its GROUP
# BY; the filter's EXISTS subquery also references the ``apskritis`` table.
# SQLAlchemy auto-correlates the inner reference to the outer ``apskritis``
# in scope, drops it from the inner FROM, and raises:
#
#     InvalidRequestError: Select statement returned no FROM clauses due to
#     auto-correlation; specify correlate(<tables>) to control correlation
#     manually.
#
# Fix: the FK-dim helper aliases ``lookup_model`` so the inner reference
# carries a unique table identity (e.g., ``apskritis_1``) — auto-correlation
# can no longer confuse it with the outer ``apskritis`` join.
#
# These tests pin BOTH the failure mode (the SQL must compile in the
# composed shape) AND the structural fix (the compiled SQL must reference
# an aliased lookup, not the bare lookup, inside the EXISTS).


def test_build_where_clause_apskritis_code_compiles_with_outer_apskritis_join() -> None:
    """Regression — REQ-2: ``apskritis_code`` filter MUST compile cleanly
    when the outer query already joins ``apskritis`` (e.g., ``by_apskritis``
    aggregation in :mod:`app.modules.vehicles.queries`).

    Pre-fix: SQLAlchemy auto-correlates the inner ``apskritis`` reference
    to the outer ``apskritis`` join, drops it from the inner FROM, and
    raises ``InvalidRequestError: ... no FROM clauses due to auto-correlation``.
    Post-fix: the inner subquery references an alias of ``apskritis``,
    keeping its own FROM intact.
    """

    import sqlalchemy as sa

    from app.modules.vehicles.models import Apskritis, VehicleSnapshot

    spec = FilterSpec.model_validate({"apskritis_code": {"in": ["KAU"]}})
    where = build_where_clause(spec)
    # Mirror the shape of ``queries._by_apskritis`` (outer LEFT JOIN to
    # ``apskritis`` for GROUP BY + COUNT(*)).
    stmt = (
        sa.select(Apskritis.code, Apskritis.description_en, sa.func.count())
        .select_from(VehicleSnapshot)
        .outerjoin(Apskritis, VehicleSnapshot.apskritis_id == Apskritis.id)
        .where(where)
        .group_by(Apskritis.code, Apskritis.description_en)
    )

    # MUST compile without raising. Pre-fix: raises InvalidRequestError.
    sql = _compile_sql(stmt)

    # Sanity: the outer query still references the bare ``apskritis`` table
    # (its own join target).
    assert "FROM vehicle_snapshots LEFT OUTER JOIN apskritis" in sql
    # The filter's EXISTS subquery selects from an aliased lookup
    # (``apskritis_1``), NOT the bare ``apskritis`` — that's how
    # auto-correlation is bypassed. SQLAlchemy's anonymous alias name
    # for ``apskritis`` is ``apskritis_1`` (the ``_N`` suffix is the
    # registry sequence; the first alias of any table is always ``_1``).
    assert "apskritis_1" in sql
    assert "apskritis_1.code IN ('KAU')" in sql
    assert "apskritis_1.id = vehicle_snapshots.apskritis_id" in sql


def test_build_where_clause_fk_dim_emits_aliased_lookup_in_isolation() -> None:
    """The aliasing is unconditional — even compiled in isolation (no
    outer query) the EXISTS subquery references an aliased lookup, NOT
    the bare table.

    This guarantees the fix is a structural property of the helper, not
    a behavioural workaround that only kicks in when the outer query
    happens to use the lookup. Future callers that compose the predicate
    differently still get safe SQL.
    """

    spec = FilterSpec.model_validate({"apskritis_code": {"in": ["VIL"]}})
    sql = _compile_sql(build_where_clause(spec))

    # The aliased reference must appear; the bare ``apskritis.code``
    # form (pre-fix shape) must NOT.
    assert "apskritis_1.code IN ('VIL')" in sql
    assert "apskritis_1.id = vehicle_snapshots.apskritis_id" in sql
    assert "apskritis.code" not in sql
    assert "apskritis.id" not in sql


@pytest.mark.parametrize(
    ("dim", "payload", "alias_table"),
    [
        ("apskritis_code", {"in": ["VIL"]}, "apskritis_1"),
        ("dae_statusas_code", {"eq": "T"}, "dae_statusas_1"),
        ("kategorija_klase_code", {"in": ["M1"]}, "kategorija_klase_1"),
        ("vald_tipas_code", {"eq": "Fizinis"}, "vald_tipas_1"),
        ("vald_tipas_code", {"in": ["Fizinis"]}, "vald_tipas_1"),
    ],
)
def test_build_where_clause_every_fk_dim_uses_aliased_lookup(
    dim: str, payload: dict[str, object], alias_table: str
) -> None:
    """Every FK-keyed dimension MUST emit an aliased-lookup EXISTS so a
    future aggregation that joins ANY of the 4 lookup tables (apskritis,
    dae_statusas, kategorija_klase, vald_tipas) on the outer query
    cannot trigger the auto-correlation collision.

    The fix lives in one helper — this parametrised test pins the
    structural property across all 4 lookup tables so a future refactor
    that special-cases just one dim cannot regress the others.
    """

    spec = FilterSpec.model_validate({dim: payload})
    sql = _compile_sql(build_where_clause(spec))

    # The aliased lookup name appears (e.g., ``apskritis_1``).
    assert alias_table in sql, (
        f"expected aliased lookup {alias_table!r} in SQL "
        f"for {dim} -> {payload}, got: {sql}"
    )


# ---------------------------------------------------------------------------
# HOTFIX FOLLOW-UP — auto-correlation collision in
# `_apply_brand_model_filters` FK-axis EXISTS subqueries
# ---------------------------------------------------------------------------
#
# The reviewer of the prior `_fk_dimension_predicate` hotfix flagged that
# `_apply_brand_model_filters` (sibling helper in the same module) emits
# the SAME un-aliased EXISTS shape against `_BRAND_MODEL_FK_DIMENSIONS`
# (Apskritis / Degalai / ValdTipas / DaeStatusas). The crash is latent
# today because no brand-model aggregation joins one of those lookups on
# its outer query — but the moment a future aggregation does, the same
# `InvalidRequestError: ... no FROM clauses due to auto-correlation`
# resurfaces.
#
# These tests pre-emptively pin the structural fix: each populated FK
# axis MUST emit an EXISTS subquery against an aliased lookup
# (e.g. ``apskritis_1``), NOT the bare table — mirroring the prior
# hotfix's pattern. The tests are structural (compiled-SQL substring
# pins), not runtime-exception assertions, because no live consumer
# triggers the collision today.


def test_apply_brand_model_filters_region_compiles_with_outer_apskritis_join() -> None:
    """Regression — `_apply_brand_model_filters` MUST compile cleanly when
    the outer query already joins ``apskritis`` (the failure mode that
    `_fk_dimension_predicate` was just patched for; this is the brand-model
    analogue).

    Pre-fix: the helper's EXISTS subquery references the bare
    ``apskritis`` table; SQLAlchemy auto-correlates the inner reference
    to the outer ``apskritis`` join, drops it from the inner FROM, and
    raises ``InvalidRequestError: ... no FROM clauses due to
    auto-correlation``. Post-fix: the inner subquery references an alias
    of ``apskritis``, keeping its own FROM intact.
    """

    import sqlalchemy as sa

    from app.modules.vehicles.filters import (
        BrandModelFilters,
        _apply_brand_model_filters,
    )
    from app.modules.vehicles.models import Apskritis, VehicleSnapshot

    filters = BrandModelFilters(region=["KAU"])
    decorated = _apply_brand_model_filters(sa.select(VehicleSnapshot), filters)
    # Lift the WHERE clause out of the decorated select; the helper
    # produces a single-predicate WHERE for a single-axis filter.
    where = decorated.whereclause
    assert where is not None, "single-axis filter MUST emit a WHERE clause"
    # Compose with an outer LEFT JOIN to the same lookup table — mirrors
    # the shape a future ``by_apskritis``-style brand-model aggregation
    # would take.
    stmt = (
        sa.select(Apskritis.code, sa.func.count())
        .select_from(VehicleSnapshot)
        .outerjoin(Apskritis, VehicleSnapshot.apskritis_id == Apskritis.id)
        .where(where)
        .group_by(Apskritis.code)
    )

    # MUST compile without raising. Pre-fix: raises InvalidRequestError.
    sql = _compile_sql(stmt)

    # Outer query still references the bare ``apskritis`` table (its own
    # join target).
    assert "FROM vehicle_snapshots LEFT OUTER JOIN apskritis" in sql
    # The filter's EXISTS subquery selects from an aliased lookup
    # (``apskritis_1``), NOT the bare ``apskritis`` — that's how
    # auto-correlation is bypassed.
    assert "apskritis_1" in sql
    assert "apskritis_1.code IN ('KAU')" in sql
    assert "apskritis_1.id = vehicle_snapshots.apskritis_id" in sql


@pytest.mark.parametrize(
    ("axis", "value", "alias_table"),
    [
        ("region", "KAU", "apskritis_1"),
        ("fuel", "Dyzelinas", "degalai_1"),
        ("owner_type", "Fizinis", "vald_tipas_1"),
        ("status", "T", "dae_statusas_1"),
    ],
)
def test_apply_brand_model_filters_every_fk_axis_uses_aliased_lookup(
    axis: str, value: str, alias_table: str
) -> None:
    """Every FK-keyed brand-model axis MUST emit an aliased-lookup EXISTS
    so a future aggregation that joins ANY of the 4 lookup tables
    (apskritis / degalai / vald_tipas / dae_statusas) on the outer query
    cannot trigger the auto-correlation collision.

    Mirrors the structural pin the prior hotfix added for
    `_fk_dimension_predicate` (the FilterSpec analogue). The fix lives
    in the one for-loop body — this parametrisation pins the structural
    property across all 4 brand-model FK axes so a future refactor that
    special-cases just one axis cannot regress the others.
    """

    import sqlalchemy as sa

    from app.modules.vehicles.filters import (
        BrandModelFilters,
        _apply_brand_model_filters,
    )
    from app.modules.vehicles.models import VehicleSnapshot

    # ``status`` is single-valued (``Literal["T", "N"] | None``); the
    # other 3 axes are list-valued. Build the kwargs accordingly.
    kwargs: dict[str, object] = {axis: value} if axis == "status" else {axis: [value]}
    filters = BrandModelFilters(**kwargs)  # type: ignore[arg-type]
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), filters)
    sql = _compile_sql(stmt)

    # The aliased lookup name appears (e.g., ``apskritis_1``); the bare
    # lookup-table reference (pre-fix shape) must NOT appear inside the
    # EXISTS subquery's predicates.
    assert alias_table in sql, (
        f"expected aliased lookup {alias_table!r} in SQL "
        f"for axis {axis!r} -> {value!r}, got: {sql}"
    )
    # The aliased FK-equality binding is present.
    bare_table = alias_table.rsplit("_", 1)[0]
    assert f"{alias_table}.id = vehicle_snapshots.{bare_table}_id" in sql, (
        f"expected aliased FK-equality binding for axis {axis!r}, got: {sql}"
    )

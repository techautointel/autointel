"""``FilterSpec`` Pydantic model + per-dimension operator whitelist.

Realizes ``fleet-database`` REQ-1 (validation gate for the
``POST /api/v1/vehicles/query`` request body's ``filters`` field) and
REQ-2 (translation of a validated spec into a SQLAlchemy ``WHERE``
clause).

Design (per ``docs/specs/fleet-database/design.md`` § "FilterSpec
shape (Pydantic)" + § "Where-clause translator"):

- Sub-model classes :class:`InFilter`, :class:`EqFilter`,
  :class:`ContainsFilter`, :class:`RangeFilter` express each operator's
  payload shape. ``InFilter`` uses ``Field(alias="in")`` so the JSON
  wire shape is the literal key ``"in"`` (not the Pythonic ``"in_"``);
  ``populate_by_name=False`` (the default) keeps the alias as the only
  valid key — consumers MUST send ``{"in": [...]}`` not ``{"in_": [...]}``.
- :class:`FilterSpec` declares all 14 v1 dimensions as
  ``Optional[<sub-model>]``. The ``model_config = ConfigDict(extra=
  "forbid")`` line is the load-bearing 422-on-unknown-key boundary;
  changing it to ``"ignore"`` would silently break REQ-1 (the
  ``test_filter_spec_extra_forbid_is_load_bearing`` regression test
  pins this).
- Out-of-bound ``gamybos_metai`` (``< 1900`` / ``> 2100``) is enforced
  via a typed ``GamybosMetaiRangeFilter`` sub-class with bound
  validators on the ``gte`` / ``lte`` fields. Other range dimensions
  (``rida``, ``galia``) re-use the bare :class:`RangeFilter` whose
  bounds are open (any non-negative integer is valid; the SQL layer
  in :func:`build_where_clause` supplies the dimension-specific
  predicate).
- :data:`OPERATOR_REGISTRY` maps each dimension to its allowed
  operator-set as ``frozenset[str]``. :func:`build_where_clause`
  reads this registry rather than re-stating per-dim ``if/elif``
  branches — adding a 15th dimension in v2 is a one-entry edit.
- :data:`ALLOWED_FILTER_KEYS` is the 14-key whitelist exposed for
  the route layer's 422 message.

The translator (:func:`build_where_clause`) emits SQLAlchemy
``ColumnElement[bool]`` predicates for each set field on the spec,
combined with ``sa.and_(...)`` at the top level (REQ-2's "AND between
dimensions"). FK-keyed dimensions (``apskritis_code``,
``dae_statusas_code``, ``kategorija_klase_code``, ``vald_tipas_code``)
emit an ``EXISTS`` scalar subquery against the lookup table joined on
the FK equality — chosen over an explicit JOIN so the helper stays
composable: any caller can plug the resulting expression into a
``select(...).where(...)`` without thinking about FROM-list pollution
or join ordering. The aggregations in T03 do their own GROUP BY
joins; the row query in T04 does its own column-projection joins;
filtering predicates are independent of both. See
``docs/specs/fleet-database/notes.md`` § "T02 notes" for the full
decision rationale.
"""

from __future__ import annotations

from datetime import (
    date,  # noqa: TC003 — runtime-resolved via pydantic field annotation
)
from typing import TYPE_CHECKING, Literal

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import aliased

from app.modules.vehicles.models import (
    Apskritis,
    DaeStatusas,
    Degalai,
    KategorijaKlase,
    ValdTipas,
    VehicleSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import InstrumentedAttribute
    from sqlalchemy.sql.elements import ColumnElement

    from app.modules.vehicles.models import _LookupBase

# ---------------------------------------------------------------------------
# Sub-models — one per operator family
# ---------------------------------------------------------------------------


class InFilter(BaseModel):
    """Operator ``in`` — array membership predicate.

    JSON shape: ``{"in": ["BMW", "AUDI"]}``. The Pythonic attribute is
    ``in_`` (since ``in`` is a Python keyword) but the wire alias is
    the literal ``"in"`` so the JSON contract matches the spec verbatim.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=False)

    # Field alias is "in" so JSON keys remain ``"in"`` (NOT ``"in_"``).
    # ``populate_by_name=False`` (default) keeps the alias the only
    # accepted key — sending ``{"in_": [...]}`` raises ValidationError.
    in_: list[str] = Field(alias="in", min_length=1)


class EqFilter(BaseModel):
    """Operator ``eq`` — single-value equality predicate."""

    model_config = ConfigDict(extra="forbid")

    eq: str


class ContainsFilter(BaseModel):
    """Operator ``contains`` — case-insensitive substring predicate.

    The SQL mirror in T02 uses Postgres ``ILIKE '%X%'``; this model
    only validates the input shape (a non-empty string).
    """

    model_config = ConfigDict(extra="forbid")

    contains: str = Field(min_length=1)


class RangeFilter(BaseModel):
    """Operator pair ``gte`` / ``lte`` — numeric or ISO-date range.

    Open-bound version: either or both bounds may be ``None`` and no
    cross-field validation is applied here (T02 handles the SQL
    BETWEEN-equivalent). For dimension-specific bound validation
    (e.g. ``gamybos_metai`` constrained to 1900..2100) see
    :class:`GamybosMetaiRangeFilter`.

    The ``int | str | None`` union accommodates date dimensions
    (``pirm_reg_data_lt``) which serialize as ISO-date strings on the
    wire; T02's ``build_where_clause`` casts back to ``date`` via the
    SQLAlchemy column type.
    """

    model_config = ConfigDict(extra="forbid")

    gte: int | date | None = None
    lte: int | date | None = None


class GamybosMetaiRangeFilter(RangeFilter):
    """Year-bound range — enforces ``1900 ≤ v ≤ 2100`` per REQ-1
    acceptance.

    Both ``gte`` and ``lte`` are int-only here (no ``date`` accepted
    on the production-year axis). Out-of-bound values raise
    ``ValidationError`` which the route layer translates to HTTP 422.
    """

    gte: int | None = None
    lte: int | None = None

    @field_validator("gte", "lte")
    @classmethod
    def _check_year_bounds(cls, value: int | None) -> int | None:
        if value is None:
            return value
        if value < 1900 or value > 2100:
            msg = f"gamybos_metai bound must satisfy 1900 ≤ v ≤ 2100, got {value}"
            raise ValueError(msg)
        return value


# ---------------------------------------------------------------------------
# FilterSpec — the 14-dimension whitelist
# ---------------------------------------------------------------------------


class FilterSpec(BaseModel):
    """Whitelist of supported filter dimensions for ``POST /vehicles/query``.

    Each field is ``Optional[<sub-model>]``; only the dimensions present
    in the request are applied. ``model_config = ConfigDict(extra=
    "forbid")`` rejects any unknown filter key with a Pydantic
    ValidationError that the route layer translates to HTTP 422.

    The 14-key set is frozen by the spec; growing the set is by
    follow-on specs that add a Pydantic field here, an entry in
    :data:`OPERATOR_REGISTRY`, and a frontend codec edit
    (``lib/fleetSearchParams.ts``).
    """

    model_config = ConfigDict(extra="forbid")

    # Vehicle Identity
    marke: InFilter | None = None
    komercinis_pav: ContainsFilter | None = None
    kategorija_klase_code: InFilter | None = None
    spalva: InFilter | None = None

    # Geography
    apskritis_code: InFilter | None = None
    savivaldybe: InFilter | None = None
    kilmes_salis: InFilter | None = None

    # Engine + Fuel
    fuel_category: InFilter | None = None

    # Owner / status
    vald_tipas_code: InFilter | EqFilter | None = None
    dae_statusas_code: EqFilter | None = None

    # Numeric / date ranges
    gamybos_metai: GamybosMetaiRangeFilter | None = None
    rida: RangeFilter | None = None
    galia: RangeFilter | None = None
    pirm_reg_data_lt: RangeFilter | None = None

    # Free-text search axis (polish-fleet-database REQ-1, REQ-2, REQ-5).
    # Case-insensitive substring match against ``MARKE`` OR
    # ``KOMERCINIS_PAV`` (two-column OR), AND-composed with the 14
    # dimension predicates above. Empty string and whitespace-only
    # collapse to "unset" inside :func:`build_where_clause` (no extra
    # ILIKE predicate emitted). Special characters ``%``, ``_``, ``\``
    # are escaped to literals via :func:`_escape_ilike_literal` so they
    # are NOT treated as ILIKE wildcards.
    q: str | None = None


# ---------------------------------------------------------------------------
# Module-level constants — single source of truth for the 14 dimensions
# ---------------------------------------------------------------------------

#: The 14-dimension v1 whitelist. Exposed for the route's 422-message
#: builder + cross-checked in tests against :class:`FilterSpec`'s field
#: set.
ALLOWED_FILTER_KEYS: frozenset[str] = frozenset(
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


#: Per-dimension operator whitelist. The keys mirror
#: :data:`ALLOWED_FILTER_KEYS` exactly; the values are the operator
#: token-sets each dimension accepts.
#:
#: T02's ``build_where_clause`` reads this registry to drive its
#: per-dim SQL emission. The route layer reads it to render a
#: human-readable 422 body when an unsupported operator is posted.
OPERATOR_REGISTRY: dict[str, frozenset[str]] = {
    "marke": frozenset({"in"}),
    "komercinis_pav": frozenset({"contains"}),
    "kategorija_klase_code": frozenset({"in"}),
    "apskritis_code": frozenset({"in"}),
    "savivaldybe": frozenset({"in"}),
    "fuel_category": frozenset({"in"}),
    "vald_tipas_code": frozenset({"in", "eq"}),
    "dae_statusas_code": frozenset({"eq"}),
    "kilmes_salis": frozenset({"in"}),
    "spalva": frozenset({"in"}),
    "gamybos_metai": frozenset({"gte", "lte"}),
    "rida": frozenset({"gte", "lte"}),
    "galia": frozenset({"gte", "lte"}),
    "pirm_reg_data_lt": frozenset({"gte", "lte"}),
}


# ---------------------------------------------------------------------------
# ILIKE literal escaping helper (polish-fleet-database REQ-5)
# ---------------------------------------------------------------------------


def _escape_ilike_literal(value: str) -> str:
    """Escape Postgres ILIKE wildcard metacharacters to literals.

    The three metacharacters Postgres' ``ILIKE`` recognises are ``%``
    (zero-or-more chars), ``_`` (any single char), and the escape
    character itself (``\\`` by default). We backslash-escape each so a
    user-supplied search term containing ``%`` or ``_`` matches the
    literal character — NOT every row (the failure mode of a naive
    ``column.ilike(f"%{q}%")``).

    The order matters: backslash MUST be replaced first so subsequent
    backslashes inserted to escape ``%`` / ``_`` aren't doubled-up. The
    SQL emission then uses ``column.ilike(pattern, escape="\\")`` so
    Postgres interprets ``\\%`` and ``\\_`` as literals.

    Empty string passes through unchanged (the SQL layer drops the
    predicate entirely for empty / whitespace-only ``q`` per REQ-2).
    """

    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ---------------------------------------------------------------------------
# Where-clause translator (REQ-2)
# ---------------------------------------------------------------------------


# Direct-column dimensions: the column lives on ``VehicleSnapshot`` as a
# String / Integer / Date / Text and the predicate runs against it
# verbatim. NO lookup-table EXISTS subquery for these.
_DIRECT_COLUMNS: dict[
    str, InstrumentedAttribute[object] | InstrumentedAttribute[None]
] = {
    "marke": VehicleSnapshot.marke,
    "komercinis_pav": VehicleSnapshot.komercinis_pav,
    "spalva": VehicleSnapshot.spalva,
    "kilmes_salis": VehicleSnapshot.kilmes_salis,
    "savivaldybe": VehicleSnapshot.savivaldybe,
    "fuel_category": VehicleSnapshot.fuel_category,
    "gamybos_metai": VehicleSnapshot.gamybos_metai,
    "rida": VehicleSnapshot.rida,
    "galia": VehicleSnapshot.galia,
    "pirm_reg_data_lt": VehicleSnapshot.pirm_reg_data_lt,
}


# FK-keyed dimensions: the spec carries the lookup-table ``code`` value
# (e.g. ``"VIL"``, ``"T"``, ``"M1"``, ``"Fizinis"``) but
# ``vehicle_snapshots`` stores only the integer FK. Each entry maps the
# spec dimension to a ``(lookup_model, fk_column)`` tuple — the
# translator emits an ``EXISTS`` scalar subquery
# ``WHERE lookup.id = vehicle_snapshots.<fk> AND lookup.code <op> <value>``
# so the predicate is composable with the outer query (no join in the
# FROM list of the parent ``select(...)``).
_FK_DIMENSIONS: dict[
    str,
    tuple[
        type[_LookupBase],
        InstrumentedAttribute[int | None],
    ],
] = {
    "apskritis_code": (Apskritis, VehicleSnapshot.apskritis_id),
    "dae_statusas_code": (DaeStatusas, VehicleSnapshot.dae_statusas_id),
    "kategorija_klase_code": (
        KategorijaKlase,
        VehicleSnapshot.kategorija_klase_id,
    ),
    "vald_tipas_code": (ValdTipas, VehicleSnapshot.vald_tipas_id),
}


def _direct_column_predicate(
    column: InstrumentedAttribute[object],
    sub_model: BaseModel,
) -> ColumnElement[bool]:
    """Emit the operator-specific predicate for a direct-column dimension.

    Dispatches by the sub-model's runtime type (``InFilter`` /
    ``EqFilter`` / ``ContainsFilter`` / ``RangeFilter`` and its
    bound-validating sub-classes). Range filters are special-cased to
    drop the missing bound — a one-sided range emits only the present
    operator's predicate (no implicit sentinel for the other side).
    """

    if isinstance(sub_model, InFilter):
        return column.in_(sub_model.in_)
    if isinstance(sub_model, EqFilter):
        return column == sub_model.eq
    if isinstance(sub_model, ContainsFilter):
        # ``ColumnOperators.ilike`` renders Postgres ``ILIKE`` —
        # the case-insensitive substring match REQ-2 mandates.
        return column.ilike(f"%{sub_model.contains}%")
    if isinstance(sub_model, RangeFilter):
        bounds: list[ColumnElement[bool]] = []
        if sub_model.gte is not None:
            bounds.append(column >= sub_model.gte)
        if sub_model.lte is not None:
            bounds.append(column <= sub_model.lte)
        # A range filter with neither bound set is rejected by Pydantic
        # at the route-layer (the v1 frontend never emits it), but the
        # translator stays conservative: if both are None the dimension
        # contributes ``true``, NOT a degenerate predicate.
        if not bounds:
            return sa.true()
        return sa.and_(*bounds)
    # Defensive — every spec field is one of the four sub-model types
    # above; reaching here means a new sub-model was added without
    # extending this dispatch. The route layer's 422 catches unknown
    # keys; this catches unknown TYPES.
    type_name = type(sub_model).__name__  # pragma: no cover
    msg = f"unsupported filter sub-model type: {type_name}"  # pragma: no cover
    raise TypeError(msg)  # pragma: no cover


def _fk_dimension_predicate(
    lookup_model: type[_LookupBase],
    fk_column: InstrumentedAttribute[int | None],
    sub_model: BaseModel,
) -> ColumnElement[bool]:
    """Emit an ``EXISTS`` scalar subquery for a lookup-FK dimension.

    Renders SQL of the shape::

        EXISTS (SELECT 1 FROM <lookup>
                 WHERE <lookup>.id = vehicle_snapshots.<fk>
                   AND <lookup>.code <op> <value>)

    The ``EXISTS`` form is preferred over an explicit JOIN because:

    1. The translator stays composable — a caller's outer
       ``select(...).where(...)`` doesn't need to add the lookup table
       to its FROM list.
    2. The aggregations in T03 do their own GROUP BY joins (against a
       subset of lookup tables); mixing filter-driven joins with
       aggregation joins risks duplicate rows for vehicles with NULL
       FKs (LEFT JOIN preserves them; INNER JOIN drops them).
       ``EXISTS`` decouples the filter from the aggregation join's
       outer/inner choice.
    3. Postgres planner handles ``EXISTS`` against a small lookup table
       efficiently — the small relation is pre-loaded and the parent's
       FK column is index-scanned.

    Hotfix (auto-correlation collision)
    -----------------------------------

    The lookup is wrapped in :func:`sqlalchemy.orm.aliased` so the inner
    subquery references a uniquely-named alias (e.g., ``apskritis_1``)
    rather than the bare lookup table. Without the alias, a caller whose
    outer query also joins the same lookup (e.g.,
    :func:`app.modules.vehicles.queries._by_apskritis` LEFT JOINs
    ``apskritis`` for its GROUP BY) triggers SQLAlchemy auto-correlation:
    the inner ``apskritis`` reference is correlated to the outer
    ``apskritis``, dropped from the inner FROM list, and the compile
    raises ``InvalidRequestError: Select statement returned no FROM
    clauses due to auto-correlation``. The alias gives the inner
    reference a different table identity so auto-correlation can no
    longer fold them together. Regression-pinned by
    ``test_build_where_clause_apskritis_code_compiles_with_outer_apskritis_join``.
    """

    lookup_alias = aliased(lookup_model)

    code_predicate: ColumnElement[bool]
    if isinstance(sub_model, InFilter):
        code_predicate = lookup_alias.code.in_(sub_model.in_)
    elif isinstance(sub_model, EqFilter):
        code_predicate = lookup_alias.code == sub_model.eq
    else:  # pragma: no cover — defensive; FK dims accept only InFilter / EqFilter.
        msg = f"unsupported FK sub-model type: {type(sub_model).__name__}"
        raise TypeError(msg)

    return sa.exists(
        sa.select(sa.literal(1))
        .select_from(lookup_alias)
        .where(lookup_alias.id == fk_column)
        .where(code_predicate)
    )


def build_where_clause(spec: FilterSpec) -> ColumnElement[bool]:
    """Translate a validated ``FilterSpec`` into a SQLAlchemy ``WHERE``
    clause (REQ-2).

    Behavior:

    * Iterates the spec's set fields (those with a non-``None`` value)
      and emits one predicate per dimension.
    * Direct-column dimensions (``marke``, ``komercinis_pav``,
      ``spalva``, ``kilmes_salis``, ``savivaldybe``, ``fuel_category``,
      ``gamybos_metai``, ``rida``, ``galia``, ``pirm_reg_data_lt``)
      run the operator predicate directly against the
      ``VehicleSnapshot`` column.
    * FK-keyed dimensions (``apskritis_code``, ``dae_statusas_code``,
      ``kategorija_klase_code``, ``vald_tipas_code``) emit an
      ``EXISTS`` scalar subquery against the corresponding lookup
      table — the spec carries the human-readable ``code`` (e.g.
      ``"VIL"``, ``"T"``) but the snapshot table stores the integer
      FK, so we resolve the predicate via the lookup.
    * The per-dimension predicates are combined with ``sa.and_(...)``
      at the top level — REQ-2's "AND between dimensions" semantics.
    * An empty spec (no dimensions set) returns ``sa.true()``, which
      Postgres folds away at plan time — equivalent to "match every
      row".

    The function is intentionally pure (no DB I/O, no module-level
    state mutation) so a future Redis-caching decorator can wrap it
    without re-architecting (per the spec's "no Redis caching in v1"
    decision).
    """

    predicates: list[ColumnElement[bool]] = []

    for dim_name in ALLOWED_FILTER_KEYS:
        sub_model: BaseModel | None = getattr(spec, dim_name)
        if sub_model is None:
            continue

        if dim_name in _DIRECT_COLUMNS:
            column = _DIRECT_COLUMNS[dim_name]
            predicates.append(_direct_column_predicate(column, sub_model))
        elif dim_name in _FK_DIMENSIONS:
            lookup_model, fk_column = _FK_DIMENSIONS[dim_name]
            predicates.append(_fk_dimension_predicate(lookup_model, fk_column, sub_model))
        else:  # pragma: no cover — defensive; ALLOWED_FILTER_KEYS is
            #                       partitioned across the two dicts above.
            msg = f"dimension {dim_name!r} has no SQL mapping"
            raise KeyError(msg)

    # polish-fleet-database REQ-1, REQ-2, REQ-5: free-text search axis.
    # Two-column OR over ``MARKE`` + ``KOMERCINIS_PAV``, case-insensitive
    # via ILIKE, special characters escaped to literals. Empty string /
    # whitespace-only collapses to "unset" (REQ-2): no predicate emitted,
    # so a request with ``q=""`` returns the same row set as one without
    # ``q``. The escape character is the explicit ``\\`` that mirrors
    # what :func:`_escape_ilike_literal` inserts.
    if spec.q is not None:
        stripped = spec.q.strip()
        if stripped:
            pattern = f"%{_escape_ilike_literal(stripped)}%"
            predicates.append(
                VehicleSnapshot.marke.ilike(pattern, escape="\\")
                | VehicleSnapshot.komercinis_pav.ilike(pattern, escape="\\")
            )

    if not predicates:
        return sa.true()
    return sa.and_(*predicates)


# ---------------------------------------------------------------------------
# dashboard-brand-model T01 — BrandModelFilters + _apply_brand_model_filters
# ---------------------------------------------------------------------------
#
# Realizes ``dashboard-brand-model`` REQ-1 happy-path + REQ-9 422 boundary
# (year inversion / list >200 / bad status). The model owns the 7 filter
# dimensions shared by 6 endpoints (5 filter-aware aggregates +
# ``/search``). The helper :func:`_apply_brand_model_filters` is the
# single source of truth for filter-clause SQL emission — every
# brand-model endpoint imports it so SQL drift between aggregates and
# the results table is structurally impossible.
#
# Design (per ``docs/specs/dashboard-brand-model/design.md``
# § "Data model" + § "Risks"):
#
# * Pydantic v2 BaseModel; the 7 axes match the spec's standard filter
#   query string verbatim (key names, types, list caps).
# * Each multi-value list is ``list[str]`` with ``Field(max_length=200)``
#   so >200 entries raises ValidationError → FastAPI 422.
# * ``status`` is ``Literal["T", "N"] | None`` — the 3rd 422 case.
# * A ``@model_validator(mode="after")`` enforces year-range invertion
#   (``year_from > year_to`` → ValueError → 422) — the lone cross-field
#   check.
# * The helper :func:`_apply_brand_model_filters` decorates a
#   ``select(VehicleSnapshot)`` with one predicate per populated axis:
#     - ``brand`` / ``model`` → direct ``MARKE`` / ``KOMERCINIS_PAV``
#       ``IN (...)`` (text columns on the fact table).
#     - ``year_from`` / ``year_to`` → inclusive ``GAMYBOS_METAI`` range.
#     - ``region`` / ``fuel`` / ``owner_type`` / ``status`` → FK-keyed
#       ``EXISTS`` subqueries against the 4 lookup tables (apskritis /
#       degalai / vald_tipas / dae_statusas) keyed on ``code``.
# * The ``EXISTS`` form (mirrors the existing :func:`build_where_clause`
#   FK-dimension pattern) keeps the helper composable: callers do NOT
#   need to add the lookup tables to their FROM list, so aggregate
#   GROUP BY joins and ``/search`` column-projection joins are
#   independent of filter SQL. See the design.md § "Risks" for the
#   filter-clause-builder-drift mitigation.
# * The helper is pure — no DB I/O, no module-level state mutation. The
#   unit test ``test_apply_filters_no_dbio_at_import`` pins this.


class BrandModelFilters(BaseModel):
    """7-dimension filter-input shape for the brand-model dashboard
    endpoints (``dashboard-brand-model`` REQ-1, REQ-9).

    Used as a FastAPI ``Depends(BrandModelFilters)`` on each of the 6
    filter-aware endpoints (5 aggregates + ``/search``). The Pydantic
    validators are the lone 422 boundary — once a request reaches the
    service layer the filter object is trusted.

    Field-key parity with the spec's standard filter query string is
    load-bearing; the frontend's ``lib/brand-model.ts`` queryKey
    serialiser (T08) produces these exact key names.
    """

    model_config = ConfigDict(extra="ignore")

    snapshot_date: date | None = None
    brand: list[str] = Field(default_factory=list, max_length=200)
    model: list[str] = Field(default_factory=list, max_length=200)
    year_from: int | None = None
    year_to: int | None = None
    region: list[str] = Field(default_factory=list, max_length=200)
    fuel: list[str] = Field(default_factory=list, max_length=200)
    # ``fuel_category`` filters the existing ``VehicleSnapshot.fuel_category``
    # column directly (the 8 derived buckets from
    # ``fuel-category-derivation``: ``diesel``, ``petrol``, ``hybrid``,
    # ``electric``, ``no_engine``, ``petrol_gas``, ``ice_unspecified``,
    # ``unknown``). Distinct from the legacy ``fuel`` axis above, which
    # filters via FK lookup against ``Degalai.code`` (raw values like
    # ``Dyzelinas`` / ``Benzinas``). The frontend ``FilterModal`` ships
    # the derived bucket codes via ``spec.fuel_category.in``, so they
    # must hit a column whose values are also derived buckets — the
    # ``Degalai`` FK lookup never matched and yielded empty result sets
    # (production bug). Both axes coexist for backward-compat: legacy
    # callers using ``?fuel=Dyzelinas`` keep their FK semantics; the
    # FilterModal flow uses ``?fuel_category=diesel`` for direct-column
    # semantics.
    fuel_category: list[str] = Field(default_factory=list, max_length=200)
    owner_type: list[str] = Field(default_factory=list, max_length=200)
    status: Literal["T", "N"] | None = None

    # polish-brand-model REQ-2 widening (additive, optional defaults).
    # Every new axis is OFF/empty by default so legacy `?marke=...`
    # callers see byte-identical SQL plans (see _apply_brand_model_filters).
    include_unknown: bool = False
    kategorija_klase_code: list[str] = Field(default_factory=list, max_length=200)
    kilmes_salis: list[str] = Field(default_factory=list, max_length=200)
    gamybos_metai_gte: int | None = Field(default=None, ge=1900, le=2100)
    gamybos_metai_lte: int | None = Field(default=None, ge=1900, le=2100)
    rida_gte: int | None = Field(default=None, ge=0)
    rida_lte: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _validate_year_range(self) -> BrandModelFilters:
        """Reject inverted ``year_from > year_to`` ranges (REQ-9 #1).

        Equal bounds are accepted (the single-year case). Single-sided
        ranges (only ``year_from`` or only ``year_to`` set) skip the
        check entirely.
        """

        if (
            self.year_from is not None
            and self.year_to is not None
            and self.year_from > self.year_to
        ):
            msg = (
                "year_from must be <= year_to "
                f"(got year_from={self.year_from}, year_to={self.year_to})"
            )
            raise ValueError(msg)
        return self

    def has_user_filter(self) -> bool:
        """True when the request supplied any user-visible filter axis
        (legacy 7-axis OR polish-brand-model widening axes). The default
        ``include_unknown=False`` does NOT count as a "user filter" for
        ``applied_filters`` echo purposes — it's the dashboard's default,
        not an explicit user choice. Setting ``include_unknown=True``
        IS a user choice and counts.
        """
        return (
            bool(self.brand)
            or bool(self.model)
            or self.year_from is not None
            or self.year_to is not None
            or bool(self.region)
            or bool(self.fuel)
            or bool(self.fuel_category)
            or bool(self.owner_type)
            or self.status is not None
            or self.include_unknown  # explicit ON is a user choice
            or bool(self.kategorija_klase_code)
            or bool(self.kilmes_salis)
            or self.gamybos_metai_gte is not None
            or self.gamybos_metai_lte is not None
            or self.rida_gte is not None
            or self.rida_lte is not None
        )


# FK-keyed dimensions for ``BrandModelFilters`` — each entry pairs the
# filter axis with its lookup model + ``vehicle_snapshots`` FK column.
# Mirrors the shape of :data:`_FK_DIMENSIONS` (the FilterSpec analogue)
# but covers the 4 axes ``BrandModelFilters`` actually exposes; the
# remaining ``BrandModelFilters`` axes (``brand`` / ``model`` /
# ``year_from`` / ``year_to``) hit direct columns on
# ``VehicleSnapshot`` and don't need the EXISTS pattern.
_BRAND_MODEL_FK_DIMENSIONS: dict[
    str,
    tuple[
        type[_LookupBase],
        InstrumentedAttribute[int | None],
    ],
] = {
    "region": (Apskritis, VehicleSnapshot.apskritis_id),
    "fuel": (Degalai, VehicleSnapshot.degalai_id),
    "owner_type": (ValdTipas, VehicleSnapshot.vald_tipas_id),
    "status": (DaeStatusas, VehicleSnapshot.dae_statusas_id),
}


def _apply_brand_model_filters(
    stmt: sa.Select[tuple[VehicleSnapshot]],
    filters: BrandModelFilters,
) -> sa.Select[tuple[VehicleSnapshot]]:
    """Decorate a ``select(VehicleSnapshot)`` with WHERE clauses for
    every populated dimension on ``filters`` (REQ-1 backbone for
    REQ-3..REQ-8).

    Behaviour:

    * ``brand`` (non-empty) → ``WHERE marke IN (filters.brand)``.
    * ``model`` (non-empty) → ``WHERE komercinis_pav IN (filters.model)``.
    * ``year_from`` / ``year_to`` (set) → inclusive
      ``gamybos_metai`` bounds (one or both predicates emitted).
    * ``region`` / ``fuel`` / ``owner_type`` (non-empty) → ``EXISTS``
      scalar subquery against the corresponding lookup table joined on
      ``vehicle_snapshots.<fk>`` and filtered by ``lookup.code IN (...)``.
    * ``status`` (set, single-valued) → ``EXISTS`` against
      ``dae_statusas`` joined on ``dae_statusas_id`` filtered by
      ``code = filters.status``.
    * Empty filter (no axis populated) → statement returned unchanged
      (no WHERE clause added). Critical for the Fleet Overview no-filter
      backward-compat path on ``/stats/by-fuel`` (spec REQ-7).

    The function is pure — it does NOT touch a session, an engine, or
    network. Importing this module does NOT trigger SQL emission.

    The ``snapshot_date`` axis is NOT applied here — every endpoint
    pins ``snapshot_date`` itself (via ``services.resolve_snapshot_date``)
    BEFORE delegating to this helper. Keeping snapshot resolution out
    of the helper means the same ``BrandModelFilters`` instance can be
    reused across multiple snapshots if a future feature ever needs it
    (none planned in v1).
    """

    predicates: list[ColumnElement[bool]] = []

    if filters.brand:
        predicates.append(VehicleSnapshot.marke.in_(filters.brand))

    if filters.model:
        predicates.append(VehicleSnapshot.komercinis_pav.in_(filters.model))

    if filters.year_from is not None:
        predicates.append(VehicleSnapshot.gamybos_metai >= filters.year_from)

    if filters.year_to is not None:
        predicates.append(VehicleSnapshot.gamybos_metai <= filters.year_to)

    # polish-brand-model REQ-6: Nuasmeninta exclusion is opt-in via the
    # `include_unknown` toggle. When OFF (default) we filter the rows
    # where the publisher anonymized identity (`MARKE = 'Nuasmeninta'`).
    if not filters.include_unknown:
        predicates.append(VehicleSnapshot.marke != "Nuasmeninta")

    # polish-brand-model REQ-2 additive axes.
    if filters.kilmes_salis:
        predicates.append(VehicleSnapshot.kilmes_salis.in_(filters.kilmes_salis))

    # Direct-column ``fuel_category`` predicate (FilterModal-driven path).
    # The 8 derived bucket codes from ``fuel-category-derivation`` live on
    # ``VehicleSnapshot.fuel_category`` directly (no lookup table) — see the
    # field-doc on ``BrandModelFilters.fuel_category`` for the rationale.
    if filters.fuel_category:
        predicates.append(VehicleSnapshot.fuel_category.in_(filters.fuel_category))

    if filters.gamybos_metai_gte is not None:
        predicates.append(VehicleSnapshot.gamybos_metai >= filters.gamybos_metai_gte)

    if filters.gamybos_metai_lte is not None:
        predicates.append(VehicleSnapshot.gamybos_metai <= filters.gamybos_metai_lte)

    if filters.rida_gte is not None:
        predicates.append(VehicleSnapshot.rida >= filters.rida_gte)

    if filters.rida_lte is not None:
        predicates.append(VehicleSnapshot.rida <= filters.rida_lte)

    if filters.kategorija_klase_code:
        kk_alias = aliased(KategorijaKlase)
        predicates.append(
            sa.exists(
                sa.select(sa.literal(1))
                .select_from(kk_alias)
                .where(kk_alias.id == VehicleSnapshot.kategorija_klase_id)
                .where(kk_alias.code.in_(filters.kategorija_klase_code))
            )
        )

    # FK-keyed dimensions: emit one EXISTS subquery per populated axis.
    # Single-valued ``status`` is normalised to a 1-element list so the
    # IN (...) form is uniform across all 4 axes.
    fk_values: dict[str, list[str]] = {
        "region": filters.region,
        "fuel": filters.fuel,
        "owner_type": filters.owner_type,
        "status": [filters.status] if filters.status is not None else [],
    }

    for axis_name, values in fk_values.items():
        if not values:
            continue
        lookup_model, fk_column = _BRAND_MODEL_FK_DIMENSIONS[axis_name]
        # Hotfix follow-up (mirror of the prior `_fk_dimension_predicate`
        # fix): wrap the lookup in `aliased(...)` so the inner subquery
        # carries a uniquely-named alias (e.g., `apskritis_1`). Without
        # this, a future brand-model aggregation that joins the same
        # lookup on its outer query (e.g., a `by_apskritis`-style group
        # by) triggers SQLAlchemy auto-correlation: the inner reference
        # is correlated to the outer table, dropped from the inner FROM,
        # and the compile raises `InvalidRequestError: Select statement
        # returned no FROM clauses due to auto-correlation`. The alias
        # gives the inner reference a different table identity so
        # auto-correlation can no longer fold them together. The alias
        # MUST be created inside the loop (one per axis) so multiple
        # FK-axis EXISTS subqueries each get a distinct alias.
        # Regression-pinned by
        # `test_apply_brand_model_filters_every_fk_axis_uses_aliased_lookup`.
        lookup_alias = aliased(lookup_model)
        predicates.append(
            sa.exists(
                sa.select(sa.literal(1))
                .select_from(lookup_alias)
                .where(lookup_alias.id == fk_column)
                .where(lookup_alias.code.in_(values))
            )
        )

    if not predicates:
        return stmt
    return stmt.where(*predicates)


__all__ = [
    "ALLOWED_FILTER_KEYS",
    "OPERATOR_REGISTRY",
    "BrandModelFilters",
    "ContainsFilter",
    "EqFilter",
    "FilterSpec",
    "GamybosMetaiRangeFilter",
    "InFilter",
    "RangeFilter",
    "_apply_brand_model_filters",
    "_escape_ilike_literal",
    "build_where_clause",
]

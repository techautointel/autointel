"""Regression suite for polish-brand-model T03/T04 filter widening.

Covers:

* Backward compat: existing legacy ``?marke=BMW`` callers still work.
* New axes are validated by Pydantic (e.g. out-of-range ``gamybos_metai_gte``
  returns 422).
* Default ``include_unknown=False`` excludes ``MARKE='Nuasmeninta'`` rows
  via the ``_apply_brand_model_filters`` helper.
* ``include_unknown=True`` does NOT add the Nuasmeninta-exclusion predicate.
* ``has_user_filter()`` returns False for the bare default (so backward-compat
  ``applied_filters`` echo holds).
"""

from __future__ import annotations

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
    return str(
        stmt.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )


def test_default_filter_excludes_nuasmeninta() -> None:
    """REQ-6: with the default ``include_unknown=False`` the helper
    appends ``WHERE MARKE != 'Nuasmeninta'`` to the SELECT."""
    spec = BrandModelFilters()
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)
    sql = _compile_sql(stmt)
    assert "vehicle_snapshots.marke != 'Nuasmeninta'" in sql


def test_include_unknown_true_drops_nuasmeninta_predicate() -> None:
    """REQ-6: ``include_unknown=True`` opts into the raw row set —
    no Nuasmeninta-exclusion predicate emitted."""
    spec = BrandModelFilters(include_unknown=True)
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)
    sql = _compile_sql(stmt)
    assert "Nuasmeninta" not in sql


def test_legacy_marke_axis_still_round_trips() -> None:
    """Backward-compat: a request supplying only the legacy ``brand``
    axis still composes correctly. The axis-key name remains
    ``brand`` (not ``marke``); ``?marke=`` callers remain compatible
    via the route-layer query-param resolver."""
    spec = BrandModelFilters(brand=["BMW"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)
    sql = _compile_sql(stmt)
    # Both predicates emitted: brand IN AND Nuasmeninta-exclusion.
    assert "vehicle_snapshots.marke IN ('BMW')" in sql
    assert "vehicle_snapshots.marke != 'Nuasmeninta'" in sql


def test_new_axes_compose_with_legacy_axes() -> None:
    """REQ-2: new axes AND-compose with legacy axes."""
    spec = BrandModelFilters(
        brand=["BMW"],
        gamybos_metai_gte=2010,
        gamybos_metai_lte=2020,
        kilmes_salis=["DEU"],
        rida_gte=10000,
        rida_lte=200000,
    )
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)
    sql = _compile_sql(stmt)
    assert "vehicle_snapshots.marke IN ('BMW')" in sql
    assert "vehicle_snapshots.gamybos_metai >= 2010" in sql
    assert "vehicle_snapshots.gamybos_metai <= 2020" in sql
    assert "vehicle_snapshots.kilmes_salis IN ('DEU')" in sql
    assert "vehicle_snapshots.rida >= 10000" in sql
    assert "vehicle_snapshots.rida <= 200000" in sql


def test_kategorija_klase_code_emits_exists_subquery() -> None:
    """REQ-2: ``kategorija_klase_code`` is FK-keyed → emits an EXISTS
    subquery against the lookup table."""
    spec = BrandModelFilters(kategorija_klase_code=["M1", "N1"])
    stmt = _apply_brand_model_filters(sa.select(VehicleSnapshot), spec)
    sql = _compile_sql(stmt)
    assert "EXISTS" in sql
    assert "kategorija_klase" in sql.lower()


def test_gamybos_metai_gte_below_1900_raises_422() -> None:
    """REQ-2 (and REQ-9 422 boundary): ``gamybos_metai_gte=1899`` is
    outside the allowed range and raises ``ValidationError``."""
    with pytest.raises(ValidationError):
        BrandModelFilters(gamybos_metai_gte=1899)


def test_rida_gte_negative_raises_422() -> None:
    """REQ-2: ``rida_gte`` is non-negative; ``-1`` raises ValidationError."""
    with pytest.raises(ValidationError):
        BrandModelFilters(rida_gte=-1)


def test_has_user_filter_false_for_bare_default() -> None:
    """Backward-compat: a bare ``BrandModelFilters()`` object has no
    user-visible filter axis populated, so the route layer's
    ``applied_filters`` echo is OMITTED (REQ-7)."""
    spec = BrandModelFilters()
    assert spec.has_user_filter() is False


def test_has_user_filter_true_when_include_unknown_on() -> None:
    """``include_unknown=True`` is an explicit user toggle and counts
    as a user filter; the echo IS surfaced."""
    spec = BrandModelFilters(include_unknown=True)
    assert spec.has_user_filter() is True


def test_has_user_filter_true_when_legacy_axis_populated() -> None:
    spec = BrandModelFilters(brand=["BMW"])
    assert spec.has_user_filter() is True

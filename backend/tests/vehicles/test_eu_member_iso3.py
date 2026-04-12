"""Drift-detection unit tests for the import-origins constants (T02).

These tests pin two module-level constants in
``backend/app/modules/vehicles/services.py`` that the rest of the
``dashboard-import-origins`` feature builds on:

- ``EU_MEMBER_ISO3`` — the 26-member ISO-3166 alpha-3 set used by the
  bloc-CASE in REQ-6 (``stats_origin_bloc_breakdown``). LTU is excluded
  because it's the ``Domestic`` bucket, not the ``EU`` bucket.
- The 5 top-N caps used by REQ-1 / REQ-2 / REQ-3 / REQ-4 / REQ-5
  (``TOP_N_ORIGIN_BAR``, ``TOP_N_ORIGIN_HEATMAP``, ``TOP_N_ORIGIN_AREA``,
  ``TOP_N_BRAND``) plus the 20-year window cap for REQ-2
  (``ORIGIN_BY_YEAR_WINDOW``).

All values are spec-frozen — any drift trips the gate and forces a
spec/refine cycle.
"""

from __future__ import annotations

from app.modules.vehicles.services import (
    EU_MEMBER_ISO3,
    ORIGIN_BY_YEAR_WINDOW,
    TOP_N_BRAND,
    TOP_N_ORIGIN_AREA,
    TOP_N_ORIGIN_BAR,
    TOP_N_ORIGIN_HEATMAP,
)


def test_eu_member_iso3_size() -> None:
    assert len(EU_MEMBER_ISO3) == 26


def test_eu_member_iso3_excludes_lithuania() -> None:
    assert "LTU" not in EU_MEMBER_ISO3


def test_eu_member_iso3_exact_set() -> None:
    # Literal-on-left to satisfy ruff SIM300 (Yoda) — matches the
    # project pattern used by ``URBAN_MUNICIPALITIES`` in
    # ``test_regional.py``.
    canonical = frozenset(
        {
            "AUT",
            "BEL",
            "BGR",
            "HRV",
            "CYP",
            "CZE",
            "DNK",
            "EST",
            "FIN",
            "FRA",
            "DEU",
            "GRC",
            "HUN",
            "IRL",
            "ITA",
            "LVA",
            "LUX",
            "MLT",
            "NLD",
            "POL",
            "PRT",
            "ROU",
            "SVK",
            "SVN",
            "ESP",
            "SWE",
        }
    )
    assert canonical == EU_MEMBER_ISO3


def test_top_n_origin_bar() -> None:
    assert TOP_N_ORIGIN_BAR == 15


def test_top_n_origin_heatmap() -> None:
    assert TOP_N_ORIGIN_HEATMAP == 10


def test_top_n_origin_area() -> None:
    assert TOP_N_ORIGIN_AREA == 5


def test_top_n_brand() -> None:
    assert TOP_N_BRAND == 10


def test_origin_by_year_window() -> None:
    assert ORIGIN_BY_YEAR_WINDOW == 20

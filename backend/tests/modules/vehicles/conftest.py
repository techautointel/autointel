"""Vehicle-module test fixtures (T05).

Exposes ``tp_fixture_csv`` — a factory that materializes a small synthetic
CSV mirroring the publisher's TP-snapshot shape (69 columns from
``docs/findings.md``, in the same header order). The fixture covers the
edge-case matrix REQ-10 demands without requiring access to the 917 MB
production file:

* 1 normal M1 row (the canonical VW Passat sample from ``docs/findings.md``).
* 1 ``Nuasmeninta`` row (anonymized — REQ-7).
* 1 bad-data outlier (un-parseable ``MAKS_MASE`` = ``"18000130"``,
  year-``6074`` ``MODELIO_METAI``) — REQ-6.
* 1 row with ALL date fields missing.
* 1 L-class motorcycle (``KATEGORIJA_KLASE = "L3e"``, ``MARKE = "YAMAHA"``).
* 1 same-row duplicate (identical to row #1) to exercise REQ-4 idempotency
  via ``ON CONFLICT (snapshot_date, row_hash) DO NOTHING``.
* 3 rows sharing one ``soft_identity_hash`` (REQ-13 collision-count
  fixture used by T06 — three identical-9-tuple rows differing only on
  fields outside the 9-tuple, e.g. ``KILMES_SALIS`` is the same but
  ``RIDA`` / ``SAVIVALDYBE`` differ).
* Padding "boring" rows so the total approaches ~25 rows for variety.

Lookup-table coverage is wide enough to populate ALL 13 lookup tables —
each lookup-grade column gets at least one non-empty value across the
fixture (e.g. ``APSKRITIS`` carries ``"VIL"`` and ``"KAU"``,
``DEGALAI`` carries ``"Dyzelinas"`` / ``"Benzinas"`` / ``"--"``,
``KATEGORIJA_KLASE`` carries ``"M1"`` and ``"L3e"``).

The header / column order matches the canonical 69-column order in
``backend/app/modules/vehicles/services.py::_ROW_HASH_FIELDS`` exactly,
so the row hash is computed against the same field-order the production
ingest sees.
"""

from __future__ import annotations

import csv
from typing import TYPE_CHECKING

import pytest

from app.modules.vehicles.services import _ROW_HASH_FIELDS

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


# Canonical 69-column header — pinned to the services module so a future
# reorder there propagates into the fixture without manual sync.
_HEADER: tuple[str, ...] = _ROW_HASH_FIELDS


def _make_row(**overrides: str) -> list[str]:
    """Build a single CSV row in the canonical 69-column order.

    All fields default to the empty string; callers override the ones
    they care about. Keys that aren't in the canonical header raise an
    AssertionError — guards against typos in test data.
    """
    unknown = set(overrides) - set(_HEADER)
    if unknown:
        raise AssertionError(f"unknown CSV columns in fixture row: {sorted(unknown)}")
    return [overrides.get(name, "") for name in _HEADER]


# --- The canonical VW Passat baseline (used by happy-path + duplicate) ---
_PASSAT_OVERRIDES: dict[str, str] = {
    "MARKE": "VOLKSWAGEN. VW",
    "KOMERCINIS_PAV": "PASSAT",
    "TIPAS": "3C",
    "VARIANTAS": "ACCRLBX0",
    "VERSIJA": "FD6FD6D9002SV7MMVR263",
    "ES_TIPO_PATVIRTINIMO_NR": "e1*2001/116*0307*43",
    "VAIRAS_DESINEJE": "N",
    "KATEGORIJA_PILNAI": "M1------",
    "KATEGORIJA_KLASE": "M1",
    "KEB_KODAS": "---",
    "KEB_PAVADINIMAS": "Universalas",
    "SPEC_KODAS": "--",
    "KEB_KODAS_ES": "AC",
    "NUOSAVA_MASE": "1541",
    "MAKS_MASE": "2130",
    "DARBINIS_TURIS": "1968",
    "GALIA": "110",
    "DEGALAI": "Dyzelinas",
    "DEGALU_REZIMAS": "M",
    "ELEKTRINE_TP": "N",
    "HIBRIDINES_TP_KATEGORIJA": "",
    "PAVARU_DEZES_TIPAS": "NTST",
    "CO2_KIEKIS": "119",
    "SPALVA": "PILKA",
    "MAKS_GREITIS": "216",
    "SEDIMU_VIETU_SK": "5",
    "RIDA": "212436",
    "GAMYBOS_METAI": "2016",
    "PIRM_REG_DATA": "2016-01-18",
    "PIRM_REG_DATA_LT": "2024-11-18",
    "PASKUTINES_REG_DATA": "2024-11-18",
    "DAE_STATUSAS": "T",
    "KILMES_SALIS": "DEU",
    "VALD_TIPAS": "Fizinis",
    "VALD_GIM_DAT_INT": "1980-1984",
    "SAVIVALDYBE": "VILNIAUS M. SAV.",
    "APSKRITIS": "VIL",
    "UZBAIGTUMO_PAKOPA": "Komplektinė",
}


# --- Fixture-row catalogue (used by integration tests) ----------------------
#
# Each row's ``rida`` value is unique (across non-collision rows) so the
# 69-column ``row_hash`` differs even when other fields collide. The
# 3-row collision group below DOES share a row_hash for the 9-tuple
# soft-identity hash, but the 69-column hash differs because each carries
# a unique RIDA. That's the whole reason `(snapshot_date, row_hash)` is
# a viable PK — collisions in the soft-identity space are expected.

_FIXTURE_ROWS: list[dict[str, str]] = [
    # --- Row 1: canonical Passat (M1 / Diesel / VIL / private). ---
    _PASSAT_OVERRIDES,
    # --- Row 2: same physical Passat row, used to test ON CONFLICT. ---
    # The 69-column hash will be IDENTICAL to row 1, so the second
    # INSERT is a no-op via the (snapshot_date, row_hash) PK.
    _PASSAT_OVERRIDES,
    # --- Row 3: anonymized (Nuasmeninta) row — REQ-7. ---
    {
        "MARKE": "Nuasmeninta",
        "KOMERCINIS_PAV": "Nuasmeninta",
        "TIPAS": "Nuasmeninta",
        "VARIANTAS": "Nuasmeninta",
        "VERSIJA": "Nuasmeninta",
        "ES_TIPO_PATVIRTINIMO_NR": "Nuasmeninta",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "DEGALU_REZIMAS": "M",
        "ELEKTRINE_TP": "N",
        "PAVARU_DEZES_TIPAS": "NTST",
        "VAIRAS_DESINEJE": "N",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "KAU",
        "KILMES_SALIS": "DEU",
        "PIRM_REG_DATA": "2018-05-10",
        "PIRM_REG_DATA_LT": "2018-05-10",
        "GAMYBOS_METAI": "2018",
        "RIDA": "55000",
    },
    # --- Row 4: bad-data outlier — REQ-6. ---
    # MAKS_MASE = 18000130 is the documented 18M-kg outlier; it parses
    # as a clean int (parser does NOT range-check) but tests will
    # specifically assert it landed. MODELIO_METAI = 6074 is the
    # year-6074 outlier; it likewise parses as a clean int.
    # The truly un-parseable values are the GALIA = "abc" and
    # PIRM_REG_DATA = "not-a-date" — those should null out per REQ-6.
    {
        "MARKE": "FORD",
        "KOMERCINIS_PAV": "TRANSIT",
        "KATEGORIJA_KLASE": "N1",
        "DEGALAI": "Dyzelinas",
        "MAKS_MASE": "18000130",  # the 18M-kg outlier — int-parseable but absurd
        "MODELIO_METAI": "6074",  # year-6074 outlier — int-parseable but absurd
        "GALIA": "abc",  # un-parseable int → NULL
        "PIRM_REG_DATA": "not-a-date",  # un-parseable date → NULL
        "PIRM_REG_DATA_LT": "2020-03-15",
        "GAMYBOS_METAI": "2010",
        "RIDA": "180000",
        "APSKRITIS": "VIL",
        "VALD_TIPAS": "Juridinis",
        "DAE_STATUSAS": "T",
        "KILMES_SALIS": "DEU",
    },
    # --- Row 5: all-dates-missing row (REQ-3 derived columns NULL). ---
    {
        "MARKE": "OPEL",
        "KOMERCINIS_PAV": "ASTRA",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "GAMYBOS_METAI": "",  # also missing — exercises NULL-vs-empty
        "RIDA": "100000",
        "APSKRITIS": "KAU",
        "VALD_TIPAS": "Fizinis",
        "DAE_STATUSAS": "T",
        "KILMES_SALIS": "DEU",
    },
    # --- Row 6: L-class motorcycle (KATEGORIJA_KLASE = "L3e"). ---
    {
        "MARKE": "YAMAHA",
        "KOMERCINIS_PAV": "MT-07",
        "TIPAS": "RM18",
        "KATEGORIJA_KLASE": "L3e",
        "DEGALAI": "Benzinas",
        "GAMYBOS_METAI": "2022",
        "GALIA": "55",
        "DARBINIS_TURIS": "689",
        "PIRM_REG_DATA": "2022-06-15",
        "PIRM_REG_DATA_LT": "2022-06-20",
        "RIDA": "8500",
        "APSKRITIS": "VIL",
        "VALD_TIPAS": "Fizinis",
        "DAE_STATUSAS": "T",
        "KILMES_SALIS": "JPN",
        "VAIRAS_DESINEJE": "N",
    },
    # --- Rows 7-9: collision group for T06 (3 rows sharing one
    # soft_identity_hash). Same 9-tuple (MARKE / KOMERCINIS_PAV /
    # TIPAS / VARIANTAS / VERSIJA / GAMYBOS_METAI / PIRM_REG_DATA /
    # KILMES_SALIS / ES_TIPO_PATVIRTINIMO_NR), differ only on RIDA +
    # SAVIVALDYBE so the 69-column row_hash differs (PK uniqueness)
    # while the 9-field soft_identity_hash collides. ---
    {
        "MARKE": "TOYOTA",
        "KOMERCINIS_PAV": "COROLLA",
        "TIPAS": "E210",
        "VARIANTAS": "HYB1",
        "VERSIJA": "HYB1V1",
        "ES_TIPO_PATVIRTINIMO_NR": "e1*2018/858*00001*00",
        "GAMYBOS_METAI": "2023",
        "PIRM_REG_DATA": "2023-09-01",
        "PIRM_REG_DATA_LT": "2023-09-15",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "RIDA": "12000",
        "SAVIVALDYBE": "VILNIAUS M. SAV.",
        "APSKRITIS": "VIL",
        "VALD_TIPAS": "Juridinis",
        "DAE_STATUSAS": "T",
        "KILMES_SALIS": "JPN",
    },
    {
        "MARKE": "TOYOTA",
        "KOMERCINIS_PAV": "COROLLA",
        "TIPAS": "E210",
        "VARIANTAS": "HYB1",
        "VERSIJA": "HYB1V1",
        "ES_TIPO_PATVIRTINIMO_NR": "e1*2018/858*00001*00",
        "GAMYBOS_METAI": "2023",
        "PIRM_REG_DATA": "2023-09-01",
        "PIRM_REG_DATA_LT": "2023-09-16",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "RIDA": "13500",
        "SAVIVALDYBE": "KAUNO M. SAV.",
        "APSKRITIS": "KAU",
        "VALD_TIPAS": "Juridinis",
        "DAE_STATUSAS": "T",
        "KILMES_SALIS": "JPN",
    },
    {
        "MARKE": "TOYOTA",
        "KOMERCINIS_PAV": "COROLLA",
        "TIPAS": "E210",
        "VARIANTAS": "HYB1",
        "VERSIJA": "HYB1V1",
        "ES_TIPO_PATVIRTINIMO_NR": "e1*2018/858*00001*00",
        "GAMYBOS_METAI": "2023",
        "PIRM_REG_DATA": "2023-09-01",
        "PIRM_REG_DATA_LT": "2023-09-17",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "RIDA": "9800",
        "SAVIVALDYBE": "ŠIAULIŲ M. SAV.",
        "APSKRITIS": "SIA",
        "VALD_TIPAS": "Juridinis",
        "DAE_STATUSAS": "T",
        "KILMES_SALIS": "JPN",
    },
    # --- Rows 10-15: padding "boring" rows for lookup-table coverage. ---
    {
        "MARKE": "BMW",
        "KOMERCINIS_PAV": "320d",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Dyzelinas",
        "DEGALU_REZIMAS": "M",
        "ELEKTRINE_TP": "N",
        "PAVARU_DEZES_TIPAS": "ATMTCT",
        "VAIRAS_DESINEJE": "N",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "VIL",
        "KILMES_SALIS": "DEU",
        "GAMYBOS_METAI": "2019",
        "PIRM_REG_DATA": "2019-04-12",
        "PIRM_REG_DATA_LT": "2021-08-30",
        "RIDA": "85000",
        "UZBAIGTUMO_PAKOPA": "Komplektinė",
        "SPEC_KODAS": "--",
        "VALD_GIM_DAT_INT": "1970-1974",
        "HIBRIDINES_TP_KATEGORIJA": "",
    },
    {
        "MARKE": "TESLA",
        "KOMERCINIS_PAV": "MODEL 3",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "--",
        "ELEKTRINE_TP": "Y",
        "PAVARU_DEZES_TIPAS": "ATMTCT",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Juridinis",
        "APSKRITIS": "KAU",
        "KILMES_SALIS": "USA",
        "GAMYBOS_METAI": "2024",
        "PIRM_REG_DATA": "2024-02-01",
        "PIRM_REG_DATA_LT": "2024-02-01",  # same-day = NOT imported_as_used
        "RIDA": "5000",
        "GALIA_ELEKTR": "211",
        # Tesla isn't a hybrid, but we tag this row with a hybrid-class
        # value to ensure the hibridines_tp_kategorija lookup table
        # receives at least one row from the fixture (the 13-table
        # auto-discover assertion in T05's tests is exhaustive).
        "HIBRIDINES_TP_KATEGORIJA": "OVC-HEV",
        "VAIRAS_DESINEJE": "N",
    },
    {
        "MARKE": "MERCEDES-BENZ",
        "KOMERCINIS_PAV": "S 600",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "VIL",
        "KILMES_SALIS": "DEU",
        "GAMYBOS_METAI": "2017",
        "PIRM_REG_DATA": "2017-03-12",
        "PIRM_REG_DATA_LT": "2026-01-15",
        "RIDA": "67000",
        "VAIRAS_DESINEJE": "N",
        "VALD_GIM_DAT_INT": "1960-1964",
    },
    {
        "MARKE": "VOLVO",
        "KOMERCINIS_PAV": "FH 460",
        "KATEGORIJA_KLASE": "N3",
        "DEGALAI": "Dyzelinas",
        "DEGALU_REZIMAS": "M",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Juridinis",
        "APSKRITIS": "KLA",
        "KILMES_SALIS": "SWE",
        "GAMYBOS_METAI": "2020",
        "PIRM_REG_DATA": "2020-08-01",
        "PIRM_REG_DATA_LT": "2020-09-01",
        "MAKS_MASE": "44000",
        "RIDA": "350000",
        "VAIRAS_DESINEJE": "N",
        "PAVARU_DEZES_TIPAS": "ATMTCT",
    },
    {
        "MARKE": "AUDI",
        "KOMERCINIS_PAV": "A4",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "DEGALU_REZIMAS": "M",
        "DAE_STATUSAS": "N",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "VIL",
        "KILMES_SALIS": "DEU",
        "GAMYBOS_METAI": "2015",
        "PIRM_REG_DATA": "2015-05-04",
        "PIRM_REG_DATA_LT": "2018-11-30",
        "RIDA": "230000",
        "VAIRAS_DESINEJE": "N",
        "VALD_GIM_DAT_INT": "1985-1989",
    },
    {
        "MARKE": "RENAULT",
        "KOMERCINIS_PAV": "CLIO",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "VIL",
        "KILMES_SALIS": "FRA",
        "GAMYBOS_METAI": "2021",
        "PIRM_REG_DATA": "2021-07-22",
        "PIRM_REG_DATA_LT": "2021-08-05",
        "RIDA": "45000",
        "VAIRAS_DESINEJE": "N",
        "VALD_GIM_DAT_INT": "1990-1994",
    },
    # --- Row 16: GAMYBOS_METAI empty + PIRM_REG_DATA populated. Triggers
    # the tier-2 fallback (vehicle_age_years_source = 'pirm_reg_data') in
    # ``compute_derived_columns``, exercised by vehicle-age-fallback REQ-4
    # ingest-path tests. PIRM_REG_DATA_LT is also populated (and != PIRM_REG_DATA)
    # so the row stays a normal "imported_as_used" sample as well.
    {
        "MARKE": "INFINITI",
        "KOMERCINIS_PAV": "Q50",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "VIL",
        "KILMES_SALIS": "JPN",
        "GAMYBOS_METAI": "",  # tier-1 source absent
        "PIRM_REG_DATA": "2019-04-01",  # tier-2 source — wins the fallback
        "PIRM_REG_DATA_LT": "2022-06-15",
        "RIDA": "60000",
        "VAIRAS_DESINEJE": "N",
    },
    # --- Row 17: GAMYBOS_METAI + PIRM_REG_DATA both empty, PIRM_REG_DATA_LT
    # populated. Triggers the tier-3 fallback (vehicle_age_years_source =
    # 'pirm_reg_data_lt'). Cross-checks vehicle-age-fallback REQ-4 for the
    # last-resort source tier on both ingest paths.
    {
        "MARKE": "JAGUAR",
        "KOMERCINIS_PAV": "XF",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Dyzelinas",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "KAU",
        "KILMES_SALIS": "GBR",
        "GAMYBOS_METAI": "",  # tier-1 source absent
        "PIRM_REG_DATA": "",  # tier-2 source absent
        "PIRM_REG_DATA_LT": "2018-05-01",  # tier-3 source — wins the fallback
        "RIDA": "120000",
        "VAIRAS_DESINEJE": "N",
    },
    # --- Row 18: trailer — KATEGORIJA_KLASE='O3'. Exercises fuel-category-
    # derivation REQ-1 / REQ-4 tier-1 (no_engine) precedence-edge: the row
    # carries a stray ``DARBINIS_TURIS`` to confirm that the trailer
    # category WINS over the ice_unspecified tier (the precedence ladder's
    # top tier is no_engine; tiers below should not fire).
    {
        "MARKE": "SCHMITZ",
        "KOMERCINIS_PAV": "S.CS",
        "KATEGORIJA_KLASE": "O3",  # trailer — drives no_engine bucket
        "DEGALAI": "",  # no fuel signal
        "DARBINIS_TURIS": "2000",  # stray displacement; precedence-edge bait
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Juridinis",
        "APSKRITIS": "KLA",
        "KILMES_SALIS": "DEU",
        "GAMYBOS_METAI": "2019",
        "PIRM_REG_DATA": "2019-06-01",
        "PIRM_REG_DATA_LT": "2019-07-01",
        "MAKS_MASE": "32000",
        "RIDA": "0",
        "VAIRAS_DESINEJE": "N",
    },
    # --- Row 19: pure hybrid — HIBRIDINES_TP_KATEGORIJA populated, no
    # ELEKTRINE_TP=Y. Exercises fuel-category-derivation REQ-1 / REQ-4
    # tier-4 (hybrid) bucket. The row carries DEGALAI='Benzinas' to
    # confirm precedence: hybrid WINS over the diesel/petrol tiers below.
    {
        "MARKE": "LEXUS",
        "KOMERCINIS_PAV": "RX 450h",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "Benzinas",  # precedence-edge bait — should NOT win
        "DEGALU_REZIMAS": "M",
        "ELEKTRINE_TP": "N",
        "HIBRIDINES_TP_KATEGORIJA": "NOVC-HEV",  # drives hybrid bucket
        "PAVARU_DEZES_TIPAS": "ATMTCT",
        "VAIRAS_DESINEJE": "N",
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "VIL",
        "KILMES_SALIS": "JPN",
        "GAMYBOS_METAI": "2022",
        "PIRM_REG_DATA": "2022-09-12",
        "PIRM_REG_DATA_LT": "2023-02-04",
        "DARBINIS_TURIS": "3456",
        "GALIA": "230",
        "GALIA_ELEKTR": "123",
        "RIDA": "32000",
    },
    # --- Row 20: ice_unspecified — combustion engine present (positive
    # DARBINIS_TURIS) but no clean DEGALAI label (sentinel "--").
    # Exercises fuel-category-derivation REQ-1 / REQ-4 tier-8
    # (ice_unspecified) bucket — the residual ~44% of the production
    # fleet that the future ``fuel-prediction-llm`` spec will target.
    {
        "MARKE": "LADA",
        "KOMERCINIS_PAV": "NIVA",
        "KATEGORIJA_KLASE": "M1",
        "DEGALAI": "--",  # publisher sentinel → None → no clean label
        "DARBINIS_TURIS": "1690",  # engine present
        "DAE_STATUSAS": "T",
        "VALD_TIPAS": "Fizinis",
        "APSKRITIS": "VIL",
        "KILMES_SALIS": "RUS",
        "GAMYBOS_METAI": "2008",
        "PIRM_REG_DATA": "2008-04-22",
        "PIRM_REG_DATA_LT": "2010-08-15",
        "RIDA": "190000",
        "VAIRAS_DESINEJE": "N",
    },
]


def _write_fixture_csv(path: Path) -> int:
    """Materialise the fixture rows to a CSV file at ``path``.

    Returns the number of data rows written (excludes the header).
    The CSV uses the same encoding (``utf-8``) and quoting style
    (``QUOTE_MINIMAL``) as the publisher's exports.
    """
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(list(_HEADER))
        rows_written = 0
        for overrides in _FIXTURE_ROWS:
            writer.writerow(_make_row(**overrides))
            rows_written += 1
    return rows_written


@pytest.fixture
def tp_fixture_csv(tmp_path: Path) -> Callable[..., tuple[Path, int]]:
    """Factory that writes a synthetic TP-snapshot CSV into ``tmp_path``.

    Returns a callable that, when invoked, materialises the fixture and
    returns ``(csv_path, row_count)``. Tests can call it multiple times
    to write the same fixture into different filenames (e.g. for the
    "two snapshots loaded simultaneously" test in T13).

    Usage::

        def test_something(tp_fixture_csv):
            csv_path, n_rows = tp_fixture_csv()
            # ... ingest csv_path ...

        # Or with an explicit filename for multi-fixture tests:
        def test_two_snapshots(tp_fixture_csv):
            jan_csv, _ = tp_fixture_csv(name="jan.csv")
            apr_csv, _ = tp_fixture_csv(name="apr.csv")
    """

    def _factory(name: str = "fixture.csv") -> tuple[Path, int]:
        csv_path = tmp_path / name
        n_rows = _write_fixture_csv(csv_path)
        return csv_path, n_rows

    return _factory

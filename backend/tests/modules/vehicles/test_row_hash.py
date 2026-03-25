"""T04 — unit tests for ``compute_row_hash`` (REQ-3).

The 69-column row hash is the snapshot-level uniqueness invariant
(combined with ``snapshot_date``) and the deduplication key for
idempotent re-ingest (REQ-4: ``ON CONFLICT (snapshot_date, row_hash) DO
NOTHING``). It MUST:

* Be SHA-256 raw (32 bytes), returned as ``bytes``.
* Cover all 69 source columns in ``docs/findings.md`` order.
* Use the same ``\\x00`` separator + ``\\x01`` NULL sentinel scheme as
  ``compute_soft_identity_hash`` so empty-string and NULL/missing
  values are distinguishable.
* Be order-independent on the input dict (the canonical 69-column order
  is fixed in code, NOT inherited from the input mapping's iteration
  order).
* Be deterministic across processes / Python invocations.
* NOT depend on ``snapshot_date`` (snapshot_date is a separate PK
  column, not part of the row payload).

If ANY of the 69 columns is missing from the composition, a single
column drift in the publisher's CSV would silently collide with
unrelated rows — every cross-snapshot dedup invariant would break.
Parametrized tests guard each of the 69 columns explicitly.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.modules.vehicles.services import compute_row_hash

# The 69 source columns in the order they appear in ``docs/findings.md``.
# This is the LOAD-BEARING canonical order; ``compute_row_hash`` MUST iterate
# the row dict in this exact order so re-runs of the same CSV produce the
# same bytes.
_SOURCE_COLUMNS_ORDERED: tuple[str, ...] = (
    "MARKE",
    "KOMERCINIS_PAV",
    "GAMINTOJO_PAV",
    "GAMINTOJO_PAV_BAZ",
    "TIPAS",
    "VARIANTAS",
    "VERSIJA",
    "ES_TIPO_PATVIRTINIMO_NR",
    "NAC_TIPO_PATVIRTINIMO_NR",
    "INDIVIDUAL_PATVIRTINIMO_NR",
    "INTERPOLIACIJA",
    "UZBAIGTUMO_PAKOPA",
    "VAIRAS_DESINEJE",
    "KATEGORIJA_PILNAI",
    "KATEGORIJA_KLASE",
    "KEB_KODAS",
    "KEB_PAVADINIMAS",
    "SPEC_KODAS",
    "SPEC_PAVADINIMAS",
    "KEB_KODAS_ES",
    "NUOSAVA_MASE",
    "NUOSAVA_MASE_BAZ",
    "MAKS_MASE",
    "MAKS_MASE_F2",
    "MAKS_MASE_F5",
    "BANDOMOJI_MASE",
    "DARBINIS_TURIS",
    "GALIA",
    "SUKIU_SK",
    "GALIA_ELEKTR",
    "DEGALAI",
    "DEGALU_REZIMAS",
    "ELEKTRINE_TP",
    "HIBRIDINES_TP_KATEGORIJA",
    "PAVARU_DEZES_TIPAS",
    "CO2_KIEKIS",
    "CO2_KIEKIS_WLTP",
    "EKO_NAUJOVES_KODAS",
    "CO2_SUMAZEJIMAS_NEDC",
    "CO2_SUMAZEJIMAS_WLTP",
    "ELEKTR_ENERG_SANAUD_NEDC",
    "ELEKTR_ENERG_SANAUD_WLTP_E",
    "ELEKTR_ENERG_SANAUD_WLTP_H",
    "ELEKTRINE_RIDA_NEDC",
    "ELEKTRINE_RIDA_WLTP_E",
    "ELEKTRINE_RIDA_WLTP_H",
    "TERSALU_LYGIS",
    "TERSALU_NORM_AKTO_NR",
    "RATU_BAZE",
    "TV_PLOTIS1",
    "TV_PLOTIS2",
    "SPALVA",
    "GALIOS_MASES_SANT",
    "MAKS_GREITIS",
    "SEDIMU_VIETU_SK",
    "STOVIMU_VIETU_SK",
    "GAMYBOS_METAI",
    "MODELIO_METAI",
    "RIDA",
    "PIRM_REG_DATA",
    "PIRM_REG_DATA_LT",
    "GALIOJIMO_LAIK",
    "PASKUTINES_REG_DATA",
    "DAE_STATUSAS",
    "KILMES_SALIS",
    "VALD_TIPAS",
    "VALD_GIM_DAT_INT",
    "SAVIVALDYBE",
    "APSKRITIS",
)


def _vw_passat_baseline() -> dict[str, object]:
    """The 69-column VW Passat sample row from ``docs/findings.md``.

    Built from the sample-record CSV literal in ``docs/findings.md``.
    Every column has a value (the publisher emits empty strings for
    "no value"; we mirror that — empty string is distinguishable from
    NULL via the ``\\x01`` sentinel).
    """

    return {
        "MARKE": "VOLKSWAGEN. VW",
        "KOMERCINIS_PAV": "PASSAT",
        "GAMINTOJO_PAV": "",
        "GAMINTOJO_PAV_BAZ": "",
        "TIPAS": "3C",
        "VARIANTAS": "ACCRLBX0",
        "VERSIJA": "FD6FD6D9002SV7MMVR263",
        "ES_TIPO_PATVIRTINIMO_NR": "e1*2001/116*0307*43",
        "NAC_TIPO_PATVIRTINIMO_NR": "",
        "INDIVIDUAL_PATVIRTINIMO_NR": "",
        "INTERPOLIACIJA": "",
        "UZBAIGTUMO_PAKOPA": "",
        "VAIRAS_DESINEJE": "N",
        "KATEGORIJA_PILNAI": "M1------",
        "KATEGORIJA_KLASE": "M1",
        "KEB_KODAS": "---",
        "KEB_PAVADINIMAS": "Universalas",
        "SPEC_KODAS": "--",
        "SPEC_PAVADINIMAS": "",
        "KEB_KODAS_ES": "AC",
        "NUOSAVA_MASE": "1541",
        "NUOSAVA_MASE_BAZ": "",
        "MAKS_MASE": "2130",
        "MAKS_MASE_F2": "",
        "MAKS_MASE_F5": "",
        "BANDOMOJI_MASE": "",
        "DARBINIS_TURIS": "1968",
        "GALIA": "110",
        "SUKIU_SK": "",
        "GALIA_ELEKTR": "",
        "DEGALAI": "--",
        "DEGALU_REZIMAS": "N",
        "ELEKTRINE_TP": "N",
        "HIBRIDINES_TP_KATEGORIJA": "",
        "PAVARU_DEZES_TIPAS": "NTST",
        "CO2_KIEKIS": "119",
        "CO2_KIEKIS_WLTP": "",
        "EKO_NAUJOVES_KODAS": "",
        "CO2_SUMAZEJIMAS_NEDC": "",
        "CO2_SUMAZEJIMAS_WLTP": "",
        "ELEKTR_ENERG_SANAUD_NEDC": "",
        "ELEKTR_ENERG_SANAUD_WLTP_E": "",
        "ELEKTR_ENERG_SANAUD_WLTP_H": "",
        "ELEKTRINE_RIDA_NEDC": "",
        "ELEKTRINE_RIDA_WLTP_E": "",
        "ELEKTRINE_RIDA_WLTP_H": "",
        "TERSALU_LYGIS": "",
        "TERSALU_NORM_AKTO_NR": "",
        "RATU_BAZE": "",
        "TV_PLOTIS1": "",
        "TV_PLOTIS2": "",
        "SPALVA": "PILKA",
        "GALIOS_MASES_SANT": "",
        "MAKS_GREITIS": "216",
        "SEDIMU_VIETU_SK": "5",
        "STOVIMU_VIETU_SK": "",
        "GAMYBOS_METAI": "",
        "MODELIO_METAI": "",
        "RIDA": "212436",
        "PIRM_REG_DATA": "2016-01-18",
        "PIRM_REG_DATA_LT": "2024-11-18",
        "GALIOJIMO_LAIK": "",
        "PASKUTINES_REG_DATA": "2024-11-18",
        "DAE_STATUSAS": "T",
        "KILMES_SALIS": "DEU",
        "VALD_TIPAS": "Fizinis",
        "VALD_GIM_DAT_INT": "1980-1984",
        "SAVIVALDYBE": "VILNIAUS M. SAV.",
        "APSKRITIS": "VIL",
    }


def test_baseline_covers_all_69_columns() -> None:
    """Test-setup invariant: the baseline fixture has all 69 columns."""

    baseline = _vw_passat_baseline()

    assert set(baseline.keys()) == set(_SOURCE_COLUMNS_ORDERED)
    assert len(baseline) == 69


def test_return_type_is_32_byte_bytes() -> None:
    """Returns ``bytes`` of length 32 (raw SHA-256, NOT hex)."""

    digest = compute_row_hash(_vw_passat_baseline())

    assert isinstance(digest, bytes), f"expected bytes, got {type(digest).__name__}"
    assert len(digest) == 32


def test_stable_across_invocations() -> None:
    """Same input → same hash, repeatedly."""

    digests = {compute_row_hash(_vw_passat_baseline()) for _ in range(50)}

    assert len(digests) == 1


@pytest.mark.parametrize("column", _SOURCE_COLUMNS_ORDERED)
def test_each_of_69_columns_changes_the_hash(column: str) -> None:
    """Mutating ANY of the 69 columns produces a different hash.

    Parametrized across all 69 columns. If a future regression drops a
    column from the composition, the parametrize id of the missing
    column localises the bug.
    """

    baseline_row = _vw_passat_baseline()
    baseline_hash = compute_row_hash(baseline_row)

    mutated = dict(baseline_row)
    mutated[column] = "MUTATED-XYZ"

    assert compute_row_hash(mutated) != baseline_hash, (
        f"mutating column {column!r} did not change the row_hash — "
        "this column is missing from compute_row_hash composition"
    )


def test_field_order_is_fixed_regardless_of_dict_order() -> None:
    """Same VALUES, DIFFERENT input dict insertion order → SAME hash.

    The function MUST iterate the canonical 69-column order, not the
    input dict's iteration order.
    """

    baseline = _vw_passat_baseline()
    reversed_order = dict(reversed(list(baseline.items())))

    assert list(reversed_order.keys()) != list(baseline.keys())  # setup invariant

    assert compute_row_hash(reversed_order) == compute_row_hash(baseline)


def test_null_vs_empty_string_distinguishable() -> None:
    """``GAMINTOJO_PAV=None`` and ``GAMINTOJO_PAV=""`` produce DIFFERENT hashes.

    Same ``\\x01`` sentinel scheme as ``compute_soft_identity_hash``.
    """

    null_row = _vw_passat_baseline()
    null_row["GAMINTOJO_PAV"] = None
    empty_row = _vw_passat_baseline()
    empty_row["GAMINTOJO_PAV"] = ""

    assert compute_row_hash(null_row) != compute_row_hash(empty_row)


def test_missing_field_treated_as_null() -> None:
    """Absent key and ``None`` produce the same hash (both = NULL sentinel)."""

    null_row = _vw_passat_baseline()
    null_row["GAMINTOJO_PAV"] = None
    missing_row = _vw_passat_baseline()
    del missing_row["GAMINTOJO_PAV"]

    assert compute_row_hash(null_row) == compute_row_hash(missing_row)


def test_snapshot_date_does_not_affect_row_hash() -> None:
    """Identical row data with different ``snapshot_date`` → SAME ``row_hash``.

    ``snapshot_date`` is a separate PK column, NOT part of the row payload
    fed into ``compute_row_hash``. A vehicle that appears unchanged in
    Jan and Apr snapshots produces the same ``row_hash`` in both — the
    two rows are differentiated by ``snapshot_date`` alone.

    We assert this by running ``compute_row_hash`` on the same baseline
    twice; the function MUST NOT consult any ``snapshot_date`` key in
    the input. Even if the caller helpfully includes one, it must be
    ignored.
    """

    baseline_hash = compute_row_hash(_vw_passat_baseline())

    with_jan_snapshot = _vw_passat_baseline()
    with_jan_snapshot["snapshot_date"] = date(2026, 1, 1)
    with_apr_snapshot = _vw_passat_baseline()
    with_apr_snapshot["snapshot_date"] = date(2026, 4, 1)

    assert compute_row_hash(with_jan_snapshot) == baseline_hash
    assert compute_row_hash(with_apr_snapshot) == baseline_hash


def test_extra_keys_ignored() -> None:
    """Extra/unknown keys in the input mapping do not change the hash."""

    baseline = _vw_passat_baseline()
    baseline_hash = compute_row_hash(baseline)

    with_extras = dict(baseline)
    with_extras["row_hash"] = b"some pre-computed hash"
    with_extras["soft_identity_hash"] = b"another pre-computed hash"
    with_extras["__internal_marker__"] = "anything"

    assert compute_row_hash(with_extras) == baseline_hash


def test_int_value_renders_as_decimal_string() -> None:
    """An int value produces the same hash as its decimal-string form.

    ``GAMYBOS_METAI=2018`` (int) and ``"2018"`` (str) match. This mirrors
    the ``compute_soft_identity_hash`` contract — callers can pass either
    parsed values or raw CSV strings.
    """

    int_row = _vw_passat_baseline()
    int_row["GAMYBOS_METAI"] = 2018
    str_row = _vw_passat_baseline()
    str_row["GAMYBOS_METAI"] = "2018"

    assert compute_row_hash(int_row) == compute_row_hash(str_row)


def test_date_value_renders_as_iso_string() -> None:
    """A ``date`` value produces the same hash as its ISO-8601 string form."""

    date_row = _vw_passat_baseline()
    date_row["PIRM_REG_DATA"] = date(2016, 1, 18)
    str_row = _vw_passat_baseline()
    str_row["PIRM_REG_DATA"] = "2016-01-18"

    assert compute_row_hash(date_row) == compute_row_hash(str_row)

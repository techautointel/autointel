"""T04 — unit tests for ``compute_soft_identity_hash`` (REQ-13).

The 9-field soft-identity hash is **load-bearing for every cross-snapshot
query** the user cares about. A single-character bug here breaks all
``delta-tracker``-style and worked-example-#4 queries silently — every row
just stops matching across snapshots. So these tests are deliberately
brutal:

* Stability across 100 invocations.
* Cross-process determinism (subprocess that hex-prints the digest matches
  the in-process result + a hard-coded golden hex string).
* Each of the 9 fields, when mutated, produces a different hash
  (parametrized across all 9 fields).
* Field ORDER is fixed regardless of input dict iteration order — the same
  9 (key, value) pairs in different key order produce the **same** bytes.
* NULL vs empty-string disambiguation per REQ-13's ``\x01`` sentinel:
  ``MARKE=None`` and ``MARKE=""`` produce different hashes.
* Anonymized-row stability: all 9 fields = ``"Nuasmeninta"`` produces a
  deterministic, repeatable hash (the documented collision property).
* ``GAMYBOS_METAI`` int-vs-string equivalence: ``2018`` and ``"2018"``
  produce the same hash (decimal-string rendering per REQ-13).
* ``PIRM_REG_DATA`` ``date``-vs-ISO-string equivalence: ``date(2026, 1, 1)``
  and ``"2026-01-01"`` produce the same hash (ISO-8601 rendering per
  REQ-13).
* Return type is ``bytes`` of length 32 (raw SHA-256, NOT hex).
* Extra/unknown keys in the input ``Mapping`` do NOT affect the hash —
  only the 9 spec-defined fields are folded in.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import date

import pytest

from app.modules.vehicles.services import compute_soft_identity_hash

# --- Canonical baseline (the VW Passat sample from ``docs/findings.md``). ---

_BASELINE: dict[str, object] = {
    "MARKE": "VOLKSWAGEN. VW",
    "KOMERCINIS_PAV": "PASSAT",
    "TIPAS": "3C",
    "VARIANTAS": "ACCRLBX0",
    "VERSIJA": "FD6FD6D9002SV7MMVR263",
    "GAMYBOS_METAI": 2016,
    "PIRM_REG_DATA": date(2016, 1, 18),
    "KILMES_SALIS": "DEU",
    "ES_TIPO_PATVIRTINIMO_NR": "e1*2001/116*0307*43",
}

# The 9 REQ-13 fields, in the load-bearing canonical order. Tests parametrize
# across this tuple to assert each field individually contributes to the hash.
_REQ13_FIELDS: tuple[str, ...] = (
    "MARKE",
    "KOMERCINIS_PAV",
    "TIPAS",
    "VARIANTAS",
    "VERSIJA",
    "GAMYBOS_METAI",
    "PIRM_REG_DATA",
    "KILMES_SALIS",
    "ES_TIPO_PATVIRTINIMO_NR",
)


def test_return_type_is_32_byte_bytes() -> None:
    """The function returns ``bytes`` of length 32 (raw SHA-256)."""

    result = compute_soft_identity_hash(_BASELINE)

    assert isinstance(result, bytes), f"expected bytes, got {type(result).__name__}"
    assert len(result) == 32, f"expected 32-byte digest, got {len(result)} bytes"


def test_stable_across_100_invocations() -> None:
    """Same input → same hash, 100 times in a row.

    Catches non-determinism from accidental ``set`` iteration, ``hash()``
    randomization, or other Python-level non-determinism leaking into the
    composition.
    """

    digests = {compute_soft_identity_hash(_BASELINE) for _ in range(100)}

    assert len(digests) == 1, "hash drifted across 100 invocations"


def test_two_independent_calls_match() -> None:
    """Two separate calls with separate dict literals match byte-for-byte."""

    a = compute_soft_identity_hash(dict(_BASELINE))
    b = compute_soft_identity_hash(dict(_BASELINE))

    assert a == b


@pytest.mark.parametrize("field", _REQ13_FIELDS)
def test_each_field_changes_the_hash(field: str) -> None:
    """Mutating ANY one of the 9 fields produces a different hash.

    Parametrized across all 9 REQ-13 fields. If a future bug drops a field
    from the composition (e.g. accidentally hashing only 8 of 9), the
    parametrize id of the missing field localises the regression.
    """

    baseline = compute_soft_identity_hash(_BASELINE)
    mutated = dict(_BASELINE)
    mutated[field] = "MUTATED-DIFFERENT-VALUE-XYZ"

    assert compute_soft_identity_hash(mutated) != baseline, (
        f"mutating field {field!r} did not change the hash — "
        "this field is missing from the composition"
    )


def test_field_order_is_fixed_regardless_of_dict_order() -> None:
    """Same VALUES in DIFFERENT key order → SAME hash.

    The function MUST iterate the 9 fields in REQ-13's canonical order, NOT
    in dict-insertion order. Reversing the input dict's insertion order
    must not change the output.
    """

    baseline = compute_soft_identity_hash(_BASELINE)
    reversed_order = dict(reversed(list(_BASELINE.items())))
    assert list(reversed_order.keys()) != list(_BASELINE.keys()), (
        "test setup invariant: reversed dict has different iteration order"
    )

    assert compute_soft_identity_hash(reversed_order) == baseline


def test_null_vs_empty_string_distinguishable() -> None:
    """``MARKE=None`` and ``MARKE=""`` produce DIFFERENT hashes.

    REQ-13 mandates the ``\\x01`` sentinel for NULL/missing vs an actual
    empty string in the field. This is the kind of subtle bug that ships
    silently — guard it explicitly.
    """

    null_marke = dict(_BASELINE)
    null_marke["MARKE"] = None
    empty_marke = dict(_BASELINE)
    empty_marke["MARKE"] = ""

    h_null = compute_soft_identity_hash(null_marke)
    h_empty = compute_soft_identity_hash(empty_marke)

    assert h_null != h_empty, (
        "NULL and empty-string MARKE collided — \\x01 sentinel missing from NULL handling"
    )


@pytest.mark.parametrize("field", _REQ13_FIELDS)
def test_null_vs_empty_distinguishable_per_field(field: str) -> None:
    """Per-field NULL vs empty-string distinction holds across all 9 fields."""

    null_row = dict(_BASELINE)
    null_row[field] = None
    empty_row = dict(_BASELINE)
    empty_row[field] = ""

    h_null = compute_soft_identity_hash(null_row)
    h_empty = compute_soft_identity_hash(empty_row)

    assert h_null != h_empty, (
        f"NULL and empty-string for field {field!r} collided — NULL "
        "sentinel handling regressed for this field"
    )


def test_missing_field_treated_as_null() -> None:
    """A field absent from the input mapping is treated as NULL.

    Both representations — explicit ``None`` and missing key — must
    produce the same hash. (The spec calls for the ``\\x01`` sentinel
    to disambiguate NULL/empty from "field absent" only when the
    function distinguishes the two; in this implementation a missing
    key is equivalent to ``None``, both being absent values.)
    """

    null_row = dict(_BASELINE)
    null_row["VERSIJA"] = None
    missing_row = dict(_BASELINE)
    del missing_row["VERSIJA"]

    assert compute_soft_identity_hash(null_row) == compute_soft_identity_hash(missing_row)


def test_extra_keys_do_not_affect_hash() -> None:
    """Unknown keys in the input mapping do NOT contribute to the hash.

    Only the 9 REQ-13 fields are folded in. This protects against accidental
    drift if a caller passes the entire 69-column row dict to the soft-id
    helper (which is fine — only the 9 fields matter).
    """

    baseline = compute_soft_identity_hash(_BASELINE)
    with_extras = dict(_BASELINE)
    with_extras["APSKRITIS"] = "VIL"
    with_extras["SAVIVALDYBE"] = "VILNIAUS M. SAV."
    with_extras["SPALVA"] = "PILKA"

    assert compute_soft_identity_hash(with_extras) == baseline


def test_gamybos_metai_int_vs_string_equivalence() -> None:
    """``GAMYBOS_METAI = 2018`` (int) and ``"2018"`` (str) → SAME hash.

    REQ-13 mandates decimal-string rendering of the production year. The
    function must accept either type and normalize internally.
    """

    int_row = dict(_BASELINE)
    int_row["GAMYBOS_METAI"] = 2018
    str_row = dict(_BASELINE)
    str_row["GAMYBOS_METAI"] = "2018"

    assert compute_soft_identity_hash(int_row) == compute_soft_identity_hash(str_row)


def test_pirm_reg_data_date_vs_iso_string_equivalence() -> None:
    """``date(2026, 1, 1)`` and ``"2026-01-01"`` → SAME hash.

    REQ-13 mandates ISO-8601 ``YYYY-MM-DD`` rendering of the first
    registration date. Either Python ``date`` or already-formatted string
    must produce the same bytes.
    """

    date_row = dict(_BASELINE)
    date_row["PIRM_REG_DATA"] = date(2026, 1, 1)
    str_row = dict(_BASELINE)
    str_row["PIRM_REG_DATA"] = "2026-01-01"

    assert compute_soft_identity_hash(date_row) == compute_soft_identity_hash(str_row)


def test_anonymized_row_is_deterministic() -> None:
    """All 9 fields = ``"Nuasmeninta"`` produces a deterministic, stable hash.

    This is the **documented collision property** — anonymized rows in the
    same shape will share a hash. Tracking is unreliable for these rows
    (consumers filter ``WHERE is_anonymized = false``); we just need the
    hash itself to be stable so the second-pass collision count is
    correct.
    """

    anon = dict.fromkeys(_REQ13_FIELDS, "Nuasmeninta")
    a = compute_soft_identity_hash(anon)
    b = compute_soft_identity_hash(anon)
    c = compute_soft_identity_hash(dict(anon))

    assert a == b == c
    assert len(a) == 32


def test_anonymized_rows_collide() -> None:
    """Two independently-built anonymized rows produce the same hash.

    The whole point of the documented collision property is that all
    anonymized rows in the same shape share a hash — so the
    ``soft_identity_collision_count`` second pass naturally clusters
    them, and consumers can filter them out via ``is_anonymized``.
    """

    a = compute_soft_identity_hash(dict.fromkeys(_REQ13_FIELDS, "Nuasmeninta"))
    b = compute_soft_identity_hash(dict.fromkeys(_REQ13_FIELDS, "Nuasmeninta"))

    assert a == b


def test_cross_process_determinism() -> None:
    """A subprocess produces the same hex digest as the in-process call.

    Guards against process-scoped non-determinism (e.g. an accidental
    dependency on ``hash()`` randomization or ``id()`` of an object).
    """

    in_process = compute_soft_identity_hash(_BASELINE).hex()

    script = (
        "from datetime import date\n"
        "from app.modules.vehicles.services import compute_soft_identity_hash\n"
        "row = {\n"
        "    'MARKE': 'VOLKSWAGEN. VW',\n"
        "    'KOMERCINIS_PAV': 'PASSAT',\n"
        "    'TIPAS': '3C',\n"
        "    'VARIANTAS': 'ACCRLBX0',\n"
        "    'VERSIJA': 'FD6FD6D9002SV7MMVR263',\n"
        "    'GAMYBOS_METAI': 2016,\n"
        "    'PIRM_REG_DATA': date(2016, 1, 18),\n"
        "    'KILMES_SALIS': 'DEU',\n"
        "    'ES_TIPO_PATVIRTINIMO_NR': 'e1*2001/116*0307*43',\n"
        "}\n"
        "print(compute_soft_identity_hash(row).hex())\n"
    )

    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=True,
    )

    out_of_process = completed.stdout.strip()
    assert in_process == out_of_process, (
        f"in-process={in_process!r} differs from subprocess={out_of_process!r}"
    )


def test_canonical_golden_digest() -> None:
    """The VW Passat baseline produces a stable, hard-coded golden hex.

    This is the canonical-fixture digest future implementers can use to
    cross-check ports / re-implementations of the hash composition. If
    this test fails after a change to the hash function, the change is
    breaking — every previously-ingested snapshot's hashes silently no
    longer match.
    """

    digest = compute_soft_identity_hash(_BASELINE).hex()

    # Computed at T04 implementation time. Pin it forever — any drift
    # invalidates every snapshot ever ingested. If this hex needs to
    # change for a legitimate spec evolution, the change is breaking
    # and demands a backfill / re-ingest.
    expected_hex = "80e525bd3b2a2242161bdba3d039b14e76d9d74eb47747f445e55a15a80ce635"
    assert digest == expected_hex, (
        f"baseline VW Passat soft-identity-hash hex={digest!r} — "
        "if this changed intentionally, update the golden in this test"
    )

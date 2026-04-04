"""Pure-unit tests for the authoritative helpers from
``app.modules.vehicles.services``: ``derive_powertrain`` (BEV → Hybrid →
ICE → Unknown precedence) and ``bucket_emission_standard`` (8-bucket
case-insensitive ``^EURO\\s*([1-6])`` regex normalisation; non-empty
non-Euro values collapse to ``Other``; NULL/empty/``--`` collapse to
``Unknown``).

These two helpers are the **canonical** implementations imported by the
in-flight ``dashboard-fuel-emissions`` (DB-4) spec — see
``docs/specs/fleet-overview-emissions-widgets/spec.md`` § "Authoritative
across the dashboard family". The bucket scheme + precedence + byte-
exact label set are cross-dashboard contracts, so every assertion below
asserts the byte-exact label string (no ``.lower()``, no normalisation
in assertions). Drift here would silently break a downstream dashboard.

No DB / no async / no fixtures — this module only exercises the two
pure functions with synthetic dicts and string inputs.
"""

from __future__ import annotations

import pytest

from app.modules.vehicles.services import (
    bucket_emission_standard,
    derive_powertrain,
)

# ---------------------------------------------------------------------------
# derive_powertrain — one test per precedence tier + a dedicated
# precedence-conflict test (BEV beats Hybrid).
# ---------------------------------------------------------------------------


def test_derive_powertrain_bev() -> None:
    """``ELEKTRINE_TP == 'Y'`` short-circuits to ``"BEV"``.

    Other powertrain-axis fields are deliberately set to values that
    would otherwise win lower-tier branches; the precedence guarantees
    BEV.
    """
    row = {
        "ELEKTRINE_TP": "Y",
        "HIBRIDINES_TP_KATEGORIJA": "",
        "DEGALAI": "",
    }
    assert derive_powertrain(row) == "BEV"


def test_derive_powertrain_hybrid() -> None:
    """``HIBRIDINES_TP_KATEGORIJA`` non-empty (with ``ELEKTRINE_TP`` not
    ``'Y'``) yields ``"Hybrid"``."""
    row = {
        "ELEKTRINE_TP": "N",
        "HIBRIDINES_TP_KATEGORIJA": "P",
        "DEGALAI": "Benzinas",
    }
    assert derive_powertrain(row) == "Hybrid"


def test_derive_powertrain_ice() -> None:
    """``DEGALAI`` set to a real fuel + neither EV flag → ``"ICE"``."""
    row = {
        "ELEKTRINE_TP": "N",
        "HIBRIDINES_TP_KATEGORIJA": "",
        "DEGALAI": "Dyzelinas",
    }
    assert derive_powertrain(row) == "ICE"


def test_derive_powertrain_unknown_all_empty() -> None:
    """All three relevant fields empty → ``"Unknown"``."""
    row = {
        "ELEKTRINE_TP": "",
        "HIBRIDINES_TP_KATEGORIJA": "",
        "DEGALAI": "",
    }
    assert derive_powertrain(row) == "Unknown"


def test_derive_powertrain_unknown_sentinels() -> None:
    """The publisher's ``--`` sentinel for ``DEGALAI`` AND missing keys
    elsewhere collapse to ``"Unknown"`` — same outcome as all-empty.

    This guards against the "publisher gave us no value at all" tier
    accidentally landing in the ICE bucket because of a sentinel slip.
    """
    row = {
        "ELEKTRINE_TP": "N",
        "HIBRIDINES_TP_KATEGORIJA": "",
        "DEGALAI": "--",
    }
    assert derive_powertrain(row) == "Unknown"


def test_derive_powertrain_unknown_missing_keys() -> None:
    """Mapping with NONE of the three relevant keys → ``"Unknown"``.

    The helper consumes a generic ``Mapping[str, Any]``; a partial row
    (e.g. an OpenAPI request body, a downstream consumer's row dict)
    must not raise.
    """
    assert derive_powertrain({}) == "Unknown"


def test_derive_powertrain_precedence_bev_beats_hybrid() -> None:
    """Row that satisfies BEV AND Hybrid simultaneously: ``"BEV"`` wins.

    Mirrors regulator usage — a vehicle with ``ELEKTRINE_TP=Y`` has
    zero ICE emissions regardless of any hybrid annotation. This is the
    load-bearing precedence test called out by spec REQ-1 acceptance +
    risk-register entry "Powertrain CASE precedence inverted".
    """
    row = {
        "ELEKTRINE_TP": "Y",
        "HIBRIDINES_TP_KATEGORIJA": "P",
        "DEGALAI": "Dyzelinas",
    }
    assert derive_powertrain(row) == "BEV"


def test_derive_powertrain_precedence_hybrid_beats_ice() -> None:
    """Row that satisfies Hybrid AND ICE simultaneously: ``"Hybrid"`` wins."""
    row = {
        "ELEKTRINE_TP": "N",
        "HIBRIDINES_TP_KATEGORIJA": "P",
        "DEGALAI": "Benzinas",
    }
    assert derive_powertrain(row) == "Hybrid"


def test_derive_powertrain_returns_byte_exact_labels() -> None:
    """All four bucket labels are emitted byte-exact.

    Asserts on the closed set ``{"BEV", "Hybrid", "ICE", "Unknown"}``
    so capitalisation drift would fail the test loudly. Cross-dashboard
    contract — see spec § Constraints.
    """
    cases = [
        ({"ELEKTRINE_TP": "Y"}, "BEV"),
        ({"HIBRIDINES_TP_KATEGORIJA": "P"}, "Hybrid"),
        ({"DEGALAI": "Benzinas"}, "ICE"),
        ({}, "Unknown"),
    ]
    for row, expected in cases:
        result = derive_powertrain(row)
        assert result == expected
        # Closed set assertion — no surprise labels.
        assert result in {"BEV", "Hybrid", "ICE", "Unknown"}


# ---------------------------------------------------------------------------
# bucket_emission_standard — the 8-bucket scheme is a cross-dashboard
# contract; assertions stay byte-exact on the label strings.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Canonical inputs for each Euro-N bucket. Mix of spacing /
        # capitalisation variants the publisher actually emits.
        ("EURO 1", "Euro 1"),
        ("EURO2", "Euro 2"),
        ("Euro 3", "Euro 3"),
        ("euro4", "Euro 4"),
        ("EURO  5", "Euro 5"),
        ("EURO 6", "Euro 6"),
        # Other: non-empty, non-Euro vendor / national-standard tags.
        ("STAGE V", "Other"),
        # Unknown: NULL / empty / ``--`` sentinels.
        (None, "Unknown"),
    ],
)
def test_bucket_emission_standard_each_bucket(raw: str | None, expected: str) -> None:
    """At least one canonical input per byte-exact label of the 8 buckets.

    Covers all 8 buckets (``Euro 1``..``Euro 6``, ``Other``, ``Unknown``)
    in a single parametrize so the assertion matrix is dense and any
    drift surfaces loudly.
    """
    assert bucket_emission_standard(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        # The Euro 6 sub-class collapse called out by spec REQ-2.
        # Anchored on ``^EURO\\s*6`` WITHOUT \\b-termination so the
        # AP / AG / AJ / etc. suffixes ALL collapse into a single
        # ``Euro 6`` bucket. Case-insensitive.
        "EURO6 AP",
        "EURO 6 AG",
        "EURO6AJ",
        "euro 6 aj",
        "EURO  6",
        "Euro6 BP",
    ],
)
def test_bucket_emission_standard_euro6_subclasses(raw: str) -> None:
    """All Euro 6 sub-classes (``EURO6 AP``, ``EURO 6 AG``, …) collapse
    into a single byte-exact ``"Euro 6"`` bucket, regardless of case
    or interior whitespace."""
    assert bucket_emission_standard(raw) == "Euro 6"


@pytest.mark.parametrize(
    "raw",
    [
        # Non-empty, non-Euro values. The new ``Other`` bucket replaces
        # the prior "silently masquerade as Unknown" failure mode for
        # vendor / national-standard tags. See spec § Background and
        # design.md Risks-and-rollback.
        "STAGE V",
        "EEV",
        "Conventional",
        "Pre-Euro",
        # Looks Euro-shaped but the digit isn't 1..6 → ``Other``.
        "EURO 0",
        "EURO 7",
        # Looks Euro-shaped but underscored / hyphenated — does NOT
        # match ``^EURO\\s*[1-6]``.
        "EURO-3",
        "EURO_5",
    ],
)
def test_bucket_emission_standard_other(raw: str) -> None:
    """Non-empty values that don't match ``^EURO\\s*[1-6]`` collapse
    into byte-exact ``"Other"``."""
    assert bucket_emission_standard(raw) == "Other"


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "--",
        " -- ",
        "\t",
    ],
)
def test_bucket_emission_standard_unknown(raw: str | None) -> None:
    """NULL / empty / whitespace-only / ``--`` sentinel collapse into
    byte-exact ``"Unknown"``.

    The ``Unknown`` branch MUST be evaluated FIRST so the regex never
    sees a sentinel — design.md § "Emission-standard bucketing" pins
    branch order as load-bearing.
    """
    assert bucket_emission_standard(raw) == "Unknown"


def test_bucket_emission_standard_returns_byte_exact_labels() -> None:
    """All possible outputs land in the closed 8-bucket set, byte-exact.

    Cross-dashboard contract pinned by spec § Constraints — no
    capitalisation drift, no extra labels, no missing labels.
    """
    closed_set = {
        "Euro 1",
        "Euro 2",
        "Euro 3",
        "Euro 4",
        "Euro 5",
        "Euro 6",
        "Other",
        "Unknown",
    }
    samples: list[str | None] = [
        "EURO 1",
        "EURO2",
        "Euro 3",
        "euro4",
        "EURO  5",
        "EURO 6",
        "EURO6 AP",
        "STAGE V",
        "EEV",
        "Pre-Euro",
        None,
        "",
        "--",
        "   ",
    ]
    for raw in samples:
        assert bucket_emission_standard(raw) in closed_set

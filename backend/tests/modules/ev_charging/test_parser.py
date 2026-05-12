"""T02 — DATEX II catalog + status parsers (pure functions).

Tests the streaming ``parse_catalog_stream`` and ``parse_status_stream``
generators in ``app.modules.ev_charging.parser`` against hand-crafted
vendored fixtures.

Contract per design.md / tasks.md T02:

- Catalog parser:
  - Streams via ``lxml.iterparse`` (memory-flat); ``element.clear()``
    after each station.
  - Yields one ``CatalogStationDTO`` per ``egi:energyInfrastructureSite``
    with ``connectors: list[CatalogConnectorDTO]`` (1-based document-order
    index).
  - Operator name is extracted **verbatim** from
    ``fac:name/com:values/com:value[@lang='lt']`` — no whitespace trim,
    no case fold (Pre-resolved decision §13).
  - Unknown ``current_type`` (anything not in ``{'AC','DC'}``) lands as
    ``None``; ONE Logfire warning per unseen value per parser call.
  - ``raw_xml_hash`` = SHA-256 of the canonical bytes of the station
    subtree; two parses of the same fixture MUST produce byte-identical
    hashes (idempotency-skip path in T03).

- Status parser:
  - Streams; yields one ``StatusRowDTO`` per
    ``egi:refillPointStatus`` with ``(site_id, station_id,
    connector_index, status, observed_at)``.
  - Unknown status string yielded **verbatim** (the services layer
    owns normalisation in T03); ONE warning per unseen value per call.

The parser is **pure**: file-in, dataclass-out. No DB / SQLAlchemy /
settings import. Tests below confirm by importing ``parser`` standalone
and parsing fixture paths directly.
"""

from __future__ import annotations

import io
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from app.modules.ev_charging.parser import (
    CatalogConnectorDTO,
    CatalogStationDTO,
    StatusRowDTO,
    parse_catalog_stream,
    parse_status_stream,
)

if TYPE_CHECKING:
    import pytest

# ---------------------------------------------------------------------------
# Fixture paths
# ---------------------------------------------------------------------------

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CATALOG_FIXTURE = FIXTURES_DIR / "catalog-sample.xml"
STATUS_FIXTURE = FIXTURES_DIR / "status-sample.xml"

# Lithuanian local time (UTC+03:00) — fixture timestamps are written in
# this tz; the parser must preserve tz-awareness.
LT_TZ = timezone(timedelta(hours=3))


# ---------------------------------------------------------------------------
# Catalog parser — happy-path shape
# ---------------------------------------------------------------------------


def test_parse_catalog_yields_three_stations() -> None:
    """REQ-3: catalog parser yields one DTO per ``energyInfrastructureSite``.

    Fixture is hand-crafted with exactly 3 sites (EGI-S-101/102/103).
    """
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    assert len(stations) == 3
    site_ids = [s.site_id for s in stations]
    assert site_ids == ["EGI-S-101", "EGI-S-102", "EGI-S-103"]


def test_parse_catalog_returns_dataclass_with_expected_fields() -> None:
    """REQ-3 acceptance: per-station fields match the hand-crafted values.

    Asserts the byte-exact tuple
    ``(site_id, station_id, operator_name, lat, lng, address,
       municipality, county)`` for station 1.
    """
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    s1 = stations[0]

    assert isinstance(s1, CatalogStationDTO)
    assert s1.site_id == "EGI-S-101"
    assert s1.site_version == "v1"
    assert s1.station_id == "EGI-ST-101"
    assert s1.station_version == "v1"
    # Operator-name preserved verbatim (whitespace NOT trimmed)
    assert s1.operator_name == "  Ignitis ON  "
    assert s1.operator_phone == "+37000000001"
    assert s1.operator_url == "https://ignitison.lt"
    assert s1.address == "Konstitucijos pr. 1"
    assert s1.municipality == "Vilnius"
    assert s1.county == "Vilniaus apskritis"


def test_parse_catalog_lat_lng_match_to_six_decimal_places() -> None:
    """REQ-3 acceptance: lat/lng equal the fixture's WGS84 values
    to 6 decimal places (coordinate-system risk mitigation per
    design.md § Risks).
    """
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    s1, s2, s3 = stations

    assert s1.latitude is not None and s1.longitude is not None
    assert round(s1.latitude, 6) == 54.704954
    assert round(s1.longitude, 6) == 25.272475
    assert s2.latitude is not None and s2.longitude is not None
    assert round(s2.latitude, 6) == 54.898521
    assert round(s2.longitude, 6) == 23.903597
    assert s3.latitude is not None and s3.longitude is not None
    assert round(s3.latitude, 6) == 55.703030
    assert round(s3.longitude, 6) == 21.144539


def test_parse_catalog_last_updated_is_timezone_aware() -> None:
    """REQ-3: ``last_updated`` round-trips the publisher's offset.

    Fixture station 1 has ``2026-05-12T09:00:00+03:00``.
    """
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    s1 = stations[0]

    assert s1.last_updated == datetime(2026, 5, 12, 9, 0, 0, tzinfo=LT_TZ)


# ---------------------------------------------------------------------------
# Catalog parser — connector shape
# ---------------------------------------------------------------------------


def test_parse_catalog_connector_shape_per_station() -> None:
    """REQ-3 acceptance: connectors carry the 7 fields
    (``connector_index``, ``connector_type``, ``power_kw``,
    ``current_type``, ``voltage``, ``amperage``, ``last_updated``).

    Catalog feed does not publish per-connector ``last_updated`` in the
    LT fixture; parser yields ``None`` for the column (live publisher
    only sets ``connectorType`` + ``maxPowerAtSocket`` per the live-feed
    inventory recorded in notes.md).
    """
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    s1 = stations[0]

    assert len(s1.connectors) == 3
    c1, c2, c3 = s1.connectors

    assert isinstance(c1, CatalogConnectorDTO)
    # 1-based document-order index per status feed's connectorIndex
    assert c1.connector_index == 1
    assert c1.connector_type == "Type 2"
    assert c1.power_kw == Decimal("22.00")
    assert c1.current_type == "AC"
    assert c1.voltage == 230
    assert c1.amperage == 32

    assert c2.connector_index == 2
    assert c2.connector_type == "CCS"
    assert c2.power_kw == Decimal("50.00")
    assert c2.current_type == "DC"
    assert c2.voltage == 400
    assert c2.amperage == 125

    assert c3.connector_index == 3
    assert c3.connector_type == "CHAdeMO"
    assert c3.current_type == "DC"


def test_parse_catalog_missing_power_kw_yields_none() -> None:
    """REQ-3: a connector with no ``<egi:maxPowerAtSocket>`` lands as
    ``power_kw=None`` (Decimal-typed column allows NULL).
    """
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    s2 = stations[1]
    # Station 2 has 2 connectors; the second has no maxPowerAtSocket
    assert len(s2.connectors) == 2
    c2_second = s2.connectors[1]
    assert c2_second.power_kw is None
    # But the rest of the connector is still parsed
    assert c2_second.connector_type == "Type 2"
    assert c2_second.current_type == "AC"


# ---------------------------------------------------------------------------
# Catalog parser — unknown current_type
# ---------------------------------------------------------------------------


def test_parse_catalog_unknown_current_type_lands_as_none(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-3 acceptance: unknown ``current_type`` (anything not AC/DC)
    yields ``current_type=None`` AND emits exactly ONE warning per
    unseen value per parser call.

    Fixture station 2's first connector carries ``DC-mini``.
    """
    caplog.set_level(logging.WARNING, logger="app.modules.ev_charging.parser")
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))

    s2 = stations[1]
    c2_first = s2.connectors[0]
    assert c2_first.current_type is None  # DC-mini coerced to None

    # Exactly ONE warning for the unseen value "DC-mini"
    dc_mini_warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "DC-mini" in r.getMessage()
    ]
    assert len(dc_mini_warnings) == 1, (
        f"expected exactly 1 warning for 'DC-mini', got "
        f"{[r.getMessage() for r in dc_mini_warnings]}"
    )


def test_parse_catalog_repeated_unknown_current_type_logs_once_per_call() -> None:
    """REQ-3 acceptance: ONE warning per unseen value per call — even
    if the value appears multiple times in the same stream.
    """
    # Build a tiny in-memory XML with 2 connectors both DC-mini.
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<d2:payload xsi:type="egi:EnergyInfrastructureTablePublication"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
        ' xmlns:com="https://datex2.eu/schema/3/common"'
        ' xmlns:egi="https://datex2.eu/schema/3/energyInfrastructure"'
        ' xmlns:fac="https://datex2.eu/schema/3/facilities"'
        ' xmlns:loc="https://datex2.eu/schema/3/locationReferencing"'
        ' xmlns:d2="https://datex2.eu/schema/3/d2Payload">'
        '<egi:energyInfrastructureTable id="T" version="v1">'
        '<egi:energyInfrastructureSite id="X1" version="v1">'
        '<egi:energyInfrastructureStation id="XST1" version="v1">'
        "<egi:refillPoint>"
        "<egi:connector>"
        "<egi:connectorType>T2</egi:connectorType>"
        "<egi:currentType>weird-1</egi:currentType>"
        "</egi:connector>"
        "<egi:connector>"
        "<egi:connectorType>T2</egi:connectorType>"
        "<egi:currentType>weird-1</egi:currentType>"
        "</egi:connector>"
        "</egi:refillPoint>"
        "</egi:energyInfrastructureStation>"
        "</egi:energyInfrastructureSite>"
        "</egi:energyInfrastructureTable>"
        "</d2:payload>"
    )
    import logging as _logging

    logger = _logging.getLogger("app.modules.ev_charging.parser")
    records: list[_logging.LogRecord] = []

    class _Capture(_logging.Handler):
        def emit(self, record: _logging.LogRecord) -> None:
            records.append(record)

    h = _Capture(level=_logging.WARNING)
    logger.addHandler(h)
    try:
        stations = list(parse_catalog_stream(io.BytesIO(xml.encode("utf-8"))))
    finally:
        logger.removeHandler(h)

    assert len(stations) == 1
    assert all(c.current_type is None for c in stations[0].connectors)
    weird1 = [r for r in records if "weird-1" in r.getMessage()]
    assert len(weird1) == 1


# ---------------------------------------------------------------------------
# Catalog parser — raw_xml_hash determinism
# ---------------------------------------------------------------------------


def test_parse_catalog_raw_xml_hash_is_sha256_bytes() -> None:
    """REQ-3: ``raw_xml_hash`` is bytes (SHA-256 digest, 32 bytes)."""
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    for s in stations:
        assert isinstance(s.raw_xml_hash, bytes)
        assert len(s.raw_xml_hash) == 32  # SHA-256


def test_parse_catalog_raw_xml_hash_is_deterministic_across_calls() -> None:
    """REQ-3 acceptance (idempotency seam): two parses of the same
    fixture yield byte-identical ``raw_xml_hash`` values for every
    station — the T03 idempotency-skip path depends on this.
    """
    first = list(parse_catalog_stream(CATALOG_FIXTURE))
    second = list(parse_catalog_stream(CATALOG_FIXTURE))

    assert len(first) == len(second)
    for a, b in zip(first, second, strict=True):
        assert a.site_id == b.site_id
        assert a.raw_xml_hash == b.raw_xml_hash


def test_parse_catalog_raw_xml_hash_differs_between_stations() -> None:
    """Sanity: hashes are per-station, not a constant."""
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    hashes = {s.raw_xml_hash for s in stations}
    assert len(hashes) == len(stations)  # all distinct


# ---------------------------------------------------------------------------
# Status parser — happy-path shape
# ---------------------------------------------------------------------------


def test_parse_status_yields_seven_rows() -> None:
    """Fixture has 3 sites: 3 + 2 + 2 = 7 refillPointStatus rows."""
    rows = list(parse_status_stream(STATUS_FIXTURE))
    assert len(rows) == 7


def test_parse_status_row_tuple_matches_fixture() -> None:
    """REQ-4 acceptance: each row carries the exact ``(site_id,
    station_id, connector_index, status, observed_at)`` tuple from
    the fixture.

    ``observed_at`` comes from the site-level ``fac:lastUpdated``
    timestamp (per the live status feed structure).
    """
    rows = list(parse_status_stream(STATUS_FIXTURE))
    # All site-101 rows share the site's observed_at = 2026-05-12T09:55+03:00
    site101 = [r for r in rows if r.site_id == "EGI-S-101"]
    assert len(site101) == 3
    assert {(r.connector_index, r.status) for r in site101} == {
        (1, "AVAILABLE"),
        (2, "OCCUPIED"),
        (3, "OUT_OF_SERVICE"),
    }
    for r in site101:
        assert isinstance(r, StatusRowDTO)
        assert r.station_id == "EGI-ST-101"
        assert r.observed_at == datetime(2026, 5, 12, 9, 55, 0, tzinfo=LT_TZ)

    site102 = [r for r in rows if r.site_id == "EGI-S-102"]
    assert {(r.connector_index, r.status) for r in site102} == {
        (1, "REMOVED"),
        (2, "UNKNOWN"),
    }

    site103 = [r for r in rows if r.site_id == "EGI-S-103"]
    assert {(r.connector_index, r.status) for r in site103} == {
        (1, "BUSY"),
        (2, "AVAILABLE"),
    }


def test_parse_status_unknown_value_yielded_verbatim(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-4 acceptance: an unknown status string (e.g. ``BUSY``)
    is yielded **verbatim** (services layer owns normalisation in
    T04) AND triggers exactly ONE warning per unseen value per call.
    """
    caplog.set_level(logging.WARNING, logger="app.modules.ev_charging.parser")
    rows = list(parse_status_stream(STATUS_FIXTURE))

    busy = [r for r in rows if r.status == "BUSY"]
    assert len(busy) == 1
    assert busy[0].site_id == "EGI-S-103"
    assert busy[0].connector_index == 1

    busy_warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "BUSY" in r.getMessage()
    ]
    assert len(busy_warnings) == 1


def test_parse_status_known_values_emit_no_warnings(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Sanity: the 5 known values (AVAILABLE, OCCUPIED, OUT_OF_SERVICE,
    REMOVED, UNKNOWN) do NOT trigger warnings."""
    caplog.set_level(logging.WARNING, logger="app.modules.ev_charging.parser")
    list(parse_status_stream(STATUS_FIXTURE))

    known = {"AVAILABLE", "OCCUPIED", "OUT_OF_SERVICE", "REMOVED", "UNKNOWN"}
    # Only `BUSY` should warn — none of the 5 known values
    for record in caplog.records:
        msg = record.getMessage()
        if record.levelno == logging.WARNING:
            for k in known:
                # A literal mention of a known value in a warning would
                # indicate a false-positive.
                assert f"'{k}'" not in msg, (
                    f"known value {k!r} should not trigger a warning, got: {msg}"
                )


# ---------------------------------------------------------------------------
# Source contract — file path AND file-like accepted
# ---------------------------------------------------------------------------


def test_parse_catalog_accepts_pathlib_path() -> None:
    """``parse_catalog_stream`` accepts a ``Path`` argument."""
    stations = list(parse_catalog_stream(CATALOG_FIXTURE))
    assert len(stations) == 3


def test_parse_catalog_accepts_string_path() -> None:
    """``parse_catalog_stream`` accepts a string path argument."""
    stations = list(parse_catalog_stream(str(CATALOG_FIXTURE)))
    assert len(stations) == 3


def test_parse_status_accepts_string_path() -> None:
    rows = list(parse_status_stream(str(STATUS_FIXTURE)))
    assert len(rows) == 7


# ---------------------------------------------------------------------------
# Purity check
# ---------------------------------------------------------------------------


def test_parser_module_has_no_db_imports() -> None:
    """T02 boundary: ``parser.py`` is pure file-in / dataclass-out.

    No ``sqlalchemy``, ``app.core.db``, or settings import is allowed
    in the module source. Asserts via Python's AST so docstring /
    comment mentions of those names do not false-positive.
    """
    import ast

    import app.modules.ev_charging.parser as parser_mod

    src = Path(parser_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)

    forbidden_prefixes = ("sqlalchemy", "app.core.db", "app.core.config")
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)

    violations = [
        name
        for name in imported
        if any(name == p or name.startswith(p + ".") for p in forbidden_prefixes)
    ]
    assert not violations, (
        f"parser.py must not import {forbidden_prefixes!r}; found {violations!r}"
    )

"""T02 — DATEX II v3 catalog + status parsers (pure functions).

Streaming parsers for the two ``data.gov.lt/datasets/1854`` feeds
published by Via Lietuva:

- ``EnergyInfrastructureTablePublication`` (catalog: site / station /
  connector master data, ~17 MB)
- ``EnergyInfrastructureStatusPublication`` (per-connector live status)

Both functions are file-in / dataclass-out: no DB, no SQLAlchemy, no
settings import. The catalog ingest service (T03) and the status ingest
service (T04) consume these generators and own the upsert / append
side-effects.

Design choices (per design.md § Data model + T02 task spec):

- ``lxml.iterparse`` with explicit namespace-aware tag matching. The
  element is cleared after each station to keep memory flat
  (~constant) at the 17 MB feed size — the standard ``lxml`` streaming
  idiom (https://lxml.de/parsing.html#modifying-the-tree).
- ``CatalogStationDTO.raw_xml_hash`` is the SHA-256 digest of the
  canonical (C14N exclusive) bytes of the station's XML subtree.
  Canonical form is deterministic across parses of the same fixture
  bytes — the T03 idempotency-skip path relies on this byte-exactness.
- Unknown ``current_type`` values (anything not in ``{'AC', 'DC'}``)
  land as ``None`` and emit exactly ONE Logfire warning per unseen
  value per parser call. The status parser yields unknown status
  strings **verbatim** (no normalisation here — that lives in the
  services layer, T04) and emits the same one-warning-per-unseen-value
  rule.
- Operator name is extracted **verbatim** from
  ``fac:name/com:values/com:value[@lang='lt']`` — no whitespace trim,
  no case normalisation, no de-duplication (Pre-resolved decision §13
  in spec.md).

The parser is **pure** in the module-discipline sense: the only
side-effects are the structured warnings via stdlib ``logging``
(``caplog``-friendly; Logfire picks them up automatically when active).
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO, TYPE_CHECKING

from lxml import etree

if TYPE_CHECKING:
    from collections.abc import Iterator

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Namespaces — DATEX II v3 (per the live vialietuva.lt feed inspected
# at /tmp/r1854b.xml and /tmp/r1854.json on 2026-05-11).
# ---------------------------------------------------------------------------

NS = {
    "com": "https://datex2.eu/schema/3/common",
    "egi": "https://datex2.eu/schema/3/energyInfrastructure",
    "fac": "https://datex2.eu/schema/3/facilities",
    "loc": "https://datex2.eu/schema/3/locationReferencing",
    "d2": "https://datex2.eu/schema/3/d2Payload",
    # ``pat`` is the patterns namespace; reserved for future use per the
    # T02 task description's namespace-map mention.
    "pat": "https://datex2.eu/schema/3/parking",
}


def _q(prefix: str, localname: str) -> str:
    """Return a Clark-notation ``{ns}local`` tag for the given prefix."""
    return f"{{{NS[prefix]}}}{localname}"


# Pre-computed tag constants — keeps the hot iterparse loop allocation-free.
_TAG_SITE = _q("egi", "energyInfrastructureSite")
_TAG_SITE_STATUS = _q("egi", "energyInfrastructureSiteStatus")

# Known whitelists (per spec REQ-3 / REQ-4 acceptance).
KNOWN_CURRENT_TYPES = frozenset({"AC", "DC"})
KNOWN_STATUS_VALUES = frozenset(
    {"AVAILABLE", "OCCUPIED", "OUT_OF_SERVICE", "REMOVED", "UNKNOWN"}
)


# ---------------------------------------------------------------------------
# DTOs
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class CatalogConnectorDTO:
    """One row of ``ev_connector`` payload — pre-DB.

    ``connector_index`` is the 1-based document-order index of the
    connector within its ``egi:refillPoint`` parent (mirrors the status
    feed's explicit ``connectorIndex`` attribute).

    ``current_type`` is one of ``"AC"`` / ``"DC"`` / ``None`` — unknown
    values from the publisher are coerced to ``None`` and surfaced via
    a single Logfire warning per unseen value per parser call.
    """

    connector_index: int
    connector_type: str | None = None
    power_kw: Decimal | None = None
    current_type: str | None = None
    voltage: int | None = None
    amperage: int | None = None
    last_updated: datetime | None = None


@dataclass(slots=True)
class CatalogStationDTO:
    """One row of ``ev_station`` payload + nested connectors — pre-DB.

    ``operator_name`` is **verbatim** from the publisher (Pre-resolved
    decision §13): no whitespace trim, no case fold.

    ``raw_xml_hash`` is the SHA-256 digest of the C14N (exclusive)
    canonical bytes of the station's XML subtree. Two parses of the
    same fixture bytes MUST produce byte-identical hashes — the T03
    catalog-idempotency-skip path depends on this contract.
    """

    site_id: str
    station_id: str
    raw_xml_hash: bytes
    site_version: str | None = None
    station_version: str | None = None
    operator_name: str | None = None
    operator_phone: str | None = None
    operator_url: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    address: str | None = None
    municipality: str | None = None
    county: str | None = None
    last_updated: datetime | None = None
    connectors: list[CatalogConnectorDTO] = field(default_factory=list)


@dataclass(slots=True)
class StatusRowDTO:
    """One row of ``ev_status_snapshot`` payload — pre-DB.

    ``status`` is the **verbatim** publisher value (the services layer
    in T04 owns normalisation). Unknown values trigger one warning per
    unseen value per parser call.

    ``observed_at`` comes from the site-level ``fac:lastUpdated``
    timestamp (per the live status feed structure; per-connector
    timestamps are not published).
    """

    site_id: str
    station_id: str
    connector_index: int
    status: str
    observed_at: datetime


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _text_or_none(element: etree._Element | None) -> str | None:
    """Return ``element.text`` (verbatim, no trim) or ``None``."""
    if element is None:
        return None
    return element.text


def _stripped_or_none(element: etree._Element | None) -> str | None:
    """Return ``element.text.strip()`` or ``None`` — used for numeric
    fields where leading/trailing whitespace would break parsing."""
    if element is None or element.text is None:
        return None
    text = element.text.strip()
    return text or None


def _int_or_none(element: etree._Element | None) -> int | None:
    text = _stripped_or_none(element)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _decimal_or_none(element: etree._Element | None) -> Decimal | None:
    text = _stripped_or_none(element)
    if text is None:
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _float_or_none(element: etree._Element | None) -> float | None:
    text = _stripped_or_none(element)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _datetime_or_none(element: etree._Element | None) -> datetime | None:
    text = _stripped_or_none(element)
    if text is None:
        return None
    # DATEX II uses ISO-8601 with offset, e.g. ``2026-05-12T09:00:00+03:00``.
    # ``datetime.fromisoformat`` handles the offset on Python 3.11+.
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _extract_operator_name(provider: etree._Element | None) -> str | None:
    """REQ-3 acceptance: operator name extracted **verbatim** from
    ``fac:name/com:values/com:value[@lang='lt']`` (Pre-resolved
    decision §13).

    The publisher does not always emit a ``com:value`` with
    ``lang='lt'`` — in that case we fall back to the first available
    ``com:value`` text (still verbatim, no normalisation).
    """
    if provider is None:
        return None
    # Prefer lang="lt"
    lt_node = provider.find("./fac:name/com:values/com:value[@lang='lt']", NS)
    if lt_node is not None and lt_node.text is not None:
        return lt_node.text
    # Fallback: first com:value
    any_node = provider.find("./fac:name/com:values/com:value", NS)
    if any_node is not None and any_node.text is not None:
        return any_node.text
    return None


def _station_canonical_bytes(station: etree._Element) -> bytes:
    """Return SHA-256-hashable canonical bytes for the station subtree.

    Uses C14N 1.0 (exclusive=True) which produces a deterministic
    byte form independent of ancestor namespace declarations — that is
    what makes the hash stable across parses of identical XML.
    """
    return etree.tostring(station, method="c14n", exclusive=True)


def _sha256_station(station: etree._Element) -> bytes:
    return hashlib.sha256(_station_canonical_bytes(station)).digest()


# ---------------------------------------------------------------------------
# Catalog parser
# ---------------------------------------------------------------------------


def _parse_connector(
    connector: etree._Element,
    index: int,
    seen_unknown_current_types: set[str],
) -> CatalogConnectorDTO:
    """Build one ``CatalogConnectorDTO`` from a connector subtree.

    Unknown ``current_type`` values (anything not in ``{'AC','DC'}``)
    land as ``None`` and emit ONE warning per unseen value per call
    (tracked via the ``seen_unknown_current_types`` accumulator owned
    by the parent ``parse_catalog_stream`` invocation).
    """
    connector_type = _text_or_none(connector.find("./egi:connectorType", NS))
    power_kw = _decimal_or_none(connector.find("./egi:maxPowerAtSocket", NS))
    raw_current = _stripped_or_none(connector.find("./egi:currentType", NS))
    voltage = _int_or_none(connector.find("./egi:voltage", NS))
    amperage = _int_or_none(connector.find("./egi:amperage", NS))
    last_updated = _datetime_or_none(connector.find("./egi:lastUpdated", NS))

    current_type: str | None = None
    if raw_current is not None:
        if raw_current in KNOWN_CURRENT_TYPES:
            current_type = raw_current
        else:
            current_type = None
            if raw_current not in seen_unknown_current_types:
                seen_unknown_current_types.add(raw_current)
                logger.warning(
                    "ev_charging.parser: unknown current_type "
                    "value %r — coercing to NULL",
                    raw_current,
                )

    return CatalogConnectorDTO(
        connector_index=index,
        connector_type=connector_type,
        power_kw=power_kw,
        current_type=current_type,
        voltage=voltage,
        amperage=amperage,
        last_updated=last_updated,
    )


def _parse_station(
    site: etree._Element,
    seen_unknown_current_types: set[str],
) -> CatalogStationDTO | None:
    """Build one ``CatalogStationDTO`` from a site subtree.

    Returns ``None`` if the site has no ``egi:energyInfrastructureStation``
    child or no ``id`` (defensive — both are NOT NULL on the DB side).
    """
    site_id = site.get("id")
    site_version = site.get("version")
    station = site.find("./egi:energyInfrastructureStation", NS)
    if site_id is None or station is None:
        return None

    station_id = station.get("id")
    station_version = station.get("version")
    if station_id is None:
        return None

    provider = station.find("./egi:energyProvider", NS)
    operator_name = _extract_operator_name(provider)
    operator_phone: str | None = None
    operator_url: str | None = None
    if provider is not None:
        operator_phone = _stripped_or_none(provider.find("./fac:telephoneNumber", NS))
        operator_url = _stripped_or_none(
            provider.find("./fac:linkToGeneralInformation", NS)
        )

    lat_node = station.find(
        "./egi:siteLocation/loc:pointByCoordinates/loc:pointCoordinates/loc:latitude",
        NS,
    )
    lng_node = station.find(
        "./egi:siteLocation/loc:pointByCoordinates/loc:pointCoordinates/loc:longitude",
        NS,
    )
    latitude = _float_or_none(lat_node)
    longitude = _float_or_none(lng_node)

    # Address / municipality / county — DATEX II permits these as
    # optional descriptor children of the station; the LT publisher
    # does not populate them today (verified against /tmp/r1854b.xml
    # on 2026-05-11; surfaced in notes.md). The parser still looks for
    # them so when the publisher adds them, the schema is already wired.
    address = _stripped_or_none(station.find("./egi:address", NS))
    municipality = _stripped_or_none(station.find("./egi:municipality", NS))
    county = _stripped_or_none(station.find("./egi:county", NS))
    last_updated = _datetime_or_none(station.find("./egi:lastUpdated", NS))

    # Connectors — 1-based document-order index across all refillPoints
    # of this station (matches the status feed's explicit
    # ``connectorIndex="1"``, ``"2"``, ... numbering).
    connectors: list[CatalogConnectorDTO] = []
    next_index = 1
    for refill_point in station.findall("./egi:refillPoint", NS):
        for connector in refill_point.findall("./egi:connector", NS):
            connectors.append(
                _parse_connector(connector, next_index, seen_unknown_current_types)
            )
            next_index += 1

    raw_xml_hash = _sha256_station(site)

    return CatalogStationDTO(
        site_id=site_id,
        site_version=site_version,
        station_id=station_id,
        station_version=station_version,
        operator_name=operator_name,
        operator_phone=operator_phone,
        operator_url=operator_url,
        latitude=latitude,
        longitude=longitude,
        address=address,
        municipality=municipality,
        county=county,
        last_updated=last_updated,
        connectors=connectors,
        raw_xml_hash=raw_xml_hash,
    )


def parse_catalog_stream(
    source: str | Path | IO[bytes],
) -> Iterator[CatalogStationDTO]:
    """Stream-parse a DATEX II EnergyInfrastructureTablePublication feed.

    Yields one ``CatalogStationDTO`` per
    ``egi:energyInfrastructureSite`` element. Uses ``lxml.iterparse``
    with ``element.clear()`` after each station to keep memory flat
    at the 17 MB live feed size.

    ``source`` is a file path (``str``/``Path``) or a binary file-like
    object — anything ``lxml.etree.iterparse`` accepts.

    Side-effects (parser purity boundary, per CLAUDE.md):
    - stdlib ``logging.WARNING`` (one per unseen ``current_type`` per
      call). No DB writes, no network, no settings reads.
    """
    seen_unknown_current_types: set[str] = set()
    src: str | IO[bytes] = str(source) if isinstance(source, Path) else source

    context = etree.iterparse(src, events=("end",), tag=_TAG_SITE)
    for _event, site in context:
        try:
            dto = _parse_station(site, seen_unknown_current_types)
        except Exception:  # pragma: no cover — defensive
            # Re-raise; the services layer wraps the run with audit-row
            # error capture (T03).
            raise
        if dto is not None:
            yield dto
        # Memory-flat: drop the parsed site and any earlier siblings.
        site.clear()
        while site.getprevious() is not None:
            parent = site.getparent()
            if parent is None:
                break
            del parent[0]


# ---------------------------------------------------------------------------
# Status parser
# ---------------------------------------------------------------------------


def _parse_site_status_rows(
    site_status: etree._Element,
    seen_unknown_status_values: set[str],
) -> Iterator[StatusRowDTO]:
    site_id = site_status.get("id")
    if site_id is None:
        return
    observed_at = _datetime_or_none(site_status.find("./fac:lastUpdated", NS))
    for station in site_status.findall("./egi:energyInfrastructureStationStatus", NS):
        station_id = station.get("id")
        if station_id is None or observed_at is None:
            continue
        for rp_status in station.findall("./egi:refillPointStatus", NS):
            idx_attr = rp_status.get("connectorIndex")
            if idx_attr is None:
                continue
            try:
                connector_index = int(idx_attr)
            except ValueError:
                continue
            status_text = _stripped_or_none(rp_status.find("./egi:status", NS))
            if status_text is None:
                continue
            if (
                status_text not in KNOWN_STATUS_VALUES
                and status_text not in seen_unknown_status_values
            ):
                seen_unknown_status_values.add(status_text)
                logger.warning(
                    "ev_charging.parser: unknown status value %r "
                    "— yielding verbatim (services layer normalises)",
                    status_text,
                )
            yield StatusRowDTO(
                site_id=site_id,
                station_id=station_id,
                connector_index=connector_index,
                status=status_text,
                observed_at=observed_at,
            )


def parse_status_stream(
    source: str | Path | IO[bytes],
) -> Iterator[StatusRowDTO]:
    """Stream-parse a DATEX II EnergyInfrastructureStatusPublication feed.

    Yields one ``StatusRowDTO`` per ``egi:refillPointStatus``. Memory
    is bounded via ``element.clear()`` after each site-status block
    (the status feed is smaller than the catalog but we apply the
    same idiom for consistency).

    Side-effects: stdlib ``logging.WARNING`` (one per unseen status
    value per call); no DB / network / settings.
    """
    seen_unknown_status_values: set[str] = set()
    src: str | IO[bytes] = str(source) if isinstance(source, Path) else source

    context = etree.iterparse(src, events=("end",), tag=_TAG_SITE_STATUS)
    for _event, site_status in context:
        yield from _parse_site_status_rows(site_status, seen_unknown_status_values)
        site_status.clear()
        while site_status.getprevious() is not None:
            parent = site_status.getparent()
            if parent is None:
                break
            del parent[0]


__all__ = [
    "KNOWN_CURRENT_TYPES",
    "KNOWN_STATUS_VALUES",
    "CatalogConnectorDTO",
    "CatalogStationDTO",
    "StatusRowDTO",
    "parse_catalog_stream",
    "parse_status_stream",
]

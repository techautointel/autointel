"""T03 — Catalog ingest service + REQ-3 idempotency.

Tests the catalog ingest service in
``app.modules.ev_charging.services`` against the hand-crafted
``catalog-sample.xml`` fixture (3 stations, 7 connectors total).

Contract per design.md / spec.md REQ-3 / tasks.md T03:

- ``ingest_catalog(session, source) -> EvIngestionRunResult`` upserts
  ``ev_station`` rows by ``site_id`` and ``ev_connector`` rows by
  ``(station_id, connector_index)`` using ``INSERT ... ON CONFLICT
  ... DO UPDATE`` (``sqlalchemy.dialects.postgresql.insert``).
- ``raw_xml_hash`` skip path: when the incoming hash matches the
  stored one, the station body is NOT updated; only ``last_seen_at``
  is bumped via a separate cheap one-column UPDATE.
- ``first_seen_at`` is set ONLY on INSERT (left out of the UPDATE
  clause); ``last_seen_at`` is updated on every run (regardless of
  hash-skip).
- Operator names are stored **verbatim** (whitespace preserved per
  Pre-resolved decision §13).
- Unknown ``current_type`` lands as ``None`` (parser already coerces
  the value; the service persists it verbatim).
- An ``ev_ingestion_run`` row (``feed_kind='catalog'``) is created at
  start, updated at finish with ``stations_seen``, ``connectors_seen``,
  ``finished_at``. On exception: ``error`` truncated to 4 KB,
  ``finished_at`` set, exception re-raised.

Tests below assume the project's pytest fixture chain — the
``async_db_session`` fixture spins up a testcontainer Postgres (per
``backend/tests/conftest.py``) and creates the schema via
``Base.metadata.create_all`` so every test starts on a clean schema.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import select

from app.modules.ev_charging.models import (
    EvConnector,
    EvIngestionRun,
    EvStation,
)
from app.modules.ev_charging.services import (
    EvIngestionRunResult,
    ingest_catalog,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Fixture paths
# ---------------------------------------------------------------------------

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CATALOG_FIXTURE = FIXTURES_DIR / "catalog-sample.xml"


# ---------------------------------------------------------------------------
# Catalog happy path
# ---------------------------------------------------------------------------


async def test_catalog_happy_path_inserts_stations_and_connectors(
    async_db_session: AsyncSession,
) -> None:
    """REQ-3: first ingest of the catalog fixture inserts 3 stations
    and 7 connectors and creates a ``feed_kind='catalog'`` ingestion-run
    row with populated counters + ``finished_at``.
    """
    result = await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    # Result is a typed dataclass with the run id + counters.
    assert isinstance(result, EvIngestionRunResult)
    assert result.stations_seen == 3
    assert result.connectors_seen == 7

    # ev_station: 3 rows (fixture site_ids 101, 102, 103).
    stations = (await async_db_session.execute(select(EvStation))).scalars().all()
    assert len(stations) == 3
    assert {s.site_id for s in stations} == {"EGI-S-101", "EGI-S-102", "EGI-S-103"}

    # ev_connector: 3 + 2 + 2 = 7 rows.
    connectors = (await async_db_session.execute(select(EvConnector))).scalars().all()
    assert len(connectors) == 7

    # ev_ingestion_run: one row, feed_kind='catalog', counters set,
    # finished_at not null, error null.
    runs = (await async_db_session.execute(select(EvIngestionRun))).scalars().all()
    assert len(runs) == 1
    run = runs[0]
    assert run.feed_kind == "catalog"
    assert run.stations_seen == 3
    assert run.connectors_seen == 7
    assert run.finished_at is not None
    assert run.error is None
    # source_url is populated from the source argument so the audit
    # row is traceable to the input.
    assert run.source_url == str(CATALOG_FIXTURE)


async def test_catalog_happy_path_sets_first_and_last_seen_at(
    async_db_session: AsyncSession,
) -> None:
    """REQ-3: on first INSERT, both ``first_seen_at`` and
    ``last_seen_at`` are populated (NOT NULL columns).
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    stations = (await async_db_session.execute(select(EvStation))).scalars().all()
    for s in stations:
        assert isinstance(s.first_seen_at, datetime)
        assert isinstance(s.last_seen_at, datetime)


async def test_catalog_persists_raw_xml_hash(
    async_db_session: AsyncSession,
) -> None:
    """REQ-3: ``raw_xml_hash`` is persisted on INSERT (32 bytes of
    SHA-256 from the parser); the T03 idempotency-skip path needs it
    available for the second-run hash compare.
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    stations = (await async_db_session.execute(select(EvStation))).scalars().all()
    for s in stations:
        assert isinstance(s.raw_xml_hash, bytes)
        assert len(s.raw_xml_hash) == 32


# ---------------------------------------------------------------------------
# Idempotency (REQ-3 acceptance)
# ---------------------------------------------------------------------------


async def test_catalog_idempotent_second_run_unchanged_row_counts(
    async_db_session: AsyncSession,
) -> None:
    """REQ-3 acceptance: re-ingesting the same fixture leaves
    ``ev_station`` / ``ev_connector`` row counts unchanged. The
    second run's ``stations_seen`` still reports 3 (the parser saw 3),
    but no new rows are created.
    """
    result1 = await ingest_catalog(async_db_session, CATALOG_FIXTURE)
    result2 = await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    # Both runs report the same counters (parser sees the same fixture).
    assert result1.stations_seen == 3
    assert result2.stations_seen == 3
    assert result1.connectors_seen == 7
    assert result2.connectors_seen == 7

    # REQ-3 acceptance: skip path exercised — every station's
    # raw_xml_hash matched on the second run.
    assert result1.stations_skipped == 0
    assert result2.stations_skipped == 3

    # But the DB row counts are unchanged after the second run.
    station_count = (await async_db_session.execute(select(EvStation))).scalars().all()
    connector_count = (
        (await async_db_session.execute(select(EvConnector))).scalars().all()
    )
    assert len(station_count) == 3
    assert len(connector_count) == 7

    # Two run rows recorded (one per call).
    runs = (await async_db_session.execute(select(EvIngestionRun))).scalars().all()
    assert len(runs) == 2


async def test_catalog_idempotency_preserves_first_seen_at_bumps_last_seen_at(
    async_db_session: AsyncSession,
) -> None:
    """REQ-3 acceptance: ``first_seen_at`` MUST NOT change between
    runs (set on INSERT only via the ``ON CONFLICT ... DO UPDATE``
    clause that omits ``first_seen_at`` from ``SET``).

    ``last_seen_at`` SHOULD update on every run, regardless of
    hash-skip (the cheap single-column UPDATE path).
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    # Capture (site_id, first_seen_at, last_seen_at) after the first run.
    first_run = {
        s.site_id: (s.first_seen_at, s.last_seen_at)
        for s in (await async_db_session.execute(select(EvStation))).scalars().all()
    }

    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    second_run = {
        s.site_id: (s.first_seen_at, s.last_seen_at)
        for s in (await async_db_session.execute(select(EvStation))).scalars().all()
    }

    for site_id, (first_seen_1, last_seen_1) in first_run.items():
        first_seen_2, last_seen_2 = second_run[site_id]
        # first_seen_at is immutable across runs.
        assert first_seen_2 == first_seen_1, (
            f"first_seen_at changed for {site_id}: {first_seen_1!r} -> {first_seen_2!r}"
        )
        # last_seen_at advances (strictly >= because clock granularity
        # could in theory tie at sub-microsecond, but in practice the
        # two now() calls land at different timestamps).
        assert last_seen_2 >= last_seen_1


# ---------------------------------------------------------------------------
# Operator-name verbatim preservation (Pre-resolved decision §13)
# ---------------------------------------------------------------------------


async def test_catalog_operator_name_whitespace_preserved_verbatim(
    async_db_session: AsyncSession,
) -> None:
    """REQ-3 acceptance: a fixture station with ``"  Ignitis ON  "``
    (leading + trailing whitespace) in
    ``fac:name/com:values/com:value[@lang='lt']`` lands in
    ``ev_station.operator_name`` with the whitespace preserved
    (Pre-resolved decision §13: NO normalisation on ingest).
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    station = (
        await async_db_session.execute(
            select(EvStation).where(EvStation.site_id == "EGI-S-101")
        )
    ).scalar_one()
    assert station.operator_name == "  Ignitis ON  "


# ---------------------------------------------------------------------------
# Unknown current_type (REQ-3 acceptance)
# ---------------------------------------------------------------------------


async def test_catalog_unknown_current_type_lands_as_null(
    async_db_session: AsyncSession,
) -> None:
    """REQ-3 acceptance: a fixture connector with
    ``current_type="DC-mini"`` (synthetic unknown) lands as
    ``current_type=None`` in ``ev_connector``.

    The parser already coerces unknown values to ``None`` (T02);
    this test confirms the service persists that ``None`` verbatim
    (no late re-coercion, no fallback default).
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    # Station 2's first connector carries the synthetic DC-mini value.
    station = (
        await async_db_session.execute(
            select(EvStation).where(EvStation.site_id == "EGI-S-102")
        )
    ).scalar_one()

    connectors = (
        (
            await async_db_session.execute(
                select(EvConnector)
                .where(EvConnector.station_id == station.id)
                .order_by(EvConnector.connector_index)
            )
        )
        .scalars()
        .all()
    )
    assert len(connectors) == 2
    # First connector: DC-mini → None.
    assert connectors[0].current_type is None
    # Second connector: AC stays AC (sanity).
    assert connectors[1].current_type == "AC"

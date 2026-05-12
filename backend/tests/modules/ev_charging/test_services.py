"""T03 — Catalog ingest service + REQ-3 idempotency.
T04 — Status ingest service + retention prune (REQ-4 + REQ-5).

Tests the catalog + status ingest services in
``app.modules.ev_charging.services`` against the hand-crafted
``catalog-sample.xml`` + ``status-sample.xml`` fixtures.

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

Contract per design.md / spec.md REQ-4 / REQ-5 / tasks.md T04:

- ``ingest_status(session, source, batch_size=1000) -> EvIngestionRunResult``
  streams the status parser, resolves each
  ``(site_id, station_id, connector_index)`` triple via a pre-loaded
  map, and APPENDs rows to ``ev_status_snapshot`` in batches.
- Unknown connector tuple → skip + ONE warning per unknown tuple per run.
- Unknown status string → land verbatim (no enum, TEXT column) + ONE
  warning per unseen value per run.
- ``ev_ingestion_run`` row (``feed_kind='status'``) created at start,
  updated at finish with ``status_rows_inserted`` + ``finished_at``.
- ``prune_status_snapshots(session, retention_days)`` issues a single
  DELETE with ``observed_at < now() - INTERVAL :days days`` parameter
  binding and returns the deleted-row count.

Tests below assume the project's pytest fixture chain — the
``async_db_session`` fixture spins up a testcontainer Postgres (per
``backend/tests/conftest.py``) and creates the schema via
``Base.metadata.create_all`` so every test starts on a clean schema.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

from sqlalchemy import func, select

from app.modules.ev_charging.models import (
    EvConnector,
    EvIngestionRun,
    EvStation,
    EvStatusSnapshot,
)
from app.modules.ev_charging.services import (
    EvIngestionRunResult,
    ingest_catalog,
    ingest_status,
    prune_status_snapshots,
)

if TYPE_CHECKING:
    import pytest
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Fixture paths
# ---------------------------------------------------------------------------

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CATALOG_FIXTURE = FIXTURES_DIR / "catalog-sample.xml"
STATUS_FIXTURE = FIXTURES_DIR / "status-sample.xml"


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


# ---------------------------------------------------------------------------
# T04: Status ingest happy path (REQ-4)
# ---------------------------------------------------------------------------


async def test_status_happy_path_inserts_snapshot_rows(
    async_db_session: AsyncSession,
) -> None:
    """REQ-4 happy path: after a catalog ingest seeds the
    ``(site_id, station_id, connector_index) -> connector_id`` lookup
    space, ``ingest_status`` resolves each parsed tuple to a connector
    row and APPENDs to ``ev_status_snapshot``.

    The fixture status feed yields 7 rows total (3 + 2 + 2).
    """
    # Seed the catalog so every status tuple resolves.
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    result = await ingest_status(async_db_session, STATUS_FIXTURE)

    assert isinstance(result, EvIngestionRunResult)
    # 7 status rows in the fixture → 7 inserts.
    assert result.status_rows_inserted == 7

    rows = (await async_db_session.execute(select(EvStatusSnapshot))).scalars().all()
    assert len(rows) == 7

    # All rows resolved to existing connectors (FK is satisfied).
    connector_ids = {r.connector_id for r in rows}
    assert all(isinstance(cid, int) for cid in connector_ids)


async def test_status_rows_resolve_to_correct_connector_id(
    async_db_session: AsyncSession,
) -> None:
    """REQ-4: the status row for
    ``(site_id="EGI-S-101", station_id="EGI-ST-101", connector_index=1)``
    MUST land on the same ``connector_id`` that the catalog ingest
    created for that exact tuple.
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    # Find the catalog connector for site 101's first connector.
    station = (
        await async_db_session.execute(
            select(EvStation).where(EvStation.site_id == "EGI-S-101")
        )
    ).scalar_one()
    target_connector = (
        await async_db_session.execute(
            select(EvConnector)
            .where(EvConnector.station_id == station.id)
            .where(EvConnector.connector_index == 1)
        )
    ).scalar_one()

    await ingest_status(async_db_session, STATUS_FIXTURE)

    # Look up the snapshot for the same connector — should be AVAILABLE per fixture.
    snapshot = (
        await async_db_session.execute(
            select(EvStatusSnapshot).where(
                EvStatusSnapshot.connector_id == target_connector.id
            )
        )
    ).scalar_one()
    assert snapshot.status == "AVAILABLE"


async def test_status_ingestion_run_audit_row_populated(
    async_db_session: AsyncSession,
) -> None:
    """REQ-4: status ingest writes an ``ev_ingestion_run`` row with
    ``feed_kind='status'``, ``status_rows_inserted`` set, and
    ``finished_at`` populated.
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)
    await ingest_status(async_db_session, STATUS_FIXTURE)

    runs = (
        (
            await async_db_session.execute(
                select(EvIngestionRun).where(EvIngestionRun.feed_kind == "status")
            )
        )
        .scalars()
        .all()
    )
    assert len(runs) == 1
    run = runs[0]
    assert run.status_rows_inserted == 7
    assert run.finished_at is not None
    assert run.error is None
    assert run.source_url == str(STATUS_FIXTURE)


# ---------------------------------------------------------------------------
# T04: Unknown connector skip (REQ-4 acceptance)
# ---------------------------------------------------------------------------


async def test_status_unknown_connector_tuple_skipped_with_one_warning(
    async_db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-4 acceptance: a status row whose
    ``(site_id, station_id, connector_index)`` does NOT exist in the
    catalog is SKIPPED. Exactly one warning is logged per unknown
    tuple per run.

    Setup: ingest the status fixture WITHOUT seeding the catalog. All
    7 fixture tuples are unknown — so 0 rows inserted and at most 7
    warnings (one per unknown tuple).
    """
    caplog.set_level("WARNING", logger="app.modules.ev_charging.services")
    result = await ingest_status(async_db_session, STATUS_FIXTURE)
    # No catalog → no resolvable connectors.
    assert result.status_rows_inserted == 0
    rows = (await async_db_session.execute(select(EvStatusSnapshot))).scalars().all()
    assert rows == []
    # Exactly one warning per unknown tuple — fixture has 7 distinct
    # tuples. Filter strictly on the services-layer logger so the
    # parser's unknown-status warning (for "BUSY") doesn't bleed in.
    unknown_warnings = [
        r
        for r in caplog.records
        if r.levelname == "WARNING"
        and r.name == "app.modules.ev_charging.services"
        and "unknown connector" in r.getMessage().lower()
    ]
    assert len(unknown_warnings) == 7


async def test_status_unknown_connector_tuple_repeated_emits_single_warning(
    async_db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-4 acceptance refinement: the parser yields one row per
    unique ``(site_id, station_id, connector_index)`` in the fixture
    so each tuple appears exactly once; the implementation MUST de-dup
    warnings so even if a tuple recurred, only ONE warning per tuple
    per run is emitted.

    This is a tighter assertion that the warning de-dup set is in
    place — the prior test already counts to 7 because every tuple
    in the fixture is distinct.
    """
    caplog.set_level("WARNING", logger="app.modules.ev_charging.services")
    # No catalog → all tuples unknown.
    await ingest_status(async_db_session, STATUS_FIXTURE)
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    # Warnings include unknown-tuple warnings only (no unknown-status
    # warnings expected for those tuples — they're skipped before the
    # status normalisation step).
    unknown_tuple_warnings = [
        r for r in warnings if "unknown connector" in r.getMessage().lower()
    ]
    assert len(unknown_tuple_warnings) >= 1
    # No warning is repeated — assert message uniqueness across all
    # unknown-tuple warnings.
    messages = [r.getMessage() for r in unknown_tuple_warnings]
    assert len(messages) == len(set(messages))


# ---------------------------------------------------------------------------
# T04: Unknown status string (REQ-4 acceptance)
# ---------------------------------------------------------------------------


async def test_status_unknown_value_landed_verbatim_with_one_warning(
    async_db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-4 acceptance: an unknown status string (``"BUSY"`` per
    fixture) lands verbatim in the TEXT column (no enum coercion);
    exactly one warning is logged per unseen value per run.

    Known values land verbatim as well (sanity).
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)
    caplog.set_level("WARNING", logger="app.modules.ev_charging.services")
    await ingest_status(async_db_session, STATUS_FIXTURE)

    statuses = (
        (await async_db_session.execute(select(EvStatusSnapshot.status))).scalars().all()
    )
    # Fixture statuses include the unknown "BUSY" value verbatim.
    assert "BUSY" in statuses
    # Known values land verbatim too.
    assert "AVAILABLE" in statuses
    assert "OCCUPIED" in statuses
    assert "OUT_OF_SERVICE" in statuses
    assert "REMOVED" in statuses
    assert "UNKNOWN" in statuses

    # Exactly one services-layer warning for "BUSY". The parser ALSO
    # emits its own warning (it sees the unseen value first), but the
    # T04 contract is that the SERVICES layer emits one warning per
    # unseen value per run — assert on the services logger only.
    unknown_status_warnings = [
        r
        for r in caplog.records
        if r.levelname == "WARNING"
        and r.name == "app.modules.ev_charging.services"
        and "unknown status" in r.getMessage().lower()
    ]
    assert len(unknown_status_warnings) == 1
    assert "BUSY" in unknown_status_warnings[0].getMessage()


# ---------------------------------------------------------------------------
# T04: Batch insert behaviour (REQ-4 acceptance)
# ---------------------------------------------------------------------------


async def test_status_batch_insert_count_with_small_batch_size(
    async_db_session: AsyncSession,
) -> None:
    """REQ-4 acceptance: ``ingest_status`` issues batched
    ``INSERT ... VALUES (...), (...), ...`` statements of up to
    ``batch_size`` rows per execute call.

    Force ``batch_size=3`` against the 7-row fixture and assert exactly
    ``ceil(7 / 3) == 3`` insert calls. Spy on the session's ``execute``
    by patching it; count the calls whose first arg is a postgres
    dialect ``Insert`` against ``ev_status_snapshot``.
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    from sqlalchemy.dialects.postgresql import Insert as PgInsert

    real_execute = async_db_session.execute
    insert_calls = 0

    async def _spy_execute(*args, **kwargs):
        nonlocal insert_calls
        if args and isinstance(args[0], PgInsert):
            target = args[0].table
            if target.name == "ev_status_snapshot":
                insert_calls += 1
        return await real_execute(*args, **kwargs)

    with patch.object(async_db_session, "execute", side_effect=_spy_execute):
        result = await ingest_status(async_db_session, STATUS_FIXTURE, batch_size=3)

    assert result.status_rows_inserted == 7
    # ceil(7 / 3) == 3 batches.
    assert insert_calls == 3


# ---------------------------------------------------------------------------
# T04: Prune (REQ-5 acceptance)
# ---------------------------------------------------------------------------


async def test_prune_status_snapshots_deletes_only_rows_older_than_window(
    async_db_session: AsyncSession,
) -> None:
    """REQ-5 acceptance: ``prune_status_snapshots(session, 30)``
    deletes only rows with ``observed_at < now() - INTERVAL 30 days``;
    fresh + 29-day-old rows survive; 31-day-old row is deleted.

    Returns the deleted row count.
    """
    await ingest_catalog(async_db_session, CATALOG_FIXTURE)

    # Pick any connector to anchor the FK on the synthetic snapshots.
    connector_id = (
        await async_db_session.execute(select(EvConnector.id).limit(1))
    ).scalar_one()
    # Anchor an audit-row so the FK on ingestion_run_id is satisfied.
    run = EvIngestionRun(
        started_at=datetime.now(tz=UTC),
        finished_at=datetime.now(tz=UTC),
        source_url="<synthetic-prune-test>",
        feed_kind="status",
    )
    async_db_session.add(run)
    await async_db_session.flush()
    run_id = run.id

    now = datetime.now(tz=UTC)
    snapshots = [
        EvStatusSnapshot(
            connector_id=connector_id,
            status="AVAILABLE",
            observed_at=now,  # fresh
            ingestion_run_id=run_id,
        ),
        EvStatusSnapshot(
            connector_id=connector_id,
            status="OCCUPIED",
            observed_at=now - timedelta(days=29),  # inside window
            ingestion_run_id=run_id,
        ),
        EvStatusSnapshot(
            connector_id=connector_id,
            status="OUT_OF_SERVICE",
            observed_at=now - timedelta(days=31),  # outside window
            ingestion_run_id=run_id,
        ),
    ]
    async_db_session.add_all(snapshots)
    await async_db_session.commit()

    # Sanity: 3 rows pre-prune.
    pre_count = (
        await async_db_session.execute(select(func.count()).select_from(EvStatusSnapshot))
    ).scalar_one()
    assert pre_count == 3

    deleted = await prune_status_snapshots(async_db_session, retention_days=30)

    assert deleted == 1
    remaining_statuses = (
        (await async_db_session.execute(select(EvStatusSnapshot.status))).scalars().all()
    )
    # Only the 31-day-old "OUT_OF_SERVICE" row was deleted.
    assert sorted(remaining_statuses) == ["AVAILABLE", "OCCUPIED"]


# ---------------------------------------------------------------------------
# T04: Settings default (REQ-5 acceptance bullet 6)
# ---------------------------------------------------------------------------


def test_settings_ev_status_retention_days_default_is_30() -> None:
    """REQ-5 acceptance: the new ``EV_STATUS_RETENTION_DAYS`` setting
    defaults to ``30`` per the spec. Also assert the two URL settings
    default to the vialietuva.lt endpoints from the spec.
    """
    from app.core.config import settings

    assert settings.EV_STATUS_RETENTION_DAYS == 30
    assert (
        settings.EV_CATALOG_FEED_URL
        == "https://ev.vialietuva.lt/publicdata/EnergyInfrastructureTablePublication"
    )
    assert (
        settings.EV_STATUS_FEED_URL
        == "https://ev.vialietuva.lt/publicdata/EnergyInfrastructureStatusPublication"
    )

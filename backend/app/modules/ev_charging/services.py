"""T03 — EV charging catalog ingest service.
T04 — EV charging status ingest + retention prune.

Implements ``ingest_catalog`` (T03), ``ingest_status`` (T04), and
``prune_status_snapshots`` (T04 / REQ-5). Query services
(``list_stations`` / ``get_station`` / stats helpers) land in T06+.

Contract per spec.md REQ-3 / design.md / tasks.md T03:

- **Run audit row first**. Insert an ``ev_ingestion_run`` row with
  ``feed_kind='catalog'``, ``source_url=str(source)``, ``started_at=now``
  BEFORE the parse loop. Commit so the row is durable even if the parse
  later raises and the outer transaction has to roll back.

- **Streaming upsert**. Iterate ``parser.parse_catalog_stream(source)``
  one ``CatalogStationDTO`` at a time:

  - SELECT the existing ``ev_station.raw_xml_hash`` by ``site_id`` (one
    cheap PK-shaped lookup).
  - If the row exists AND the stored hash equals the incoming hash:
    issue a single-column UPDATE bumping ``last_seen_at = now()``. No
    other column is rewritten. ``raw_xml_hash`` skip path exercised.
  - Otherwise: ``INSERT ... ON CONFLICT (site_id) DO UPDATE`` over the
    full column set EXCEPT ``first_seen_at`` (left out of the SET so
    the conflict-update preserves the original insert timestamp). Then
    for each connector: ``INSERT ... ON CONFLICT (station_id,
    connector_index) DO UPDATE`` over the connector's columns.

- **Counters**. ``stations_seen`` counts every station the parser
  yields (mirrors the publisher's row count); ``connectors_seen``
  is the sum of per-station connector counts. Hash-skipped stations
  still count toward ``stations_seen`` (the parser saw them) but
  contribute zero to the upsert path.

- **Finish / fail**. On clean exit, UPDATE the run row with
  ``finished_at = now()`` + the two counters, then commit. On any
  uncaught exception: roll back the session (drops in-flight upserts),
  re-open a fresh transaction, UPDATE the run row with ``error =
  truncated(str(exc), 4096)`` + ``finished_at = now()``, commit, then
  re-raise the original exception so the CLI exit code path
  (REQ-3 acceptance: non-zero on uncaught exception) surfaces.

Boundary notes:

- This service is the ONLY public symbol added by T03. Status ingest
  (T04) reuses this audit-row pattern.
- The function commits inside its own body (mirrors
  ``vehicles.services.stream_ingest`` so the audit row stays durable
  across exceptions). Callers must NOT wrap the call in their own
  transaction.

Hard implementer notes (preserved across this task's commits):

- ``first_seen_at`` is set on INSERT only. Achieved by including it in
  ``.values(first_seen_at=now)`` but NOT in ``set_={...}`` of
  ``on_conflict_do_update``. Postgres preserves the original column
  value on UPDATE.
- ``last_seen_at`` is bumped on EVERY run, regardless of hash-skip.
  The hash-skip branch issues a cheap one-column UPDATE so the
  liveness signal (``last_seen_at``) keeps advancing even when the
  station body is unchanged.
- ``raw_xml_hash`` is mirrored from the parser's DTO (SHA-256 of the
  C14N canonical bytes — deterministic across parses per T02
  contract). The compare is a Python ``==`` over ``bytes``; the
  Postgres column is ``BYTEA``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import bindparam, case, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.pagination import Page
from app.modules.ev_charging.models import (
    EvConnector,
    EvIngestionRun,
    EvStation,
    EvStatusSnapshot,
)
from app.modules.ev_charging.parser import (
    KNOWN_STATUS_VALUES,
    parse_catalog_stream,
    parse_status_stream,
)
from app.modules.ev_charging.schemas import (
    ConnectorDetail,
    RecentStatusItem,
    StationDetail,
    StationsListQuery,
    StationSummary,
)

if TYPE_CHECKING:
    from typing import IO

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.ev_charging.parser import CatalogStationDTO

logger = logging.getLogger(__name__)

# Default batch size for ``ingest_status`` inserts (REQ-4 acceptance).
# Parametrised on the public signature so tests can shrink it.
_DEFAULT_STATUS_BATCH_SIZE = 1000


# Truncate ``ev_ingestion_run.error`` to 4 KB (spec REQ-3 acceptance).
_ERROR_TRUNCATE_BYTES = 4096


@dataclass(slots=True)
class EvIngestionRunResult:
    """Return type for ``ingest_catalog`` / ``ingest_status``.

    Mirrors the columns the service writes to ``ev_ingestion_run`` so
    callers (CLI / Celery task) can surface the same numbers without
    re-SELECT-ing the audit row.

    ``stations_skipped`` is the count of stations whose incoming
    ``raw_xml_hash`` matched the stored value (the hash-skip path was
    exercised). Useful for tests + future ops dashboards; not
    persisted to ``ev_ingestion_run`` in v1 (the column doesn't
    exist).

    ``status_rows_inserted`` mirrors the persisted
    ``ev_ingestion_run.status_rows_inserted`` column populated by
    ``ingest_status`` (T04). Catalog runs leave it at ``0``.
    """

    ingestion_run_id: int
    stations_seen: int = 0
    connectors_seen: int = 0
    stations_skipped: int = 0
    status_rows_inserted: int = 0


def _now_utc() -> datetime:
    """Return a tz-aware ``datetime`` in UTC for audit-row timestamps.

    Centralised so tests + future call sites share one definition;
    matches the pattern in ``vehicles.services``.
    """
    return datetime.now(tz=UTC)


def _truncate_error(exc: BaseException) -> str:
    """Return a single-line, 4-KB-bounded summary of ``exc``.

    Mirrors the ``vehicles.services`` ``error_summary`` helper but
    inlined here to keep the EV module self-contained.
    """
    text = f"{type(exc).__name__}: {exc}".replace("\n", " ")
    return text[:_ERROR_TRUNCATE_BYTES]


def _station_insert_values(
    dto: CatalogStationDTO,
    now: datetime,
) -> dict[str, Any]:
    """Build the ``ev_station`` ``.values(...)`` dict for one DTO.

    Includes ``first_seen_at`` so the INSERT path populates it; the
    ON CONFLICT clause SET below intentionally OMITS it so the UPDATE
    path preserves the original.
    """
    return {
        "site_id": dto.site_id,
        "site_version": dto.site_version,
        "station_id": dto.station_id,
        "station_version": dto.station_version,
        "operator_name": dto.operator_name,
        "operator_phone": dto.operator_phone,
        "operator_url": dto.operator_url,
        "latitude": dto.latitude,
        "longitude": dto.longitude,
        "address": dto.address,
        "municipality": dto.municipality,
        "county": dto.county,
        "last_updated": dto.last_updated,
        "first_seen_at": now,
        "last_seen_at": now,
        "raw_xml_hash": dto.raw_xml_hash,
    }


def _connector_insert_values(
    station_db_id: int,
    connector_dto: Any,
) -> dict[str, Any]:
    """Build the ``ev_connector`` ``.values(...)`` dict for one DTO."""
    return {
        "station_id": station_db_id,
        "connector_index": connector_dto.connector_index,
        "connector_type": connector_dto.connector_type,
        "power_kw": connector_dto.power_kw,
        "current_type": connector_dto.current_type,
        "voltage": connector_dto.voltage,
        "amperage": connector_dto.amperage,
        "last_updated": connector_dto.last_updated,
    }


async def _upsert_station(
    session: AsyncSession,
    dto: CatalogStationDTO,
    now: datetime,
) -> int:
    """Upsert one station row and return its ``ev_station.id``.

    ``INSERT ... ON CONFLICT (site_id) DO UPDATE`` — the SET clause
    excludes ``first_seen_at`` so the conflict-update path preserves
    the original INSERT timestamp (REQ-3 acceptance).

    ``RETURNING id`` gives the surrogate PK whether the row was just
    inserted or was already there and got updated.
    """
    values = _station_insert_values(dto, now)
    base = pg_insert(EvStation).values(**values)
    update_columns = {
        col: base.excluded[col]
        for col in values
        # Preserve the original insert timestamp on UPDATE.
        if col != "first_seen_at"
    }
    upsert = base.on_conflict_do_update(
        index_elements=[EvStation.site_id],
        set_=update_columns,
    ).returning(EvStation.id)
    row_id = (await session.execute(upsert)).scalar_one()
    return int(row_id)


async def _bump_last_seen_at(
    session: AsyncSession,
    site_id: str,
    now: datetime,
) -> None:
    """Hash-skip path: bump ``last_seen_at`` only (cheap one-column UPDATE).

    Per spec REQ-3 acceptance: ``last_seen_at`` is updated on every
    run regardless of hash-skip. Issued via ``UPDATE ev_station SET
    last_seen_at = :now WHERE site_id = :site_id`` so the station
    body remains untouched.
    """
    await session.execute(
        update(EvStation).where(EvStation.site_id == site_id).values(last_seen_at=now)
    )


async def _upsert_connectors_for_station(
    session: AsyncSession,
    station_db_id: int,
    dto: CatalogStationDTO,
) -> int:
    """Upsert all connectors for one station; return the count upserted.

    Per-connector ``INSERT ... ON CONFLICT (station_id,
    connector_index) DO UPDATE``. We pre-build the values dict so the
    SET columns enumerate every column the upsert path mutates.

    ``UniqueConstraint(station_id, connector_index)`` is declared on
    the model (T01); the index-elements list mirrors the constraint.
    """
    if not dto.connectors:
        return 0
    inserted = 0
    for connector_dto in dto.connectors:
        values = _connector_insert_values(station_db_id, connector_dto)
        stmt = pg_insert(EvConnector).values(**values)
        update_columns = {
            col: stmt.excluded[col]
            # station_id + connector_index are the conflict key; do not
            # rewrite them on UPDATE.
            for col in values
            if col not in {"station_id", "connector_index"}
        }
        stmt = stmt.on_conflict_do_update(
            index_elements=[
                EvConnector.station_id,
                EvConnector.connector_index,
            ],
            set_=update_columns,
        )
        await session.execute(stmt)
        inserted += 1
    return inserted


async def ingest_catalog(
    session: AsyncSession,
    source: str | Path | IO[bytes],
) -> EvIngestionRunResult:
    """Stream-parse the catalog feed and upsert ``ev_station`` +
    ``ev_connector`` rows.

    See module docstring for the full contract. Returns an
    :class:`EvIngestionRunResult` describing the run.

    Side-effects: writes 1 row to ``ev_ingestion_run`` (created at
    start, updated at finish or error). Upserts ``ev_station`` /
    ``ev_connector`` rows per the parser stream. Commits inside the
    function body so the audit row stays durable across exceptions.
    """
    # --- Step 1: insert the audit row up-front and commit it.
    source_url = str(source) if isinstance(source, (str, Path)) else "<stream>"
    started_at = _now_utc()
    run = EvIngestionRun(
        started_at=started_at,
        source_url=source_url,
        feed_kind="catalog",
    )
    session.add(run)
    await session.flush()  # assigns run.id without yet committing
    run_id: int = run.id
    await session.commit()  # make the running row durable

    stations_seen = 0
    connectors_seen = 0
    stations_skipped = 0

    try:
        # --- Step 2: stream the catalog, upsert per-station.
        for dto in parse_catalog_stream(source):
            stations_seen += 1
            now = _now_utc()

            # SELECT the existing hash by site_id (one PK-shaped lookup).
            existing_hash = (
                await session.execute(
                    select(EvStation.raw_xml_hash).where(EvStation.site_id == dto.site_id)
                )
            ).scalar_one_or_none()

            if existing_hash is not None and existing_hash == dto.raw_xml_hash:
                # Hash-skip path: bump last_seen_at only, do NOT
                # rewrite the body or the connectors. Connectors are
                # part of the same "body" — if the station hash is
                # unchanged, the connector subtree is unchanged too
                # (the hash covers the whole subtree).
                await _bump_last_seen_at(session, dto.site_id, now)
                connectors_seen += len(dto.connectors)
                stations_skipped += 1
                continue

            # Full upsert path: station body + connectors.
            station_db_id = await _upsert_station(session, dto, now)
            connector_count = await _upsert_connectors_for_station(
                session, station_db_id, dto
            )
            connectors_seen += connector_count

        # --- Step 3: finalise the audit row + commit.
        finished_at = _now_utc()
        await session.execute(
            update(EvIngestionRun)
            .where(EvIngestionRun.id == run_id)
            .values(
                finished_at=finished_at,
                stations_seen=stations_seen,
                connectors_seen=connectors_seen,
            )
        )
        await session.commit()

        return EvIngestionRunResult(
            ingestion_run_id=run_id,
            stations_seen=stations_seen,
            connectors_seen=connectors_seen,
            stations_skipped=stations_skipped,
        )

    except Exception as exc:
        # Roll back any in-flight upserts so the audit-row UPDATE below
        # runs on a clean session. The ``running`` row committed at
        # step 1 survives the rollback.
        error_summary = _truncate_error(exc)
        finished_at = _now_utc()
        await session.rollback()
        try:
            await session.execute(
                update(EvIngestionRun)
                .where(EvIngestionRun.id == run_id)
                .values(
                    finished_at=finished_at,
                    stations_seen=stations_seen,
                    connectors_seen=connectors_seen,
                    error=error_summary,
                )
            )
            await session.commit()
        except Exception:  # pragma: no cover — defensive guard
            # If even the failed-write update can't commit, re-raise
            # the ORIGINAL exception so debugging surfaces the real
            # cause. Don't mask it with a session error.
            await session.rollback()
        raise


# ---------------------------------------------------------------------------
# T04 — Status ingest (REQ-4) + retention prune (REQ-5)
# ---------------------------------------------------------------------------


async def _load_connector_lookup(
    session: AsyncSession,
) -> dict[tuple[str, str, int], int]:
    """Load the full ``(site_id, station_id, connector_index) -> connector_id``
    map in ONE SELECT.

    Per T04 spec: ``ingest_status`` resolves every parsed tuple
    locally against this dict instead of issuing a per-row SELECT.
    Joining ``ev_station`` to ``ev_connector`` materialises the
    natural-key tuple alongside the surrogate connector PK; an empty
    catalog yields an empty map (every status row will then be
    "unknown" and skipped with a warning).
    """
    stmt = select(
        EvStation.site_id,
        EvStation.station_id,
        EvConnector.connector_index,
        EvConnector.id,
    ).join(EvConnector, EvConnector.station_id == EvStation.id)
    rows = (await session.execute(stmt)).all()
    return {(site_id, station_id, idx): cid for site_id, station_id, idx, cid in rows}


async def _insert_status_batch(
    session: AsyncSession,
    rows: list[dict[str, Any]],
) -> None:
    """Insert one batch of ``ev_status_snapshot`` rows.

    Uses the postgres dialect ``Insert`` so the test spy that gates on
    ``isinstance(args[0], PgInsert)`` can count batches deterministically
    (REQ-4 acceptance — batched ``INSERT ... VALUES (...), (...), ...``).
    """
    if not rows:
        return
    await session.execute(pg_insert(EvStatusSnapshot).values(rows))


async def ingest_status(
    session: AsyncSession,
    source: str | Path | IO[bytes],
    batch_size: int = _DEFAULT_STATUS_BATCH_SIZE,
) -> EvIngestionRunResult:
    """Stream-parse the status feed and APPEND rows to ``ev_status_snapshot``.

    Contract per spec.md REQ-4 + tasks.md T04:

    - Load the full ``(site_id, station_id, connector_index) ->
      connector_id`` lookup up-front via one SELECT join (avoids the
      per-row round-trip the spec calls out).
    - Stream the parser; for each row, resolve the tuple in the dict.
      Unknown tuple → skip + ONE Logfire warning per unique unknown
      tuple per run.
    - Unknown status value (not in
      ``parser.KNOWN_STATUS_VALUES``) → land verbatim in the TEXT
      column + ONE Logfire warning per unseen value per run.
    - Insert rows in batches of ``batch_size`` (default 1000) via the
      postgres dialect ``Insert`` so the multi-row VALUES clause is
      generated by SQLAlchemy and the test spy can count call counts.
    - Audit row: insert at start with ``feed_kind='status'``, commit
      so it stays durable across exceptions; on clean finish update
      ``status_rows_inserted`` + ``finished_at`` + commit.

    ``batch_size`` is exposed on the public signature so tests can
    shrink it (e.g. to 3 against the 7-row fixture).
    """
    # --- Step 1: insert the audit row up-front and commit it.
    source_url = str(source) if isinstance(source, (str, Path)) else "<stream>"
    started_at = _now_utc()
    run = EvIngestionRun(
        started_at=started_at,
        source_url=source_url,
        feed_kind="status",
    )
    session.add(run)
    await session.flush()
    run_id: int = run.id
    await session.commit()

    rows_inserted = 0

    try:
        # --- Step 2: pre-load the connector lookup (one SELECT).
        connector_lookup = await _load_connector_lookup(session)

        # --- Step 3: stream + batch insert.
        unknown_tuples: set[tuple[str, str, int]] = set()
        unknown_status_values: set[str] = set()
        batch: list[dict[str, Any]] = []

        for dto in parse_status_stream(source):
            key = (dto.site_id, dto.station_id, dto.connector_index)
            connector_id = connector_lookup.get(key)
            if connector_id is None:
                # Unknown connector → skip + ONE warning per unique
                # tuple per run (REQ-4 acceptance).
                if key not in unknown_tuples:
                    unknown_tuples.add(key)
                    logger.warning(
                        "ev_charging.services: unknown connector tuple "
                        "(site_id=%r, station_id=%r, connector_index=%d) "
                        "— skipping status row",
                        dto.site_id,
                        dto.station_id,
                        dto.connector_index,
                    )
                continue

            # Unknown-status warning (REQ-4 acceptance: land verbatim).
            if (
                dto.status not in KNOWN_STATUS_VALUES
                and dto.status not in unknown_status_values
            ):
                unknown_status_values.add(dto.status)
                logger.warning(
                    "ev_charging.services: unknown status value %r — landing verbatim",
                    dto.status,
                )

            batch.append(
                {
                    "connector_id": connector_id,
                    "status": dto.status,
                    "observed_at": dto.observed_at,
                    "ingestion_run_id": run_id,
                }
            )

            if len(batch) >= batch_size:
                await _insert_status_batch(session, batch)
                rows_inserted += len(batch)
                batch = []

        # Final partial batch.
        if batch:
            await _insert_status_batch(session, batch)
            rows_inserted += len(batch)
            batch = []

        # --- Step 4: finalise the audit row + commit.
        finished_at = _now_utc()
        await session.execute(
            update(EvIngestionRun)
            .where(EvIngestionRun.id == run_id)
            .values(
                finished_at=finished_at,
                status_rows_inserted=rows_inserted,
            )
        )
        await session.commit()

        return EvIngestionRunResult(
            ingestion_run_id=run_id,
            status_rows_inserted=rows_inserted,
        )

    except Exception as exc:
        # Roll back in-flight inserts; the audit row from step 1 is
        # already committed. Then re-open a transaction to write the
        # error message + finished_at and commit.
        error_summary = _truncate_error(exc)
        finished_at = _now_utc()
        await session.rollback()
        try:
            await session.execute(
                update(EvIngestionRun)
                .where(EvIngestionRun.id == run_id)
                .values(
                    finished_at=finished_at,
                    status_rows_inserted=rows_inserted,
                    error=error_summary,
                )
            )
            await session.commit()
        except Exception:  # pragma: no cover — defensive guard
            await session.rollback()
        raise


async def prune_status_snapshots(
    session: AsyncSession,
    retention_days: int,
) -> int:
    """Delete ``ev_status_snapshot`` rows older than ``retention_days``.

    Per spec REQ-5 acceptance: single DELETE with
    ``observed_at < now() - INTERVAL :days days`` parameter binding;
    returns the deleted-row count.

    The ``INTERVAL`` is composed via a bound parameter on the days
    multiplier rather than string-interpolated into the SQL — this
    keeps the value SQL-injection-safe even when called from a Celery
    task with a config-sourced ``retention_days``.

    Implementation: SQLAlchemy Core DELETE with a textual ``where``
    clause embedding the bound parameter; commits inside the function
    so the prune is durable on its own.
    """
    cutoff_expr = text("now() - (:days * INTERVAL '1 day')").bindparams(
        bindparam("days", retention_days)
    )
    stmt = delete(EvStatusSnapshot).where(EvStatusSnapshot.observed_at < cutoff_expr)
    result = await session.execute(stmt)
    await session.commit()
    # ``rowcount`` is only declared on ``CursorResult`` in SQLAlchemy's
    # typeshed; the runtime result IS a CursorResult for DML, so a
    # defensive ``getattr`` keeps mypy happy without losing the count.
    rowcount: int | None = getattr(result, "rowcount", None)
    return int(rowcount or 0)


# ---------------------------------------------------------------------------
# T06 — Read API: list_stations (REQ-6)
# ---------------------------------------------------------------------------


def _latest_status_subquery() -> Any:
    """Build the latest-per-connector status subquery (Postgres-specific).

    Uses ``DISTINCT ON (connector_id) ... ORDER BY connector_id,
    observed_at DESC`` so each connector's most-recent status row is
    surfaced as one tuple. Mirrors the
    ``vehicles.services._stream_imports_for_dashboard`` latest-row
    idiom (``DISTINCT ON`` is the cheapest Postgres path for this
    shape — a window function would scan + sort the whole table; a
    LATERAL would issue N subqueries).

    The returned subquery exposes three columns by label:
    ``connector_id``, ``status``, ``observed_at``. The caller
    LEFT-JOINs ``ev_connector`` ← ``latest_status`` so stations with
    NO status rows still appear in the result (the LEFT JOIN
    leaves ``status`` / ``observed_at`` NULL).
    """
    return (
        select(
            EvStatusSnapshot.connector_id.label("connector_id"),
            EvStatusSnapshot.status.label("status"),
            EvStatusSnapshot.observed_at.label("observed_at"),
        )
        .distinct(EvStatusSnapshot.connector_id)
        .order_by(EvStatusSnapshot.connector_id, EvStatusSnapshot.observed_at.desc())
        .subquery("latest_status")
    )


def _apply_station_filters(
    stmt: Any,
    query: StationsListQuery,
    latest_status: Any,
) -> Any:
    """Apply REQ-6 filters to a station-base ``select(...)``.

    The ``operator`` / ``municipality`` / ``county`` filters are
    station-level equality predicates (multi-value via SQL ``IN``).
    The ``connector_type`` / ``current_type`` / ``status`` filters
    pass a station iff ANY connector matches — implemented via an
    ``EXISTS`` subquery scoped to the same station so a station with
    two connectors of different types is still "passing" on
    ``connector_type=Type 2``.

    ``bbox`` is the WGS84 ``minLng,minLat,maxLng,maxLat`` rectangle
    per spec — ``latitude BETWEEN minLat AND maxLat AND longitude
    BETWEEN minLng AND maxLng``.
    """
    if query.operator:
        stmt = stmt.where(EvStation.operator_name.in_(query.operator))
    if query.municipality:
        stmt = stmt.where(EvStation.municipality.in_(query.municipality))
    if query.county:
        stmt = stmt.where(EvStation.county.in_(query.county))

    if query.connector_type:
        connector_type_exists = (
            select(EvConnector.id)
            .where(EvConnector.station_id == EvStation.id)
            .where(EvConnector.connector_type.in_(query.connector_type))
            .correlate(EvStation)
        )
        stmt = stmt.where(connector_type_exists.exists())
    if query.current_type:
        current_type_exists = (
            select(EvConnector.id)
            .where(EvConnector.station_id == EvStation.id)
            .where(EvConnector.current_type.in_(query.current_type))
            .correlate(EvStation)
        )
        stmt = stmt.where(current_type_exists.exists())
    if query.status:
        # Latest-per-connector status filter: a station passes iff ANY
        # connector's latest status (from the DISTINCT ON subquery)
        # matches the requested value(s). Correlate via the
        # ``ev_connector.station_id`` FK.
        status_exists = (
            select(EvConnector.id)
            .join(latest_status, latest_status.c.connector_id == EvConnector.id)
            .where(EvConnector.station_id == EvStation.id)
            .where(latest_status.c.status.in_(query.status))
            .correlate(EvStation)
        )
        stmt = stmt.where(status_exists.exists())

    if query.bbox is not None:
        min_lng, min_lat, max_lng, max_lat = query.bbox
        stmt = stmt.where(
            EvStation.latitude.between(min_lat, max_lat),
            EvStation.longitude.between(min_lng, max_lng),
        )

    return stmt


async def list_stations(
    session: AsyncSession,
    query: StationsListQuery,
) -> Page[StationSummary]:
    """REQ-6: paginated list of stations + per-station aggregates.

    Single ``select(...)`` joining ``ev_station`` ← ``ev_connector`` ←
    latest-per-connector status (``DISTINCT ON`` subquery), grouped
    by station id so ``connector_count`` /
    ``available_count`` / ``latest_status_observed_at`` are computed
    in one round-trip. Filters (operator / municipality / county /
    connector_type / current_type / status / bbox) are applied to the
    base ``select`` BEFORE the GROUP BY; pagination uses
    ``LIMIT/OFFSET`` against the filtered station population.

    Returns a typed :class:`Page[StationSummary]` envelope reusing
    ``app.core.pagination.Page``. ``total`` is the count of stations
    matching the filters (NOT the count of items on the current page).
    """
    latest_status = _latest_status_subquery()

    # ----- Count query: same WHERE as the items select but without
    # the JOIN/GROUP overhead. We count DISTINCT station ids so the
    # EXISTS-based connector / status filters don't inflate the count.
    count_base = select(func.count(EvStation.id.distinct())).select_from(EvStation)
    count_base = _apply_station_filters(count_base, query, latest_status)
    total = int((await session.execute(count_base)).scalar_one())

    # ----- Items query.
    available_count = func.coalesce(
        func.sum(
            case(
                (latest_status.c.status == "AVAILABLE", 1),
                else_=0,
            )
        ),
        0,
    ).label("available_count")
    items_stmt = (
        select(
            EvStation.id.label("id"),
            EvStation.site_id.label("site_id"),
            EvStation.operator_name.label("operator_name"),
            EvStation.address.label("address"),
            EvStation.municipality.label("municipality"),
            EvStation.county.label("county"),
            EvStation.latitude.label("latitude"),
            EvStation.longitude.label("longitude"),
            func.count(EvConnector.id).label("connector_count"),
            available_count,
            func.max(latest_status.c.observed_at).label("latest_status_observed_at"),
        )
        .select_from(EvStation)
        .join(EvConnector, EvConnector.station_id == EvStation.id, isouter=True)
        .join(
            latest_status,
            latest_status.c.connector_id == EvConnector.id,
            isouter=True,
        )
        .group_by(EvStation.id)
        .order_by(EvStation.id)
    )
    items_stmt = _apply_station_filters(items_stmt, query, latest_status)
    items_stmt = items_stmt.limit(query.page_size).offset(
        (query.page - 1) * query.page_size
    )

    rows = (await session.execute(items_stmt)).mappings().all()
    items = [StationSummary.model_validate(dict(row)) for row in rows]

    return Page[StationSummary](
        items=items,
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


# ---------------------------------------------------------------------------
# T07 — Read API: get_station (REQ-7)
# ---------------------------------------------------------------------------


# Cap for the ``recent_history`` list per connector (REQ-7 acceptance).
_RECENT_HISTORY_CAP = 20


async def get_station(
    session: AsyncSession,
    station_id: int,
) -> StationDetail | None:
    """REQ-7: return one station with its connectors + recent_history.

    Two SQL round-trips per call (the route's spy-based SQL-count
    test budget allows ≤2 — the planner's design.md task line
    explicitly accepts either a LATERAL or a window-limited join
    approach):

    1. **Station + connectors + latest status**. One SELECT joining
       ``ev_station`` ← ``ev_connector`` ← latest-per-connector status
       (via the existing ``_latest_status_subquery`` ``DISTINCT ON``
       helper). LEFT OUTER joins so connectors / status rows that
       don't exist still surface NULL columns.

    2. **Recent history (≤20 per connector)**. One SELECT against
       ``ev_status_snapshot`` with a ``ROW_NUMBER() OVER (PARTITION BY
       connector_id ORDER BY observed_at DESC)`` window restricted to
       ``rn <= 20`` and the connectors belonging to this station. The
       rows are then grouped into per-connector lists in Python.

    Returns ``None`` when no ``ev_station`` row matches; the route
    converts that to a 404 with the byte-exact spec detail.
    """
    latest_status = _latest_status_subquery()

    # --- Query 1: station + per-connector aggregates.
    stmt = (
        select(
            EvStation.id.label("station_id"),
            EvStation.site_id.label("site_id"),
            EvStation.station_id.label("station_natural_id"),
            EvStation.operator_name.label("operator_name"),
            EvStation.operator_phone.label("operator_phone"),
            EvStation.operator_url.label("operator_url"),
            EvStation.address.label("address"),
            EvStation.municipality.label("municipality"),
            EvStation.county.label("county"),
            EvStation.latitude.label("latitude"),
            EvStation.longitude.label("longitude"),
            EvStation.last_updated.label("last_updated"),
            EvConnector.id.label("connector_id"),
            EvConnector.connector_index.label("connector_index"),
            EvConnector.connector_type.label("connector_type"),
            EvConnector.power_kw.label("power_kw"),
            EvConnector.current_type.label("current_type"),
            EvConnector.voltage.label("voltage"),
            EvConnector.amperage.label("amperage"),
            latest_status.c.status.label("latest_status"),
            latest_status.c.observed_at.label("latest_status_observed_at"),
        )
        .select_from(EvStation)
        .join(EvConnector, EvConnector.station_id == EvStation.id, isouter=True)
        .join(
            latest_status,
            latest_status.c.connector_id == EvConnector.id,
            isouter=True,
        )
        .where(EvStation.id == station_id)
        .order_by(EvConnector.connector_index.asc().nulls_last())
    )
    rows = (await session.execute(stmt)).mappings().all()

    if not rows:
        return None

    # The station identity is repeated across every row (single station,
    # one row per connector). Pull it from the first row.
    head = rows[0]

    # Walk the rows, building each connector's payload. A station with
    # zero connectors yields one row with NULL connector columns — skip
    # the connector entry but keep the station header.
    connectors_by_id: dict[int, ConnectorDetail] = {}
    connector_order: list[int] = []
    for row in rows:
        connector_id = row["connector_id"]
        if connector_id is None:
            # Station has no connectors at all (single row, NULLs on
            # every connector column). Nothing to append.
            continue
        if connector_id in connectors_by_id:
            # Defensive — should not happen given the WHERE clause +
            # LEFT JOIN, but keeps the Python side robust.
            continue
        # Pydantic v2 coerces Decimal -> float on serialisation; the
        # column-level Decimal type is preserved on the ORM model.
        power_kw_raw = row["power_kw"]
        power_kw = float(power_kw_raw) if power_kw_raw is not None else None
        connectors_by_id[connector_id] = ConnectorDetail(
            id=connector_id,
            connector_index=row["connector_index"],
            connector_type=row["connector_type"],
            power_kw=power_kw,
            current_type=row["current_type"],
            voltage=row["voltage"],
            amperage=row["amperage"],
            latest_status=row["latest_status"],
            latest_status_observed_at=row["latest_status_observed_at"],
            recent_history=[],
        )
        connector_order.append(connector_id)

    # --- Query 2: recent_history (window-limited to <= 20 per connector).
    # Only run when there is at least one connector; otherwise the IN-list
    # would be empty and the SELECT useless.
    if connector_order:
        rn = (
            func.row_number()
            .over(
                partition_by=EvStatusSnapshot.connector_id,
                order_by=EvStatusSnapshot.observed_at.desc(),
            )
            .label("rn")
        )
        history_subq = (
            select(
                EvStatusSnapshot.connector_id.label("connector_id"),
                EvStatusSnapshot.status.label("status"),
                EvStatusSnapshot.observed_at.label("observed_at"),
                rn,
            )
            .where(EvStatusSnapshot.connector_id.in_(connector_order))
            .subquery("recent_history_ranked")
        )
        history_stmt = (
            select(
                history_subq.c.connector_id,
                history_subq.c.status,
                history_subq.c.observed_at,
            )
            .where(history_subq.c.rn <= _RECENT_HISTORY_CAP)
            .order_by(history_subq.c.connector_id, history_subq.c.observed_at.desc())
        )
        history_rows = (await session.execute(history_stmt)).all()
        for connector_id, status_value, observed_at in history_rows:
            connectors_by_id[connector_id].recent_history.append(
                RecentStatusItem(status=status_value, observed_at=observed_at)
            )

    return StationDetail(
        id=head["station_id"],
        site_id=head["site_id"],
        station_id=head["station_natural_id"],
        operator_name=head["operator_name"],
        operator_phone=head["operator_phone"],
        operator_url=head["operator_url"],
        address=head["address"],
        municipality=head["municipality"],
        county=head["county"],
        latitude=head["latitude"],
        longitude=head["longitude"],
        last_updated=head["last_updated"],
        connectors=[connectors_by_id[cid] for cid in connector_order],
    )


# ---------------------------------------------------------------------------
# T08 — Stats services (REQ-8 + REQ-9)
# ---------------------------------------------------------------------------


# Top-N cap for ``EvStatsSummary.top_operators`` per REQ-8 acceptance.
_TOP_OPERATORS_LIMIT = 10

# Bucket-key value used when the SQL ``GROUP BY`` row's bucket column is NULL.
# Per REQ-9 acceptance the NULL bucket collapses to ``"Unknown"`` only when
# such rows exist — the SQL query selects NULL rows naturally and the
# service replaces NULLs with this token before serialisation.
_UNKNOWN_BUCKET_KEY = "Unknown"


async def stats_summary(session: AsyncSession) -> Any:
    """REQ-8: ``GET /api/v1/ev/stats/summary`` KPI payload.

    Single round-trip into Postgres assembling all 7 fields. Returns an
    :class:`EvStatsSummary` Pydantic v2 model so the route can
    ``model_dump_json()`` it directly.

    Implementation notes:

    - ``pct_available`` follows the spec acceptance verbatim:
      ``COUNT(connectors with latest_status = 'AVAILABLE') / COUNT(connectors
      with at least one status row)``. When no status rows exist anywhere,
      the denominator is zero and the value is ``0.0`` (the spec literal).
      Rounded to one decimal.
    - ``top_operators`` GROUP BY ``operator_name``; NULL operator names are
      filtered OUT (the KPI tile is the "top N operators" so an unnamed
      operator is not a meaningful top-N entry — separate from the
      "Unknown" bucket pattern in the breakdown stats which DO include
      NULL operator rows).
    - ``ac_count`` / ``dc_count`` count connectors whose ``current_type``
      equals the literal — NULL ``current_type`` contributes to neither.
    - ``fastest_charger_kw`` is ``MAX(power_kw)``; ``None`` when no
      connector has a populated value.

    Returned shape is the :class:`EvStatsSummary` Pydantic model
    (imported lazily to keep this module's import cost flat).
    """
    from app.modules.ev_charging.schemas import EvStatsSummary, EvTopOperator

    # ----- Station + connector counts + AC/DC + fastest power.
    catalog_stmt = select(
        func.count(EvStation.id.distinct()).label("station_count"),
        func.count(EvConnector.id).label("connector_count"),
        func.sum(case((EvConnector.current_type == "AC", 1), else_=0)).label("ac_count"),
        func.sum(case((EvConnector.current_type == "DC", 1), else_=0)).label("dc_count"),
        func.max(EvConnector.power_kw).label("fastest_charger_kw"),
    ).select_from(EvStation.__table__.outerjoin(EvConnector.__table__))
    catalog_row = (await session.execute(catalog_stmt)).one()
    station_count = int(catalog_row.station_count or 0)
    connector_count = int(catalog_row.connector_count or 0)
    ac_count = int(catalog_row.ac_count or 0)
    dc_count = int(catalog_row.dc_count or 0)
    fastest_raw = catalog_row.fastest_charger_kw
    fastest_charger_kw = float(fastest_raw) if fastest_raw is not None else None

    # ----- pct_available — needs the latest-per-connector status row.
    # Compute counts over the existing _latest_status_subquery() helper
    # so the same DISTINCT ON shape powers stats + list_stations.
    latest_status = _latest_status_subquery()
    pct_stmt = select(
        func.count(latest_status.c.connector_id).label("connectors_with_status"),
        func.sum(case((latest_status.c.status == "AVAILABLE", 1), else_=0)).label(
            "available_now"
        ),
    ).select_from(latest_status)
    pct_row = (await session.execute(pct_stmt)).one()
    connectors_with_status = int(pct_row.connectors_with_status or 0)
    available_now = int(pct_row.available_now or 0)
    if connectors_with_status == 0:
        pct_available = 0.0
    else:
        pct_available = round((available_now / connectors_with_status) * 100, 1)

    # ----- top_operators — top-N by station_count desc, cap at 10.
    top_op_stmt = (
        select(
            EvStation.operator_name.label("operator_name"),
            func.count(EvStation.id).label("station_count"),
        )
        .where(EvStation.operator_name.is_not(None))
        .group_by(EvStation.operator_name)
        .order_by(func.count(EvStation.id).desc(), EvStation.operator_name.asc())
        .limit(_TOP_OPERATORS_LIMIT)
    )
    top_rows = (await session.execute(top_op_stmt)).all()
    top_operators = [
        EvTopOperator(
            operator_name=row.operator_name,
            station_count=int(row.station_count),
        )
        for row in top_rows
    ]

    return EvStatsSummary(
        station_count=station_count,
        connector_count=connector_count,
        pct_available=pct_available,
        ac_count=ac_count,
        dc_count=dc_count,
        fastest_charger_kw=fastest_charger_kw,
        top_operators=top_operators,
    )


async def _bucket_query(
    session: AsyncSession,
    *,
    bucket_column: Any,
) -> list[tuple[str | None, int, int]]:
    """Run the common GROUP BY for a stats-by-* endpoint.

    Returns a list of ``(bucket_value, station_count, connector_count)``
    tuples sorted by ``connector_count desc``. The ``bucket_value`` can
    be NULL — the route service decides whether to collapse it into
    ``"Unknown"`` (REQ-9: only when such rows exist).

    Shared between ``stats_by_operator`` / ``stats_by_municipality`` /
    ``stats_by_connector_type`` so the three endpoints stay thin
    wrappers — common-case behaviour, single SQL shape, sorted output.

    The bucket column may live on either ``ev_station`` (operator,
    municipality) or ``ev_connector`` (connector_type). The JOIN
    handles both cases — we always join the two tables and project the
    bucket column out of whichever one it lives on.
    """
    stmt = (
        select(
            bucket_column.label("bucket_key"),
            func.count(EvStation.id.distinct()).label("station_count"),
            func.count(EvConnector.id).label("connector_count"),
        )
        .select_from(EvStation.__table__.outerjoin(EvConnector.__table__))
        .group_by(bucket_column)
        .order_by(func.count(EvConnector.id).desc(), bucket_column.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [
        (row.bucket_key, int(row.station_count or 0), int(row.connector_count or 0))
        for row in rows
    ]


async def stats_by_operator(session: AsyncSession) -> Any:
    """REQ-9: ``GET /api/v1/ev/stats/by-operator`` bucket payload.

    Group by ``ev_station.operator_name``; sorted by
    ``connector_count desc``; NULL bucket collapses to ``"Unknown"``
    when rows exist (REQ-9 acceptance).
    """
    from app.modules.ev_charging.schemas import (
        EvOperatorBucketResponse,
        EvOperatorBucketRow,
    )

    rows = await _bucket_query(session, bucket_column=EvStation.operator_name)
    items = [
        EvOperatorBucketRow(
            operator_name=(bucket if bucket is not None else _UNKNOWN_BUCKET_KEY),
            station_count=station_count,
            connector_count=connector_count,
        )
        for bucket, station_count, connector_count in rows
    ]
    return EvOperatorBucketResponse(items=items)


async def stats_by_municipality(session: AsyncSession) -> Any:
    """REQ-9: ``GET /api/v1/ev/stats/by-municipality`` bucket payload."""
    from app.modules.ev_charging.schemas import (
        EvMunicipalityBucketResponse,
        EvMunicipalityBucketRow,
    )

    rows = await _bucket_query(session, bucket_column=EvStation.municipality)
    items = [
        EvMunicipalityBucketRow(
            municipality=(bucket if bucket is not None else _UNKNOWN_BUCKET_KEY),
            station_count=station_count,
            connector_count=connector_count,
        )
        for bucket, station_count, connector_count in rows
    ]
    return EvMunicipalityBucketResponse(items=items)


async def stats_by_connector_type(session: AsyncSession) -> Any:
    """REQ-9: ``GET /api/v1/ev/stats/by-connector-type`` bucket payload."""
    from app.modules.ev_charging.schemas import (
        EvConnectorTypeBucketResponse,
        EvConnectorTypeBucketRow,
    )

    rows = await _bucket_query(session, bucket_column=EvConnector.connector_type)
    items = [
        EvConnectorTypeBucketRow(
            connector_type=(bucket if bucket is not None else _UNKNOWN_BUCKET_KEY),
            station_count=station_count,
            connector_count=connector_count,
        )
        for bucket, station_count, connector_count in rows
    ]
    return EvConnectorTypeBucketResponse(items=items)


__all__ = [
    "EvIngestionRunResult",
    "get_station",
    "ingest_catalog",
    "ingest_status",
    "list_stations",
    "prune_status_snapshots",
    "stats_by_connector_type",
    "stats_by_municipality",
    "stats_by_operator",
    "stats_summary",
]

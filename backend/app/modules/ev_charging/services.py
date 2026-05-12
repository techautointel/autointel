"""T03 — EV charging catalog ingest service.

Implements ``ingest_catalog(session, source) -> EvIngestionRunResult``,
the only service in T03. ``ingest_status`` + ``prune_status_snapshots``
+ query services (``list_stations`` / ``get_station`` / stats helpers)
land in T04 / T06+.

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

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.modules.ev_charging.models import (
    EvConnector,
    EvIngestionRun,
    EvStation,
)
from app.modules.ev_charging.parser import parse_catalog_stream

if TYPE_CHECKING:
    from typing import IO

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.ev_charging.parser import CatalogStationDTO


# Truncate ``ev_ingestion_run.error`` to 4 KB (spec REQ-3 acceptance).
_ERROR_TRUNCATE_BYTES = 4096


@dataclass(slots=True)
class EvIngestionRunResult:
    """Return type for ``ingest_catalog`` / future ``ingest_status``.

    Mirrors the columns the service writes to ``ev_ingestion_run`` so
    callers (CLI / Celery task) can surface the same numbers without
    re-SELECT-ing the audit row.

    ``stations_skipped`` is the count of stations whose incoming
    ``raw_xml_hash`` matched the stored value (the hash-skip path was
    exercised). Useful for tests + future ops dashboards; not
    persisted to ``ev_ingestion_run`` in v1 (the column doesn't
    exist).
    """

    ingestion_run_id: int
    stations_seen: int
    connectors_seen: int
    stations_skipped: int = 0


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


__all__ = [
    "EvIngestionRunResult",
    "ingest_catalog",
]

"""Regitra auto-ingest orchestrator + filesystem helpers.

This module backs the daily Celery beat task + the ``regitra-pull`` CLI
subcommand. It owns the HEAD-compare / stream-download / safe-extract /
post-ingest-update / 7-day-retention flow that automates the upstream
TP CSV pull on top of the existing manual ``vehicles ingest`` service.

Per the spec Pre-resolved decisions:

- §4 Storage policy: ``REGITRA_AUTO_INGEST_CACHE_DIR`` controls the
  on-disk cache root. Defaults are environment-keyed (see
  ``app.core.config.Settings._apply_regitra_cache_dir_default``).
- §10 Constraints: each run creates an ISO-8601-named subdir
  (``YYYY-MM-DDTHH-MM-SSZ``); the timestamp is filesystem-safe (colons
  replaced with hyphens) and UTC-anchored.

Risk 1 / Risk 3 (per ``docs/specs/regitra-auto-ingest/design.md``):
the auto-ingest service captures a pre-invoke timestamp BEFORE calling
``stream_ingest`` and looks the freshly-created ``import_log`` row up
afterwards by ``source_file_path`` equality AND
``started_at >= ts_pre_invoke``. The post-update touches ONLY the two
new upstream columns — every other column on the matched row stays
owned by ``stream_ingest``. Concurrent invocations of the service are
not expected (daily Celery beat is serial; CLI is operator-driven) so
the lookup race is bounded: worst case is one duplicate ``failed``
baseline row, no data corruption.
"""

from __future__ import annotations

import fnmatch
import logging
import shutil
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import httpx
from sqlalchemy import select, update

from app.modules.vehicles.models import ImportLog

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.core.config import Settings


_RUN_DIR_TIMESTAMP_FMT = "%Y-%m-%dT%H-%M-%SZ"
_RUN_DIR_RE = __import__("re").compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z$")
_CSV_GLOB_PATTERN = "Atviri_TP_parko_duomenys*.csv"
_DOWNLOAD_CHUNK_BYTES = 1_048_576  # 1 MiB streamed chunks (REQ-4)
_EXTRACTION_SIZE_RATIO_LIMIT = 10  # REQ-4: abort if uncompressed > 10x on-disk
_HEAD_TIMEOUT_SECONDS = 30.0
_DOWNLOAD_TIMEOUT_SECONDS = 600.0
_ERROR_SUMMARY_MAX_BYTES = 4096
_RETENTION_DAYS = 7

_LOGGER = logging.getLogger("vehicles.auto_ingest")


@dataclass(frozen=True, slots=True)
class AutoIngestResult:
    """Return value of :func:`auto_ingest_if_new`.

    - ``outcome="skipped"``: HEAD compare matched the latest succeeded
      run; no download, no DB row.
    - ``outcome="succeeded"``: download + extract + ``stream_ingest``
      all completed; one new ``import_log`` row exists with both
      upstream columns populated.
    - ``outcome="failed"``: any uncaught exception was caught and a
      baseline failed row was written; the run is auditable but the
      data did not land.
    """

    outcome: Literal["skipped", "succeeded", "failed"]
    import_log_id: int | None
    error_summary: str | None


def resolved_cache_dir(settings: Settings) -> Path:
    """Return the cache root, creating it on first access (REQ-11).

    Reads ``settings.REGITRA_AUTO_INGEST_CACHE_DIR`` (an env-keyed
    ``Path``) and calls ``mkdir(parents=True, exist_ok=True)`` so that
    callers do not need to special-case the first-run state. The call
    is idempotent — invoking it again is a no-op.

    The field is typed as ``Path | None`` so the
    ``model_validator(mode="after")`` can detect "no override" via the
    ``None`` sentinel; the validator guarantees a concrete ``Path``
    value on every constructed ``Settings`` instance, so the
    ``assert`` here is a type-narrowing helper, not a runtime guard.
    """
    raw = settings.REGITRA_AUTO_INGEST_CACHE_DIR
    assert raw is not None, (  # noqa: S101 — guaranteed by Settings._apply_regitra_cache_dir_default
        "Settings._apply_regitra_cache_dir_default must have populated"
        " REGITRA_AUTO_INGEST_CACHE_DIR before any caller reaches this helper."
    )
    cache_dir = Path(raw)
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def make_run_dir(settings: Settings) -> Path:
    """Create + return a fresh timestamped subdirectory under the cache root
    (REQ-4).

    The subdir name is a filesystem-safe ISO-8601 UTC timestamp matching
    the pattern ``^\\d{4}-\\d{2}-\\d{2}T\\d{2}-\\d{2}-\\d{2}Z$`` (colons
    replaced with hyphens so the path round-trips through every common
    filesystem). The directory exists after this call returns.
    """
    timestamp = datetime.now(tz=UTC).strftime(_RUN_DIR_TIMESTAMP_FMT)
    run_dir = resolved_cache_dir(settings) / timestamp
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _parse_last_modified(raw: str | None) -> datetime | None:
    """Parse an RFC 7231 ``Last-Modified`` header into a UTC datetime."""
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _truncate_error(exc: BaseException) -> str:
    """Single-line, 4096-byte-capped error_summary (REQ-7)."""
    raw = f"{type(exc).__name__}: {exc}"
    flat = raw.replace("\r", " ").replace("\n", " ")
    encoded = flat.encode("utf-8")[:_ERROR_SUMMARY_MAX_BYTES]
    return encoded.decode("utf-8", errors="ignore")


async def _latest_succeeded_log(session: AsyncSession) -> ImportLog | None:
    """Return the most recent ``status='succeeded'`` row, or None."""
    stmt = (
        select(ImportLog)
        .where(ImportLog.status == "succeeded")
        .order_by(ImportLog.id.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def _head_matches_latest(
    latest: ImportLog | None,
    *,
    head_last_modified: datetime | None,
    head_etag: str | None,
) -> bool:
    """REQ-2: both upstream columns on the latest succeeded row must
    match the HEAD response. Missing-on-either-side counts as mismatch
    (conservative — REQ-2 acceptance bullet 4)."""
    if latest is None:
        return False
    if latest.upstream_last_modified is None or latest.upstream_etag is None:
        return False
    if head_last_modified is None or head_etag is None:
        return False
    # Normalize both ends to UTC so naive-vs-aware comparisons don't
    # silently mismatch (DB column is timestamptz; the parsed value is
    # already UTC, but the stored value may have been written through a
    # different driver round-trip).
    stored = latest.upstream_last_modified
    if stored.tzinfo is None:
        stored = stored.replace(tzinfo=UTC)
    return (
        stored.astimezone(UTC) == head_last_modified and latest.upstream_etag == head_etag
    )


async def _stream_download(url: str, target: Path) -> None:
    """Stream the ZIP from ``url`` to ``target`` in 1 MiB chunks (REQ-4).

    The ``httpx.AsyncClient`` reference is resolved via the ``httpx``
    module attribute at call time (NOT a default kwarg) so tests can
    swap it via ``monkeypatch.setattr(auto_ingest.httpx, "AsyncClient", ...)``.
    A default-kwarg ``client_factory=httpx.AsyncClient`` would have
    captured the real class at module-import time, defeating the patch.
    """
    async with (
        httpx.AsyncClient(timeout=_DOWNLOAD_TIMEOUT_SECONDS) as client,
        client.stream("GET", url) as resp,
    ):
        resp.raise_for_status()
        with target.open("wb") as fh:
            async for chunk in resp.aiter_bytes(_DOWNLOAD_CHUNK_BYTES):
                if chunk:
                    fh.write(chunk)


class ExtractionSizeGuardError(RuntimeError):
    """Raised when a ZIP's cumulative uncompressed size exceeds the
    10x on-disk-size guard (REQ-4)."""


def _safe_extract_csv(zip_path: Path, dest_dir: Path) -> Path:
    """Extract the publisher's CSV member from ``zip_path`` into
    ``dest_dir`` and return its path (REQ-4).

    Sums ``ZipInfo.file_size`` over every member BEFORE extracting; if
    the cumulative uncompressed size exceeds ``10 * on_disk_size`` the
    function raises :class:`ExtractionSizeGuardError` and does NOT
    write any file. The ZIP itself stays on disk so operators can
    inspect it (REQ-7 forensics).
    """
    on_disk = zip_path.stat().st_size
    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        cumulative = sum(int(info.file_size) for info in infos)
        if cumulative > on_disk * _EXTRACTION_SIZE_RATIO_LIMIT:
            raise ExtractionSizeGuardError(
                f"extraction size guard exceeded: cumulative uncompressed "
                f"{cumulative} bytes > {_EXTRACTION_SIZE_RATIO_LIMIT}x on-disk "
                f"{on_disk} bytes"
            )

        # Find the publisher's expected CSV member; ignore sibling
        # files (PDFs, READMEs).
        csv_member = next(
            (info for info in infos if fnmatch.fnmatch(info.filename, _CSV_GLOB_PATTERN)),
            None,
        )
        if csv_member is None:
            raise RuntimeError(
                f"no CSV member matching {_CSV_GLOB_PATTERN!r} found in {zip_path.name}"
            )
        # Extract only the chosen member, into ``dest_dir``. ``extract``
        # uses the member's filename so a poisoned absolute path on the
        # member would be a problem — but the guard above plus the
        # publisher contract make this a documented-risk-accept (the
        # tasks.md Boundary scopes safety to the 10x guard).
        extracted = Path(zf.extract(csv_member, path=dest_dir))
    return extracted


def _derive_snapshot_date(head_last_modified: datetime | None) -> date:
    """Snapshot date is the UTC date portion of ``Last-Modified``,
    falling back to today's UTC date (REQ-5 acceptance bullet 2)."""
    if head_last_modified is not None:
        return head_last_modified.astimezone(UTC).date()
    return datetime.now(tz=UTC).date()


async def _post_update_upstream_columns(
    session: AsyncSession,
    *,
    csv_path: Path,
    ts_pre_invoke: datetime,
    upstream_last_modified: datetime | None,
    upstream_etag: str | None,
) -> int | None:
    """Locate the row ``stream_ingest`` just created (REQ-5 implementer
    note) and UPDATE only its two new upstream columns.

    Returns the matched row id, or None if no row was found (caller
    handles the missing-row case by writing a baseline ``failed`` row).
    """
    stmt = (
        select(ImportLog.id)
        .where(ImportLog.source_file_path == str(csv_path))
        .where(ImportLog.started_at >= ts_pre_invoke)
        .order_by(ImportLog.started_at.desc())
        .limit(1)
    )
    matched_id = (await session.execute(stmt)).scalar_one_or_none()
    if matched_id is None:
        return None
    await session.execute(
        update(ImportLog)
        .where(ImportLog.id == matched_id)
        .values(
            upstream_last_modified=upstream_last_modified,
            upstream_etag=upstream_etag,
        )
    )
    await session.commit()
    return int(matched_id)


async def _write_failed_baseline(
    session: AsyncSession,
    *,
    source_file_path: str,
    error_summary: str,
    snapshot_date: date,
    upstream_last_modified: datetime | None,
    upstream_etag: str | None,
) -> int:
    """Write a baseline failed import_log row (REQ-7).

    Used when an exception fires BEFORE ``stream_ingest`` had a chance
    to create its own running/succeeded row (HEAD failure, download
    failure, extraction-guard failure). Uses a fresh transaction so the
    row survives any in-flight rollback the caller may have issued.
    """
    await session.rollback()
    now = datetime.now(tz=UTC)
    log = ImportLog(
        snapshot_date=snapshot_date,
        source_file_path=source_file_path,
        status="failed",
        started_at=now,
        finished_at=now,
        row_count_in=0,
        row_count_loaded=0,
        row_count_skipped=0,
        error_summary=error_summary,
        upstream_last_modified=upstream_last_modified,
        upstream_etag=upstream_etag,
    )
    session.add(log)
    await session.commit()
    return int(log.id)


def _prune_old_cache_dirs(cache_dir: Path, *, now: datetime) -> None:
    """REQ-8: prune ISO-8601-named subdirs whose timestamp is older
    than 7 days. Foreign-name dirs are left alone. Failures are logged
    at WARNING and swallowed."""
    cutoff = now - timedelta(days=_RETENTION_DAYS)
    if not cache_dir.exists():
        return
    for child in cache_dir.iterdir():
        if not child.is_dir():
            continue
        if not _RUN_DIR_RE.match(child.name):
            continue
        # Parse the timestamp from the dir name. The format is the same
        # one ``make_run_dir`` writes (UTC, hyphenated H-M-S).
        try:
            child_ts = datetime.strptime(child.name, _RUN_DIR_TIMESTAMP_FMT).replace(
                tzinfo=UTC
            )
        except ValueError:
            continue
        if child_ts >= cutoff:
            continue
        try:
            shutil.rmtree(child)
        except (PermissionError, OSError) as exc:
            _LOGGER.warning(
                "vehicles.auto_ingest.prune_failed dir=%s error=%s",
                child,
                _truncate_error(exc),
            )


# ---------------------------------------------------------------------------
# Public orchestrator
# ---------------------------------------------------------------------------


async def auto_ingest_if_new(
    session: AsyncSession,
    *,
    settings: Settings,
    force: bool = False,
) -> AutoIngestResult:
    """Daily upstream pull orchestrator (REQ-2 through REQ-8).

    Flow:

    1. Unless ``force=True``, issue a HEAD to the publisher URL and
       compare ``Last-Modified`` + ``ETag`` against the most-recent
       ``import_log`` row whose ``status='succeeded'``. If both upstream
       columns are present on the latest row AND both match the HEAD
       response, return ``outcome='skipped'`` without writing anything.
    2. On HEAD-mismatch, no successful row yet, or ``force=True``:
       stream-download the ZIP into a timestamped cache subdir,
       defensively extract it (10x size guard, REQ-4), and call
       :func:`app.modules.vehicles.services.stream_ingest` against the
       extracted CSV with a snapshot_date derived from the
       ``Last-Modified`` header (REQ-5).
    3. Look the freshly-created ``import_log`` row up by
       ``source_file_path`` equality AND ``started_at >= ts_pre_invoke``;
       UPDATE only the two new upstream columns (REQ-5 implementer
       note). The row's status / counters / timestamps stay owned by
       ``stream_ingest``.
    4. On any uncaught exception in step 1-3, write a baseline failed
       row with the upstream columns populated when the HEAD response
       made it back (NULL otherwise). Return ``outcome='failed'``.
    5. In a ``finally`` block, prune cache subdirs older than 7 days
       (REQ-8); prune failures log a WARNING and do NOT flip the run's
       outcome.
    """
    # stream_ingest is imported lazily because importing
    # ``app.modules.vehicles.services`` pulls in psycopg + a small
    # graph of analytics helpers — keeping it deferred makes the
    # auto_ingest module cheap to import for the test seam.
    from app.modules.vehicles.services import stream_ingest

    cache_dir = resolved_cache_dir(settings)
    head_last_modified: datetime | None = None
    head_etag: str | None = None
    run_dir: Path | None = None
    started_now = datetime.now(tz=UTC)

    try:
        # --- Step 1: HEAD-compare unless force. ------------------------
        if not force:
            try:
                async with httpx.AsyncClient(timeout=_HEAD_TIMEOUT_SECONDS) as client:
                    head_resp = await client.head(settings.REGITRA_TP_SOURCE_URL)
                head_last_modified = _parse_last_modified(
                    head_resp.headers.get("Last-Modified")
                )
                head_etag = head_resp.headers.get("ETag")
            except Exception as exc:
                # HEAD failure: baseline failed row, upstream cols NULL.
                error_summary = _truncate_error(exc)
                snapshot_date = _derive_snapshot_date(None)
                log_id = await _write_failed_baseline(
                    session,
                    source_file_path=settings.REGITRA_TP_SOURCE_URL,
                    error_summary=error_summary,
                    snapshot_date=snapshot_date,
                    upstream_last_modified=None,
                    upstream_etag=None,
                )
                _LOGGER.error(
                    "vehicles.auto_ingest.head_failed url=%s error=%s",
                    settings.REGITRA_TP_SOURCE_URL,
                    error_summary,
                )
                return AutoIngestResult(
                    outcome="failed",
                    import_log_id=log_id,
                    error_summary=error_summary,
                )

            latest = await _latest_succeeded_log(session)
            if _head_matches_latest(
                latest,
                head_last_modified=head_last_modified,
                head_etag=head_etag,
            ):
                _LOGGER.info(
                    "vehicles.auto_ingest.skipped url=%s last_modified=%s etag=%s",
                    settings.REGITRA_TP_SOURCE_URL,
                    head_last_modified,
                    head_etag,
                )
                return AutoIngestResult(
                    outcome="skipped",
                    import_log_id=None,
                    error_summary=None,
                )

        # --- Step 2: prepare run dir + stream download. ----------------
        run_dir = make_run_dir(settings)
        zip_path = run_dir / "regitra.zip"
        snapshot_date = _derive_snapshot_date(head_last_modified)

        try:
            await _stream_download(settings.REGITRA_TP_SOURCE_URL, zip_path)
            # --- Step 3: defensive extract. ----------------------------
            csv_path = _safe_extract_csv(zip_path, run_dir)
        except Exception as exc:
            error_summary = _truncate_error(exc)
            log_id = await _write_failed_baseline(
                session,
                source_file_path=str(zip_path),
                error_summary=error_summary,
                snapshot_date=snapshot_date,
                upstream_last_modified=head_last_modified,
                upstream_etag=head_etag,
            )
            _LOGGER.error(
                "vehicles.auto_ingest.download_or_extract_failed url=%s zip=%s error=%s",
                settings.REGITRA_TP_SOURCE_URL,
                zip_path,
                error_summary,
            )
            return AutoIngestResult(
                outcome="failed",
                import_log_id=log_id,
                error_summary=error_summary,
            )

        # --- Step 4: invoke the existing ingest primitive. -------------
        ts_pre_invoke = datetime.now(tz=UTC)
        try:
            await stream_ingest(
                session,
                csv_path=csv_path,
                snapshot_date=snapshot_date,
            )
        except Exception as exc:
            error_summary = _truncate_error(exc)
            # stream_ingest writes its own failed row in a fresh tx; we
            # still try the post-update on it so the next day's HEAD has
            # an anchor. If the lookup misses (no row exists), fall back
            # to writing our own baseline.
            matched_id = await _post_update_upstream_columns(
                session,
                csv_path=csv_path,
                ts_pre_invoke=ts_pre_invoke,
                upstream_last_modified=head_last_modified,
                upstream_etag=head_etag,
            )
            if matched_id is None:
                matched_id = await _write_failed_baseline(
                    session,
                    source_file_path=str(csv_path),
                    error_summary=error_summary,
                    snapshot_date=snapshot_date,
                    upstream_last_modified=head_last_modified,
                    upstream_etag=head_etag,
                )
            _LOGGER.error(
                "vehicles.auto_ingest.ingest_failed csv=%s error=%s",
                csv_path,
                error_summary,
            )
            return AutoIngestResult(
                outcome="failed",
                import_log_id=matched_id,
                error_summary=error_summary,
            )

        # --- Step 5: post-update the upstream cols on the new row. -----
        matched_id = await _post_update_upstream_columns(
            session,
            csv_path=csv_path,
            ts_pre_invoke=ts_pre_invoke,
            upstream_last_modified=head_last_modified,
            upstream_etag=head_etag,
        )
        if matched_id is None:
            # Defensive: stream_ingest returned successfully but no row
            # matched our lookup. Write a baseline failed row so the
            # next HEAD compare still has an anchor and the discrepancy
            # is auditable.
            error_summary = (
                "stream_ingest returned but no import_log row matched the "
                f"post-update lookup (csv={csv_path}, ts={ts_pre_invoke})"
            )
            log_id = await _write_failed_baseline(
                session,
                source_file_path=str(csv_path),
                error_summary=_truncate_error(RuntimeError(error_summary)),
                snapshot_date=snapshot_date,
                upstream_last_modified=head_last_modified,
                upstream_etag=head_etag,
            )
            return AutoIngestResult(
                outcome="failed",
                import_log_id=log_id,
                error_summary=error_summary,
            )

        _LOGGER.info(
            "vehicles.auto_ingest.succeeded csv=%s import_log_id=%d "
            "last_modified=%s etag=%s",
            csv_path,
            matched_id,
            head_last_modified,
            head_etag,
        )
        return AutoIngestResult(
            outcome="succeeded",
            import_log_id=matched_id,
            error_summary=None,
        )

    finally:
        # REQ-8: retention prune runs regardless of outcome.
        try:
            _prune_old_cache_dirs(cache_dir, now=started_now)
        except Exception as exc:  # pragma: no cover — defence-in-depth
            _LOGGER.warning(
                "vehicles.auto_ingest.prune_unexpected_error error=%s",
                _truncate_error(exc),
            )

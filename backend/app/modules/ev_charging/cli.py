"""T05 — EV charging ingest CLI (REQ-3 / REQ-4).

Exposes a Typer ``app`` with two subcommands — ``ingest-catalog`` and
``ingest-status`` — mirroring the shape of
``app/modules/auth/cli.py``. Each subcommand accepts mutually-exclusive
``--source-file`` and ``--url`` options. When neither is supplied the
URL falls back to the matching ``settings.EV_CATALOG_FEED_URL`` /
``settings.EV_STATUS_FEED_URL`` default (the live vialietuva.lt DATEX II
endpoints; see ADR-0016 + the spec's Source-feeds table).

Behaviour:

* ``--source-file <path>`` — opens the local file in binary mode and
  hands the file object to the corresponding parser (``lxml.iterparse``
  consumes a path or a file-like object identically).
* ``--url <url>`` — fetches the body via ``httpx.AsyncClient`` and
  wraps the bytes in ``io.BytesIO`` so the parser's streaming idiom
  still applies.
* On uncaught exception, the inner service has already updated the
  ``ev_ingestion_run`` row with ``error`` + ``finished_at`` (T03 / T04
  contract); the CLI's job is to re-raise so Typer surfaces a non-zero
  exit code to the shell / Celery task wrapper.

Test seam: the module-level ``_SESSION_FACTORY`` defaults to
``app.core.db.async_session`` but tests can override it to a factory
that yields the testcontainers-bound session — mirroring the
``app/modules/auth/cli.py`` shape exactly so the implementer + reviewer
have one pattern to remember.

The CLI is invokable as ``python -m app.modules.ev_charging.cli ...``
(via the ``main`` shim + ``__main__`` guard below) and as ``uv run
python -m ...`` from the repo root per the spec REQ-3 / REQ-4
acceptance text.
"""

from __future__ import annotations

import asyncio
import io
import sys
from typing import TYPE_CHECKING

import httpx
import typer

from app.core.config import settings
from app.core.db import async_session as _default_session_factory
from app.core.logging import logger
from app.modules.ev_charging import services as _services

if TYPE_CHECKING:
    from collections.abc import Awaitable


# ``no_args_is_help=True`` + an explicit root callback keeps the two
# subcommands addressable (``ingest-catalog`` / ``ingest-status``)
# rather than Typer's single-command collapse.
app = typer.Typer(
    help="EV charging ingest CLI (DATEX II catalog + status feeds).",
    no_args_is_help=True,
)


@app.callback()
def _root() -> None:
    """Root callback — required so Typer treats the two ingest commands
    as real subcommand names rather than collapsing the CLI."""


# Test seam: tests may monkeypatch this to an async-context-manager
# factory that yields the testcontainers-backed ``AsyncSession``.
# Production uses the module-level ``async_session`` factory imported
# from ``app.core.db``.
_SESSION_FACTORY = _default_session_factory


# HTTP timeout for the ``--url`` path. The live catalog feed is ~17 MB
# and downloads in single-digit seconds on a reasonable connection; we
# allow a generous ceiling so a one-shot operator invocation does not
# trip on a slow link.
_HTTP_TIMEOUT_SECONDS = 60.0


def _run_async(coro: Awaitable[None]) -> None:
    """Execute ``coro`` whether or not an event loop is already running.

    Production path (CLI invoked from a shell): no loop is running →
    ``asyncio.run`` creates one, executes, and closes it.

    Test path (CLI invoked inside a ``pytest.mark.asyncio`` test via
    ``CliRunner``): the pytest-asyncio loop is already running in this
    thread, so ``asyncio.run`` would raise. Fall back to a dedicated
    thread running its own loop — mirrors ``app/modules/auth/cli.py``.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # No loop running — safe to use asyncio.run.
        asyncio.run(coro)  # type: ignore[arg-type]
        return

    # A loop is already running in this thread (pytest-asyncio test
    # execution). Offload to a fresh thread with its own loop.
    import threading

    error_box: list[BaseException] = []

    def _runner() -> None:
        try:
            asyncio.run(coro)  # type: ignore[arg-type]
        except BaseException as exc:
            # Capture and re-raise from the main thread so test-path
            # failures surface through CliRunner as ``result.exception``.
            error_box.append(exc)

    thread = threading.Thread(target=_runner)
    thread.start()
    thread.join()
    if error_box:
        raise error_box[0]


def _validate_mutually_exclusive(
    source_file: str | None,
    url: str | None,
) -> None:
    """Reject ``--source-file`` AND ``--url`` supplied together.

    Raises ``typer.BadParameter`` so Typer/Click renders the standard
    error with a non-zero exit code. The error string contains the
    phrase ``"mutually exclusive"`` so test assertions can pin it.
    """
    if source_file is not None and url is not None:
        raise typer.BadParameter(
            "--source-file and --url are mutually exclusive; pass at most one."
        )


async def _fetch_url_bytes(url: str) -> io.BytesIO:
    """Fetch ``url`` via ``httpx.AsyncClient`` and return the body as
    an in-memory binary stream.

    The parser's ``lxml.iterparse`` consumes either a path or a
    file-like object; ``BytesIO`` keeps the call site uniform between
    the ``--source-file`` and ``--url`` paths. Memory cost is the feed
    body size (~17 MB for the catalog, much smaller for status) — well
    within the constraints documented in the spec.
    """
    async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT_SECONDS) as client:
        response = await client.get(url)
        response.raise_for_status()
        return io.BytesIO(response.content)


async def _ingest_catalog_async(source_file: str | None, url: str | None) -> None:
    """Open a session and invoke ``services.ingest_catalog``.

    Resolves the source: ``--source-file`` → open the local path in
    binary mode; ``--url`` → fetch via ``httpx``; neither →
    ``settings.EV_CATALOG_FEED_URL``.
    """
    async with _SESSION_FACTORY() as session:
        if source_file is not None:
            with open(source_file, "rb") as fh:
                # Look up the service function at CALL time (not import
                # time) so test monkeypatches against
                # ``app.modules.ev_charging.services.ingest_catalog``
                # take effect — the import-time alias would bind the
                # original function and bypass the patch.
                await _services.ingest_catalog(session, fh)
            return

        target_url = url if url is not None else settings.EV_CATALOG_FEED_URL
        stream = await _fetch_url_bytes(target_url)
        await _services.ingest_catalog(session, stream)


async def _ingest_status_async(source_file: str | None, url: str | None) -> None:
    """Open a session and invoke ``services.ingest_status``.

    Same source-resolution logic as ``_ingest_catalog_async`` but
    routed to the status feed default + the status ingest service.
    """
    async with _SESSION_FACTORY() as session:
        if source_file is not None:
            with open(source_file, "rb") as fh:
                await _services.ingest_status(session, fh)
            return

        target_url = url if url is not None else settings.EV_STATUS_FEED_URL
        stream = await _fetch_url_bytes(target_url)
        await _services.ingest_status(session, stream)


@app.command("ingest-catalog")
def ingest_catalog(
    source_file: str | None = typer.Option(
        None,
        "--source-file",
        help=(
            "Local DATEX II catalog XML file to ingest. Mutually exclusive with --url."
        ),
    ),
    url: str | None = typer.Option(
        None,
        "--url",
        help=(
            "URL of the catalog XML to fetch and ingest. Defaults to "
            "settings.EV_CATALOG_FEED_URL when neither --source-file "
            "nor --url is supplied. Mutually exclusive with "
            "--source-file."
        ),
    ),
) -> None:
    """Ingest the EV charging catalog feed (REQ-3).

    Streams the DATEX II ``EnergyInfrastructureTablePublication`` XML
    via ``lxml.iterparse`` and upserts ``ev_station`` + ``ev_connector``
    rows. Records an ``ev_ingestion_run`` audit row (``feed_kind='catalog'``)
    with counters + ``finished_at`` on clean exit, or ``error``
    truncated to 4 KB + ``finished_at`` on exception.

    Exit codes:

    * ``0`` — clean run.
    * non-zero — uncaught exception inside the service (audit row's
      ``error`` is populated by the service before re-raising).
    """
    _validate_mutually_exclusive(source_file, url)
    logger.info(
        "ev_charging.cli.ingest_catalog_start",
        extra={
            "event": "ev_charging.cli.ingest_catalog_start",
            "source_file": source_file,
            "url": url,
        },
    )
    try:
        _run_async(_ingest_catalog_async(source_file=source_file, url=url))
    except Exception as exc:
        # The inner service (T03) has already updated the
        # ``ev_ingestion_run`` row with ``error`` + ``finished_at``
        # before re-raising. The CLI converts the exception into a
        # non-zero exit code via ``typer.Exit`` so operators / Celery
        # task wrappers see the failure without a raw traceback.
        logger.error(
            "ev_charging.cli.ingest_catalog_failed",
            extra={
                "event": "ev_charging.cli.ingest_catalog_failed",
                "error": f"{type(exc).__name__}: {exc}",
            },
        )
        typer.echo(
            f"ingest-catalog failed: {type(exc).__name__}: {exc}",
            err=True,
        )
        raise typer.Exit(code=1) from exc


@app.command("ingest-status")
def ingest_status(
    source_file: str | None = typer.Option(
        None,
        "--source-file",
        help=("Local DATEX II status XML file to ingest. Mutually exclusive with --url."),
    ),
    url: str | None = typer.Option(
        None,
        "--url",
        help=(
            "URL of the status XML to fetch and ingest. Defaults to "
            "settings.EV_STATUS_FEED_URL when neither --source-file "
            "nor --url is supplied. Mutually exclusive with "
            "--source-file."
        ),
    ),
) -> None:
    """Ingest the EV charging status feed (REQ-4).

    Streams the DATEX II ``EnergyInfrastructureStatusPublication`` XML
    via ``lxml.iterparse`` and APPENDs rows to ``ev_status_snapshot``
    in batches (default 1000). Records an ``ev_ingestion_run`` audit
    row (``feed_kind='status'``) with ``status_rows_inserted`` +
    ``finished_at`` on clean exit.

    Unknown ``(site_id, station_id, connector_index)`` tuples are
    skipped with one Logfire warning per unknown tuple per run; the
    catalog must therefore be ingested at least once before status
    ingestion has anything to resolve against.

    Exit codes mirror ``ingest-catalog``.
    """
    _validate_mutually_exclusive(source_file, url)
    logger.info(
        "ev_charging.cli.ingest_status_start",
        extra={
            "event": "ev_charging.cli.ingest_status_start",
            "source_file": source_file,
            "url": url,
        },
    )
    try:
        _run_async(_ingest_status_async(source_file=source_file, url=url))
    except Exception as exc:
        # Symmetric exit-code handling with ``ingest-catalog``: the
        # inner service (T04) has already updated the
        # ``ev_ingestion_run`` row with ``error`` before re-raising;
        # convert to a non-zero exit so the failure surfaces cleanly.
        logger.error(
            "ev_charging.cli.ingest_status_failed",
            extra={
                "event": "ev_charging.cli.ingest_status_failed",
                "error": f"{type(exc).__name__}: {exc}",
            },
        )
        typer.echo(
            f"ingest-status failed: {type(exc).__name__}: {exc}",
            err=True,
        )
        raise typer.Exit(code=1) from exc


def main() -> None:  # pragma: no cover — entry-point shim
    """Console-script entrypoint for ``python -m app.modules.ev_charging.cli``."""
    sys.exit(app(prog_name="autointel-ev-charging") or 0)


__all__ = [
    "app",
    "ingest_catalog",
    "ingest_status",
    "main",
]


if __name__ == "__main__":  # pragma: no cover — script-mode entry
    main()

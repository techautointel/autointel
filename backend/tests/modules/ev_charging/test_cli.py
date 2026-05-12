"""T05 — Typer CLI for catalog + status ingest.

Tests the ``app.modules.ev_charging.cli`` Typer app's two subcommands —
``ingest-catalog`` and ``ingest-status`` — against the hand-crafted
``catalog-sample.xml`` + ``status-sample.xml`` fixtures.

Contract per spec.md REQ-3 / REQ-4 + tasks.md T05:

1. ``ingest-catalog --source-file fixtures/catalog-sample.xml``
   → exit 0; ``ev_station`` rows populated; the recorded
   ``ev_ingestion_run`` row carries ``feed_kind='catalog'`` and
   ``error IS NULL``.
2. ``ingest-status --source-file fixtures/status-sample.xml``
   (after a successful catalog ingest) → exit 0;
   ``ev_status_snapshot`` rows inserted.
3. **Forced exception path**: monkeypatch ``services.ingest_catalog``
   to raise mid-stream → CLI exits non-zero;
   ``ev_ingestion_run.error`` populated and ``finished_at`` set.

The CLI mirrors ``app/modules/auth/cli.py`` — a Typer ``app``,
a ``_SESSION_FACTORY`` test seam (defaults to ``app.core.db.async_session``,
monkeypatched here to the testcontainer-bound session), and a
``_run_async`` helper that handles both the production "no running
loop" path and the pytest-asyncio "loop already running" path.

The ``--source-file`` / ``--url`` flags are mutually exclusive; the
default URL path falls back to ``settings.EV_CATALOG_FEED_URL`` /
``settings.EV_STATUS_FEED_URL``. The URL path uses ``httpx.AsyncClient``
to fetch the body before handing the in-memory bytes to the parser.
This test file exercises only the ``--source-file`` paths; ``--url``
HTTP I/O is covered indirectly via the Celery integration in T08.
"""

from __future__ import annotations

import importlib
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from app.modules.ev_charging.models import (
    EvIngestionRun,
    EvStation,
    EvStatusSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


FIXTURES_DIR = Path(__file__).parent / "fixtures"
CATALOG_FIXTURE = FIXTURES_DIR / "catalog-sample.xml"
STATUS_FIXTURE = FIXTURES_DIR / "status-sample.xml"


def _fresh_cli_module():
    """Re-import the CLI module so a clean ``_SESSION_FACTORY`` is in scope."""
    sys.modules.pop("app.modules.ev_charging.cli", None)
    return importlib.import_module("app.modules.ev_charging.cli")


def _session_factory_for(async_db_session: AsyncSession):
    """Return a zero-arg async-context-manager factory wrapping the test
    session so the CLI's ``async with _SESSION_FACTORY() as session`` block
    yields the same test-bound session.

    Mirrors the pattern from ``tests/modules/auth/test_cli_create_user.py``.
    """

    @asynccontextmanager
    async def _factory():
        yield async_db_session

    return _factory


def _invoke_cli(
    cli_module,
    args: list[str],
    session_factory,
) -> tuple[int, str, str]:
    """Invoke the CLI with a CliRunner, swapping the CLI's session factory
    for the test's ``async_db_session`` wrapper.

    Returns ``(exit_code, stdout, stderr)``. If the CLI raised a
    non-SystemExit exception, re-raise so test failures surface naturally.
    """
    try:
        runner = CliRunner(mix_stderr=False)
    except TypeError:  # pragma: no cover — older click
        runner = CliRunner()

    original = getattr(cli_module, "_SESSION_FACTORY", None)
    cli_module._SESSION_FACTORY = session_factory
    try:
        result = runner.invoke(cli_module.app, args)
    finally:
        cli_module._SESSION_FACTORY = original

    stdout = result.stdout or ""
    stderr = getattr(result, "stderr", "") or ""
    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    return result.exit_code, stdout, stderr


# ---------------------------------------------------------------------------
# T05 case 1 — ingest-catalog --source-file
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_catalog_source_file_inserts_stations(
    async_db_session: AsyncSession,
) -> None:
    """T05 / REQ-3 acceptance: ``ingest-catalog --source-file ...`` exits
    with code 0; ``ev_station`` is populated; the recorded
    ``ev_ingestion_run`` row has ``feed_kind='catalog'`` and
    ``error IS NULL``.
    """
    cli_module = _fresh_cli_module()
    exit_code, stdout, stderr = _invoke_cli(
        cli_module,
        ["ingest-catalog", "--source-file", str(CATALOG_FIXTURE)],
        _session_factory_for(async_db_session),
    )

    assert exit_code == 0, f"exit={exit_code} stdout={stdout!r} stderr={stderr!r}"

    stations = (await async_db_session.execute(select(EvStation))).scalars().all()
    assert len(stations) >= 1, "ev_station should be populated"

    runs = (await async_db_session.execute(select(EvIngestionRun))).scalars().all()
    assert len(runs) == 1
    run = runs[0]
    assert run.feed_kind == "catalog"
    assert run.error is None
    assert run.finished_at is not None


# ---------------------------------------------------------------------------
# T05 case 2 — ingest-status --source-file (after catalog seed)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_status_source_file_inserts_snapshots(
    async_db_session: AsyncSession,
) -> None:
    """T05 / REQ-4 acceptance: after a successful catalog ingest, the
    ``ingest-status --source-file ...`` CLI exits 0 and ``ev_status_snapshot``
    rows are inserted.
    """
    cli_module = _fresh_cli_module()
    factory = _session_factory_for(async_db_session)

    # Seed catalog so the status path resolves connectors.
    exit_code, stdout, stderr = _invoke_cli(
        cli_module,
        ["ingest-catalog", "--source-file", str(CATALOG_FIXTURE)],
        factory,
    )
    assert exit_code == 0, f"catalog seed failed: stderr={stderr!r}"

    exit_code, stdout, stderr = _invoke_cli(
        cli_module,
        ["ingest-status", "--source-file", str(STATUS_FIXTURE)],
        factory,
    )
    assert exit_code == 0, f"exit={exit_code} stdout={stdout!r} stderr={stderr!r}"

    snapshots = (await async_db_session.execute(select(EvStatusSnapshot))).scalars().all()
    assert len(snapshots) >= 1, "ev_status_snapshot should be populated"

    status_runs = (
        (
            await async_db_session.execute(
                select(EvIngestionRun).where(EvIngestionRun.feed_kind == "status")
            )
        )
        .scalars()
        .all()
    )
    assert len(status_runs) == 1
    assert status_runs[0].error is None
    assert status_runs[0].finished_at is not None


# ---------------------------------------------------------------------------
# T05 case 3 — forced exception path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_catalog_exception_path_records_error_and_exits_nonzero(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T05 acceptance: when the inner ``services.ingest_catalog`` raises,
    the CLI exits non-zero AND the ``ev_ingestion_run`` row is updated
    with ``error`` populated and ``finished_at`` set.

    The service itself owns the audit-row-update-on-error path (T03);
    the CLI's responsibility is to surface a non-zero exit code so an
    operator (or Celery beat) notices. We monkeypatch
    ``app.modules.ev_charging.services.ingest_catalog`` AFTER the CLI
    module is imported, but the CLI must look the symbol up at call
    time (NOT bind it at import time) so the patch takes effect.
    """
    cli_module = _fresh_cli_module()

    class _BoomError(RuntimeError):
        """Sentinel error so we can assert it bubbled."""

    # The fake ``ingest_catalog`` below mirrors the audit-row-on-error
    # pattern (T03): open a session, insert an EvIngestionRun row
    # tagged with the error + finished_at, commit, then raise so the
    # CLI's exception handler converts it into a non-zero exit.
    async def _boom(session, _source):
        from datetime import UTC, datetime

        run = EvIngestionRun(
            started_at=datetime.now(tz=UTC),
            finished_at=datetime.now(tz=UTC),
            source_url=str(CATALOG_FIXTURE),
            feed_kind="catalog",
            error="injected: boom",
        )
        session.add(run)
        await session.commit()
        raise _BoomError("injected: boom")

    # The CLI binds the symbol from
    # ``app.modules.ev_charging.services`` at call time, so patching
    # the service module's attribute (rather than the CLI module's
    # imported alias) is the right scope.
    monkeypatch.setattr(
        "app.modules.ev_charging.services.ingest_catalog",
        _boom,
    )

    exit_code, stdout, stderr = _invoke_cli(
        cli_module,
        ["ingest-catalog", "--source-file", str(CATALOG_FIXTURE)],
        _session_factory_for(async_db_session),
    )

    assert exit_code != 0, (
        f"CLI must exit non-zero on uncaught service exception "
        f"(exit={exit_code} stdout={stdout!r} stderr={stderr!r})"
    )

    runs = (await async_db_session.execute(select(EvIngestionRun))).scalars().all()
    # The fake ingest_catalog inserted one error-tagged run row before
    # raising. The CLI must NOT have created any other ev_ingestion_run
    # row (the audit-row contract belongs to the service, not the CLI).
    assert len(runs) == 1
    error_run = runs[0]
    assert error_run.feed_kind == "catalog"
    assert error_run.error is not None
    assert error_run.finished_at is not None


# ---------------------------------------------------------------------------
# T05 — CLI shape: --help shows both subcommands + the two source flags
# ---------------------------------------------------------------------------


def test_cli_help_lists_ingest_catalog_and_ingest_status() -> None:
    """T05 acceptance: ``python -m app.modules.ev_charging.cli --help``
    shows ``ingest-catalog`` + ``ingest-status`` as subcommands.

    Also asserts the two source flags (``--source-file`` and ``--url``)
    are surfaced on each subcommand's help so the operator UX matches
    the spec.
    """
    cli_module = _fresh_cli_module()
    try:
        runner = CliRunner(mix_stderr=False)
    except TypeError:  # pragma: no cover — older click
        runner = CliRunner()

    result = runner.invoke(cli_module.app, ["--help"])
    assert result.exit_code == 0, result.output
    assert "ingest-catalog" in result.output
    assert "ingest-status" in result.output

    catalog_help = runner.invoke(cli_module.app, ["ingest-catalog", "--help"])
    assert catalog_help.exit_code == 0, catalog_help.output
    assert "--source-file" in catalog_help.output
    assert "--url" in catalog_help.output

    status_help = runner.invoke(cli_module.app, ["ingest-status", "--help"])
    assert status_help.exit_code == 0, status_help.output
    assert "--source-file" in status_help.output
    assert "--url" in status_help.output


def test_cli_mutually_exclusive_source_file_and_url_rejected() -> None:
    """T05 acceptance: passing BOTH ``--source-file`` AND ``--url`` on
    the same subcommand exits non-zero with a clear error (mutually
    exclusive per the task spec).
    """
    cli_module = _fresh_cli_module()
    try:
        runner = CliRunner(mix_stderr=False)
    except TypeError:  # pragma: no cover — older click
        runner = CliRunner()

    result = runner.invoke(
        cli_module.app,
        [
            "ingest-catalog",
            "--source-file",
            str(CATALOG_FIXTURE),
            "--url",
            "https://example.invalid/feed",
        ],
    )
    assert result.exit_code != 0
    combined = (result.stdout or "") + (getattr(result, "stderr", "") or "")
    assert (
        "mutually exclusive" in combined.lower()
        or "cannot" in combined.lower()
        or "both" in combined.lower()
    )

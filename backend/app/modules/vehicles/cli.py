"""Vehicles bounded-context CLI (T05 — REQ-3, REQ-4, REQ-5).

Exposes a Typer ``ingest`` command that streams the publisher's TP CSV
into ``vehicle_snapshots`` via
:func:`app.modules.vehicles.services.stream_ingest`. T02 of
``data-ingestion-tp-perf`` renamed the original loader to
``stream_ingest_legacy``; T03 introduces the new ``stream_ingest``
skeleton (T04..T07 fill in the COPY pipeline) and re-wires the CLI
to dispatch through it. A ``--legacy`` flag dispatches to the legacy
loader instead — this realizes REQ-ROLLBACK as a runtime flag (faster
than the import-rename rollback recipe documented in the spec; both
remain valid).

Behaviour mirrors :mod:`app.modules.auth.cli`:

* ``no_args_is_help=True`` + an explicit empty ``@app.callback()`` keeps
  the single ``ingest`` subcommand addressable as a real subcommand
  rather than collapsing to the root command.
* ``_SESSION_FACTORY`` is a module-level test seam: it defaults to
  ``app.core.db.async_session`` but tests monkey-patch it to point at
  the testcontainer-backed session so the CLI reuses the per-test
  transaction.
* ``_run_async`` runs the coroutine in a dedicated thread when an event
  loop is already active (the pytest-asyncio test path) and via
  ``asyncio.run`` otherwise (the production CLI path).

CLI contract:

.. code-block:: sh

    cd backend && uv run python -m app.modules.vehicles.cli ingest \\
        --csv ../src/data/Atviri_TP_parko_duomenys.csv \\
        --snapshot-date 2026-01-01

REQ-3 acceptance: streams row-by-row, batched 5 000 rows per
``INSERT ... ON CONFLICT DO NOTHING``. REQ-4: re-running the same
``(snapshot_date, csv)`` is a no-op. REQ-5: an ``import_log`` row
captures start, finish, and (on failure) a single-line error summary.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date, datetime
from pathlib import Path  # noqa: TC003 — runtime-resolved by Typer Option type

import typer

from app.core.config import settings as _runtime_settings
from app.core.db import async_session as _default_session_factory

# Imports are referenced lazily via module attribute lookup in
# ``_ingest_async`` so ``unittest.mock.patch.object(cli_module, ...)``
# can swap them at test time. The ``noqa`` keeps ruff happy without
# papering over genuinely unused names elsewhere.
from app.modules.vehicles.auto_ingest import auto_ingest_if_new  # noqa: F401
from app.modules.vehicles.services import (  # noqa: F401
    stream_ingest,
    stream_ingest_legacy,
)

# Test seam: tests may set this to an async-context-manager factory
# yielding the testcontainer-backed ``AsyncSession``. Production uses
# the ``async_session`` factory imported from ``app.core.db``.
_SESSION_FACTORY = _default_session_factory

app = typer.Typer(help="Vehicles ingestion CLI.", no_args_is_help=True)


@app.callback()
def _root() -> None:
    """Root callback — required so Typer treats ``ingest`` as a real
    subcommand name rather than collapsing the single-command CLI."""


def _parse_snapshot_date(raw: str) -> date:
    """Parse a ``YYYY-MM-DD`` string into a :class:`datetime.date`.

    Surfaced as a tiny helper so the test for argv-parsing failure
    paths can be added later without re-stating the format.
    """
    return datetime.strptime(raw, "%Y-%m-%d").date()


async def _ingest_async(
    csv_path: Path,
    snapshot_date: date,
    *,
    legacy: bool = False,
    verify: bool = False,
) -> None:
    """Open a session and invoke the selected loader.

    Wraps the service call to keep the Typer command body free of
    ``async with`` plumbing — the same separation the auth CLI uses
    between ``_create_user_async`` and the ``create_user`` command.

    Default dispatch (``legacy=False``) routes to :func:`stream_ingest`
    (the COPY-pipeline loader). With ``legacy=True`` (CLI ``--legacy``
    flag), routes to :func:`stream_ingest_legacy` — REQ-ROLLBACK as a
    runtime flag.

    ``verify=True`` (CLI ``--verify`` flag) propagates to the new loader
    only — the legacy loader has no ``verify`` kwarg. T09 wires this
    through; the verifier itself is a SELECT-only divergence detector
    (:func:`app.modules.vehicles.services._verify_collision_counts`)
    invoked AFTER index recreation per REQ-VERIFY-OPT.
    """
    # Resolve via attribute access on the CLI module so test patches
    # (``patch.object(cli_module, "stream_ingest", ...)``) take effect:
    # a bare ``stream_ingest(...)`` call would bind to the import-time
    # name and bypass monkey-patching.
    import sys as _sys

    cli_module = _sys.modules[__name__]
    async with _SESSION_FACTORY() as session:
        if legacy:
            # The legacy loader pre-dates --verify and has no such kwarg
            # — REQ-LEGACY freezes its signature. Skip ``verify`` here.
            await cli_module.stream_ingest_legacy(
                session, csv_path=csv_path, snapshot_date=snapshot_date
            )
        else:
            await cli_module.stream_ingest(
                session,
                csv_path=csv_path,
                snapshot_date=snapshot_date,
                verify=verify,
            )

    # ai-1-parts-demand-foundation REQ-6: dispatch the parts-demand
    # refresh task after the ingest completes successfully. Wrapped in a
    # ``try/except Exception`` so a Redis broker outage cannot fail an
    # otherwise-successful ingest — design.md "Risk: Celery hook attaches
    # to a CLI-only ingest path today (no existing Celery chain to
    # `link` to)". Lazy-imported so ``unittest.mock.patch`` can target
    # the ``parts.tasks`` module directly.
    try:
        from app.modules.parts.tasks import refresh_parts_demand_estimate

        refresh_parts_demand_estimate.delay(snapshot_date.isoformat())
    except Exception as exc:  # pragma: no cover — defensive broker guard
        import logging

        logging.getLogger("vehicles.cli").warning(
            "parts refresh dispatch failed (ingest succeeded; "
            "materialization will run on the next ingest): %s",
            exc,
        )


@app.command("ingest")
def ingest(
    csv_path: Path = typer.Option(
        ...,
        "--csv",
        help="Path to the publisher's TP CSV (e.g. Atviri_TP_parko_duomenys.csv).",
        exists=False,  # let the loader emit the FileNotFoundError + import_log
        file_okay=True,
        dir_okay=False,
        resolve_path=True,
    ),
    snapshot_date: str = typer.Option(
        ...,
        "--snapshot-date",
        help="Snapshot date in YYYY-MM-DD format (e.g. 2026-01-01).",
    ),
    legacy: bool = typer.Option(
        False,
        "--legacy",
        help=(
            "Dispatch to the legacy row-by-row INSERT loader "
            "(stream_ingest_legacy) instead of the new COPY pipeline. "
            "REQ-ROLLBACK runtime escape hatch."
        ),
    ),
    verify: bool = typer.Option(
        False,
        "--verify",
        help=(
            "After ingest + index recreation, re-check that the new "
            "pipeline's stored soft_identity_collision_count values "
            "match the values a fresh GROUP BY soft_identity_hash "
            "would produce. Detects pipeline divergence between the "
            "new COPY loader and the legacy two-pass loader. "
            "REQ-VERIFY-OPT — opt-in; default off keeps wall-time "
            "unaffected."
        ),
    ),
) -> None:
    """Stream-ingest a TP CSV into ``vehicle_snapshots``.

    Default path runs the new COPY-pipeline loader
    (:func:`stream_ingest`); pass ``--legacy`` to dispatch through the
    pre-perf-fix row-by-row loader (:func:`stream_ingest_legacy`).

    REQ-3: rows stream row-by-row through ``csv.DictReader``, batched in
    groups of 5 000 per ``INSERT ... ON CONFLICT (snapshot_date, row_hash)
    DO NOTHING``. Lookup-table FKs are auto-discovered. Three derived
    columns and three identity columns (REQ-13) are computed at insert
    time.

    REQ-4: a second invocation against the same ``(snapshot_date, csv)``
    is a no-op — every row's ``row_hash`` already exists, so
    ``row_count_loaded == 0`` and ``row_count_skipped == row_count_in``.

    REQ-5: an ``import_log`` row tracks start / finish / status. On
    failure the row lands at ``status='failed'`` with a single-line
    ``error_summary`` and a non-zero CLI exit code.
    """
    parsed_date = _parse_snapshot_date(snapshot_date)
    coro = _ingest_async(
        csv_path=csv_path,
        snapshot_date=parsed_date,
        legacy=legacy,
        verify=verify,
    )
    _run_async(coro)


async def _regitra_pull_async(*, force: bool) -> None:
    """Open a session and invoke the auto-ingest service (REQ-9).

    Mirrors :func:`_ingest_async`'s separation of session plumbing from
    the Typer command body. The service call is resolved via module
    attribute lookup so ``patch.object(cli_module, "auto_ingest_if_new", ...)``
    swap-in at test time reaches the real callable.

    On ``outcome="failed"`` we raise so :func:`_run_async` surfaces a
    non-zero CLI exit code (REQ-9 acceptance bullet 3). On ``"skipped"``
    / ``"succeeded"`` we return normally — the operator sees exit code 0.
    """
    import sys as _sys

    cli_module = _sys.modules[__name__]
    async with _SESSION_FACTORY() as session:
        result = await cli_module.auto_ingest_if_new(
            session,
            settings=_runtime_settings,
            force=force,
        )

    if result.outcome == "failed":
        raise RuntimeError(
            f"regitra-pull failed: {result.error_summary or 'unknown error'}"
        )


@app.command("regitra-pull")
def regitra_pull(
    force: bool = typer.Option(
        False,
        "--force",
        help=(
            "Skip the HEAD compare and always download + ingest the upstream "
            "ZIP. Default (False) honors REQ-2 — when the publisher's "
            "Last-Modified + ETag match the latest succeeded run, the "
            "subcommand returns exit 0 without writing to the DB or the "
            "filesystem."
        ),
    ),
) -> None:
    """Pull the upstream Regitra TP ZIP if the publisher has a new version.

    Wraps :func:`app.modules.vehicles.auto_ingest.auto_ingest_if_new` —
    the same service the daily Celery beat task invokes. Defaults to the
    HEAD-compare path; pass ``--force`` to bypass the compare and always
    download + ingest (operator escape hatch for re-pulling the same
    upstream file).

    REQ-9 contract:

    * Exit code 0 on ``outcome="skipped"`` (REQ-2 HEAD match) and on
      ``outcome="succeeded"``.
    * Non-zero on ``outcome="failed"`` (REQ-7 — any uncaught exception
      in the HEAD / download / extract / ingest section).
    """
    _run_async(_regitra_pull_async(force=force))


def _run_async(coro: object) -> None:
    """Execute ``coro`` whether or not an event loop is already running.

    Production path (CLI invoked from a shell): no loop running →
    ``asyncio.run`` creates one, executes, closes it.

    Test path (CLI invoked inside a ``pytest.mark.asyncio`` test via
    ``CliRunner``): a loop is already running in the test thread, so
    ``asyncio.run`` would raise. Fall back to a dedicated thread with
    its own loop — mirrors :mod:`app.modules.auth.cli` exactly.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)  # type: ignore[arg-type]
        return

    import threading

    error_box: list[BaseException] = []

    def _runner() -> None:
        try:
            asyncio.run(coro)  # type: ignore[arg-type]
        except BaseException as exc:
            error_box.append(exc)

    thread = threading.Thread(target=_runner)
    thread.start()
    thread.join()
    if error_box:
        raise error_box[0]


def main() -> None:  # pragma: no cover — entry-point shim for console scripts
    """Console-script entrypoint. Exists for `python -m app.modules.vehicles.cli`."""
    sys.exit(app(prog_name="autointel-vehicles") or 0)


__all__ = ["app", "ingest", "main", "regitra_pull"]


if __name__ == "__main__":  # pragma: no cover — script-mode entry
    main()

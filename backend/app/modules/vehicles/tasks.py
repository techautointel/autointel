"""Celery tasks for the vehicles module (regitra-auto-ingest T05, REQ-10).

Single task ``girena.vehicles.regitra_auto_ingest`` that delegates to
:func:`app.modules.vehicles.auto_ingest.auto_ingest_if_new` — the same
orchestrator the ``regitra-pull`` CLI subcommand calls.

The task is sync-shaped (Celery's worker model is sync); the body opens
an async session via :data:`app.core.db.async_session` and runs the
orchestrator inside a fresh event loop via ``asyncio.run``. Mirrors the
ev-charging tasks pattern at :mod:`app.modules.ev_charging.tasks` and
the parts-demand refresh pattern at :mod:`app.modules.parts.tasks`.

Beat schedule entry (daily 04:00 UTC, ``crontab(hour='4', minute='0')``)
lives in :mod:`app.core.celery` per ADR-0008; this module only declares
the task callable.

Failure-handling contract (REQ-7 / Pre-resolved decision §8): any
uncaught exception raised by ``auto_ingest_if_new`` propagates to the
Celery worker so the failure is logged + visible in the result backend.
There is NO in-task retry / exponential backoff — the next day's beat
run is the retry surface (Pre-resolved decision §8). Note that the
service ITSELF already converts most exceptions into a baseline
``failed`` ``import_log`` row + ``AutoIngestResult(outcome='failed')``
return value; only truly catastrophic errors (e.g. DB unreachable
before any session work) escape as exceptions here.
"""

from __future__ import annotations

import asyncio

from app.core.celery import celery_app
from app.core.config import settings
from app.core.db import async_session
from app.modules.vehicles.auto_ingest import AutoIngestResult, auto_ingest_if_new


async def _run_auto_ingest() -> AutoIngestResult:
    """Open an async session and dispatch the auto-ingest orchestrator.

    Returns the :class:`AutoIngestResult` so the Celery worker log
    records the outcome / row id / error summary per run.
    """
    async with async_session() as session:
        return await auto_ingest_if_new(session, settings=settings)


@celery_app.task(name="girena.vehicles.regitra_auto_ingest")
def regitra_auto_ingest() -> dict[str, object]:
    """REQ-10: Celery wrapper around :func:`auto_ingest_if_new`.

    Runs daily at 04:00 UTC per the beat schedule entry in
    :mod:`app.core.celery`. Returns a JSON-serializable dict with the
    run's outcome / row id / error summary so the result backend
    records actionable detail per run.

    Sync-shaped wrapper — Celery's worker model is sync; the body opens
    an async session inside a fresh event loop via ``asyncio.run``,
    mirroring the parts-demand task pattern at
    :mod:`app.modules.parts.tasks` and the ev-charging tasks pattern at
    :mod:`app.modules.ev_charging.tasks`.
    """
    result = asyncio.run(_run_auto_ingest())
    return {
        "outcome": result.outcome,
        "import_log_id": result.import_log_id,
        "error_summary": result.error_summary,
    }

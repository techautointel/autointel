"""Celery tasks for the EV charging module (T08, REQ-5).

Three tasks registered on the shared ``celery_app``:

- ``girena.ev_charging.ingest_catalog`` — pull the catalog feed from
  ``settings.EV_CATALOG_FEED_URL``, stream-parse + upsert via
  :func:`app.modules.ev_charging.services.ingest_catalog`.
- ``girena.ev_charging.ingest_status`` — pull the status feed from
  ``settings.EV_STATUS_FEED_URL``, stream-parse + append via
  :func:`app.modules.ev_charging.services.ingest_status`.
- ``girena.ev_charging.prune_status_snapshots`` — delete status snapshots
  older than ``settings.EV_STATUS_RETENTION_DAYS`` via
  :func:`app.modules.ev_charging.services.prune_status_snapshots`.

REQ-5 acceptance contract:

- All three tasks **share the same code path as the CLI** —
  ``app.modules.ev_charging.cli`` calls the exact same service functions
  and the task wrappers below simply open an async session + invoke the
  service. Tests pin this via ``inspect.getsource`` grep.
- All three are decorated with ``@celery_app.task(name=...)`` so beat
  schedule entries can reference them by their canonical name string.
- The tasks are sync-shaped (Celery's worker model is sync); each opens
  an async session via :data:`app.core.db.async_session` and runs the
  service inside a fresh event loop via ``asyncio.run``. Mirrors the
  parts-demand task pattern at ``app.modules.parts.tasks``.

Beat schedule entries live in :mod:`app.core.celery` per ADR-0008; this
module only declares the task callables.
"""

from __future__ import annotations

import asyncio
import io

import httpx

from app.core.celery import celery_app
from app.core.config import settings
from app.core.db import async_session
from app.modules.ev_charging import services

# HTTP timeout for catalog / status pulls (seconds). The catalog feed is
# ~17 MB and a 60 s timeout has comfortable headroom for the worst case.
_FEED_HTTP_TIMEOUT = 60.0


async def _fetch_feed_body(url: str) -> bytes:
    """Pull the feed body via ``httpx.AsyncClient``.

    Returns the raw bytes; the parser layer wraps them in ``io.BytesIO``
    so the streaming idiom (``lxml.iterparse``) still applies.
    """
    async with httpx.AsyncClient(timeout=_FEED_HTTP_TIMEOUT) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.content


async def _run_ingest_catalog(url: str) -> int:
    """Run the catalog ingest end-to-end against ``url``.

    Returns ``stations_seen`` so the caller (Celery worker) can log
    progress. Opens its own async session via
    :data:`app.core.db.async_session`.
    """
    body = await _fetch_feed_body(url)
    async with async_session() as session:
        result = await services.ingest_catalog(session, io.BytesIO(body))
        return result.stations_seen


async def _run_ingest_status(url: str) -> int:
    """Run the status ingest end-to-end against ``url``.

    Returns ``status_rows_inserted`` so the caller can log progress.
    """
    body = await _fetch_feed_body(url)
    async with async_session() as session:
        result = await services.ingest_status(session, io.BytesIO(body))
        return result.status_rows_inserted


async def _run_prune_status_snapshots(retention_days: int) -> int:
    """Run the prune task end-to-end."""
    async with async_session() as session:
        return await services.prune_status_snapshots(session, retention_days)


@celery_app.task(name="girena.ev_charging.ingest_catalog")
def ingest_ev_catalog() -> int:
    """REQ-5: Celery wrapper around :func:`services.ingest_catalog`.

    Pulls the catalog feed from ``settings.EV_CATALOG_FEED_URL`` and
    upserts the catalog tables. Returns ``stations_seen`` so the worker
    log records the work done per run.

    Sync-shaped wrapper — Celery's worker model is sync; the body opens
    an async session inside a fresh event loop via ``asyncio.run``,
    mirroring the parts-demand task pattern at
    :mod:`app.modules.parts.tasks`.
    """
    url = settings.EV_CATALOG_FEED_URL
    return asyncio.run(_run_ingest_catalog(url))


@celery_app.task(name="girena.ev_charging.ingest_status")
def ingest_ev_status() -> int:
    """REQ-5: Celery wrapper around :func:`services.ingest_status`.

    Pulls the status feed from ``settings.EV_STATUS_FEED_URL`` and
    appends status snapshots. Returns ``status_rows_inserted`` so the
    worker log records the work done per run.
    """
    url = settings.EV_STATUS_FEED_URL
    return asyncio.run(_run_ingest_status(url))


@celery_app.task(name="girena.ev_charging.prune_status_snapshots")
def prune_ev_status_snapshots() -> int:
    """REQ-5: Celery wrapper around :func:`services.prune_status_snapshots`.

    Deletes status snapshots older than ``settings.EV_STATUS_RETENTION_DAYS``
    (default 30 days, config-driven per REQ-5 acceptance). Returns the
    deleted-row count for worker-log visibility.
    """
    return asyncio.run(_run_prune_status_snapshots(settings.EV_STATUS_RETENTION_DAYS))

"""Celery refresh task for ``parts_demand_estimate`` (T08, REQ-5).

Single task ``girena.parts.refresh_demand`` that idempotently
materializes ``parts_demand_estimate`` for the given ``snapshot_date``
by calling :func:`app.modules.parts.services.compute_parts_demand_estimate`.

The task is JSON-serializable: ``snapshot_date`` is passed as an ISO
string and parsed on entry (Celery is configured with
``task_serializer='json'``).

Idempotency: the underlying compute function DELETEs all
``parts_demand_estimate`` rows for the target ``snapshot_date`` BEFORE
INSERTing — re-running the task for the same date converges on the
same row set (REQ-5 acceptance).

Observability: the task body is wrapped in a Logfire span recording
``parts.refresh.row_count`` + ``parts.refresh.duration_ms`` per
ADR-0011. ``logfire`` is imported lazily inside the task body so
unit tests that monkey-patch the broker don't pull the SDK in unless
the task actually executes.
"""

from __future__ import annotations

import asyncio
import time
from datetime import date

from app.core.celery import celery_app
from app.core.db import async_session
from app.modules.parts.services import compute_parts_demand_estimate


@celery_app.task(name="girena.parts.refresh_demand")
def refresh_parts_demand_estimate(snapshot_date: str) -> int:
    """Refresh ``parts_demand_estimate`` for ``snapshot_date`` (ISO string).

    Returns the number of rows materialized. The task is sync-shaped
    (Celery's worker model is sync) — internally it opens an async
    session via :data:`app.core.db.async_session` and runs the
    compute helper inside a fresh event loop.

    The function is idempotent (REQ-5): re-running for the same
    ``snapshot_date`` produces the same row count + values because
    the underlying compute helper DELETEs existing rows before INSERT.

    Logfire span: records ``parts.refresh.row_count`` +
    ``parts.refresh.duration_ms`` so production runs surface in the
    observability backend per ADR-0011. ``logfire`` is optional —
    when the SDK isn't configured (local dev), the span is a no-op.
    """
    parsed_date = date.fromisoformat(snapshot_date)
    started_at = time.monotonic()

    async def _run() -> int:
        async with async_session() as session:
            inserted = await compute_parts_demand_estimate(session, parsed_date)
            await session.commit()
            return inserted

    # Optional Logfire span — best-effort; never fail the task on instrumentation.
    # When LOGFIRE_TOKEN is unset (local dev / tests) the SDK is in
    # "not configured" mode and emitting a span just produces a warning,
    # so we skip the span entirely in that case.
    import os

    logfire_active = bool(os.environ.get("LOGFIRE_TOKEN"))
    if logfire_active:
        try:
            import logfire  # type: ignore[import-not-found]

            with logfire.span(
                "parts.refresh",
                snapshot_date=snapshot_date,
            ) as span:
                row_count = asyncio.run(_run())
                span.set_attribute("parts.refresh.row_count", row_count)
                span.set_attribute(
                    "parts.refresh.duration_ms",
                    int((time.monotonic() - started_at) * 1000),
                )
                return row_count
        except ImportError:
            pass
    return asyncio.run(_run())

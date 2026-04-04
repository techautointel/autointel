"""Celery tasks for the analytics module.

Stub module — intentionally empty. Present so ``celery_app.autodiscover_tasks``
(wired in T05) finds an importable ``app.modules.analytics.tasks`` path. Real
background jobs (e.g. aggregation refreshes, materialized-view rebuilds)
land here when the analytics feature backlog calls for them.
"""

from app.core.celery import celery_app  # noqa: F401

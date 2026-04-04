"""Celery tasks for the recommendations module.

Stub module — intentionally empty. Present so ``celery_app.autodiscover_tasks``
(wired in T05) finds an importable ``app.modules.recommendations.tasks`` path.
Real background jobs (e.g. AI-1 parts-demand calculations, periodic
recommendation scoring) land here when the recommendations feature
backlog calls for them.
"""

from app.core.celery import celery_app  # noqa: F401

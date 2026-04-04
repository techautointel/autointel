"""Celery tasks for the auth module.

Stub module — intentionally empty. Present so ``celery_app.autodiscover_tasks``
(wired in T05) finds an importable ``app.modules.auth.tasks`` path. Real
background jobs (e.g. session sweeper, password-reset email sender) land
here when the auth feature backlog calls for them; until then, no tasks
are registered from this module.
"""

from app.core.celery import celery_app  # noqa: F401

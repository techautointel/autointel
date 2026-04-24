"""Celery application factory (celery-setup REQ-1 / REQ-3 / REQ-4 / REQ-5 / REQ-11).

Exposes a single, process-wide ``celery_app`` constructed against the Redis
broker (DB index ``settings.REDIS_DB_CELERY_BROKER`` — 2) and Redis result
backend (DB index ``settings.REDIS_DB_CELERY_RESULT`` — 3), both derived via
the shared ``build_redis_url`` helper from ``redis-setup``. Configuration is
locked to JSON-only serialization (REQ-3), a 5-minute soft / 10-minute hard
task time limit (REQ-4), a 1-day (86 400 s) result retention window
(REQ-11), and an explicit empty Beat schedule (REQ-5) so Beat boots cleanly
with zero periodic tasks until DL-2 lands.

Observability hook (per the handoff contract frozen in
``docs/specs/observability-wiring/notes.md`` "Celery worker hook" section):
``init_observability()`` is called at module import time, *before* the
``Celery(...)`` constructor, so Sentry / Logfire instrumentation is active
for both task registration and task execution when the worker / beat
processes boot via ``celery -A app.core.celery worker|beat``. The call is
idempotent and env-gated — local-dev imports (including the test suite)
hit the no-op branch.

Autodiscovery (REQ-2) is wired at module bottom via
``celery_app.autodiscover_tasks([...])`` against the four backend module
paths (``auth``, ``ingestion``, ``analytics``, ``recommendations``);
Celery appends the ``.tasks`` submodule automatically. The throwaway
``girena.ingestion.add`` smoke task (registered in
``app.modules.ingestion.tasks``) proves the chain end-to-end during
offline tests; it is slated for deletion when the first real DL-2
task lands.
"""

from __future__ import annotations

from app.core.observability import init_observability

# Fire observability bootstrap at import time so Sentry / Logfire wrap
# task registration — not just execution. Idempotent and a no-op in local
# dev (SENTRY_DSN / LOGFIRE_TOKEN unset), so tests stay silent.
init_observability()

from celery import Celery  # noqa: E402 - observability must init first

from app.core.config import settings  # noqa: E402
from app.core.redis import build_redis_url  # noqa: E402

celery_app = Celery(
    "girena",
    broker=build_redis_url(settings.REDIS_DB_CELERY_BROKER),
    backend=build_redis_url(settings.REDIS_DB_CELERY_RESULT),
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_soft_time_limit=300,
    task_time_limit=600,
    result_expires=86400,
    beat_schedule={},
)

# REQ-2: register the four module task namespaces. Celery appends
# ``.tasks`` to each entry and imports lazily at worker boot (tests
# force materialization via ``loader.import_default_modules()``).
celery_app.autodiscover_tasks(
    [
        "app.modules.auth",
        "app.modules.ingestion",
        "app.modules.analytics",
        "app.modules.recommendations",
        "app.modules.parts",
    ]
)

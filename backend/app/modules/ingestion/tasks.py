"""Celery tasks for the ingestion module.

Hosts the throwaway ``girena.ingestion.add`` smoke task wired in T05 to
prove Celery's autodiscovery chain end-to-end. That smoke task is
explicitly scaffold and is to be **replaced with real DL-2 tasks when
that spec ships** (monthly CSV re-imports, incremental upserts,
etc.). Do not build features on top of the smoke task — it is slated
for deletion the moment the first real ingestion task lands here.
"""

from app.core.celery import celery_app


@celery_app.task(name="girena.ingestion.add")
def add(x: int, y: int) -> int:
    """Throwaway smoke-test task — returns ``x + y``.

    REQ-8: registered under the stable name ``girena.ingestion.add`` so
    autodiscovery can prove the end-to-end chain during offline tests.
    This function is **scaffold only** and will be deleted when the
    first real DL-2 ingestion task lands in this module.
    """

    return x + y

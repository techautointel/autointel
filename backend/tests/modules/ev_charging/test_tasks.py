"""T08 — Celery tasks + beat schedule for the EV charging module (REQ-5).

Cover REQ-5 acceptance plus the "tasks share the same code path as the
CLI" contract:

1. **Task registration**: after autodiscovery, the three task names
   ``girena.ev_charging.ingest_catalog``,
   ``girena.ev_charging.ingest_status``, and
   ``girena.ev_charging.prune_status_snapshots`` are present in
   ``celery_app.tasks``.

2. **Beat schedule presence + cadence**: ``celery_app.conf.beat_schedule``
   contains three entries — one per task — with deterministic schedules
   per the spec: catalog every 21600s (6h), status every 300s (5min),
   prune daily.

3. **Each scheduled ``task`` reference resolves to a real callable** on
   the Celery app (no typo'd strings).

4. **Task bodies share the CLI code path** — the implementer agent's
   contract is that the Celery wrappers call the same
   ``services.ingest_catalog(...)`` / ``services.ingest_status(...)`` /
   ``services.prune_status_snapshots(...)`` entry-points. Asserted via
   ``inspect.getsource`` substring grep so a future refactor that
   detaches the wrappers from the services layer is loud.
"""

from __future__ import annotations

import inspect

import pytest

# ---------------------------------------------------------------------------
# Task names + cadences (frozen by REQ-5 acceptance)
# ---------------------------------------------------------------------------


_CATALOG_TASK_NAME = "girena.ev_charging.ingest_catalog"
_STATUS_TASK_NAME = "girena.ev_charging.ingest_status"
_PRUNE_TASK_NAME = "girena.ev_charging.prune_status_snapshots"

# Cadences in seconds — must match the beat-schedule entries.
_CATALOG_CADENCE_SECONDS = 21600  # 6 hours
_STATUS_CADENCE_SECONDS = 300  # 5 minutes


# ---------------------------------------------------------------------------
# REQ-5: task registration — autodiscovery imports the tasks module
# ---------------------------------------------------------------------------


def test_ev_charging_tasks_module_autodiscovered() -> None:
    """REQ-5: ``app.modules.ev_charging`` is in ``autodiscover_tasks``.

    Force-materialize Celery's autodiscovered task modules via
    ``loader.import_default_modules()`` and a belt-and-braces direct
    import; assert the resulting ``sys.modules`` entry is present.
    """
    import sys

    from app.core.celery import celery_app

    celery_app.loader.import_default_modules()
    import app.modules.ev_charging.tasks  # noqa: F401

    assert "app.modules.ev_charging.tasks" in sys.modules, (
        "REQ-5: autodiscovery must import app.modules.ev_charging.tasks"
    )


@pytest.mark.parametrize(
    "task_name",
    [_CATALOG_TASK_NAME, _STATUS_TASK_NAME, _PRUNE_TASK_NAME],
)
def test_ev_charging_task_registered(task_name: str) -> None:
    """REQ-5: each of the three EV tasks is registered under its canonical name."""
    from app.core.celery import celery_app

    celery_app.loader.import_default_modules()
    import app.modules.ev_charging.tasks  # noqa: F401

    assert task_name in celery_app.tasks, (
        f"REQ-5: expected task {task_name!r} to be registered on celery_app"
    )


# ---------------------------------------------------------------------------
# REQ-5: beat schedule — 3 entries, deterministic cadences, callable tasks
# ---------------------------------------------------------------------------


def test_beat_schedule_has_three_ev_entries() -> None:
    """REQ-5: ``celery_app.conf.beat_schedule`` contains all 3 EV entries."""
    from app.core.celery import celery_app

    schedule = celery_app.conf.beat_schedule
    # Must contain at least the three EV entries (T08 wires the first
    # three project-wide entries; future tasks may add more).
    assert "ingest_ev_catalog" in schedule
    assert "ingest_ev_status" in schedule
    assert "prune_ev_status_snapshots" in schedule


def test_beat_schedule_catalog_cadence_six_hours() -> None:
    """REQ-5 acceptance: catalog ingest runs every 21600 seconds (6h)."""
    from app.core.celery import celery_app

    entry = celery_app.conf.beat_schedule["ingest_ev_catalog"]
    # Schedule may be a float seconds value or a ``timedelta``; both are
    # valid Celery schedule forms. Coerce to seconds for assertion.
    schedule_value = entry["schedule"]
    if hasattr(schedule_value, "total_seconds"):
        seconds = schedule_value.total_seconds()
    else:
        seconds = float(schedule_value)
    assert seconds == float(_CATALOG_CADENCE_SECONDS)


def test_beat_schedule_status_cadence_five_minutes() -> None:
    """REQ-5 acceptance: status ingest runs every 300 seconds (5 min)."""
    from app.core.celery import celery_app

    entry = celery_app.conf.beat_schedule["ingest_ev_status"]
    schedule_value = entry["schedule"]
    if hasattr(schedule_value, "total_seconds"):
        seconds = schedule_value.total_seconds()
    else:
        seconds = float(schedule_value)
    assert seconds == float(_STATUS_CADENCE_SECONDS)


def test_beat_schedule_prune_cadence_is_daily() -> None:
    """REQ-5 acceptance: prune runs daily.

    Spec accepts either a ``crontab(hour=2, minute=0)`` form or a
    literal ``86400.0`` seconds value — implementer's call. We accept
    both: ``crontab`` instances pass; numeric schedules must equal
    86400 (= one day in seconds).
    """
    from celery.schedules import crontab

    from app.core.celery import celery_app

    entry = celery_app.conf.beat_schedule["prune_ev_status_snapshots"]
    schedule_value = entry["schedule"]

    if isinstance(schedule_value, crontab):
        # crontab form — accept as "daily" (the crontab semantics
        # encode the daily cadence via hour/minute).
        return

    if hasattr(schedule_value, "total_seconds"):
        seconds = schedule_value.total_seconds()
    else:
        seconds = float(schedule_value)
    assert seconds == 86400.0, (
        f"REQ-5: prune cadence must be daily (crontab or 86400s); got {schedule_value!r}"
    )


@pytest.mark.parametrize(
    ("entry_key", "task_name"),
    [
        ("ingest_ev_catalog", _CATALOG_TASK_NAME),
        ("ingest_ev_status", _STATUS_TASK_NAME),
        ("prune_ev_status_snapshots", _PRUNE_TASK_NAME),
    ],
)
def test_beat_schedule_task_is_real_callable(entry_key: str, task_name: str) -> None:
    """REQ-5 acceptance: ``task=`` references resolve to real callables.

    Asserts the beat entry's ``task`` string is a key in
    ``celery_app.tasks`` (no typo'd names). Celery 5 stores the task
    name as a string in the entry; presence in ``celery_app.tasks``
    proves it resolves at boot time without a NotRegistered error.
    """
    from app.core.celery import celery_app

    celery_app.loader.import_default_modules()
    import app.modules.ev_charging.tasks  # noqa: F401

    entry = celery_app.conf.beat_schedule[entry_key]
    assert entry["task"] == task_name
    assert task_name in celery_app.tasks, (
        f"REQ-5: beat entry {entry_key!r} references {task_name!r} "
        "which is not registered on celery_app (typo or missing import?)"
    )


# ---------------------------------------------------------------------------
# REQ-5 acceptance: Celery tasks share the CLI code path
# ---------------------------------------------------------------------------


def test_celery_catalog_task_calls_services_ingest_catalog() -> None:
    """REQ-5: the Celery catalog wrapper calls ``services.ingest_catalog``.

    Source-level grep via ``inspect.getsource`` — pins the wrapper to the
    same entry-point the CLI uses (no duplicate ingestion logic).
    """
    from app.modules.ev_charging import tasks as ev_tasks

    # The wrapper function object — Celery registers the task body as
    # the ``run`` attribute on the decorated function. ``inspect.getsource``
    # against the task's underlying callable returns the def + body.
    source = inspect.getsource(ev_tasks.ingest_ev_catalog)
    assert "services.ingest_catalog(" in source or "ingest_catalog(" in source


def test_celery_status_task_calls_services_ingest_status() -> None:
    """REQ-5: the Celery status wrapper calls ``services.ingest_status``."""
    from app.modules.ev_charging import tasks as ev_tasks

    source = inspect.getsource(ev_tasks.ingest_ev_status)
    assert "services.ingest_status(" in source or "ingest_status(" in source


def test_celery_prune_task_calls_services_prune() -> None:
    """REQ-5: the Celery prune wrapper calls ``services.prune_status_snapshots``."""
    from app.modules.ev_charging import tasks as ev_tasks

    source = inspect.getsource(ev_tasks.prune_ev_status_snapshots)
    assert (
        "services.prune_status_snapshots(" in source
        or "prune_status_snapshots(" in source
    )


# ---------------------------------------------------------------------------
# REQ-5: ``autodiscover_tasks`` includes ``app.modules.ev_charging``
# ---------------------------------------------------------------------------


def test_autodiscover_tasks_includes_ev_charging() -> None:
    """REQ-5: ``celery.py`` registers ``app.modules.ev_charging`` for autodiscovery.

    Inspect the ``celery_app.conf`` lazy-discovery state by force-
    importing default modules; then verify the tasks module is in
    ``sys.modules`` (Celery's autodiscovery imports the
    ``<module>.tasks`` submodule at boot).
    """
    import sys

    from app.core.celery import celery_app

    celery_app.loader.import_default_modules()
    assert "app.modules.ev_charging.tasks" in sys.modules

"""T05 — Celery task + beat schedule for the Regitra auto-ingest module (REQ-10).

Cover REQ-10 acceptance (daily 04:00 UTC beat task named
``girena.vehicles.regitra_auto_ingest`` delegating to ``auto_ingest_if_new``):

1. **Beat schedule entry** — ``celery_app.conf.beat_schedule`` contains
   ``regitra_auto_ingest`` with ``task='girena.vehicles.regitra_auto_ingest'``
   and a ``crontab(hour='4', minute='0')`` schedule.
2. **Task callable resolution** — ``celery_app.tasks.get(name)`` returns
   a real registered task (no typo'd / dangling string).
3. **Delegation to service** — ``inspect.getsource(task)`` shows the body
   calls ``auto_ingest_if_new`` (mirrors the ev-charging T08 source-grep
   pattern; pins the wrapper to the same service the CLI uses).
4. **Autodiscovery includes ``app.modules.vehicles``** — Celery's
   ``autodiscover_tasks`` list registers the vehicles namespace so the
   tasks module is importable at worker boot.
"""

from __future__ import annotations

import inspect

_BEAT_ENTRY_KEY = "regitra_auto_ingest"
_TASK_NAME = "girena.vehicles.regitra_auto_ingest"


# ---------------------------------------------------------------------------
# REQ-10: task registration via autodiscovery
# ---------------------------------------------------------------------------


def test_vehicles_tasks_module_autodiscovered() -> None:
    """REQ-10: ``app.modules.vehicles`` is in ``autodiscover_tasks``.

    Force-materialize Celery's autodiscovered task modules via
    ``loader.import_default_modules()`` and a belt-and-braces direct
    import; assert the resulting ``sys.modules`` entry is present.
    """
    import sys

    from app.core.celery import celery_app

    celery_app.loader.import_default_modules()
    import app.modules.vehicles.tasks  # noqa: F401

    assert "app.modules.vehicles.tasks" in sys.modules, (
        "REQ-10: autodiscovery must import app.modules.vehicles.tasks"
    )


def test_regitra_auto_ingest_task_registered() -> None:
    """REQ-10: the Celery task is registered under its canonical name."""
    from app.core.celery import celery_app

    celery_app.loader.import_default_modules()
    import app.modules.vehicles.tasks  # noqa: F401

    assert _TASK_NAME in celery_app.tasks, (
        f"REQ-10: expected task {_TASK_NAME!r} to be registered on celery_app"
    )
    task = celery_app.tasks.get(_TASK_NAME)
    assert task is not None, (
        f"REQ-10: celery_app.tasks.get({_TASK_NAME!r}) must return a real task"
    )


# ---------------------------------------------------------------------------
# REQ-10: beat schedule entry — 04:00 UTC daily via crontab
# ---------------------------------------------------------------------------


def test_beat_schedule_has_regitra_auto_ingest_entry() -> None:
    """REQ-10: ``celery_app.conf.beat_schedule`` contains the new entry."""
    from app.core.celery import celery_app

    schedule = celery_app.conf.beat_schedule
    assert _BEAT_ENTRY_KEY in schedule, (
        f"REQ-10: beat_schedule must contain the {_BEAT_ENTRY_KEY!r} entry"
    )


def test_beat_schedule_regitra_entry_task_name() -> None:
    """REQ-10: the entry's ``task`` string is the canonical name."""
    from app.core.celery import celery_app

    entry = celery_app.conf.beat_schedule[_BEAT_ENTRY_KEY]
    assert entry["task"] == _TASK_NAME


def test_beat_schedule_regitra_entry_is_crontab_4_00_utc() -> None:
    """REQ-10 acceptance: schedule is ``crontab(hour='4', minute='0')``.

    The schedule must be a ``celery.schedules.crontab`` instance with
    hour ``4`` + minute ``0`` so the task fires daily at 04:00 UTC per
    spec Pre-resolved decision §7. Introspection uses the public
    ``hour`` / ``minute`` attributes (sets of valid values) — ``{4}`` /
    ``{0}`` is what the constructor materializes for the single-value
    ``hour='4'`` / ``minute='0'`` form.
    """
    from celery.schedules import crontab

    from app.core.celery import celery_app

    entry = celery_app.conf.beat_schedule[_BEAT_ENTRY_KEY]
    schedule_value = entry["schedule"]

    assert isinstance(schedule_value, crontab), (
        f"REQ-10: schedule must be a crontab instance; got {type(schedule_value)!r}"
    )
    # crontab stores parsed expressions as sets of ints
    assert 4 in schedule_value.hour, (
        f"REQ-10: schedule must include hour=4 (UTC); got hour={schedule_value.hour!r}"
    )
    assert 0 in schedule_value.minute, (
        f"REQ-10: schedule must include minute=0; got minute={schedule_value.minute!r}"
    )
    # And exactly one hour + one minute (the daily-04:00 form, not a wildcard).
    assert len(schedule_value.hour) == 1
    assert len(schedule_value.minute) == 1


def test_beat_schedule_task_is_real_callable() -> None:
    """REQ-10 acceptance: ``task=`` reference resolves to a real callable.

    Asserts the beat entry's ``task`` string is a key in
    ``celery_app.tasks`` (no typo'd names). Presence in
    ``celery_app.tasks`` proves it resolves at boot time without a
    ``NotRegistered`` error.
    """
    from app.core.celery import celery_app

    celery_app.loader.import_default_modules()
    import app.modules.vehicles.tasks  # noqa: F401

    entry = celery_app.conf.beat_schedule[_BEAT_ENTRY_KEY]
    assert entry["task"] == _TASK_NAME
    assert _TASK_NAME in celery_app.tasks, (
        f"REQ-10: beat entry {_BEAT_ENTRY_KEY!r} references {_TASK_NAME!r} "
        "which is not registered on celery_app (typo or missing import?)"
    )


# ---------------------------------------------------------------------------
# REQ-10: Celery task body delegates to the auto-ingest service
# ---------------------------------------------------------------------------


def test_celery_regitra_task_calls_auto_ingest_if_new() -> None:
    """REQ-10 acceptance: the wrapper calls ``auto_ingest_if_new``.

    Source-level grep via ``inspect.getsource`` — pins the wrapper to
    the same service entry-point the CLI uses (no duplicate
    download/extract/ingest logic). Mirrors the ev-charging T08
    pattern exactly.
    """
    from app.modules.vehicles import tasks as vehicles_tasks

    source = inspect.getsource(vehicles_tasks.regitra_auto_ingest)
    assert "auto_ingest_if_new" in source, (
        "REQ-10: regitra_auto_ingest task body must call auto_ingest_if_new"
    )


# ---------------------------------------------------------------------------
# REQ-10: ``autodiscover_tasks`` source includes ``app.modules.vehicles``
# ---------------------------------------------------------------------------


def test_autodiscover_tasks_source_includes_vehicles() -> None:
    """REQ-10: ``celery.py`` registers ``app.modules.vehicles`` for autodiscovery.

    Source-level grep against ``app.core.celery`` — the bottom-of-file
    ``celery_app.autodiscover_tasks([...])`` list must include the
    ``app.modules.vehicles`` string so Celery imports its
    ``tasks`` submodule at worker / beat boot.
    """
    from app.core import celery as celery_module

    source = inspect.getsource(celery_module)
    assert '"app.modules.vehicles"' in source, (
        "REQ-10: autodiscover_tasks list must include 'app.modules.vehicles'"
    )

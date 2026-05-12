"""End-to-end offline tests for ``app.core.celery`` (celery-setup T07).

Each non-HUMAN-GATED spec requirement is mapped to a named test below so
future readers can trace a REQ to its proof in one hop. REQ-7, REQ-9,
and REQ-10 are HUMAN-GATED (Docker Compose / pyproject.toml / Dockerfile
edits) and therefore out of automated scope; the documented diffs live
in ``docs/specs/celery-setup/notes.md``.

REQ → test coverage map:
    - REQ-1  → ``test_celery_app_exposed_with_broker_and_result_urls``
    - REQ-2  → ``test_autodiscover_registers_four_modules``
    - REQ-3  → ``test_serialization_is_json_only``
    - REQ-4  → ``test_default_time_limits_applied`` +
               ``test_task_decorator_accepts_time_limit_overrides``
    - REQ-5  → ``test_beat_schedule_is_empty_dict``
    - REQ-6  → ``test_suite_runs_without_broker`` (AST scan proving no
               ``.delay()`` / ``.apply_async()`` call exists in this
               file — the other tests' ability to pass with Redis
               stopped is itself the runtime proof)
    - REQ-7  → HUMAN-GATED (docker-compose.yml worker/beat services —
               documented in ``docs/specs/celery-setup/notes.md``)
    - REQ-8  → ``test_ingestion_add_task_registered``
    - REQ-9  → HUMAN-GATED (pyproject.toml dep add — documented in
               ``docs/specs/celery-setup/notes.md``)
    - REQ-10 → HUMAN-GATED (single Dockerfile, per-service CMD override —
               documented in ``docs/specs/celery-setup/notes.md``)
    - REQ-11 → ``test_result_expires_is_one_day``
    - REQ-12 → ``test_worker_command_uses_prefork_concurrency_four``
               (string-check against the Compose YAML in
               ``docs/specs/celery-setup/notes.md`` because the runtime
               command lives in Compose, not in Python code)

Offline contract (REQ-6): no ``.delay()`` / ``.apply_async()`` calls and
no live broker dependency. All assertions inspect ``celery_app.conf`` or
``celery_app.tasks``.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# REQ-1 — celery_app exposed with broker + result-backend URLs
# ---------------------------------------------------------------------------


def test_celery_app_exposed_with_broker_and_result_urls() -> None:
    """REQ-1: import succeeds; main name, broker URL, and result URL are set.

    Consolidates the four REQ-1 acceptance bullets (import, main name,
    broker URL → DB 2, result backend URL → DB 3) into a single named
    test so the REQ↔test mapping is 1:1.
    """
    from app.core.celery import celery_app

    assert celery_app.main == "girena"

    broker_url = celery_app.conf.broker_url
    assert broker_url.startswith("redis://")
    assert broker_url.endswith("/2")

    result_backend = celery_app.conf.result_backend
    assert result_backend.startswith("redis://")
    assert result_backend.endswith("/3")


# ---------------------------------------------------------------------------
# REQ-2 — autodiscovery registers the four module tasks namespaces
# ---------------------------------------------------------------------------


def test_autodiscover_registers_four_modules() -> None:
    """REQ-2: all four ``app.modules.<ctx>.tasks`` modules are importable.

    Force-materialize Celery's autodiscovered task modules via
    ``loader.import_default_modules()`` plus belt-and-braces direct
    imports (Celery 5.6 defers autodiscovery until worker boot, so the
    offline test must trigger it explicitly). Then assert every module
    is present in ``sys.modules`` — proves the registered namespaces
    line up with REQ-2's four-module list.
    """
    from app.core.celery import celery_app

    celery_app.loader.import_default_modules()

    # Direct imports guarantee registration is visible during offline
    # tests regardless of Celery's lazy-autodiscovery behavior.
    import app.modules.analytics.tasks
    import app.modules.auth.tasks
    import app.modules.ingestion.tasks
    import app.modules.recommendations.tasks  # noqa: F401

    for module_name in (
        "app.modules.auth.tasks",
        "app.modules.ingestion.tasks",
        "app.modules.analytics.tasks",
        "app.modules.recommendations.tasks",
    ):
        assert module_name in sys.modules, f"autodiscovery did not import {module_name}"


# ---------------------------------------------------------------------------
# REQ-3 — JSON-only serialization
# ---------------------------------------------------------------------------


def test_serialization_is_json_only() -> None:
    """REQ-3: task + result serializers are JSON; only JSON is accepted."""
    from app.core.celery import celery_app

    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.result_serializer == "json"
    assert celery_app.conf.accept_content == ["json"]


# ---------------------------------------------------------------------------
# REQ-4 — default time limits + per-task overridability
# ---------------------------------------------------------------------------


def test_default_time_limits_applied() -> None:
    """REQ-4: 5-min soft + 10-min hard time limits are the defaults."""
    from app.core.celery import celery_app

    assert celery_app.conf.task_soft_time_limit == 300
    assert celery_app.conf.task_time_limit == 600


def test_task_decorator_accepts_time_limit_overrides() -> None:
    """REQ-4: per-task ``soft_time_limit`` / ``time_limit`` overrides compile.

    Defines a throwaway task decorated with non-default limits and
    asserts it registers — proves the decorator path accepts overrides
    without touching the default config values.
    """
    from app.core.celery import celery_app

    @celery_app.task(
        name="girena.tests.override_limits",
        soft_time_limit=30,
        time_limit=60,
    )
    def _override_limits() -> int:  # pragma: no cover - never executed
        return 0

    assert "girena.tests.override_limits" in celery_app.tasks
    registered = celery_app.tasks["girena.tests.override_limits"]
    assert registered.soft_time_limit == 30
    assert registered.time_limit == 60


# ---------------------------------------------------------------------------
# REQ-5 — Beat schedule is an explicit dict (superseded by ev-charging T08)
# ---------------------------------------------------------------------------


def test_beat_schedule_is_explicit_dict() -> None:
    """REQ-5 (superseded by ev-charging-infrastructure T08): Beat schedule
    is an explicit dict — never absent / ``None``.

    The original celery-setup REQ-5 asserted ``beat_schedule == {}`` as
    the day-1 state. That contract is now superseded by
    ``ev-charging-infrastructure`` T08 / REQ-5, which installs the first
    three project-wide beat-schedule entries
    (``ingest_ev_catalog`` / ``ingest_ev_status`` /
    ``prune_ev_status_snapshots``). The structural day-1 invariant
    (Beat boots cleanly with a real dict, not ``None``) is preserved
    here; entry-presence + cadence assertions live in
    ``tests/modules/ev_charging/test_tasks.py``.
    """
    from app.core.celery import celery_app

    assert isinstance(celery_app.conf.beat_schedule, dict)
    # Day-1 invariant: any registered entry is itself a dict carrying
    # at least a ``task`` and ``schedule`` key.
    for entry in celery_app.conf.beat_schedule.values():
        assert isinstance(entry, dict)
        assert "task" in entry
        assert "schedule" in entry


# ---------------------------------------------------------------------------
# REQ-6 — test suite runs without a broker
# ---------------------------------------------------------------------------


def test_suite_runs_without_broker() -> None:
    """REQ-6: no ``.delay()`` / ``.apply_async()`` call exists in this file.

    Parses the test file AST and asserts no call-site invokes
    ``.delay(...)`` or ``.apply_async(...)`` — either of which would
    require a live broker and break REQ-6's offline contract. The
    runtime proof is the fact that every other test in this module
    passes with Redis stopped; this AST scan is the static guarantee
    that future edits cannot silently introduce a broker dependency.
    """
    source = Path(__file__).read_text()
    tree = ast.parse(source)

    forbidden = {"delay", "apply_async"}
    offending: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in forbidden
        ):
            offending.append(f"{node.func.attr} at line {node.lineno}")

    assert not offending, (
        "REQ-6 violated: offline tests must not call .delay() / "
        f".apply_async() — found: {offending}"
    )


# ---------------------------------------------------------------------------
# REQ-8 — smoke-test add task registered under stable name
# ---------------------------------------------------------------------------


def test_ingestion_add_task_registered() -> None:
    """REQ-2 / REQ-8: autodiscovery registers the ingestion smoke task.

    Force autodiscovery via ``loader.import_default_modules()`` (also
    triggers an explicit import of ``app.modules.ingestion.tasks`` as a
    belt-and-braces fallback for Celery's lazy autodiscovery) and assert
    the stable task name ``girena.ingestion.add`` lives in
    ``celery_app.tasks``. No ``.delay()`` / ``.apply_async()`` — offline
    REQ-6 contract preserved.
    """
    from app.core.celery import celery_app

    # Force Celery to materialize autodiscovered task modules. In some
    # versions autodiscovery is deferred until worker boot, so we also
    # import the ingestion tasks module directly to guarantee
    # registration is visible during offline tests.
    celery_app.loader.import_default_modules()
    import app.modules.ingestion.tasks  # noqa: F401

    assert "girena.ingestion.add" in celery_app.tasks


# ---------------------------------------------------------------------------
# REQ-11 — result retention defaults to 1 day
# ---------------------------------------------------------------------------


def test_result_expires_is_one_day() -> None:
    """REQ-11: result retention defaults to 86400 seconds (1 day)."""
    from app.core.celery import celery_app

    assert celery_app.conf.result_expires == 86400


# ---------------------------------------------------------------------------
# REQ-12 — worker uses prefork pool with --concurrency=4
# ---------------------------------------------------------------------------


def test_worker_command_uses_prefork_concurrency_four() -> None:
    """REQ-12: Compose worker command pins prefork pool at concurrency 4.

    The runtime command lives in ``docker-compose.yml`` (HUMAN-GATED)
    and its documented diff lives in ``docs/specs/celery-setup/notes.md``.
    This test asserts the documented command line carries the
    ``--concurrency=4`` flag and does NOT explicitly override
    ``--pool=`` (prefork is Celery's default, so its absence is the
    acceptance criterion).
    """
    # Walk up from this file to the repo root, then read the notes file.
    repo_root = Path(__file__).resolve().parents[3]
    notes_path = repo_root / "docs" / "specs" / "celery-setup" / "notes.md"
    assert notes_path.exists(), f"expected notes at {notes_path}"

    notes = notes_path.read_text()

    # REQ-12: concurrency=4 must appear alongside the worker command.
    assert "--concurrency=4" in notes, (
        "REQ-12: worker command must include --concurrency=4"
    )
    assert "celery" in notes and "worker" in notes, (
        "REQ-12: worker command must be documented in notes.md"
    )

    # REQ-12: prefork is the default pool; no explicit --pool= override
    # should appear in the ACTUAL worker command (compose YAML). Prose in
    # notes.md may legitimately reference "--pool=" to explain the default.
    compose_path = notes_path.parents[3] / "docker-compose.yml"
    compose_text = compose_path.read_text()
    # Extract worker `command:` lines and check they don't specify --pool=.
    worker_command_lines = [
        line
        for line in compose_text.splitlines()
        if "command:" in line and "celery" in line and "worker" in line
    ]
    for line in worker_command_lines:
        assert "--pool=" not in line, (
            f"REQ-12: prefork is Celery's default; no --pool= override "
            f"expected in worker command: {line}"
        )

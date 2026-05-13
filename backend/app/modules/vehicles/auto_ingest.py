"""Regitra auto-ingest orchestrator + filesystem helpers.

This module backs the daily Celery beat task + the ``regitra-pull`` CLI
subcommand. It owns the HEAD-compare / stream-download / safe-extract /
post-ingest-update / 7-day-retention flow that automates the upstream
TP CSV pull on top of the existing manual ``vehicles ingest`` service.

T02 scope: only the two filesystem helpers (``resolved_cache_dir`` +
``make_run_dir``). The orchestrator (``auto_ingest_if_new``) lands in
T03.

Per the spec Pre-resolved decisions:

- §4 Storage policy: ``REGITRA_AUTO_INGEST_CACHE_DIR`` controls the
  on-disk cache root. Defaults are environment-keyed (see
  ``app.core.config.Settings._apply_regitra_cache_dir_default``).
- §10 Constraints: each run creates an ISO-8601-named subdir
  (``YYYY-MM-DDTHH-MM-SSZ``); the timestamp is filesystem-safe (colons
  replaced with hyphens) and UTC-anchored.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.core.config import Settings


_RUN_DIR_TIMESTAMP_FMT = "%Y-%m-%dT%H-%M-%SZ"


def resolved_cache_dir(settings: Settings) -> Path:
    """Return the cache root, creating it on first access (REQ-11).

    Reads ``settings.REGITRA_AUTO_INGEST_CACHE_DIR`` (an env-keyed
    ``Path``) and calls ``mkdir(parents=True, exist_ok=True)`` so that
    callers do not need to special-case the first-run state. The call
    is idempotent — invoking it again is a no-op.

    The field is typed as ``Path | None`` so the
    ``model_validator(mode="after")`` can detect "no override" via the
    ``None`` sentinel; the validator guarantees a concrete ``Path``
    value on every constructed ``Settings`` instance, so the
    ``assert`` here is a type-narrowing helper, not a runtime guard.
    """
    raw = settings.REGITRA_AUTO_INGEST_CACHE_DIR
    assert raw is not None, (  # noqa: S101 — guaranteed by Settings._apply_regitra_cache_dir_default
        "Settings._apply_regitra_cache_dir_default must have populated"
        " REGITRA_AUTO_INGEST_CACHE_DIR before any caller reaches this helper."
    )
    cache_dir = Path(raw)
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def make_run_dir(settings: Settings) -> Path:
    """Create + return a fresh timestamped subdirectory under the cache root
    (REQ-4).

    The subdir name is a filesystem-safe ISO-8601 UTC timestamp matching
    the pattern ``^\\d{4}-\\d{2}-\\d{2}T\\d{2}-\\d{2}-\\d{2}Z$`` (colons
    replaced with hyphens so the path round-trips through every common
    filesystem). The directory exists after this call returns.
    """
    timestamp = datetime.now(tz=UTC).strftime(_RUN_DIR_TIMESTAMP_FMT)
    run_dir = resolved_cache_dir(settings) / timestamp
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir

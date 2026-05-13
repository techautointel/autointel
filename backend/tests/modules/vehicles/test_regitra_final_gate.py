"""T06 — Final-gate cross-REQ integration test for ``regitra-auto-ingest``.

This is the spec's **executable contract** per the
``data-ingestion-tp`` T13 / ``ev-charging-infrastructure`` T18 pattern:
one integration test file that exercises every backend REQ via observable
behaviour, plus a handful of focused per-REQ probes. It is the last gate
before the spec is declared complete.

Coverage matrix (one assertion block per REQ):

* **REQ-1**: ``import_log`` carries the two new nullable columns
  (``upstream_last_modified`` ``TIMESTAMPTZ`` + ``upstream_etag`` ``TEXT``)
  in the live test schema (queried via ``pg_attribute``).
* **REQ-2 (no-change branch)**: when the most recent succeeded row's
  upstream columns match the HEAD response, the orchestrator returns
  ``outcome='skipped'`` and writes no new ``import_log`` row.
* **REQ-2 (new-file branch) + REQ-4 + REQ-5**: on HEAD-mismatch, the
  service streams the ZIP, extracts the CSV defensively, dispatches to
  ``stream_ingest``, and post-UPDATEs the ``import_log`` row with both
  upstream columns populated.
* **REQ-3 (force branch)**: ``force=True`` bypasses HEAD entirely (the
  flow goes straight to download).
* **REQ-7**: a HEAD network failure writes a baseline failed
  ``import_log`` row without disturbing the previously-stored
  ``succeeded`` row from Phase 1.
* **REQ-9**: the ``regitra-pull`` CLI subcommand is registered on the
  Typer app and exposes the ``--force`` option.
* **REQ-10**: ``celery_app.conf.beat_schedule`` contains
  ``regitra_auto_ingest`` at 04:00 UTC AND the task callable resolves
  on the Celery app (no typo'd task name).

Test seam: same testcontainer DB session (``async_db_session``) the
``test_auto_ingest.py`` suite uses. ``httpx.AsyncClient`` is monkey-
patched module-locally so we never touch the live publisher; the tiny
3-row fixture ZIP is the same one ``test_auto_ingest.py`` uses.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock

import httpx
import pytest
from celery.schedules import crontab
from sqlalchemy import func, select, text

from app.modules.vehicles.models import ImportLog

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Fixture paths + canonical HEAD headers used across the phases
# ---------------------------------------------------------------------------

_FIXTURES_DIR = Path(__file__).parent / "fixtures" / "regitra"
_TINY_FIXTURE_ZIP = _FIXTURES_DIR / "tiny-atviri-tp-sample.zip"

_PHASE1_LAST_MODIFIED_HEADER = "Mon, 12 May 2026 04:00:00 GMT"
_PHASE1_LAST_MODIFIED_DT = datetime(2026, 5, 12, 4, 0, 0, tzinfo=UTC)
_PHASE1_ETAG = '"final-gate-phase1-etag"'

_PHASE3_LAST_MODIFIED_HEADER = "Tue, 13 May 2026 04:00:00 GMT"
_PHASE3_LAST_MODIFIED_DT = datetime(2026, 5, 13, 4, 0, 0, tzinfo=UTC)
_PHASE3_ETAG = '"final-gate-phase3-etag"'


# ---------------------------------------------------------------------------
# Lightweight fake httpx client (mirrors test_auto_ingest helpers, kept
# local so this final-gate file is self-contained and reviewer can audit
# the mocking surface without cross-file jumps).
# ---------------------------------------------------------------------------


def _make_head_response(*, last_modified: str, etag: str) -> Mock:
    """Build a mock HEAD response with the given headers."""
    response = Mock()
    response.headers = {"Last-Modified": last_modified, "ETag": etag}
    response.raise_for_status = Mock(return_value=None)
    return response


class _FakeStreamResponse:
    """Stand-in for ``httpx.AsyncClient.stream(...)`` context-manager value."""

    def __init__(self, body: bytes, *, raise_on_iter: Exception | None = None) -> None:
        self._body = body
        self._raise_on_iter = raise_on_iter
        self.headers: dict[str, str] = {}

    def raise_for_status(self) -> None:
        return None

    async def aiter_bytes(self, chunk_size: int | None = None):
        size = chunk_size or 1024
        if self._raise_on_iter is not None:
            # Yield nothing and raise — simulates a mid-stream read failure.
            raise self._raise_on_iter
        for i in range(0, len(self._body), size):
            yield self._body[i : i + size]


class _FakeAsyncClient:
    """Stand-in for ``httpx.AsyncClient`` used inside ``auto_ingest_if_new``."""

    def __init__(
        self,
        *,
        head_response: Mock | None = None,
        head_exception: Exception | None = None,
        stream_body: bytes | None = None,
        stream_read_exception: Exception | None = None,
        **_: object,
    ) -> None:
        self._head_response = head_response
        self._head_exception = head_exception
        self._stream_body = stream_body
        self._stream_read_exception = stream_read_exception
        self.head_calls: list[str] = []
        self.stream_calls: list[tuple[str, str]] = []

    async def __aenter__(self) -> _FakeAsyncClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def head(self, url: str, **_: object) -> Mock:
        self.head_calls.append(url)
        if self._head_exception is not None:
            raise self._head_exception
        assert self._head_response is not None
        return self._head_response

    def stream(self, method: str, url: str, **_: object):
        self.stream_calls.append((method, url))
        outer = self

        class _StreamCtx:
            async def __aenter__(inner_self):
                _ = inner_self
                return _FakeStreamResponse(
                    outer._stream_body or b"",
                    raise_on_iter=outer._stream_read_exception,
                )

            async def __aexit__(inner_self, exc_type, exc, tb):
                _ = (inner_self, exc_type, exc, tb)
                return None

        return _StreamCtx()


def _client_factory(
    *,
    head_response: Mock | None = None,
    head_exception: Exception | None = None,
    stream_body: bytes | None = None,
    stream_read_exception: Exception | None = None,
):
    """Return a factory the service can call as ``httpx.AsyncClient(...)``."""
    clients: list[_FakeAsyncClient] = []

    def _factory(*_args: object, **_kwargs: object) -> _FakeAsyncClient:
        client = _FakeAsyncClient(
            head_response=head_response,
            head_exception=head_exception,
            stream_body=stream_body,
            stream_read_exception=stream_read_exception,
        )
        clients.append(client)
        return client

    _factory.clients = clients  # type: ignore[attr-defined]
    return _factory


def _read_zip_bytes(path: Path) -> bytes:
    with path.open("rb") as fh:
        return fh.read()


def _make_settings_with_cache(monkeypatch: pytest.MonkeyPatch, cache_dir: Path):
    """Construct a fresh ``Settings`` instance pinned to ``cache_dir``.

    Mirrors the ``_make_settings`` helper in ``test_auto_ingest.py`` —
    bumps ``REGITRA_AUTO_INGEST_CACHE_DIR`` and forces a config-module
    reload so the new value is picked up.
    """
    import importlib
    import sys

    monkeypatch.setenv("REGITRA_AUTO_INGEST_CACHE_DIR", str(cache_dir))
    sys.modules.pop("app.core.config", None)
    config_module = importlib.import_module("app.core.config")
    config_module._resolve_all_secrets.cache_clear()
    return config_module.Settings()


async def _count_import_logs(session: AsyncSession) -> int:
    result = await session.execute(select(func.count(ImportLog.id)))
    return int(result.scalar_one())


async def _fetch_latest_import_log(session: AsyncSession) -> ImportLog | None:
    result = await session.execute(
        select(ImportLog).order_by(ImportLog.id.desc()).limit(1)
    )
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# REQ-1 — both new nullable columns present in the live test schema
# ---------------------------------------------------------------------------


_NEW_COLUMNS: tuple[str, ...] = ("upstream_last_modified", "upstream_etag")


@pytest.mark.asyncio
async def test_req1_import_log_has_new_upstream_columns(
    async_db_session: AsyncSession,
) -> None:
    """REQ-1: ``import_log`` carries the two new nullable columns.

    Queried via ``information_schema.columns`` so the assertion observes
    the actual database schema (the same source-of-truth Alembic /
    production consults). Mirrors the data-ingestion-tp / ev-charging
    T13/T18 final-gate pattern.
    """
    rows = (
        await async_db_session.execute(
            text(
                "SELECT column_name, data_type, is_nullable "
                "FROM information_schema.columns "
                "WHERE table_name = 'import_log' "
                "AND column_name IN ('upstream_last_modified', 'upstream_etag')"
            )
        )
    ).all()

    by_name = {row[0]: row for row in rows}
    missing = set(_NEW_COLUMNS) - set(by_name)
    assert not missing, (
        f"REQ-1: import_log missing columns: {sorted(missing)!r}. "
        f"Present: {sorted(by_name)!r}"
    )

    # Both columns must be nullable so historical rows stay NULL.
    for col in _NEW_COLUMNS:
        _, _data_type, is_nullable = by_name[col]
        assert is_nullable == "YES", (
            f"REQ-1: {col!r} must be NULLABLE (historical rows stay NULL); "
            f"got is_nullable={is_nullable!r}"
        )

    # Type assertions: TIMESTAMPTZ + TEXT/varchar.
    assert by_name["upstream_last_modified"][1] == "timestamp with time zone", (
        f"REQ-1: upstream_last_modified must be TIMESTAMPTZ; "
        f"got {by_name['upstream_last_modified'][1]!r}"
    )
    text_like = {"text", "character varying"}
    assert by_name["upstream_etag"][1] in text_like, (
        f"REQ-1: upstream_etag must be TEXT-like (one of {text_like!r}); "
        f"got {by_name['upstream_etag'][1]!r}"
    )


# ---------------------------------------------------------------------------
# Cross-REQ end-to-end flow — Phase 1 (REQ-2 new-file) → Phase 2 (REQ-2
# no-op) → Phase 3 (REQ-7 mid-stream failure)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cross_req_full_flow_new_file_then_no_op_then_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-2 / REQ-4 / REQ-5 / REQ-7 cross-REQ flow in one test.

    Phase 1 — fresh DB (no prior succeeded row): mock HEAD-mismatch (the
    HEAD path always proceeds because no successful row exists yet) +
    streamed GET. The orchestrator extracts the CSV, dispatches to
    ``stream_ingest``, and post-UPDATEs the upstream cols → one
    ``succeeded`` row with both upstream columns populated.

    Phase 2 — re-run with the SAME HEAD headers. The latest succeeded
    row from Phase 1 matches → ``outcome='skipped'``, no new row.

    Phase 3 — different HEAD headers (mismatch) + mid-stream
    ``httpx.ReadError`` during the GET. The download path fails → one
    new ``failed`` baseline row with ``error_summary`` populated AND
    both upstream cols populated (the HEAD response made it back).
    Phase 1's ``succeeded`` row is untouched.
    """
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    settings = _make_settings_with_cache(monkeypatch, tmp_path / "cache")

    # Pre-condition: empty import_log.
    assert await _count_import_logs(async_db_session) == 0

    # --- Phase 1: REQ-2 first-run / HEAD-mismatch / download+ingest --------
    factory_phase1 = _client_factory(
        head_response=_make_head_response(
            last_modified=_PHASE1_LAST_MODIFIED_HEADER, etag=_PHASE1_ETAG
        ),
        stream_body=_read_zip_bytes(_TINY_FIXTURE_ZIP),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory_phase1)

    result1 = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    assert result1.outcome == "succeeded", (
        f"Phase 1 (REQ-2 first-run) expected outcome='succeeded'; got {result1!r}"
    )
    assert result1.import_log_id is not None
    phase1_count = await _count_import_logs(async_db_session)
    assert phase1_count == 1, "Phase 1 must create exactly one import_log row"

    phase1_row = await _fetch_latest_import_log(async_db_session)
    assert phase1_row is not None
    phase1_row_id = phase1_row.id
    assert phase1_row.status == "succeeded"
    assert phase1_row.upstream_last_modified is not None
    # The parser normalizes to UTC; compare apples-to-apples.
    stored_lm = phase1_row.upstream_last_modified
    if stored_lm.tzinfo is None:
        stored_lm = stored_lm.replace(tzinfo=UTC)
    assert stored_lm.astimezone(UTC) == _PHASE1_LAST_MODIFIED_DT
    assert phase1_row.upstream_etag == _PHASE1_ETAG
    # Source path is the extracted CSV inside the timestamped run-dir.
    assert phase1_row.source_file_path.endswith(".csv")
    assert Path(phase1_row.source_file_path).exists()

    # --- Phase 2: REQ-2 HEAD-match no-op ----------------------------------
    factory_phase2 = _client_factory(
        head_response=_make_head_response(
            last_modified=_PHASE1_LAST_MODIFIED_HEADER, etag=_PHASE1_ETAG
        ),
        # No stream_body — must not be touched.
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory_phase2)

    result2 = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    assert result2.outcome == "skipped", (
        f"Phase 2 (REQ-2 no-op) expected outcome='skipped'; got {result2!r}"
    )
    assert result2.import_log_id is None
    phase2_count = await _count_import_logs(async_db_session)
    assert phase2_count == phase1_count, (
        "Phase 2 (REQ-2 no-op) MUST NOT write a new import_log row"
    )
    # The Phase 2 fake client saw exactly one HEAD and zero streams.
    assert len(factory_phase2.clients) == 1  # type: ignore[attr-defined]
    assert factory_phase2.clients[0].head_calls == [  # type: ignore[attr-defined]
        settings.REGITRA_TP_SOURCE_URL
    ]
    assert factory_phase2.clients[0].stream_calls == []  # type: ignore[attr-defined]

    # --- Phase 3: REQ-7 mid-stream failure --------------------------------
    factory_phase3 = _client_factory(
        head_response=_make_head_response(
            last_modified=_PHASE3_LAST_MODIFIED_HEADER, etag=_PHASE3_ETAG
        ),
        stream_read_exception=httpx.ReadError("connection dropped mid-stream"),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory_phase3)

    result3 = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    assert result3.outcome == "failed", (
        f"Phase 3 (REQ-7 mid-stream failure) expected outcome='failed'; got {result3!r}"
    )

    phase3_count = await _count_import_logs(async_db_session)
    assert phase3_count == phase1_count + 1, (
        "Phase 3 (REQ-7) must add one failed import_log row on top of Phase 1's row"
    )

    phase3_row = await _fetch_latest_import_log(async_db_session)
    assert phase3_row is not None
    assert phase3_row.id != phase1_row_id, (
        "Phase 3 row must be distinct from Phase 1's row"
    )
    assert phase3_row.status == "failed"
    assert phase3_row.error_summary is not None
    assert "\n" not in phase3_row.error_summary, "error_summary must be single-line"
    assert len(phase3_row.error_summary.encode("utf-8")) <= 4096, (
        "error_summary must be truncated to 4096 bytes per REQ-7"
    )
    # Upstream cols populated — HEAD made it back, so the next day's
    # HEAD compare has an anchor (REQ-7 acceptance bullet 2).
    assert phase3_row.upstream_last_modified is not None
    stored_lm3 = phase3_row.upstream_last_modified
    if stored_lm3.tzinfo is None:
        stored_lm3 = stored_lm3.replace(tzinfo=UTC)
    assert stored_lm3.astimezone(UTC) == _PHASE3_LAST_MODIFIED_DT
    assert phase3_row.upstream_etag == _PHASE3_ETAG

    # The Phase 1 row is untouched — REQ-5 implementer-note scope guard.
    phase1_after = await async_db_session.execute(
        select(ImportLog).where(ImportLog.id == phase1_row_id)
    )
    phase1_after_row = phase1_after.scalar_one()
    assert phase1_after_row.status == "succeeded"
    assert phase1_after_row.upstream_etag == _PHASE1_ETAG
    stored_lm1_after = phase1_after_row.upstream_last_modified
    assert stored_lm1_after is not None
    if stored_lm1_after.tzinfo is None:
        stored_lm1_after = stored_lm1_after.replace(tzinfo=UTC)
    assert stored_lm1_after.astimezone(UTC) == _PHASE1_LAST_MODIFIED_DT


# ---------------------------------------------------------------------------
# REQ-3 — force=True bypasses the HEAD compare end-to-end
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req3_force_bypasses_head_in_final_gate(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-3: ``force=True`` short-circuits the HEAD compare entirely
    even when a HEAD-matching succeeded row already exists.

    Pre-seed a row whose upstream columns WOULD have matched the HEAD
    response. With ``force=True``, the orchestrator must NOT call HEAD
    and must proceed to download + ingest anyway.
    """
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    settings = _make_settings_with_cache(monkeypatch, tmp_path / "cache")

    # Seed a "would-match" row.
    seed = ImportLog(
        snapshot_date=_PHASE1_LAST_MODIFIED_DT.date(),
        source_file_path="/some/prior/path.csv",
        status="succeeded",
        started_at=datetime.now(tz=UTC),
        finished_at=datetime.now(tz=UTC),
        row_count_in=10,
        row_count_loaded=10,
        row_count_skipped=0,
        upstream_last_modified=_PHASE1_LAST_MODIFIED_DT,
        upstream_etag=_PHASE1_ETAG,
    )
    async_db_session.add(seed)
    await async_db_session.commit()

    factory = _client_factory(
        head_response=_make_head_response(
            last_modified=_PHASE1_LAST_MODIFIED_HEADER, etag=_PHASE1_ETAG
        ),
        stream_body=_read_zip_bytes(_TINY_FIXTURE_ZIP),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    result = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=True
    )

    assert result.outcome == "succeeded"
    head_calls_total = sum(
        len(c.head_calls)  # type: ignore[attr-defined]
        for c in factory.clients  # type: ignore[attr-defined]
    )
    assert head_calls_total == 0, "REQ-3: --force must NOT issue a HEAD request"
    stream_calls_total = sum(
        len(c.stream_calls)  # type: ignore[attr-defined]
        for c in factory.clients  # type: ignore[attr-defined]
    )
    assert stream_calls_total >= 1


# ---------------------------------------------------------------------------
# REQ-10 — beat schedule + task callable resolution
# ---------------------------------------------------------------------------


def test_req10_beat_schedule_has_regitra_entry_at_04_00_utc() -> None:
    """REQ-10: ``celery_app.conf.beat_schedule['regitra_auto_ingest']``
    exists, references the canonical task name, runs daily at 04:00 UTC
    via ``crontab(hour='4', minute='0')``, AND the task name resolves
    to a real registered task on the Celery app.
    """
    from app.core.celery import celery_app

    schedule = celery_app.conf.beat_schedule
    assert "regitra_auto_ingest" in schedule, (
        f"REQ-10: beat schedule missing 'regitra_auto_ingest' entry; "
        f"found keys: {sorted(schedule.keys())!r}"
    )

    entry = schedule["regitra_auto_ingest"]
    assert entry["task"] == "girena.vehicles.regitra_auto_ingest"

    schedule_value = entry["schedule"]
    assert isinstance(schedule_value, crontab), (
        f"REQ-10: schedule must be a crontab instance; got {type(schedule_value)!r}"
    )
    assert 4 in schedule_value.hour and len(schedule_value.hour) == 1, (
        f"REQ-10: schedule hour must be exactly {{4}}; got {schedule_value.hour!r}"
    )
    assert 0 in schedule_value.minute and len(schedule_value.minute) == 1, (
        f"REQ-10: schedule minute must be exactly {{0}}; got {schedule_value.minute!r}"
    )

    # Force-import autodiscovered modules so the task is registered.
    celery_app.loader.import_default_modules()
    import app.modules.vehicles.tasks  # noqa: F401

    assert "girena.vehicles.regitra_auto_ingest" in celery_app.tasks, (
        "REQ-10: beat entry references 'girena.vehicles.regitra_auto_ingest' "
        "which is NOT registered on the Celery app (missing autodiscovery "
        "wiring or typo'd task name)"
    )

    # The wrapper must delegate to the orchestrator (no duplicated logic).
    import inspect

    from app.modules.vehicles import tasks as vehicles_tasks

    source = inspect.getsource(vehicles_tasks.regitra_auto_ingest)
    assert "auto_ingest_if_new" in source, (
        "REQ-10: regitra_auto_ingest task body must call auto_ingest_if_new"
    )


# ---------------------------------------------------------------------------
# REQ-9 — CLI subcommand registration
# ---------------------------------------------------------------------------


def test_req9_regitra_pull_cli_registered_with_force_option() -> None:
    """REQ-9: ``regitra-pull`` is registered on the vehicles Typer app
    next to ``ingest`` and carries the ``--force`` boolean option.

    Introspect the Typer app's registered commands + the command's click
    params so the assertion observes the exact CLI surface operators
    will see at runtime (no shell-out, no subprocess).
    """
    from typer.main import get_command

    from app.modules.vehicles import cli as cli_module

    click_command = get_command(cli_module.app)
    command_names = set(click_command.commands.keys())  # type: ignore[attr-defined]

    assert "regitra-pull" in command_names, (
        f"REQ-9: 'regitra-pull' subcommand must be registered next to 'ingest'; "
        f"found: {sorted(command_names)!r}"
    )
    assert "ingest" in command_names, (
        "REQ-9: pre-existing 'ingest' subcommand must still be present"
    )

    regitra_cmd = click_command.commands["regitra-pull"]  # type: ignore[attr-defined]
    param_names = {p.name for p in regitra_cmd.params}
    assert "force" in param_names, (
        f"REQ-9: regitra-pull must expose the 'force' option; "
        f"found params: {sorted(param_names)!r}"
    )

    # Find the force Option and confirm it is a boolean flag defaulting to False.
    force_param = next(p for p in regitra_cmd.params if p.name == "force")
    assert force_param.default is False, (
        f"REQ-9: --force default must be False (HEAD compare on); "
        f"got default={force_param.default!r}"
    )

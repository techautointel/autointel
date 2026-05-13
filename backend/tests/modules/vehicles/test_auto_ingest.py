"""Tests for the regitra-auto-ingest helpers + config-default surface
(T02) PLUS the orchestrator (T03).

T02 scope: the two helpers (``resolved_cache_dir`` + ``make_run_dir``)
and the two new ``Settings`` fields (``REGITRA_TP_SOURCE_URL`` +
``REGITRA_AUTO_INGEST_CACHE_DIR``).

T03 scope: ``auto_ingest_if_new`` — HEAD-compare, stream download,
defensive 10x ZIP extract, ``stream_ingest`` invocation, post-update
of the upstream columns, failure-baseline insertion, and the
``finally``-block retention prune.

The ``Settings``-construction tests mirror the existing
``tests/core/test_settings_integration.py`` pattern: a fresh import of
``app.core.config`` plus ``monkeypatch.setenv`` on the env vars the
field defaults are keyed on (``ENVIRONMENT``).
"""

from __future__ import annotations

import importlib
import os
import re
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from unittest import mock
from unittest.mock import Mock

import httpx
import pytest

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def _fresh_config_module():
    """Drop+reload ``app.core.config`` so a new ``Settings()`` sees the
    current env state. Mirrors ``tests/core/test_settings_integration.py``.
    """
    sys.modules.pop("app.core.config", None)
    config_module = importlib.import_module("app.core.config")
    config_module._resolve_all_secrets.cache_clear()
    return config_module


_SPEC_URL = (
    "https://www.regitra.lt/wp-content/uploads/failai/Atviri_TP_parko_duomenys.zip"
)


def _build_settings_with_env_provider():
    """Force the ``EnvSecretProvider`` regardless of ``ENVIRONMENT`` so the
    production / staging branches do not try to hit GCP Secret Manager.

    Mirrors the existing pattern in
    ``tests/core/test_settings_integration.py``: wrap
    ``EnvSecretProvider`` in a spy and patch ``get_secret_provider`` for
    the duration of the ``Settings()`` construction.
    """
    from app.core.secrets import EnvSecretProvider

    spy = Mock(wraps=EnvSecretProvider())
    with mock.patch(
        "app.core.secrets.get_secret_provider",
        return_value=spy,
    ):
        return _fresh_config_module().Settings()


# ---------------------------------------------------------------------------
# config defaults
# ---------------------------------------------------------------------------


def test_config_regitra_tp_source_url_default_matches_spec(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-11 (spec literal): the default URL points at the publisher's
    Regitra ZIP exactly as listed in the spec Background."""
    monkeypatch.delenv("REGITRA_TP_SOURCE_URL", raising=False)
    settings = _fresh_config_module().Settings()
    assert settings.REGITRA_TP_SOURCE_URL == _SPEC_URL


def test_config_cache_dir_default_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-11: production default resolves to ``/tmp/regitra-auto-ingest/``."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("REGITRA_AUTO_INGEST_CACHE_DIR", raising=False)
    settings = _build_settings_with_env_provider()
    assert Path(settings.REGITRA_AUTO_INGEST_CACHE_DIR) == Path(
        "/tmp/regitra-auto-ingest",  # noqa: S108 — production default per REQ-11
    )


@pytest.mark.parametrize("environment", ["local", "staging"])
def test_config_cache_dir_default_non_production(
    monkeypatch: pytest.MonkeyPatch,
    environment: str,
) -> None:
    """REQ-11: dev/staging default resolves to ``./data/regitra-cache/``
    (resolved relative to cwd — implementer choice documented in
    notes.md)."""
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.delenv("REGITRA_AUTO_INGEST_CACHE_DIR", raising=False)
    settings = _build_settings_with_env_provider()
    assert Path(settings.REGITRA_AUTO_INGEST_CACHE_DIR) == Path("./data/regitra-cache")


def test_config_cache_dir_env_override_wins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-11: explicit ``REGITRA_AUTO_INGEST_CACHE_DIR`` env var wins over
    the environment-keyed default, even in production."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("REGITRA_AUTO_INGEST_CACHE_DIR", "/var/tmp/foo")  # noqa: S108
    settings = _build_settings_with_env_provider()
    assert Path(settings.REGITRA_AUTO_INGEST_CACHE_DIR) == Path("/var/tmp/foo")  # noqa: S108


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _make_settings(
    monkeypatch: pytest.MonkeyPatch,
    cache_dir: Path,
):
    """Build a fresh ``Settings`` instance whose
    ``REGITRA_AUTO_INGEST_CACHE_DIR`` points at ``cache_dir``."""
    monkeypatch.setenv("REGITRA_AUTO_INGEST_CACHE_DIR", str(cache_dir))
    return _fresh_config_module().Settings()


def test_resolved_cache_dir_creates_directory_idempotently(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """REQ-11: ``resolved_cache_dir`` mkdir's the path on first access and
    is a no-op on subsequent calls. The returned value is a ``Path``."""
    from app.modules.vehicles.auto_ingest import resolved_cache_dir

    target = tmp_path / "cache-root"
    assert not target.exists()
    settings = _make_settings(monkeypatch, target)

    result = resolved_cache_dir(settings)
    assert isinstance(result, Path)
    assert result == target
    assert result.is_dir()

    # Idempotent: second call returns the same path and does not raise.
    result_again = resolved_cache_dir(settings)
    assert result_again == target
    assert result_again.is_dir()


def test_make_run_dir_creates_iso8601_subdir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """REQ-4 (timestamped subdir): ``make_run_dir`` creates a child whose
    name matches the filesystem-safe ISO-8601 UTC pattern
    ``YYYY-MM-DDTHH-MM-SSZ`` and ensures the directory exists."""
    from app.modules.vehicles.auto_ingest import make_run_dir

    settings = _make_settings(monkeypatch, tmp_path / "cache")

    run_dir = make_run_dir(settings)
    assert isinstance(run_dir, Path)
    assert run_dir.is_dir()
    assert run_dir.parent == tmp_path / "cache"
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z$", run_dir.name)


# ---------------------------------------------------------------------------
# T03 — auto_ingest_if_new orchestrator
# ---------------------------------------------------------------------------
#
# Mocking strategy:
#
# The service constructs ``httpx.AsyncClient`` for both HEAD and the
# streaming GET. Tests patch ``app.modules.vehicles.auto_ingest.httpx.AsyncClient``
# to return a fake client whose ``.head`` is an ``AsyncMock`` returning
# a fake response, and whose ``.stream`` is an async context manager
# yielding a fake streaming-response with ``aiter_bytes``.
#
# ``stream_ingest`` is the real function from
# ``app.modules.vehicles.services`` — it writes the ``import_log`` row
# end-to-end against the testcontainer DB, which is what we need to
# assert the post-update contract (REQ-5 implementer note).

_FIXTURES_DIR = Path(__file__).parent / "fixtures" / "regitra"
_TINY_FIXTURE_ZIP = _FIXTURES_DIR / "tiny-atviri-tp-sample.zip"
_OVERSIZED_FIXTURE_ZIP = _FIXTURES_DIR / "oversized-tp-sample.zip"


def _read_zip_bytes(path: Path) -> bytes:
    with path.open("rb") as fh:
        return fh.read()


def _make_head_response(
    *, last_modified: str | None = None, etag: str | None = None
) -> Mock:
    headers: dict[str, str] = {}
    if last_modified is not None:
        headers["Last-Modified"] = last_modified
    if etag is not None:
        headers["ETag"] = etag
    response = Mock()
    response.headers = headers
    response.raise_for_status = Mock(return_value=None)
    return response


class _FakeStreamResponse:
    """Stand-in for ``httpx.AsyncClient.stream(...)`` context-manager value."""

    def __init__(self, body: bytes, chunk_size: int = 1024) -> None:
        self._body = body
        self._chunk_size = chunk_size
        self.headers: dict[str, str] = {}

    def raise_for_status(self) -> None:
        return None

    async def aiter_bytes(self, chunk_size: int | None = None):
        size = chunk_size or self._chunk_size
        for i in range(0, len(self._body), size):
            yield self._body[i : i + size]


class _FakeAsyncClient:
    """Stand-in for ``httpx.AsyncClient`` used inside ``auto_ingest_if_new``."""

    def __init__(
        self,
        *,
        head_response=None,
        head_exception: Exception | None = None,
        stream_body: bytes | None = None,
        stream_exception: Exception | None = None,
        **_: object,
    ) -> None:
        self._head_response = head_response
        self._head_exception = head_exception
        self._stream_body = stream_body
        self._stream_exception = stream_exception
        # Spies for the test to introspect.
        self.head_calls: list[str] = []
        self.stream_calls: list[tuple[str, str]] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def head(self, url: str, **_: object):
        self.head_calls.append(url)
        if self._head_exception is not None:
            raise self._head_exception
        return self._head_response

    def stream(self, method: str, url: str, **_: object):
        self.stream_calls.append((method, url))
        outer = self

        class _StreamCtx:
            async def __aenter__(inner_self):
                _ = inner_self
                if outer._stream_exception is not None:
                    raise outer._stream_exception
                return _FakeStreamResponse(outer._stream_body or b"")

            async def __aexit__(inner_self, exc_type, exc, tb):
                _ = (inner_self, exc_type, exc, tb)
                return None

        return _StreamCtx()


def _client_factory(
    *,
    head_response=None,
    head_exception: Exception | None = None,
    stream_body: bytes | None = None,
    stream_exception: Exception | None = None,
):
    """Return a factory the service can call as ``httpx.AsyncClient(...)``.

    Each call constructs and remembers a new fake client; the test reads
    ``factory.clients`` to inspect head/stream call records.
    """

    clients: list[_FakeAsyncClient] = []

    def _factory(*args: object, **kwargs: object) -> _FakeAsyncClient:
        _ = (args, kwargs)  # accept arbitrary ctor args, ignore them
        client = _FakeAsyncClient(
            head_response=head_response,
            head_exception=head_exception,
            stream_body=stream_body,
            stream_exception=stream_exception,
        )
        clients.append(client)
        return client

    _factory.clients = clients  # type: ignore[attr-defined]
    return _factory


async def _seed_succeeded_import_log(
    session,
    *,
    snapshot_date,
    source_file_path: str,
    upstream_last_modified: datetime | None,
    upstream_etag: str | None,
):
    """Insert one ``status='succeeded'`` row directly so the HEAD
    comparison has a baseline to anchor against."""
    from app.modules.vehicles.models import ImportLog

    log = ImportLog(
        snapshot_date=snapshot_date,
        source_file_path=source_file_path,
        status="succeeded",
        started_at=datetime.now(tz=UTC),
        finished_at=datetime.now(tz=UTC),
        row_count_in=10,
        row_count_loaded=10,
        row_count_skipped=0,
        upstream_last_modified=upstream_last_modified,
        upstream_etag=upstream_etag,
    )
    session.add(log)
    await session.commit()
    return log.id


async def _count_import_logs(session) -> int:
    from sqlalchemy import func, select

    from app.modules.vehicles.models import ImportLog

    result = await session.execute(select(func.count(ImportLog.id)))
    return int(result.scalar_one())


async def _fetch_latest_import_log(session):
    from sqlalchemy import select

    from app.modules.vehicles.models import ImportLog

    result = await session.execute(
        select(ImportLog).order_by(ImportLog.id.desc()).limit(1)
    )
    return result.scalar_one_or_none()


# Pre-built HEAD headers used across the success-path tests.
_FRESH_LAST_MODIFIED = "Mon, 12 May 2026 04:00:00 GMT"
_FRESH_ETAG = '"freshetag-001"'
_STALE_LAST_MODIFIED_DT = datetime(2026, 5, 1, 4, 0, 0, tzinfo=UTC)
_STALE_ETAG = '"staleetag-000"'


def _make_settings_with_cache(monkeypatch: pytest.MonkeyPatch, cache_dir: Path):
    """Helper: build a fresh ``Settings`` with the cache dir pinned."""
    return _make_settings(monkeypatch, cache_dir)


# ---- Case 1: HEAD-match no-op (REQ-2 acceptance) --------------------------


@pytest.mark.asyncio
async def test_auto_ingest_head_match_is_no_op(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-2: when the most-recent ``succeeded`` import_log row carries
    both upstream columns matching the HEAD response, the service skips
    the download entirely and writes no new row."""
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    settings = _make_settings_with_cache(monkeypatch, tmp_path / "cache")

    # Pre-seed a matching row. The persisted Last-Modified must equal
    # what we parse out of the HEAD response below.
    parsed_last_modified = datetime(2026, 5, 12, 4, 0, 0, tzinfo=UTC)
    await _seed_succeeded_import_log(
        async_db_session,
        snapshot_date=parsed_last_modified.date(),
        source_file_path="/some/earlier/path.csv",
        upstream_last_modified=parsed_last_modified,
        upstream_etag=_FRESH_ETAG,
    )
    before = await _count_import_logs(async_db_session)

    factory = _client_factory(
        head_response=_make_head_response(
            last_modified=_FRESH_LAST_MODIFIED, etag=_FRESH_ETAG
        ),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    result = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    assert result.outcome == "skipped"
    assert result.import_log_id is None
    after = await _count_import_logs(async_db_session)
    assert after == before, "REQ-2: HEAD-match path must not write a new row"
    # exactly one fake client was created, exactly one HEAD call, no stream
    assert len(factory.clients) == 1  # type: ignore[attr-defined]
    assert factory.clients[0].head_calls == [settings.REGITRA_TP_SOURCE_URL]  # type: ignore[attr-defined]
    assert factory.clients[0].stream_calls == []  # type: ignore[attr-defined]


# ---- Case 2: HEAD-mismatch / new-file path (REQ-2 + REQ-4 + REQ-5) --------


@pytest.mark.asyncio
async def test_auto_ingest_head_mismatch_downloads_extracts_ingests(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-2/4/5: mismatch path streams the ZIP, extracts the CSV,
    invokes ``stream_ingest`` against it, and post-UPDATEs the upstream
    columns on the just-created import_log row."""
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    settings = _make_settings_with_cache(monkeypatch, tmp_path / "cache")

    # Pre-seed a STALE matching row so the compare proves mismatch.
    await _seed_succeeded_import_log(
        async_db_session,
        snapshot_date=_STALE_LAST_MODIFIED_DT.date(),
        source_file_path="/some/older/path.csv",
        upstream_last_modified=_STALE_LAST_MODIFIED_DT,
        upstream_etag=_STALE_ETAG,
    )
    before = await _count_import_logs(async_db_session)

    factory = _client_factory(
        head_response=_make_head_response(
            last_modified=_FRESH_LAST_MODIFIED, etag=_FRESH_ETAG
        ),
        stream_body=_read_zip_bytes(_TINY_FIXTURE_ZIP),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    result = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    assert result.outcome == "succeeded"
    assert result.import_log_id is not None

    after = await _count_import_logs(async_db_session)
    assert after == before + 1, (
        "REQ-5: exactly one new import_log row should exist after a "
        "successful mismatch run"
    )

    latest = await _fetch_latest_import_log(async_db_session)
    assert latest is not None
    assert latest.status == "succeeded"
    # Both upstream columns must be populated.
    assert latest.upstream_last_modified == datetime(2026, 5, 12, 4, 0, 0, tzinfo=UTC)
    assert latest.upstream_etag == _FRESH_ETAG
    # CSV was extracted to the timestamped run-dir and that path is what
    # source_file_path points at.
    assert latest.source_file_path.endswith(".csv")
    assert Path(latest.source_file_path).exists()
    assert (tmp_path / "cache").is_dir()
    # The downloaded ZIP is also kept on disk.
    run_dir = Path(latest.source_file_path).parent
    assert (run_dir / "regitra.zip").exists()


# ---- Case 2b: one-of-two upstream-cols-present is treated as mismatch -----


@pytest.mark.asyncio
async def test_auto_ingest_partial_upstream_cols_treated_as_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-2 (conservative): when only ETag is on the latest succeeded
    row (Last-Modified is NULL), the compare must NOT short-circuit even
    if the HEAD response carries both headers."""
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    settings = _make_settings_with_cache(monkeypatch, tmp_path / "cache")

    await _seed_succeeded_import_log(
        async_db_session,
        snapshot_date=datetime(2026, 5, 12, tzinfo=UTC).date(),
        source_file_path="/some/older/path.csv",
        upstream_last_modified=None,  # partial — only etag is set
        upstream_etag=_FRESH_ETAG,
    )

    factory = _client_factory(
        head_response=_make_head_response(
            last_modified=_FRESH_LAST_MODIFIED, etag=_FRESH_ETAG
        ),
        stream_body=_read_zip_bytes(_TINY_FIXTURE_ZIP),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    result = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    # Conservative: treat as mismatch → download + ingest fires.
    assert result.outcome == "succeeded"
    # A stream call WAS issued (possibly on a separate client from HEAD).
    stream_calls_total = sum(
        len(c.stream_calls)  # type: ignore[attr-defined]
        for c in factory.clients  # type: ignore[attr-defined]
    )
    assert stream_calls_total >= 1


# ---- Case 3: --force path bypasses HEAD compare (REQ-3) -------------------


@pytest.mark.asyncio
async def test_auto_ingest_force_bypasses_head_compare(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-3: ``force=True`` short-circuits the HEAD compare entirely.
    No HEAD call is issued; the service proceeds directly to download."""
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    settings = _make_settings_with_cache(monkeypatch, tmp_path / "cache")

    # Pre-seed a row whose upstream columns WOULD have matched the HEAD
    # response — to prove that force bypasses the check, the service must
    # still ingest.
    parsed_last_modified = datetime(2026, 5, 12, 4, 0, 0, tzinfo=UTC)
    await _seed_succeeded_import_log(
        async_db_session,
        snapshot_date=parsed_last_modified.date(),
        source_file_path="/some/older/path.csv",
        upstream_last_modified=parsed_last_modified,
        upstream_etag=_FRESH_ETAG,
    )

    factory = _client_factory(
        head_response=_make_head_response(
            last_modified=_FRESH_LAST_MODIFIED, etag=_FRESH_ETAG
        ),
        stream_body=_read_zip_bytes(_TINY_FIXTURE_ZIP),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    result = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=True
    )

    assert result.outcome == "succeeded"
    # --force MUST NOT issue a HEAD call. Implementation may still
    # construct an httpx client; what matters is that no HEAD was sent.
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


# ---- Case 4: 10x size guard (REQ-4) ---------------------------------------


@pytest.mark.asyncio
async def test_auto_ingest_size_guard_aborts_extraction(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-4: oversized ZIP (>10x decompressed) must abort extraction,
    write a failed import_log row with truncated single-line
    ``error_summary``, and KEEP the downloaded ZIP on disk for forensics
    (REQ-7 last bullet)."""
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    settings = _make_settings_with_cache(monkeypatch, tmp_path / "cache")

    factory = _client_factory(
        head_response=_make_head_response(
            last_modified=_FRESH_LAST_MODIFIED, etag=_FRESH_ETAG
        ),
        stream_body=_read_zip_bytes(_OVERSIZED_FIXTURE_ZIP),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    result = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    assert result.outcome == "failed"

    latest = await _fetch_latest_import_log(async_db_session)
    assert latest is not None
    assert latest.status == "failed"
    assert latest.error_summary is not None
    assert "\n" not in latest.error_summary  # single-line
    assert len(latest.error_summary.encode("utf-8")) <= 4096
    # The error string must mention the guard so operators can search logs.
    assert "size" in latest.error_summary.lower()
    # Upstream columns populated — next day's HEAD compare has a baseline.
    assert latest.upstream_last_modified == datetime(2026, 5, 12, 4, 0, 0, tzinfo=UTC)
    assert latest.upstream_etag == _FRESH_ETAG

    # ZIP survives (REQ-7 forensics): find the run dir + assert the zip
    # is still there.
    cache_dir = tmp_path / "cache"
    run_dirs = [p for p in cache_dir.iterdir() if p.is_dir()]
    # At least one run dir from this invocation.
    assert run_dirs
    zips = [p for d in run_dirs for p in d.glob("*.zip")]
    assert any(z.exists() for z in zips)


# ---- Case 5: HEAD failure baseline (REQ-7) --------------------------------


@pytest.mark.asyncio
async def test_auto_ingest_head_failure_writes_baseline_row(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-7: HEAD-stage network failure writes a baseline failed
    import_log row with ``source_file_path`` set to the URL, both
    upstream columns NULL (HEAD never produced a response)."""
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    settings = _make_settings_with_cache(monkeypatch, tmp_path / "cache")

    factory = _client_factory(
        head_exception=httpx.ConnectError("network unreachable"),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    result = await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    assert result.outcome == "failed"
    latest = await _fetch_latest_import_log(async_db_session)
    assert latest is not None
    assert latest.status == "failed"
    assert latest.source_file_path == settings.REGITRA_TP_SOURCE_URL
    assert latest.upstream_last_modified is None
    assert latest.upstream_etag is None
    assert latest.error_summary is not None
    assert "\n" not in latest.error_summary
    assert len(latest.error_summary.encode("utf-8")) <= 4096


# ---- Case 6: retention prune (REQ-8) --------------------------------------


@pytest.mark.asyncio
async def test_auto_ingest_retention_prunes_older_than_7_days(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
) -> None:
    """REQ-8: subdirs whose ISO-8601 timestamp is older than 7 days are
    pruned. Young dirs survive. Foreign-name dirs survive untouched."""
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    settings = _make_settings_with_cache(monkeypatch, cache_dir)

    # Pre-create cache subdirs:
    # - young (1 day old) — must survive
    # - old (8 days old) — must be pruned
    # - very-old (40+ days old) — must be pruned
    # - foreign-name (1 day old by mtime) — must survive
    now = datetime.now(tz=UTC)

    def _mk(name: str, mtime_dt: datetime) -> Path:
        d = cache_dir / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "marker.txt").write_text("hello", encoding="utf-8")
        ts = mtime_dt.timestamp()
        os.utime(d, (ts, ts))
        os.utime(d / "marker.txt", (ts, ts))
        return d

    young_dir = _mk(
        (now - timedelta(days=1)).strftime("%Y-%m-%dT%H-%M-%SZ"),
        now - timedelta(days=1),
    )
    old_dir = _mk(
        (now - timedelta(days=8)).strftime("%Y-%m-%dT%H-%M-%SZ"),
        now - timedelta(days=8),
    )
    very_old_dir = _mk(
        (now - timedelta(days=40)).strftime("%Y-%m-%dT%H-%M-%SZ"),
        now - timedelta(days=40),
    )
    foreign = _mk("not-a-timestamp", now - timedelta(days=1))

    # Use the HEAD-match no-op path so the call exits cleanly and the
    # `finally` prune still runs.
    parsed_last_modified = datetime(2026, 5, 12, 4, 0, 0, tzinfo=UTC)
    await _seed_succeeded_import_log(
        async_db_session,
        snapshot_date=parsed_last_modified.date(),
        source_file_path="/some/earlier/path.csv",
        upstream_last_modified=parsed_last_modified,
        upstream_etag=_FRESH_ETAG,
    )

    factory = _client_factory(
        head_response=_make_head_response(
            last_modified=_FRESH_LAST_MODIFIED, etag=_FRESH_ETAG
        ),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    await auto_ingest_mod.auto_ingest_if_new(
        async_db_session, settings=settings, force=False
    )

    # Young + foreign survive.
    assert young_dir.exists(), "REQ-8: young (1d old) ISO-named dir must survive"
    assert foreign.exists(), "REQ-8: foreign-name dir must survive"
    # Old + very-old pruned.
    assert not old_dir.exists(), "REQ-8: 8d-old dir must be pruned"
    assert not very_old_dir.exists(), "REQ-8: 40d-old dir must be pruned"


# ---- Case 7: prune-failure tolerance (REQ-8 third bullet) -----------------


@pytest.mark.asyncio
async def test_auto_ingest_prune_failure_is_swallowed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    async_db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-8 third bullet: prune failures log a WARNING but do NOT flip
    the run's outcome to ``failed``."""
    from app.modules.vehicles import auto_ingest as auto_ingest_mod

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    settings = _make_settings_with_cache(monkeypatch, cache_dir)

    now = datetime.now(tz=UTC)
    old_iso = (now - timedelta(days=10)).strftime("%Y-%m-%dT%H-%M-%SZ")
    old_dir = cache_dir / old_iso
    old_dir.mkdir(parents=True, exist_ok=True)
    ts = (now - timedelta(days=10)).timestamp()
    os.utime(old_dir, (ts, ts))

    def _boom(*args: object, **kwargs: object) -> None:
        _ = (args, kwargs)
        raise PermissionError("denied")

    monkeypatch.setattr(auto_ingest_mod.shutil, "rmtree", _boom)

    parsed_last_modified = datetime(2026, 5, 12, 4, 0, 0, tzinfo=UTC)
    await _seed_succeeded_import_log(
        async_db_session,
        snapshot_date=parsed_last_modified.date(),
        source_file_path="/some/earlier/path.csv",
        upstream_last_modified=parsed_last_modified,
        upstream_etag=_FRESH_ETAG,
    )

    factory = _client_factory(
        head_response=_make_head_response(
            last_modified=_FRESH_LAST_MODIFIED, etag=_FRESH_ETAG
        ),
    )
    monkeypatch.setattr(auto_ingest_mod.httpx, "AsyncClient", factory)

    with caplog.at_level("WARNING", logger="vehicles.auto_ingest"):
        result = await auto_ingest_mod.auto_ingest_if_new(
            async_db_session, settings=settings, force=False
        )

    # The HEAD-match no-op outcome must NOT flip to failed because of
    # the prune error.
    assert result.outcome == "skipped"
    # A WARNING was logged.
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert warnings, "REQ-8 (3rd bullet): prune failure must log a WARNING"
    # The faulty old dir still exists on disk (rmtree raised).
    assert old_dir.exists()
    # Clean up so the engine-teardown doesn't trip over the un-deletable
    # path. shutil.rmtree was patched, so use the original via mock-undo.
    monkeypatch.undo()
    shutil.rmtree(old_dir, ignore_errors=True)

"""End-to-end integration test — one file covering every redis-setup REQ.

Canonical final-gate test: one module, one assertion block per REQ (REQ-1
through REQ-7), tagged in docstrings. This is the T08 belt-and-braces proof
that the spec's end-state holds after T01..T07 landed. Each test is tagged
with the REQ it realizes both in its docstring and in a comment above the
assertion.

Why one file? The spec's tasks.md T08 description explicitly requests a
single canonical location where reviewers can audit every acceptance
bullet at once without hopping through the unit-test files.
"""

from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

pytest.importorskip(
    "redis.asyncio",
    reason="redis dep not installed; complete T07 human-gate first",
)

import redis
import redis.exceptions

REPO_ROOT = Path(__file__).resolve().parents[3]
NOTES_PATH = REPO_ROOT / "docs" / "specs" / "redis-setup" / "notes.md"
BACKEND_APP_DIR = REPO_ROOT / "backend" / "app"
CORE_REDIS_PATH = BACKEND_APP_DIR / "core" / "redis.py"


# --------------------------------------------------------------------------- #
# REQ-1 — compose surface surfaced as a HUMAN-GATED diff in notes.md
# --------------------------------------------------------------------------- #


def test_req1_notes_md_contains_compose_diff_markers() -> None:
    """REQ-1: notes.md exposes the docker-compose diff for human review."""
    assert NOTES_PATH.exists(), f"notes.md missing at {NOTES_PATH}"
    content = NOTES_PATH.read_text(encoding="utf-8")

    # REQ-1 acceptance: image pin, password var, persistent volume,
    # dev-only port publish, and the inline DEV-ONLY marker.
    for marker in (
        "redis:7-alpine",
        "REDIS_PASSWORD",
        "redis-data:/data",
        "6379:6379",
        "DEV-ONLY",
    ):
        assert marker in content, f"notes.md missing REQ-1 marker: {marker!r}"


# --------------------------------------------------------------------------- #
# REQ-2 — env-var fail-fast Settings
# --------------------------------------------------------------------------- #


def _reload_settings():
    """Return a freshly-reloaded Settings module (drops cached singleton)."""
    import app.core.config as config_module

    importlib.reload(config_module)
    return config_module


def test_req2_settings_defaults_match_logical_db_layout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-2 + REQ-6: defaults honor the logical-DB layout (cache/broker/result)."""
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "test")
    for var in (
        "REDIS_PORT",
        "REDIS_DB_CACHE",
        "REDIS_DB_CELERY_BROKER",
        "REDIS_DB_CELERY_RESULT",
    ):
        monkeypatch.delenv(var, raising=False)

    cfg = _reload_settings()
    settings = cfg.Settings()

    # REQ-2 defaults + REQ-6 logical-DB layout.
    assert settings.REDIS_PORT == 6379
    assert settings.REDIS_DB_CACHE == 0
    assert settings.REDIS_DB_CELERY_BROKER == 2
    assert settings.REDIS_DB_CELERY_RESULT == 3


def test_req2_settings_fail_fast_when_redis_host_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-2: missing REDIS_HOST raises at construction, not on first access."""
    # Seed REDIS_HOST so the module-level `settings = Settings()` in
    # app.core.config survives reload; then delete it right before the
    # explicit Settings() call we actually want to fail.
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "test")
    cfg = _reload_settings()

    monkeypatch.delenv("REDIS_HOST", raising=False)
    with pytest.raises(ValidationError):
        cfg.Settings()


# --------------------------------------------------------------------------- #
# REQ-3 — single-pool async client factory + URL builder
# --------------------------------------------------------------------------- #


@pytest.fixture
def fresh_redis_module(monkeypatch: pytest.MonkeyPatch):
    """Reload `app.core.redis` so each test starts with empty `_pools`."""
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "test")
    sys.modules.pop("app.core.redis", None)
    sys.modules.pop("app.core.config", None)
    import app.core.config

    importlib.reload(app.core.config)
    module = importlib.import_module("app.core.redis")
    yield module
    sys.modules.pop("app.core.redis", None)


def test_req3_get_redis_cache_exported_and_sessions_not_exported(
    fresh_redis_module,
) -> None:
    """REQ-3 + ADR-0018: cache dep exists; sessions symbol does NOT."""
    # REQ-3: factory exports the FastAPI cache dependency.
    assert hasattr(fresh_redis_module, "get_redis_cache")
    # ADR-0018: sessions moved to Postgres; no get_redis_sessions symbol.
    assert hasattr(fresh_redis_module, "get_redis_sessions") is False


def test_req3_get_redis_client_reuses_pool_per_db(fresh_redis_module) -> None:
    """REQ-3: single ConnectionPool per logical DB for the process lifetime."""
    client_a = fresh_redis_module.get_redis_client(0)
    client_b = fresh_redis_module.get_redis_client(0)
    # REQ-3 single-pool guarantee.
    assert client_a.connection_pool is client_b.connection_pool


def test_req3_build_redis_url_emits_distinct_urls_per_db(
    fresh_redis_module,
) -> None:
    """REQ-3: Celery broker (DB 2) and result (DB 3) URLs are distinct."""
    url_broker = fresh_redis_module.build_redis_url(2)
    url_result = fresh_redis_module.build_redis_url(3)
    # REQ-3: URL builder includes the right DB index in each URL.
    assert url_broker.endswith("/2")
    assert url_result.endswith("/3")
    assert url_broker != url_result


# --------------------------------------------------------------------------- #
# REQ-4 — /api/v1/utils/health-check/ exposes redis reachability
# --------------------------------------------------------------------------- #


def test_req4_health_check_exposes_redis_field_both_branches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-4: health-check returns `redis: ok` or `unreachable` (both branches)."""
    from app.main import app

    client = TestClient(app)

    # Branch 1: ping succeeds.
    monkeypatch.setattr(
        "app.api.routes.health.ping_cache",
        AsyncMock(return_value=True),
    )
    response_ok = client.get("/api/v1/utils/health-check/")
    assert response_ok.status_code == 200
    # REQ-4: single-string field in {"ok", "unreachable"}.
    body_ok = response_ok.json()
    assert body_ok["status"] == "ok"
    assert body_ok["redis"] == "ok"

    # Branch 2: ping fails — still HTTP 200 per REQ-4 MVP behavior.
    monkeypatch.setattr(
        "app.api.routes.health.ping_cache",
        AsyncMock(return_value=False),
    )
    response_bad = client.get("/api/v1/utils/health-check/")
    assert response_bad.status_code == 200
    body_bad = response_bad.json()
    assert body_bad["status"] == "ok"
    assert body_bad["redis"] == "unreachable"


# --------------------------------------------------------------------------- #
# REQ-5 — typed error + socket timeouts + pool size
# --------------------------------------------------------------------------- #


def test_req5_pool_configured_with_timeouts_and_max_connections(
    fresh_redis_module,
) -> None:
    """REQ-5: socket_timeout=5, socket_connect_timeout=5, max_connections=10."""
    client = fresh_redis_module.get_redis_client(0)
    pool = client.connection_pool
    kwargs = pool.connection_kwargs
    # REQ-5 acceptance: each value is tunable via a single module constant.
    assert kwargs["socket_timeout"] == 5
    assert kwargs["socket_connect_timeout"] == 5
    assert pool.max_connections == 10


def test_req5_typed_redis_error_is_used_in_ping_cache_except_clause() -> None:
    """REQ-5: ping_cache catches `redis.exceptions.RedisError` (typed base class)."""
    # Base class must be importable — proof of REQ-5 typed-error contract.
    assert issubclass(redis.exceptions.ConnectionError, redis.exceptions.RedisError)

    # Source-level proof: the except clause references the typed base class.
    source = CORE_REDIS_PATH.read_text(encoding="utf-8")
    # REQ-5: typed error, not generic `except Exception:`.
    assert "except redis.exceptions.RedisError" in source


# --------------------------------------------------------------------------- #
# REQ-6 — single client factory reused across environments
# --------------------------------------------------------------------------- #


def test_req6_single_redis_client_construction_site_in_codebase() -> None:
    """REQ-6: `redis.asyncio.Redis(` is constructed in exactly one source file."""
    # Use ripgrep-free grep so the test has no extra deps; search only under
    # `backend/app/` (production code), not tests or notes.
    result = subprocess.run(
        ["grep", "-rln", "redis.asyncio.Redis(", str(BACKEND_APP_DIR)],
        check=False,
        capture_output=True,
        text=True,
    )
    # grep returns 1 when no matches; we expect exactly one match path.
    assert result.returncode == 0, (
        f"grep failed (rc={result.returncode}): {result.stderr}"
    )
    paths = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    # REQ-6: single client factory — only one file in app/ constructs clients.
    assert paths == [str(CORE_REDIS_PATH)], (
        f"expected only {CORE_REDIS_PATH} to construct redis clients, got: {paths}"
    )


def test_req6_logical_db_layout_constants_match_spec(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-6: cache=0, celery-broker=2, celery-result=3 honored by Settings()."""
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "test")
    cfg = _reload_settings()
    settings = cfg.Settings()
    # REQ-6 logical-DB layout (must be identical across dev / prod).
    assert settings.REDIS_DB_CACHE == 0
    assert settings.REDIS_DB_CELERY_BROKER == 2
    assert settings.REDIS_DB_CELERY_RESULT == 3


# --------------------------------------------------------------------------- #
# REQ-7 — dep-install gate: redis>=5.0,<6 importable
# --------------------------------------------------------------------------- #


def test_req7_redis_dep_installed_at_major_five() -> None:
    """REQ-7: `import redis.asyncio` succeeds and the version pin is honored."""
    # REQ-7 acceptance: `>=5.0,<6` — simple startswith check per task wording.
    import redis.asyncio

    assert redis.__version__.startswith("5."), (
        f"expected redis 5.x per pyproject pin, got {redis.__version__!r}"
    )

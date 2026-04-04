"""Unit tests for `app.core.redis` — hermetic, no real Redis required.

Covers redis-setup REQ-3 (single-pool-per-DB factory, URL builder, FastAPI
dependency) and REQ-5 (socket timeouts, max_connections, typed error
propagation in the ping helper).

All tests mock `redis.asyncio.Redis` / `redis.asyncio.ConnectionPool` so the
suite does not need a running Redis instance.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import sys

import pytest

pytest.importorskip(
    "redis.asyncio",
    reason="redis dep not installed; complete T07 human-gate first",
)

import redis.asyncio
import redis.exceptions


@pytest.fixture
def fresh_redis_module(monkeypatch: pytest.MonkeyPatch):
    """Reload `app.core.redis` so each test starts with empty `_pools`.

    Also resets settings so env-driven changes in host/port/password take
    effect (build_redis_url reads from the module-level `settings` snapshot).
    """
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "test")
    sys.modules.pop("app.core.redis", None)
    sys.modules.pop("app.core.config", None)
    import app.core.config

    importlib.reload(app.core.config)
    module = importlib.import_module("app.core.redis")
    yield module
    sys.modules.pop("app.core.redis", None)


def test_build_redis_url_includes_password_host_port_db(
    fresh_redis_module,
) -> None:
    """REQ-3: URL builder produces `redis://:password@host:port/db`."""
    url = fresh_redis_module.build_redis_url(0)
    assert url == "redis://:test@localhost:6379/0"


def test_build_redis_url_url_encodes_special_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-3: password with special chars is percent-encoded in URL."""
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "p@ss:w/ord")
    sys.modules.pop("app.core.redis", None)
    sys.modules.pop("app.core.config", None)
    import app.core.config

    importlib.reload(app.core.config)
    module = importlib.import_module("app.core.redis")
    url = module.build_redis_url(2)
    # "@", ":" and "/" must be percent-encoded in the userinfo component.
    assert "p%40ss%3Aw%2Ford" in url
    assert url.endswith("@localhost:6379/2")


def test_get_redis_client_reuses_pool_per_db_index(fresh_redis_module) -> None:
    """REQ-3: single connection pool per logical DB for the process lifetime."""
    client_a = fresh_redis_module.get_redis_client(0)
    client_b = fresh_redis_module.get_redis_client(0)
    assert client_a.connection_pool is client_b.connection_pool


def test_get_redis_client_creates_distinct_pool_per_db_index(
    fresh_redis_module,
) -> None:
    """REQ-3 + REQ-6: different logical DBs get different pools."""
    client_0 = fresh_redis_module.get_redis_client(0)
    client_2 = fresh_redis_module.get_redis_client(2)
    assert client_0.connection_pool is not client_2.connection_pool


def test_get_redis_client_applies_socket_timeouts_and_max_connections(
    fresh_redis_module,
) -> None:
    """REQ-5: socket_timeout=5, socket_connect_timeout=5, max_connections=10."""
    client = fresh_redis_module.get_redis_client(0)
    pool = client.connection_pool
    kwargs = pool.connection_kwargs
    assert kwargs["socket_timeout"] == 5
    assert kwargs["socket_connect_timeout"] == 5
    assert pool.max_connections == 10


def test_redis_module_import_does_not_create_pools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-3 lazy-pool guarantee: importing the module alone opens no pools."""
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PASSWORD", "test")
    sys.modules.pop("app.core.redis", None)
    sys.modules.pop("app.core.config", None)
    import app.core.config

    importlib.reload(app.core.config)
    module = importlib.import_module("app.core.redis")
    assert module._pools == {}


def test_ping_cache_returns_true_on_pong(
    fresh_redis_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-4: ping_cache returns True when PING succeeds."""

    class _FakeClient:
        async def ping(self) -> bool:
            return True

    monkeypatch.setattr(fresh_redis_module, "get_redis_client", lambda db: _FakeClient())
    assert asyncio.run(fresh_redis_module.ping_cache()) is True


def test_ping_cache_returns_false_on_redis_error(
    fresh_redis_module,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-4 + REQ-5: RedisError during ping -> False and WARNING log, no raise."""

    class _FakeClient:
        async def ping(self) -> bool:
            raise redis.exceptions.ConnectionError("boom")

    monkeypatch.setattr(fresh_redis_module, "get_redis_client", lambda db: _FakeClient())
    caplog.set_level(logging.WARNING, logger="app")
    result = asyncio.run(fresh_redis_module.ping_cache())
    assert result is False
    # Exception should be logged at WARNING but not propagate.
    assert any(record.levelno == logging.WARNING for record in caplog.records), (
        "expected a WARNING-level log record from ping_cache on RedisError"
    )


def test_ping_cache_returns_false_on_timeout(
    fresh_redis_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-4: ping_cache returns False when the ping exceeds the timeout budget."""

    class _FakeClient:
        async def ping(self) -> bool:
            await asyncio.sleep(0.5)
            return True

    monkeypatch.setattr(fresh_redis_module, "get_redis_client", lambda db: _FakeClient())
    result = asyncio.run(fresh_redis_module.ping_cache(timeout=0.1))
    assert result is False


def test_get_redis_cache_exported_and_is_coroutine(fresh_redis_module) -> None:
    """REQ-3: `get_redis_cache` is exported as a FastAPI dependency (async generator)."""
    assert hasattr(fresh_redis_module, "get_redis_cache")
    import inspect

    assert inspect.isasyncgenfunction(fresh_redis_module.get_redis_cache)


def test_get_redis_sessions_not_exported(fresh_redis_module) -> None:
    """ADR-0018: sessions moved to Postgres — no `get_redis_sessions` symbol."""
    assert not hasattr(fresh_redis_module, "get_redis_sessions")

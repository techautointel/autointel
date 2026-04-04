"""Async Redis client factory (redis-setup REQ-3, REQ-5).

One `ConnectionPool` per logical DB index, cached for the process lifetime.
Pools are created lazily on the first `get_redis_client(db)` call — merely
importing this module opens no sockets.

Exports
-------
- `build_redis_url(db)`: URL builder Celery wiring will consume for DB 2 / 3.
- `get_redis_client(db)`: returns an async `redis.asyncio.Redis` backed by the
  cached pool for `db` (configured with socket timeouts + max_connections).
- `get_redis_cache()`: FastAPI dependency yielding a client bound to
  `settings.REDIS_DB_CACHE` (DB 0). Closes the client on teardown; the pool
  persists.
- `ping_cache(timeout=...)`: issues PING against DB 0 with a per-call timeout.
  Returns `True` on PONG, `False` on `RedisError` / `asyncio.TimeoutError`.
  Errors are logged at WARNING on the `app` logger and never re-raised.

Sessions
--------
No `get_redis_sessions` symbol is exported — sessions moved to Postgres per
ADR-0018 and are owned by the `auth-foundation` spec.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from urllib.parse import quote

import redis.asyncio
import redis.exceptions

from app.core.config import settings
from app.core.logging import logger

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

# Pool / client configuration (REQ-5). All four values are intentionally
# module-level constants so a single edit here retunes every client.
REDIS_MAX_CONNECTIONS: int = 10
REDIS_SOCKET_TIMEOUT: float = 5.0
REDIS_SOCKET_CONNECT_TIMEOUT: float = 5.0
REDIS_HEALTHCHECK_TIMEOUT: float = 0.25

# Lazy, process-lifetime cache of ConnectionPool per logical DB index.
# Populated on first `get_redis_client(db)` call; never cleared in normal
# operation (pools are meant to live for the life of the worker).
_pools: dict[int, redis.asyncio.ConnectionPool] = {}


def build_redis_url(db: int) -> str:
    """Build a `redis://:password@host:port/db` URL from current settings.

    Password is URL-encoded so special characters (`@`, `:`, `/`, etc.) do
    not break the authority component. The `SecretStr` wrapper is unwrapped
    exactly once here and is never logged.
    """
    password = quote(
        settings.REDIS_PASSWORD.get_secret_value(),
        safe="",
    )
    return f"redis://:{password}@{settings.REDIS_HOST}:{settings.REDIS_PORT}/{db}"


def _get_pool(db: int) -> redis.asyncio.ConnectionPool:
    """Return the cached pool for `db`, creating it on first access."""
    pool = _pools.get(db)
    if pool is None:
        pool = redis.asyncio.ConnectionPool.from_url(
            build_redis_url(db),
            max_connections=REDIS_MAX_CONNECTIONS,
            socket_timeout=REDIS_SOCKET_TIMEOUT,
            socket_connect_timeout=REDIS_SOCKET_CONNECT_TIMEOUT,
        )
        _pools[db] = pool
    return pool


def get_redis_client(db: int) -> redis.asyncio.Redis:
    """Return an async Redis client backed by the shared pool for `db`."""
    return redis.asyncio.Redis(connection_pool=_get_pool(db))


async def get_redis_cache() -> AsyncIterator[redis.asyncio.Redis]:
    """FastAPI dependency yielding a cache-DB (DB 0) client.

    Closes the client on teardown so per-request resources are released,
    but the underlying `ConnectionPool` persists for the process lifetime
    (REQ-3 single-pool-per-DB guarantee).
    """
    client = get_redis_client(settings.REDIS_DB_CACHE)
    try:
        yield client
    finally:
        await client.aclose()


async def ping_cache(timeout: float = REDIS_HEALTHCHECK_TIMEOUT) -> bool:
    """Return True if the cache DB responds to PING within `timeout` seconds.

    Never raises: `RedisError` and `asyncio.TimeoutError` are logged at
    WARNING on the `app` logger and surface as `False`. Caller may treat
    `False` as "Redis unreachable" for the health-check payload (REQ-4).
    """
    client = get_redis_client(settings.REDIS_DB_CACHE)
    try:
        result = await asyncio.wait_for(client.ping(), timeout=timeout)
        return bool(result)
    except TimeoutError:
        logger.warning("redis ping timed out after %.3fs", timeout)
        return False
    except redis.exceptions.RedisError as exc:
        # `exc` is interpolated as a string — no stack trace in the payload.
        logger.warning("redis ping failed: %s", exc)
        return False

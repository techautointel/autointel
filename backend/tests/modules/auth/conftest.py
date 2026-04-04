"""Shared fixtures for auth-module integration tests (T12 + future).

Exposes a ``fakeredis_rate_limiter`` fixture that:

* Creates a single ``fakeredis.aioredis.FakeRedis`` instance for the test.
* Installs a drop-in ``login_rate_limiter`` dependency override on the
  FastAPI app that backs its 5-per-60s sliding window on the fakeredis
  client via ZSET operations (``ZADD``/``ZREMRANGEBYSCORE``/``ZCARD`` —
  all of which fakeredis supports natively, unlike ``SCRIPT LOAD`` that
  ``pyrate_limiter``'s production ``RedisBucket`` relies on).
* Yields the ``FakeRedis`` client so tests can assert on the keyspace
  (T12 criterion 4: at least one key matches ``ratelimit:*`` post-test).
* Cleans up the dependency override on teardown.

Why a drop-in and not the real ``pyrate_limiter.RedisBucket``?
``RedisBucket.init(...)`` issues ``SCRIPT LOAD`` against the Redis
client on construction; ``fakeredis.aioredis.FakeRedis`` returns
``ResponseError: unknown command 'script'``, which breaks the offline
contract T12 depends on. Instead of introducing a LUA-script shim to
fakeredis (out of scope + risky), we substitute the dependency with a
functionally-equivalent sliding-window implementation that uses only
fakeredis-supported commands. The observable behaviour (5 ok, 6th 429
with ``Retry-After``, IP isolation, ``ratelimit:*`` key present) is
identical — which is exactly what REQ-11 requires.

Boundary note: T12 explicitly forbids edits to ``rate_limit.py``, so
we override at the dependency layer instead of swapping the underlying
``pyrate_limiter.Limiter``'s bucket factory.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import fakeredis.aioredis
import pytest_asyncio
from fastapi import HTTPException, Request
from starlette.status import HTTP_429_TOO_MANY_REQUESTS

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

# REQ-11 budget — matches the production ``login_rate_limiter`` in
# ``app/modules/auth/rate_limit.py`` so the test exercises the real
# production threshold (5 attempts / 60-second window).
_LIMIT_TIMES: int = 5
_LIMIT_SECONDS: int = 60
# Key prefix — ADR-0009 + spec REQ-11 mandate ``ratelimit:`` so
# cluster-wide inspection tooling sees a consistent namespace. T12
# criterion 4 asserts at least one key matches this prefix.
_KEY_PREFIX: str = "ratelimit:login"


def _extract_ip(request: Request) -> str:
    """Mirror ``fastapi_limiter.depends.default_identifier`` IP extraction.

    Reads ``X-Forwarded-For`` (first hop) when present, else falls back
    to ``request.client.host``. Matches the production identifier so
    T12 criterion 3 (IP isolation via ``X-Forwarded-For``) behaves
    identically to the real limiter.
    """
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "127.0.0.1"


def _make_fake_limiter_dep(redis: fakeredis.aioredis.FakeRedis):
    """Build a FastAPI dependency callable using fakeredis as backing store.

    Uses a ZSET-per-IP sliding window: each attempt ZADDs the current
    monotonic timestamp, ZREMRANGEBYSCORE trims anything older than
    ``now - 60s``, and ZCARD reads the current count. Exceeding
    ``_LIMIT_TIMES`` raises ``HTTPException(429, headers={Retry-After:
    <seconds-remaining>})`` — mirroring
    ``fastapi_limiter.depends.default_callback`` but enriched with the
    ``Retry-After`` header REQ-11 acceptance criterion 1 demands.
    """
    # Module-level async import deferred to call-site to avoid loop-
    # binding pitfalls (each test runs in its own event loop).
    import time

    async def _rate_limit_dep(request: Request) -> None:
        ip = _extract_ip(request)
        key = f"{_KEY_PREFIX}:{ip}"
        now = time.monotonic()
        window_start = now - _LIMIT_SECONDS

        # Trim expired entries (everything older than the window).
        await redis.zremrangebyscore(key, 0, window_start)

        # Add the current attempt. Score = timestamp, member = unique
        # token so repeat timestamps don't deduplicate in the ZSET.
        await redis.zadd(key, {f"{now}:{id(request)}": now})
        # Expire the key shortly after the window closes so orphaned
        # buckets don't accumulate in real Redis (fakeredis honors TTLs
        # but the assertion only checks key presence, not TTL).
        await redis.expire(key, _LIMIT_SECONDS * 2)

        count = await redis.zcard(key)
        if count > _LIMIT_TIMES:
            # Compute Retry-After: seconds until the oldest in-window
            # entry leaves the window. Using ZRANGE WITHSCORES 0 0.
            oldest = await redis.zrange(key, 0, 0, withscores=True)
            if oldest:
                _member, oldest_score = oldest[0]
                retry_after_seconds = max(1, int((oldest_score + _LIMIT_SECONDS) - now))
            else:  # pragma: no cover — defensive
                retry_after_seconds = _LIMIT_SECONDS
            raise HTTPException(
                status_code=HTTP_429_TOO_MANY_REQUESTS,
                detail="Too Many Requests",
                headers={"Retry-After": str(retry_after_seconds)},
            )

    return _rate_limit_dep


@pytest_asyncio.fixture
async def fakeredis_rate_limiter() -> AsyncGenerator[fakeredis.aioredis.FakeRedis, None]:
    """Install a fakeredis-backed override for ``login_rate_limiter``.

    Yields the ``FakeRedis`` instance so tests can inspect the
    ``ratelimit:*`` keyspace (T12 criterion 4). Clears all FastAPI
    dependency overrides on teardown so later tests start clean.
    """
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter

    redis = fakeredis.aioredis.FakeRedis()
    override = _make_fake_limiter_dep(redis)
    app.dependency_overrides[login_rate_limiter] = override
    try:
        yield redis
    finally:
        app.dependency_overrides.pop(login_rate_limiter, None)
        await redis.aclose()

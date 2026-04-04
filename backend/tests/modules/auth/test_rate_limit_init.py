"""T08 — fastapi-limiter rate-limit wiring contract tests (REQ-11).

Asserts the observable contract documented in
``docs/specs/auth-foundation/tasks.md`` T08:

1. ``login_rate_limiter``, ``init_rate_limiter``, ``close_rate_limiter``
   are importable from ``app.modules.auth.rate_limit``.
2. ``init_rate_limiter()`` / ``close_rate_limiter()`` complete without
   raising when ``redis.asyncio.Redis.from_url`` is redirected to a
   ``fakeredis.aioredis.FakeRedis`` instance (offline-safe).
3. ``login_rate_limiter`` reflects the REQ-11 budget — 5 attempts per
   60-second window. The attributes ``times`` and ``seconds`` are the
   observable surface the assertion targets, independent of whichever
   fastapi-limiter API shape ships (``times=/seconds=`` ctor kwargs in
   0.1.x, or a ``pyrate_limiter.Rate`` in 0.2.x — the implementer
   preserves these attrs on the instance either way; see spec.md §
   Constraints scope-discipline clause).
"""

from __future__ import annotations

import fakeredis.aioredis
import pytest
import redis.asyncio as redis_asyncio

from app.modules.auth.rate_limit import (
    close_rate_limiter,
    init_rate_limiter,
    login_rate_limiter,
)


def test_rate_limit_module_exports_public_api() -> None:
    """Criterion 1: the three public symbols import cleanly."""
    assert callable(init_rate_limiter)
    assert callable(close_rate_limiter)
    assert login_rate_limiter is not None


def test_login_rate_limiter_configured_for_5_per_60s() -> None:
    """Criterion 3: login limiter is a 5-per-60s budget (REQ-11).

    Observable contract: ``times=5`` and ``seconds=60`` attributes on
    the instance. Implementation may back this with pyrate-limiter's
    ``Rate`` under the hood (fastapi-limiter 0.2.x) or the legacy
    ``RateLimiter(times=, seconds=)`` kwargs (0.1.x). The assertion
    targets the attributes so the test is library-version-agnostic.
    """
    assert login_rate_limiter.times == 5
    assert login_rate_limiter.seconds == 60


@pytest.mark.asyncio
async def test_init_and_close_run_against_fakeredis(monkeypatch) -> None:
    """Criterion 2: init + close complete with a fakeredis client.

    Redirect ``redis.asyncio.Redis.from_url`` to
    ``fakeredis.aioredis.FakeRedis`` so ``init_rate_limiter`` never
    opens a real TCP connection. ``close_rate_limiter`` is idempotent
    per the task description (second call MUST NOT raise).
    """

    def _fake_from_url(*_args, **_kwargs):
        # fakeredis.aioredis.FakeRedis mirrors the redis.asyncio.Redis
        # API (ping, aclose, etc.) so fastapi-limiter / pyrate-limiter
        # sees a compatible client without touching the network.
        return fakeredis.aioredis.FakeRedis()

    monkeypatch.setattr(redis_asyncio.Redis, "from_url", _fake_from_url)

    # init should succeed — opens a redis client + stores module-level
    # state, but MUST NOT issue commands that fakeredis doesn't support
    # (e.g. SCRIPT LOAD). Spec-discipline clause lets us defer any
    # bucket creation to first-use so init stays offline-safe.
    await init_rate_limiter()

    # close is idempotent — a second call should not raise.
    await close_rate_limiter()
    await close_rate_limiter()

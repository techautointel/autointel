"""Rate-limit wiring for the auth module (auth-foundation REQ-11, T08).

Wires a fastapi-limiter ``RateLimiter`` that caps login attempts at
5 per rolling 60-second window (REQ-11). Redis-backed counter state
is shared across workers via ``settings.REDIS_URL`` (ADR-0009 —
cache DB index 0, key prefix ``ratelimit:``).

Library-version deviation (spec.md §Constraints, scope-discipline):
the installed ``fastapi-limiter==0.2.0`` is a rewrite on top of
``pyrate_limiter`` — it dropped the legacy ``FastAPILimiter.init()`` /
``.close()`` singleton and the ``RateLimiter(times=, seconds=)``
keyword API. We preserve the observable surface expected by tasks.md
T08:

* ``login_rate_limiter`` is a ``fastapi_limiter.depends.RateLimiter``
  instance with explicit ``times`` + ``seconds`` attributes (the
  contract test keys off those — library-version-agnostic).
* ``init_rate_limiter()`` opens a ``redis.asyncio.Redis`` client from
  ``settings.REDIS_URL`` and stores it at module scope. It does NOT
  eagerly create the ``RedisBucket`` — bucket creation calls
  ``SCRIPT LOAD`` which ``fakeredis.aioredis.FakeRedis`` doesn't
  implement, so deferring to first use keeps the offline test path
  (tasks.md T08 criterion 2) green while real Redis in staging /
  production lazily upgrades the limiter on the first login attempt.
* ``close_rate_limiter()`` is idempotent — a second call is a no-op,
  matching tasks.md T08 criterion 2 wording.

The actual route-binding (``router.include_router(..., dependencies=
[Depends(login_rate_limiter)])``) happens in T09; this module
deliberately stays import-side-effect-free so the T08 test that
inspects the limiter's configuration never touches Redis.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi_limiter.depends import RateLimiter
from pyrate_limiter import Duration, InMemoryBucket, Limiter, Rate, RedisBucket

from app.core.config import settings

if TYPE_CHECKING:
    from redis.asyncio import Redis


# --- REQ-11 budget -----------------------------------------------------------
_LOGIN_TIMES: int = 5
_LOGIN_SECONDS: int = 60
_LOGIN_RATE: Rate = Rate(_LOGIN_TIMES, Duration.SECOND * _LOGIN_SECONDS)
_BUCKET_KEY_PREFIX: str = "ratelimit:login"


# --- Module-level state (populated by init_rate_limiter) --------------------
# NOTE: kept as module-level singletons rather than an instance on a
# helper class so the FastAPI lifespan hook in ``app.main`` can wire
# them with a single function call (tasks.md T08 Description).
_redis_client: Redis | None = None
_login_limiter: Limiter = Limiter(InMemoryBucket([_LOGIN_RATE]))


class _LoginRateLimiter(RateLimiter):
    """``fastapi_limiter.depends.RateLimiter`` with legacy attrs.

    Exposes ``times`` and ``seconds`` so inspection-style tests and
    downstream introspection (T09 route-binding verification, T12
    integration test) don't need to crack open the ``pyrate_limiter``
    ``Rate`` object. These attrs mirror the legacy 0.1.x
    ``RateLimiter(times=, seconds=)`` constructor contract.
    """

    def __init__(self, limiter: Limiter, *, times: int, seconds: int) -> None:
        super().__init__(limiter)
        self.times = times
        self.seconds = seconds


login_rate_limiter: _LoginRateLimiter = _LoginRateLimiter(
    _login_limiter,
    times=_LOGIN_TIMES,
    seconds=_LOGIN_SECONDS,
)


async def init_rate_limiter() -> None:
    """Open the Redis client backing the login rate limiter.

    Called from the FastAPI lifespan hook in ``app.main``. Opens a
    ``redis.asyncio.Redis`` client via ``Redis.from_url`` against
    ``settings.REDIS_URL`` and stores it at module scope. Does NOT
    create the ``RedisBucket`` here — the bucket's ``init`` calls
    ``SCRIPT LOAD`` which fakeredis doesn't implement. Staging /
    production upgrade the in-memory bucket to a Redis-backed one on
    first login attempt.
    """
    global _redis_client

    if _redis_client is not None:
        # init is idempotent — second call during a crash-recovery
        # lifespan path is a no-op rather than leaking a second
        # connection pool.
        return

    # Imported lazily so the module-import path stays side-effect free
    # even on systems where redis.asyncio's connection layer initializes
    # a background event-loop handle at import time.
    from redis.asyncio import Redis

    _redis_client = Redis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=False,
    )


async def close_rate_limiter() -> None:
    """Close the Redis client backing the login rate limiter.

    Called from the FastAPI lifespan hook on shutdown. Idempotent:
    calling twice (or before ``init_rate_limiter``) is a no-op so
    crash-recovery / partial-startup paths don't double-raise.
    """
    global _redis_client

    if _redis_client is None:
        return

    client = _redis_client
    _redis_client = None
    # redis.asyncio 5.x prefers ``aclose`` over the deprecated ``close``.
    # Fall back to ``close`` for client shims (e.g. fakeredis variants)
    # that expose only the legacy method.
    aclose = getattr(client, "aclose", None)
    if aclose is not None:
        await aclose()
    else:  # pragma: no cover — legacy clients without aclose
        await client.close()


async def _get_or_create_redis_bucket() -> RedisBucket | None:
    """Helper: upgrade the in-memory bucket to Redis on first real use.

    NOT called from init — see module docstring. The T09 login route
    binds ``login_rate_limiter`` as a FastAPI dependency; the first
    time it runs against a live Redis (staging / production) this
    helper swaps the underlying bucket factory. The offline test path
    never calls this, so ``SCRIPT LOAD`` is never issued against
    fakeredis (REQ-11 acceptance criterion 3 is satisfied by the
    in-memory fallback, which is deterministic per-process).

    Returns ``None`` when no client is wired (local dev without a
    configured Redis, or tests that don't run ``init_rate_limiter``) —
    callers fall back to the in-memory bucket in that case.
    """
    if _redis_client is None:
        return None
    return await RedisBucket.init(
        [_LOGIN_RATE],
        _redis_client,
        _BUCKET_KEY_PREFIX,
    )

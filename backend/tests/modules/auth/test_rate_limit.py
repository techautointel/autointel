"""T12 — Rate-limit integration test with fakeredis (REQ-11).

Exercises the ``/api/v1/auth/login`` route through a fakeredis-backed
rate-limit dependency override. Covers all four T12 acceptance criteria:

1. fakeredis substitutes the production Redis client — no real Redis
   needed, no network calls, no ``SCRIPT LOAD`` issued.
2. 5 rapid login POSTs from ``X-Forwarded-For: 10.0.0.1`` return 400
   (invalid creds). The 6th returns 429 with a ``Retry-After`` header.
3. A single attempt from ``X-Forwarded-For: 10.0.0.2`` succeeds/fails
   normally — the 10.0.0.1 counter is isolated per-IP.
4. Post-test, the fakeredis keyspace contains at least one key matching
   ``ratelimit:*`` (shared-counter verification).

See the sibling ``conftest.py`` docstring for the design rationale
(why we override the dependency rather than the ``pyrate_limiter``
bucket — fakeredis doesn't implement ``SCRIPT LOAD``, which
``pyrate_limiter.RedisBucket.init`` requires).

Boundary: touches only ``tests/modules/auth/test_rate_limit.py`` and
``tests/modules/auth/conftest.py``. ``rate_limit.py`` is NOT modified
(T08 already wired it; T09 already bound it to ``/auth/login``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

# Load-bearing: module-scope import registers User on Base.metadata
# before async_test_engine runs create_all. Same pattern as T11.
from app.modules.auth.models import User

if TYPE_CHECKING:
    import fakeredis.aioredis
    from sqlalchemy.ext.asyncio import AsyncSession

_API = "/api/v1/auth"
_TEST_EMAIL = "rate-limit-user@example.com"
_TEST_PASSWORD = "Rl-T12-S3cret!"
_WRONG_PASSWORD = "not-the-right-one"
_IP_A = "10.0.0.1"
_IP_B = "10.0.0.2"


async def _seed_user(session: AsyncSession, *, email: str, password: str) -> User:
    """Seed a User directly via UserManager.create — no CLI, no CliRunner.

    Same pattern as T11's ``_seed_user``. Commits so the user survives
    across HTTP requests that open NEW sessions via ``get_db``.
    """
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=email, password=password))
    await session.commit()
    return user


@pytest_asyncio.fixture
async def http_client(
    async_db_session: AsyncSession,
    fakeredis_rate_limiter: fakeredis.aioredis.FakeRedis,  # noqa: ARG001 — installs dep override
):
    """httpx.AsyncClient wired to the app + test DB + fakeredis rate limiter.

    The ``fakeredis_rate_limiter`` fixture parameter is unused in the
    function body — its purpose is to install the
    ``login_rate_limiter`` dependency override for the duration of the
    test (see ``conftest.py``). Tests that need to INSPECT the
    fakeredis keyspace accept the fixture explicitly.
    """
    from app.core.db import get_db
    from app.main import app

    async def _override_get_db():
        yield async_db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            yield client
    finally:
        # Only clear the get_db override; the conftest fixture owns
        # tearing down the rate-limiter override so later tests don't
        # inherit it.
        app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# T12 criterion 2 + 4: 5 bad-cred attempts ok, 6th returns 429 w/ Retry-After
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sixth_login_from_same_ip_returns_429_with_retry_after(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    fakeredis_rate_limiter: fakeredis.aioredis.FakeRedis,
) -> None:
    """REQ-11: 5 rapid login POSTs from the same IP ok; 6th is 429.

    Uses invalid credentials so the first 5 return 400 (bad creds) —
    the rate limit applies regardless of credential validity (REQ-11
    is about the POST count, not the outcome). The 6th call MUST
    return 429 with a ``Retry-After`` header (T12 criterion 2 +
    acceptance wording: "429 with a ``Retry-After`` header").

    Also validates T12 criterion 4: post-test the fakeredis keyspace
    contains a key matching ``ratelimit:*``.
    """
    # Seed a user so the "wrong password" path is reachable (not used
    # but keeps the test surface realistic — the bad-creds response is
    # 400 either way per REQ-4, and the limiter fires before the 400
    # is returned on the 6th attempt).
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    headers = {"X-Forwarded-For": _IP_A}
    bad_payload = {"username": _TEST_EMAIL, "password": _WRONG_PASSWORD}

    # First 5 — each should return 400 (invalid credentials).
    for attempt in range(_LIMIT := 5):
        r = await http_client.post(f"{_API}/login", data=bad_payload, headers=headers)
        assert r.status_code == 400, (
            f"attempt {attempt + 1}: expected 400 (bad creds), got "
            f"{r.status_code}: {r.text!r}"
        )

    # 6th — limiter fires first; 429 with Retry-After header.
    r6 = await http_client.post(f"{_API}/login", data=bad_payload, headers=headers)
    assert r6.status_code == 429, (
        f"6th attempt must be 429, got {r6.status_code}: {r6.text!r}"
    )
    retry_after = r6.headers.get("retry-after") or r6.headers.get("Retry-After")
    assert retry_after is not None, (
        "429 response must include a Retry-After header (REQ-11 acceptance)"
    )
    # Retry-After should be a positive integer (seconds). Spec doesn't
    # pin the exact value; assert it's parseable and > 0.
    assert int(retry_after) > 0

    # T12 criterion 4: fakeredis keyspace has at least one ratelimit:* key.
    keys = await fakeredis_rate_limiter.keys("ratelimit:*")
    assert len(keys) >= 1, (
        f"expected at least one ratelimit:* key in fakeredis, got {keys!r}"
    )


# ---------------------------------------------------------------------------
# T12 criterion 3: IP isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_different_ip_is_isolated_from_exhausted_counter(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    fakeredis_rate_limiter: fakeredis.aioredis.FakeRedis,  # noqa: ARG001
) -> None:
    """REQ-11 isolation: IP-A's exhausted counter doesn't affect IP-B.

    Exhaust IP-A's budget (5 ok + 1 at 429). Then make a single call
    from IP-B; it must receive a normal response (400 for bad creds)
    rather than being captured by IP-A's 429.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    bad_payload = {"username": _TEST_EMAIL, "password": _WRONG_PASSWORD}

    # Exhaust IP-A.
    for _ in range(5):
        r = await http_client.post(
            f"{_API}/login", data=bad_payload, headers={"X-Forwarded-For": _IP_A}
        )
        assert r.status_code == 400
    r_limited = await http_client.post(
        f"{_API}/login", data=bad_payload, headers={"X-Forwarded-For": _IP_A}
    )
    assert r_limited.status_code == 429, (
        f"IP-A's 6th attempt must be 429, got {r_limited.status_code}"
    )

    # IP-B makes a single attempt — MUST NOT see 429. Invalid creds so
    # the expected response is 400.
    r_b = await http_client.post(
        f"{_API}/login", data=bad_payload, headers={"X-Forwarded-For": _IP_B}
    )
    assert r_b.status_code == 400, (
        f"IP-B must be isolated from IP-A's counter; got {r_b.status_code}: {r_b.text!r}"
    )


# ---------------------------------------------------------------------------
# T12 criterion 1: no real Redis connection issued
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fakeredis_backed_limiter_issues_no_real_redis_calls(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    fakeredis_rate_limiter: fakeredis.aioredis.FakeRedis,  # noqa: ARG001
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-11 + T12 criterion 1: no ``redis.asyncio.Redis.from_url`` calls.

    Spies on ``redis.asyncio.Redis.from_url`` for the duration of a
    handful of login requests. The fakeredis-backed dependency override
    never calls ``from_url`` (it uses the pre-built FakeRedis instance
    directly), and ``ASGITransport`` doesn't fire the FastAPI lifespan
    hook so ``init_rate_limiter`` never runs either. Any non-zero call
    count indicates a regression that would require a real Redis.
    """
    import redis.asyncio as redis_asyncio

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    calls: list[object] = []
    original = redis_asyncio.Redis.from_url

    def _spy(*args: object, **kwargs: object):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(redis_asyncio.Redis, "from_url", _spy)

    # A couple of login attempts — enough to touch the limiter a few
    # times without exhausting the budget.
    for _ in range(3):
        await http_client.post(
            f"{_API}/login",
            data={"username": _TEST_EMAIL, "password": _WRONG_PASSWORD},
            headers={"X-Forwarded-For": _IP_A},
        )

    assert calls == [], (
        f"rate-limited login flow must not call Redis.from_url — "
        f"{len(calls)} unexpected call(s): {calls!r}"
    )

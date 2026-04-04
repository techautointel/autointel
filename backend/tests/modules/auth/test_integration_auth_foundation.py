"""T14 — End-to-end integration test covering all 17 REQs of auth-foundation.

Single-file summary check that every acceptance criterion in ``spec.md`` has a
live exercising assertion here. The per-REQ tests in T04-T13 remain the
primary gates; this file guards against regressions across the whole feature
boundary by hitting each REQ with one focused test.

One test per REQ (17 tests total). Naming convention: ``test_req_NN_<topic>``.
Reuses the T11/T12/T13 wiring patterns verbatim:

* ``httpx.AsyncClient(transport=ASGITransport(app=app))`` — lifespan events
  do NOT fire, so ``init_rate_limiter`` never opens Redis (REQ-10's
  Redis-isolation clause is inherited).
* ``app.dependency_overrides[get_db]`` routes request-scoped sessions through
  the test ``async_db_session``.
* ``app.dependency_overrides[login_rate_limiter]`` no-op so the in-memory
  pyrate_limiter bucket does NOT pollute across tests; the REQ-11 test
  installs a fakeredis-backed override via the shared ``conftest.py``
  fixture.
* Module-scope ``User`` / ``SessionToken`` import — per the T05 precedent,
  registers tables on ``Base.metadata`` before ``async_test_engine`` runs
  ``create_all``.

Boundary: touches only this file. If ruff flags any pre-existing issue
outside this file, it is surfaced to the orchestrator rather than fixed.
"""

from __future__ import annotations

import importlib
import io
import logging
import re
import sys
import tokenize
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import fakeredis.aioredis
import pytest
import pytest_asyncio
from fastapi import HTTPException, Request
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from starlette.status import HTTP_429_TOO_MANY_REQUESTS
from typer.testing import CliRunner

# Load-bearing module-scope model imports so Base.metadata is populated
# before async_test_engine runs create_all (T05 precedent).
from app.modules.auth.models import SessionToken, User

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from sqlalchemy.ext.asyncio import AsyncSession


_API = "/api/v1/auth"
_USERS_ME = "/api/v1/users/me"
_BASE_URL = "http://testserver"
_TEST_EMAIL = "t14-integration@example.com"
_TEST_PASSWORD = "T14-End-2-End-Sentinel"
_WRONG_PASSWORD = "T14-Wrong-Not-Right"
_UNKNOWN_EMAIL = "t14-ghost@example.com"


# ---------------------------------------------------------------------------
# Shared helpers — mirror the T11 / T13 wiring
# ---------------------------------------------------------------------------


async def _seed_user(
    session: AsyncSession,
    *,
    email: str = _TEST_EMAIL,
    password: str = _TEST_PASSWORD,
) -> User:
    """Seed a user via ``UserManager.create`` — the same path the CLI uses."""
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=email, password=password))
    await session.commit()
    return user


def _install_overrides(session: AsyncSession) -> None:
    """Install get_db + login_rate_limiter overrides on the live app."""
    from app.core.db import get_db
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter

    async def _override_get_db():
        yield session

    async def _noop_rate_limit() -> None:
        return None

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[login_rate_limiter] = _noop_rate_limit


@pytest_asyncio.fixture
async def http_client(async_db_session: AsyncSession):
    """httpx.AsyncClient bound to the app + overrides for this test file."""
    from app.main import app

    _install_overrides(async_db_session)
    client = AsyncClient(transport=ASGITransport(app=app), base_url=_BASE_URL)
    try:
        yield client
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# REQ-1: User model round-trip (six fields)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req_01_user_model_round_trips_six_fields(
    async_db_session: AsyncSession,
) -> None:
    """REQ-1: insert + SELECT a User row and round-trip all six fields.

    Also asserts the unique constraint on ``email`` (duplicate raises
    ``IntegrityError``) — covers both REQ-1 acceptance bullets.
    """
    user_id = uuid4()
    row = User(
        id=user_id,
        email="req1@example.com",
        hashed_password="not-a-real-hash",
        is_active=True,
        is_superuser=False,
    )
    async_db_session.add(row)
    await async_db_session.flush()

    fetched = (
        await async_db_session.execute(select(User).where(User.id == user_id))
    ).scalar_one()
    assert isinstance(fetched.id, UUID)
    assert fetched.email == "req1@example.com"
    assert fetched.hashed_password == "not-a-real-hash"
    assert fetched.is_active is True
    assert fetched.is_superuser is False
    assert isinstance(fetched.created_at, datetime)

    # Unique-constraint guard.
    async_db_session.add(
        User(
            id=uuid4(),
            email="req1@example.com",
            hashed_password="h",
            is_active=True,
            is_superuser=False,
        )
    )
    with pytest.raises(IntegrityError):
        await async_db_session.flush()
    await async_db_session.rollback()


# ---------------------------------------------------------------------------
# REQ-2: UserRead excludes hashed_password (schema + OpenAPI)
# ---------------------------------------------------------------------------


def test_req_02_user_read_excludes_hashed_password_everywhere() -> None:
    """REQ-2: ``UserRead.model_fields`` and the OpenAPI schema both omit
    ``hashed_password`` on any response that serializes a user."""
    from app.main import app
    from app.modules.auth.schemas import UserRead

    assert "hashed_password" not in UserRead.model_fields

    openapi = app.openapi()
    users_me = openapi.get("paths", {}).get("/api/v1/users/me", {}).get("get")
    assert users_me is not None, "/users/me GET op must be present in OpenAPI"
    # The referenced response schema must not include hashed_password.
    # Walk the full components map; user-shaped schemas must not expose it.
    components = openapi.get("components", {}).get("schemas", {})
    for schema_name, schema in components.items():
        if "user" not in schema_name.lower():
            continue
        props = schema.get("properties", {})
        assert "hashed_password" not in props, (
            f"OpenAPI schema {schema_name!r} leaks hashed_password"
        )


# ---------------------------------------------------------------------------
# REQ-3: login → Set-Cookie attrs (HttpOnly, SameSite=Lax, Max-Age=604800)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req_03_login_sets_httponly_samesite_cookie(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3: POST /auth/login sets autointel_session cookie with
    HttpOnly + SameSite=Lax + Max-Age=604800."""
    await _seed_user(async_db_session)
    response = await http_client.post(
        f"{_API}/login",
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )
    assert 200 <= response.status_code < 300
    cookie = response.headers.get("set-cookie", "").lower()
    assert "autointel_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=604800" in cookie


# ---------------------------------------------------------------------------
# REQ-4: unknown email vs wrong password → identical 400 body, no cookie
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req_04_bad_credentials_return_identical_400_no_cookie(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: unknown-email vs wrong-password → byte-identical 400, no
    Set-Cookie — no side-channel reveals user existence."""
    await _seed_user(async_db_session)

    r_unknown = await http_client.post(
        f"{_API}/login",
        data={"username": _UNKNOWN_EMAIL, "password": _WRONG_PASSWORD},
    )
    r_wrong = await http_client.post(
        f"{_API}/login",
        data={"username": _TEST_EMAIL, "password": _WRONG_PASSWORD},
    )
    assert r_unknown.status_code == 400
    assert r_wrong.status_code == 400
    assert "set-cookie" not in {k.lower() for k in r_unknown.headers}
    assert "set-cookie" not in {k.lower() for k in r_wrong.headers}
    assert r_unknown.content == r_wrong.content


# ---------------------------------------------------------------------------
# REQ-5: logout clears cookie + deletes session_tokens row
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req_05_logout_clears_cookie_and_deletes_session_token(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5: logout clears the cookie (empty value + past expires OR
    Max-Age=0) and deletes the session_tokens row."""
    user = await _seed_user(async_db_session)
    user_id = user.id  # cache BEFORE login; see T11 note re commit() expiry.

    login = await http_client.post(
        f"{_API}/login",
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )
    assert 200 <= login.status_code < 300

    async_db_session.expire_all()
    row = (
        await async_db_session.execute(
            select(SessionToken).where(SessionToken.user_id == user_id)
        )
    ).scalar_one()
    assert row is not None

    logout = await http_client.post(f"{_API}/logout")
    assert 200 <= logout.status_code < 300
    set_cookie = logout.headers.get("set-cookie", "")
    lowered = set_cookie.lower()
    assert "autointel_session=" in set_cookie
    assert "max-age=0" in lowered or _has_past_expires(set_cookie)

    async_db_session.expire_all()
    post = await async_db_session.execute(
        select(SessionToken).where(SessionToken.user_id == user_id)
    )
    assert post.scalars().first() is None


def _has_past_expires(set_cookie: str) -> bool:
    """True if the Set-Cookie header carries an ``expires=`` attr in the past."""
    from email.utils import parsedate_to_datetime

    for raw in set_cookie.split(";"):
        part = raw.strip()
        key, _, value = part.partition("=")
        if key.lower() != "expires" or not value:
            continue
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return False
        if parsed is None:
            return False
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed < datetime.now(tz=UTC)
    return False


# ---------------------------------------------------------------------------
# REQ-6: logout without cookie → 401
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req_06_logout_without_cookie_returns_401(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: POST /auth/logout with no cookie → 401; session_tokens untouched."""
    before = await async_db_session.execute(select(SessionToken))
    assert before.scalars().first() is None

    response = await http_client.post(f"{_API}/logout")
    assert response.status_code == 401

    async_db_session.expire_all()
    after = await async_db_session.execute(select(SessionToken))
    assert after.scalars().first() is None


# ---------------------------------------------------------------------------
# REQ-7: /users/me with valid cookie → 200 + UserRead payload
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req_07_users_me_with_valid_cookie_returns_user_read(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7: /users/me with valid cookie → 200 with email + id payload."""
    user = await _seed_user(async_db_session)

    login = await http_client.post(
        f"{_API}/login",
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )
    assert 200 <= login.status_code < 300

    response = await http_client.get(_USERS_ME)
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == _TEST_EMAIL
    assert body["id"] == str(user.id)
    assert "hashed_password" not in body
    assert "hashed_password" not in response.text


# ---------------------------------------------------------------------------
# REQ-8: /users/me without cookie → 401
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req_08_users_me_without_cookie_returns_401(
    http_client: AsyncClient,
) -> None:
    """REQ-8: /users/me without any cookie → 401."""
    response = await http_client.get(_USERS_ME)
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# REQ-9: AUTH_SESSION_SECRET unset → fail-fast raise at Settings()
# ---------------------------------------------------------------------------


def test_req_09_missing_auth_session_secret_fails_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-9: AUTH_SESSION_SECRET unset at boot → MissingRequiredSecretError."""
    if "app.core.config" in sys.modules:
        sys.modules["app.core.config"]._resolve_all_secrets.cache_clear()
        sys.modules.pop("app.core.config", None)
    monkeypatch.delenv("AUTH_SESSION_SECRET", raising=False)

    from app.core.secrets import MissingRequiredSecretError

    with pytest.raises(MissingRequiredSecretError) as excinfo:
        importlib.import_module("app.core.config")
    assert "AUTH_SESSION_SECRET" in str(excinfo.value)


# ---------------------------------------------------------------------------
# REQ-10: session_tokens row post-login + Max-Age=604800 + zero Redis calls
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req_10_session_token_row_exists_and_redis_untouched(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-10: post-login session_tokens row w/ created_at ≈ now;
    cookie Max-Age=604800; zero Redis.from_url calls during login flow."""
    import redis.asyncio as redis_asyncio

    from app.main import app

    calls: list[object] = []
    original = redis_asyncio.Redis.from_url

    def _spy(*args: object, **kwargs: object):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(redis_asyncio.Redis, "from_url", _spy)

    user = await _seed_user(async_db_session)
    user_id = user.id

    _install_overrides(async_db_session)
    now_utc = datetime.now(tz=UTC)
    async with AsyncClient(transport=ASGITransport(app=app), base_url=_BASE_URL) as c:
        login = await c.post(
            f"{_API}/login",
            data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
        )
    app.dependency_overrides.clear()
    assert 200 <= login.status_code < 300
    assert "max-age=604800" in login.headers.get("set-cookie", "").lower()

    async_db_session.expire_all()
    row = (
        await async_db_session.execute(
            select(SessionToken).where(SessionToken.user_id == user_id)
        )
    ).scalar_one()
    created = row.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    assert abs((created - now_utc).total_seconds()) < 60
    # Derived expires_at = created_at + 7d; same tolerance.
    derived = created + timedelta(seconds=604800)
    expected = now_utc + timedelta(seconds=604800)
    assert abs((derived - expected).total_seconds()) < 60

    # REQ-10 Redis isolation: zero Redis.from_url calls during login.
    assert calls == [], (
        f"login must not open a Redis client; got {len(calls)} call(s): {calls!r}"
    )


# ---------------------------------------------------------------------------
# REQ-11: 6th login in 60s from same IP → 429; isolation + ratelimit:* key
# ---------------------------------------------------------------------------


def _extract_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "127.0.0.1"


def _make_fake_limiter_dep(redis: fakeredis.aioredis.FakeRedis):
    """ZSET-backed sliding window limiter — mirrors the shared conftest fixture."""
    import time as _time

    async def _dep(request: Request) -> None:
        ip = _extract_ip(request)
        key = f"ratelimit:login:{ip}"
        now = _time.monotonic()
        await redis.zremrangebyscore(key, 0, now - 60)
        await redis.zadd(key, {f"{now}:{id(request)}": now})
        await redis.expire(key, 120)
        count = await redis.zcard(key)
        if count > 5:
            oldest = await redis.zrange(key, 0, 0, withscores=True)
            retry = 60
            if oldest:
                _, oldest_score = oldest[0]
                retry = max(1, int((oldest_score + 60) - now))
            raise HTTPException(
                status_code=HTTP_429_TOO_MANY_REQUESTS,
                detail="Too Many Requests",
                headers={"Retry-After": str(retry)},
            )

    return _dep


@pytest.mark.asyncio
async def test_req_11_sixth_login_is_rate_limited_with_ip_isolation(
    async_db_session: AsyncSession,
) -> None:
    """REQ-11: 6th login from same IP → 429 w/ Retry-After; different IP
    isolated; at least one ratelimit:* key present."""
    from app.core.db import get_db
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter

    redis = fakeredis.aioredis.FakeRedis()
    override = _make_fake_limiter_dep(redis)

    async def _override_get_db():
        yield async_db_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[login_rate_limiter] = override
    try:
        await _seed_user(async_db_session)
        bad = {"username": _TEST_EMAIL, "password": _WRONG_PASSWORD}
        ip_a = {"X-Forwarded-For": "10.0.0.11"}
        ip_b = {"X-Forwarded-For": "10.0.0.12"}

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url=_BASE_URL
        ) as client:
            for _ in range(5):
                r = await client.post(f"{_API}/login", data=bad, headers=ip_a)
                assert r.status_code == 400
            r6 = await client.post(f"{_API}/login", data=bad, headers=ip_a)
            assert r6.status_code == 429
            retry_after = r6.headers.get("retry-after") or r6.headers.get("Retry-After")
            assert retry_after is not None
            assert int(retry_after) > 0

            # IP-B isolation: still works normally (returns 400 for bad creds).
            r_b = await client.post(f"{_API}/login", data=bad, headers=ip_b)
            assert r_b.status_code == 400

        keys = await redis.keys("ratelimit:*")
        assert len(keys) >= 1
    finally:
        app.dependency_overrides.clear()
        await redis.aclose()


# ---------------------------------------------------------------------------
# REQ-12: CLI happy path — creates a superuser
# REQ-13: CLI idempotent on duplicate email
# REQ-14: CLI missing password exits non-zero + creates no user
# ---------------------------------------------------------------------------


def _session_factory_for(session: AsyncSession):
    """Return an async-context-manager factory yielding the test session."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _factory() -> AsyncGenerator[AsyncSession, None]:
        yield session

    return _factory


@pytest.mark.asyncio
async def test_req_12_cli_create_user_happy_path(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-12: CLI create-user --superuser with env-sourced password → one
    bcrypt-verifying superuser row; password never leaks to argv/stdout."""
    monkeypatch.setenv("AUTH_ADMIN_SEED_PASSWORD", _TEST_PASSWORD)
    sys.modules.pop("app.modules.auth.cli", None)
    cli_module = importlib.import_module("app.modules.auth.cli")

    try:
        runner = CliRunner(mix_stderr=False)
    except TypeError:  # pragma: no cover
        runner = CliRunner()

    email = "t14-cli-happy@example.com"
    cli_module._SESSION_FACTORY = _session_factory_for(async_db_session)
    try:
        result = runner.invoke(
            cli_module.app, ["create-user", "--email", email, "--superuser"]
        )
    finally:
        cli_module._SESSION_FACTORY = None

    assert result.exit_code == 0, result.output
    assert _TEST_PASSWORD not in result.stdout
    assert _TEST_PASSWORD not in (result.stderr or "")

    user = (
        await async_db_session.execute(select(User).where(User.email == email))
    ).scalar_one()
    assert user.is_superuser is True
    assert user.is_active is True
    assert user.hashed_password != _TEST_PASSWORD


@pytest.mark.asyncio
async def test_req_13_cli_create_user_is_idempotent(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-13: two back-to-back invocations → one row, both succeed, and
    the second emits auth.user_seed_skipped.

    Invokes ``_create_user_async`` directly (pytest-asyncio loop shared)
    — the CliRunner path is covered by REQ-12; here we assert the
    idempotent skip observable behaviour (T10-pattern)."""
    monkeypatch.setenv("AUTH_ADMIN_SEED_PASSWORD", _TEST_PASSWORD)
    sys.modules.pop("app.modules.auth.cli", None)
    cli_module = importlib.import_module("app.modules.auth.cli")
    cli_module._SESSION_FACTORY = _session_factory_for(async_db_session)
    try:
        email = "t14-cli-idempotent@example.com"
        first = await cli_module._create_user_async(
            email=email, password=_TEST_PASSWORD, superuser=True
        )
        assert first is True

        caplog.clear()
        with caplog.at_level(logging.INFO, logger="app"):
            second = await cli_module._create_user_async(
                email=email, password=_TEST_PASSWORD, superuser=True
            )
        assert second is False
        skipped = [
            r
            for r in caplog.records
            if getattr(r, "event", None) == "auth.user_seed_skipped"
        ]
        assert skipped

        rows = (
            (await async_db_session.execute(select(User).where(User.email == email)))
            .scalars()
            .all()
        )
        assert len(rows) == 1
    finally:
        cli_module._SESSION_FACTORY = None


@pytest.mark.asyncio
async def test_req_14_cli_missing_password_exits_nonzero_and_no_row(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-14: AUTH_ADMIN_SEED_PASSWORD unset → non-zero exit + zero rows."""
    monkeypatch.delenv("AUTH_ADMIN_SEED_PASSWORD", raising=False)
    sys.modules.pop("app.modules.auth.cli", None)
    cli_module = importlib.import_module("app.modules.auth.cli")

    try:
        runner = CliRunner(mix_stderr=False)
    except TypeError:  # pragma: no cover
        runner = CliRunner()

    email = "t14-cli-missing@example.com"
    cli_module._SESSION_FACTORY = _session_factory_for(async_db_session)
    try:
        result = runner.invoke(
            cli_module.app, ["create-user", "--email", email, "--superuser"]
        )
    finally:
        cli_module._SESSION_FACTORY = None

    assert result.exit_code != 0
    combined = f"{result.stdout}\n{result.stderr or ''}"
    assert "AUTH_ADMIN_SEED_PASSWORD is required" in combined

    rows = (
        (await async_db_session.execute(select(User).where(User.email == email)))
        .scalars()
        .all()
    )
    assert rows == []


# ---------------------------------------------------------------------------
# REQ-15: bcrypt default rounds = 12; env override → 10
# ---------------------------------------------------------------------------


def test_req_15_password_hasher_defaults_to_bcrypt_rounds_12_and_honors_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-15: bcrypt default_rounds=12 unset; =10 under env override."""
    # Default.
    monkeypatch.delenv("AUTH_BCRYPT_ROUNDS", raising=False)
    sys.modules.pop("app.core.config", None)
    sys.modules.pop("app.modules.auth.password", None)
    cfg = importlib.import_module("app.core.config")
    cfg._resolve_all_secrets.cache_clear()
    password_module = importlib.import_module("app.modules.auth.password")
    hasher = password_module.get_password_hasher()
    assert hasher.schemes() == ("bcrypt",)
    assert hasher.default_rounds == 12

    # Override.
    monkeypatch.setenv("AUTH_BCRYPT_ROUNDS", "10")
    sys.modules.pop("app.core.config", None)
    sys.modules.pop("app.modules.auth.password", None)
    cfg = importlib.import_module("app.core.config")
    cfg._resolve_all_secrets.cache_clear()
    password_module = importlib.import_module("app.modules.auth.password")
    hasher_override = password_module.get_password_hasher()
    assert hasher_override.default_rounds == 10


# ---------------------------------------------------------------------------
# REQ-16: ENV=local still enforces auth; no bypass patterns in source
# ---------------------------------------------------------------------------


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "app" / "modules" / "auth").is_dir():
            return candidate
    raise RuntimeError(f"cannot locate backend/ root from {here}")


def _strip_comments_and_docstrings(source: str) -> str:
    """Blank out COMMENT + STRING tokens for a clean bypass grep."""
    result: list[list[str]] = [list(line) for line in source.splitlines()]
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except tokenize.TokenizeError:
        return source
    for tok in tokens:
        if tok.type not in (tokenize.COMMENT, tokenize.STRING):
            continue
        start_row, start_col = tok.start
        end_row, end_col = tok.end
        for row in range(start_row - 1, end_row):
            if row >= len(result):
                continue
            line = result[row]
            col_start = start_col if row == start_row - 1 else 0
            col_end = end_col if row == end_row - 1 else len(line)
            for col in range(col_start, min(col_end, len(line))):
                if line[col] != "\n":
                    line[col] = " "
    return "\n".join("".join(line) for line in result)


_CONFIG_READ_WHITELIST: tuple[tuple[str, str], ...] = (
    ("app/core/config.py", 'self.ENVIRONMENT == "local"'),
)


def _whitelisted(path: Path, line: str) -> bool:
    posix = path.as_posix()
    return any(
        posix.endswith(suffix) and needle in line
        for suffix, needle in _CONFIG_READ_WHITELIST
    )


@pytest.mark.asyncio
async def test_req_16_local_env_enforces_auth_and_no_bypass_patterns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-16: ENVIRONMENT=local → /users/me w/o cookie still 401; source
    grep finds zero auth-bypass patterns in auth module + config."""
    live_settings = sys.modules["app.core.config"].settings
    monkeypatch.setattr(live_settings, "ENVIRONMENT", "local", raising=False)
    from app.main import app

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url=_BASE_URL
    ) as client:
        response = await client.get(_USERS_ME)
    assert response.status_code == 401

    # Source-level grep — no forbidden bypass pattern anywhere in auth
    # module + app/core/config.py.
    patterns: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("env-eq-local", re.compile(r"""ENVIRONMENT\s*==\s*["']local["']""")),
        ("env-early-return", re.compile(r"if\s+settings\.ENVIRONMENT.*:\s*return")),
        ("debug-and", re.compile(r"DEBUG\s+and\s+")),
        ("bypass-comment", re.compile(r"#.*bypass", re.IGNORECASE)),
    )
    backend = _repo_root()
    files = [
        *sorted((backend / "app" / "modules" / "auth").rglob("*.py")),
        backend / "app" / "core" / "config.py",
    ]

    for name, pattern in patterns:
        hits: list[tuple[Path, int, str]] = []
        for path in files:
            original = path.read_text(encoding="utf-8")
            stripped = _strip_comments_and_docstrings(original)
            for lineno, line in enumerate(stripped.splitlines(), start=1):
                if not pattern.search(line):
                    continue
                original_lines = original.splitlines()
                original_line = (
                    original_lines[lineno - 1] if lineno - 1 < len(original_lines) else ""
                )
                if _whitelisted(path, original_line):
                    continue
                hits.append((path, lineno, original_line.rstrip()))
        assert not hits, f"REQ-16 forbidden pattern {name!r} matched:\n" + "\n".join(
            f"  {p}:{n}: {line}" for p, n, line in hits
        )


# ---------------------------------------------------------------------------
# REQ-17: auth.user_registered + auth.user_logged_in events; no PII leaks
# ---------------------------------------------------------------------------


def _record_contains(record: logging.LogRecord, needle: str) -> bool:
    if needle in record.getMessage():
        return True
    if isinstance(record.msg, str) and needle in record.msg:
        return True
    for value in record.__dict__.values():
        if isinstance(value, str) and needle in value:
            return True
        if isinstance(value, (dict, list, tuple)) and needle in repr(value):
            return True
    return False


@pytest.mark.asyncio
async def test_req_17_emits_registered_and_logged_in_events_without_pii(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-17: registration + login emit events with user_id; no raw
    password or cookie value appears in any captured record."""
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="app"):
        user = await _seed_user(async_db_session)
        user_id = str(user.id)

        login = await http_client.post(
            f"{_API}/login",
            data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
        )
        assert 200 <= login.status_code < 300
        cookie = http_client.cookies.get("autointel_session")
        assert cookie

        me = await http_client.get(_USERS_ME)
        assert me.status_code == 200

    registered = [
        r for r in caplog.records if getattr(r, "event", None) == "auth.user_registered"
    ]
    logged_in = [
        r for r in caplog.records if getattr(r, "event", None) == "auth.user_logged_in"
    ]
    assert registered
    assert logged_in
    assert getattr(registered[0], "user_id", None) == user_id
    assert getattr(logged_in[0], "user_id", None) == user_id

    for record in caplog.records:
        assert not _record_contains(record, _TEST_PASSWORD), (
            f"password leaked in {record.name}/{record.levelname}: "
            f"{record.getMessage()!r}"
        )
        assert not _record_contains(record, cookie), (
            f"cookie value leaked in {record.name}/{record.levelname}: "
            f"{record.getMessage()!r}"
        )

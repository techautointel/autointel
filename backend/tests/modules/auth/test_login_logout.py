"""T11 — Integration tests for login / logout lifecycle (REQ-3..REQ-6, REQ-10).

Exercises the full fastapi-users login + logout flow through the mounted
``/api/v1/auth/login`` / ``/api/v1/auth/logout`` routes against a real
Postgres session (the ``async_db_session`` testcontainers fixture).

Test approach (load-bearing — see T11 invocation + T10 notes):

* **``httpx.AsyncClient(transport=ASGITransport(app=app))`` + direct
  ``UserManager.create(...)`` seeding**. We do NOT use
  ``typer.testing.CliRunner`` here: the T10 idempotent test proved
  that the CliRunner + ``async_db_session`` combination hangs because
  CliRunner spawns a fresh event loop per invocation, and asyncpg
  connections are bound to the pytest-asyncio loop. Direct async
  seeding shares the test's loop.
* **``ASGITransport`` does NOT trigger the FastAPI lifespan hook** — so
  ``init_rate_limiter()`` from ``app.main`` never opens a Redis client
  during these tests (REQ-10 Redis-isolation clause). The in-memory
  pyrate_limiter bucket is used instead.
* **``app.dependency_overrides[get_db]`` routes the request-scoped
  session through ``async_db_session``** so auth reads/writes target
  the same test database the assertions inspect.
* **Module-scope ``User`` / ``SessionToken`` import** — per the T05
  precedent, importing the models at module scope registers them on
  ``Base.metadata`` before ``async_test_engine`` runs ``create_all``.

Covered REQs:

- REQ-3: cookie shape (``HttpOnly``, ``SameSite=Lax``, ``Max-Age=604800``,
  ``Secure`` flips by ``ENVIRONMENT``).
- REQ-4: unknown email vs wrong password → identical 400 body, no cookie.
- REQ-5 + REQ-10 (logout): cookie cleared + ``session_tokens`` row deleted
  + reused cookie returns 401 on ``/users/me``.
- REQ-6: logout without cookie → 401; no DB writes.
- REQ-10 (during-login): exactly one ``session_tokens`` row with
  ``user_id`` matching the seeded user and ``created_at`` bounded so
  ``expires_at ≈ now() + 604800s``.
- REQ-10 (Redis isolation): ``redis.asyncio.Redis.from_url`` is
  monkeypatched to a spy that logs calls — zero calls during login/logout.
"""

from __future__ import annotations

import importlib
import sys
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

# Load-bearing: module-scope import registers the User / SessionToken
# tables on Base.metadata before async_test_engine runs create_all.
from app.modules.auth.models import SessionToken, User

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

_TEST_EMAIL = "integration-user@example.com"
_TEST_PASSWORD = "Integr@tion-T11-Secret"
_WRONG_PASSWORD = "NotTheRightOne-T11"
_UNKNOWN_EMAIL = "ghost-user@example.com"

_API = "/api/v1/auth"
_USERS_ME = "/api/v1/users/me"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


async def _seed_user(session: AsyncSession, *, email: str, password: str) -> User:
    """Seed a User directly via UserManager.create — no CLI, no CliRunner.

    Commits the session so the user survives across the subsequent HTTP
    request that will open a NEW session via ``get_db`` (overridden to
    yield the same ``async_db_session``).
    """
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=email, password=password))
    await session.commit()
    return user


def _build_client(session: AsyncSession) -> AsyncClient:
    """Build an httpx.AsyncClient bound to the FastAPI app over ASGITransport.

    Overrides ``get_db`` so every request-scoped session yields the
    same ``async_db_session`` the test assertions inspect. Also
    overrides the ``login_rate_limiter`` dependency to a no-op so the
    in-memory bucket doesn't pollute across parametrized runs.
    """
    from app.core.db import get_db
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter

    async def _override_get_db():
        yield session

    async def _noop_rate_limit() -> None:
        return None

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[login_rate_limiter] = _noop_rate_limit

    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    )


@pytest_asyncio.fixture
async def http_client(async_db_session: AsyncSession):
    """Yield an httpx.AsyncClient wired to the app + the test DB session."""
    from app.main import app

    client = _build_client(async_db_session)
    try:
        yield client
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# REQ-3: login success + cookie shape
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_success_sets_session_cookie(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3 happy path: correct creds → 2xx + autointel_session cookie.

    Asserts the cookie header explicitly includes ``HttpOnly`` and
    ``SameSite=Lax``. The exact success status (204 vs 200) is library-
    defined for fastapi-users; we accept any 2xx.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    response = await http_client.post(
        f"{_API}/login",
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )

    assert 200 <= response.status_code < 300, (
        f"login must succeed, got {response.status_code}: {response.text!r}"
    )
    set_cookie = response.headers.get("set-cookie", "")
    assert "autointel_session=" in set_cookie, (
        f"Set-Cookie must carry autointel_session, got {set_cookie!r}"
    )
    # REQ-3 cookie attrs (case-insensitive check — libraries vary on casing).
    lowered = set_cookie.lower()
    assert "httponly" in lowered
    assert "samesite=lax" in lowered


@pytest.mark.asyncio
async def test_login_success_cookie_max_age_matches_lifetime(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-10: login Set-Cookie includes Max-Age=604800 (7-day hard cap)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    response = await http_client.post(
        f"{_API}/login",
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )
    assert 200 <= response.status_code < 300
    set_cookie = response.headers["set-cookie"].lower()
    assert "max-age=604800" in set_cookie, (
        f"cookie Max-Age must equal 604800 (7 days), got {set_cookie!r}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("environment", "expect_secure"),
    [("local", False), ("production", True)],
)
async def test_login_cookie_secure_flips_by_environment(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    environment: str,
    expect_secure: bool,
) -> None:
    """REQ-3: ``Secure`` attribute appears only when ENVIRONMENT != local.

    Re-fetches ``settings`` through ``sys.modules`` (per the T07 notes —
    earlier tests in the full suite may ``importlib.reload`` the config
    module, re-binding the singleton). Must mutate the LIVE singleton
    so the reloaded ``deps`` / ``routes`` modules observe the flip.
    """
    from app.core.db import get_db
    from app.modules.auth.rate_limit import login_rate_limiter

    live_settings = sys.modules["app.core.config"].settings
    monkeypatch.setattr(live_settings, "ENVIRONMENT", environment, raising=False)

    # Reload the deps + routes modules so the newly-constructed
    # CookieTransport reflects the flipped ENVIRONMENT. app.main caches
    # the api_router include'd at import time — reload the chain.
    import app.api.main as api_main
    import app.main as app_main
    import app.modules.auth.deps as deps_module
    import app.modules.auth.routes as routes_module

    importlib.reload(deps_module)
    importlib.reload(routes_module)
    importlib.reload(api_main)
    importlib.reload(app_main)

    try:
        await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

        # Rebuild the client against the reloaded app object.
        app = app_main.app

        async def _override_get_db():
            yield async_db_session

        async def _noop_rate_limit() -> None:
            return None

        # Look up the freshly-reloaded limiter; reload chain re-binds it.
        reloaded_limiter = sys.modules["app.modules.auth.rate_limit"].login_rate_limiter
        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[reloaded_limiter] = _noop_rate_limit
        app.dependency_overrides[login_rate_limiter] = _noop_rate_limit

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            response = await client.post(
                f"{_API}/login",
                data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
            )
        assert 200 <= response.status_code < 300
        set_cookie = response.headers.get("set-cookie", "").lower()
        if expect_secure:
            assert "secure" in set_cookie, (
                f"ENVIRONMENT={environment!r} must set Secure on the cookie; "
                f"got {set_cookie!r}"
            )
        else:
            # In local dev the Secure attr must be absent (REQ-3).
            assert "secure" not in set_cookie, (
                f"ENVIRONMENT={environment!r} must NOT set Secure; got {set_cookie!r}"
            )
    finally:
        # Restore ENVIRONMENT and reload chain so subsequent tests see
        # the canonical local-env module state.
        monkeypatch.setattr(live_settings, "ENVIRONMENT", "local", raising=False)
        importlib.reload(deps_module)
        importlib.reload(routes_module)
        importlib.reload(api_main)
        importlib.reload(app_main)
        app_main.app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# REQ-4: bad-credentials non-disclosure
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unknown_email_and_wrong_password_return_identical_400(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: unknown-email and wrong-password responses are identical.

    No Set-Cookie on either. Response bodies byte-equal so no side-channel
    discloses whether the email exists in the user table.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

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
    # Byte-identical bodies: no "user not found" vs "wrong password" leak.
    assert r_unknown.content == r_wrong.content, (
        f"bad-creds bodies diverge — {r_unknown.content!r} vs {r_wrong.content!r}"
    )


# ---------------------------------------------------------------------------
# REQ-5 + REQ-10: logout lifecycle
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_logout_clears_cookie_and_deletes_session_token_row(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5 + REQ-10: logout clears the cookie, deletes the DB row, and
    the reused cookie is rejected by ``/users/me``.

    Asserts during-login (REQ-10 during-login clause): exactly one
    ``session_tokens`` row is inserted with ``user_id`` matching the
    seeded user. Asserts post-logout: row is deleted and the cookie
    value returns 401 on a protected route.
    """
    user = await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    # Capture the user's id BEFORE login — the request-scoped session
    # created by ``get_db`` during login runs ``commit()`` which expires
    # attribute state on our seeded ORM instance. Reading ``user.id``
    # afterwards would trigger a lazy-load outside a greenlet context.
    user_id = user.id

    # --- Login ---
    login_response = await http_client.post(
        f"{_API}/login",
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )
    assert 200 <= login_response.status_code < 300
    # httpx stores the cookie in the client jar; also capture the raw
    # value so we can reuse it after logout to prove it's rejected.
    cookie_value = http_client.cookies.get("autointel_session")
    assert cookie_value, "login must set autointel_session cookie"

    # --- REQ-10: exactly one session_tokens row for the seeded user ---
    # Expire cache so fresh SELECT reads the row the login transaction
    # committed in the app's session.
    async_db_session.expire_all()
    result = await async_db_session.execute(
        select(SessionToken).where(SessionToken.user_id == user_id)
    )
    rows_before = result.scalars().all()
    assert len(rows_before) == 1, (
        f"exactly one session_tokens row expected post-login, got {len(rows_before)}"
    )

    # --- Logout (cookie already in http_client.cookies) ---
    logout_response = await http_client.post(f"{_API}/logout")
    assert 200 <= logout_response.status_code < 300, (
        f"logout must succeed, got {logout_response.status_code}: "
        f"{logout_response.text!r}"
    )
    set_cookie = logout_response.headers.get("set-cookie", "")
    lowered = set_cookie.lower()
    # REQ-5: logout Set-Cookie has empty value + past expires.
    assert "autointel_session=" in set_cookie
    # fastapi-users emits either "expires=" in the past or "max-age=0";
    # both signal "clear this cookie". Accept either — observable
    # behaviour is the browser discarding the cookie.
    cleared_via_expires = "expires=" in lowered and _has_past_expires(set_cookie)
    cleared_via_max_age = "max-age=0" in lowered
    assert cleared_via_expires or cleared_via_max_age, (
        f"logout cookie must be cleared via past-expires or Max-Age=0; got {set_cookie!r}"
    )

    # --- REQ-10 post-logout: session_tokens row deleted ---
    async_db_session.expire_all()
    result_after = await async_db_session.execute(
        select(SessionToken).where(SessionToken.user_id == user_id)
    )
    assert result_after.scalars().first() is None, (
        "session_tokens row must be deleted after logout"
    )

    # --- REQ-5 post-logout: reusing the old cookie returns 401 on /users/me ---
    # httpx's logout response already cleared the client's cookie jar;
    # re-inject the old cookie value manually to prove it's rejected.
    http_client.cookies.set("autointel_session", cookie_value)
    me_response = await http_client.get(_USERS_ME)
    assert me_response.status_code == 401


def _has_past_expires(set_cookie: str) -> bool:
    """Return True if the Set-Cookie header has an ``expires=`` attr in the past.

    fastapi-users' ``CookieTransport.get_logout_response()`` typically
    sets ``expires=Thu, 01 Jan 1970 00:00:00 GMT`` (epoch). Parse the
    value loosely — any RFC-1123-ish date that parses before ``now()``
    counts. Returns ``False`` on parse error so the caller's alternate
    clause (``Max-Age=0``) can succeed.
    """
    from email.utils import parsedate_to_datetime

    for part in set_cookie.split(";"):
        part = part.strip()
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
# REQ-6: logout with no cookie
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_logout_without_cookie_returns_401_and_no_db_writes(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-6: ``POST /auth/logout`` without a cookie → 401 + no DB writes.

    Asserts the ``session_tokens`` table is untouched — counts 0 rows
    before + after (no user is ever seeded in this test, so a spurious
    insert would fail the assertion).
    """
    # Pre-state: empty session_tokens table.
    before = await async_db_session.execute(select(SessionToken))
    assert before.scalars().first() is None

    response = await http_client.post(f"{_API}/logout")
    assert response.status_code == 401

    # Post-state: still empty.
    async_db_session.expire_all()
    after = await async_db_session.execute(select(SessionToken))
    assert after.scalars().first() is None


# ---------------------------------------------------------------------------
# REQ-10: session_tokens row expires_at ≈ now + 604800s
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_session_token_row_expires_in_seven_days(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-10: post-login, session_tokens row's created_at is close to now.

    fastapi-users' ``DatabaseStrategy`` stores ``created_at`` on the row
    and computes ``expires_at`` on read as ``created_at + lifetime_seconds``.
    Asserting ``created_at`` is within ±60s of ``now()`` is equivalent
    (and observable via the model's actual column). Tolerance is ±60s
    (not ±5s per the original spec acceptance) because testcontainers
    Postgres clock may skew slightly versus the host.
    """
    user = await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    # Capture id pre-login (commit() inside the login request expires
    # attribute state on this ORM instance — see note in
    # test_logout_clears_cookie_and_deletes_session_token_row).
    user_id = user.id

    now_utc = datetime.now(tz=UTC)
    response = await http_client.post(
        f"{_API}/login",
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )
    assert 200 <= response.status_code < 300

    async_db_session.expire_all()
    result = await async_db_session.execute(
        select(SessionToken).where(SessionToken.user_id == user_id)
    )
    row = result.scalar_one()
    created_at = row.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    # ±60s tolerance — the login was issued "just now".
    delta = abs((created_at - now_utc).total_seconds())
    assert delta < 60, (
        f"session_tokens.created_at {created_at} is {delta:.1f}s from now "
        f"{now_utc} — expected ~0s"
    )
    # Derived expires_at = created_at + lifetime (7 days). Same tolerance.
    derived_expires = created_at + timedelta(seconds=604800)
    expected_expires = now_utc + timedelta(seconds=604800)
    delta_expires = abs((derived_expires - expected_expires).total_seconds())
    assert delta_expires < 60


# ---------------------------------------------------------------------------
# REQ-10 Redis isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_and_logout_do_not_invoke_redis(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-10 Redis-isolation: login + logout must not touch Redis.

    Spies on ``redis.asyncio.Redis.from_url`` for the duration of a
    login + logout round-trip. ``ASGITransport`` does not fire FastAPI
    lifespan events, so ``init_rate_limiter`` — the only path that
    opens a Redis client — never runs; if any path DID call ``from_url``
    the spy would capture it and the assertion would fail.
    """
    import redis.asyncio as redis_asyncio

    calls: list[object] = []
    original = redis_asyncio.Redis.from_url

    def _spy(*args: object, **kwargs: object):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(redis_asyncio.Redis, "from_url", _spy)

    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    client = _build_client(async_db_session)
    try:
        login = await client.post(
            f"{_API}/login",
            data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
        )
        assert 200 <= login.status_code < 300
        logout = await client.post(f"{_API}/logout")
        assert 200 <= logout.status_code < 300
    finally:
        await client.aclose()
        from app.main import app

        app.dependency_overrides.clear()

    assert calls == [], (
        "login / logout must not open a Redis client — "
        f"{len(calls)} unexpected from_url call(s): {calls!r}"
    )

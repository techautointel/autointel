"""T11 — Integration tests for the protected ``/users/me`` endpoint (REQ-7, REQ-8).

Exercises the mounted ``GET /api/v1/users/me`` route against a real
Postgres session (the ``async_db_session`` testcontainers fixture) using
``httpx.AsyncClient(transport=ASGITransport(app))`` — no CliRunner, no
subprocess. Seeds users directly via ``UserManager.create``.

Covered REQs:

- **REQ-7**: valid session cookie → 200 + ``UserRead`` payload
  (``email`` + ``id`` match the seeded user; ``hashed_password`` is
  NOT in the response body).
- **REQ-8**: no cookie → 401; tampered cookie → 401.

Implementation notes:

* ``ASGITransport`` does NOT fire the FastAPI lifespan hook, so
  ``init_rate_limiter`` never opens Redis — the same reason T11's
  ``test_login_logout.py`` uses the same wiring.
* ``app.dependency_overrides[get_db]`` routes the request session
  through the test's ``async_db_session`` so auth reads/writes target
  the same DB the assertions inspect. ``login_rate_limiter`` is
  overridden to a no-op so the limiter never impacts this test.
* Module-scope import of ``User`` / ``SessionToken`` — registers the
  tables on ``Base.metadata`` before ``async_test_engine`` runs
  ``create_all`` (T05 precedent).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

# Load-bearing: module-scope model imports register tables on
# Base.metadata before async_test_engine runs create_all.
from app.modules.auth.models import SessionToken, User  # noqa: F401

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

_TEST_EMAIL = "me-user@example.com"
_TEST_PASSWORD = "Users-Me-T11-Secret"
_API_LOGIN = "/api/v1/auth/login"
_USERS_ME = "/api/v1/users/me"


async def _seed_user(session: AsyncSession, *, email: str, password: str) -> User:
    """Seed a user via ``UserManager.create`` (no CLI, no CliRunner)."""
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=email, password=password))
    await session.commit()
    return user


@pytest_asyncio.fixture
async def http_client(async_db_session: AsyncSession):
    """httpx AsyncClient bound to the app + the test DB session."""
    from app.core.db import get_db
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter

    async def _override_get_db():
        yield async_db_session

    async def _noop_rate_limit() -> None:
        return None

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[login_rate_limiter] = _noop_rate_limit

    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    )
    try:
        yield client
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# REQ-7: valid cookie → 200 + UserRead payload
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_users_me_with_valid_cookie_returns_user_read_payload(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-7: valid cookie → 200 with ``email`` + ``id`` matching the seeded user.

    Also asserts ``hashed_password`` is NOT in the response body
    (REQ-2 / REQ-7 defence-in-depth: even if the schema were
    misconfigured, the serialized body must not leak the hash).
    """
    seeded = await _seed_user(
        async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD
    )

    # Log in to obtain the session cookie.
    login = await http_client.post(
        _API_LOGIN, data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD}
    )
    assert 200 <= login.status_code < 300

    # Cookie is in http_client.cookies; httpx sends it automatically.
    response = await http_client.get(_USERS_ME)
    assert response.status_code == 200, (
        f"/users/me must return 200 with valid cookie, got {response.status_code}: "
        f"{response.text!r}"
    )
    payload = response.json()
    assert payload["email"] == _TEST_EMAIL
    assert payload["id"] == str(seeded.id)
    # REQ-2 defence-in-depth: the serialized body must not contain the hash.
    assert "hashed_password" not in payload
    assert "hashed_password" not in response.text


# ---------------------------------------------------------------------------
# REQ-8: missing / tampered cookie → 401
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_users_me_without_cookie_returns_401(
    http_client: AsyncClient,
) -> None:
    """REQ-8: no cookie → 401."""
    response = await http_client.get(_USERS_ME)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_users_me_with_tampered_cookie_returns_401(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-8: mutating one byte of the cookie → 401.

    Logs in, captures the valid cookie, flips one character, and
    asserts the modified cookie is rejected. Uses a character the
    session-token alphabet does not contain (``!``) so the tamper is
    unambiguous and avoids colliding with any other valid token.
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

    login = await http_client.post(
        _API_LOGIN, data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD}
    )
    assert 200 <= login.status_code < 300

    valid = http_client.cookies.get("autointel_session")
    assert valid and len(valid) > 1

    # Flip the first character to a character that is NOT in the
    # fastapi-users token alphabet (urlsafe base64), so we're sure the
    # resulting cookie is invalid rather than accidentally colliding.
    tampered = ("!" if valid[0] != "!" else "@") + valid[1:]
    assert tampered != valid

    http_client.cookies.set("autointel_session", tampered)
    response = await http_client.get(_USERS_ME)
    assert response.status_code == 401

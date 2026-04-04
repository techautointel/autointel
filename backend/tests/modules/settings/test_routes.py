"""REQ-3 / REQ-4 / REQ-5 / REQ-6 route tests for ``/api/v1/settings/me``.

Drives ``GET`` and ``PATCH`` of the settings router via
``httpx.AsyncClient(transport=ASGITransport(app=app))`` against the
``async_db_session`` testcontainers fixture, mirroring the harness used by
``backend/tests/modules/auth/test_login_logout.py`` (T11):

* Seeds users directly via ``UserManager.create`` — avoids ``CliRunner`` +
  asyncpg event-loop deadlocks documented in the auth T10 notes.
* Overrides ``app.core.db.get_db`` so every request-scoped session yields the
  same session the assertions inspect.
* Overrides ``login_rate_limiter`` to a no-op (in-memory bucket would
  otherwise persist across parametrized runs).
* ``ASGITransport`` skips the FastAPI lifespan hook → no Redis open.

Covers REQs:

- REQ-3 happy GET (lazy-provision via API; no ``user_id`` in response).
- REQ-2 lazy provisioning observed via ``SELECT count(*)`` post-GET.
- REQ-4 happy PATCH (full-replace + GET-after-PATCH consistency).
- REQ-4 422 on missing ``settings`` / missing ``version``.
- REQ-4 full-replace observable through the API surface.
- REQ-5 401 on GET / PATCH without cookie + no DB writes.
- REQ-6 OpenAPI surface (``/api/v1/settings/me`` carries both operations,
  tagged ``settings``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

# Module-scope imports register both tables on ``Base.metadata`` before the
# ``async_test_engine`` fixture runs ``create_all``.
from app.modules.auth.models import User
from app.modules.settings.models import UserSettings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

_API = "/api/v1"
_SETTINGS_ME = f"{_API}/settings/me"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "settings-routes-user@example.com"
_TEST_PASSWORD = "Settings-T04-Secret"


# ---------------------------------------------------------------------------
# Shared helpers (mirror auth T11 patterns)
# ---------------------------------------------------------------------------


async def _seed_user(session: AsyncSession, *, email: str, password: str) -> User:
    """Seed a User directly via UserManager.create — no CLI, no CliRunner."""
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=email, password=password))
    await session.commit()
    return user


def _build_client(session: AsyncSession) -> AsyncClient:
    """Build an httpx.AsyncClient bound to the FastAPI app over ASGITransport."""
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


async def _login(client: AsyncClient) -> None:
    """Log in as the seeded test user; raises if login does not 2xx."""
    response = await client.post(
        _LOGIN,
        data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
    )
    assert 200 <= response.status_code < 300, (
        f"login must succeed, got {response.status_code}: {response.text!r}"
    )
    assert client.cookies.get("autointel_session"), (
        "login must set autointel_session cookie"
    )


# ---------------------------------------------------------------------------
# REQ-3 + REQ-2: GET happy path with lazy provisioning
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_settings_me_returns_lazy_provisioned_payload(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3 + REQ-2: GET on a fresh user lazy-creates a row + returns it.

    Body has ``settings == {"version": 1}``, ``updated_at`` is an ISO-8601
    string, and ``user_id`` is NOT included (REQ-3 omission).
    """
    user = await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    user_id = user.id  # capture before login expires attribute state
    await _login(http_client)

    response = await http_client.get(_SETTINGS_ME)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["settings"] == {"version": 1}
    assert isinstance(body["updated_at"], str)
    # Parse the ISO-8601 timestamp loosely — Pydantic emits e.g.
    # ``2026-04-25T12:34:56.789012+00:00`` or ``...Z``. ``fromisoformat``
    # accepts the ``+00:00`` form; replace ``Z`` for safety.
    from datetime import datetime as _dt

    _dt.fromisoformat(body["updated_at"].replace("Z", "+00:00"))

    # REQ-3: ``user_id`` is NOT present in the response body.
    assert "user_id" not in body, (
        f"user_id must not be exposed in the response; got {body!r}"
    )

    # REQ-2: a follow-up SELECT shows exactly one user_settings row.
    async_db_session.expire_all()
    count = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user_id)
    )
    assert count.scalar_one() == 1


# ---------------------------------------------------------------------------
# REQ-4: PATCH happy path + replace semantics + 422 paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_patch_settings_me_replaces_payload(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 happy: PATCH stores the supplied blob; subsequent GET matches."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"version": 1, "foo": "bar"}},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["settings"] == {"version": 1, "foo": "bar"}

    follow_up = await http_client.get(_SETTINGS_ME)
    assert follow_up.status_code == 200
    assert follow_up.json()["settings"] == {"version": 1, "foo": "bar"}


@pytest.mark.asyncio
async def test_patch_settings_me_full_replace_semantics(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4 full-replace: stored ``{"version": 1, "y": 2}`` then PATCH
    ``{"version": 1, "x": 1}`` yields exactly ``{"version": 1, "x": 1}`` —
    the ``y`` key disappears (no deep-merge).
    """
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    seed_resp = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"version": 1, "y": 2}},
    )
    assert seed_resp.status_code == 200, seed_resp.text
    assert seed_resp.json()["settings"] == {"version": 1, "y": 2}

    replace_resp = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"version": 1, "x": 1}},
    )
    assert replace_resp.status_code == 200, replace_resp.text
    assert replace_resp.json()["settings"] == {"version": 1, "x": 1}
    assert "y" not in replace_resp.json()["settings"]


@pytest.mark.asyncio
async def test_patch_settings_me_missing_settings_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: PATCH with body ``{}`` (missing ``settings``) → 422."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.patch(_SETTINGS_ME, json={})
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_patch_settings_me_missing_version_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: PATCH whose ``settings`` blob lacks ``version`` → 422."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"foo": "bar"}},
    )
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# REQ-5: unauthenticated 401 + no DB writes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_settings_me_without_cookie_returns_401(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5: GET with no session cookie → 401 + no DB writes."""
    pre = await async_db_session.execute(select(func.count()).select_from(UserSettings))
    assert pre.scalar_one() == 0

    response = await http_client.get(_SETTINGS_ME)
    assert response.status_code == 401

    async_db_session.expire_all()
    post = await async_db_session.execute(select(func.count()).select_from(UserSettings))
    assert post.scalar_one() == 0, "401 GET must not insert a user_settings row"


@pytest.mark.asyncio
async def test_patch_settings_me_without_cookie_returns_401(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5: PATCH with no session cookie → 401 + no DB writes."""
    pre = await async_db_session.execute(select(func.count()).select_from(UserSettings))
    assert pre.scalar_one() == 0

    response = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"version": 1, "foo": "bar"}},
    )
    assert response.status_code == 401

    async_db_session.expire_all()
    post = await async_db_session.execute(select(func.count()).select_from(UserSettings))
    assert post.scalar_one() == 0, "401 PATCH must not insert a user_settings row"


# ---------------------------------------------------------------------------
# REQ-6: OpenAPI surface
# ---------------------------------------------------------------------------


def test_openapi_exposes_settings_me_with_both_operations() -> None:
    """REQ-6: the OpenAPI schema advertises GET + PATCH on /settings/me, both
    tagged ``settings``."""
    from app.main import app

    paths = app.openapi()["paths"]
    assert "/api/v1/settings/me" in paths, (
        f"settings router must mount /api/v1/settings/me; available: "
        f"{sorted(paths.keys())!r}"
    )
    operations = paths["/api/v1/settings/me"]
    assert "get" in operations
    assert "patch" in operations
    assert operations["get"]["tags"] == ["settings"]
    assert operations["patch"]["tags"] == ["settings"]

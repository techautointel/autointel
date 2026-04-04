"""T10 — End-to-end integration tests for the Settings Foundation spec.

Single-file summary check that exercises every backend REQ in
`docs/specs/settings-foundation/spec.md` (REQ-1 through REQ-6, plus REQ-10
file-presence). Each REQ owns a discrete `pytest` test so failure surfaces
the broken contract directly.

Coverage map:

- REQ-1: round-trip a `UserSettings` row (insert + select + cascade-delete)
  via `async_db_session`. Exercises the model directly, no API.
- REQ-2: lazy provisioning observed via the route — first authenticated GET
  /api/v1/settings/me triggers exactly one INSERT into `user_settings`.
- REQ-3: GET response body shape (contains `settings` + `updated_at`, does
  NOT contain `user_id`; `updated_at` parses as ISO-8601).
- REQ-4: PATCH replace semantics + 422 on missing `settings` + 422 on
  missing `version` field.
- REQ-5: GET / PATCH unauthenticated → 401; assert no `user_settings` rows
  were inserted.
- REQ-6: `app.openapi()["paths"]` includes /api/v1/settings/me with both
  `get` and `patch`, both tagged `["settings"]`.
- REQ-10: glob the alembic migration directory for the settings migration
  file (the actual filename is `7b7f2ebe1c9a_add_user_settings_table.py`,
  not `*_create_user_settings.py` — the spec text predates the actual
  generated revision; what matters is that exactly one migration file
  exists and contains the required substrings). Read its contents and
  assert it contains `create_table("user_settings"`, `drop_table("user_settings"`,
  and `JSONB` as literal substrings. Does NOT run `alembic upgrade head`.

Test harness mirrors `tests/modules/settings/test_routes.py`:
- Seeds users via `UserManager.create` (no CliRunner / asyncpg deadlock).
- `httpx.AsyncClient(transport=ASGITransport(app=app))` — bypasses the
  FastAPI lifespan so Redis is never opened.
- Overrides `get_db` so requests + assertions share one DB session.
- Overrides `login_rate_limiter` to a no-op.
"""

from __future__ import annotations

import glob
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select

# Module-scope imports register both tables on `Base.metadata` before the
# `async_test_engine` fixture runs `create_all`.
from app.modules.auth.models import User
from app.modules.settings.models import UserSettings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

_API = "/api/v1"
_SETTINGS_ME = f"{_API}/settings/me"
_LOGIN = f"{_API}/auth/login"

_TEST_EMAIL = "settings-integration-user@example.com"
_TEST_PASSWORD = "Settings-T10-Secret"

# Repo-rooted path to the alembic versions directory. The integration test
# only reads the file — it does NOT run `alembic upgrade head` (HUMAN-GATED
# per REQ-10).
_BACKEND_DIR = Path(__file__).resolve().parents[3]
_ALEMBIC_VERSIONS = _BACKEND_DIR / "alembic" / "versions"


# ---------------------------------------------------------------------------
# Shared helpers (mirror auth T11 / settings T04 patterns)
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
# REQ-1: model-level round-trip + cascade-delete
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req1_user_settings_round_trip_and_cascade_delete(
    async_db_session: AsyncSession,
) -> None:
    """REQ-1: insert + select + cascade-delete a UserSettings row."""
    user_id = uuid4()
    async_db_session.add(
        User(
            id=user_id,
            email="req1@example.com",
            hashed_password="not-a-real-hash",
            is_active=True,
            is_superuser=False,
        )
    )
    await async_db_session.flush()

    payload = {"version": 1, "foo": "bar"}
    async_db_session.add(UserSettings(user_id=user_id, settings=payload))
    await async_db_session.flush()
    async_db_session.expire_all()

    # SELECT round-trip.
    result = await async_db_session.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    )
    fetched = result.scalar_one()
    assert fetched.settings == {"version": 1, "foo": "bar"}
    assert fetched.settings["version"] == 1

    # Cascade-delete: remove the parent user, settings row goes too.
    await async_db_session.execute(delete(User).where(User.id == user_id))
    await async_db_session.flush()

    post = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user_id)
    )
    assert post.scalar_one() == 0


# ---------------------------------------------------------------------------
# REQ-2: lazy provisioning observed via the API
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req2_first_get_lazy_inserts_exactly_one_row(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-2: a GET on a fresh user creates exactly one user_settings row."""
    user = await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    user_id = user.id
    await _login(http_client)

    # Pre-condition: zero rows.
    pre = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user_id)
    )
    assert pre.scalar_one() == 0

    response = await http_client.get(_SETTINGS_ME)
    assert response.status_code == 200, response.text

    async_db_session.expire_all()
    post = await async_db_session.execute(
        select(func.count())
        .select_from(UserSettings)
        .where(UserSettings.user_id == user_id)
    )
    assert post.scalar_one() == 1


# ---------------------------------------------------------------------------
# REQ-3: GET response body shape
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req3_get_response_shape_no_user_id_iso_updated_at(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-3: GET body has `settings` + ISO `updated_at`, no `user_id`."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.get(_SETTINGS_ME)
    assert response.status_code == 200, response.text
    body = response.json()

    assert "settings" in body
    assert body["settings"] == {"version": 1}
    assert "updated_at" in body
    assert "user_id" not in body, f"user_id must not be exposed; got body={body!r}"

    # Parse the ISO-8601 timestamp loosely (accepts `+00:00` and `Z` forms).
    datetime.fromisoformat(body["updated_at"].replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# REQ-4: PATCH replace semantics + 422 paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req4_patch_full_replace_semantics(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: PATCH replaces the whole `settings` blob (no deep-merge)."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    seed = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"version": 1, "y": 2}},
    )
    assert seed.status_code == 200, seed.text
    assert seed.json()["settings"] == {"version": 1, "y": 2}

    replace = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"version": 1, "x": 1}},
    )
    assert replace.status_code == 200, replace.text
    assert replace.json()["settings"] == {"version": 1, "x": 1}
    assert "y" not in replace.json()["settings"]


@pytest.mark.asyncio
async def test_req4_patch_missing_settings_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: PATCH with body `{}` (missing `settings`) → 422."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.patch(_SETTINGS_ME, json={})
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_req4_patch_missing_version_returns_422(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-4: PATCH whose `settings` blob lacks `version` → 422."""
    await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    await _login(http_client)

    response = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"foo": "bar"}},
    )
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# REQ-5: unauthenticated → 401, no DB writes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_req5_unauthenticated_get_and_patch_return_401_no_writes(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
) -> None:
    """REQ-5: unauthenticated GET/PATCH → 401, zero `user_settings` rows."""
    pre = await async_db_session.execute(select(func.count()).select_from(UserSettings))
    assert pre.scalar_one() == 0

    get_resp = await http_client.get(_SETTINGS_ME)
    assert get_resp.status_code == 401

    patch_resp = await http_client.patch(
        _SETTINGS_ME,
        json={"settings": {"version": 1, "foo": "bar"}},
    )
    assert patch_resp.status_code == 401

    async_db_session.expire_all()
    post = await async_db_session.execute(select(func.count()).select_from(UserSettings))
    assert post.scalar_one() == 0, (
        "unauthenticated requests must not insert any user_settings rows"
    )


# ---------------------------------------------------------------------------
# REQ-6: OpenAPI surface
# ---------------------------------------------------------------------------


def test_req6_openapi_advertises_get_and_patch_under_settings_tag() -> None:
    """REQ-6: /api/v1/settings/me carries both ops, tagged `settings`."""
    from app.main import app

    paths = app.openapi()["paths"]
    assert "/api/v1/settings/me" in paths, (
        f"settings router must mount /api/v1/settings/me; "
        f"available: {sorted(paths.keys())!r}"
    )
    operations = paths["/api/v1/settings/me"]
    assert "get" in operations
    assert "patch" in operations
    assert operations["get"]["tags"] == ["settings"]
    assert operations["patch"]["tags"] == ["settings"]


# ---------------------------------------------------------------------------
# REQ-10: alembic migration file presence + required substrings
# ---------------------------------------------------------------------------


def test_req10_alembic_migration_file_exists_and_has_required_substrings() -> None:
    """REQ-10: exactly one settings migration file ships and contains the
    `create_table` / `drop_table` / `JSONB` literals.

    NOTE: spec text says `*_create_user_settings.py` but T05 actually generated
    `7b7f2ebe1c9a_add_user_settings_table.py`. The contract is the file
    presence + substrings, not the filename — so we glob both naming forms.
    """
    create_glob = glob.glob(str(_ALEMBIC_VERSIONS / "*_create_user_settings.py"))
    add_glob = glob.glob(str(_ALEMBIC_VERSIONS / "*_add_user_settings_table.py"))
    matches = create_glob + add_glob
    assert len(matches) == 1, (
        f"expected exactly one settings migration file under "
        f"{_ALEMBIC_VERSIONS!s}; got {matches!r}"
    )

    contents = Path(matches[0]).read_text()

    # The autogenerated migration emits `op.create_table(\n        "user_settings",`
    # (ruff/black wrap the call across lines). We collapse internal whitespace
    # so the substring check survives the formatter's line-wrapping choice.
    normalized = " ".join(contents.split())

    create_match = (
        'create_table("user_settings"' in normalized
        or 'create_table( "user_settings"' in normalized
    )
    assert create_match, (
        f'migration must contain create_table("user_settings"...); file: {matches[0]}'
    )
    drop_match = (
        'drop_table("user_settings"' in normalized
        or 'drop_table( "user_settings"' in normalized
    )
    assert drop_match, (
        f'migration must contain drop_table("user_settings"...); file: {matches[0]}'
    )
    assert "JSONB" in contents, (
        f"migration must reference JSONB column type; file: {matches[0]}"
    )

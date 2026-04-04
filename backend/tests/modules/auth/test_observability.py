"""T13 — REQ-17 observability + PII-non-disclosure tests.

Asserts REQ-17's two-part contract end-to-end:

1. **Event capture** — seeding a user (via ``UserManager.create``, the
   same path the CLI takes at T10) emits an ``auth.user_registered``
   log record carrying ``user_id``. A subsequent successful login emits
   ``auth.user_logged_in`` with ``user_id``. Both event names are
   carried on ``record.event`` (per the ``extra={"event": ...}``
   contract established in T07).
2. **PII non-disclosure** — across every captured record during
   registration + login + ``/users/me``, neither the raw password nor
   the session-cookie value appears in any record field or formatted
   message. Defence-in-depth against future logger-handler changes that
   might otherwise stringify full record dicts.

Implementation approach mirrors T11's wiring:

* ``httpx.AsyncClient(transport=ASGITransport(app=app))`` — ASGI-only
  transport so FastAPI lifespan events don't fire and no Redis client
  is opened (REQ-10 guarantee, inherited here).
* ``app.dependency_overrides[get_db]`` routes request-scoped sessions
  through the test's ``async_db_session`` fixture so the CLI-equivalent
  seed is visible to the login request.
* ``app.dependency_overrides[login_rate_limiter]`` → no-op so the
  in-memory pyrate_limiter bucket doesn't pollute across runs.
* ``caplog.at_level(logging.INFO, logger="app")`` — the ``app`` logger
  is the one ``manager.py`` emits on.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient

# Load-bearing: module-scope model imports register tables on
# ``Base.metadata`` before ``async_test_engine`` runs ``create_all``
# (T05 precedent — documented in T07/T11 notes too).
from app.modules.auth.models import SessionToken, User  # noqa: F401

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

_TEST_EMAIL = "observability-user@example.com"
# Distinctive sentinel passphrase — long + marker-style so an accidental
# substring match in a log record is unambiguous evidence of leakage.
_TEST_PASSWORD = "Observability-T13-Sentinel-Passphrase-XYZ"
_API_LOGIN = "/api/v1/auth/login"
_USERS_ME = "/api/v1/users/me"


async def _seed_user(session: AsyncSession, *, email: str, password: str) -> User:
    """Seed a user via ``UserManager.create`` directly (no CLI, no CliRunner).

    Mirrors T11's helper. Commits the session so the seed survives the
    subsequent HTTP login request.
    """
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=email, password=password))
    await session.commit()
    return user


@pytest_asyncio.fixture
async def http_client(async_db_session: AsyncSession):
    """httpx.AsyncClient bound to the app + the test DB session.

    Overrides ``get_db`` so auth writes/reads target the fixture's
    session. Overrides ``login_rate_limiter`` to a no-op so the
    in-memory pyrate_limiter bucket does not accumulate state across
    parametrized tests.
    """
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
# REQ-17: event capture — registration + login
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_registration_emits_user_registered_event_with_user_id(
    async_db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-17: ``UserManager.create`` emits ``auth.user_registered`` + ``user_id``.

    This is the CLI-path's observability surface (T10 creates users via
    the same ``UserManager.create`` call) so the same event fires when
    the admin-bootstrap CLI runs.
    """
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app"):
        user = await _seed_user(
            async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD
        )

    registered = [
        r for r in caplog.records if getattr(r, "event", None) == "auth.user_registered"
    ]
    assert registered, (
        "expected at least one auth.user_registered record; got events: "
        f"{[getattr(r, 'event', None) for r in caplog.records]}"
    )
    # user_id field present AND matches the created user.
    assert getattr(registered[0], "user_id", None) == str(user.id)


@pytest.mark.asyncio
async def test_login_emits_user_logged_in_event_with_user_id(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-17: successful login emits ``auth.user_logged_in`` + ``user_id``.

    Seeds, then posts valid creds. The ``on_after_login`` hook
    (``manager.py``) fires and must log the event + user id.
    """
    user = await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)
    # Cache user.id BEFORE the login — the request-scoped session runs
    # commit() inside fastapi-users' flow, which expires ORM attributes
    # on the seeded instance. This pattern is load-bearing (T11 note).
    user_id = str(user.id)

    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app"):
        response = await http_client.post(
            _API_LOGIN,
            data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
        )
    assert 200 <= response.status_code < 300, (
        f"login must succeed, got {response.status_code}: {response.text!r}"
    )

    logged_in = [
        r for r in caplog.records if getattr(r, "event", None) == "auth.user_logged_in"
    ]
    assert logged_in, (
        "expected at least one auth.user_logged_in record; got events: "
        f"{[getattr(r, 'event', None) for r in caplog.records]}"
    )
    assert getattr(logged_in[0], "user_id", None) == user_id


# ---------------------------------------------------------------------------
# REQ-17: PII non-disclosure across the full register + login + /me flow
# ---------------------------------------------------------------------------


def _record_contains(record: logging.LogRecord, needle: str) -> bool:
    """Return True iff ``needle`` appears anywhere in the record.

    Checks the formatted message, the raw ``msg`` attribute, and every
    string value in the record's ``__dict__`` (which includes ``extra``
    fields flattened onto the record).
    """
    if needle in record.getMessage():
        return True
    if isinstance(record.msg, str) and needle in record.msg:
        return True
    for value in record.__dict__.values():
        if isinstance(value, str) and needle in value:
            return True
        # ``extra`` can carry dicts/lists — stringify defensively.
        # ``extra`` can carry dicts/lists — stringify defensively.
        if isinstance(value, (dict, list, tuple)) and needle in repr(value):
            return True
    return False


@pytest.mark.asyncio
async def test_no_password_or_cookie_value_leaks_in_log_records(
    async_db_session: AsyncSession,
    http_client: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-17 PII: no raw password / cookie value in any captured log record.

    Walks the entire register → login → ``/users/me`` flow with log
    capture engaged and asserts neither the sentinel password nor the
    session cookie value appears anywhere in any record (message, msg,
    or any ``__dict__`` string field).
    """
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="app"):
        # 1. Register (CLI-equivalent path).
        await _seed_user(async_db_session, email=_TEST_EMAIL, password=_TEST_PASSWORD)

        # 2. Login — captures on_after_login + cookie issuance.
        login_response = await http_client.post(
            _API_LOGIN,
            data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD},
        )
        assert 200 <= login_response.status_code < 300

        cookie_value = http_client.cookies.get("autointel_session")
        assert cookie_value, "login must issue a session cookie"

        # 3. /users/me — exercises the protected-route auth path.
        me_response = await http_client.get(_USERS_ME)
        assert me_response.status_code == 200

    # Across EVERY captured record, neither the sentinel password nor
    # the session cookie value may appear.
    for record in caplog.records:
        assert not _record_contains(record, _TEST_PASSWORD), (
            f"password leaked in log record {record.name}/{record.levelname}: "
            f"msg={record.getMessage()!r} dict={record.__dict__!r}"
        )
        assert not _record_contains(record, cookie_value), (
            f"session cookie value leaked in log record "
            f"{record.name}/{record.levelname}: "
            f"msg={record.getMessage()!r} dict={record.__dict__!r}"
        )

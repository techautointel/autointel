"""Test-wide fixtures and collection-time env setup.

Ensures env vars required by `app.core.config.Settings` (from the
`redis-setup` and `secrets-wiring` specs) are populated BEFORE
`app.main` — and therefore `Settings()` at module scope — is imported
during test collection. Without this, every test that does
`from app.main import app` would fail at collect time with either a
pydantic ValidationError or `MissingRequiredSecretError`.

The env writes happen at conftest module-import time (pytest imports
`conftest.py` before walking test files), which is the earliest hook
that runs before `from app.main import app`.

Also exposes the sqlalchemy-setup REQ-6 async DB fixtures:

- ``async_test_db_url`` — session-scoped URL provider. Honors
  ``TEST_DATABASE_URL`` env var if set; otherwise attempts to start a
  ``testcontainers.postgres.PostgresContainer("postgres:16")``. If
  neither is available (no env var + Docker unreachable), fixtures
  that depend on this chain will ``pytest.skip`` — the fixture itself
  MUST NOT force Docker.
- ``async_test_engine`` — session-scoped ``AsyncEngine`` bound to the
  URL above. Runs ``Base.metadata.create_all`` on entry and
  ``drop_all`` on exit.
- ``async_db_session`` — function-scoped ``AsyncSession`` opened inside
  a SAVEPOINT / nested transaction. Rolls back on teardown so per-test
  state cannot leak.
"""

from __future__ import annotations

import contextlib
import os
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator

# redis-setup REQ-2: REDIS_HOST and REDIS_PASSWORD are fail-fast
# required. secrets-wiring REQ-1 / REQ-5: DATABASE_URL, REDIS_URL,
# AUTH_SESSION_SECRET, AUTH_ADMIN_SEED_PASSWORD are required secrets
# resolved through the SecretProvider at Settings() construction time.
# Provide test-only defaults so the hermetic suite can construct
# Settings() without a real .env. Only set when unset so per-test
# `monkeypatch.delenv(...)` stays effective for fail-fast tests.
_TEST_DEFAULTS = {
    "REDIS_HOST": "localhost",
    "REDIS_PASSWORD": "test",
    "DATABASE_URL": "postgresql+psycopg://autointel:autointel@db:5432/autointel",
    "REDIS_URL": "redis://:test@localhost:6379/0",
    "AUTH_SESSION_SECRET": "test-session-secret",
    "AUTH_ADMIN_SEED_PASSWORD": "test-admin-password",
}
for _key, _value in _TEST_DEFAULTS.items():
    os.environ.setdefault(_key, _value)

# Disable pydantic-settings .env loading during tests. The repo-root `.env`
# (populated with real dev defaults for `uv run alembic / make dev`) would
# otherwise mask per-test `monkeypatch.delenv(...)` / `.setenv(...)` calls,
# because pydantic reads the file AT Settings() construction time — after
# monkeypatch has already mutated os.environ. Setting an impossible path
# makes the env_file lookup a silent no-op, so tests own the env surface.
os.environ.setdefault("_PYDANTIC_SETTINGS_DISABLE_ENV_FILE", "1")


# ---------------------------------------------------------------------------
# sqlalchemy-setup REQ-6: async DB fixtures
# ---------------------------------------------------------------------------


def _coerce_asyncpg_scheme(url: str) -> str:
    """Ensure the DSN uses the ``postgresql+asyncpg://`` scheme.

    testcontainers' ``get_connection_url()`` returns a psycopg2-style URL
    (``postgresql+psycopg2://``); rewrite it so SQLAlchemy picks the
    async driver. Bare ``postgresql://`` URLs also get upgraded.
    """
    for prefix in ("postgresql+psycopg2://", "postgresql+psycopg://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    if url.startswith("postgresql://"):
        return "postgresql+asyncpg://" + url[len("postgresql://") :]
    return url


def _refuse_dev_db_url(url: str) -> None:
    """Fail-fast if ``TEST_DATABASE_URL`` resolves to the dev database.

    The async fixtures below run ``Base.metadata.drop_all`` on teardown.
    If ``TEST_DATABASE_URL`` ever points at the dev Postgres on
    ``localhost:5433`` (the project convention from ``.env``'s
    ``DATABASE_URL``), every pytest run silently destroys the schema —
    losing ~2.4M ingested rows that take minutes to repopulate. Two
    incidents on 2026-04-27 and 2026-04-28 confirmed this is not
    theoretical. Refuse explicitly.
    """
    forbidden_hostports = ("localhost:5433", "127.0.0.1:5433", "@db:5432")
    if any(token in url for token in forbidden_hostports):
        msg = (
            "TEST_DATABASE_URL points at the dev database "
            f"({url!r}). The pytest async fixtures run "
            "Base.metadata.drop_all on teardown and would wipe the dev "
            "schema. Unset TEST_DATABASE_URL (so testcontainers spins "
            "up an ephemeral Postgres) or point it at a dedicated test "
            "DB on a non-dev port."
        )
        raise RuntimeError(msg)


@pytest.fixture(scope="session")
def async_test_db_url() -> Generator[str, None, None]:
    """Yield a ``postgresql+asyncpg://`` URL for the test database.

    Resolution order:

    1. ``TEST_DATABASE_URL`` env var — used verbatim (scheme coerced).
       Refuses dev-DB URLs to prevent ``drop_all`` from wiping prod-shaped data.
    2. ``testcontainers.postgres.PostgresContainer("postgres:16")`` —
       started for the pytest session, torn down at the end.
    3. Neither available → ``pytest.skip`` so the fixture never hangs.
    """
    env_url = os.environ.get("TEST_DATABASE_URL")
    if env_url:
        coerced = _coerce_asyncpg_scheme(env_url)
        _refuse_dev_db_url(coerced)
        yield coerced
        return

    try:
        from testcontainers.postgres import PostgresContainer
    except ImportError as exc:  # pragma: no cover — dev dep missing
        pytest.skip(f"testcontainers not importable and TEST_DATABASE_URL unset: {exc}")
        return

    container: PostgresContainer | None = None
    try:
        container = PostgresContainer("postgres:16")
        container.start()
    except Exception as exc:
        if container is not None:
            with contextlib.suppress(Exception):
                container.stop()
        pytest.skip(
            "Docker unavailable for testcontainers and TEST_DATABASE_URL unset "
            f"({type(exc).__name__}: {exc})"
        )
        return

    try:
        yield _coerce_asyncpg_scheme(container.get_connection_url())
    finally:
        container.stop()


@pytest_asyncio.fixture
async def async_test_engine(async_test_db_url: str):
    """Function-scoped async engine bound to the test's event loop.

    Function-scope (not session) avoids the classic pytest-asyncio +
    asyncpg bug where a session-scoped connection pool binds to the
    first test's event loop and then fails with "another operation in
    progress" when later tests run in a fresh loop.

    Also uses ``NullPool`` so every session checkout gets a freshly
    opened asyncpg connection — no pool state leaks across tests.
    """
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.core.db import Base

    engine = create_async_engine(async_test_db_url, echo=False, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest_asyncio.fixture
async def async_db_session(async_test_engine) -> AsyncGenerator[object, None]:
    """Function-scoped ``AsyncSession`` with rollback-on-teardown.

    Because ``async_test_engine`` re-creates the schema per test, we
    don't need the SAVEPOINT outer-tx dance — each test already starts
    on a clean schema. Sessions simply run inside an implicit
    transaction; teardown rolls back anything uncommitted. Explicit
    ``CREATE TABLE`` inside the session is held inside that tx and
    disappears on rollback.
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker

    factory = async_sessionmaker(async_test_engine, expire_on_commit=False)
    async with factory() as session:
        try:
            yield session
        finally:
            await session.rollback()

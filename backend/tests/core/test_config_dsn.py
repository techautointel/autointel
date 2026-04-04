"""T04 — assert DSN schemes use the async-native ``postgresql+asyncpg`` driver.

Per spec REQ-1 + design note: both ``settings.SQLALCHEMY_DATABASE_URI``
(the computed legacy DSN) and ``settings.DATABASE_URL`` (populated by the
local-compose fallback in ``_assemble_postgres_dsn``) must use the
``postgresql+asyncpg://`` scheme so the async engine in ``app.core.db``
can consume them directly.
"""

from __future__ import annotations

from app.core.config import Settings, settings


def test_sqlalchemy_database_uri_uses_asyncpg_scheme() -> None:
    assert str(settings.SQLALCHEMY_DATABASE_URI).startswith("postgresql+asyncpg://")


def test_assemble_postgres_dsn_emits_asyncpg_scheme() -> None:
    # ``_assemble_postgres_dsn`` is the local-compose fallback that
    # populates DATABASE_URL when ENVIRONMENT=local and no DATABASE_URL
    # is supplied in the env. The async engine factory in
    # ``app.core.db`` consumes that value directly, so the scheme must
    # be ``postgresql+asyncpg://``. (The ambient test env in
    # ``tests/conftest.py`` pre-sets DATABASE_URL so the fallback
    # doesn't fire in-process — we test the helper directly.)
    dsn = Settings._assemble_postgres_dsn(
        {
            "POSTGRES_USER": "autointel",
            "POSTGRES_PASSWORD": "autointel",
            "POSTGRES_SERVER": "db",
            "POSTGRES_PORT": 5432,
            "POSTGRES_DB": "autointel",
        }
    )
    assert dsn.startswith("postgresql+asyncpg://")

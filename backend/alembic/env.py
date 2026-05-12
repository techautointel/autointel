import os
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool

from alembic import context

# Load repo-root .env so `uv run alembic upgrade head` works without explicit
# env exports (matches Settings which reads env_file="../.env"). Done before
# importing app.core.db so Settings() construction sees the vars.
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except ImportError:  # pragma: no cover — python-dotenv optional
    pass

from app.core.db import Base

# Load all model modules so their tables register on Base.metadata before
# Alembic autogenerate runs. Add new modules here as features land.
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.ev_charging import models as _ev_models  # noqa: F401
from app.modules.parts import models as _parts_models  # noqa: F401
from app.modules.settings import models as _settings_models  # noqa: F401
from app.modules.vehicles import models as _vehicles_models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Override the ini's sqlalchemy.url with the runtime DATABASE_URL when set.
# Force the sync-compatible psycopg3 driver (the async asyncpg URL is for the
# app runtime; Alembic runs synchronously). Keeps alembic.ini free of
# per-env DSNs.
_db_url = os.environ.get("DATABASE_URL", "")
if _db_url:
    _sync_url = _db_url.replace("postgresql+asyncpg://", "postgresql+psycopg://")
    if "+psycopg" not in _sync_url and _sync_url.startswith("postgresql://"):
        _sync_url = _sync_url.replace("postgresql://", "postgresql+psycopg://", 1)
    config.set_main_option("sqlalchemy.url", _sync_url)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

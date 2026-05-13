"""Application settings — runtime-resolved through ``SecretProvider``.

Secret-backed fields (``DATABASE_URL``, ``REDIS_URL``, ``AUTH_SESSION_SECRET``,
``AUTH_ADMIN_SEED_PASSWORD``, ``SENTRY_DSN``, ``LOGFIRE_TOKEN``) are resolved
exactly once at ``Settings()`` construction time via ``get_secret_provider``
(``EnvSecretProvider`` in local dev, ``SecretManagerProvider`` in
staging/production). Non-secret fields (``ENVIRONMENT``, ``API_V1_STR``,
``BACKEND_CORS_ORIGINS``, ``FRONTEND_HOST``, ``PROJECT_NAME``, the
``POSTGRES_*`` / ``REDIS_HOST`` local-compose fields) continue to read
directly from the environment via ``pydantic-settings``.

The module-level ``settings`` singleton satisfies the process-lifetime
cache contract in REQ-1: once ``Settings()`` runs, subsequent attribute
access returns cached values and never re-invokes the provider. Secret
rotation requires a process restart.
"""

from __future__ import annotations

import os
import sys
import warnings
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AnyUrl,
    BeforeValidator,
    HttpUrl,
    PostgresDsn,
    SecretStr,
    computed_field,
    model_validator,
)
from pydantic_core import MultiHostUrl
from pydantic_settings import BaseSettings, SettingsConfigDict

# pydantic-settings only loads `.env` values into model fields — it does NOT
# populate `os.environ`. The `EnvSecretProvider` (used during Settings
# validation for secret-backed fields) reads `os.environ` directly, so the
# `.env` file is invisible to it unless we load it into the process
# environment first. Done before Settings() is constructed at module bottom.
# Tests opt out via `_PYDANTIC_SETTINGS_DISABLE_ENV_FILE` (set in conftest.py)
# so per-test monkeypatch.delenv stays authoritative.
if not os.environ.get("_PYDANTIC_SETTINGS_DISABLE_ENV_FILE"):
    try:
        from dotenv import load_dotenv

        # Walk up: app/core/config.py -> app/core -> app -> backend -> repo root
        _ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
        if _ENV_FILE.is_file():
            load_dotenv(_ENV_FILE, override=False)
    except ImportError:  # pragma: no cover — pulled in via pydantic-settings
        pass

# Resolve ``app.core.secrets`` lazily at Settings() construction time via
# ``sys.modules`` so test doubles that patch
# ``app.core.secrets.get_secret_provider`` on the live module object in
# ``sys.modules`` are always observed — even across test-suite
# isolation boundaries where ``app.core`` package attributes may drift
# from ``sys.modules`` (see tests/core/test_secrets_env_provider.py
# which imports a sentinel copy of ``app.core.secrets`` and whose
# teardown only restores the ``sys.modules`` entry).


def parse_cors(v: Any) -> list[str] | str:
    if isinstance(v, str) and not v.startswith("["):
        return [i.strip() for i in v.split(",")]
    elif isinstance(v, list | str):
        return v
    raise ValueError(v)


@cache
def _resolve_all_secrets(
    environment: str,
    use_postgres_fallback: bool,
    postgres_dsn_fallback: str | None,
) -> dict[str, str | None]:
    """Resolve every secret-backed field via the ``SecretProvider`` once.

    Memoized on ``environment`` + the local-compose fallback inputs so
    that pydantic-settings' repeated validator invocations during a
    single ``Settings()`` construction do not multiply ``provider.get``
    calls (REQ-1: exactly one provider call per key per process
    startup).

    Cached across ``Settings()`` instances in the same process — secret
    rotation requires a process restart (per ADR-0016 and spec
    Non-goals). Tests that exercise the provider spy must reset this
    cache between cases; see ``Settings.model_post_init`` docstring.
    """
    # Resolve via sys.modules at call time (see module-level comment).
    # Ensure ``app.core.secrets`` is imported; then look it up through
    # ``sys.modules`` so test-time monkey-patches of
    # ``app.core.secrets.get_secret_provider`` on the live module object
    # are always observed.
    import app.core.secrets  # noqa: F401 (ensure sys.modules entry)

    provider = sys.modules["app.core.secrets"].get_secret_provider(environment)
    if use_postgres_fallback:
        database_url: str | None = postgres_dsn_fallback
    else:
        database_url = provider.get("DATABASE_URL")
    return {
        "DATABASE_URL": database_url,
        "REDIS_URL": provider.get("REDIS_URL") or "",
        "AUTH_SESSION_SECRET": provider.get("AUTH_SESSION_SECRET") or "",
        "AUTH_ADMIN_SEED_PASSWORD": (provider.get("AUTH_ADMIN_SEED_PASSWORD") or ""),
        "SENTRY_DSN": provider.get("SENTRY_DSN"),
        "LOGFIRE_TOKEN": provider.get("LOGFIRE_TOKEN"),
    }


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # `.env` is loaded for normal dev/CLI use (alembic, make dev). The test
        # suite opts out by setting `_PYDANTIC_SETTINGS_DISABLE_ENV_FILE=1` in
        # conftest.py so per-test monkeypatch.delenv can force fail-fast paths.
        env_file=(
            None if os.environ.get("_PYDANTIC_SETTINGS_DISABLE_ENV_FILE") else "../.env"
        ),
        env_ignore_empty=True,
        extra="ignore",
    )

    # --- Non-secret fields (REQ-8: read directly from env) -----------------
    API_V1_STR: str = "/api/v1"
    FRONTEND_HOST: str = "http://localhost:5173"
    # REQ-9: Literal enforcement rejects invalid slugs BEFORE any provider
    # code path runs — pydantic validation fires during __init__ before
    # the model_validator below executes.
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"
    PROJECT_NAME: str = "AutoIntel"

    BACKEND_CORS_ORIGINS: Annotated[list[AnyUrl] | str, BeforeValidator(parse_cors)] = [
        "http://localhost",  # type: ignore[list-item]  # pydantic coerces str → AnyUrl at validate time
        "http://localhost:5173",  # type: ignore[list-item]
        "http://localhost:5174",  # type: ignore[list-item]
        "http://localhost:8000",  # type: ignore[list-item]
    ]

    # --- Local-compose convenience (non-secret; direct-from-env) ----------
    # Preserved so existing Docker Compose workflows keep working. These
    # feed the DATABASE_URL fallback when ENVIRONMENT == "local" AND
    # DATABASE_URL is unset (REQ-8 mitigation path).
    POSTGRES_SERVER: str = "db"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "autointel"
    POSTGRES_PASSWORD: str = "autointel"  # noqa: S105 — dev-only default; real value from .env / Secret Manager
    POSTGRES_DB: str = "autointel"

    # --- Redis 7 fail-fast fields (redis-setup REQ-2; direct-from-env) ----
    REDIS_HOST: str
    REDIS_PASSWORD: SecretStr
    REDIS_PORT: int = 6379
    REDIS_DB_CACHE: int = 0
    REDIS_DB_CELERY_BROKER: int = 2
    REDIS_DB_CELERY_RESULT: int = 3

    # --- Secret-backed fields (REQ-1: resolved once via provider) ---------
    # These are populated by ``_resolve_secrets`` at construction time and
    # hold the concrete values for the process lifetime. Defaults are
    # intentionally ``None`` / empty so pydantic does not try to read them
    # directly from env — the model validator below overwrites them.
    DATABASE_URL: str | None = None
    REDIS_URL: str = ""
    AUTH_SESSION_SECRET: str = ""
    AUTH_ADMIN_SEED_PASSWORD: str = ""
    SENTRY_DSN: HttpUrl | None = None
    LOGFIRE_TOKEN: str | None = None

    # --- Auth foundation (non-secret; direct-from-env) -------------------
    # auth-foundation T03 (REQ-10, REQ-15). ``AUTH_SESSION_SECRET`` and
    # ``AUTH_ADMIN_SEED_PASSWORD`` are secret-backed (declared above);
    # these three fields configure non-secret auth knobs consumed by
    # ``modules/auth/password.py`` (bcrypt cost), ``deps.py`` (cookie
    # transport), and ``manager.py`` (DatabaseStrategy lifetime).
    AUTH_BCRYPT_ROUNDS: int = 12
    SESSION_COOKIE_NAME: str = "autointel_session"
    SESSION_LIFETIME_SECONDS: int = 604800  # 7 days

    # --- Observability wiring (non-secret; direct-from-env) ---------------
    # REQ-3 / REQ-4: ``GIT_SHA`` is the Sentry release tag (falls back to
    # the literal ``"unknown"`` in ``init_observability`` when unset);
    # ``LOGFIRE_TRACES_SAMPLE_RATE`` overrides the 0.1 default head sampling
    # rate. Both are non-secret and read directly from env.
    LOGFIRE_TRACES_SAMPLE_RATE: float = 0.1
    GIT_SHA: str | None = None

    # --- Vertex AI wiring (ai-fleet-chat T01; ADR-0024) -------------------
    # ``VERTEX_AI_PROJECT_ID`` is the GCP project id used by Pydantic AI's
    # Vertex AI adapter; ``None`` means "fall back to ADC's default
    # project" (``GOOGLE_CLOUD_PROJECT`` / ``gcloud config`` resolution
    # inside ``google-cloud-aiplatform``). Both fields are non-secret and
    # read directly from env per ADR-0016 — Vertex AI auth itself is ADC
    # in this iteration, no API key in env or Secret Manager.
    # ``VERTEX_AI_LOCATION`` defaults to ``europe-west4`` (ADR-0010 region
    # match; ADR-0024 lock).
    VERTEX_AI_PROJECT_ID: str | None = None
    VERTEX_AI_LOCATION: str = "europe-west4"

    # --- Parts Phase 2 Gemini lookup (ai-1-parts-demand-gemini-lookup) ----
    # REQ-6: hard per-invocation budget cap on the ``parts schedule-warm``
    # CLI. Default 500 lookups (one ``(marke, komercinis_pav, year_band)``
    # candidate consumes 2 lookups — temp 0.0 + 0.4). Non-secret,
    # env-readable per ADR-0016. Lower the value in CI to fail fast.
    PARTS_GEMINI_LOOKUP_CEILING: int = 500

    # --- EV charging feed settings (ev-charging-infrastructure T04) -------
    # Per spec.md § Source feeds + Pre-resolved decision §9. Both URLs are
    # the live vialietuva.lt DATEX II v3 endpoints; the retention window
    # is the prune-task threshold (REQ-5 acceptance — default 30 days,
    # config-driven so a follow-up rollup-table ADR can lower it without
    # a migration). Non-secret, env-readable per ADR-0016.
    EV_STATUS_RETENTION_DAYS: int = 30
    EV_CATALOG_FEED_URL: str = (
        "https://ev.vialietuva.lt/publicdata/EnergyInfrastructureTablePublication"
    )
    EV_STATUS_FEED_URL: str = (
        "https://ev.vialietuva.lt/publicdata/EnergyInfrastructureStatusPublication"
    )

    # --- Regitra auto-ingest settings (regitra-auto-ingest T02) ----------
    # REQ-11: ``REGITRA_TP_SOURCE_URL`` is the publisher's ZIP URL (the
    # daily HEAD-compare + stream-download target). ``REGITRA_AUTO_INGEST_CACHE_DIR``
    # is the on-disk cache root for downloaded ZIPs + extracted CSVs; the
    # default differs by ``ENVIRONMENT`` (production → ``/tmp/regitra-auto-ingest``;
    # local / staging → ``./data/regitra-cache``). The env-keyed default is
    # applied in ``_apply_regitra_cache_dir_default`` below as a
    # ``model_validator(mode="after")`` so an explicit
    # ``REGITRA_AUTO_INGEST_CACHE_DIR`` env override still wins (pydantic-settings
    # populates the field from env BEFORE this validator runs; the None
    # sentinel signals "no override, pick the env-keyed default").
    # Non-secret, env-readable per ADR-0016.
    REGITRA_TP_SOURCE_URL: str = (
        "https://www.regitra.lt/wp-content/uploads/failai/Atviri_TP_parko_duomenys.zip"
    )
    REGITRA_AUTO_INGEST_CACHE_DIR: Path | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def all_cors_origins(self) -> list[str]:
        return [str(origin).rstrip("/") for origin in self.BACKEND_CORS_ORIGINS] + [
            self.FRONTEND_HOST
        ]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def SQLALCHEMY_DATABASE_URI(self) -> PostgresDsn:
        """Assemble a Postgres DSN from the local-compose POSTGRES_* fields.

        Kept for backward compatibility with existing callers; new code
        should consume ``settings.DATABASE_URL`` (populated via the
        ``SecretProvider``) directly.
        """
        return MultiHostUrl.build(  # type: ignore[return-value]  # MultiHostUrl is the PostgresDsn runtime type
            scheme="postgresql+asyncpg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_SERVER,
            port=self.POSTGRES_PORT,
            path=self.POSTGRES_DB,
        )

    def _check_default_secret(self, var_name: str, value: str | None) -> None:
        if value == "changethis":
            message = (
                f'The value of {var_name} is "changethis", '
                "for security, please change it, at least for deployments."
            )
            if self.ENVIRONMENT == "local":
                warnings.warn(message, stacklevel=1)
            else:
                raise ValueError(message)

    @model_validator(mode="before")
    @classmethod
    def _resolve_secrets(cls, data: Any) -> Any:
        """Resolve every secret-backed field through the ``SecretProvider``.

        Runs exactly once per ``Settings()`` instantiation (REQ-1). The
        resolved values are injected into the model-initialization data
        dict BEFORE field validation, so pydantic's default "set once,
        read cached" semantics apply to the resulting instance — no
        ``validate_assignment`` and no post-init mutation needed.

        ``ENVIRONMENT`` must be validated against the canonical set
        (REQ-9) before any provider code path runs. We read it from the
        pre-validation data dict (falling back to ``os.environ``) and
        hand it to ``get_secret_provider``, which itself raises
        ``ValueError`` on an invalid slug BEFORE any provider I/O. The
        subsequent pydantic ``Literal`` validation then surfaces the
        same rejection to the caller as ``ValidationError`` — so the
        Literal enforcement remains the user-facing error surface for
        invalid ``ENVIRONMENT`` values, while this validator guards
        against touching the provider with an invalid slug.
        """
        if not isinstance(data, dict):
            return data

        environment = data.get("ENVIRONMENT") or os.environ.get(
            "ENVIRONMENT",
            "local",
        )
        # REQ-9: only the canonical slugs ever reach a provider. Invalid
        # values still raise ValidationError via the Literal typing on
        # the ENVIRONMENT field; this short-circuit prevents the
        # provider factory from running first with a garbage slug.
        if environment not in {"local", "staging", "production"}:
            return data

        # Local-compose fallback: when ENVIRONMENT=local AND
        # DATABASE_URL is not present in the env, skip the provider call
        # for that key (which would otherwise raise
        # MissingRequiredSecretError) and derive a DSN from the
        # POSTGRES_* local-compose fields so Docker Compose workflows
        # keep working without rewriting ``.env``. REQ-1: DATABASE_URL
        # is still counted as exactly one resolution per Settings()
        # construction — via the provider OR the fallback, never both.
        use_postgres_fallback = (
            environment == "local"
            and os.environ.get("DATABASE_URL") is None
            and data.get("DATABASE_URL") is None
        )
        postgres_dsn_fallback = (
            cls._assemble_postgres_dsn(data) if use_postgres_fallback else None
        )

        resolved = _resolve_all_secrets(
            environment,
            use_postgres_fallback,
            postgres_dsn_fallback,
        )
        # Inject resolved values into the pre-validation data dict.
        for key, value in resolved.items():
            data[key] = value
        return data

    @staticmethod
    def _assemble_postgres_dsn(data: dict[str, Any]) -> str:
        """Build a Postgres DSN from POSTGRES_* env/data for local-compose
        fallback (REQ-8 mitigation)."""
        user = data.get("POSTGRES_USER") or os.environ.get(
            "POSTGRES_USER",
            "autointel",
        )
        password = data.get("POSTGRES_PASSWORD") or os.environ.get(
            "POSTGRES_PASSWORD",
            "autointel",
        )
        server = data.get("POSTGRES_SERVER") or os.environ.get(
            "POSTGRES_SERVER",
            "db",
        )
        port = int(
            data.get("POSTGRES_PORT") or os.environ.get("POSTGRES_PORT", "5432"),
        )
        db = data.get("POSTGRES_DB") or os.environ.get("POSTGRES_DB", "autointel")
        return str(
            MultiHostUrl.build(
                scheme="postgresql+asyncpg",
                username=user,
                password=password,
                host=server,
                port=port,
                path=db,
            ),
        )

    @model_validator(mode="after")
    def _enforce_non_default_secrets(self) -> Self:
        """Legacy ``changethis`` guard on POSTGRES_PASSWORD — preserved
        from the prior implementation. ``SECRET_KEY`` is no longer
        used; ``AUTH_SESSION_SECRET`` has no generated default, so an
        absent value fails fast via the provider."""
        self._check_default_secret("POSTGRES_PASSWORD", self.POSTGRES_PASSWORD)
        return self

    @model_validator(mode="after")
    def _apply_regitra_cache_dir_default(self) -> Self:
        """regitra-auto-ingest REQ-11: apply the environment-keyed default
        for ``REGITRA_AUTO_INGEST_CACHE_DIR`` when no explicit env
        override was supplied.

        Pydantic-settings populates the field from the env var BEFORE
        this validator runs, so an explicit value (any non-None ``Path``)
        wins. A leftover ``None`` means "no override" — pick the
        per-environment default: ``/tmp/regitra-auto-ingest`` in
        production, ``./data/regitra-cache`` everywhere else
        (local + staging per the spec Pre-resolved decision §4).
        """
        if self.REGITRA_AUTO_INGEST_CACHE_DIR is None:
            if self.ENVIRONMENT == "production":
                default = Path("/tmp/regitra-auto-ingest")  # noqa: S108 — REQ-11 production default
            else:
                default = Path("./data/regitra-cache")
            # ``model_config`` does not set ``frozen=True``, so direct
            # assignment is supported; this is the same pattern other
            # ``mode="after"`` validators use across the codebase.
            object.__setattr__(self, "REGITRA_AUTO_INGEST_CACHE_DIR", default)
        return self


settings = Settings()  # type: ignore

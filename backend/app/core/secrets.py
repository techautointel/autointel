"""Secret resolution abstraction for runtime configuration.

Implements the ``SecretProvider`` contract per
``docs/specs/secrets-wiring/spec.md`` and ``design.md``.

This module deliberately does **not** import
``google.cloud.secretmanager`` at module top-level. The GCP library is
only pulled in lazily from within ``SecretManagerProvider`` (added in
T04) so that local-dev imports of this module never touch GCP code.

Module public surface:

- ``SecretProvider`` — ``Protocol`` describing the contract.
- ``REQUIRED_SECRETS`` / ``OPTIONAL_SECRETS`` — classification frozensets;
  the single source of truth consumed by all providers.
- ``MissingRequiredSecretError`` — raised when a required secret is
  absent at startup (local) or ``NotFound`` in Secret Manager (GCP).
- ``SecretAccessDeniedError`` — raised when Secret Manager returns
  ``PermissionDenied`` (distinct from missing-secret).
- ``secret_name_for`` — pure mapping from env-var-style name +
  environment slug to the Secret Manager resource slug.
- ``EnvSecretProvider`` — ``os.environ`` passthrough implementation used
  when ``ENVIRONMENT=local``.
- ``SecretManagerProvider`` — GCP Secret Manager implementation used
  when ``ENVIRONMENT`` is ``staging`` or ``production``. Lazy-imports
  ``google.cloud.secretmanager`` inside ``__init__`` so local-dev imports
  of this module never touch the GCP library.
"""

from __future__ import annotations

import os
from typing import Protocol, runtime_checkable

__all__ = [
    "OPTIONAL_SECRETS",
    "REQUIRED_SECRETS",
    "EnvSecretProvider",
    "MissingRequiredSecretError",
    "SecretAccessDeniedError",
    "SecretManagerProvider",
    "SecretProvider",
    "get_secret_provider",
    "secret_name_for",
]


# ---------------------------------------------------------------------------
# Canonical environment slugs (REQ-9).
# ---------------------------------------------------------------------------

_CANONICAL_ENVIRONMENTS: frozenset[str] = frozenset(
    {"local", "staging", "production"},
)
"""Accepted ``ENVIRONMENT`` slugs; matches Terraform workspace names.

Any value outside this set causes ``get_secret_provider`` to raise
``ValueError`` before any provider code path runs (REQ-9). Comparison is
case-sensitive — ``Production`` and ``prod`` are rejected.
"""


# ---------------------------------------------------------------------------
# Secret classification — source of truth for both providers.
# ---------------------------------------------------------------------------

REQUIRED_SECRETS: frozenset[str] = frozenset(
    {
        "DATABASE_URL",
        "REDIS_URL",
        "AUTH_SESSION_SECRET",
        "AUTH_ADMIN_SEED_PASSWORD",
    },
)
"""Secret keys that MUST resolve at startup; absence is a hard error."""

OPTIONAL_SECRETS: frozenset[str] = frozenset(
    {
        "SENTRY_DSN",
        "LOGFIRE_TOKEN",
    },
)
"""Secret keys whose absence resolves to ``None`` and does not raise."""


# ---------------------------------------------------------------------------
# Exceptions.
# ---------------------------------------------------------------------------


class MissingRequiredSecretError(RuntimeError):
    """Raised when a required secret is absent at startup.

    Message must include the env-var key and the provider class name,
    and (when applicable) the Secret Manager resource name. It MUST NOT
    include the secret value itself.
    """


class SecretAccessDeniedError(RuntimeError):
    """Raised when Secret Manager denies access to a secret.

    Distinct from ``MissingRequiredSecretError`` so operators can tell
    IAM misconfiguration apart from a missing-secret situation.
    """


# ---------------------------------------------------------------------------
# Protocol.
# ---------------------------------------------------------------------------


@runtime_checkable
class SecretProvider(Protocol):
    """Uniform interface for secret resolution across environments.

    Implementations return the raw secret value for ``env_var_name`` or
    raise ``MissingRequiredSecretError`` when the key is declared in
    ``REQUIRED_SECRETS`` and cannot be resolved. For keys in
    ``OPTIONAL_SECRETS`` a missing value resolves to ``None``.
    """

    def get(self, env_var_name: str) -> str | None: ...


# ---------------------------------------------------------------------------
# Naming.
# ---------------------------------------------------------------------------


def secret_name_for(env_var_name: str, env: str) -> str:
    """Map an env-var-style name to a Secret Manager resource slug.

    Convention: ``autointel-{env}-{kebab-name}`` where ``kebab-name`` is
    the env-var name lowercased with ``_`` replaced by ``-``.

    Examples
    --------
    >>> secret_name_for("SENTRY_DSN", "staging")
    'autointel-staging-sentry-dsn'
    >>> secret_name_for("DATABASE_URL", "production")
    'autointel-production-database-url'

    This function is the **sole** place the naming convention is
    encoded (REQ-4); all callers inside and outside the module must go
    through it.
    """
    kebab = env_var_name.lower().replace("_", "-")
    return f"autointel-{env}-{kebab}"


# ---------------------------------------------------------------------------
# Env provider (local branch).
# ---------------------------------------------------------------------------


class EnvSecretProvider:
    """``os.environ`` passthrough provider used in ``ENVIRONMENT=local``.

    Reads nothing from disk — whatever already populated the process
    environment (typically ``pydantic-settings`` or ``python-dotenv``
    loaded ``.env`` from higher up) is what this provider sees. Does
    NOT invoke any env-file loader itself (REQ-2).
    """

    def get(self, env_var_name: str) -> str | None:
        """Return ``os.environ[env_var_name]`` or apply required/optional
        policy for missing keys.

        - Key in ``REQUIRED_SECRETS`` and absent → raises
          ``MissingRequiredSecretError`` naming the key and this
          provider class (no value disclosure).
        - Key in ``OPTIONAL_SECRETS`` and absent → returns ``None``.
        - Any other absent key → returns ``None`` (conservative default;
          the caller decides how to treat unclassified keys).
        """
        value = os.environ.get(env_var_name)
        if value is not None:
            return value

        if env_var_name in REQUIRED_SECRETS:
            raise MissingRequiredSecretError(
                f"Required secret {env_var_name!r} is not set in the process"
                " environment (resolved via EnvSecretProvider). Populate it"
                " in your .env / environment before starting the backend.",
            )

        # OPTIONAL_SECRETS or unclassified → None.
        return None


# ---------------------------------------------------------------------------
# GCP Secret Manager provider (staging / production branch).
# ---------------------------------------------------------------------------


class SecretManagerProvider:
    """GCP Secret Manager provider used in ``staging`` / ``production``.

    The ``google.cloud.secretmanager`` and ``google.api_core.exceptions``
    imports are **lazy** — they happen inside ``__init__`` / ``get`` so
    that importing ``app.core.secrets`` in a local-dev context (or during
    unit test collection where those packages may be absent) does not
    pull in the GCP library at module-load time.

    Resource name format (REQ-3, REQ-4)::

        projects/{project_id}/secrets/autointel-{env}-{kebab-name}/versions/latest

    ``project_id`` is resolved from ``GCP_PROJECT_ID`` in the process
    environment unless passed explicitly by the factory / caller.
    """

    def __init__(
        self,
        env: str,
        project_id: str | None = None,
        client: object | None = None,
    ) -> None:
        # Lazy import — only pay the GCP dependency cost when actually
        # constructing a Secret Manager-backed provider.
        from google.cloud import secretmanager

        self._env = env
        resolved_project_id = project_id or os.environ.get("GCP_PROJECT_ID")
        if not resolved_project_id:
            raise MissingRequiredSecretError(
                "SecretManagerProvider requires a GCP project id; set the"
                " 'GCP_PROJECT_ID' environment variable or pass project_id"
                " explicitly to the constructor.",
            )
        self._project_id = resolved_project_id
        self._client = (
            client if client is not None else secretmanager.SecretManagerServiceClient()
        )

    def _resource_name(self, env_var_name: str) -> str:
        """Build the fully-qualified Secret Manager resource name."""
        secret_id = secret_name_for(env_var_name, self._env)
        return f"projects/{self._project_id}/secrets/{secret_id}/versions/latest"

    def get(self, env_var_name: str) -> str | None:
        """Resolve ``env_var_name`` via GCP Secret Manager.

        - On success returns the UTF-8 decoded payload.
        - ``NotFound`` for a key in ``REQUIRED_SECRETS`` →
          ``MissingRequiredSecretError`` (message includes key name,
          provider class name, and resource name; never the value).
        - ``NotFound`` for a key in ``OPTIONAL_SECRETS`` → ``None``.
        - ``PermissionDenied`` → ``SecretAccessDeniedError`` (message
          mentions ``permission`` and the resource name).
        """
        # Lazy import of the stable exception surface.
        from google.api_core import exceptions as gapi_exc

        resource_name = self._resource_name(env_var_name)
        try:
            response = self._client.access_secret_version(  # type: ignore[attr-defined]
                request={"name": resource_name},
            )
        except gapi_exc.PermissionDenied as exc:
            raise SecretAccessDeniedError(
                f"SecretManagerProvider denied permission to access"
                f" {env_var_name!r} at resource {resource_name!r}: IAM"
                f" misconfiguration — the active service account lacks"
                f" roles/secretmanager.secretAccessor on this secret."
                f" (underlying: {exc.__class__.__name__})",
            ) from exc
        except gapi_exc.NotFound as exc:
            if env_var_name in REQUIRED_SECRETS:
                raise MissingRequiredSecretError(
                    f"Required secret {env_var_name!r} not found in GCP"
                    f" Secret Manager (resolved via SecretManagerProvider"
                    f" at resource {resource_name!r}). Create the secret"
                    f" version via"
                    f" 'gcloud secrets versions add' before deploying.",
                ) from exc
            # OPTIONAL_SECRETS (or unclassified) → None.
            return None

        payload_bytes: bytes = response.payload.data
        return payload_bytes.decode("utf-8")


# ---------------------------------------------------------------------------
# Factory.
# ---------------------------------------------------------------------------


def get_secret_provider(environment: str) -> SecretProvider:
    """Return the ``SecretProvider`` appropriate for ``environment``.

    - ``"local"`` → ``EnvSecretProvider`` (``os.environ`` passthrough).
    - ``"staging"`` / ``"production"`` → ``SecretManagerProvider`` bound
      to the given env slug (so resource names resolve to
      ``autointel-{env}-*``).
    - Anything else (including ``"prod"``, ``"Production"``, ``""``) →
      ``ValueError`` whose message names the offending input and lists
      the sorted canonical set (REQ-9). The error is raised **before**
      any provider code path runs, so invalid slugs never reach the GCP
      client construction.
    """
    if environment not in _CANONICAL_ENVIRONMENTS:
        accepted = ", ".join(sorted(_CANONICAL_ENVIRONMENTS))
        raise ValueError(
            f"Invalid ENVIRONMENT value {environment!r}: must be one of"
            f" {{{accepted}}} (case-sensitive).",
        )
    if environment == "local":
        return EnvSecretProvider()
    return SecretManagerProvider(env=environment)

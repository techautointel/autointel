"""Unit tests for ``get_secret_provider`` factory (REQ-3, REQ-9).

Covers:

- ``local`` → ``EnvSecretProvider``
- ``staging`` / ``production`` → ``SecretManagerProvider`` bound to the
  correct env slug
- Invalid slugs (``prod``, ``Production``, ``""``) → ``ValueError`` whose
  message names the offender and lists the sorted canonical set
  ``{"local", "production", "staging"}``.

All GCP-backed constructions are patched so no credentials or network
are required; the ``SecretManagerProvider`` constructor's lazy import
of ``google.cloud.secretmanager`` is intercepted and a dummy project id
is injected via ``GCP_PROJECT_ID``.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


# REQ-3
def test_factory_local_returns_env_secret_provider() -> None:
    """REQ-3: ``ENVIRONMENT=local`` → ``EnvSecretProvider`` instance."""
    from app.core.secrets import (
        EnvSecretProvider,
        SecretManagerProvider,
        get_secret_provider,
    )

    provider = get_secret_provider("local")

    assert isinstance(provider, EnvSecretProvider)
    assert not isinstance(provider, SecretManagerProvider)


# REQ-3
def test_factory_staging_returns_secret_manager_provider_bound_to_staging() -> None:
    """REQ-3: ``ENVIRONMENT=staging`` → ``SecretManagerProvider`` with
    the env slug captured so resource names use ``autointel-staging-*``.
    """
    from app.core import secrets as secrets_mod

    mock_sm_module = MagicMock()
    mock_sm_module.SecretManagerServiceClient.return_value = MagicMock()

    with (
        patch.dict(
            "sys.modules",
            {
                "google.cloud.secretmanager": mock_sm_module,
                "google.cloud": MagicMock(secretmanager=mock_sm_module),
            },
        ),
        patch.dict("os.environ", {"GCP_PROJECT_ID": "test-project"}, clear=False),
    ):
        provider = secrets_mod.get_secret_provider("staging")

    assert isinstance(provider, secrets_mod.SecretManagerProvider)
    # The staging env slug must drive the resource name derivation.
    assert provider._resource_name("DATABASE_URL") == (
        "projects/test-project/secrets/autointel-staging-database-url/versions/latest"
    )


# REQ-3
def test_factory_production_returns_secret_manager_provider_bound_to_production() -> None:
    """REQ-3: ``ENVIRONMENT=production`` → ``SecretManagerProvider``
    with env slug ``production``."""
    from app.core import secrets as secrets_mod

    mock_sm_module = MagicMock()
    mock_sm_module.SecretManagerServiceClient.return_value = MagicMock()

    with (
        patch.dict(
            "sys.modules",
            {
                "google.cloud.secretmanager": mock_sm_module,
                "google.cloud": MagicMock(secretmanager=mock_sm_module),
            },
        ),
        patch.dict("os.environ", {"GCP_PROJECT_ID": "test-project"}, clear=False),
    ):
        provider = secrets_mod.get_secret_provider("production")

    assert isinstance(provider, secrets_mod.SecretManagerProvider)
    assert provider._resource_name("DATABASE_URL") == (
        "projects/test-project/secrets/autointel-production-database-url/versions/latest"
    )


# REQ-9
def test_factory_rejects_prod_shorthand_with_canonical_set_in_message() -> None:
    """REQ-9: ``prod`` is rejected; error names the offender and lists
    the canonical set."""
    from app.core.secrets import get_secret_provider

    with pytest.raises(ValueError) as excinfo:
        get_secret_provider("prod")

    msg = str(excinfo.value)
    assert "prod" in msg
    assert "local" in msg
    assert "staging" in msg
    assert "production" in msg


# REQ-9
def test_factory_is_case_sensitive_production_title_case_rejected() -> None:
    """REQ-9: ``Production`` (title-case) is rejected — only lowercase
    ``production`` is accepted."""
    from app.core.secrets import get_secret_provider

    with pytest.raises(ValueError) as excinfo:
        get_secret_provider("Production")

    msg = str(excinfo.value)
    assert "Production" in msg
    assert "local" in msg
    assert "staging" in msg
    assert "production" in msg


# REQ-9
def test_factory_rejects_empty_string_with_canonical_set_in_message() -> None:
    """REQ-9: empty string is rejected with the same canonical-set
    listing."""
    from app.core.secrets import get_secret_provider

    with pytest.raises(ValueError) as excinfo:
        get_secret_provider("")

    msg = str(excinfo.value)
    assert "local" in msg
    assert "staging" in msg
    assert "production" in msg

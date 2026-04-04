"""Unit tests for ``SecretManagerProvider`` (REQ-3, REQ-5 GCP, REQ-7).

All Secret Manager API calls in this test module are mocked via
``unittest.mock``. No real GCP credentials are required and no network
traffic is generated. CI must pass without ``GOOGLE_APPLICATION_CREDENTIALS``
set.

Resource-name format asserted by these tests:

    projects/{project_id}/secrets/autointel-{env}-{kebab-name}/versions/latest

``project_id`` is sourced from ``GCP_PROJECT_ID`` in the process
environment at ``SecretManagerProvider.__init__`` time (or passed
explicitly by the factory). The ``autointel-{env}-{kebab-name}`` fragment
is delegated to ``secret_name_for`` (single source of truth per REQ-4).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


# REQ-3
def test_manager_provider_happy_path_decodes_and_calls_client_once() -> None:
    """REQ-3: one ``access_secret_version`` per ``get``; resource name
    derived from ``secret_name_for`` and project id; payload decoded
    UTF-8."""
    from app.core import secrets as secrets_mod

    mock_client_instance = MagicMock()
    mock_response = MagicMock()
    mock_response.payload.data = b"secret-value"
    mock_client_instance.access_secret_version.return_value = mock_response

    mock_client_cls = MagicMock(return_value=mock_client_instance)

    with (
        patch(
            "google.cloud.secretmanager.SecretManagerServiceClient",
            mock_client_cls,
        ),
        patch.dict("os.environ", {"GCP_PROJECT_ID": "autointel-staging"}, clear=False),
    ):
        provider = secrets_mod.SecretManagerProvider(env="staging")
        value = provider.get("DATABASE_URL")

    assert value == "secret-value"
    # Client constructed exactly once during provider __init__.
    assert mock_client_cls.call_count == 1
    # Exactly one access_secret_version call for the one .get().
    assert mock_client_instance.access_secret_version.call_count == 1
    call_kwargs = mock_client_instance.access_secret_version.call_args.kwargs
    call_args = mock_client_instance.access_secret_version.call_args.args
    # Accept either kwargs-style request={"name": ...} or name=...
    resource_name = (
        call_kwargs.get("request", {}).get("name")
        if "request" in call_kwargs
        else call_kwargs.get("name")
    )
    if resource_name is None and call_args:
        first = call_args[0]
        if isinstance(first, dict):
            resource_name = first.get("name")
        else:
            resource_name = getattr(first, "name", None)
    assert resource_name == (
        "projects/autointel-staging/secrets/"
        "autointel-staging-database-url/versions/latest"
    )


# REQ-5
def test_manager_provider_required_secret_not_found_raises_missing_required() -> None:
    """REQ-5 (GCP branch): ``NotFound`` on a REQUIRED key raises
    ``MissingRequiredSecretError`` whose message names the env-var, the
    provider class, and the fully-qualified resource name."""
    from google.api_core import exceptions as gapi_exc

    from app.core import secrets as secrets_mod

    mock_client_instance = MagicMock()
    mock_client_instance.access_secret_version.side_effect = gapi_exc.NotFound(
        "secret not found",
    )
    mock_client_cls = MagicMock(return_value=mock_client_instance)

    with (
        patch(
            "google.cloud.secretmanager.SecretManagerServiceClient",
            mock_client_cls,
        ),
        patch.dict("os.environ", {"GCP_PROJECT_ID": "autointel-staging"}, clear=False),
    ):
        provider = secrets_mod.SecretManagerProvider(env="staging")
        with pytest.raises(secrets_mod.MissingRequiredSecretError) as exc_info:
            provider.get("DATABASE_URL")

    msg = str(exc_info.value)
    assert "DATABASE_URL" in msg
    assert "SecretManagerProvider" in msg
    assert (
        "projects/autointel-staging/secrets/autointel-staging-database-url/versions/latest"
        in msg
    )


# REQ-6
def test_manager_provider_optional_secret_not_found_returns_none() -> None:
    """REQ-6 (GCP branch): ``NotFound`` on an OPTIONAL key returns
    ``None`` and does not raise."""
    from google.api_core import exceptions as gapi_exc

    from app.core import secrets as secrets_mod

    mock_client_instance = MagicMock()
    mock_client_instance.access_secret_version.side_effect = gapi_exc.NotFound(
        "secret not found",
    )
    mock_client_cls = MagicMock(return_value=mock_client_instance)

    with (
        patch(
            "google.cloud.secretmanager.SecretManagerServiceClient",
            mock_client_cls,
        ),
        patch.dict("os.environ", {"GCP_PROJECT_ID": "autointel-staging"}, clear=False),
    ):
        provider = secrets_mod.SecretManagerProvider(env="staging")
        result = provider.get("SENTRY_DSN")

    assert result is None


# REQ-7
def test_manager_provider_permission_denied_raises_access_denied() -> None:
    """REQ-7: ``PermissionDenied`` maps to ``SecretAccessDeniedError``
    with a message that mentions ``permission`` (case-insensitive) and
    includes the resource name. Distinct from missing-secret error."""
    from google.api_core import exceptions as gapi_exc

    from app.core import secrets as secrets_mod

    mock_client_instance = MagicMock()
    mock_client_instance.access_secret_version.side_effect = gapi_exc.PermissionDenied(
        "caller does not have permission",
    )
    mock_client_cls = MagicMock(return_value=mock_client_instance)

    with (
        patch(
            "google.cloud.secretmanager.SecretManagerServiceClient",
            mock_client_cls,
        ),
        patch.dict("os.environ", {"GCP_PROJECT_ID": "autointel-prod"}, clear=False),
    ):
        provider = secrets_mod.SecretManagerProvider(env="production")
        with pytest.raises(secrets_mod.SecretAccessDeniedError) as exc_info:
            provider.get("DATABASE_URL")

    msg = str(exc_info.value)
    assert "permission" in msg.lower()
    assert (
        "projects/autointel-prod/secrets/autointel-production-database-url/versions/latest"
        in msg
    )
    # Distinguishable from MissingRequiredSecretError.
    assert not isinstance(exc_info.value, secrets_mod.MissingRequiredSecretError)


# REQ-3
def test_manager_provider_decodes_utf8_non_ascii_payload() -> None:
    """REQ-3: payload bytes are decoded as UTF-8 for non-ASCII input
    (e.g. Lithuanian diacritics). Proves the provider is not doing
    ``.decode('ascii')`` or ``str()``."""
    from app.core import secrets as secrets_mod

    # Lithuanian + emoji round-trip through UTF-8.
    non_ascii_value = "slaptažodis-ąčęėįšųūž-🔐"
    mock_client_instance = MagicMock()
    mock_response = MagicMock()
    mock_response.payload.data = non_ascii_value.encode("utf-8")
    mock_client_instance.access_secret_version.return_value = mock_response
    mock_client_cls = MagicMock(return_value=mock_client_instance)

    with (
        patch(
            "google.cloud.secretmanager.SecretManagerServiceClient",
            mock_client_cls,
        ),
        patch.dict("os.environ", {"GCP_PROJECT_ID": "autointel-staging"}, clear=False),
    ):
        provider = secrets_mod.SecretManagerProvider(env="staging")
        value = provider.get("AUTH_SESSION_SECRET")

    assert value == non_ascii_value

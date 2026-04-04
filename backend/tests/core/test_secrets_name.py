"""Unit tests for ``app.core.secrets.secret_name_for``.

Covers REQ-4: env-var-style names map to Secret Manager resource slugs
of the form ``autointel-{env}-{kebab-name}``. The function is pure and
is the sole place the naming convention is encoded.
"""

from __future__ import annotations

import pytest


# REQ-4
@pytest.mark.parametrize(
    ("env_var", "env", "expected"),
    [
        ("SENTRY_DSN", "staging", "autointel-staging-sentry-dsn"),
        ("DATABASE_URL", "production", "autointel-production-database-url"),
        (
            "AUTH_ADMIN_SEED_PASSWORD",
            "local",
            "autointel-local-auth-admin-seed-password",
        ),
    ],
)
def test_secret_name_for_maps_env_var_to_resource_slug(
    env_var: str,
    env: str,
    expected: str,
) -> None:
    """REQ-4: table-driven mapping check."""
    from app.core.secrets import secret_name_for

    assert secret_name_for(env_var, env) == expected


# REQ-4
def test_secret_name_for_is_pure_and_idempotent() -> None:
    """REQ-4: calling with the same inputs repeatedly yields the same
    output (no hidden state, no mutation)."""
    from app.core.secrets import secret_name_for

    first = secret_name_for("DATABASE_URL", "staging")
    second = secret_name_for("DATABASE_URL", "staging")
    assert first == second == "autointel-staging-database-url"

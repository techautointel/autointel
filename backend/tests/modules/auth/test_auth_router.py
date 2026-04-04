"""Smoke test — REQ-2 / REQ-5 for the `auth` bounded-context router.

Asserts the module exposes a correctly-configured `APIRouter` (REQ-2) and
that the mount point is live, returning a heartbeat payload confirming the
router is wired under `/api/v1/auth/` (REQ-5).

This module's scope remains scaffold-only — no login / registration /
session-cookie / `fastapi-users` integration. Real flow logic lands in the
future `auth-foundation` spec (AUTH-1..AUTH-4 in `docs/features.md`).
"""

from __future__ import annotations

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.main import app
from app.modules.auth.routes import router


def test_auth_router_is_api_router() -> None:
    """REQ-2: the module exposes a module-level `router` of type `APIRouter`."""
    assert isinstance(router, APIRouter)


def test_auth_router_prefix_is_slash_auth() -> None:
    """REQ-2: `router.prefix == "/auth"`."""
    assert router.prefix == "/auth"


def test_auth_router_tags_contain_auth() -> None:
    """REQ-2: `"auth" in router.tags`."""
    assert router.tags is not None
    assert "auth" in router.tags


@pytest.mark.xfail(
    reason=(
        "Replaced by auth-foundation T09: the /api/v1/auth/ heartbeat was "
        "removed when the real fastapi-users auth router (login/logout) was "
        "mounted. Kept as xfail to preserve the backend-modular-layout audit "
        "trail; the real auth router coverage lives in test_routes_skeleton.py."
    ),
    strict=True,
)
def test_auth_mount_point_returns_heartbeat() -> None:
    """REQ-5 (backend-modular-layout, superseded): `GET /api/v1/auth/` heartbeat.

    The scaffold heartbeat from the backend-modular-layout spec has been
    replaced by auth-foundation's login/logout endpoints; this test is
    kept as ``xfail(strict=True)`` so a regression that brought back a
    GET /auth/ route would be surfaced.
    """
    client = TestClient(app)
    response = client.get("/api/v1/auth/")
    assert response.status_code == 200
    assert response.json() == {"module": "auth", "status": "ok"}

"""Smoke test — REQ-2 / REQ-5 for the `recommendations` bounded-context router.

Asserts the module exposes a correctly-configured `APIRouter` (REQ-2) and
that the mount point is live, returning a heartbeat payload confirming the
router is wired under `/api/v1/recommendations/` (REQ-5).
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.main import app
from app.modules.recommendations.routes import router


def test_recommendations_router_is_api_router() -> None:
    """REQ-2: the module exposes a module-level `router` of type `APIRouter`."""
    assert isinstance(router, APIRouter)


def test_recommendations_router_prefix_is_slash_recommendations() -> None:
    """REQ-2: `router.prefix == "/recommendations"`."""
    assert router.prefix == "/recommendations"


def test_recommendations_router_tags_contain_recommendations() -> None:
    """REQ-2: `"recommendations" in router.tags`."""
    assert router.tags is not None
    assert "recommendations" in router.tags


def test_recommendations_mount_point_returns_heartbeat() -> None:
    """REQ-5: `GET /api/v1/recommendations/` returns 200 with the heartbeat payload.

    Proves the router is mounted under `/api/v1/recommendations` (not a
    tautological 404, which FastAPI returns for any unknown path regardless
    of mount state).
    """
    client = TestClient(app)
    response = client.get("/api/v1/recommendations/")
    assert response.status_code == 200
    assert response.json() == {"module": "recommendations", "status": "ok"}

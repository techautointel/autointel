"""Smoke test — REQ-2 / REQ-5 for the `ingestion` bounded-context router.

Asserts the module exposes a correctly-configured `APIRouter` (REQ-2) and
that the mount point is live, returning a heartbeat payload confirming the
router is wired under `/api/v1/ingestion/` (REQ-5).
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.main import app
from app.modules.ingestion.routes import router


def test_ingestion_router_is_api_router() -> None:
    """REQ-2: the module exposes a module-level `router` of type `APIRouter`."""
    assert isinstance(router, APIRouter)


def test_ingestion_router_prefix_is_slash_ingestion() -> None:
    """REQ-2: `router.prefix == "/ingestion"`."""
    assert router.prefix == "/ingestion"


def test_ingestion_router_tags_contain_ingestion() -> None:
    """REQ-2: `"ingestion" in router.tags`."""
    assert router.tags is not None
    assert "ingestion" in router.tags


def test_ingestion_mount_point_returns_heartbeat() -> None:
    """REQ-5: `GET /api/v1/ingestion/` returns 200 with the heartbeat payload.

    Proves the router is mounted under `/api/v1/ingestion` (not a tautological
    404, which FastAPI returns for any unknown path regardless of mount state).
    """
    client = TestClient(app)
    response = client.get("/api/v1/ingestion/")
    assert response.status_code == 200
    assert response.json() == {"module": "ingestion", "status": "ok"}

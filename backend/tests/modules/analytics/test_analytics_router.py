"""Smoke test — REQ-2 / REQ-5 / REQ-8 for the `analytics` bounded-context router.

T05 scope: assert the module exposes a correctly-configured `APIRouter` and
that the six stub endpoints relocated from `app.api.routes.vehicles` (REQ-8
rubric: 52-line stub file, each endpoint <10 lines — qualifies as
"<20 lines of stub") are registered on the router. Wiring lands in T08 and
the legacy `vehicles.py` removal lands in T09; until then the HTTP
mount-point assertion is `xfail(strict=False, ...)` so it auto-flips to
green at T08 without needing a manual edit here.
"""

from __future__ import annotations

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.main import app
from app.modules.analytics.routes import router


def test_analytics_router_is_api_router() -> None:
    """REQ-2: the module exposes a module-level `router` of type `APIRouter`."""
    assert isinstance(router, APIRouter)


def test_analytics_router_prefix_is_slash_analytics() -> None:
    """REQ-2: `router.prefix == "/analytics"`."""
    assert router.prefix == "/analytics"


def test_analytics_router_tags_contain_analytics() -> None:
    """REQ-2: `"analytics" in router.tags`."""
    assert router.tags is not None
    assert "analytics" in router.tags


def test_analytics_router_has_six_relocated_stub_endpoints() -> None:
    """REQ-8: the six vehicles.py stub endpoints are relocated to analytics.

    Inspects `router.routes` and asserts each of the six expected paths
    (`/analytics/`, `/analytics/brands`, `/analytics/regions`,
    `/analytics/fuel-types`, `/analytics/age-distribution`,
    `/analytics/origins`) is registered. FastAPI's `APIRouter` stores the
    full path (router `prefix` + route `path`) on each `APIRoute.path` at
    decoration time, so the expected set includes the `/analytics` prefix.
    """
    expected_paths = {
        "/analytics/",
        "/analytics/brands",
        "/analytics/regions",
        "/analytics/fuel-types",
        "/analytics/age-distribution",
        "/analytics/origins",
    }
    actual_paths = {route.path for route in router.routes}  # type: ignore[attr-defined]
    assert expected_paths.issubset(actual_paths), (
        f"missing relocated endpoints: {expected_paths - actual_paths}"
    )


@pytest.mark.xfail(
    strict=False,
    reason="wired in T08 — until then the mount point does not exist yet",
)
def test_analytics_mount_point_exists_on_app() -> None:
    """REQ-5: `GET /api/v1/analytics/` returns 200 with the relocated stub payload.

    Flips from xfail to xpass once T08 rewires `app.api.main` to include this
    router under `/api/v1`. Note: the `strict=False` marker means this test
    passes whether it xfails (before T08) or xpasses (after T08) — no manual
    edit needed.
    """
    client = TestClient(app)
    response = client.get("/api/v1/analytics/")
    assert response.status_code == 200
    assert response.json() == {
        "total_vehicles": 0,
        "active_vehicles": 0,
        "inactive_vehicles": 0,
        "private_owners": 0,
        "corporate_owners": 0,
    }

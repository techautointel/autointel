"""T09 gate: legacy `vehicles` route and module are removed (REQ-8).

The six stub endpoints originally living at `backend/app/api/routes/vehicles.py`
were relocated to `backend/app/modules/analytics/routes.py` at T05. T08 wired
the new `analytics` router into `api_router` under `/api/v1/analytics`. T09
now removes the legacy mount and deletes the legacy file. This test pins the
end-state:

- `GET /api/v1/vehicles/` → 404 (legacy mount gone).
- `GET /api/v1/analytics/` → 200 with the expected stub payload shape
  (relocated `get_vehicles_summary` stub lives at the new prefix).
"""

from fastapi.testclient import TestClient

from app.main import app


def test_legacy_vehicles_prefix_returns_404() -> None:
    """REQ-8: the legacy `/api/v1/vehicles/*` mount no longer exists."""
    client = TestClient(app)
    response = client.get("/api/v1/vehicles/")
    assert response.status_code == 404, (
        "Expected /api/v1/vehicles/ to be 404 after T09 removed the legacy "
        f"mount, got {response.status_code}."
    )


def test_analytics_root_returns_relocated_stub_payload() -> None:
    """REQ-8: the relocated summary stub is reachable at /api/v1/analytics/."""
    client = TestClient(app)
    response = client.get("/api/v1/analytics/")
    assert response.status_code == 200, (
        "Expected /api/v1/analytics/ to be 200 (relocated stub), got "
        f"{response.status_code}."
    )
    assert response.json() == {
        "total_vehicles": 0,
        "active_vehicles": 0,
        "inactive_vehicles": 0,
        "private_owners": 0,
        "corporate_owners": 0,
    }

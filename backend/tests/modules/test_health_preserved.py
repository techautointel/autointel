"""Regression test — REQ-9 guard for backend-modular-layout spec.

After T08 rewires `app.api.main` to include the four module routers under
`/api/v1/<context>`, the pre-existing `/api/v1/utils/health-check/` route must
remain reachable and return HTTP 200 with the same `{"status": "ok"}` payload.
Per REQ-8 open-question-4 resolution, the health-check route is deliberately
**kept at its current `backend/app/api/utils/` location** for backward
compatibility — moving it to `core/health.py` is a potential follow-up spec.
"""

from fastapi.testclient import TestClient

from app.main import app


def test_health_check_still_returns_200() -> None:
    """REQ-9: `/api/v1/utils/health-check/` survives the module-router rewire."""
    client = TestClient(app)
    response = client.get("/api/v1/utils/health-check/")
    assert response.status_code == 200
    body = response.json()
    # Updated by redis-setup spec REQ-4: payload gained a "redis" field
    assert body["status"] == "ok"

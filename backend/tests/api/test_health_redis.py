"""REQ-4: /api/v1/utils/health-check/ exposes Redis reachability.

The endpoint always returns HTTP 200 for MVP; the payload gains a single-string
`redis` field whose value is `"ok"` when `ping_cache` returns True, otherwise
`"unreachable"`. The `REDIS_PASSWORD` value must never leak into the response
body or log records.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.main import app

HEALTH_URL = "/api/v1/utils/health-check/"


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_health_check_includes_redis_ok_when_pingable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-4 bullet 1: redis=ok when ping_cache returns True."""
    monkeypatch.setattr(
        "app.api.routes.health.ping_cache",
        AsyncMock(return_value=True),
    )

    response = client.get(HEALTH_URL)

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "redis": "ok"}


def test_health_check_reports_unreachable_when_ping_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-4 bullet 2: redis=unreachable when ping False (still HTTP 200)."""
    monkeypatch.setattr(
        "app.api.routes.health.ping_cache",
        AsyncMock(return_value=False),
    )

    response = client.get(HEALTH_URL)

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "redis": "unreachable"}


def test_health_check_does_not_leak_redis_password(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-4 bullet 3: REDIS_PASSWORD must not appear in response body or logs."""
    canary = "super-secret-leak-canary"
    monkeypatch.setenv("REDIS_PASSWORD", canary)
    monkeypatch.setattr(
        "app.api.routes.health.ping_cache",
        AsyncMock(return_value=False),
    )

    with caplog.at_level(logging.WARNING):
        response = client.get(HEALTH_URL)

    assert canary not in response.text
    for record in caplog.records:
        assert canary not in record.getMessage()

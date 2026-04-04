"""REQ-5: /api/v1/utils/observability-status/ reports SDK init state without secrets.

Response shape:
    {
      "sentry": {"initialized": bool, "environment": str, "release": str|null,
                 "dsn": "configured"|"unconfigured"},
      "logfire": {"initialized": bool, "environment": str,
                  "token": "configured"|"unconfigured"}
    }

The endpoint must never echo the raw DSN or token value (secret-bearing fields
reduced to literal ``"configured"`` / ``"unconfigured"``). HTTP 200 in both
initialized and un-initialized states.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import app.core.observability as observability
from app.main import app

STATUS_URL = "/api/v1/utils/observability-status/"


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_observability_status_shape_and_no_secret_leak(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-5: configured branch — shape matches spec and no secret value leaks."""
    monkeypatch.setenv("SENTRY_DSN", "https://SENTINEL_DSN_VALUE@o0.example.com/0")
    monkeypatch.setenv("LOGFIRE_TOKEN", "SENTINEL_TOKEN_VALUE")
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("GIT_SHA", "abc1234")

    monkeypatch.setattr(observability.sentry_sdk, "init", MagicMock())
    monkeypatch.setattr(observability.logfire, "configure", MagicMock())
    observability.init_observability()

    response = client.get(STATUS_URL)

    assert response.status_code == 200
    body = response.json()

    # Shape assertions
    assert set(body.keys()) == {"sentry", "logfire"}
    assert set(body["sentry"].keys()) == {
        "initialized",
        "environment",
        "release",
        "dsn",
    }
    assert set(body["logfire"].keys()) == {
        "initialized",
        "environment",
        "token",
    }

    # Configured branch values
    assert body["sentry"]["dsn"] == "configured"
    assert body["logfire"]["token"] == "configured"
    assert body["sentry"]["initialized"] is True
    assert body["logfire"]["initialized"] is True

    # Secret-leak guards
    assert "SENTINEL_DSN_VALUE" not in response.text
    assert "SENTINEL_TOKEN_VALUE" not in response.text


def test_observability_status_unconfigured_branch(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-5: unconfigured branch — both SDKs report uninitialized + unconfigured."""
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.delenv("LOGFIRE_TOKEN", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "local")

    monkeypatch.setattr(observability.sentry_sdk, "init", MagicMock())
    monkeypatch.setattr(observability.logfire, "configure", MagicMock())
    observability.init_observability()

    response = client.get(STATUS_URL)

    assert response.status_code == 200
    body = response.json()

    assert body["sentry"]["dsn"] == "unconfigured"
    assert body["logfire"]["token"] == "unconfigured"
    assert body["sentry"]["initialized"] is False
    assert body["logfire"]["initialized"] is False


# ---------------------------------------------------------------------------
# T08 — Cross-REQ integration matrix
# ---------------------------------------------------------------------------


def test_full_req_matrix_local_dev_noop(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T08: REQ-1 + REQ-2 + REQ-5 + REQ-6 no-op path green together.

    Validates the default local-dev posture (no credentials present) in a
    single flow:

    - REQ-1: ``sentry_sdk.init`` is never called when ``SENTRY_DSN`` is unset.
    - REQ-2: ``logfire.configure`` is never called when ``LOGFIRE_TOKEN`` is unset.
    - REQ-6: ``init_observability()`` completes without raising under the
      no-op path (defensive boot guard).
    - REQ-5: the status endpoint returns HTTP 200 with both SDKs reporting
      ``initialized=False`` and their secret-bearing fields set to
      ``"unconfigured"``.
    """
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.delenv("LOGFIRE_TOKEN", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "local")

    sentry_init = MagicMock()
    logfire_configure = MagicMock()
    monkeypatch.setattr(observability.sentry_sdk, "init", sentry_init)
    monkeypatch.setattr(observability.logfire, "configure", logfire_configure)

    # REQ-6: must not raise under the no-op path.
    observability.init_observability()

    # REQ-1 / REQ-2: neither SDK is invoked when credentials are absent.
    assert sentry_init.call_count == 0
    assert logfire_configure.call_count == 0

    # REQ-5: status endpoint reports the unconfigured snapshot.
    response = client.get(STATUS_URL)
    assert response.status_code == 200
    body = response.json()

    assert body["sentry"]["dsn"] == "unconfigured"
    assert body["sentry"]["initialized"] is False
    assert body["logfire"]["token"] == "unconfigured"
    assert body["logfire"]["initialized"] is False


def test_full_req_matrix_fully_configured(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T08: REQ-1 + REQ-2 + REQ-3 + REQ-4 + REQ-5 configured path green together.

    Validates the fully-configured production-like posture in a single flow:

    - REQ-1: ``sentry_sdk.init`` is called exactly once when ``SENTRY_DSN`` set.
    - REQ-3: captured Sentry kwargs match the spec-mandated values
      (``send_default_pii=False``, ``traces_sample_rate=0.1``,
      ``profiles_sample_rate=0.1``, ``environment``, ``release`` from
      ``GIT_SHA``).
    - REQ-2: ``logfire.configure`` is called exactly once when token is set.
    - REQ-4: captured Logfire kwargs include ``environment``, head-sampling
      via ``SamplingOptions``, and the six ``PII_SCRUB_PATTERNS`` patterns
      wired through ``ScrubbingOptions``.
    - REQ-5: status endpoint reports ``initialized=True`` for both SDKs and
      the sentinel secret values never appear in the response body.
    """
    monkeypatch.setenv("SENTRY_DSN", "https://SENTINEL_DSN_VALUE@o0.example.com/0")
    monkeypatch.setenv("LOGFIRE_TOKEN", "SENTINEL_TOKEN_VALUE")
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("GIT_SHA", "abc1234")

    sentry_init = MagicMock()
    logfire_configure = MagicMock()
    monkeypatch.setattr(observability.sentry_sdk, "init", sentry_init)
    monkeypatch.setattr(observability.logfire, "configure", logfire_configure)

    observability.init_observability()

    # REQ-1: Sentry initialized once.
    assert sentry_init.call_count == 1
    sentry_kwargs = sentry_init.call_args.kwargs
    # REQ-3: Sentry kwargs match the spec.
    assert sentry_kwargs["send_default_pii"] is False
    assert sentry_kwargs["traces_sample_rate"] == 0.1
    assert sentry_kwargs["profiles_sample_rate"] == 0.1
    assert sentry_kwargs["environment"] == "local"
    assert sentry_kwargs["release"] == "abc1234"

    # REQ-2: Logfire initialized once.
    assert logfire_configure.call_count == 1
    logfire_kwargs = logfire_configure.call_args.kwargs
    # REQ-4: Logfire kwargs include environment + head sampling + scrubbing.
    assert logfire_kwargs["environment"] == "local"
    assert logfire_kwargs["sampling"].head == 0.1
    scrubbing = logfire_kwargs["scrubbing"]
    patterns = list(scrubbing.extra_patterns or [])
    for expected in observability.PII_SCRUB_PATTERNS:
        assert expected in patterns, f"missing PII scrub pattern: {expected}"

    # REQ-5: status endpoint shape + no secret leak.
    response = client.get(STATUS_URL)
    assert response.status_code == 200
    body = response.json()
    assert body["sentry"]["dsn"] == "configured"
    assert body["sentry"]["initialized"] is True
    assert body["logfire"]["token"] == "configured"
    assert body["logfire"]["initialized"] is True
    assert "SENTINEL_DSN_VALUE" not in response.text
    assert "SENTINEL_TOKEN_VALUE" not in response.text

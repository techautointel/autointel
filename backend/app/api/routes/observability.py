"""REQ-5: operator-facing observability status endpoint.

GET ``/api/v1/utils/observability-status/`` returns a JSON payload describing
whether each SDK is initialized, without exposing the DSN or token. The
response schema is ``ObservabilityStatus``; secret-bearing fields are reduced
to the literal tokens ``"configured"`` / ``"unconfigured"``.

Auth posture: this route is **temporarily open**. Once ``auth-foundation``
lands, the route will be gated behind ``require_superuser`` — the flip is
owned by that spec. Do not add auth here.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.observability import get_observability_status

router = APIRouter()


class SDKSentryStatus(BaseModel):
    initialized: bool
    environment: str
    release: str | None
    dsn: Literal["configured", "unconfigured"]


class SDKLogfireStatus(BaseModel):
    initialized: bool
    environment: str
    token: Literal["configured", "unconfigured"]


class ObservabilityStatus(BaseModel):
    sentry: SDKSentryStatus
    logfire: SDKLogfireStatus


# TODO(auth-foundation): gate behind require_superuser
@router.get(
    "/observability-status/",
    tags=["utils"],
    response_model=ObservabilityStatus,
)
def observability_status() -> ObservabilityStatus:
    """Return the secret-free observability init snapshot (REQ-5)."""
    snapshot = get_observability_status()
    return ObservabilityStatus.model_validate(snapshot)

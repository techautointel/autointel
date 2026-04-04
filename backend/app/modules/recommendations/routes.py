"""Recommendations bounded-context router.

Module-level `APIRouter` with prefix `/recommendations` and tag
`recommendations`, per REQ-2 of the backend-modular-layout spec. No endpoints
yet — real recommendation routes land in the AI-* feature specs. This file
only establishes the mount point so the autonomous loop can target
`backend/app/modules/recommendations/**` as a load-bearing Boundary glob.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("/")
def module_info() -> dict[str, str]:
    """Module heartbeat probe — confirms the router is mounted."""
    return {"module": "recommendations", "status": "ok"}

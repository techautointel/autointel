"""Ingestion bounded-context router.

Module-level `APIRouter` with prefix `/ingestion` and tag `ingestion`, per
REQ-2 of the backend-modular-layout spec. No endpoints yet — real ingestion
routes land in the DL-* feature specs. This file only establishes the mount
point so the autonomous loop can target `backend/app/modules/ingestion/**`
as a load-bearing Boundary glob.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.get("/")
def module_info() -> dict[str, str]:
    """Module heartbeat probe — confirms the router is mounted."""
    return {"module": "ingestion", "status": "ok"}

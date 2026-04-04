from fastapi import APIRouter

from app.core.redis import ping_cache

router = APIRouter()


@router.get("/health-check/", tags=["utils"])
async def health_check() -> dict:
    """Liveness probe (REQ-4).

    Always returns HTTP 200. Includes a `redis` reachability field: `"ok"` if
    DB 0 responds to PING within the configured timeout, `"unreachable"`
    otherwise. Errors are logged inside `ping_cache`; no stack trace or
    password material leaks into the response body.
    """
    redis_reachable = await ping_cache()
    return {
        "status": "ok",
        "redis": "ok" if redis_reachable else "unreachable",
    }

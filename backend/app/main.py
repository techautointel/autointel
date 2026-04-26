from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware

from app.api.main import api_router
from app.core.config import settings
from app.core.observability import init_observability
from app.modules.auth.rate_limit import close_rate_limiter, init_rate_limiter

# Frontend SPA bundle baked into the production image at /app/static.
# Absent during local backend-only dev (frontend runs separately on :5173
# and proxies /api/* to :8000) — the mount is gated on existence.
_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def custom_generate_unique_id(route: APIRoute) -> str:
    if route.tags:
        return f"{route.tags[0]}-{route.name}"
    return route.name


# Observability bootstrap — env-gated Sentry + Logfire init. Silent no-op in
# local dev when neither credential is set; see app.core.observability.
init_observability()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """FastAPI lifespan: bring up / tear down the auth rate limiter.

    auth-foundation T08 (REQ-11): ``init_rate_limiter`` opens the
    Redis client backing the login route's ``RateLimiter``; the
    shutdown branch closes it idempotently. Keep this hook minimal —
    additional startup work (Celery wiring, etc.) belongs to other
    specs' lifespan extensions.
    """
    await init_rate_limiter()
    try:
        yield
    finally:
        await close_rate_limiter()


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    generate_unique_id_function=custom_generate_unique_id,
    lifespan=lifespan,
)

if settings.all_cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.all_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(api_router, prefix=settings.API_V1_STR)


# Frontend SPA serving — only mounted when the build is present in the
# image (production). Routes registered AFTER api_router so /api/v1/*
# wins. The catch-all returns index.html for client-side routing
# fallback.
if _STATIC_DIR.is_dir():
    _ASSETS_DIR = _STATIC_DIR / "assets"
    if _ASSETS_DIR.is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=str(_ASSETS_DIR)),
            name="assets",
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> FileResponse:
        # Serve any real file at the static root (favicon.ico, logo.png,
        # autointel.png, manifest.webmanifest, etc.) directly; otherwise
        # return index.html so the SPA router resolves the path.
        candidate = _STATIC_DIR / full_path
        if (
            full_path
            and candidate.is_file()
            and candidate.resolve().is_relative_to(_STATIC_DIR.resolve())
        ):
            return FileResponse(candidate)
        return FileResponse(_STATIC_DIR / "index.html")

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.middleware.cors import CORSMiddleware

from app.api.main import api_router
from app.core.config import settings
from app.core.observability import init_observability
from app.modules.auth.rate_limit import close_rate_limiter, init_rate_limiter


def custom_generate_unique_id(route: APIRoute) -> str:
    return f"{route.tags[0]}-{route.name}"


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

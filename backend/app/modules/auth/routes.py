"""Auth bounded-context router — auth-foundation T09.

Replaces the scaffold heartbeat from the backend-modular-layout spec
with the real fastapi-users auth + login-rate-limited wiring:

* ``POST /auth/login`` — fastapi-users login, guarded by the
  ``login_rate_limiter`` dependency (REQ-11 route binding; 5 attempts /
  60 seconds, Redis-backed per T08).
* ``POST /auth/logout`` — fastapi-users logout (REQ-5 / REQ-6); NOT
  rate-limited — legitimate session cleanup must never be blocked.

The companion ``users_router`` (``/users/me`` + per-id endpoints from
``fastapi_users.get_users_router``) is exported here and mounted by
``app.api.main``.

Design note on rate-limit binding (REQ-11 surgical scope): fastapi-users'
``get_auth_router(auth_backend)`` mounts ``/login`` and ``/logout`` on
the same sub-router, so using ``include_router(..., dependencies=[...])``
would attach the limiter to BOTH endpoints. Instead we iterate the
library router's routes and manually re-register each one on the local
router with endpoint-specific dependency lists — login gets the limiter,
logout does not. This keeps the limiter's surface surgical and makes
the wiring observable via ``route.dependant.dependencies`` (which the
T09 contract test asserts against).

Import discipline: no DB / Redis side effects at import time. Redis
init happens only in the FastAPI ``lifespan`` hook wired in
``app.main`` (T08).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.routing import APIRoute

from app.modules.auth.deps import auth_backend, fastapi_users
from app.modules.auth.rate_limit import login_rate_limiter
from app.modules.auth.schemas import UserRead, UserUpdate


def _build_auth_router() -> APIRouter:
    """Rebuild fastapi-users' auth router with login-only rate-limiting.

    fastapi-users exposes both ``/login`` and ``/logout`` on one router;
    REQ-11 requires the 5/60 limiter on login only. Walk the library
    router's ``APIRoute`` entries and re-add each one to our local
    ``APIRouter`` with a per-endpoint dependency list.
    """
    router = APIRouter(prefix="/auth", tags=["auth"])
    source = fastapi_users.get_auth_router(auth_backend)

    for route in source.routes:
        if not isinstance(route, APIRoute):  # pragma: no cover — library-only
            continue

        # REQ-11: only /login carries the limiter. Logout must remain
        # unrate-limited so legitimate session cleanup is never blocked.
        extra_deps: list = []
        if route.path == "/login":
            extra_deps.append(Depends(login_rate_limiter))

        router.add_api_route(
            path=route.path,
            endpoint=route.endpoint,
            methods=list(route.methods or ()),
            name=route.name,
            dependencies=extra_deps or None,
            responses=route.responses,
            status_code=route.status_code,
            response_model=route.response_model,
            summary=route.summary,
            description=route.description,
            response_description=route.response_description,
            deprecated=route.deprecated,
            operation_id=route.operation_id,
            response_class=route.response_class,
            include_in_schema=route.include_in_schema,
            openapi_extra=route.openapi_extra,
        )

    return router


router: APIRouter = _build_auth_router()

# REQ-7 / REQ-8 surface: GET/PATCH ``/users/me`` plus per-id endpoints
# from fastapi-users. Mounted by ``app.api.main`` which applies the
# ``/users`` prefix and ``users`` tag via ``include_router(..., prefix=,
# tags=)`` — setting them on the router object after construction does
# NOT propagate to the already-registered child routes, which would
# break the app's ``custom_generate_unique_id`` (it reads
# ``route.tags[0]``).
users_router: APIRouter = fastapi_users.get_users_router(UserRead, UserUpdate)


__all__ = ["router", "users_router"]

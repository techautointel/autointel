"""T09: auth + users router wiring + login rate-limit binding (REQ-3..REQ-8, REQ-11).

Contract tests for the auth-foundation router skeleton:

* Asserts the real auth router (not the T02 heartbeat) is mounted under
  ``/api/v1/auth/login`` and ``/api/v1/auth/logout`` via fastapi-users'
  ``get_auth_router``.
* Asserts the users router is mounted under ``/api/v1/users/me`` via
  ``fastapi_users.get_users_router``.
* Asserts the ``POST /api/v1/auth/login`` route's dependency tree
  includes a ``RateLimiter`` bound to ``times=5, seconds=60`` (REQ-11
  route binding). Logout deliberately does NOT carry that dependency.
* Asserts importing ``app.modules.auth.routes`` has no DB / Redis side
  effects (fastapi-limiter init only happens in the lifespan hook).

Integration-style happy/sad paths for login / logout / ``/users/me`` are
out of scope for T09 — those land in T11 (see tasks.md).
"""

from __future__ import annotations

import importlib
import sys
from typing import TYPE_CHECKING

from fastapi.routing import APIRoute

if TYPE_CHECKING:
    import pytest


def _get_app_routes_map() -> dict[tuple[str, frozenset[str]], APIRoute]:
    """Return a ``{(path, methods): APIRoute}`` map for the live app.

    Imported lazily so the import cost is paid once per test and any
    re-import done by earlier tests (e.g. ``test_user_manager.py``
    reloading ``app.core.config``) is reflected here.
    """
    from app.main import app

    result: dict[tuple[str, frozenset[str]], APIRoute] = {}
    for route in app.routes:
        if isinstance(route, APIRoute):
            methods = frozenset(route.methods or ())
            result[(route.path, methods)] = route
    return result


def test_auth_login_route_registered() -> None:
    """REQ-3 route binding: POST /api/v1/auth/login is mounted."""
    routes = _get_app_routes_map()
    assert ("/api/v1/auth/login", frozenset({"POST"})) in routes


def test_auth_logout_route_registered() -> None:
    """REQ-5 / REQ-6 route binding: POST /api/v1/auth/logout is mounted."""
    routes = _get_app_routes_map()
    assert ("/api/v1/auth/logout", frozenset({"POST"})) in routes


def test_users_me_route_registered() -> None:
    """REQ-7 / REQ-8 route binding: GET /api/v1/users/me is mounted."""
    routes = _get_app_routes_map()
    assert ("/api/v1/users/me", frozenset({"GET"})) in routes


def test_old_auth_heartbeat_replaced() -> None:
    """T09 Accept: the T02 heartbeat GET /api/v1/auth/ is removed.

    The scaffold heartbeat used by the backend-modular-layout spec is
    explicitly replaced by the real auth router in this task.
    """
    routes = _get_app_routes_map()
    assert ("/api/v1/auth/", frozenset({"GET"})) not in routes


def test_login_route_has_rate_limit_dependency() -> None:
    """REQ-11 route binding: /auth/login carries login_rate_limiter."""
    from app.modules.auth.rate_limit import login_rate_limiter

    routes = _get_app_routes_map()
    login = routes[("/api/v1/auth/login", frozenset({"POST"}))]

    # The rate limiter may appear as a dependency's ``call`` or directly
    # in ``route.dependencies`` (depending on how it was attached). Walk
    # both surfaces and accept either.
    matched = False
    for dep in login.dependant.dependencies:
        call = getattr(dep, "call", None)
        if call is login_rate_limiter:
            matched = True
            break
        # Fallback: attribute-match by times/seconds so the test is
        # resilient to how the limiter is wired (Depends(...) wrapper vs.
        # direct). REQ-11 is observable via times=5, seconds=60.
        times = getattr(call, "times", None)
        seconds = getattr(call, "seconds", None)
        if times == 5 and seconds == 60:
            matched = True
            break
    assert matched, (
        "POST /api/v1/auth/login must include the login_rate_limiter "
        f"(times=5, seconds=60) dependency — got {login.dependant.dependencies!r}"
    )


def test_logout_route_does_not_have_rate_limit_dependency() -> None:
    """REQ-11 scope: only /login is rate-limited; /logout is not."""
    from app.modules.auth.rate_limit import login_rate_limiter

    routes = _get_app_routes_map()
    logout = routes[("/api/v1/auth/logout", frozenset({"POST"}))]

    for dep in logout.dependant.dependencies:
        call = getattr(dep, "call", None)
        assert call is not login_rate_limiter, (
            "POST /auth/logout must not carry the login_rate_limiter dependency"
        )
        times = getattr(call, "times", None)
        seconds = getattr(call, "seconds", None)
        assert not (times == 5 and seconds == 60), (
            "POST /auth/logout must not carry a 5/60 RateLimiter dependency"
        )


def test_routes_module_import_has_no_side_effects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Importing ``app.modules.auth.routes`` must not touch DB or Redis.

    fastapi-limiter init happens only in the FastAPI lifespan hook
    (T08); a fresh import of this module must not open any socket.
    """
    import socket

    original_connect = socket.socket.connect
    calls: list[object] = []

    def _spy(self: socket.socket, address: object) -> None:
        calls.append(address)
        return original_connect(self, address)  # pragma: no cover — assert below

    monkeypatch.setattr(socket.socket, "connect", _spy)

    # Fresh import: drop any cached module first so the import side-effects
    # (if any) actually run.
    sys.modules.pop("app.modules.auth.routes", None)
    importlib.import_module("app.modules.auth.routes")

    assert calls == [], f"routes import opened unexpected sockets: {calls!r}"

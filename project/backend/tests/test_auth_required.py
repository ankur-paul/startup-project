"""Every API route needs the session, except the ones listed here.

This walks the real app's routes, so it covers routes later tickets add. FastAPI 0.165 keeps
included routers nested in `app.routes`; `iter_route_contexts` flattens them with their full paths.
"""

import re
import uuid

import httpx
from fastapi.routing import APIRoute, iter_route_contexts

from app.main import create_app

PUBLIC = {("POST", "/auth/login"), ("GET", "/health")}
# /admin/* is guarded by X-Admin-Token instead (ASSUMPTIONS.md A11, T25).
OWN_GUARD_PREFIXES = ("/admin",)

_PARAM = re.compile(r"\{[^}]+\}")


def _guarded_routes() -> list[tuple[str, str]]:
    routes = []
    for route in iter_route_contexts(create_app().routes):
        if not isinstance(route.original_route, APIRoute):
            continue  # /docs, /redoc and /openapi.json
        if route.path.startswith(OWN_GUARD_PREFIXES):
            continue
        path = _PARAM.sub(lambda _: str(uuid.uuid4()), route.path)
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            if (method, route.path) not in PUBLIC:
                routes.append((method, path))
    return routes


def test_walk_finds_the_auth_routes() -> None:
    found = {method + " " + _PARAM.sub("x", path) for method, path in _guarded_routes()}
    assert {"GET /me", "POST /auth/logout", "POST /auth/password", "GET /settings"} <= found


async def test_every_route_needs_the_session(client: httpx.AsyncClient) -> None:
    open_routes = []
    for method, path in _guarded_routes():
        response = await client.request(method, path)
        if response.status_code != 401 or response.json()["error"]["code"] != "not_logged_in":
            open_routes.append(f"{method} {path} -> {response.status_code}")
    assert open_routes == []

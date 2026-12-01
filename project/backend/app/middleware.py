"""Origin check for state-changing requests (PLAN.md §10).

A POST, PUT, PATCH or DELETE whose `Origin` header is present and not in `ALLOWED_ORIGINS` gets
403 `bad_origin`. Requests without `Origin` (curl, server-to-server) pass through; the session
cookie's SameSite=Lax covers browsers that omit it.
"""

from collections.abc import Iterable

from starlette.types import ASGIApp, Receive, Scope, Send

from app.errors import error_response

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class OriginCheckMiddleware:
    def __init__(self, app: ASGIApp, allowed_origins: Iterable[str]) -> None:
        self.app = app
        self.allowed = {origin.rstrip("/") for origin in allowed_origins}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in UNSAFE_METHODS:
            origin = _header(scope, b"origin")
            if origin is not None and origin.rstrip("/") not in self.allowed:
                response = error_response(
                    403, "bad_origin", "This request came from a site that isn't allowed."
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope["headers"]:
        if key == name:
            return value.decode("latin-1")
    return None

"""The one error format the API returns: `{"error": {"code", "message"}}` (ASSUMPTIONS.md A10).

Raise `AppError(status, code, message)` anywhere; `message` is plain words the UI can show.
"""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


_HTTP_CODES = {
    400: ("bad_request", "The request wasn't understood."),
    401: ("not_logged_in", "Please log in."),
    403: ("forbidden", "You can't do that."),
    404: ("not_found", "Not found."),
    405: ("method_not_allowed", "That action isn't allowed here."),
}


async def _app_error(_: Request, exc: AppError) -> JSONResponse:
    return error_response(exc.status, exc.code, exc.message)


async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code, message = _HTTP_CODES.get(exc.status_code, ("http_error", "Something went wrong."))
    response = error_response(exc.status_code, code, message)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
    detail = first.get("msg", "Invalid input")
    message = f"{where}: {detail}" if where else detail
    return error_response(422, "validation_error", message)


async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    # Caddy sets X-Request-ID in production. The same id goes in the log and back to the
    # client, so a reported failure can be found in the logs.
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    log.exception(
        "Unhandled error [request %s] %s %s",
        request_id,
        request.method,
        request.url.path,
        exc_info=exc,
    )
    response = error_response(500, "internal_error", "Something went wrong on our side.")
    response.headers["X-Request-ID"] = request_id
    return response


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unhandled)

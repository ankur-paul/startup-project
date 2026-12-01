"""The signed session cookie (PLAN.md §10).

The cookie holds the Teacher's id, signed with `SESSION_SECRET` by `itsdangerous`, and lasts 30
days. Nothing is stored on the server, so logout only deletes the cookie from the browser.
"""

import uuid

from fastapi import Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.config import get_settings

COOKIE_NAME = "cc_session"
MAX_AGE_SECONDS = 30 * 24 * 60 * 60
_SALT = "cc-session"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().SESSION_SECRET, salt=_SALT)


def make_session_token(teacher_id: uuid.UUID) -> str:
    return _serializer().dumps({"tid": str(teacher_id)})


def read_session_token(token: str) -> uuid.UUID | None:
    """The Teacher id in a valid, unexpired token, else None."""
    try:
        data = _serializer().loads(token, max_age=MAX_AGE_SECONDS)
        return uuid.UUID(data["tid"])
    except (BadSignature, KeyError, TypeError, ValueError):
        return None


def session_teacher_id(request: Request) -> uuid.UUID | None:
    token = request.cookies.get(COOKIE_NAME)
    return read_session_token(token) if token else None


def set_session_cookie(response: Response, teacher_id: uuid.UUID) -> None:
    response.set_cookie(
        COOKIE_NAME,
        make_session_token(teacher_id),
        max_age=MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=get_settings().COOKIE_SECURE,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=get_settings().COOKIE_SECURE,
        path="/",
    )

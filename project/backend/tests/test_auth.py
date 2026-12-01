import httpx
import pytest

from app.auth.session import COOKIE_NAME, make_session_token, read_session_token
from app.bank.models import Teacher
from app.config import get_settings
from tests.fixtures.auth import TEACHER_EMAIL, TEACHER_PASSWORD


@pytest.fixture
def insecure_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    """The test client talks plain http, where a Secure cookie isn't sent back."""
    monkeypatch.setattr(get_settings(), "COOKIE_SECURE", False)


async def _login(client: httpx.AsyncClient, email: str, password: str) -> httpx.Response:
    return await client.post("/auth/login", json={"email": email, "password": password})


async def test_login_sets_cookie_and_me_returns_teacher(
    client: httpx.AsyncClient, teacher: Teacher, insecure_cookie: None
) -> None:
    response = await _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    assert response.status_code == 200
    assert response.json() == {
        "id": str(teacher.id),
        "email": TEACHER_EMAIL,
        "name": "Test Teacher",
    }
    set_cookie = response.headers["set-cookie"]
    assert set_cookie.startswith(f"{COOKIE_NAME}=")
    assert "HttpOnly" in set_cookie
    assert "samesite=lax" in set_cookie.lower()
    assert "Max-Age=2592000" in set_cookie

    me = await client.get("/me")
    assert me.status_code == 200
    assert me.json()["id"] == str(teacher.id)


async def test_login_ignores_email_case_and_spaces(
    client: httpx.AsyncClient, teacher: Teacher
) -> None:
    response = await _login(client, "  Teacher@Example.COM ", TEACHER_PASSWORD)
    assert response.status_code == 200


async def test_cookie_is_secure_when_configured(
    client: httpx.AsyncClient, teacher: Teacher, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "COOKIE_SECURE", True)
    response = await _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    assert "Secure" in response.headers["set-cookie"]


@pytest.mark.parametrize(
    ("email", "password"),
    [(TEACHER_EMAIL, "wrong password"), ("nobody@example.com", TEACHER_PASSWORD)],
)
async def test_bad_login_is_401(
    client: httpx.AsyncClient, teacher: Teacher, email: str, password: str
) -> None:
    response = await _login(client, email, password)
    assert response.status_code == 401
    assert response.json() == {
        "error": {"code": "bad_login", "message": "That email and password don't match."}
    }
    assert "set-cookie" not in response.headers


async def test_me_without_cookie_is_401(client: httpx.AsyncClient) -> None:
    response = await client.get("/me")
    assert response.status_code == 401
    assert response.json() == {"error": {"code": "not_logged_in", "message": "Please log in."}}


async def test_forged_or_stale_cookie_is_401(client: httpx.AsyncClient, teacher: Teacher) -> None:
    token = make_session_token(teacher.id)
    client.cookies.set(COOKIE_NAME, token[:-2] + ("AA" if not token.endswith("AA") else "BB"))
    assert (await client.get("/me")).status_code == 401


def test_session_token_expires_after_30_days(monkeypatch: pytest.MonkeyPatch) -> None:
    import uuid

    import itsdangerous.timed

    teacher_id = uuid.uuid4()
    token = make_session_token(teacher_id)
    assert read_session_token(token) == teacher_id
    real_now = itsdangerous.timed.TimestampSigner.get_timestamp
    monkeypatch.setattr(
        itsdangerous.timed.TimestampSigner,
        "get_timestamp",
        lambda self: real_now(self) + 30 * 24 * 60 * 60 + 1,
    )
    assert read_session_token(token) is None


async def test_logout_clears_cookie(
    client: httpx.AsyncClient, teacher: Teacher, insecure_cookie: None
) -> None:
    await _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    response = await client.post("/auth/logout")
    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert COOKIE_NAME not in client.cookies
    assert (await client.get("/me")).status_code == 401


async def test_change_password(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.post(
        "/auth/password",
        json={"currentPassword": TEACHER_PASSWORD, "newPassword": "a brand new one"},
    )
    assert response.status_code == 204

    assert (await _login(auth_client, TEACHER_EMAIL, TEACHER_PASSWORD)).status_code == 401
    assert (await _login(auth_client, TEACHER_EMAIL, "a brand new one")).status_code == 200


async def test_change_password_with_wrong_current_is_400(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.post(
        "/auth/password", json={"currentPassword": "not it", "newPassword": "a brand new one"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_password"
    assert (await _login(auth_client, TEACHER_EMAIL, TEACHER_PASSWORD)).status_code == 200


async def test_change_password_rejects_short_new_password(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.post(
        "/auth/password", json={"currentPassword": TEACHER_PASSWORD, "newPassword": "short"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"

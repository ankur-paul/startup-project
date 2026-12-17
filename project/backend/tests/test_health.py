import httpx
from fastapi import Body

from app.errors import AppError
from app.main import create_app


async def test_health(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


async def test_unknown_route_is_404_in_error_format(client: httpx.AsyncClient) -> None:
    response = await client.get("/no-such-route")
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Not found."}}


def _app_with_test_routes():
    app = create_app()

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("kaboom")

    @app.get("/teapot")
    async def teapot() -> None:
        raise AppError(409, "undo_expired", "Too late to undo.")

    @app.post("/echo")
    async def echo(count: int = Body(embed=True)) -> dict[str, int]:
        return {"count": count}

    return app


async def _call(method: str, path: str, **kwargs) -> httpx.Response:
    transport = httpx.ASGITransport(app=_app_with_test_routes(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        return await http.request(method, path, **kwargs)


async def test_app_error_uses_error_format() -> None:
    response = await _call("GET", "/teapot")
    assert response.status_code == 409
    assert response.json() == {"error": {"code": "undo_expired", "message": "Too late to undo."}}


async def test_validation_error_is_422_in_error_format() -> None:
    response = await _call("POST", "/echo", json={"count": "many"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "count" in response.json()["error"]["message"]


async def test_unhandled_error_is_500_in_error_format() -> None:
    response = await _call("GET", "/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "kaboom" not in response.text


async def test_unhandled_error_logs_and_returns_request_id(caplog) -> None:
    response = await _call("GET", "/boom", headers={"X-Request-ID": "req-abc"})
    assert response.headers["X-Request-ID"] == "req-abc"
    assert "request req-abc" in caplog.text

    response = await _call("GET", "/boom")
    request_id = response.headers["X-Request-ID"]
    assert request_id and f"request {request_id}" in caplog.text

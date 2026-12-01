import httpx
from fastapi import FastAPI

from app.middleware import OriginCheckMiddleware


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(OriginCheckMiddleware, allowed_origins=["http://localhost:5173"])

    @app.post("/thing")
    async def thing() -> dict[str, bool]:
        return {"done": True}

    @app.get("/thing")
    async def read_thing() -> dict[str, bool]:
        return {"read": True}

    return app


async def _call(method: str, headers: dict[str, str] | None = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        return await http.request(method, "/thing", headers=headers or {})


async def test_post_with_foreign_origin_is_rejected() -> None:
    response = await _call("POST", {"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "bad_origin"


async def test_post_without_origin_passes() -> None:
    response = await _call("POST")
    assert response.status_code == 200
    assert response.json() == {"done": True}


async def test_post_with_allowed_origin_passes() -> None:
    response = await _call("POST", {"Origin": "http://localhost:5173"})
    assert response.status_code == 200


async def test_get_with_foreign_origin_passes() -> None:
    response = await _call("GET", {"Origin": "https://evil.example"})
    assert response.status_code == 200


async def test_real_app_checks_origin(client: httpx.AsyncClient) -> None:
    response = await client.post("/health", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "bad_origin"

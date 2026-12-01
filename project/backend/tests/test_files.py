from pathlib import Path

import httpx
import pytest

from app.config import get_settings


@pytest.fixture
def storage_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "STORAGE_DIR", tmp_path)
    return tmp_path


async def test_serves_a_stored_file(auth_client: httpx.AsyncClient, storage_dir: Path) -> None:
    (storage_dir / "uploads").mkdir()
    (storage_dir / "uploads" / "pic.png").write_bytes(b"\x89PNG fake")
    response = await auth_client.get("/files/uploads/pic.png")
    assert response.status_code == 200
    assert response.content == b"\x89PNG fake"
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "path",
    ["/files/uploads/missing.png", "/files/imports/a.docx", "/files/uploads/..", "/files/x/y"],
)
async def test_missing_or_unserved_is_404(
    auth_client: httpx.AsyncClient, storage_dir: Path, path: str
) -> None:
    (storage_dir / "imports").mkdir()
    (storage_dir / "imports" / "a.docx").write_bytes(b"secret")
    response = await auth_client.get(path)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"

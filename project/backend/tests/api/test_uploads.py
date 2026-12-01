from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.uploads import MAX_BYTES
from app.bank.models import Teacher, Upload
from app.config import get_settings

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def storage_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "STORAGE_DIR", tmp_path)
    return tmp_path


async def test_png_uploads_and_is_served_back(
    auth_client: httpx.AsyncClient, storage_dir: Path, db_session: AsyncSession, teacher: Teacher
) -> None:
    response = await auth_client.post(
        "/uploads/images", files={"file": ("structure.png", PNG, "image/png")}
    )
    assert response.status_code == 200
    url = response.json()["url"]
    assert url.startswith("/files/uploads/") and url.endswith(".png")

    served = await auth_client.get(url)
    assert served.status_code == 200
    assert served.content == PNG

    row = (await db_session.execute(select(Upload))).scalar_one()
    assert (row.teacher_id, row.path, row.mime, row.size) == (
        teacher.id,
        url.rsplit("/", 1)[1],
        "image/png",
        len(PNG),
    )


@pytest.mark.parametrize(
    ("head", "ext"),
    [
        (b"\xff\xd8\xff\xe0", "jpg"),
        (b"GIF89a", "gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"),
    ],
)
async def test_other_image_types_take_the_extension_from_their_bytes(
    auth_client: httpx.AsyncClient, storage_dir: Path, head: bytes, ext: str
) -> None:
    # The declared name and type say PNG; the bytes decide.
    response = await auth_client.post(
        "/uploads/images", files={"file": ("pic.png", head + b"\x00" * 32, "image/png")}
    )
    assert response.status_code == 200
    assert response.json()["url"].endswith(f".{ext}")


async def test_text_renamed_to_png_is_415(
    auth_client: httpx.AsyncClient, storage_dir: Path
) -> None:
    response = await auth_client.post(
        "/uploads/images", files={"file": ("notes.png", b"just some text", "image/png")}
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "bad_image_type"


async def test_over_10_mb_is_413(auth_client: httpx.AsyncClient, storage_dir: Path) -> None:
    big = PNG + b"\x00" * (11 * 1024 * 1024)
    assert len(big) > MAX_BYTES
    response = await auth_client.post(
        "/uploads/images", files={"file": ("big.png", big, "image/png")}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "too_large"


async def test_needs_a_session(client: httpx.AsyncClient, storage_dir: Path) -> None:
    response = await client.post(
        "/uploads/images", files={"file": ("structure.png", PNG, "image/png")}
    )
    assert response.status_code == 401

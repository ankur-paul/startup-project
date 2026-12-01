"""Image uploads (`/uploads`). T12.

Routes carry their full path; main.py includes this router with no prefix.
"""

import uuid

from fastapi import APIRouter, UploadFile

from app.api.schemas import UploadResponse
from app.auth.deps import CurrentTeacher
from app.bank.models import Upload
from app.db.session import DbSession
from app.errors import AppError
from app.storage import file_url, storage_path

router = APIRouter()

MAX_BYTES = 10 * 1024 * 1024


def sniff_image(data: bytes) -> tuple[str, str] | None:
    """`(mime, ext)` from the file's first bytes, or None if it isn't PNG, JPEG, GIF or WebP.

    The declared content type and file name are ignored: a `.txt` renamed to `.png` is still text.
    """
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


@router.post("/uploads/images", response_model=UploadResponse)
async def upload_image(
    file: UploadFile, teacher: CurrentTeacher, session: DbSession
) -> UploadResponse:
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise AppError(413, "too_large", "That image is over 10 MB. Please use a smaller one.")
    kind = sniff_image(data)
    if kind is None:
        raise AppError(
            415, "bad_image_type", "That file isn't an image we accept. Use PNG, JPEG, GIF or WebP."
        )
    mime, ext = kind

    name = f"{uuid.uuid4()}.{ext}"
    path = storage_path("uploads", name)
    path.write_bytes(data)
    try:
        session.add(Upload(teacher_id=teacher.id, path=name, mime=mime, size=len(data)))
        await session.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return UploadResponse(url=file_url("uploads", name))

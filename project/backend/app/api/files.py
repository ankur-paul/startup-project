"""Stored files behind the session (`/files/{area}/{name}`). T03; T12 and T13 write the files.

Routes carry their full path; main.py includes this router with no prefix and the session guard.
"""

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.errors import AppError
from app.storage import storage_path

router = APIRouter()

SERVED_AREAS = {"uploads", "exports"}


@router.get("/files/{area}/{name}")
async def get_file(area: str, name: str) -> FileResponse:
    if area not in SERVED_AREAS:
        raise AppError(404, "not_found", "Not found.")
    try:
        path = storage_path(area, name)
    except ValueError:
        raise AppError(404, "not_found", "Not found.") from None
    if not path.is_file():
        raise AppError(404, "not_found", "Not found.")
    # nosniff: the browser must not run an upload as HTML because its bytes look like it.
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})

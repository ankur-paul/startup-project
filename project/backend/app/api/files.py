"""Stored files behind the session (`/files/{area}/{name}`). T03; T12 and T13 write the files.

Routes carry their full path; main.py includes this router with no prefix and the session guard.
A Teacher gets only their own files: an `upload` row of theirs (`uploads/`), or a `paper_export`
of one of their Papers (`exports/`). Anything else is 404, the same as a missing file.
"""

import uuid

from fastapi import APIRouter
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import CurrentTeacher
from app.bank.models import Upload
from app.db.session import DbSession
from app.errors import AppError
from app.papers.models import Paper, PaperExport
from app.storage import storage_path

router = APIRouter()

SERVED_AREAS = {"uploads", "exports"}


@router.get("/files/{area}/{name}")
async def get_file(
    area: str, name: str, teacher: CurrentTeacher, session: DbSession
) -> FileResponse:
    if area not in SERVED_AREAS or not await _owns(session, teacher.id, area, name):
        raise AppError(404, "not_found", "Not found.")
    try:
        path = storage_path(area, name)
    except ValueError:
        raise AppError(404, "not_found", "Not found.") from None
    if not path.is_file():
        raise AppError(404, "not_found", "Not found.")
    # nosniff: the browser must not run an upload as HTML because its bytes look like it.
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})


async def _owns(session: AsyncSession, teacher_id: uuid.UUID, area: str, name: str) -> bool:
    if area == "uploads":
        query = select(Upload.id).where(Upload.teacher_id == teacher_id, Upload.path == name)
    else:
        query = (
            select(PaperExport.id)
            .join(Paper, Paper.id == PaperExport.paper_id)
            .where(
                Paper.teacher_id == teacher_id,
                or_(PaperExport.question_paper_path == name, PaperExport.answer_key_path == name),
            )
        )
    return await session.scalar(query.limit(1)) is not None

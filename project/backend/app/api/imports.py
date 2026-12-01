"""Word file imports and their results (`/imports`, `/import-results`). T14, T16.

Routes carry their full path; main.py includes this router with no prefix.

`POST /imports` only stores the files and queues one `import_file` job each; the worker reads them
(`app/imports/pipeline.py`) and the frontend polls `GET /imports/{id}` for the state and summary.
"""

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api import schemas
from app.auth.deps import CurrentTeacher
from app.db.session import DbSession
from app.errors import AppError
from app.imports.jobs import KIND
from app.imports.models import ImportJob
from app.imports.pipeline import AREA, stored_name
from app.imports.safety import MB, check_size
from app.jobs.queue import enqueue
from app.storage import storage_path

router = APIRouter()

CHUNK = 1 * MB


@router.post("/imports", response_model=schemas.CreateImportsResponse)
async def create_imports(
    teacher: CurrentTeacher,
    session: DbSession,
    files: Annotated[list[UploadFile], File()],
    own_checked_work: Annotated[list[bool], Form(alias="ownCheckedWork")],
) -> schemas.CreateImportsResponse:
    """`files` and `ownCheckedWork` in the same order: one flag per file. A file over
    `MAX_UPLOAD_MB` refuses the whole request (413 `too_large`) and nothing is stored."""
    if len(own_checked_work) != len(files):
        raise AppError(422, "validation_error", "Send one ownCheckedWork flag per file.")
    stored: list[Path] = []
    try:
        jobs = []
        # Every file is stored and size-checked before any row is written.
        for upload in files:
            path = storage_path(AREA, stored_name(_filename(upload)))
            stored.append(path)
            await _save(upload, path)
        for upload, path, checked in zip(files, stored, own_checked_work, strict=True):
            job = ImportJob(
                teacher_id=teacher.id,
                filename=_filename(upload),
                stored_path=path.name,
                own_checked_work=checked,
            )
            session.add(job)
            await session.flush()
            await enqueue(session, KIND, {"import_job_id": str(job.id)})
            jobs.append(job)
        await session.commit()
    except BaseException:
        for path in stored:
            path.unlink(missing_ok=True)
        raise
    for job in jobs:
        await session.refresh(job)
    return schemas.CreateImportsResponse(imports=[_status(job) for job in jobs])


@router.get("/imports/{import_id}", response_model=schemas.ImportStatus)
async def get_import(
    import_id: uuid.UUID, teacher: CurrentTeacher, session: DbSession
) -> schemas.ImportStatus:
    job = await session.get(ImportJob, import_id)
    if job is None or job.teacher_id != teacher.id:
        raise AppError(404, "not_found", "Import not found.")
    return _status(job)


def _filename(upload: UploadFile) -> str:
    return Path(upload.filename or "file.docx").name


async def _save(upload: UploadFile, path: Path) -> None:
    """Copy the upload to `path` in chunks, refusing it once it passes the size limit."""
    size = 0
    with path.open("wb") as out:
        while chunk := await upload.read(CHUNK):
            size += len(chunk)
            check_size(size)
            out.write(chunk)


def _status(job: ImportJob) -> schemas.ImportStatus:
    return schemas.ImportStatus(
        id=job.id,
        filename=job.filename,
        own_checked_work=job.own_checked_work,
        state=job.state,
        format=job.format,
        summary=schemas.ImportSummary.model_validate(job.summary) if job.summary else None,
        error=job.error,
    )

"""Word file imports and their results (`/imports`, `/import-results`). T14, T16.

Routes carry their full path; main.py includes this router with no prefix.

`POST /imports` only stores the files and queues one `import_file` job each; the worker reads them
(`app/imports/pipeline.py`) and the frontend polls `GET /imports/{id}` for the state and summary.

A file in another format gives `import_result`s, which wait in Review. `accept` adds one to the
bank as the file's Import would have (T16); `discard` drops it.
"""

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile

from app.api import schemas, serializers
from app.auth.deps import Bank, CurrentAction, CurrentTeacher
from app.bank.dedupe import dedupe_question
from app.bank.models import DuplicateOrigin, QuestionOrigin
from app.bank.service import TeacherBank
from app.db.session import DbSession
from app.errors import AppError
from app.imports.jobs import KIND
from app.imports.models import ImportJob, ImportResult, ImportResultState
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


@router.post(
    "/import-results/{result_id}/accept", response_model=schemas.AcceptImportResultResponse
)
async def accept_import_result(
    result_id: uuid.UUID,
    bank: Bank,
    action: CurrentAction,
    body: schemas.AcceptImportResultRequest | None = None,
) -> schemas.AcceptImportResultResponse:
    """Adds the Question, and its Answer if it has one, with the file's status: Verified when the
    Teacher marked the file as their own checked work, else Unverified (PLAN.md §8, A23). Then
    dedupes it as an Import does: an exact duplicate merges and the stored Question comes back; a
    near duplicate waits in Review.

    `questionMd` and `answerMd` in the body replace the extracted text; `answerMd: null` or `""`
    adds the Question alone. 404 `not_found` unless the result is the Teacher's and pending.
    """
    result, job = await _pending_result(bank, result_id)
    body = body or schemas.AcceptImportResultRequest()
    question_md = (body.question_md or result.question_md).strip()
    if not question_md:
        raise AppError(422, "validation_error", "The Question can't be empty.")
    answer_md = body.answer_md if "answer_md" in body.model_fields_set else result.answer_md
    answer_md = answer_md.strip() if answer_md else None

    question = await bank.create_question(question_md, QuestionOrigin.import_)
    if answer_md:
        checked = action if job.own_checked_work else None
        await bank.import_answer(checked, question.id, result.style_guess, answer_md)
    result.state = ImportResultState.accepted
    outcome = await dedupe_question(
        bank.session, bank.teacher_id, question.id, DuplicateOrigin.import_
    )
    if outcome == "merged":
        assert question.merged_into_id is not None
        question = await bank.get_question(question.merged_into_id)
    await bank.session.commit()
    return schemas.AcceptImportResultResponse(
        question=await serializers.question_out(bank.session, question)
    )


@router.post("/import-results/{result_id}/discard", status_code=204)
async def discard_import_result(result_id: uuid.UUID, bank: Bank) -> Response:
    """Drops the result from Review; nothing is added. 404 `not_found` unless it's the Teacher's
    and pending."""
    result, _ = await _pending_result(bank, result_id)
    result.state = ImportResultState.discarded
    await bank.session.commit()
    return Response(status_code=204)


async def _pending_result(
    bank: TeacherBank, result_id: uuid.UUID
) -> tuple[ImportResult, ImportJob]:
    result = await bank.session.get(ImportResult, result_id, with_for_update=True)
    job = await bank.session.get(ImportJob, result.import_job_id) if result else None
    if (
        result is None
        or job is None
        or job.teacher_id != bank.teacher_id
        or result.state != ImportResultState.pending
    ):
        raise AppError(404, "not_found", "That item is no longer waiting in Review.")
    return result, job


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

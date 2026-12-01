"""The Import of one file, run by the worker (PLAN.md §8). T14.

`run_import` runs five steps, each its own function so later tickets fill one each:

1. `detect_format`: the safety checks, then `own` or `other`.
2. `store_own`: an own-format file goes straight into the bank with the file's status.
3. `extract_other`: any other file. A placeholder until T16 (AI extraction).
4. `dedupe`: merges exact duplicates and sends near duplicates to Review (T15).
5. `write_summary`: `{questionsAdded, possibleDuplicates, needsReview, unreadable}`.

The whole Import is one transaction: a file that can't be read adds nothing and ends `failed`, with
a reason the Teacher can read in `error`. It isn't retried, since reading it again gives the same
result.
"""

import asyncio
import logging
import re
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.uploads import sniff_image
from app.bank.actions import checked_import_action
from app.bank.dedupe import dedupe_question
from app.bank.models import DuplicateOrigin, QuestionOrigin, Upload
from app.bank.service import TeacherBank
from app.errors import AppError
from app.imports.models import ImportFormat, ImportJob, ImportState
from app.imports.own_format import ParsedItem, is_own_format, read_own
from app.imports.safety import check_docx
from app.storage import file_url, storage_path

log = logging.getLogger("app.imports")

AREA = "imports"
OTHER_NOT_YET = "Only our own format is supported yet"
SOMETHING_WRONG = "Something went wrong while reading this file. Please try again."


@dataclass
class Outcome:
    """What one file added, for its summary."""

    question_ids: list[uuid.UUID] = field(default_factory=list)
    possible_duplicates: int = 0
    needs_review: int = 0
    unreadable: int = 0


async def run_import(session: AsyncSession, job_id: uuid.UUID) -> None:
    job = await session.get(ImportJob, job_id)
    if job is None or job.state in (ImportState.done, ImportState.failed):
        return  # gone, or already run
    job.state = ImportState.running
    saved: list[Path] = []
    try:
        async with session.begin_nested():
            outcome = await _steps(session, job, saved)
    except Exception as exc:
        for path in saved:
            path.unlink(missing_ok=True)
        if isinstance(exc, AppError):
            reason = exc.message
        else:
            log.exception("import %s failed", job_id)
            reason = SOMETHING_WRONG
        fail(job, reason)
        outcome = Outcome(unreadable=1)
    await write_summary(session, job, outcome)


async def _steps(session: AsyncSession, job: ImportJob, saved: list[Path]) -> Outcome:
    if await detect_format(session, job) == ImportFormat.own:
        outcome = Outcome(question_ids=await store_own(session, job, saved))
    else:
        outcome = await extract_other(session, job)
    if outcome.question_ids:
        outcome.question_ids, outcome.possible_duplicates = await dedupe(
            session, job, outcome.question_ids
        )
    return outcome


def fail(job: ImportJob, reason: str) -> None:
    job.state = ImportState.failed
    job.error = reason


# --- 1. detect ------------------------------------------------------------------------------------


async def detect_format(session: AsyncSession, job: ImportJob) -> ImportFormat:
    """Raises `unreadable_file` if the file fails the safety checks. Detection is exact: anything
    that isn't our own format is `other`."""
    path = stored_file(job)
    await asyncio.to_thread(check_docx, path)
    own = await asyncio.to_thread(is_own_format, path)
    job.format = ImportFormat.own if own else ImportFormat.other
    return job.format


def stored_file(job: ImportJob) -> Path:
    return storage_path(AREA, job.stored_path)


# --- 2. own format --------------------------------------------------------------------------------


async def store_own(session: AsyncSession, job: ImportJob, saved: list[Path]) -> list[uuid.UUID]:
    """Every Question and Answer in the file, straight into the bank: Verified when the Teacher
    marked the file as their own checked work, else Unverified (PLAN.md §5, A23). Images go to
    `uploads/`; `saved` collects their paths so a failed Import can remove them."""
    images: list[Upload] = []

    def save_image(path: Path) -> str | None:
        with path.open("rb") as f:
            kind = sniff_image(f.read(16))
        if kind is None:
            return None  # not a picture we can show (an EMF drawing, say): keep its alt text
        mime, ext = kind
        name = f"{uuid.uuid4()}.{ext}"
        dest = storage_path("uploads", name)
        shutil.copyfile(path, dest)
        saved.append(dest)
        images.append(
            Upload(teacher_id=job.teacher_id, path=name, mime=mime, size=dest.stat().st_size)
        )
        return file_url("uploads", name)

    items: list[ParsedItem] = await asyncio.to_thread(read_own, stored_file(job), save_image)
    session.add_all(images)

    bank = TeacherBank(session, job.teacher_id)
    action = await checked_import_action(session, job.id)
    question_ids: list[uuid.UUID] = []
    for item in items:
        question = await bank.create_question(item.question_md, QuestionOrigin.import_)
        for answer in item.answers:
            await bank.import_answer(
                action, question.id, answer.style, answer.body_md, answer.custom_style_name
            )
        question_ids.append(question.id)
    return question_ids


# --- 3. other formats -----------------------------------------------------------------------------


async def extract_other(session: AsyncSession, job: ImportJob) -> Outcome:
    """Placeholder until T16, which has the AI extract `import_result`s for Review."""
    fail(job, OTHER_NOT_YET)
    return Outcome(unreadable=1)


# --- 4. dedupe ------------------------------------------------------------------------------------


async def dedupe(
    session: AsyncSession, job: ImportJob, question_ids: list[uuid.UUID]
) -> tuple[list[uuid.UUID], int]:
    """Checks each new Question against the bank, in file order (PLAN.md §7, A13). Returns the
    Questions still new after merging exact duplicates, and how many possible duplicates went to
    Review. A possible duplicate is still added; the Teacher decides Same or Different later."""
    added: list[uuid.UUID] = []
    possible = 0
    for question_id in question_ids:
        outcome = await dedupe_question(
            session, job.teacher_id, question_id, DuplicateOrigin.import_
        )
        if outcome != "merged":
            added.append(question_id)
        if outcome == "candidate":
            possible += 1
    return added, possible


# --- 5. summary -----------------------------------------------------------------------------------


async def write_summary(session: AsyncSession, job: ImportJob, outcome: Outcome) -> None:
    job.summary = {
        "questionsAdded": len(outcome.question_ids),
        "possibleDuplicates": outcome.possible_duplicates,
        "needsReview": outcome.needs_review,
        "unreadable": outcome.unreadable,
    }
    if job.state != ImportState.failed:
        job.state = ImportState.done
    await session.flush()


# --- storing an upload ----------------------------------------------------------------------------

_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,10}")


def stored_name(filename: str) -> str:
    """A fresh name under `imports/` that keeps the file's extension, so the type check sees it."""
    suffix = Path(filename).suffix
    return f"{uuid.uuid4()}{suffix.lower() if _SUFFIX.fullmatch(suffix) else ''}"

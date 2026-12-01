"""Only `.docx` files within the size limits get parsed (T14, PLAN.md §8 "Safety")."""

import zipfile

import pypandoc
import pytest
from sqlalchemy import func, select

from app.bank.models import AnswerStyle, Question
from app.config import get_settings
from app.errors import AppError
from app.imports import pipeline
from app.imports.models import ImportFormat, ImportState
from app.imports.safety import MB, check_docx
from app.papers.docx_export import ExportItem
from tests.fixtures.imports import own_docx, queue_import

FAILED_SUMMARY = {"questionsAdded": 0, "possibleDuplicates": 0, "needsReview": 0, "unreadable": 1}


def _unreadable(path) -> str:
    with pytest.raises(AppError) as caught:
        check_docx(path)
    assert (caught.value.status, caught.value.code) == (400, "unreadable_file")
    return caught.value.message


def test_a_pdf_renamed_to_docx_is_unreadable(tmp_path):
    path = tmp_path / "paper.docx"
    path.write_bytes(b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n")
    assert "isn't a Word file" in _unreadable(path)


def test_a_zip_that_isnt_a_word_file_is_unreadable(tmp_path):
    path = tmp_path / "paper.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("hello.txt", "hi")
    assert "isn't a Word file" in _unreadable(path)


def test_another_extension_is_unreadable(tmp_path):
    path = tmp_path / "paper.pdf"
    path.write_bytes(b"%PDF-1.7")
    assert "Only .docx" in _unreadable(path)


def test_a_zip_bomb_over_the_unzipped_limit_is_unreadable(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "MAX_UNZIPPED_MB", 1)
    path = tmp_path / "bomb.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w:document/>")
        z.writestr("word/media/zeros.bin", b"\0" * (2 * MB))
    assert path.stat().st_size < 50_000  # small on disk
    assert "too big once unpacked" in _unreadable(path)


def test_an_oversize_file_is_unreadable_in_the_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "MAX_UPLOAD_MB", 1)
    path = tmp_path / "big.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("word/document.xml", "<w:document/>")
        z.writestr("word/media/noise.bin", bytes(range(256)) * (5 * 1024))
    assert "over 1 MB" in _unreadable(path)


async def test_an_unreadable_file_fails_its_import_with_the_reason(
    db_session, other_teacher, export_storage, tmp_path
):
    src = tmp_path / "paper.docx"
    src.write_bytes(b"%PDF-1.7 not really Word")
    job = await queue_import(db_session, other_teacher.id, src, checked=True)

    await pipeline.run_import(db_session, job.id)

    await db_session.refresh(job)
    assert job.state == ImportState.failed
    assert "isn't a Word file" in job.error
    assert job.summary == FAILED_SUMMARY
    added = await db_session.scalar(
        select(func.count()).select_from(Question).where(Question.teacher_id == other_teacher.id)
    )
    assert added == 0


async def test_a_word_file_in_another_format_waits_for_t16(
    db_session, other_teacher, export_storage, tmp_path
):
    src = tmp_path / "notes.docx"
    pypandoc.convert_text(
        "1. What is a mole?\n\nAnswer: 6.022e23 things.",
        "docx",
        format="markdown",
        outputfile=str(src),
    )
    job = await queue_import(db_session, other_teacher.id, src, checked=False)

    await pipeline.run_import(db_session, job.id)

    await db_session.refresh(job)
    assert (job.state, job.format) == (ImportState.failed, ImportFormat.other)
    assert job.error == pipeline.OTHER_NOT_YET
    assert job.summary == FAILED_SUMMARY


async def test_a_bad_file_part_way_through_adds_nothing(
    db_session, other_teacher, export_storage, tmp_path, monkeypatch
):
    """A failure while storing rolls back the Questions already added. `run_import` doesn't raise,
    so the worker marks the job done instead of retrying a file that fails the same way again."""
    src = own_docx(
        tmp_path / "key.docx",
        [ExportItem(f"Question {n}", AnswerStyle.short, None, f"Answer {n}") for n in (1, 2)],
    )
    job = await queue_import(db_session, other_teacher.id, src, checked=True)
    calls = 0
    real = pipeline.TeacherBank.import_answer

    async def flaky(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("disk on fire")
        return await real(self, *args, **kwargs)

    monkeypatch.setattr(pipeline.TeacherBank, "import_answer", flaky)

    await pipeline.run_import(db_session, job.id)

    await db_session.refresh(job)
    assert job.state == ImportState.failed
    assert job.error == pipeline.SOMETHING_WRONG
    added = await db_session.scalar(
        select(func.count()).select_from(Question).where(Question.teacher_id == other_teacher.id)
    )
    assert added == 0

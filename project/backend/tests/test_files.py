"""`GET /files/{area}/{name}`: a Teacher gets their own uploads and exports, nothing else (T27)."""

import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank.models import Teacher, Upload
from app.config import get_settings
from app.papers.models import Paper, PaperExport


@pytest.fixture
def storage_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "STORAGE_DIR", tmp_path)
    return tmp_path


@pytest.fixture
async def someone_else(db_session: AsyncSession) -> Teacher:
    other = Teacher(email=f"{uuid.uuid4()}@example.com", password_hash="x", name="Other")
    db_session.add(other)
    await db_session.flush()
    return other


def _store(storage_dir: Path, area: str, name: str, data: bytes) -> None:
    (storage_dir / area).mkdir(exist_ok=True)
    (storage_dir / area / name).write_bytes(data)


async def _upload(session: AsyncSession, teacher: Teacher, name: str) -> None:
    session.add(Upload(teacher_id=teacher.id, path=name, mime="image/png", size=9))
    await session.flush()


async def _export(session: AsyncSession, teacher: Teacher, key_name: str) -> None:
    paper = Paper(teacher_id=teacher.id, title="Unit test")
    session.add(paper)
    await session.flush()
    session.add(
        PaperExport(
            paper_id=paper.id, question_paper_path="q.docx", answer_key_path=key_name, items=[]
        )
    )
    await session.flush()


async def test_serves_my_upload(
    auth_client: httpx.AsyncClient, storage_dir: Path, db_session: AsyncSession, teacher: Teacher
) -> None:
    _store(storage_dir, "uploads", "pic.png", b"\x89PNG fake")
    await _upload(db_session, teacher, "pic.png")
    response = await auth_client.get("/files/uploads/pic.png")
    assert response.status_code == 200
    assert response.content == b"\x89PNG fake"
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_serves_my_export(
    auth_client: httpx.AsyncClient, storage_dir: Path, db_session: AsyncSession, teacher: Teacher
) -> None:
    _store(storage_dir, "exports", "key.docx", b"PK docx")
    await _export(db_session, teacher, "key.docx")
    response = await auth_client.get("/files/exports/key.docx")
    assert response.status_code == 200
    assert response.content == b"PK docx"


async def test_another_teachers_files_are_404(
    auth_client: httpx.AsyncClient,
    storage_dir: Path,
    db_session: AsyncSession,
    someone_else: Teacher,
) -> None:
    _store(storage_dir, "uploads", "theirs.png", b"\x89PNG theirs")
    _store(storage_dir, "exports", "theirs.docx", b"PK theirs")
    await _upload(db_session, someone_else, "theirs.png")
    await _export(db_session, someone_else, "theirs.docx")
    for path in ("/files/uploads/theirs.png", "/files/exports/theirs.docx"):
        response = await auth_client.get(path)
        assert response.status_code == 404, path
        assert response.json()["error"]["code"] == "not_found"


async def test_a_file_with_no_record_is_404(
    auth_client: httpx.AsyncClient, storage_dir: Path
) -> None:
    _store(storage_dir, "uploads", "stray.png", b"\x89PNG stray")
    assert (await auth_client.get("/files/uploads/stray.png")).status_code == 404


@pytest.mark.parametrize(
    "path",
    ["/files/uploads/missing.png", "/files/imports/a.docx", "/files/uploads/..", "/files/x/y"],
)
async def test_missing_or_unserved_is_404(
    auth_client: httpx.AsyncClient,
    storage_dir: Path,
    db_session: AsyncSession,
    teacher: Teacher,
    path: str,
) -> None:
    _store(storage_dir, "imports", "a.docx", b"secret")
    await _upload(db_session, teacher, "missing.png")  # recorded, but not on disk
    response = await auth_client.get(path)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"

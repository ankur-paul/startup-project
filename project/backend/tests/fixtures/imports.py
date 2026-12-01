"""Import fixtures (T14).

- `own_docx(path, items, kind)`: a file in our own format, as an export writes it, with no Paper.
- `queue_import(session, teacher_id, src, checked)`: copy `src` under `imports/` and add its
  `import_job`, as `POST /imports` does. Run it with `pipeline.run_import`.
- `other_teacher`: a second Teacher, for an Import into an empty bank.
"""

import shutil
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank.models import Teacher
from app.imports.models import ImportJob
from app.imports.pipeline import AREA, stored_name
from app.papers.docx_export import ExportItem, Kind, build_markdown, render_docx
from app.storage import storage_path


def own_docx(path: Path, items: list[ExportItem], kind: Kind = "answer_key") -> Path:
    render_docx(build_markdown(items, kind), path, "Test Paper", kind)
    return path


async def queue_import(
    session: AsyncSession, teacher_id, src: Path, checked: bool, filename: str | None = None
) -> ImportJob:
    filename = filename or src.name
    name = stored_name(filename)
    shutil.copyfile(src, storage_path(AREA, name))
    job = ImportJob(
        teacher_id=teacher_id, filename=filename, stored_path=name, own_checked_work=checked
    )
    session.add(job)
    await session.flush()
    return job


@pytest.fixture
async def other_teacher(db_session: AsyncSession) -> Teacher:
    teacher = Teacher(
        email="importer@example.com", name="Importer", password_hash="x", preferred_sites=[]
    )
    db_session.add(teacher)
    await db_session.flush()
    return teacher

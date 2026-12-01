"""`POST /imports` and `GET /imports/{id}` (T14, frontend PLAN.md §8)."""

from sqlalchemy import select

from app.bank.models import AnswerStyle
from app.config import get_settings
from app.imports.jobs import KIND
from app.imports.models import ImportJob
from app.jobs.models import Job
from app.jobs.registry import get_handler, load_handlers
from app.papers.docx_export import ExportItem
from app.storage import storage_path
from tests.fixtures.imports import own_docx, queue_import

ITEMS = [
    ExportItem("What is \\ce{H2O}?", AnswerStyle.short, None, "Water."),
    ExportItem("Name \\ce{NaCl}.", AnswerStyle.detailed, None, "Sodium chloride."),
    ExportItem("What is \\ce{CO2}?", AnswerStyle.short, None, None),
]


def _upload(paths_and_flags):
    files = [
        ("files", (p.name, p.read_bytes(), "application/octet-stream")) for p, _ in paths_and_flags
    ]
    data = {"ownCheckedWork": [str(flag).lower() for _, flag in paths_and_flags]}
    return {"files": files, "data": data}


async def _run_queued_imports(db_session):
    load_handlers()
    handler = get_handler(KIND)
    jobs = (await db_session.scalars(select(Job).where(Job.kind == KIND))).all()
    for job in jobs:
        await handler(db_session, job.payload)
    return jobs


async def test_upload_two_files_then_the_worker_gives_summaries(
    auth_client, db_session, teacher, export_storage, tmp_path
):
    key = own_docx(tmp_path / "answer_key.docx", ITEMS)
    paper = own_docx(tmp_path / "question_paper.docx", ITEMS, "questions")

    response = await auth_client.post("/imports", **_upload([(key, True), (paper, False)]))

    assert response.status_code == 200, response.text
    imports = response.json()["imports"]
    assert [(i["filename"], i["ownCheckedWork"], i["state"]) for i in imports] == [
        ("answer_key.docx", True, "queued"),
        ("question_paper.docx", False, "queued"),
    ]
    jobs = await _run_queued_imports(db_session)
    assert sorted(j.payload["import_job_id"] for j in jobs) == sorted(i["id"] for i in imports)

    statuses = [(await auth_client.get(f"/imports/{i['id']}")).json() for i in imports]
    for status in statuses:
        assert status["state"] == "done" and status["format"] == "own", status
        assert "error" not in status or status["error"] is None
    # Both files hold the same Questions: whichever runs second merges into the first (T15).
    assert sorted(s["summary"]["questionsAdded"] for s in statuses) == [0, 3]
    for status in statuses:
        assert {k: v for k, v in status["summary"].items() if k != "questionsAdded"} == {
            "possibleDuplicates": 0,
            "needsReview": 0,
            "unreadable": 0,
        }
    questions = (await auth_client.get("/questions")).json()
    assert len(questions) == 3
    assert sum(len(q["answers"]) for q in questions) == 2


async def test_the_stored_file_keeps_its_extension_for_the_type_check(
    auth_client, db_session, export_storage, tmp_path
):
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.7")

    response = await auth_client.post("/imports", **_upload([(pdf, False)]))
    [created] = response.json()["imports"]
    await _run_queued_imports(db_session)

    status = (await auth_client.get(f"/imports/{created['id']}")).json()
    assert status["state"] == "failed"
    assert status["error"] == "This isn't a Word file. Only .docx files can be imported."
    assert status["summary"]["unreadable"] == 1


async def test_an_oversize_file_is_refused_and_nothing_is_stored(
    auth_client, db_session, export_storage, tmp_path, monkeypatch
):
    monkeypatch.setattr(get_settings(), "MAX_UPLOAD_MB", 1)
    small = own_docx(tmp_path / "small.docx", ITEMS)
    big = tmp_path / "big.docx"
    big.write_bytes(b"\0" * (1024 * 1024 + 1))

    response = await auth_client.post("/imports", **_upload([(small, True), (big, True)]))

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "too_large"
    assert (await db_session.scalars(select(ImportJob))).all() == []
    assert (await db_session.scalars(select(Job).where(Job.kind == KIND))).all() == []
    assert list(storage_path("imports", "x").parent.iterdir()) == []


async def test_one_flag_per_file(auth_client, export_storage, tmp_path):
    key = own_docx(tmp_path / "answer_key.docx", ITEMS)
    body = _upload([(key, True)])
    body["data"]["ownCheckedWork"] = ["true", "false"]

    response = await auth_client.post("/imports", **body)

    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Send one ownCheckedWork flag per file."


async def test_another_teachers_import_is_not_found(
    auth_client, db_session, other_teacher, export_storage, tmp_path
):
    key = own_docx(tmp_path / "answer_key.docx", ITEMS)
    job = await queue_import(db_session, other_teacher.id, key, checked=True)

    response = await auth_client.get(f"/imports/{job.id}")

    assert response.status_code == 404

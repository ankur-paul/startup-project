"""Import of a Word file in another format: chunks, AI extraction, then Accept or Discard in Review
(T16, PLAN.md §8 step 3). The model is `fake_anthropic`; `test_extract_eval.py` calls the real one.
"""

import json
import re
from pathlib import Path

import pytest
from sqlalchemy import select

from app.agent.models import LlmCall
from app.bank.models import AnswerStyle, QuestionOrigin, Upload
from app.imports import pipeline
from app.imports.extract import split_chunks
from app.imports.models import ImportFormat, ImportResult, ImportResultState, ImportState
from app.storage import storage_path
from tests.fixtures.imports import queue_import
from tests.fixtures.llm import reply

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "imports"
NUMBERED = FIXTURES / "numbered_with_answers.docx"


def extraction(*items: tuple[str, str | None, str]) -> dict:
    """A model reply that `extract` parses: (question_md, answer_md, style_guess) each."""
    body = {"items": [{"question_md": q, "answer_md": a, "style_guess": s} for q, a, s in items]}
    return reply(json.dumps(body))


ITEMS = [
    ("Why is the C–X bond in haloalkanes polar?", "Halogen is more electronegative.", "short"),
    (
        "Write the product when \\ce{CH3CH2Br} reacts with aqueous KOH.",
        "Ethanol, \\ce{CH3CH2OH}.",
        "short",
    ),
    ("Define order of a reaction.", None, "short"),
]


async def _import(db_session, teacher_id, path=NUMBERED, checked=False):
    job = await queue_import(db_session, teacher_id, path, checked)
    await pipeline.run_import(db_session, job.id)
    await db_session.refresh(job)
    return job


async def _results(db_session, job_id):
    return (
        await db_session.scalars(
            select(ImportResult)
            .where(ImportResult.import_job_id == job_id)
            .order_by(ImportResult.created_at)
        )
    ).all()


# --- chunks ---------------------------------------------------------------------------------------


def _question(n: int, words: int = 30) -> str:
    """A numbered Question with an Answer whose own numbered steps restart at 1."""
    filler = " ".join(["word"] * words)
    return (
        f"{n}\\. Question {n}: {filler}?\n\n"
        f"**Ans.** Answer {n}, in steps:\n\n1. first {filler}\n2. second {filler}"
    )


def test_chunks_cut_between_questions_never_inside_one():
    md = "# Chapter 1\n\n" + "\n\n".join(_question(n) for n in range(1, 21))

    chunks = split_chunks(md, max_words=300)

    assert len(chunks) > 3
    assert all(len(c.split()) <= 300 for c in chunks)
    # Every Question is whole, with its Answer and both its steps, in exactly one chunk.
    for n in range(1, 21):
        holding = [c for c in chunks if f"Question {n}:" in c]
        assert len(holding) == 1, n
        assert f"Answer {n}," in holding[0] and holding[0].count("2. second") >= 1
    # Every chunk after the first starts at a Question, not at an Answer or a step.
    assert all(re.match(r"\d+\\\. Question", c) for c in chunks[1:])
    assert "\n\n".join(chunks).replace("\n\n", " ").split() == md.replace("\n\n", " ").split()


def test_chunks_prefer_headings_and_follow_q_labels():
    md = "\n\n".join(
        f"# Chapter {c}\n\n" + "\n\n".join(f"**Q{n}.** Question {c}.{n}?" for n in range(1, 4))
        for c in range(1, 4)
    )

    assert split_chunks(md, max_words=1000) == [md]
    chunks = split_chunks(md, max_words=15)
    assert [c.splitlines()[0] for c in chunks] == ["# Chapter 1", "# Chapter 2", "# Chapter 3"]
    chunks = split_chunks(md, max_words=5)
    assert chunks[0] == "# Chapter 1\n\n**Q1.** Question 1.1?"
    assert chunks[1] == "**Q2.** Question 1.2?"


def test_a_section_with_nowhere_to_cut_stays_whole():
    md = "Notes. " + " ".join(["word"] * 500)

    assert split_chunks(md, max_words=100) == [md]


# --- extraction -----------------------------------------------------------------------------------


async def test_another_format_becomes_pending_results(
    db_session, other_teacher, export_storage, fake_anthropic
):
    fake_anthropic.queue(extraction(*ITEMS))

    job = await _import(db_session, other_teacher.id)

    assert (job.state, job.format) == (ImportState.done, ImportFormat.other), job.error
    assert job.summary == {
        "questionsAdded": 0,
        "possibleDuplicates": 0,
        "needsReview": 3,
        "unreadable": 0,
    }
    results = await _results(db_session, job.id)
    assert [(r.question_md, r.answer_md, r.style_guess, r.state) for r in results] == [
        (q, a, AnswerStyle(s), ImportResultState.pending) for q, a, s in ITEMS
    ]
    # The model got the file as Markdown: formulas in \ce{}, the picture saved as an upload.
    [request] = fake_anthropic.requests
    sent = request["messages"][0]["content"]
    assert "\\ce{CH3CH2Br}" in sent and "**Ans.**" in sent
    [upload] = (
        await db_session.scalars(select(Upload).where(Upload.teacher_id == other_teacher.id))
    ).all()
    assert f"](/files/uploads/{upload.path})" in sent
    assert storage_path("uploads", upload.path).exists()
    [call] = (await db_session.scalars(select(LlmCall))).all()
    assert call.purpose == "import_extract"


async def test_each_chunk_is_its_own_call_and_results_keep_file_order(
    db_session, other_teacher, export_storage, fake_anthropic, monkeypatch
):
    monkeypatch.setattr(pipeline, "split_chunks", lambda md: split_chunks(md, max_words=40))

    def the_items_in_this_chunk(request):
        chunk = request["messages"][0]["content"]
        return extraction(*(item for item in ITEMS if item[0] in chunk))

    fake_anthropic.queue(*[the_items_in_this_chunk] * 20)

    job = await _import(db_session, other_teacher.id)

    assert job.state == ImportState.done, job.error
    calls = len(fake_anthropic.requests)
    assert calls > 3
    assert [r.question_md for r in await _results(db_session, job.id)] == [q for q, _, _ in ITEMS]
    # Chapter 4's heading starts a chunk of its own.
    assert any(
        r["messages"][0]["content"].startswith("<file_part>\n# Chapter 4")
        for r in fake_anthropic.requests
    )


async def test_a_custom_style_guess_counts_as_detailed_and_blanks_are_dropped(
    db_session, other_teacher, export_storage, fake_anthropic
):
    fake_anthropic.queue(extraction(("Explain SN1.", "  ", "custom"), ("   ", "Orphan.", "short")))

    job = await _import(db_session, other_teacher.id)

    [result] = await _results(db_session, job.id)
    assert (result.question_md, result.answer_md, result.style_guess) == (
        "Explain SN1.",
        None,
        AnswerStyle.detailed,
    )
    assert job.summary["needsReview"] == 1


async def test_when_the_model_call_fails_the_import_fails_and_keeps_nothing(
    db_session, other_teacher, export_storage, fake_anthropic
):
    # Nothing queued: the fake answers 400, as the API would on a bad request.
    job = await _import(db_session, other_teacher.id)

    assert (job.state, job.error) == (ImportState.failed, pipeline.AI_UNAVAILABLE)
    assert job.summary["unreadable"] == 1
    assert await _results(db_session, job.id) == []
    uploads = (
        await db_session.scalars(select(Upload).where(Upload.teacher_id == other_teacher.id))
    ).all()
    assert uploads == []
    assert list(storage_path("uploads", "x").parent.iterdir()) == []


# --- accept and discard ---------------------------------------------------------------------------


async def _pending(db_session, teacher, fake_anthropic, checked=False, items=ITEMS):
    fake_anthropic.queue(extraction(*items))
    job = await _import(db_session, teacher.id, checked=checked)
    return await _results(db_session, job.id)


@pytest.mark.parametrize(("checked", "status"), [(True, "verified"), (False, "unverified")])
async def test_accept_adds_the_question_and_answer_with_the_files_status(
    auth_client, db_session, teacher, export_storage, fake_anthropic, checked, status
):
    results = await _pending(db_session, teacher, fake_anthropic, checked)

    response = await auth_client.post(f"/import-results/{results[1].id}/accept")

    assert response.status_code == 200, response.text
    question = response.json()["question"]
    assert question["body"] == ITEMS[1][0]
    [answer] = question["answers"]
    assert (answer["style"], answer["body"], answer["status"], answer["source"]) == (
        "short",
        ITEMS[1][1],
        status,
        "import",
    )
    assert [q["id"] for q in (await auth_client.get("/questions")).json()] == [question["id"]]
    review = (await auth_client.get("/review")).json()
    assert [r["id"] for r in review["importResults"]] == [str(results[0].id), str(results[2].id)]


async def test_accept_without_an_answer_adds_the_question_alone(
    auth_client, db_session, teacher, export_storage, fake_anthropic
):
    results = await _pending(db_session, teacher, fake_anthropic, checked=True)

    response = await auth_client.post(f"/import-results/{results[2].id}/accept", json={})

    assert response.status_code == 200, response.text
    assert response.json()["question"]["answers"] == []


async def test_an_edited_accept_uses_the_edited_text(
    auth_client, db_session, teacher, export_storage, fake_anthropic
):
    results = await _pending(db_session, teacher, fake_anthropic, checked=True)

    edited = await auth_client.post(
        f"/import-results/{results[0].id}/accept",
        json={"questionMd": "Why is the C–Cl bond polar?", "answerMd": "Cl pulls the electrons."},
    )
    dropped = await auth_client.post(
        f"/import-results/{results[1].id}/accept", json={"answerMd": None}
    )

    question = edited.json()["question"]
    assert question["body"] == "Why is the C–Cl bond polar?"
    assert [a["body"] for a in question["answers"]] == ["Cl pulls the electrons."]
    assert dropped.json()["question"]["body"] == ITEMS[1][0]
    assert dropped.json()["question"]["answers"] == []


async def test_an_empty_question_is_refused(
    auth_client, db_session, teacher, export_storage, fake_anthropic
):
    results = await _pending(db_session, teacher, fake_anthropic)

    response = await auth_client.post(
        f"/import-results/{results[0].id}/accept", json={"questionMd": "   "}
    )

    assert response.status_code == 422
    assert (await auth_client.get("/questions")).json() == []


async def test_accept_dedupes_an_exact_duplicate_into_the_stored_question(
    auth_client, db_session, teacher, api_bank, export_storage, fake_anthropic
):
    stored = await api_bank.create_question(ITEMS[1][0], QuestionOrigin.manual)
    results = await _pending(db_session, teacher, fake_anthropic, checked=True)

    response = await auth_client.post(f"/import-results/{results[1].id}/accept")

    question = response.json()["question"]
    assert question["id"] == str(stored.id)
    # The stored Question had no short Answer, so the imported one moved to it.
    assert [(a["style"], a["status"]) for a in question["answers"]] == [("short", "verified")]
    assert [q["id"] for q in (await auth_client.get("/questions")).json()] == [str(stored.id)]


async def test_discard_hides_the_result_and_adds_nothing(
    auth_client, db_session, teacher, export_storage, fake_anthropic
):
    results = await _pending(db_session, teacher, fake_anthropic)

    response = await auth_client.post(f"/import-results/{results[0].id}/discard")

    assert response.status_code == 204
    await db_session.refresh(results[0])
    assert results[0].state == ImportResultState.discarded
    review = (await auth_client.get("/review")).json()
    assert str(results[0].id) not in [r["id"] for r in review["importResults"]]
    assert (await auth_client.get("/questions")).json() == []


async def test_a_decided_or_another_teachers_result_is_not_found(
    auth_client, db_session, other_teacher, teacher, export_storage, fake_anthropic
):
    mine = await _pending(db_session, teacher, fake_anthropic)
    theirs = await _pending(db_session, other_teacher, fake_anthropic)
    await auth_client.post(f"/import-results/{mine[0].id}/discard")

    for result_id, verb in [
        (mine[0].id, "accept"),
        (mine[0].id, "discard"),
        (theirs[0].id, "accept"),
        (theirs[0].id, "discard"),
    ]:
        response = await auth_client.post(f"/import-results/{result_id}/{verb}")
        assert response.status_code == 404, (result_id, verb)
        assert response.json()["error"]["code"] == "not_found"

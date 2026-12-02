"""`GET /review` (T15) and the dedupe step of an Import, end to end."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.bank import verification
from app.bank.models import Answer, AnswerStyle, QuestionOrigin
from app.bank.verification import VerificationEventKind
from app.imports.models import ImportResult, ImportResultState
from app.imports.pipeline import run_import
from app.papers.docx_export import ExportItem
from tests.fixtures.imports import own_docx, queue_import

MANUAL = QuestionOrigin.manual
T0 = datetime(2026, 11, 1, tzinfo=UTC)


async def test_answers_to_check_puts_used_unreviewed_first_then_oldest(
    auth_client, db_session, api_bank, api_action
):
    question = await api_bank.create_question("What is \\ce{H2O}?", MANUAL)
    other = await api_bank.create_question("What is \\ce{CO2}?", MANUAL)
    ask = api_bank.save_answer

    newest = await ask(api_action, question.id, AnswerStyle.short, "Water.", approve=False)
    oldest = await ask(api_action, other.id, AnswerStyle.short, "Carbon dioxide.", approve=False)
    used = await ask(api_action, question.id, AnswerStyle.detailed, "H2O.", approve=False)
    await verification.apply(db_session, used, VerificationEventKind.export_unreviewed, None)
    middle = await ask(api_action, other.id, AnswerStyle.detailed, "CO2.", approve=False)
    verified = await ask(api_action, other.id, AnswerStyle.step_by_step, "1. C.", approve=True)
    for days, answer in enumerate([oldest, used, middle, newest, verified]):
        answer.created_at = T0 + timedelta(days=days)
    await db_session.flush()

    review = (await auth_client.get("/review")).json()

    assert [i["answer"]["id"] for i in review["answersToCheck"]] == [
        str(a.id) for a in (used, oldest, middle, newest)
    ]
    first = review["answersToCheck"][0]
    assert first["answer"]["status"] == "used_unreviewed"
    assert first["question"]["id"] == str(question.id)


async def test_hidden_questions_and_their_answers_are_left_out(
    auth_client, db_session, api_bank, api_action
):
    question = await api_bank.create_question("What is \\ce{H2O}?", MANUAL)
    await api_bank.save_answer(api_action, question.id, AnswerStyle.short, "Water.", approve=False)
    await api_bank.delete_question(api_action, question.id)

    review = (await auth_client.get("/review")).json()

    assert review == {"answersToCheck": [], "possibleDuplicates": [], "importResults": []}


async def test_pending_import_results_are_listed_with_their_file(
    auth_client, db_session, teacher, export_storage, tmp_path
):
    job = await queue_import(db_session, teacher.id, own_docx(tmp_path / "a.docx", ITEMS), False)
    pending = ImportResult(import_job_id=job.id, question_md="Q?", style_guess=AnswerStyle.short)
    done = ImportResult(
        import_job_id=job.id,
        question_md="Done?",
        style_guess=AnswerStyle.short,
        state=ImportResultState.accepted,
    )
    db_session.add_all([pending, done])
    await db_session.flush()

    [result] = (await auth_client.get("/review")).json()["importResults"]

    assert result["id"] == str(pending.id)
    assert (result["importId"], result["filename"]) == (str(job.id), "a.docx")
    assert (result["questionMd"], result["styleGuess"]) == ("Q?", "short")
    assert result["ownCheckedWork"] is False


async def test_import_results_carry_the_files_own_checked_work(
    auth_client, db_session, teacher, export_storage, tmp_path
):
    job = await queue_import(db_session, teacher.id, own_docx(tmp_path / "a.docx", ITEMS), True)
    db_session.add(
        ImportResult(import_job_id=job.id, question_md="Q?", style_guess=AnswerStyle.short)
    )
    await db_session.flush()

    [result] = (await auth_client.get("/review")).json()["importResults"]

    assert result["ownCheckedWork"] is True


# --- the ticket's Check: import twice, then a reworded copy ---

ITEMS = [
    ExportItem(
        r"Explain why tert-butyl bromide, \ce{(CH3)3CBr}, undergoes SN1 hydrolysis faster than "
        r"methyl bromide, \ce{CH3Br}.",
        AnswerStyle.short,
        None,
        "The tertiary carbocation is more stable.",
    ),
    ExportItem(r"Name \ce{NaCl}.", AnswerStyle.detailed, None, "Sodium chloride."),
]
REWORDED = ExportItem(
    r"Explain why tert-butyl bromide, \ce{(CH3)3CBr}, undergoes SN1 hydrolysis more quickly "
    r"than methyl bromide, \ce{CH3Br}.",
    AnswerStyle.detailed,
    None,
    "Because the tertiary carbocation is stabilised by three methyl groups.",
)


async def _import(db_session, teacher, path):
    job = await queue_import(db_session, teacher.id, path, checked=True)
    await run_import(db_session, job.id)
    return job.summary


async def test_import_twice_then_a_reworded_copy(
    auth_client, db_session, teacher, export_storage, tmp_path
):
    file = own_docx(tmp_path / "key.docx", ITEMS)
    first = await _import(db_session, teacher, file)
    assert (first["questionsAdded"], first["possibleDuplicates"]) == (2, 0)

    second = await _import(db_session, teacher, file)
    assert (second["questionsAdded"], second["possibleDuplicates"]) == (0, 0)
    assert len((await auth_client.get("/questions")).json()) == 2

    reworded = own_docx(tmp_path / "reworded.docx", [REWORDED, ITEMS[1]])
    third = await _import(db_session, teacher, reworded)
    assert (third["questionsAdded"], third["possibleDuplicates"]) == (1, 1)

    [duplicate] = (await auth_client.get("/review")).json()["possibleDuplicates"]
    assert "more quickly" in duplicate["newQuestion"]["body"]
    assert "faster" in duplicate["candidate"]["body"]

    decided = await auth_client.post(
        "/match-decisions",
        json={
            "newQuestionId": duplicate["newQuestion"]["id"],
            "candidateQuestionId": duplicate["candidate"]["id"],
            "decision": "same",
        },
    )
    assert decided.status_code == 200, decided.text
    assert (await auth_client.get("/review")).json()["possibleDuplicates"] == []
    # The reworded file's detailed Answer moved to the stored Question; its own short one stays.
    stored = decided.json()["question"]
    assert sorted(a["style"] for a in stored["answers"]) == ["detailed", "short"]
    assert all(a["status"] == "verified" for a in stored["answers"])
    hidden = await db_session.scalars(
        select(Answer).where(Answer.question_id == duplicate["newQuestion"]["id"])
    )
    assert list(hidden) == []

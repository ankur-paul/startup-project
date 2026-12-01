""" "Draft with AI" outside chat: `POST /questions/:id/answers {draft: true}` (T23)."""

from sqlalchemy import select

from app.agent.models import Conversation, LlmCall
from app.agent.prompt import SYSTEM_PROMPT
from app.bank.models import AnswerStyle, QuestionOrigin, SourceKind
from app.bank.service import TeacherBank
from tests.fixtures.llm import reply

MANUAL = QuestionOrigin.manual
SN1 = r"Why does \ce{(CH3)3CBr} react by SN1?"
DRAFT = r"The 3° carbocation \ce{(CH3)3C+} is stable, so the first step is fast."


async def _draft(auth_client, question_id, style="short", **extra):
    return await auth_client.post(
        f"/questions/{question_id}/answers", json={"style": style, "draft": True, **extra}
    )


def _user_text(request) -> str:
    [message] = request["messages"]
    return message["content"]


async def test_draft_is_an_unverified_ai_answer(auth_client, fake_anthropic, api_bank, db_session):
    question = await api_bank.create_question(SN1, MANUAL)
    fake_anthropic.queue(reply(DRAFT))

    response = await _draft(auth_client, question.id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["source"], body["style"]) == ("unverified", "ai", "short")
    assert (body["body"], body["questionId"]) == (DRAFT, str(question.id))
    detail = (await auth_client.get(f"/questions/{question.id}")).json()
    assert [a["id"] for a in detail["answers"]] == [body["id"]]
    # One model call, logged as "draft"; no conversation stored.
    [request] = fake_anthropic.requests
    assert request["system"] == SYSTEM_PROMPT
    assert "tools" not in request
    assert SN1 in _user_text(request) and "short" in _user_text(request)
    assert [c.purpose for c in await db_session.scalars(select(LlmCall))] == ["draft"]
    assert (await db_session.scalars(select(Conversation))).all() == []


async def test_prompt_has_verified_references_not_drafts(
    auth_client, fake_anthropic, api_bank, api_agent_bank, api_action
):
    question = await api_bank.create_question(r"Why does \ce{(CH3)3CCl} react by SN1?", MANUAL)
    similar = await api_bank.create_question(SN1, MANUAL)
    await api_bank.save_answer(
        api_action, similar.id, AnswerStyle.short, "Verified: carbocation stability.", approve=True
    )
    await api_agent_bank.add_draft_answer(
        similar.id, AnswerStyle.detailed, "Unverified draft text.", SourceKind.ai
    )
    # The Question's own Verified Answer in another style is a reference too.
    await api_bank.save_answer(
        api_action, question.id, AnswerStyle.detailed, "Verified: own detailed.", approve=True
    )
    fake_anthropic.queue(reply(DRAFT))

    response = await _draft(auth_client, question.id)

    assert response.status_code == 200, response.text
    sent = _user_text(fake_anthropic.requests[0])
    assert "Verified: carbocation stability." in sent
    assert "Verified: own detailed." in sent
    assert "Unverified draft text." not in sent


async def test_existing_style_is_409_without_a_model_call(
    auth_client, fake_anthropic, api_bank, api_action
):
    question = await api_bank.create_question(SN1, MANUAL)
    await api_bank.save_answer(api_action, question.id, AnswerStyle.short, "Mine.", approve=False)

    response = await _draft(auth_client, question.id)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "answer_exists"
    assert fake_anthropic.requests == []


async def test_custom_style_by_name(auth_client, fake_anthropic, api_bank, api_action):
    question = await api_bank.create_question(SN1, MANUAL)
    await api_bank.save_answer(
        api_action,
        question.id,
        AnswerStyle.custom,
        "One line.",
        approve=False,
        custom_style_name="One-liner",
    )

    taken = await _draft(auth_client, question.id, "custom", customStyleName=" One-liner ")
    assert taken.status_code == 409
    missing = await _draft(auth_client, question.id, "custom")
    assert missing.status_code == 422

    fake_anthropic.queue(reply(DRAFT))
    response = await _draft(auth_client, question.id, "custom", customStyleName="Exam board")
    assert response.status_code == 200, response.text
    assert response.json()["customStyleName"] == "Exam board"
    assert "custom: Exam board" in _user_text(fake_anthropic.requests[0])


async def test_refusal_is_502_and_saves_nothing(auth_client, fake_anthropic, api_bank, db_session):
    question = await api_bank.create_question(SN1, MANUAL)
    fake_anthropic.queue(reply("", stop_reason="refusal"))

    response = await _draft(auth_client, question.id)

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "draft_failed"
    assert (await auth_client.get(f"/questions/{question.id}")).json()["answers"] == []
    assert [c.purpose for c in await db_session.scalars(select(LlmCall))] == ["draft"]


async def test_other_teachers_question_is_404(
    auth_client, fake_anthropic, other_teacher, db_session
):
    theirs = await TeacherBank(db_session, other_teacher.id).create_question(SN1, MANUAL)

    response = await _draft(auth_client, theirs.id)

    assert response.status_code == 404
    assert fake_anthropic.requests == []

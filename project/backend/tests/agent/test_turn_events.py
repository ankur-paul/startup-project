"""Scripted tool-runner turns: the events a turn sends when the model calls our tools."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import runner
from app.agent.events import AnswerEvent, ChatEvent, StatusEvent
from app.agent.models import Conversation
from app.bank.models import Answer, AnswerStyle, Question, Teacher, VerificationStatus
from app.bank.service import AgentBank
from tests.agent.test_runner import turn
from tests.fixtures.llm import FakeAnthropic, last_tool_result, reply, tool_use

QUESTION = "Explain the SN1 mechanism of tert-butyl bromide with water"
UI_ONLY = ("status", "text_delta")


def domain(events: list[ChatEvent]) -> list[str]:
    """Event names without status lines and text deltas."""
    return [e.event_name for e in events if e.event_name not in UI_ONLY]


def draft(request: dict[str, Any]) -> dict[str, Any]:
    """Draft an Answer to the Question `save_question` just returned."""
    question_id = last_tool_result(request)["questionId"]
    body = {"question_id": question_id, "style": "step_by_step", "body_md": "1. C–Br breaks."}
    return reply(tool_use("add_draft_answer", body))


async def test_save_and_draft(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(
        reply(tool_use("search_bank", {"query": QUESTION})),
        reply(tool_use("save_question", {"body_md": QUESTION})),
        draft,
        reply("Drafted a step-by-step answer."),
    )

    events = await turn(db_session, teacher, conversation, QUESTION)

    assert domain(events) == ["question_saved", "answer", "done"]
    statuses = [e.text for e in events if isinstance(e, StatusEvent)]
    assert statuses == [runner.SEARCHING, runner.WRITING]
    [answer] = [e for e in events if isinstance(e, AnswerEvent)]
    assert answer.answer.status == VerificationStatus.unverified
    saved = await db_session.scalar(select(Question).where(Question.teacher_id == teacher.id))
    assert saved is not None and saved.body_md == QUESTION
    assert answer.answer.question_id == saved.id


async def test_make_it_shorter_revises_the_same_answer(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    bank = AgentBank(db_session, teacher.id)
    question = await bank.save_question(QUESTION)
    first = await bank.add_draft_answer(question.id, AnswerStyle.short, "A long answer.", "ai")
    shorter = {"answer_id": str(first.id), "body_md": "Short."}
    fake_anthropic.queue(reply(tool_use("revise_draft_answer", shorter)), reply("Shortened."))

    events = await turn(db_session, teacher, conversation, "make it shorter")

    assert domain(events) == ["answer", "done"]
    [answer] = [e for e in events if isinstance(e, AnswerEvent)]
    assert (answer.answer.id, answer.answer.version) == (first.id, 2)


async def test_approve_request_only_highlights(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    bank = AgentBank(db_session, teacher.id)
    question = await bank.save_question(QUESTION)
    draft = await bank.add_draft_answer(question.id, AnswerStyle.short, "Carbocation.", "ai")
    fake_anthropic.queue(
        reply(tool_use("request_approval", {"answer_id": str(draft.id)})),
        reply("Press Approve on the card once you've read it."),
    )

    events = await turn(db_session, teacher, conversation, "approve it")

    assert domain(events) == ["approval_requested", "done"]
    stored = await db_session.scalar(select(Answer).where(Answer.id == draft.id))
    assert stored is not None and stored.status == VerificationStatus.unverified

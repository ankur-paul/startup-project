"""T21: `build_paper` makes a Paper from chat and sends one `paper_created` summary."""

import asyncio
import json
import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.events import ChatEvent, PaperCreatedEvent, PaperSummary
from app.agent.runner import TurnContext
from app.agent.tools import PAPER_CREATED_NOTE, make_tools
from app.bank.actions import TeacherAction
from app.bank.models import (
    Answer,
    AnswerStyle,
    Question,
    QuestionOrigin,
    Teacher,
    VerificationEvent,
)
from app.bank.service import AgentBank, TeacherBank
from app.papers.models import Paper
from app.papers.service import ItemIn, PaperService


@pytest.fixture
def ctx(db_session: AsyncSession, bank_teacher: Teacher) -> TurnContext:
    return TurnContext(
        session=db_session,
        teacher_id=bank_teacher.id,
        conversation_id=uuid.uuid4(),
        events=asyncio.Queue(),
    )


@pytest.fixture
def tools(ctx: TurnContext, agent_bank: AgentBank) -> dict[str, Any]:
    return {tool.name: tool for tool in make_tools(ctx, agent_bank)}


def events(ctx: TurnContext) -> list[ChatEvent]:
    return [ctx.events.get_nowait() for _ in range(ctx.events.qsize())]


async def build(tools: dict[str, Any], title: str, items: list[tuple[Question, str]]) -> Any:
    args = {
        "title": title,
        "items": [{"question_id": str(q.id), "style": style} for q, style in items],
    }
    return json.loads(await tools["build_paper"].call(args))


@pytest.fixture
async def bank_questions(
    teacher_bank: TeacherBank, agent_bank: AgentBank, bank_action: TeacherAction
) -> dict[str, Question]:
    """Four Questions: a Verified short Answer, an Unverified short draft, no Answer at all, and
    a Verified Answer in a style other than short."""
    qs = {
        name: await teacher_bank.create_question(f"Aldehydes: {name}?", QuestionOrigin.import_)
        for name in ("verified", "draft", "none", "other_style")
    }
    await teacher_bank.save_answer(
        bank_action, qs["verified"].id, AnswerStyle.short, "Teacher's words.", approve=True
    )
    await agent_bank.add_draft_answer(qs["draft"].id, AnswerStyle.short, "AI words.", "ai")
    await teacher_bank.save_answer(
        bank_action, qs["other_style"].id, AnswerStyle.detailed, "Long.", approve=True
    )
    return qs


async def test_build_paper_creates_the_paper_in_order_and_sends_one_summary(
    tools: dict[str, Any],
    ctx: TurnContext,
    bank_teacher: Teacher,
    db_session: AsyncSession,
    bank_questions: dict[str, Question],
) -> None:
    order = ["none", "verified", "other_style", "draft"]

    result = await build(tools, "Aldehydes test", [(bank_questions[n], "short") for n in order])

    paper_id = uuid.UUID(result["paperId"])
    items = await PaperService(db_session, bank_teacher.id).items(paper_id)
    assert [i.question_id for i in items] == [bank_questions[n].id for n in order]
    assert {i.style for i in items} == {AnswerStyle.short}

    [event] = events(ctx)
    assert isinstance(event, PaperCreatedEvent)
    assert event.paper.id == paper_id
    assert event.paper.title == "Aldehydes test"
    assert [i.question_id for i in event.paper.items] == [bank_questions[n].id for n in order]
    answer_ids = [i.answer_id is not None for i in event.paper.items]
    assert answer_ids == [False, True, False, True]
    assert event.summary == PaperSummary(questions=4, verified=1, unverified=1, missing=2)
    assert result == {
        "paperId": str(paper_id),
        "questions": 4,
        "verified": 1,
        "unverified": 1,
        "missing": 2,
        "note": PAPER_CREATED_NOTE,
    }


async def test_build_paper_with_a_repeated_question_returns_the_error(
    tools: dict[str, Any],
    ctx: TurnContext,
    db_session: AsyncSession,
    bank_teacher: Teacher,
    bank_questions: dict[str, Question],
) -> None:
    q = bank_questions["verified"]

    result = await build(tools, "Twice", [(q, "short"), (q, "detailed")])

    assert result == {"error": "That Question is already in this Paper."}
    assert events(ctx) == []
    papers = await db_session.scalar(
        select(func.count()).select_from(Paper).where(Paper.teacher_id == bank_teacher.id)
    )
    assert papers == 0


async def test_agent_bank_build_paper_changes_no_answer_status(
    agent_bank: AgentBank, db_session: AsyncSession, bank_questions: dict[str, Question]
) -> None:
    async def statuses() -> dict[uuid.UUID, Any]:
        rows = await db_session.execute(select(Answer.id, Answer.status))
        return {answer_id: status for answer_id, status in rows}

    async def event_count() -> int | None:
        return await db_session.scalar(select(func.count()).select_from(VerificationEvent))

    before, events_before = await statuses(), await event_count()

    await agent_bank.build_paper(
        "Every kind",
        [ItemIn(q.id, style) for q in bank_questions.values() for style in [AnswerStyle.short]],
    )

    assert await statuses() == before
    assert await event_count() == events_before

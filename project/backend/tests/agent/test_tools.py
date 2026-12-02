import asyncio
import inspect
import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.events import AnswerEvent, ApprovalRequestedEvent, ChatEvent, QuestionSavedEvent
from app.agent.runner import TurnContext, build_tools
from app.agent.tools import make_tools
from app.bank.actions import TeacherAction
from app.bank.models import AnswerStyle, Question, QuestionOrigin, Teacher, VerificationStatus
from app.bank.service import AgentBank, TeacherBank

FORBIDDEN = ("approve", "revoke", "delete", "edit_verified", "unapprove")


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


async def call(tools: dict[str, Any], name: str, **input: Any) -> Any:
    return json.loads(await tools[name].call(input))


def closure_values(func: Any, seen: set[int] | None = None) -> Iterator[Any]:
    """Everything `func` closes over, following nested functions."""
    seen = seen if seen is not None else set()
    func = inspect.unwrap(func)
    if id(func) in seen:
        return
    seen.add(id(func))
    for cell in func.__closure__ or ():
        value = cell.cell_contents
        yield value
        if inspect.isfunction(value):
            yield from closure_values(value, seen)


async def question(teacher_bank: TeacherBank, body: str) -> Question:
    return await teacher_bank.create_question(body, QuestionOrigin.import_)


def test_tools_in_order(tools: dict[str, Any]) -> None:
    assert list(tools) == [
        "search_bank",
        "get_question",
        "save_question",
        "propose_match",
        "add_draft_answer",
        "revise_draft_answer",
        "build_paper",
        "request_approval",
    ]


def test_no_tool_can_approve_revoke_delete_or_edit_verified(ctx: TurnContext) -> None:
    for tool in build_tools(ctx):
        assert not any(word in tool.name for word in FORBIDDEN), tool.name


def test_every_tool_holds_an_agent_bank_never_a_teacher_bank(ctx: TurnContext) -> None:
    for tool in build_tools(ctx):
        values = list(closure_values(tool.func))
        assert any(isinstance(v, AgentBank) for v in values), tool.name
        assert not any(isinstance(v, TeacherBank) for v in values), tool.name


async def test_save_question_saves_a_chat_question(
    tools: dict[str, Any], ctx: TurnContext, agent_bank: AgentBank
) -> None:
    result = await call(tools, "save_question", body_md="Why is \\ce{CH4} tetrahedral?")

    saved = await agent_bank.get_question(uuid.UUID(result["questionId"]))
    assert saved.origin == QuestionOrigin.chat
    assert events(ctx) == [QuestionSavedEvent(question_id=saved.id)]


async def test_add_draft_answer_creates_unverified(
    tools: dict[str, Any],
    ctx: TurnContext,
    teacher_bank: TeacherBank,
    bank_action: TeacherAction,
) -> None:
    q = await question(teacher_bank, "SN1 of tert-butyl bromide with water")
    other = await question(teacher_bank, "SN1 of tert-butyl chloride with water")
    verified = await teacher_bank.save_answer(
        bank_action, other.id, AnswerStyle.short, "Carbocation first.", approve=True
    )
    unverified = await teacher_bank.save_answer(
        bank_action, other.id, AnswerStyle.detailed, "Long.", approve=False
    )

    result = await call(
        tools,
        "add_draft_answer",
        question_id=str(q.id),
        style="short",
        body_md="The C–Br bond breaks first.",
        reference_answer_ids=[str(verified.id), str(unverified.id), str(uuid.uuid4())],
    )

    assert result["status"] == "unverified"
    assert result["version"] == 1
    [event] = events(ctx)
    assert isinstance(event, AnswerEvent)
    assert event.answer.status == VerificationStatus.unverified
    assert event.answer.body == "The C–Br bond breaks first."
    assert event.references == [verified.id]  # only Verified Answers count as references


async def test_add_draft_answer_in_a_taken_style_returns_the_error(
    tools: dict[str, Any], ctx: TurnContext, teacher_bank: TeacherBank
) -> None:
    q = await question(teacher_bank, "What is a nucleophile?")
    first = {"question_id": str(q.id), "style": "short", "body_md": "An electron-pair donor."}
    await call(tools, "add_draft_answer", **first)
    events(ctx)

    result = await call(tools, "add_draft_answer", **first)

    assert result == {"error": "This Question already has an Answer in that style."}
    assert events(ctx) == []


async def test_revise_draft_answer_adds_a_version(
    tools: dict[str, Any], ctx: TurnContext, teacher_bank: TeacherBank, agent_bank: AgentBank
) -> None:
    q = await question(teacher_bank, "Define enthalpy.")
    draft = await agent_bank.add_draft_answer(q.id, AnswerStyle.short, "Long text.", "ai")

    result = await call(tools, "revise_draft_answer", answer_id=str(draft.id), body_md="Short.")

    assert result["answerId"] == str(draft.id)
    assert result["version"] == 2
    [event] = events(ctx)
    assert isinstance(event, AnswerEvent)
    assert (event.answer.id, event.answer.body) == (draft.id, "Short.")


async def test_revise_draft_answer_on_a_verified_answer_returns_the_refusal(
    tools: dict[str, Any],
    ctx: TurnContext,
    teacher_bank: TeacherBank,
    bank_action: TeacherAction,
) -> None:
    q = await question(teacher_bank, "Define entropy.")
    verified = await teacher_bank.save_answer(
        bank_action, q.id, AnswerStyle.short, "Teacher's words.", approve=True
    )

    result = await call(tools, "revise_draft_answer", answer_id=str(verified.id), body_md="AI.")

    assert result == {
        "error": "Only an Unverified Answer can be revised by the assistant. Use Edit to change it."
    }
    assert events(ctx) == []
    [version] = await teacher_bank.versions(verified.id)
    assert version.body_md == "Teacher's words."
    assert verified.status == VerificationStatus.verified


async def test_request_approval_changes_nothing(
    tools: dict[str, Any], ctx: TurnContext, teacher_bank: TeacherBank, agent_bank: AgentBank
) -> None:
    q = await question(teacher_bank, "Define pH.")
    draft = await agent_bank.add_draft_answer(q.id, AnswerStyle.short, "$-\\log[H^+]$", "ai")

    await call(tools, "request_approval", answer_id=str(draft.id))

    assert events(ctx) == [ApprovalRequestedEvent(answer_id=draft.id)]
    assert draft.status == VerificationStatus.unverified


async def test_request_approval_for_an_unknown_answer_returns_the_error(
    tools: dict[str, Any], ctx: TurnContext
) -> None:
    result = await call(tools, "request_approval", answer_id=str(uuid.uuid4()))

    assert result == {"error": "Answer not found."}
    assert events(ctx) == []


async def test_search_bank_shows_only_verified_answer_text(
    tools: dict[str, Any], teacher_bank: TeacherBank, bank_action: TeacherAction
) -> None:
    q = await question(teacher_bank, "Explain the SN1 mechanism of tert-butyl bromide")
    await teacher_bank.save_answer(
        bank_action, q.id, AnswerStyle.short, "Teacher's wording.", approve=True
    )
    await teacher_bank.save_answer(
        bank_action, q.id, AnswerStyle.detailed, "Not checked yet.", approve=False
    )

    result = await call(tools, "search_bank", query="SN1 tert-butyl bromide")

    [found] = result["questions"]
    assert found["id"] == str(q.id)
    by_style = {a["style"]: a for a in found["answers"]}
    assert by_style["short"]["status"] == "verified"
    assert by_style["short"]["body"] == "Teacher's wording."
    assert by_style["detailed"]["status"] == "unverified"
    assert "body" not in by_style["detailed"]


async def test_get_question_shows_every_answer_text(
    tools: dict[str, Any], teacher_bank: TeacherBank, agent_bank: AgentBank
) -> None:
    q = await question(teacher_bank, "Define molarity.")
    await agent_bank.add_draft_answer(q.id, AnswerStyle.short, "mol per litre", "ai")

    result = await call(tools, "get_question", question_id=str(q.id))

    assert result["body"] == "Define molarity."
    assert result["answers"][0]["body"] == "mol per litre"

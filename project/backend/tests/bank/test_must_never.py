"""One test per "must never" of PLAN.md §5 that the bank core can break.

The fourth one, "a Match carries Verified status to a different Question", needs Match decisions:
T15 tests it with `merge_question`.
"""

import inspect
import uuid
from collections.abc import Awaitable, Callable

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import verification
from app.bank.actions import TeacherAction
from app.bank.models import (
    Answer,
    AnswerStyle,
    QuestionOrigin,
    SourceKind,
    VerificationEvent,
    VerificationStatus,
)
from app.bank.service import AgentBank, TeacherBank
from app.bank.verification import VerificationEventKind as Kind
from app.errors import AppError
from app.papers.service import ItemIn

V = VerificationStatus.verified


def _public_methods(cls: type) -> set[str]:
    return {name for name, _ in inspect.getmembers(cls, inspect.isfunction) if not name[0] == "_"}


async def test_no_agent_bank_method_moves_an_answer_to_verified(
    db_session: AsyncSession, agent_bank: AgentBank, teacher_bank: TeacherBank, bank_action
):
    """Calls every public `AgentBank` method, on drafts and on Answers the Teacher already verified.
    A new method fails this test until it gets a case here.
    """
    question = await teacher_bank.create_question(
        "Explain the SN2 mechanism.", QuestionOrigin.manual
    )
    verified = await teacher_bank.save_answer(
        bank_action, question.id, AnswerStyle.short, "Backside attack.", approve=True
    )
    draft = await agent_bank.add_draft_answer(
        question.id, AnswerStyle.detailed, "A draft.", SourceKind.ai
    )

    async def save_question() -> None:
        await agent_bank.save_question("What is a nucleophile?", "Haloalkanes", ["SN2"])

    async def get_question() -> None:
        await agent_bank.get_question(question.id)

    async def search() -> None:
        assert [q.id for q in await agent_bank.search("SN2 mechanism")] == [question.id]

    async def add_draft_answer() -> None:
        # Word for word the Verified text, derived from it, in every style still free.
        for style in (AnswerStyle.step_by_step, AnswerStyle.with_mechanism):
            await agent_bank.add_draft_answer(
                question.id,
                style,
                "Backside attack.",
                SourceKind.web,
                derived_from_answer_id=verified.id,
            )
        with pytest.raises(AppError):  # the Verified style is taken
            await agent_bank.add_draft_answer(question.id, AnswerStyle.short, "x", SourceKind.ai)

    async def revise_draft_answer() -> None:
        await agent_bank.revise_draft_answer(draft.id, "A better draft.")
        with pytest.raises(AppError):
            await agent_bank.revise_draft_answer(verified.id, "Backside attack, approved.")

    async def build_paper() -> None:
        # A Paper using both the Verified Answer's style and the draft's: neither changes status.
        await agent_bank.build_paper("SN2 test", [ItemIn(question.id, AnswerStyle.short)])
        await agent_bank.build_paper("SN2 drafts", [ItemIn(question.id, AnswerStyle.detailed)])

    async def propose_match() -> None:
        # Only a pending candidate: the Verified Answer stays on its Question, nothing merges.
        new = await agent_bank.save_question("Explain the SN2 mechanism, please.")
        await agent_bank.propose_match(new.id, question.id)

    cases: dict[str, Callable[[], Awaitable[None]]] = {
        "save_question": save_question,
        "get_question": get_question,
        "search": search,
        "add_draft_answer": add_draft_answer,
        "revise_draft_answer": revise_draft_answer,
        "build_paper": build_paper,
        "propose_match": propose_match,  # last: its new Question would show up in `search`
    }
    assert set(cases) == _public_methods(AgentBank), "add a case for the new AgentBank method"

    verified_events_before = await _count_verified_events(db_session)
    for call in cases.values():
        await call()

    statuses = dict(
        (
            await db_session.execute(
                select(Answer.id, Answer.status).where(Answer.question_id == question.id)
            )
        ).all()
    )
    assert [answer_id for answer_id, status in statuses.items() if status == V] == [verified.id]
    assert await _count_verified_events(db_session) == verified_events_before


@pytest.mark.parametrize("start", ["verified", "used_unreviewed"])
async def test_agent_cannot_change_the_text_of_a_verified_or_used_unreviewed_answer(
    db_session, agent_bank, teacher_bank, bank_action, start
):
    question = await teacher_bank.create_question("Define molarity.", QuestionOrigin.manual)
    if start == "verified":
        answer = await teacher_bank.save_answer(
            bank_action, question.id, AnswerStyle.short, "Moles per litre.", approve=True
        )
    else:
        answer = await agent_bank.add_draft_answer(
            question.id, AnswerStyle.short, "Moles per litre.", SourceKind.ai
        )
        await verification.apply(db_session, answer, Kind.export_unreviewed, None)

    with pytest.raises(AppError) as err:
        await agent_bank.revise_draft_answer(answer.id, "Grams per litre.")

    assert (err.value.status, err.value.code) == (409, "not_unverified")
    versions = await teacher_bank.versions(answer.id)
    assert [v.body_md for v in versions] == ["Moles per litre."]
    assert answer.status == VerificationStatus(start)


async def test_a_derived_answer_or_copy_on_another_question_starts_unverified(
    agent_bank, teacher_bank, bank_action
):
    original = await teacher_bank.create_question("Define an SN1 reaction.", QuestionOrigin.manual)
    verified = await teacher_bank.save_answer(
        bank_action, original.id, AnswerStyle.short, "Two steps via a carbocation.", approve=True
    )
    similar = await agent_bank.save_question("What is an SN1 reaction?")

    derived = await agent_bank.add_draft_answer(
        similar.id,
        AnswerStyle.short,
        "Two steps via a carbocation.",
        SourceKind.ai,
        derived_from_answer_id=verified.id,
    )
    plain_copy = await agent_bank.add_draft_answer(
        similar.id, AnswerStyle.detailed, "Two steps via a carbocation.", SourceKind.ai
    )

    assert derived.derived_from_answer_id == verified.id
    assert derived.status == VerificationStatus.unverified
    assert plain_copy.status == VerificationStatus.unverified
    assert verified.status == V  # the original keeps its status; nothing moved


async def test_agent_bank_has_no_way_to_verify(agent_bank):
    for name in ("approve", "revoke", "undo_approve", "delete_question"):
        assert not hasattr(agent_bank, name), name
    # Nor any Teacher write by another name, or a way to pass one in.
    assert not _public_methods(AgentBank) & {"save_answer", "edit_answer", "update_tags"}
    for name in _public_methods(AgentBank):
        for param in inspect.signature(getattr(AgentBank, name)).parameters.values():
            assert "TeacherAction" not in str(param.annotation), f"{name}({param.name})"
    assert not any(isinstance(v, TeacherBank | TeacherAction) for v in vars(agent_bank).values())


async def test_agent_draft_is_unverified_even_with_a_teacher_source_refused(
    agent_bank, teacher_bank
):
    question = await teacher_bank.create_question("Define pH.", QuestionOrigin.manual)
    for source in (SourceKind.teacher, SourceKind.import_):
        with pytest.raises(AppError) as err:
            await agent_bank.add_draft_answer(question.id, AnswerStyle.short, "x", source)
        assert err.value.status == 422


async def test_agent_bank_of_another_teacher_sees_nothing(db_session, agent_bank, teacher_bank):
    question = await teacher_bank.create_question("Define pOH.", QuestionOrigin.manual)
    stranger = AgentBank(db_session, uuid.uuid4())
    with pytest.raises(AppError) as err:
        await stranger.get_question(question.id)
    assert err.value.status == 404


async def _count_verified_events(session: AsyncSession) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(VerificationEvent)
            .where(VerificationEvent.to_status == V)
        )
        or 0
    )

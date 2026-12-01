"""One test per row of the PLAN.md §5 table, named after the row, plus the log and the refusals."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import verification
from app.bank.actions import TeacherAction
from app.bank.models import (
    Answer,
    AnswerStyle,
    QuestionOrigin,
    SourceKind,
    VerificationActor,
    VerificationEvent,
    VerificationStatus,
)
from app.bank.service import AgentBank, TeacherBank
from app.bank.verification import VerificationEventKind as Kind
from app.errors import AppError

V = VerificationStatus.verified
U = VerificationStatus.unverified
UU = VerificationStatus.used_unreviewed
SHORT = AnswerStyle.short


async def _question(bank: TeacherBank):
    return await bank.create_question("Define an SN1 reaction.", QuestionOrigin.manual)


async def _draft(agent: AgentBank, teacher: TeacherBank) -> Answer:
    question = await _question(teacher)
    return await agent.add_draft_answer(question.id, SHORT, "A draft.", SourceKind.ai)


async def _verified(teacher: TeacherBank, action: TeacherAction) -> Answer:
    question = await _question(teacher)
    return await teacher.save_answer(action, question.id, SHORT, "Checked.", approve=True)


async def _used_unreviewed(session: AsyncSession, agent: AgentBank, teacher: TeacherBank) -> Answer:
    answer = await _draft(agent, teacher)
    await verification.apply(session, answer, Kind.export_unreviewed, None)
    assert answer.status == UU
    return answer


async def _events(session: AsyncSession, answer: Answer) -> list[VerificationEvent]:
    rows = await session.scalars(
        select(VerificationEvent)
        .where(VerificationEvent.answer_id == answer.id)
        .order_by(VerificationEvent.created_at)
    )
    return list(rows)


async def _last_event(session: AsyncSession, answer: Answer) -> VerificationEvent:
    return (await _events(session, answer))[-1]


async def _body(teacher: TeacherBank, answer: Answer) -> str:
    return (await teacher.versions(answer.id))[-1].body_md


# --- the §5 table, row by row ---


async def test_new_ai_or_web_draft_is_unverified(db_session, agent_bank, teacher_bank):
    question = await _question(teacher_bank)
    ai = await agent_bank.add_draft_answer(question.id, SHORT, "AI draft.", SourceKind.ai)
    web = await agent_bank.add_draft_answer(
        question.id,
        AnswerStyle.detailed,
        "From the web.",
        SourceKind.web,
        web_sources=[{"title": "LibreTexts", "url": "https://example.org"}],
    )
    for answer in (ai, web):
        assert answer.status == U
        event = await _last_event(db_session, answer)
        assert (event.from_status, event.to_status, event.method, event.actor) == (
            None,
            U,
            Kind.ai_draft,
            VerificationActor.system,
        )
    assert (await teacher_bank.versions(web.id))[0].web_sources[0]["title"] == "LibreTexts"


async def test_new_teacher_answer_save_and_approve_is_verified(
    db_session, teacher_bank, bank_action
):
    answer = await _verified(teacher_bank, bank_action)
    assert answer.status == V
    assert answer.source == SourceKind.teacher
    event = await _last_event(db_session, answer)
    assert (event.from_status, event.to_status, event.method, event.actor) == (
        None,
        V,
        Kind.save_and_approve,
        VerificationActor.teacher,
    )


async def test_new_teacher_answer_save_as_unverified_is_unverified(
    db_session, teacher_bank, bank_action
):
    question = await _question(teacher_bank)
    answer = await teacher_bank.save_answer(bank_action, question.id, SHORT, "Not checked.", False)
    assert answer.status == U
    assert (await _last_event(db_session, answer)).method == Kind.save_unverified


async def test_new_import_marked_own_checked_work_is_verified(
    db_session, teacher_bank, bank_action
):
    answer = await _new_answer(db_session, teacher_bank)
    await verification.apply(db_session, answer, Kind.import_checked, bank_action)
    db_session.add(answer)
    assert answer.status == V
    event = await _last_event(db_session, answer)
    assert (event.method, event.actor) == (Kind.import_checked, VerificationActor.teacher)


async def test_new_import_not_marked_is_unverified(db_session, teacher_bank):
    answer = await _new_answer(db_session, teacher_bank)
    await verification.apply(db_session, answer, Kind.import_unchecked, None)
    db_session.add(answer)
    assert answer.status == U
    event = await _last_event(db_session, answer)
    assert (event.method, event.actor) == (Kind.import_unchecked, VerificationActor.system)


@pytest.mark.parametrize("start", ["unverified", "used_unreviewed"])
async def test_unverified_or_used_unreviewed_approve_is_verified(
    db_session, agent_bank, teacher_bank, bank_action, start
):
    if start == "unverified":
        answer = await _draft(agent_bank, teacher_bank)
    else:
        answer = await _used_unreviewed(db_session, agent_bank, teacher_bank)
    answer = await teacher_bank.approve(bank_action, answer.id)
    assert answer.status == V
    event = await _last_event(db_session, answer)
    assert (event.from_status, event.to_status, event.method) == (
        VerificationStatus(start),
        V,
        Kind.approve,
    )


@pytest.mark.parametrize("start", ["unverified", "verified", "used_unreviewed"])
async def test_any_edit_and_save_and_approve_is_verified_new_version(
    db_session, agent_bank, teacher_bank, bank_action, start
):
    answer = await _answer_in(start, db_session, agent_bank, teacher_bank, bank_action)
    before = answer.current_version_id
    answer = await teacher_bank.edit_answer(bank_action, answer.id, "Fixed and checked.", True)
    assert answer.status == V
    assert answer.current_version_id != before
    assert await _body(teacher_bank, answer) == "Fixed and checked."
    assert (await _last_event(db_session, answer)).answer_version_id == answer.current_version_id


async def test_verified_edit_and_save_as_unverified_is_unverified_new_version(
    db_session, teacher_bank, bank_action
):
    answer = await _verified(teacher_bank, bank_action)
    answer = await teacher_bank.edit_answer(bank_action, answer.id, "Changed, not checked.", False)
    assert answer.status == U
    versions = await teacher_bank.versions(answer.id)
    assert [v.version for v in versions] == [1, 2]
    event = await _last_event(db_session, answer)
    assert (event.from_status, event.to_status, event.method) == (V, U, Kind.save_unverified)


async def test_verified_revoke_is_unverified(db_session, teacher_bank, bank_action):
    answer = await _verified(teacher_bank, bank_action)
    answer = await teacher_bank.revoke(bank_action, answer.id)
    assert answer.status == U
    event = await _last_event(db_session, answer)
    assert (event.from_status, event.to_status, event.method) == (V, U, Kind.revoke)


@pytest.mark.parametrize("start", ["unverified", "used_unreviewed"])
async def test_verified_undo_of_recent_approve_returns_to_status_before(
    db_session, agent_bank, teacher_bank, bank_action, start
):
    answer = await _answer_in(start, db_session, agent_bank, teacher_bank, bank_action)
    await teacher_bank.approve(bank_action, answer.id)
    answer = await teacher_bank.undo_approve(bank_action, answer.id)
    assert answer.status == VerificationStatus(start)
    event = await _last_event(db_session, answer)
    assert (event.from_status, event.to_status, event.method) == (
        V,
        VerificationStatus(start),
        Kind.undo,
    )


async def test_unverified_exported_with_accept_unverified_is_used_unreviewed(
    db_session, agent_bank, teacher_bank
):
    answer = await _draft(agent_bank, teacher_bank)
    await verification.apply(db_session, answer, Kind.export_unreviewed, None)
    assert answer.status == UU
    event = await _last_event(db_session, answer)
    assert (event.from_status, event.to_status, event.actor) == (U, UU, VerificationActor.system)


async def test_used_unreviewed_edit_and_save_as_unverified_stays_used_unreviewed(
    db_session, agent_bank, teacher_bank, bank_action
):
    answer = await _used_unreviewed(db_session, agent_bank, teacher_bank)
    answer = await teacher_bank.edit_answer(bank_action, answer.id, "Tidied wording.", False)
    assert answer.status == UU
    assert await _body(teacher_bank, answer) == "Tidied wording."


async def test_any_agent_revises_draft_must_be_unverified_and_stays_unverified(
    db_session, agent_bank, teacher_bank, bank_action
):
    answer = await _draft(agent_bank, teacher_bank)
    answer = await agent_bank.revise_draft_answer(answer.id, "Better draft.")
    assert answer.status == U
    event = await _last_event(db_session, answer)
    assert (event.from_status, event.to_status, event.method, event.actor) == (
        U,
        U,
        Kind.agent_revise,
        VerificationActor.system,
    )
    for start in ("verified", "used_unreviewed"):
        other = await _answer_in(start, db_session, agent_bank, teacher_bank, bank_action)
        with pytest.raises(AppError) as err:
            await agent_bank.revise_draft_answer(other.id, "Sneaky change.")
        assert (err.value.status, err.value.code) == (409, "not_unverified")


# --- refusals and the log ---


async def test_undo_refused_after_the_window(db_session, agent_bank, teacher_bank, bank_action):
    answer = await _draft(agent_bank, teacher_bank)
    await teacher_bank.approve(bank_action, answer.id)
    await db_session.execute(
        update(VerificationEvent)
        .where(VerificationEvent.answer_id == answer.id, VerificationEvent.method == Kind.approve)
        .values(created_at=VerificationEvent.created_at - timedelta(minutes=6))
    )
    with pytest.raises(AppError) as err:
        await teacher_bank.undo_approve(bank_action, answer.id)
    assert (err.value.status, err.value.code) == (409, "undo_expired")


async def test_undo_refused_when_latest_event_is_not_an_approve(teacher_bank, bank_action):
    answer = await _verified(teacher_bank, bank_action)  # Save & Approve, not Approve
    with pytest.raises(AppError) as err:
        await teacher_bank.undo_approve(bank_action, answer.id)
    assert err.value.code == "undo_expired"


@pytest.mark.parametrize(
    ("start", "kind"),
    [
        ("verified", Kind.approve),
        ("unverified", Kind.revoke),
        ("used_unreviewed", Kind.revoke),
        ("verified", Kind.export_unreviewed),
        ("used_unreviewed", Kind.export_unreviewed),
        ("verified", Kind.agent_revise),
        ("verified", Kind.ai_draft),
        ("unverified", Kind.import_checked),
    ],
)
async def test_moves_outside_the_table_are_refused(
    db_session, agent_bank, teacher_bank, bank_action, start, kind
):
    answer = await _answer_in(start, db_session, agent_bank, teacher_bank, bank_action)
    actor = bank_action if kind in verification.TEACHER_KINDS else None
    with pytest.raises(AppError) as err:
        await verification.apply(db_session, answer, kind, actor)
    assert (err.value.status, err.value.code) == (409, "bad_transition")
    assert answer.status == VerificationStatus(start)


@pytest.mark.parametrize("kind", sorted(verification.TEACHER_KINDS))
async def test_teacher_events_need_a_teacher_action(db_session, agent_bank, teacher_bank, kind):
    answer = await _draft(agent_bank, teacher_bank)
    with pytest.raises(AppError) as err:
        await verification.apply(db_session, answer, kind, None)
    assert err.value.status == 403
    assert answer.status == U


async def test_every_kind_has_a_table_entry():
    assert set(verification.TRANSITIONS) == set(Kind)


async def test_every_status_change_is_logged(db_session, agent_bank, teacher_bank, bank_action):
    answer = await _draft(agent_bank, teacher_bank)
    await teacher_bank.approve(bank_action, answer.id)
    await teacher_bank.revoke(bank_action, answer.id)
    await teacher_bank.edit_answer(bank_action, answer.id, "Checked now.", True)
    events = await _events(db_session, answer)
    assert [(e.from_status, e.to_status) for e in events] == [(None, U), (U, V), (V, U), (U, V)]


# --- helpers that build an Answer in a given state ---


async def _new_answer(session: AsyncSession, teacher: TeacherBank) -> Answer:
    """A not-yet-saved Answer, as the Import pipeline builds one."""
    question = await _question(teacher)
    return Answer(
        id=uuid.uuid4(),
        teacher_id=teacher.teacher_id,
        question_id=question.id,
        style=SHORT,
        source=SourceKind.import_,
    )


async def _answer_in(
    start: str,
    session: AsyncSession,
    agent: AgentBank,
    teacher: TeacherBank,
    action: TeacherAction,
) -> Answer:
    if start == "unverified":
        return await _draft(agent, teacher)
    if start == "verified":
        return await _verified(teacher, action)
    return await _used_unreviewed(session, agent, teacher)

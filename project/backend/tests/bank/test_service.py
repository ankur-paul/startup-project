"""TeacherBank and AgentBank outside the status rules: Questions, versions, styles, filters."""

import uuid

import pytest

from app.bank import hooks
from app.bank.actions import ISSUE_KEY, TeacherAction
from app.bank.models import AnswerStyle, QuestionOrigin, SourceKind, VerificationStatus
from app.bank.service import QuestionFilters, TeacherBank
from app.errors import AppError

SHORT = AnswerStyle.short


async def test_on_question_saved_runs_for_every_new_question(monkeypatch, teacher_bank, agent_bank):
    saved: list[uuid.UUID] = []

    async def record(session, question_id):
        saved.append(question_id)

    monkeypatch.setattr(hooks, "on_question_saved", record)
    imported = await teacher_bank.create_question("Define enthalpy.", QuestionOrigin.import_)
    chat = await agent_bank.save_question("Define entropy.")
    assert saved == [imported.id, chat.id]
    assert chat.origin == QuestionOrigin.chat


async def test_update_tags_changes_only_what_is_given(teacher_bank, bank_action):
    question = await teacher_bank.create_question(
        "Define a buffer.", QuestionOrigin.manual, chapter="Equilibrium", topics=["buffers"]
    )
    question = await teacher_bank.update_tags(bank_action, question.id, topics=["buffers", "pH"])
    assert (question.chapter, question.topics) == ("Equilibrium", ["buffers", "pH"])
    question = await teacher_bank.update_tags(bank_action, question.id, chapter=None)
    assert (question.chapter, question.topics) == (None, ["buffers", "pH"])


async def test_deleted_question_is_hidden(teacher_bank, agent_bank, bank_action):
    question = await teacher_bank.create_question("Define a catalyst.", QuestionOrigin.manual)
    await teacher_bank.delete_question(bank_action, question.id)
    for bank in (teacher_bank, agent_bank):
        with pytest.raises(AppError) as err:
            await bank.get_question(question.id)
        assert err.value.status == 404
    assert question.id not in {q.id for q in await teacher_bank.list_questions()}


async def test_list_filters(teacher_bank, agent_bank, bank_action):
    sn1 = await teacher_bank.create_question(
        "Define SN1.", QuestionOrigin.manual, chapter="Haloalkanes", topics=["SN1"]
    )
    aldol = await teacher_bank.create_question(
        "Define aldol condensation.", QuestionOrigin.manual, chapter="Aldehydes", topics=["aldol"]
    )
    await teacher_bank.save_answer(bank_action, sn1.id, SHORT, "Two steps.", approve=True)
    await agent_bank.add_draft_answer(aldol.id, AnswerStyle.detailed, "A draft.", SourceKind.ai)

    async def ids(**filters) -> list[uuid.UUID]:
        return [q.id for q in await teacher_bank.list_questions(QuestionFilters(**filters))]

    assert await ids() == [aldol.id, sn1.id]  # newest first
    assert await ids(chapter="Haloalkanes") == [sn1.id]
    assert await ids(topic="aldol") == [aldol.id]
    assert await ids(status=VerificationStatus.verified) == [sn1.id]
    assert await ids(style=AnswerStyle.detailed) == [aldol.id]
    assert await ids(status=VerificationStatus.verified, style=AnswerStyle.detailed) == []


async def test_save_answer_in_a_taken_style_adds_a_version(teacher_bank, bank_action):
    question = await teacher_bank.create_question("Define Ka.", QuestionOrigin.manual)
    first = await teacher_bank.save_answer(bank_action, question.id, SHORT, "v1", approve=False)
    second = await teacher_bank.save_answer(bank_action, question.id, SHORT, "v2", approve=True)
    assert second.id == first.id
    versions = await teacher_bank.versions(first.id)
    assert [(v.version, v.body_md) for v in versions] == [(1, "v1"), (2, "v2")]
    assert second.current_version_id == versions[-1].id


async def test_custom_styles_are_told_apart_by_name(teacher_bank, agent_bank, bank_action):
    question = await teacher_bank.create_question("Define Kb.", QuestionOrigin.manual)
    board = await teacher_bank.save_answer(
        bank_action, question.id, AnswerStyle.custom, "x", False, custom_style_name="Board exam"
    )
    olympiad = await agent_bank.add_draft_answer(
        question.id, AnswerStyle.custom, "y", SourceKind.ai, custom_style_name="Olympiad"
    )
    assert board.id != olympiad.id
    with pytest.raises(AppError) as err:
        await agent_bank.add_draft_answer(
            question.id, AnswerStyle.custom, "z", SourceKind.ai, custom_style_name="Olympiad"
        )
    assert (err.value.status, err.value.code) == (409, "answer_exists")
    with pytest.raises(AppError) as err:
        await teacher_bank.save_answer(bank_action, question.id, AnswerStyle.custom, "x", False)
    assert err.value.status == 422


async def test_a_style_other_than_custom_has_no_name(teacher_bank, bank_action):
    question = await teacher_bank.create_question("Define Kw.", QuestionOrigin.manual)
    answer = await teacher_bank.save_answer(
        bank_action, question.id, SHORT, "x", False, custom_style_name="ignored"
    )
    assert answer.custom_style_name is None


async def test_another_teachers_action_is_refused(db_session, teacher_bank):
    question = await teacher_bank.create_question("Define Ksp.", QuestionOrigin.manual)
    stranger = TeacherAction.issue(uuid.uuid4(), key=ISSUE_KEY)
    with pytest.raises(AppError) as err:
        await teacher_bank.save_answer(stranger, question.id, SHORT, "x", approve=True)
    assert err.value.status == 403
    with pytest.raises(AppError) as err:
        await TeacherBank(db_session, stranger.teacher_id).get_question(question.id)
    assert err.value.status == 404


async def test_draft_derived_from_an_unknown_answer_is_refused(teacher_bank, agent_bank):
    question = await teacher_bank.create_question("Define Kc.", QuestionOrigin.manual)
    with pytest.raises(AppError) as err:
        await agent_bank.add_draft_answer(
            question.id, SHORT, "x", SourceKind.ai, derived_from_answer_id=uuid.uuid4()
        )
    assert err.value.status == 404

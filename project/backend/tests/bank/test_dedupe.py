"""Duplicates of a new Question (T15, PLAN.md §7, A13) and the merge behind a Same decision."""

import pytest
from sqlalchemy import func, select

from app.bank import search
from app.bank.dedupe import dedupe_question
from app.bank.models import (
    Answer,
    AnswerStyle,
    DuplicateCandidate,
    DuplicateOrigin,
    DuplicateState,
    Question,
    QuestionOrigin,
    VerificationEvent,
    VerificationStatus,
)
from app.bank.normalize import normalize
from app.config import get_settings
from app.errors import AppError

IMPORT = QuestionOrigin.import_
FROM_IMPORT = DuplicateOrigin.import_

STORED = (
    r"Explain why tert-butyl bromide, \ce{(CH3)3CBr}, undergoes SN1 hydrolysis faster than "
    r"methyl bromide, \ce{CH3Br}."
)
REWORDED = (
    r"Explain why tert-butyl bromide, \ce{(CH3)3CBr}, undergoes SN1 hydrolysis more quickly "
    r"than methyl bromide, \ce{CH3Br}."
)
OTHER_COMPOUND = r"Name the compound \ce{KMnO4} and give its colour."
SHORT_COMPOUND = r"Name the compound \ce{NaCl}."


async def _candidates(db_session) -> list[DuplicateCandidate]:
    return list(await db_session.scalars(select(DuplicateCandidate)))


async def test_identical_text_merges(db_session, bank_teacher, teacher_bank):
    stored = await teacher_bank.create_question(STORED, IMPORT)
    copy = await teacher_bank.create_question(
        "Q3.  " + STORED.replace("Explain", "EXPLAIN"), IMPORT
    )
    assert copy.normalized_text == stored.normalized_text

    outcome = await dedupe_question(db_session, bank_teacher.id, copy.id, FROM_IMPORT)

    assert outcome == "merged"
    assert copy.merged_into_id == stored.id
    assert [q.id for q in await teacher_bank.list_questions()] == [stored.id]
    assert await _candidates(db_session) == []


async def test_a_reworded_copy_creates_a_candidate(db_session, bank_teacher, teacher_bank):
    stored = await teacher_bank.create_question(STORED, IMPORT)
    copy = await teacher_bank.create_question(REWORDED, IMPORT)
    similarity = await search.trigram_similarity(db_session, stored.id, copy.normalized_text)
    assert similarity >= get_settings().NEAR_DUP_TRIGRAM

    outcome = await dedupe_question(db_session, bank_teacher.id, copy.id, FROM_IMPORT)

    assert outcome == "candidate"
    assert copy.merged_into_id is None
    [candidate] = await _candidates(db_session)
    assert (candidate.new_question_id, candidate.candidate_question_id) == (copy.id, stored.id)
    assert (candidate.origin, candidate.state) == (FROM_IMPORT, DuplicateState.pending)


async def test_a_different_compound_below_the_threshold_is_new(
    db_session, bank_teacher, teacher_bank
):
    stored = await teacher_bank.create_question(OTHER_COMPOUND, IMPORT)
    other = await teacher_bank.create_question(SHORT_COMPOUND, IMPORT)
    similarity = await search.trigram_similarity(db_session, stored.id, other.normalized_text)
    assert similarity < get_settings().NEAR_DUP_TRIGRAM

    assert await dedupe_question(db_session, bank_teacher.id, other.id, FROM_IMPORT) == "new"
    assert other.merged_into_id is None
    assert await _candidates(db_session) == []


async def test_a_different_compound_is_never_an_exact_duplicate(
    db_session, bank_teacher, teacher_bank
):
    """`normalize` keeps formulas: \\ce{CH3Br} and \\ce{CH3Cl} are different Questions."""
    await teacher_bank.create_question(STORED, IMPORT)
    chloride = await teacher_bank.create_question(STORED.replace("CH3Br", "CH3Cl"), IMPORT)

    outcome = await dedupe_question(db_session, bank_teacher.id, chloride.id, FROM_IMPORT)

    assert outcome != "merged" and chloride.merged_into_id is None


async def test_a_new_question_is_only_checked_against_older_ones(
    db_session, bank_teacher, teacher_bank
):
    """Two copies in one Import pair up once: the newer points at the older."""
    first = await teacher_bank.create_question(STORED, IMPORT)
    second = await teacher_bank.create_question(REWORDED, IMPORT)

    outcomes = [
        await dedupe_question(db_session, bank_teacher.id, q.id, FROM_IMPORT)
        for q in (first, second)
    ]

    assert outcomes == ["new", "candidate"]
    [candidate] = await _candidates(db_session)
    assert (candidate.new_question_id, candidate.candidate_question_id) == (second.id, first.id)


async def test_the_unrelated_bank_is_left_alone(db_session, bank_teacher, teacher_bank):
    await teacher_bank.create_question("What is the Cannizzaro reaction?", IMPORT)
    new = await teacher_bank.create_question(STORED, IMPORT)

    assert await dedupe_question(db_session, bank_teacher.id, new.id, FROM_IMPORT) == "new"


# --- merge_question ---


async def _answer(db_session, question: Question, style: AnswerStyle) -> Answer:
    return await db_session.scalar(
        select(Answer).where(Answer.question_id == question.id, Answer.style == style)
    )


async def test_merge_moves_answers_in_missing_styles_and_hides_the_rest(
    db_session, bank_action, teacher_bank
):
    stored = await teacher_bank.create_question(STORED, IMPORT)
    stored_short = await teacher_bank.save_answer(
        bank_action, stored.id, AnswerStyle.short, "Stored short.", approve=True
    )
    new = await teacher_bank.create_question(REWORDED, IMPORT)
    new_short = await teacher_bank.save_answer(
        bank_action, new.id, AnswerStyle.short, "New short.", approve=False
    )
    new_detailed = await teacher_bank.save_answer(
        bank_action, new.id, AnswerStyle.detailed, "New detailed.", approve=True
    )
    answers_before = await db_session.scalar(select(func.count(Answer.id)))
    events_before = await db_session.scalar(select(func.count(VerificationEvent.id)))

    merged = await teacher_bank.merge_question(bank_action, new.id, stored.id)

    assert merged.id == stored.id and new.merged_into_id == stored.id
    # The stored Question keeps its own short Answer and gains the detailed one, status and all.
    assert (await _answer(db_session, stored, AnswerStyle.short)).id == stored_short.id
    moved = await _answer(db_session, stored, AnswerStyle.detailed)
    assert moved.id == new_detailed.id and moved.status == VerificationStatus.verified
    # The clashing short Answer stays on the merged Question, as it was.
    assert (await _answer(db_session, new, AnswerStyle.short)).id == new_short.id
    assert new_short.status == VerificationStatus.unverified
    # Nothing was copied and no status changed.
    assert await db_session.scalar(select(func.count(Answer.id))) == answers_before
    assert await db_session.scalar(select(func.count(VerificationEvent.id))) == events_before


async def test_the_system_actor_merges_only_identical_text(teacher_bank):
    stored = await teacher_bank.create_question(STORED, IMPORT)
    new = await teacher_bank.create_question(REWORDED, IMPORT)

    with pytest.raises(AppError) as refused:
        await teacher_bank.merge_question(None, new.id, stored.id)

    assert refused.value.status == 403
    assert new.merged_into_id is None


async def test_a_question_cannot_merge_into_itself_or_a_hidden_one(bank_action, teacher_bank):
    stored = await teacher_bank.create_question(STORED, IMPORT)
    new = await teacher_bank.create_question(REWORDED, IMPORT)
    with pytest.raises(AppError) as itself:
        await teacher_bank.merge_question(bank_action, new.id, new.id)
    assert itself.value.status == 422

    await teacher_bank.delete_question(bank_action, stored.id)
    with pytest.raises(AppError) as hidden:
        await teacher_bank.merge_question(bank_action, new.id, stored.id)
    assert hidden.value.status == 404


def test_normalize_keeps_the_compound():
    assert normalize(STORED) != normalize(STORED.replace("CH3Br", "CH3Cl"))

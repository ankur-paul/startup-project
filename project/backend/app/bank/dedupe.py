"""Duplicates of a new Question (PLAN.md §7, ASSUMPTIONS.md A13). T15.

`dedupe_question` checks one Question against the older live Questions of its Teacher:

- identical `normalized_text` → an automatic merge (`TeacherBank.merge_question` with the system
  actor). `normalize` keeps formulas, so a different compound is never an exact duplicate.
- else, if the top fused search candidate has whole-text `trigram_similarity ≥ NEAR_DUP_TRIGRAM`,
  a `duplicate_candidate` (pending) for the Teacher to decide in Review (import) or chat (T20).

Only older Questions count, so two copies in one Import pair up once, the newer pointing at the
older.
"""

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import search
from app.bank.models import DuplicateCandidate, DuplicateOrigin, DuplicateState, Question
from app.bank.service import TeacherBank
from app.config import get_settings
from app.errors import AppError

# Search depth for the near-duplicate check: the Question itself and newer ones from the same
# Import can rank above the older Question it duplicates.
CANDIDATE_DEPTH = 10

Outcome = Literal["merged", "candidate", "new"]


async def dedupe_question(
    session: AsyncSession,
    teacher_id: uuid.UUID,
    question_id: uuid.UUID,
    origin: DuplicateOrigin,
) -> Outcome:
    bank = TeacherBank(session, teacher_id)
    question = await bank.get_question(question_id)
    older = (*search.live(teacher_id), Question.created_at < question.created_at)

    same_text = await session.scalar(
        select(Question.id)
        .where(*older, Question.normalized_text == question.normalized_text)
        .order_by(Question.created_at, Question.id)
        .limit(1)
    )
    if same_text is not None:
        await bank.merge_question(None, question.id, same_text)
        return "merged"

    top = await _top_older_candidate(session, teacher_id, question)
    if top is None:
        return "new"
    similarity = await search.trigram_similarity(session, top, question.normalized_text)
    if similarity < get_settings().NEAR_DUP_TRIGRAM:
        return "new"
    session.add(
        DuplicateCandidate(
            teacher_id=teacher_id,
            new_question_id=question.id,
            candidate_question_id=top,
            origin=origin,
            state=DuplicateState.pending,
        )
    )
    await session.flush()
    return "candidate"


async def _top_older_candidate(
    session: AsyncSession, teacher_id: uuid.UUID, question: Question
) -> uuid.UUID | None:
    """The best fused search candidate for `question` that is older than it."""
    candidates = await search.search(session, teacher_id, question.body_md, CANDIDATE_DEPTH)
    ids = [c.question_id for c in candidates if c.question_id != question.id]
    if not ids:
        return None
    older = set(
        await session.scalars(
            select(Question.id).where(
                Question.id.in_(ids), Question.created_at < question.created_at
            )
        )
    )
    return next((i for i in ids if i in older), None)


async def pending_candidate(
    session: AsyncSession,
    teacher_id: uuid.UUID,
    new_question_id: uuid.UUID,
    candidate_question_id: uuid.UUID,
) -> DuplicateCandidate:
    """The pending `duplicate_candidate` for this pair; 404 `not_found` if there isn't one."""
    candidate = await session.scalar(
        select(DuplicateCandidate).where(
            DuplicateCandidate.teacher_id == teacher_id,
            DuplicateCandidate.new_question_id == new_question_id,
            DuplicateCandidate.candidate_question_id == candidate_question_id,
            DuplicateCandidate.state == DuplicateState.pending,
        )
    )
    if candidate is None:
        raise AppError(404, "not_found", "That possible duplicate isn't waiting for a decision.")
    return candidate

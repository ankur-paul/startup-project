"""The Review list (`/review`): the Teacher's to-do list. T15.

Routes carry their full path; main.py includes this router with no prefix.

- `answersToCheck`: Answers `used_unreviewed` or `unverified` on live Questions, Used Unreviewed
  first (they already went to students), then oldest first.
- `possibleDuplicates`: pending import-origin `duplicate_candidate`s whose two Questions are both
  live, oldest first. Chat-origin ones are decided in chat (T20).
- `importResults`: pending `import_result` rows, oldest first (filled by T16).
"""

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import case, select
from sqlalchemy.orm import aliased

from app.api import schemas, serializers
from app.auth.deps import Bank
from app.bank import search
from app.bank.models import (
    Answer,
    AnswerVersion,
    DuplicateCandidate,
    DuplicateOrigin,
    DuplicateState,
    Question,
    VerificationStatus,
)
from app.bank.service import TeacherBank
from app.imports.models import ImportJob, ImportResult, ImportResultState

router = APIRouter()


@router.get("/review", response_model=schemas.ReviewResponse)
async def review(bank: Bank) -> schemas.ReviewResponse:
    return schemas.ReviewResponse(
        answers_to_check=await _answers_to_check(bank),
        possible_duplicates=await _possible_duplicates(bank),
        import_results=await _import_results(bank),
    )


async def _answers_to_check(bank: TeacherBank) -> list[schemas.AnswerToCheck]:
    rows = (
        await bank.session.execute(
            select(Question, Answer, AnswerVersion)
            .join(Answer, Answer.question_id == Question.id)
            .join(AnswerVersion, AnswerVersion.id == Answer.current_version_id)
            .where(
                *search.live(bank.teacher_id),
                Answer.status.in_(
                    [VerificationStatus.used_unreviewed, VerificationStatus.unverified]
                ),
            )
            .order_by(
                case((Answer.status == VerificationStatus.used_unreviewed, 0), else_=1),
                Answer.created_at,
                # Answers added in one transaction (an Import) share `created_at`.
                Question.created_at,
                Answer.style,
                Answer.custom_style_name,
                Answer.id,
            )
        )
    ).all()
    questions = await _questions(bank, [q for q, _, _ in rows])
    return [
        schemas.AnswerToCheck(
            question=questions[q.id], answer=serializers.answer_out(answer, version)
        )
        for q, answer, version in rows
    ]


async def _possible_duplicates(bank: TeacherBank) -> list[schemas.PossibleDuplicate]:
    new = aliased(Question)
    stored = aliased(Question)
    rows = (
        await bank.session.execute(
            select(DuplicateCandidate, new, stored)
            .join(new, new.id == DuplicateCandidate.new_question_id)
            .join(stored, stored.id == DuplicateCandidate.candidate_question_id)
            .where(
                DuplicateCandidate.teacher_id == bank.teacher_id,
                DuplicateCandidate.state == DuplicateState.pending,
                DuplicateCandidate.origin == DuplicateOrigin.import_,
                *_live(new, bank),
                *_live(stored, bank),
            )
            .order_by(DuplicateCandidate.created_at, DuplicateCandidate.id)
        )
    ).all()
    questions = await _questions(bank, [q for _, n, s in rows for q in (n, s)])
    return [
        schemas.PossibleDuplicate(
            id=candidate.id, new_question=questions[n.id], candidate=questions[s.id]
        )
        for candidate, n, s in rows
    ]


async def _import_results(bank: TeacherBank) -> list[schemas.ImportResultOut]:
    rows = (
        await bank.session.execute(
            select(ImportResult, ImportJob.filename, ImportJob.own_checked_work)
            .join(ImportJob, ImportJob.id == ImportResult.import_job_id)
            .where(
                ImportJob.teacher_id == bank.teacher_id,
                ImportResult.state == ImportResultState.pending,
            )
            .order_by(ImportResult.created_at, ImportResult.id)
        )
    ).all()
    return [
        schemas.ImportResultOut(
            id=result.id,
            import_id=result.import_job_id,
            filename=filename,
            own_checked_work=own_checked_work,
            question_md=result.question_md,
            answer_md=result.answer_md,
            style_guess=result.style_guess,
            created_at=result.created_at,
        )
        for result, filename, own_checked_work in rows
    ]


def _live(question: type[Question], bank: TeacherBank) -> tuple[Any, ...]:
    """`search.live` for an aliased Question."""
    return (
        question.teacher_id == bank.teacher_id,
        question.deleted_at.is_(None),
        question.merged_into_id.is_(None),
    )


async def _questions(
    bank: TeacherBank, questions: list[Question]
) -> dict[uuid.UUID, schemas.Question]:
    """Each Question once, serialised, by id."""
    unique = list({q.id: q for q in questions}.values())
    return {q.id: q for q in await serializers.questions_out(bank.session, unique)}

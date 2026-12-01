"""Bank rows → contract shapes (`app/api/schemas.py`). T05.

Read-only: these load what a response needs (current versions, links, Paper use) in a few batched
queries, so a list of Questions costs the same number of queries as one.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import schemas
from app.bank.models import Answer, AnswerVersion, Question, QuestionLink, VerificationEvent
from app.papers.models import PaperItem


def answer_out(answer: Answer, version: AnswerVersion) -> schemas.Answer:
    """`version` is the Answer's current version."""
    return schemas.Answer(
        id=answer.id,
        question_id=answer.question_id,
        style=answer.style,
        custom_style_name=answer.custom_style_name,
        body=version.body_md,
        status=answer.status,
        source=answer.source,
        web_sources=[schemas.WebSource(**s) for s in version.web_sources],
        derived_from_answer_id=answer.derived_from_answer_id,
        version=version.version,
        updated_at=answer.updated_at,
    )


async def answer_out_loaded(session: AsyncSession, answer: Answer) -> schemas.Answer:
    version = await session.get_one(AnswerVersion, answer.current_version_id)
    return answer_out(answer, version)


async def question_out(session: AsyncSession, question: Question) -> schemas.Question:
    return (await questions_out(session, [question]))[0]


async def questions_out(
    session: AsyncSession, questions: Sequence[Question]
) -> list[schemas.Question]:
    ids = [q.id for q in questions]
    if not ids:
        return []
    answers = await _answers_by_question(session, ids)
    similar = await _similar_by_question(session, ids)
    papers = await _papers_by_question(session, ids)
    return [
        schemas.Question(
            id=q.id,
            body=q.body_md,
            chapter=q.chapter,
            topics=q.topics,
            answers=answers[q.id],
            similar_question_ids=similar[q.id],
            used_in_paper_ids=papers[q.id],
            created_at=q.created_at,
        )
        for q in questions
    ]


async def versions_out(
    session: AsyncSession, versions: Sequence[AnswerVersion]
) -> list[schemas.AnswerVersionOut]:
    """Each version with the status it last had: the `to_status` of its latest event."""
    status = {}
    rows = await session.execute(
        select(VerificationEvent.answer_version_id, VerificationEvent.to_status)
        .where(VerificationEvent.answer_version_id.in_([v.id for v in versions]))
        .order_by(VerificationEvent.created_at)
    )
    for version_id, to_status in rows:
        status[version_id] = to_status  # later events overwrite earlier ones
    return [
        schemas.AnswerVersionOut(
            id=v.id,
            version=v.version,
            body=v.body_md,
            author=v.author,
            web_sources=[schemas.WebSource(**s) for s in v.web_sources],
            status=status[v.id],
            created_at=v.created_at,
        )
        for v in versions
    ]


async def _answers_by_question(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[schemas.Answer]]:
    rows = await session.execute(
        select(Answer, AnswerVersion)
        .join(AnswerVersion, AnswerVersion.id == Answer.current_version_id)
        .where(Answer.question_id.in_(ids))
        # Style order as declared (short … custom), then Custom styles by name.
        .order_by(Answer.style, Answer.custom_style_name, Answer.id)
    )
    out: dict[uuid.UUID, list[schemas.Answer]] = defaultdict(list)
    for answer, version in rows:
        out[answer.question_id].append(answer_out(answer, version))
    return out


async def _similar_by_question(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """A link is symmetric: either end lists the other, if the other is still live."""
    rows = await session.execute(
        select(QuestionLink.question_id, QuestionLink.other_question_id).where(
            (QuestionLink.question_id.in_(ids)) | (QuestionLink.other_question_id.in_(ids))
        )
    )
    links = [(a, b) for a, b in rows]
    pairs = links + [(b, a) for a, b in links]
    others = {b for _, b in pairs}
    live = set(
        await session.scalars(
            select(Question.id).where(
                Question.id.in_(others),
                Question.deleted_at.is_(None),
                Question.merged_into_id.is_(None),
            )
        )
    )
    out: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for question_id, other_id in pairs:
        if other_id in live and other_id not in out[question_id]:
            out[question_id].append(other_id)
    return out


async def _papers_by_question(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    rows = await session.execute(
        select(PaperItem.question_id, PaperItem.paper_id)
        .where(PaperItem.question_id.in_(ids))
        .distinct()
        .order_by(PaperItem.question_id, PaperItem.paper_id)
    )
    out: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for question_id, paper_id in rows:
        out[question_id].append(paper_id)
    return out

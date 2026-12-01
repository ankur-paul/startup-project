"""`tag_question`: sets a Question's chapter and topics from the model (T17).

Queued by `hooks.on_question_saved` after `embed_question`. A Question that already has a chapter
was tagged by hand (or tagged already), so it's left alone. The write repeats that check, so tags
the Teacher sets while the model is answering win.
"""

import uuid
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import tagging
from app.bank.models import Question
from app.jobs.registry import job_handler

KIND = "tag_question"


@job_handler(KIND)
async def tag_question(session: AsyncSession, payload: dict[str, Any]) -> None:
    question = await session.get(Question, uuid.UUID(payload["question_id"]))
    if question is None or question.chapter is not None:
        return
    if question.deleted_at is not None or question.merged_into_id is not None:
        return  # hidden from the Bank; not worth a model call
    tags = await tagging.tag(session, question)
    await session.execute(
        update(Question)
        .where(Question.id == question.id, Question.chapter.is_(None))
        .values(chapter=tags.chapter, topics=tags.topics)
        .execution_options(synchronize_session=False)
    )
    await session.refresh(question)

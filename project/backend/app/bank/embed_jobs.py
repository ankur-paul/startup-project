"""`embed_question`: embeds a Question's `body_md` for meaning search (T10).

Queued by `hooks.on_question_saved` after every create and body edit, and by `cli reembed-all`.
"""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import embedder
from app.bank.models import Question
from app.jobs.registry import job_handler

KIND = "embed_question"


@job_handler(KIND)
async def embed_question(session: AsyncSession, payload: dict[str, Any]) -> None:
    question = await session.get(Question, uuid.UUID(payload["question_id"]))
    if question is None:
        return  # gone since the job was queued
    model = embedder.get_embedder()
    [vector] = await model.embed([question.body_md])
    question.embedding = vector
    question.embedding_model = model.name
    await session.flush()

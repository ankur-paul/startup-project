"""Work that follows every Question create and body edit (ASSUMPTIONS.md A18).

T10 enqueues `embed_question` on the first line of the body; T17 enqueues `tag_question` on the line
after.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs.queue import enqueue


async def on_question_saved(session: AsyncSession, question_id: uuid.UUID) -> None:
    await enqueue(session, "embed_question", {"question_id": str(question_id)})
    await enqueue(session, "tag_question", {"question_id": str(question_id)})

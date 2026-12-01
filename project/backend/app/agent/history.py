"""A conversation's stored messages, in the shape the Messages API takes (PLAN.md §6.5).

History is append-only: `append` adds a row, nothing here updates or deletes one. Content is the
API's content blocks exactly as returned, so `load` can send them back unchanged (Opus 5.5 checks
that earlier thinking blocks weren't edited).
"""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.models import Message, MessageRole


async def load(session: AsyncSession, conversation_id: uuid.UUID) -> list[dict[str, Any]]:
    """Every message in `seq` order as `{"role", "content"}`.

    `system` rows come out as `{"role": "system", ...}` mid-conversation messages.
    """
    rows = await session.scalars(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)
    )
    return [{"role": row.role.value, "content": row.content} for row in rows]


async def count(session: AsyncSession, conversation_id: uuid.UUID) -> int:
    total = await session.scalar(
        select(func.count()).where(Message.conversation_id == conversation_id)
    )
    return total or 0


async def append(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    role: MessageRole | str,
    content: Any,
) -> Message:
    """Add one message after the last one. Flushes; the caller commits."""
    last = await session.scalar(
        select(func.max(Message.seq)).where(Message.conversation_id == conversation_id)
    )
    message = Message(
        conversation_id=conversation_id,
        role=MessageRole(role),
        content=content,
        seq=(last or 0) + 1,
    )
    session.add(message)
    await session.flush()
    return message

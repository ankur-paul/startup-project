"""A conversation's stored messages, in the shape the Messages API takes (PLAN.md §6.5).

History is append-only: `append` adds a row, nothing here updates or deletes one. Content is the
API's content blocks exactly as returned, so `load` can send them back unchanged (Opus 5.5 checks
that earlier thinking blocks weren't edited).

The one thing `load` leaves out is a `system` message that a `user` message follows (with only
system messages between). The API takes a system message only as the last message or before an
`assistant` turn, so one left behind by a turn that was refused or failed (a preferred-websites
note, a Match decision note) would make every later request in the chat fail. No reply ever
followed it, so leaving it out changes no reply.
"""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.models import Message, MessageRole


async def load(session: AsyncSession, conversation_id: uuid.UUID) -> list[dict[str, Any]]:
    """Every message in `seq` order as `{"role", "content"}`.

    `system` rows come out as `{"role": "system", ...}` mid-conversation messages, except one that
    a `user` message follows (module docstring).
    """
    rows = list(
        await session.scalars(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)
        )
    )
    messages: list[dict[str, Any]] = []
    next_role: MessageRole | None = None  # of the next message that isn't a system message
    for row in reversed(rows):
        if row.role != MessageRole.system:
            next_role = row.role
        elif next_role == MessageRole.user:
            continue
        messages.append({"role": row.role.value, "content": row.content})
    messages.reverse()
    return messages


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

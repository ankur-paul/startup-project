"""Chat conversations and streaming replies (`/conversations`). T18.

Routes carry their full path; main.py includes this router with no prefix.

`POST /conversations/{id}/messages` saves the Teacher's message, starts the turn as its own task
and streams the turn's events over SSE. The task has its own database session and runs to the end
even if the client disconnects, so the history stays whole (PLAN.md §10).
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette import EventSourceResponse

from app.agent import history, runner
from app.agent.events import ChatEvent, DoneEvent, ErrorEvent
from app.agent.models import Conversation as ConversationRow
from app.agent.models import Message, MessageRole
from app.api.schemas import (
    Conversation,
    ConversationMessage,
    ConversationSummary,
    SendMessageRequest,
)
from app.auth.deps import CurrentTeacher
from app.config import get_settings
from app.db.session import DbSession, get_sessionmaker
from app.errors import AppError

log = logging.getLogger(__name__)

router = APIRouter()

TITLE_LENGTH = 60
HEARTBEAT_SECONDS = 15
TOO_LONG_MESSAGE = "This chat is long. Start a new chat to keep going."

running_turns: set[asyncio.Task[None]] = set()
"""Turns still running. Holding them here keeps them from being garbage-collected mid-turn."""


def open_turn_session() -> AbstractAsyncContextManager[AsyncSession]:
    """A session for one turn, separate from the request's. Tests swap this out."""
    return get_sessionmaker()()


async def _get_conversation(
    session: AsyncSession, teacher_id: uuid.UUID, conversation_id: uuid.UUID
) -> ConversationRow:
    conversation = await session.get(ConversationRow, conversation_id)
    if conversation is None or conversation.teacher_id != teacher_id:
        raise AppError(404, "not_found", "Chat not found.")
    return conversation


def _text(content: Any) -> str:
    """The text blocks of a message joined; tool calls, results and thinking left out."""
    if isinstance(content, str):
        return content
    return "".join(
        block.get("text", "")
        for block in content or []
        if isinstance(block, dict) and block.get("type") == "text"
    )


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations(teacher: CurrentTeacher, session: DbSession) -> list[ConversationRow]:
    rows = await session.scalars(
        select(ConversationRow)
        .where(ConversationRow.teacher_id == teacher.id)
        .order_by(ConversationRow.created_at.desc())
    )
    return list(rows)


@router.post("/conversations", response_model=ConversationSummary, status_code=201)
async def create_conversation(teacher: CurrentTeacher, session: DbSession) -> ConversationRow:
    conversation = ConversationRow(teacher_id=teacher.id)
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.get("/conversations/{conversation_id}", response_model=Conversation)
async def read_conversation(
    conversation_id: uuid.UUID, teacher: CurrentTeacher, session: DbSession
) -> Conversation:
    conversation = await _get_conversation(session, teacher.id, conversation_id)
    rows = await session.scalars(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.role.in_([MessageRole.user, MessageRole.assistant]),
        )
        .order_by(Message.seq)
    )
    messages = [
        ConversationMessage(id=row.id, role=row.role, text=text, created_at=row.created_at)
        for row in rows
        if (text := _text(row.content))
    ]
    return Conversation(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        messages=messages,
    )


Turn = Callable[[runner.TurnContext], Awaitable[None]]


async def _run_turn(
    teacher_id: uuid.UUID,
    conversation_id: uuid.UUID,
    events: asyncio.Queue[ChatEvent],
    turn: Turn | None,
) -> None:
    try:
        async with open_turn_session() as session:
            ctx = runner.TurnContext(
                session=session,
                teacher_id=teacher_id,
                conversation_id=conversation_id,
                events=events,
            )
            await (turn or runner.run_turn)(ctx)
    except Exception:
        # run_turn sends its own error and done; this covers a session that never opened. A
        # second done after run_turn's is harmless: the stream has already ended.
        log.exception("Chat turn could not run (conversation %s)", conversation_id)
        await events.put(ErrorEvent(message=runner.FAILED_MESSAGE))
        await events.put(DoneEvent())


def start_turn(
    teacher_id: uuid.UUID, conversation_id: uuid.UUID, turn: Turn | None = None
) -> asyncio.Queue[ChatEvent]:
    """Run one agent turn in the background (`runner.run_turn` unless `turn` is given); its
    events arrive on the returned queue."""
    events: asyncio.Queue[ChatEvent] = asyncio.Queue()
    task = asyncio.create_task(_run_turn(teacher_id, conversation_id, events, turn))
    running_turns.add(task)
    task.add_done_callback(running_turns.discard)
    return events


async def _sse(events: asyncio.Queue[ChatEvent]) -> AsyncIterator[dict[str, str]]:
    while True:
        event = await events.get()
        yield event.to_sse()
        if isinstance(event, DoneEvent):
            return


def stream(events: asyncio.Queue[ChatEvent]) -> EventSourceResponse:
    """The SSE response for a turn's events, up to and including `done`."""
    return EventSourceResponse(_sse(events), ping=HEARTBEAT_SECONDS)


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: uuid.UUID,
    body: SendMessageRequest,
    teacher: CurrentTeacher,
    session: DbSession,
) -> EventSourceResponse:
    conversation = await _get_conversation(session, teacher.id, conversation_id)
    if await history.count(session, conversation.id) >= get_settings().CONVERSATION_MAX_MESSAGES:
        raise AppError(409, "conversation_too_long", TOO_LONG_MESSAGE)

    if conversation.title is None:
        conversation.title = body.text.strip()[:TITLE_LENGTH] or None
    await history.append(
        session, conversation.id, MessageRole.user, [{"type": "text", "text": body.text}]
    )
    await session.commit()

    return stream(start_turn(teacher.id, conversation.id))

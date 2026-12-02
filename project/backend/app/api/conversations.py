"""Chat conversations and streaming replies (`/conversations`). T18.

Routes carry their full path; main.py includes this router with no prefix.

`POST /conversations/{id}/messages` saves the Teacher's message, starts the turn as its own task
and streams the turn's events over SSE. The task has its own database session and runs to the end
even if the client disconnects, so the history stays whole (PLAN.md §10).

One chat runs one turn at a time (ASSUMPTIONS.md A32): a message or Match decision sent while a turn
is running gets 409 `turn_running`, since two turns writing one history would break it for good.
The check is in this process, which is enough while the API runs as one uvicorn process.

`GET /conversations/{id}` rebuilds the chat with its events (`app/agent/replay.py`, A33).
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette import EventSourceResponse

from app.agent import history, replay, runner
from app.agent.events import ChatEvent, DoneEvent, ErrorEvent
from app.agent.models import Conversation as ConversationRow
from app.agent.models import MessageRole
from app.api.schemas import Conversation, ConversationSummary, SendMessageRequest
from app.auth.deps import CurrentTeacher
from app.config import get_settings
from app.db.session import DbSession, get_sessionmaker
from app.errors import AppError

log = logging.getLogger(__name__)

router = APIRouter()

TITLE_LENGTH = 60
HEARTBEAT_SECONDS = 15
TOO_LONG_MESSAGE = "This chat is long. Start a new chat to keep going."
TURN_RUNNING_MESSAGE = "I'm still working on your last message. Wait for it to finish."

running_turns: set[asyncio.Task[None]] = set()
"""Turns still running. Holding them here keeps them from being garbage-collected mid-turn."""

busy_conversations: set[uuid.UUID] = set()
"""Chats with a turn running, or about to start one (`claim_turn`)."""


def claim_turn(conversation_id: uuid.UUID) -> None:
    """Reserve the chat for one turn; 409 `turn_running` if it has one. `start_turn` releases it
    when the turn ends; a caller that fails before starting one calls `release_turn`.

    No `await` between the check and the add, so two requests can't both get through.
    """
    if conversation_id in busy_conversations:
        raise AppError(409, "turn_running", TURN_RUNNING_MESSAGE)
    busy_conversations.add(conversation_id)


def release_turn(conversation_id: uuid.UUID) -> None:
    busy_conversations.discard(conversation_id)


def title_from(text: str) -> str | None:
    """The chat's title: the first message on one line, cut to `TITLE_LENGTH`."""
    return " ".join(text.split())[:TITLE_LENGTH] or None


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
    messages = await replay.conversation_messages(
        session, teacher.id, conversation.id, running=conversation.id in busy_conversations
    )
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
    events arrive on the returned queue. The caller has claimed the chat (`claim_turn`); it is
    released when the turn ends."""
    events: asyncio.Queue[ChatEvent] = asyncio.Queue()
    task = asyncio.create_task(_run_turn(teacher_id, conversation_id, events, turn))
    running_turns.add(task)
    task.add_done_callback(running_turns.discard)
    task.add_done_callback(lambda _: release_turn(conversation_id))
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

    claim_turn(conversation.id)
    try:
        if conversation.title is None:
            conversation.title = title_from(body.text)
        await history.append(
            session, conversation.id, MessageRole.user, [{"type": "text", "text": body.text}]
        )
        await session.commit()
    except BaseException:
        release_turn(conversation.id)
        raise

    return stream(start_turn(teacher.id, conversation.id))

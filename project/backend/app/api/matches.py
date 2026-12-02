"""The Teacher's Match decisions (`/match-decisions`). T15, T20.

Routes carry their full path; main.py includes this router with no prefix.

A decision answers one pending `duplicate_candidate`. Import origin (Review's "Possible duplicates")
returns the Question. Chat origin (`propose_match`) answers over SSE in the chat that proposed it
(PLAN.md §6.4, ASSUMPTIONS.md A29):

- `same` merges, adds a `system` note and a fixed assistant line to the chat, and streams that line
  and one `answer` event per Verified Answer of the stored Question. No model call.
- `different` links them as Similar Questions, adds a `system` note and streams a new agent turn.
"""

import asyncio
import uuid

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.agent import history, runner
from app.agent.events import AnswerEvent, ChatEvent, DoneEvent, TextDeltaEvent
from app.agent.models import Conversation, Message, MessageRole
from app.api import conversations, schemas, serializers
from app.auth.deps import Bank, CurrentAction
from app.bank.actions import TeacherAction
from app.bank.dedupe import pending_candidate
from app.bank.models import DuplicateOrigin, VerificationStatus
from app.bank.service import TeacherBank
from app.errors import AppError

router = APIRouter()

NEEDS_CONVERSATION = "A Match proposed in chat needs its conversationId."
OUT_OF_DATE = "This chat has moved on since the question was asked. Ask it again to choose."
SAME_REPLY = "Same question: here's the Verified Answer from your bank."
SAME_REPLY_MANY = "Same question: here are the Verified Answers from your bank."
SAME_REPLY_NONE = "Same question. It has no Verified Answer yet: ask me to draft one."


def same_note(new_id: uuid.UUID, candidate_id: uuid.UUID) -> str:
    return (
        f"The Teacher confirmed that Question {new_id} is the same Question as {candidate_id}; "
        f"its Answers apply. Use Question {candidate_id} from now on."
    )


def different_note(new_id: uuid.UUID, candidate_id: uuid.UUID) -> str:
    return (
        f"Teacher says Question {new_id} is different from Question {candidate_id}: draft a new "
        f"Answer to Question {new_id}, using {candidate_id} as a reference."
    )


async def _decide(
    body: schemas.MatchDecisionRequest,
    bank: TeacherBank,
    action: TeacherAction,
    conversation_id: uuid.UUID,
) -> tuple[str | None, list[schemas.Answer]]:
    """Record a chat decision. Same returns the fixed reply and the Verified Answers to stream;
    Different returns no reply: a new turn answers."""
    session = bank.session
    new_id, candidate_id = body.new_question_id, body.candidate_question_id
    if body.decision == "different":
        await bank.mark_different(action, new_id, candidate_id)
        await history.append(
            session, conversation_id, MessageRole.system, different_note(new_id, candidate_id)
        )
        await session.commit()
        return None, []

    question = await bank.merge_question(action, new_id, candidate_id)
    out = await serializers.question_out(session, question)
    verified = [a for a in out.answers if a.status == VerificationStatus.verified]
    reply = same_reply(len(verified))
    await history.append(
        session, conversation_id, MessageRole.system, same_note(new_id, candidate_id)
    )
    await history.append(
        session, conversation_id, MessageRole.assistant, [{"type": "text", "text": reply}]
    )
    await session.commit()
    return reply, verified


def same_reply(verified: int) -> str:
    if verified == 0:
        return SAME_REPLY_NONE
    return SAME_REPLY if verified == 1 else SAME_REPLY_MANY


@router.post("/match-decisions", response_model=schemas.MatchDecisionResponse)
async def decide(
    body: schemas.MatchDecisionRequest, bank: Bank, action: CurrentAction
) -> schemas.MatchDecisionResponse | Response:
    """`same` merges the new Question into the candidate and returns the stored Question;
    `different` links them as Similar Questions and returns the new one. 404 `not_found` when the
    pair isn't waiting for a decision. A chat-origin pair streams SSE instead (module docstring).
    """
    candidate = await pending_candidate(
        bank.session, bank.teacher_id, body.new_question_id, body.candidate_question_id
    )
    if candidate.origin == DuplicateOrigin.chat:
        return await _decide_in_chat(body, bank, action)
    if body.decision == "same":
        question = await bank.merge_question(
            action, body.new_question_id, body.candidate_question_id
        )
    else:
        question = await bank.mark_different(
            action, body.new_question_id, body.candidate_question_id
        )
    await bank.session.commit()
    return schemas.MatchDecisionResponse(
        question=await serializers.question_out(bank.session, question)
    )


async def _chat_waiting_for_decision(bank: TeacherBank, conversation_id: uuid.UUID) -> None:
    """404 unless the chat is the Teacher's; 409 `match_out_of_date` unless it still ends on a
    `user` message (the `propose_match` result), where a `system` note may go (A29)."""
    conversation = await bank.session.get(Conversation, conversation_id)
    if conversation is None or conversation.teacher_id != bank.teacher_id:
        raise AppError(404, "not_found", "Chat not found.")
    last_role = await bank.session.scalar(
        select(Message.role)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.seq.desc())
        .limit(1)
    )
    if last_role != MessageRole.user:
        raise AppError(409, "match_out_of_date", OUT_OF_DATE)


async def _decide_in_chat(
    body: schemas.MatchDecisionRequest, bank: TeacherBank, action: TeacherAction
) -> Response:
    if body.conversation_id is None:
        raise AppError(422, "validation_error", NEEDS_CONVERSATION)
    conversation_id = body.conversation_id
    await _chat_waiting_for_decision(bank, conversation_id)
    conversations.claim_turn(conversation_id)  # 409 while a turn in this chat is running
    try:
        reply, verified = await _decide(body, bank, action, conversation_id)
    except BaseException:
        conversations.release_turn(conversation_id)
        raise
    if reply is None:
        return conversations.stream(
            conversations.start_turn(bank.teacher_id, conversation_id, runner.run_after_decision)
        )
    conversations.release_turn(conversation_id)

    events: asyncio.Queue[ChatEvent] = asyncio.Queue()
    for event in (
        TextDeltaEvent(text=reply),
        *(AnswerEvent(answer=answer) for answer in verified),
        DoneEvent(),
    ):
        events.put_nowait(event)
    return conversations.stream(events)

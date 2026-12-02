"""A stored chat rebuilt for display (`GET /conversations/{id}`).

The frontend draws a stored chat with the same code as a live one, so each message carries the chat
stream events its turn showed. They aren't stored: they're rebuilt from the tool calls and results
in the history, with each Question, Answer and Paper as it is now (an Answer approved since shows
as Verified). History stays the one record of the chat (PLAN.md §6.5).

- A Teacher's message is a `user` message.
- Everything after it until the Teacher's next message (every model reply of the turn, a Match
  decision and the turn after it) is one `assistant` message, as it is live. Its text is each
  reply's text, separated like the live stream (`runner.TEXT_SEPARATOR`).
- Events, in the order the tools ran: `question_saved` (unless the Question has gone, e.g. merged by
  Same), `answer` for each draft or revision, `paper_created`, `approval_requested` (unless the
  Answer is Verified now), and `match_candidate` while the Teacher can still decide. A confirmed
  Same shows the stored Question's Verified Answers, as it did live.
- Errors: a cut-off reply shows `runner.CUT_OFF_MESSAGE`. A turn that left no text and no event (a
  refusal or a failed call; nothing is stored for those) shows `NO_REPLY_MESSAGE`, unless the turn
  is still running.
"""

import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import runner, tools
from app.agent.events import (
    AnswerEvent,
    ApprovalRequestedEvent,
    ChatEvent,
    ErrorEvent,
    MatchCandidateEvent,
    QuestionSavedEvent,
)
from app.agent.models import Message, MessageRole
from app.api import serializers
from app.api.schemas import ConversationMessage
from app.bank.models import Answer, DuplicateCandidate, DuplicateState, VerificationStatus
from app.bank.service import AgentBank
from app.errors import AppError
from app.papers.service import PaperService

NO_REPLY_MESSAGE = "No reply was saved for this message. Please send it again."


@dataclass
class _Turn:
    first: Message
    rows: list[Message] = field(default_factory=list)


def _is_teacher_message(row: Message) -> bool:
    """A `user` row the Teacher wrote, not one holding tool results."""
    if row.role != MessageRole.user:
        return False
    blocks = row.content if isinstance(row.content, list) else []
    return not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks)


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "".join(
        block.get("text", "")
        for block in content or []
        if isinstance(block, dict) and block.get("type") == "text"
    )


def _turn_text(rows: list[Message]) -> str:
    """The turn's text as the live stream sent it (`runner.TEXT_SEPARATOR`)."""
    parts: list[str] = []
    for row in rows:
        if row.role != MessageRole.assistant or not isinstance(row.content, list):
            continue
        gap = True
        for block in row.content:
            if not isinstance(block, dict):
                continue
            if block.get("type") != "text":
                gap = True
            elif block.get("text"):
                if parts and gap:
                    parts.append(runner.TEXT_SEPARATOR)
                parts.append(block["text"])
                gap = False
    return "".join(parts)


def _result_text(block: dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, list):
        return _text(content)
    return content if isinstance(content, str) else ""


def _result_json(block: dict[str, Any]) -> dict[str, Any] | None:
    """A successful tool result's JSON object; None for an error or anything else."""
    if block.get("is_error"):
        return None
    try:
        value = json.loads(_result_text(block))
    except ValueError:
        return None
    if not isinstance(value, dict) or "error" in value:
        return None
    return value


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


class _Replay:
    def __init__(self, session: AsyncSession, teacher_id: uuid.UUID, last: Message | None) -> None:
        self.session = session
        self.teacher_id = teacher_id
        self.bank = AgentBank(session, teacher_id)
        self.last = last
        self.calls: dict[str, dict[str, Any]] = {}

    async def turn(self, turn: _Turn, running: bool) -> ConversationMessage | None:
        text = _turn_text(turn.rows)
        events: list[ChatEvent] = []
        cut_off = False
        for row in turn.rows:
            if row.role == MessageRole.assistant and isinstance(row.content, list):
                for block in row.content:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        self.calls[block["id"]] = block
            elif row.role == MessageRole.user and isinstance(row.content, list):
                for block in row.content:
                    if not isinstance(block, dict) or block.get("type") != "tool_result":
                        continue
                    if _result_text(block) == runner.CUT_OFF_TOOL_RESULT:
                        cut_off = True
                    call = self.calls.get(block.get("tool_use_id", ""))
                    if call is not None:
                        events.extend(await self._events(call, block, row))
        if cut_off:
            events.append(ErrorEvent(message=runner.CUT_OFF_MESSAGE))
        elif not text and not events:
            if running:
                return None
            events.append(ErrorEvent(message=NO_REPLY_MESSAGE))
        return ConversationMessage(
            id=turn.first.id,
            role=MessageRole.assistant,
            text=text,
            created_at=turn.first.created_at,
            events=[event.to_stored() for event in events],
        )

    async def _events(
        self, call: dict[str, Any], result: dict[str, Any], row: Message
    ) -> list[ChatEvent]:
        """The events one tool call sent, rebuilt. Anything deleted since is left out."""
        name, args = call.get("name"), call.get("input") or {}
        try:
            if name == "propose_match":
                if _result_text(result) != tools.MATCH_PROPOSED:
                    return []
                return await self._match(args, row)
            out = _result_json(result)
            if out is None:
                return []
            if name == "save_question":
                question = await self.bank.get_question(uuid.UUID(out["questionId"]))
                return [QuestionSavedEvent(question_id=question.id)]
            if name in ("add_draft_answer", "revise_draft_answer"):
                answer = await self._answer(out["answerId"])
                if answer is None:
                    return []
                references = None
                if name == "add_draft_answer":
                    ids = [i for i in map(_uuid, args.get("reference_answer_ids") or []) if i]
                    references = await tools.verified_answer_ids(self.session, self.teacher_id, ids)
                out_answer = await serializers.answer_out_loaded(self.session, answer)
                return [AnswerEvent(answer=out_answer, references=references)]
            if name == "build_paper":
                paper = await PaperService(self.session, self.teacher_id).get(
                    uuid.UUID(out["paperId"])
                )
                return [await tools.paper_created_event(self.session, self.teacher_id, paper)]
            if name == "request_approval":
                answer = await self._answer(args.get("answer_id"))
                if answer is None or answer.status == VerificationStatus.verified:
                    return []
                return [ApprovalRequestedEvent(answer_id=answer.id)]
        except (AppError, KeyError, ValueError):
            return []
        return []

    async def _answer(self, answer_id: Any) -> Answer | None:
        answer_id = _uuid(answer_id)
        if answer_id is None:
            return None
        return await self.session.scalar(
            select(Answer).where(Answer.id == answer_id, Answer.teacher_id == self.teacher_id)
        )

    async def _match(self, args: dict[str, Any], row: Message) -> list[ChatEvent]:
        new_id = _uuid(args.get("new_question_id"))
        candidate_id = _uuid(args.get("candidate_question_id"))
        if new_id is None or candidate_id is None:
            return []
        state = await self.session.scalar(
            select(DuplicateCandidate.state).where(
                DuplicateCandidate.teacher_id == self.teacher_id,
                DuplicateCandidate.new_question_id == new_id,
                DuplicateCandidate.candidate_question_id == candidate_id,
            )
        )
        candidate = await serializers.question_out(
            self.session, await self.bank.get_question(candidate_id)
        )
        if state == DuplicateState.pending and row is self.last:
            # The chat still ends on this result, so the Teacher can still pick (A30).
            return [MatchCandidateEvent(new_question_id=new_id, candidate=candidate)]
        if state == DuplicateState.same:
            return [
                AnswerEvent(answer=answer)
                for answer in candidate.answers
                if answer.status == VerificationStatus.verified
            ]
        return []


async def conversation_messages(
    session: AsyncSession, teacher_id: uuid.UUID, conversation_id: uuid.UUID, running: bool
) -> list[ConversationMessage]:
    """The chat for display, oldest first (module docstring). `running`: a turn is in progress."""
    rows = list(
        await session.scalars(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)
        )
    )
    replay = _Replay(session, teacher_id, rows[-1] if rows else None)
    turns: list[Message | _Turn] = []
    for row in rows:
        if _is_teacher_message(row):
            if turns and not isinstance(turns[-1], _Turn):
                turns.append(_Turn(first=turns[-1]))  # the message before got no reply at all
            turns.append(row)
        elif turns and isinstance(turns[-1], _Turn):
            turns[-1].rows.append(row)
        else:
            turns.append(_Turn(first=row, rows=[row]))
    if turns and not isinstance(turns[-1], _Turn) and not running:
        turns.append(_Turn(first=turns[-1]))

    messages: list[ConversationMessage] = []
    for index, item in enumerate(turns):
        if isinstance(item, _Turn):
            last = index == len(turns) - 1
            message = await replay.turn(item, running and last)
            if message is not None:
                if not item.rows:
                    # No stored row to name it after: an id of its own, stable across loads.
                    message.id = uuid.uuid5(item.first.id, "no-reply")
                messages.append(message)
        elif text := _text(item.content):
            messages.append(
                ConversationMessage(
                    id=item.id, role=MessageRole.user, text=text, created_at=item.created_at
                )
            )
    return messages

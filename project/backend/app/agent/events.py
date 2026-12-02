"""Chat stream events: `../frontend/PLAN.md` §8 "Chat stream events".

Each event knows its SSE name. `to_sse()` gives the dict `sse-starlette` sends,
`{"event": name, "data": json}`, with camelCase keys like the rest of the API. `to_stored()` gives
the same event for a stored chat (`GET /conversations/{id}`): the data with the name as `type`.
"""

import uuid
from typing import Any, ClassVar

from app.api.schemas import Answer, Paper, Question, Schema


class ChatEvent(Schema):
    event_name: ClassVar[str]

    def to_sse(self) -> dict[str, str]:
        return {"event": self.event_name, "data": self.model_dump_json(by_alias=True)}

    def to_stored(self) -> dict[str, Any]:
        return {"type": self.event_name, **self.model_dump(mode="json", by_alias=True)}


class StatusEvent(ChatEvent):
    """One short status line, e.g. "Searching the web…"."""

    event_name: ClassVar[str] = "status"
    text: str


class TextDeltaEvent(ChatEvent):
    event_name: ClassVar[str] = "text_delta"
    text: str


class MatchCandidateEvent(ChatEvent):
    """Show the MatchPrompt and wait for the Teacher's choice."""

    event_name: ClassVar[str] = "match_candidate"
    new_question_id: uuid.UUID
    candidate: Question


class AnswerEvent(ChatEvent):
    """Show or update an AnswerCard. `references`: the Verified Answers the draft was based on."""

    event_name: ClassVar[str] = "answer"
    answer: Answer
    references: list[uuid.UUID] | None = None


class QuestionSavedEvent(ChatEvent):
    event_name: ClassVar[str] = "question_saved"
    question_id: uuid.UUID


class PaperSummary(Schema):
    questions: int
    verified: int
    unverified: int
    missing: int


class PaperCreatedEvent(ChatEvent):
    event_name: ClassVar[str] = "paper_created"
    paper: Paper
    summary: PaperSummary


class ApprovalRequestedEvent(ChatEvent):
    """Highlight the Approve button. Never approves anything."""

    event_name: ClassVar[str] = "approval_requested"
    answer_id: uuid.UUID


class DoneEvent(ChatEvent):
    event_name: ClassVar[str] = "done"


class ErrorEvent(ChatEvent):
    event_name: ClassVar[str] = "error"
    message: str


ALL_EVENTS: tuple[type[ChatEvent], ...] = (
    StatusEvent,
    TextDeltaEvent,
    MatchCandidateEvent,
    AnswerEvent,
    QuestionSavedEvent,
    PaperCreatedEvent,
    ApprovalRequestedEvent,
    DoneEvent,
    ErrorEvent,
)

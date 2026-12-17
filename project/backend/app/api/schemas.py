"""API request and response types: the contract in `../frontend/PLAN.md` §8.

Python attributes are snake_case; JSON is camelCase (ASSUMPTIONS.md A17). FastAPI serialises
response models by alias, and requests accept either spelling. Change a type here only in a ticket
whose Scope says so, and mirror the change in frontend §8.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from app.agent.models import MessageRole

# The core enums are the ones the tables use; import them from here in API code.
from app.bank.models import AnswerStyle, SourceKind, VerificationStatus, VersionAuthor
from app.imports.models import ImportFormat, ImportState


class Schema(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


# --- errors (A10) ---


class ErrorBody(Schema):
    code: str
    message: str


class ErrorResponse(Schema):
    """Every error: `{"error": {"code", "message"}}`. Built by `app/errors.py`."""

    error: ErrorBody


# --- core types ---


class WebSource(Schema):
    title: str
    url: str


class Answer(Schema):
    id: uuid.UUID
    question_id: uuid.UUID
    style: AnswerStyle
    custom_style_name: str | None = None  # only when style is custom
    body: str  # Markdown with \ce{} and image links
    status: VerificationStatus
    source: SourceKind
    web_sources: list[WebSource] = []  # when source is web
    derived_from_answer_id: uuid.UUID | None = None  # set for Derived Answers
    version: int
    updated_at: datetime


class Question(Schema):
    id: uuid.UUID
    body: str  # Markdown with \ce{}
    chapter: str | None = None
    topics: list[str] = []
    answers: list[Answer] = []
    similar_question_ids: list[uuid.UUID] = []
    used_in_paper_ids: list[uuid.UUID] = []
    created_at: datetime


class PaperItem(Schema):
    question_id: uuid.UUID
    answer_style: AnswerStyle
    custom_style_name: str | None = None
    answer_id: uuid.UUID | None = None  # the current Answer in that style, if any


class Paper(Schema):
    id: uuid.UUID
    title: str
    items: list[PaperItem]
    updated_at: datetime


# --- auth and settings ---


class LoginRequest(Schema):
    email: str
    password: str


class Me(Schema):
    id: uuid.UUID
    email: str
    name: str


class ChangePasswordRequest(Schema):
    current_password: str
    new_password: str


class Settings(Schema):
    preferred_sites: list[str]


# --- conversations ---


class ConversationSummary(Schema):
    id: uuid.UUID
    title: str | None = None
    created_at: datetime


class ConversationMessage(Schema):
    """A message for display: the Teacher's message (`user`), or everything the assistant did
    until the Teacher's next message (`assistant`). No system messages or tool blocks.

    `events`: the chat stream events the assistant's turn showed, rebuilt from the stored tool calls
    (`app/agent/replay.py`), each as `{"type": <SSE event name>, ...data}`.
    """

    id: uuid.UUID
    role: MessageRole
    text: str
    created_at: datetime
    events: list[dict[str, Any]] = []


class Conversation(ConversationSummary):
    messages: list[ConversationMessage]


class SendMessageRequest(Schema):
    text: str = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        # The API rejects a blank text block, and the stored message would break every later turn.
        if not text.strip():
            raise ValueError("Type a message first.")
        return text


# --- questions and answers ---


class Tags(Schema):
    """`GET /tags`: the chapters and topics in use, sorted."""

    chapters: list[str]
    topics: list[str]


class ChapterSummary(Schema):
    """`GET /chapters`: one Bank chapter section (A39). `chapter` is None for "No chapter"."""

    chapter: str | None
    question_count: int
    to_check_count: int  # Questions whose Bank row status (A36) isn't Verified


class UpdateQuestionTagsRequest(Schema):
    """`PATCH /questions/:id`. Fields left out stay as they are."""

    chapter: str | None = None
    topics: list[str] | None = None


class CreateAnswerRequest(Schema):
    """Written by the Teacher (`body`, optional `approve`), or an AI draft (`draft: true`)."""

    style: AnswerStyle
    custom_style_name: str | None = None
    body: str | None = None
    approve: bool = False
    draft: bool = False


class SaveAnswerRequest(Schema):
    """`PUT /answers/:id`: Save & Approve (`approve: true`) or Save as Unverified."""

    body: str
    approve: bool


class AnswerVersionOut(Schema):
    id: uuid.UUID
    version: int
    body: str
    author: VersionAuthor
    web_sources: list[WebSource] = []
    status: VerificationStatus  # the status this version last had
    created_at: datetime


# --- matches and review ---


class MatchDecisionRequest(Schema):
    new_question_id: uuid.UUID
    candidate_question_id: uuid.UUID
    decision: Literal["same", "different"]
    conversation_id: uuid.UUID | None = None  # required for a Match proposed in chat (T20)


class MatchDecisionResponse(Schema):
    """Reply for Review's possible duplicates. Chat-origin decisions stream SSE instead."""

    question: Question


class AnswerToCheck(Schema):
    question: Question
    answer: Answer


class PossibleDuplicate(Schema):
    id: uuid.UUID
    new_question: Question
    candidate: Question


class ImportResultOut(Schema):
    id: uuid.UUID
    import_id: uuid.UUID
    filename: str
    own_checked_work: bool  # the Import's checkbox: accepting it makes the Answer Verified
    question_md: str
    answer_md: str | None = None
    style_guess: AnswerStyle
    created_at: datetime


class ReviewResponse(Schema):
    answers_to_check: list[AnswerToCheck]
    possible_duplicates: list[PossibleDuplicate]
    import_results: list[ImportResultOut]


# --- imports ---


class ImportSummary(Schema):
    questions_added: int = 0
    possible_duplicates: int = 0
    needs_review: int = 0
    unreadable: int = 0


class ImportStatus(Schema):
    id: uuid.UUID
    filename: str
    own_checked_work: bool
    state: ImportState
    format: ImportFormat | None = None
    summary: ImportSummary | None = None
    error: str | None = None  # plain words: why the file couldn't be read


class CreateImportsResponse(Schema):
    imports: list[ImportStatus]


class AcceptImportResultRequest(Schema):
    """The Teacher may edit the extracted text before accepting."""

    question_md: str | None = None
    answer_md: str | None = None


class AcceptImportResultResponse(Schema):
    question: Question


# --- papers and export ---


class PaperItemIn(Schema):
    question_id: uuid.UUID
    answer_style: AnswerStyle
    custom_style_name: str | None = None


class CreatePaperRequest(Schema):
    title: str
    items: list[PaperItemIn] = []


class UpdatePaperRequest(Schema):
    """`PUT /papers/:id`: the full item list in order (reorder, add, remove)."""

    title: str
    items: list[PaperItemIn]


class PaperListItem(Schema):
    """`GET /papers`. The counts drive the list's "12 ✓ · 3 !" summary (T11)."""

    id: uuid.UUID
    title: str
    question_count: int
    verified_count: int
    unverified_count: int  # unverified or used_unreviewed
    missing_count: int  # no Answer in the chosen style
    updated_at: datetime


class ExportCheckResponse(Schema):
    unverified: list[PaperItem]


class ExportRequest(Schema):
    accept_unverified: bool = False
    format: Literal["docx", "pdf"] = "docx"
    """Word files, or the same files as PDFs (T28)."""


class ExportResponse(Schema):
    question_paper_url: str
    answer_key_url: str


class PreviewResponse(Schema):
    question_paper_html: str
    answer_key_html: str


# --- uploads ---


class UploadResponse(Schema):
    url: str

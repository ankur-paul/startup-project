"""Answer Bank tables (PLAN.md §4).

Only `app/bank/` writes them, and only `verification.py` writes `answer.status`.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import pg_enum, updated_at_column

EMBEDDING_DIMS = 384  # BAAI/bge-small-en-v1.5 (ASSUMPTIONS.md A1)


class VerificationStatus(StrEnum):
    verified = "verified"
    unverified = "unverified"
    used_unreviewed = "used_unreviewed"


class AnswerStyle(StrEnum):
    short = "short"
    detailed = "detailed"
    step_by_step = "step_by_step"
    with_mechanism = "with_mechanism"
    custom = "custom"


class SourceKind(StrEnum):
    teacher = "teacher"
    import_ = "import"
    ai = "ai"
    web = "web"


class QuestionOrigin(StrEnum):
    import_ = "import"
    chat = "chat"
    manual = "manual"


class VersionAuthor(StrEnum):
    teacher = "teacher"
    ai = "ai"
    import_ = "import"


class VerificationMethod(StrEnum):
    """What caused a status change. T04's `VerificationEventKind` uses these values."""

    ai_draft = "ai_draft"
    save_and_approve = "save_and_approve"
    save_unverified = "save_unverified"
    import_checked = "import_checked"
    import_unchecked = "import_unchecked"
    approve = "approve"
    revoke = "revoke"
    undo = "undo"
    export_unreviewed = "export_unreviewed"
    agent_revise = "agent_revise"


class VerificationActor(StrEnum):
    teacher = "teacher"
    system = "system"


class DuplicateOrigin(StrEnum):
    chat = "chat"
    import_ = "import"


class DuplicateState(StrEnum):
    pending = "pending"
    same = "same"
    different = "different"


class QuestionLinkKind(StrEnum):
    similar = "similar"


verification_status_enum = pg_enum(VerificationStatus, "verification_status")
answer_style_enum = pg_enum(AnswerStyle, "answer_style")
source_kind_enum = pg_enum(SourceKind, "source_kind")


class Teacher(Base):
    __tablename__ = "teacher"

    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    preferred_sites: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))


class Question(Base):
    __tablename__ = "question"
    __table_args__ = (
        Index("ix_question_search_tsv", "search_tsv", postgresql_using="gin"),
        Index(
            "ix_question_normalized_text_trgm",
            "normalized_text",
            postgresql_using="gin",
            postgresql_ops={"normalized_text": "gin_trgm_ops"},
        ),
    )

    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher.id"), index=True)
    body_md: Mapped[str] = mapped_column(Text)
    normalized_text: Mapped[str] = mapped_column(Text)
    chapter: Mapped[str | None] = mapped_column(Text)
    topics: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMS))
    embedding_model: Mapped[str | None] = mapped_column(Text)
    search_tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', body_md)", persisted=True)
    )
    origin: Mapped[QuestionOrigin] = mapped_column(pg_enum(QuestionOrigin, "question_origin"))
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("question.id"), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = updated_at_column()


class Answer(Base):
    __tablename__ = "answer"
    __table_args__ = (
        # At most one Answer per Answer Style; Custom styles are told apart by name.
        Index(
            "uq_answer_question_id_style_custom_style_name",
            "question_id",
            "style",
            func.coalesce(text("custom_style_name"), ""),
            unique=True,
        ),
    )

    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher.id"), index=True)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question.id"), index=True)
    style: Mapped[AnswerStyle] = mapped_column(answer_style_enum)
    custom_style_name: Mapped[str | None] = mapped_column(Text)
    status: Mapped[VerificationStatus] = mapped_column(verification_status_enum)
    source: Mapped[SourceKind] = mapped_column(source_kind_enum)
    # answer ↔ answer_version point at each other; the FK is added after both tables exist.
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("answer_version.id", use_alter=True), index=True
    )
    derived_from_answer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("answer.id"), index=True
    )
    updated_at: Mapped[datetime] = updated_at_column()


class AnswerVersion(Base):
    """Append-only: an edit is a new row."""

    __tablename__ = "answer_version"
    __table_args__ = (UniqueConstraint("answer_id", "version"),)

    answer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("answer.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    body_md: Mapped[str] = mapped_column(Text)
    author: Mapped[VersionAuthor] = mapped_column(pg_enum(VersionAuthor, "version_author"))
    # [{"title": ..., "url": ...}]
    web_sources: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )


class VerificationEvent(Base):
    """Audit log of every status change. `from_status` is null when the Answer is created."""

    __tablename__ = "verification_event"

    answer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("answer.id", ondelete="CASCADE"), index=True
    )
    from_status: Mapped[VerificationStatus | None] = mapped_column(verification_status_enum)
    to_status: Mapped[VerificationStatus] = mapped_column(verification_status_enum)
    method: Mapped[VerificationMethod] = mapped_column(
        pg_enum(VerificationMethod, "verification_method")
    )
    actor: Mapped[VerificationActor] = mapped_column(
        pg_enum(VerificationActor, "verification_actor")
    )
    answer_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("answer_version.id"), index=True
    )


class DuplicateCandidate(Base):
    """A possible Match: drives MatchPrompt in chat and Review's "Possible duplicates"."""

    __tablename__ = "duplicate_candidate"

    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher.id"), index=True)
    new_question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question.id"), index=True)
    candidate_question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question.id"), index=True)
    origin: Mapped[DuplicateOrigin] = mapped_column(pg_enum(DuplicateOrigin, "duplicate_origin"))
    state: Mapped[DuplicateState] = mapped_column(
        pg_enum(DuplicateState, "duplicate_state"), server_default=DuplicateState.pending.value
    )


class QuestionLink(Base):
    """Two Similar Questions, linked when the Teacher picks Different."""

    __tablename__ = "question_link"

    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question.id"), index=True)
    other_question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question.id"), index=True)
    kind: Mapped[QuestionLinkKind] = mapped_column(pg_enum(QuestionLinkKind, "question_link_kind"))


class Upload(Base):
    """An image attached to an Answer (ChemDraw PNGs). `path` is the file name under `uploads/`."""

    __tablename__ = "upload"

    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher.id"), index=True)
    path: Mapped[str] = mapped_column(Text)
    mime: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(Integer)

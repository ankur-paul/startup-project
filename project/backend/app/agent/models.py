"""Chat history and the LLM cost log (PLAN.md §4, §6.5, §6.6)."""

import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import pg_enum


class MessageRole(StrEnum):
    user = "user"
    assistant = "assistant"
    system = "system"


class Conversation(Base):
    __tablename__ = "conversation"

    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher.id"), index=True)
    title: Mapped[str | None] = mapped_column(Text)


class Message(Base):
    """Append-only. `content` is the raw API content blocks, stored and resent unchanged (§6.5)."""

    __tablename__ = "message"
    __table_args__ = (UniqueConstraint("conversation_id", "seq"),)

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversation.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[MessageRole] = mapped_column(pg_enum(MessageRole, "message_role"))
    content: Mapped[Any] = mapped_column(JSONB)
    seq: Mapped[int] = mapped_column(Integer)


class LlmCall(Base):
    """One model call: counts and metadata only, never message content."""

    __tablename__ = "llm_call"

    purpose: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    cache_read_input_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    cache_creation_input_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    stop_reason: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(Integer)

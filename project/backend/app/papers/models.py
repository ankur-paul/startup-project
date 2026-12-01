"""Papers and the record of each export (PLAN.md §4, §9)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.bank.models import AnswerStyle, answer_style_enum
from app.db.base import Base
from app.db.types import updated_at_column


class Paper(Base):
    __tablename__ = "paper"

    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher.id"), index=True)
    title: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = updated_at_column()


class PaperItem(Base):
    """A Question in a Paper with its chosen Answer Style.

    The Answer is looked up by style at export time, so a Revoke affects every Paper using it.
    """

    __tablename__ = "paper_item"

    paper_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("paper.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question.id"), index=True)
    style: Mapped[AnswerStyle] = mapped_column(answer_style_enum)
    custom_style_name: Mapped[str | None] = mapped_column(Text)


class PaperExport(Base):
    """Exactly what went to students. `items`: [{answer_id, answer_version_id, status}]."""

    __tablename__ = "paper_export"

    paper_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("paper.id", ondelete="CASCADE"), index=True
    )
    question_paper_path: Mapped[str] = mapped_column(Text)
    answer_key_path: Mapped[str] = mapped_column(Text)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)

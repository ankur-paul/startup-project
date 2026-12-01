"""Import jobs and the AI-extracted items waiting in Review (PLAN.md §4, §8)."""

import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.bank.models import AnswerStyle, answer_style_enum
from app.db.base import Base
from app.db.types import pg_enum


class ImportFormat(StrEnum):
    own = "own"
    other = "other"


class ImportState(StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"


class ImportResultState(StrEnum):
    pending = "pending"
    accepted = "accepted"
    discarded = "discarded"


class ImportJob(Base):
    """One uploaded file. `format` is null until the worker detects it."""

    __tablename__ = "import_job"

    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher.id"), index=True)
    filename: Mapped[str] = mapped_column(Text)
    stored_path: Mapped[str] = mapped_column(Text)
    own_checked_work: Mapped[bool] = mapped_column(Boolean)
    format: Mapped[ImportFormat | None] = mapped_column(pg_enum(ImportFormat, "import_format"))
    state: Mapped[ImportState] = mapped_column(
        pg_enum(ImportState, "import_state"), server_default=ImportState.queued.value
    )
    # {questionsAdded, possibleDuplicates, needsReview, unreadable}
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)


class ImportResult(Base):
    """A Question (and maybe an Answer) the AI pulled out of an `other`-format file."""

    __tablename__ = "import_result"

    import_job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("import_job.id", ondelete="CASCADE"), index=True
    )
    question_md: Mapped[str] = mapped_column(Text)
    answer_md: Mapped[str | None] = mapped_column(Text)
    style_guess: Mapped[AnswerStyle] = mapped_column(answer_style_enum)
    state: Mapped[ImportResultState] = mapped_column(
        pg_enum(ImportResultState, "import_result_state"),
        server_default=ImportResultState.pending.value,
    )

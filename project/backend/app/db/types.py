"""Column helpers shared by every `models.py`."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, func
from sqlalchemy.orm import Mapped, mapped_column


def pg_enum(enum: type[StrEnum], name: str) -> Enum:
    """A Postgres enum named `name` storing member values (`import`), not names (`import_`)."""
    return Enum(enum, name=name, values_callable=lambda members: [m.value for m in members])


def updated_at_column() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

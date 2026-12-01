"""Every table in one import. Alembic's env.py finds them by itself; this is for other code."""

from app.agent.models import Conversation, LlmCall, Message
from app.bank.models import (
    Answer,
    AnswerVersion,
    DuplicateCandidate,
    Question,
    QuestionLink,
    Teacher,
    Upload,
    VerificationEvent,
)
from app.imports.models import ImportJob, ImportResult
from app.jobs.models import Job
from app.papers.models import Paper, PaperExport, PaperItem

__all__ = [
    "Answer",
    "AnswerVersion",
    "Conversation",
    "DuplicateCandidate",
    "ImportJob",
    "ImportResult",
    "Job",
    "LlmCall",
    "Message",
    "Paper",
    "PaperExport",
    "PaperItem",
    "Question",
    "QuestionLink",
    "Teacher",
    "Upload",
    "VerificationEvent",
]

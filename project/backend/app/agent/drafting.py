""" "Draft with AI" outside chat (ASSUMPTIONS.md A15; frontend PLAN.md §5.3, §5.4). T23.

`draft_answer` writes one Unverified Answer in the chosen style with a single model call: no tools,
no conversation stored. It uses the chat's system prompt so the wording rules match, and passes the
Verified Answers of the Question and of similar Questions (from `AgentBank.search`) as examples of
the Teacher's wording. The draft goes through `AgentBank.add_draft_answer`, so it can never be
Verified (ADR 0001).
"""

import uuid

import anthropic
from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.agent.prompt import SYSTEM_PROMPT
from app.api import schemas, serializers
from app.bank.models import Answer, AnswerStyle, SourceKind, VerificationStatus
from app.bank.service import AgentBank
from app.config import get_settings
from app.errors import AppError

PURPOSE = "draft"
SEARCH_LIMIT = 5
"""Similar Questions searched for references. Only their Verified Answers are sent."""

FAILED_MESSAGE = "The AI couldn't write a draft this time. Please try again."
EXISTS_MESSAGE = "This Question already has an Answer in that style."


async def draft_answer(
    session: AsyncSession,
    teacher_id: uuid.UUID,
    question_id: uuid.UUID,
    style: AnswerStyle,
    custom_style_name: str | None = None,
) -> Answer:
    """A new Unverified AI Answer to the Question in `style`.

    404 for a Question that isn't the Teacher's or is deleted, 409 `answer_exists` when that style
    has an Answer (checked before the model call), 502 `draft_failed` when the model gives no
    usable text. The caller commits.
    """
    bank = AgentBank(session, teacher_id)
    question = await serializers.question_out(session, await bank.get_question(question_id))
    custom_style_name = _custom_name(style, custom_style_name)
    if any(a.style == style and a.custom_style_name == custom_style_name for a in question.answers):
        raise AppError(409, "answer_exists", EXISTS_MESSAGE)

    similar = await serializers.questions_out(
        session, await bank.search(question.body, SEARCH_LIMIT)
    )
    references = [question, *(q for q in similar if q.id != question.id)]

    body = await _write(session, question, style, custom_style_name, references)
    return await bank.add_draft_answer(
        question.id, style, body, SourceKind.ai, custom_style_name=custom_style_name
    )


def _custom_name(style: AnswerStyle, name: str | None) -> str | None:
    """As `AgentBank.add_draft_answer` stores it, so the 409 check matches before the model call."""
    if style != AnswerStyle.custom:
        return None
    if not name or not name.strip():
        raise AppError(422, "validation_error", "A Custom style needs a name.")
    return name.strip()


async def _write(
    session: AsyncSession,
    question: schemas.Question,
    style: AnswerStyle,
    custom_style_name: str | None,
    references: list[schemas.Question],
) -> str:
    """The Answer body from one model call. The `llm_call` row is committed even when it fails."""
    settings = get_settings()
    try:
        message = await llm.create(
            session,
            PURPOSE,
            system=SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": user_message(question, style, custom_style_name, references),
                }
            ],
            thinking={"type": "adaptive"},
            output_config={"effort": settings.EFFORT},
        )
    except anthropic.APIError as error:
        raise AppError(502, "draft_failed", FAILED_MESSAGE) from error
    body = "".join(block.text for block in message.content if block.type == "text").strip()
    if message.stop_reason in ("refusal", "max_tokens") or not body:
        await session.commit()
        raise AppError(502, "draft_failed", FAILED_MESSAGE)
    return body


def user_message(
    question: schemas.Question,
    style: AnswerStyle,
    custom_style_name: str | None,
    references: list[schemas.Question],
) -> str:
    """The request: the Question, the style, and the Verified reference Answers' text."""
    parts = [
        "Write an answer to this question for the teacher's Answer Bank. This is not a chat: you "
        "have no tools, and the teacher will read your reply as the answer itself. Reply with "
        "only the answer body in Markdown, with no introduction or comment.",
        f"# Question\n\n{question.body}",
    ]
    if question.chapter:
        parts.append(f"Chapter: {question.chapter}")
    parts.append(f"# Answer style\n\n{_style_name(style, custom_style_name)}")

    examples = [
        _example(q, a)
        for q in references
        for a in q.answers
        if a.status == VerificationStatus.verified
    ]
    if examples:
        parts.append(
            "# The teacher's verified answers\n\n"
            "Use them as examples of the teacher's wording, level of detail and layout. Follow "
            "their style, not their facts: check every fact for this question.\n\n"
            + "\n\n".join(examples)
        )
    return "\n\n".join(parts)


def _style_name(style: AnswerStyle, custom_style_name: str | None) -> str:
    if style == AnswerStyle.custom and custom_style_name:
        return f"custom: {custom_style_name}"
    return style.value.replace("_", " ")


def _example(question: schemas.Question, answer: schemas.Answer) -> str:
    return (
        f'<example style="{_style_name(answer.style, answer.custom_style_name)}">\n'
        f"<question>\n{question.body}\n</question>\n"
        f"<answer>\n{answer.body}\n</answer>\n"
        "</example>"
    )

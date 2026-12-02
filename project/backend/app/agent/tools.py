"""The chat agent's tools (PLAN.md §6.2).

`make_tools(ctx, bank)` builds them for one turn. Every tool wraps the `AgentBank` it was given and
nothing else can write (ADR 0001): there is no approve, revoke, delete or edit-verified tool. A tool
that changes something puts its event on `ctx.events` for the SSE response.

Tools return short JSON strings. An `AppError` from the bank comes back as `{"error": message}`, so
the model reads why and can recover (e.g. revise instead of adding a second Answer in a style).
"""

import functools
import json
import uuid
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Annotated, Any, Literal

from anthropic import beta_async_tool
from anthropic.lib.tools import BetaAsyncFunctionTool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.events import (
    AnswerEvent,
    ApprovalRequestedEvent,
    MatchCandidateEvent,
    PaperCreatedEvent,
    PaperSummary,
    QuestionSavedEvent,
)
from app.api import schemas, serializers
from app.bank.models import Answer, AnswerStyle, SourceKind, VerificationStatus
from app.bank.service import AgentBank
from app.errors import AppError
from app.papers.models import Paper
from app.papers.service import ItemIn, PaperService

if TYPE_CHECKING:
    from app.agent.runner import TurnContext


class WebSourceIn(BaseModel):
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)


class PaperItemArg(BaseModel):
    question_id: uuid.UUID
    style: AnswerStyle
    custom_style_name: str | None = None


Body = Annotated[str, Field(min_length=1)]

MATCH_PROPOSED = "Wait for the Teacher's decision. End your turn now without drafting."
PAPER_CREATED_NOTE = (
    "The Teacher sees this Paper as a card in the chat. Download on the card gives the question "
    "paper and the answer key as Word or PDF files. You can't make or attach files."
)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _answer_json(answer: schemas.Answer, with_body: bool) -> dict[str, Any]:
    out: dict[str, Any] = {"id": str(answer.id), "style": answer.style.value}
    if answer.custom_style_name:
        out["customStyleName"] = answer.custom_style_name
    out["status"] = answer.status.value
    if with_body:
        out["body"] = answer.body
    return out


def _question_json(question: schemas.Question, all_bodies: bool) -> dict[str, Any]:
    """A Question for the model. `all_bodies=False` keeps only Verified Answers' text."""
    out: dict[str, Any] = {"id": str(question.id), "body": question.body}
    if question.chapter:
        out["chapter"] = question.chapter
    if question.topics:
        out["topics"] = question.topics
    out["answers"] = [
        _answer_json(a, all_bodies or a.status == VerificationStatus.verified)
        for a in question.answers
    ]
    return out


def _recoverable[**P](func: Callable[P, Awaitable[str]]) -> Callable[P, Awaitable[str]]:
    """Return a bank refusal (`AppError`) as the tool result instead of failing the call."""

    @functools.wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> str:
        try:
            return await func(*args, **kwargs)
        except AppError as error:
            return _json({"error": error.message})

    return wrapper


async def verified_answer_ids(
    session: AsyncSession, teacher_id: uuid.UUID, ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    """`ids` that are the Teacher's Verified Answers, in the order given."""
    if not ids:
        return []
    rows = set(
        await session.scalars(
            select(Answer.id).where(
                Answer.id.in_(ids),
                Answer.teacher_id == teacher_id,
                Answer.status == VerificationStatus.verified,
            )
        )
    )
    return [i for i in dict.fromkeys(ids) if i in rows]


async def paper_created_event(
    session: AsyncSession, teacher_id: uuid.UUID, paper: Paper
) -> PaperCreatedEvent:
    """The `paper_created` event for `paper` as it is now, with its Answer counts."""
    resolved = await PaperService(session, teacher_id).resolve_items(paper.id)
    out = schemas.Paper(
        id=paper.id,
        title=paper.title,
        items=[
            schemas.PaperItem(
                question_id=r.item.question_id,
                answer_style=r.item.style,
                custom_style_name=r.item.custom_style_name,
                answer_id=r.answer.id if r.answer else None,
            )
            for r in resolved
        ],
        updated_at=paper.updated_at,
    )
    statuses = [r.answer.status if r.answer else None for r in resolved]
    summary = PaperSummary(
        questions=len(resolved),
        verified=statuses.count(VerificationStatus.verified),
        unverified=sum(s not in (None, VerificationStatus.verified) for s in statuses),
        missing=statuses.count(None),
    )
    return PaperCreatedEvent(paper=out, summary=summary)


def make_tools(ctx: "TurnContext", bank: AgentBank) -> list[BetaAsyncFunctionTool[Any]]:
    """The agent's tools for one turn, in the order the model sees them."""
    session = bank.session

    async def answer_event(answer: Answer, references: list[uuid.UUID] | None = None) -> str:
        out = await serializers.answer_out_loaded(session, answer)
        await ctx.events.put(AnswerEvent(answer=out, references=references))
        return _json(
            {
                "answerId": str(out.id),
                "questionId": str(out.question_id),
                "version": out.version,
                "status": out.status.value,
            }
        )

    @beta_async_tool
    @_recoverable
    async def search_bank(
        query: Annotated[str, Field(min_length=1)],
        limit: Annotated[int, Field(ge=1, le=20)] = 8,
    ) -> str:
        """Search the Teacher's Answer Bank for Questions like `query`, best first.

        Each result has the Question's text and its Answers' styles and statuses. Verified
        Answers include their text: use it as an example of the Teacher's wording and style.
        Decide yourself whether a result is the same question (a Match) or only similar.

        Args:
            query: The question text or keywords, chemistry written in \\ce{}.
            limit: Maximum number of Questions to return.
        """
        questions = await bank.search(query, limit)
        out = await serializers.questions_out(session, questions)
        return _json({"questions": [_question_json(q, all_bodies=False) for q in out]})

    @beta_async_tool
    @_recoverable
    async def get_question(question_id: uuid.UUID) -> str:
        """Get one Question with every Answer, including the text of Unverified drafts.

        Args:
            question_id: The Question's id.
        """
        question = await bank.get_question(question_id)
        out = await serializers.question_out(session, question)
        return _json(_question_json(out, all_bodies=True))

    @beta_async_tool
    @_recoverable
    async def save_question(
        body_md: Body,
        chapter: str | None = None,
        topics: list[str] | None = None,
    ) -> str:
        """Save a chemistry Question the Teacher asked in chat to the bank.

        Only for chemistry Questions, never for instructions like "make it shorter".

        Args:
            body_md: The Question as the Teacher wrote it, Markdown with chemistry in \\ce{}.
            chapter: The textbook chapter, if clear.
            topics: Short topic tags, if clear.
        """
        question = await bank.save_question(body_md, chapter, topics or ())
        await ctx.events.put(QuestionSavedEvent(question_id=question.id))
        return _json({"questionId": str(question.id)})

    @beta_async_tool
    @_recoverable
    async def propose_match(
        new_question_id: uuid.UUID,
        candidate_question_id: uuid.UUID,
        reason: Body,
    ) -> str:
        """Ask the Teacher whether the Question they just asked is one already in the bank.

        Only for a clear Match: the same question with trivial differences in wording. The
        Teacher sees both and picks Same or Different. Your turn ends when this returns.

        Args:
            new_question_id: The Question save_question just saved.
            candidate_question_id: The bank Question it matches.
            reason: One short sentence on why they are the same question.
        """
        _, candidate = await bank.propose_match(new_question_id, candidate_question_id)
        out = await serializers.question_out(session, candidate)
        await ctx.events.put(MatchCandidateEvent(new_question_id=new_question_id, candidate=out))
        ctx.end_after_tools = True
        return MATCH_PROPOSED

    @beta_async_tool
    @_recoverable
    async def add_draft_answer(
        question_id: uuid.UUID,
        style: AnswerStyle,
        body_md: Body,
        source: Literal["ai", "web"] = "ai",
        custom_style_name: str | None = None,
        web_sources: list[WebSourceIn] | None = None,
        derived_from_answer_id: uuid.UUID | None = None,
        reference_answer_ids: list[uuid.UUID] | None = None,
    ) -> str:
        """Add an Unverified draft Answer to a Question, shown to the Teacher on its own card.

        Fails if the Question already has an Answer in that style: use revise_draft_answer.

        Args:
            question_id: The Question to answer.
            style: The Answer Style. Use custom with custom_style_name for any other style.
            body_md: The full Answer, Markdown with chemistry in \\ce{} and maths in $...$.
            source: web when the Answer relies on web pages, else ai.
            custom_style_name: The style's name, only when style is custom.
            web_sources: The web pages used, when source is web.
            derived_from_answer_id: The Answer to another Question this one adapts, if any.
            reference_answer_ids: The Verified Answers used as examples of wording.
        """
        answer = await bank.add_draft_answer(
            question_id,
            style,
            body_md,
            SourceKind(source),
            web_sources=[s.model_dump() for s in web_sources or []],
            derived_from_answer_id=derived_from_answer_id,
            custom_style_name=custom_style_name,
        )
        return await answer_event(
            answer,
            await verified_answer_ids(session, bank.teacher_id, reference_answer_ids or []),
        )

    @beta_async_tool
    @_recoverable
    async def revise_draft_answer(
        answer_id: uuid.UUID,
        body_md: Body,
        web_sources: list[WebSourceIn] | None = None,
    ) -> str:
        """Replace the text of an Unverified Answer with a new version.

        Refused for a Verified or Used Unreviewed Answer: only the Teacher edits those.

        Args:
            answer_id: The Answer to revise.
            body_md: The full new text, Markdown with chemistry in \\ce{} and maths in $...$.
            web_sources: The web pages used, if any.
        """
        sources = [s.model_dump() for s in web_sources] if web_sources else None
        answer = await bank.revise_draft_answer(answer_id, body_md, sources)
        return await answer_event(answer)

    @beta_async_tool
    @_recoverable
    async def build_paper(
        title: Annotated[str, Field(min_length=1)],
        items: Annotated[list[PaperItemArg], Field(min_length=1)],
    ) -> str:
        """Create a Paper from bank Questions and show the Teacher a summary card to open it.

        Call it once the questions are picked and any missing Answers are drafted. Each item
        names a Question and the Answer Style to print: pick a style the Question has a Verified
        Answer in when there is one.

        Args:
            title: The Paper's title, e.g. "Aldehydes: class test".
            items: The Questions in Paper order, each once, with the style of Answer to use.
        """
        paper = await bank.build_paper(
            title, [ItemIn(i.question_id, i.style, i.custom_style_name) for i in items]
        )
        event = await paper_created_event(session, bank.teacher_id, paper)
        await ctx.events.put(event)
        return _json(
            {"paperId": str(paper.id), **event.summary.model_dump(), "note": PAPER_CREATED_NOTE}
        )

    @beta_async_tool
    @_recoverable
    async def request_approval(answer_id: uuid.UUID) -> str:
        """Highlight the Approve button on an Answer's card. Changes nothing: only the Teacher
        can approve, by pressing the button.

        Args:
            answer_id: The Answer the Teacher asked to approve.
        """
        exists = await session.scalar(
            select(Answer.id).where(Answer.id == answer_id, Answer.teacher_id == bank.teacher_id)
        )
        if exists is None:
            raise AppError(404, "not_found", "Answer not found.")
        await ctx.events.put(ApprovalRequestedEvent(answer_id=answer_id))
        return _json(
            {"highlighted": str(answer_id), "note": "Not approved. The Teacher presses Approve."}
        )

    return [
        search_bank,
        get_question,
        save_question,
        propose_match,
        add_draft_answer,
        revise_draft_answer,
        build_paper,
        request_approval,
    ]

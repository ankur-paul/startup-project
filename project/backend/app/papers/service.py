"""Papers: CRUD, reorder and the export check (PLAN.md §9). T11.

A Paper item names a Question and an Answer Style, never an Answer. The Answer is looked up by style
each time it's needed (`resolve_items`), so a Revoke after the item was added shows up in the export
check and in every Paper that uses that Answer (§4).
"""

import builtins
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, and_, case, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank.models import Answer, AnswerStyle, Question, VerificationStatus
from app.errors import AppError
from app.papers.models import Paper, PaperItem


@dataclass(frozen=True)
class ItemIn:
    """One item of a create or replace, in Paper order."""

    question_id: uuid.UUID
    style: AnswerStyle
    custom_style_name: str | None = None


@dataclass(frozen=True)
class ResolvedItem:
    """A Paper item with the Answer its style points at now (None: no Answer in that style)."""

    item: PaperItem
    answer: Answer | None

    @property
    def needs_check(self) -> bool:
        """Missing, or not Verified: the export check lists it."""
        return self.answer is None or self.answer.status != VerificationStatus.verified


@dataclass(frozen=True)
class PaperSummary:
    """A row of the Papers list, with the counts behind "12 ✓ · 3 !"."""

    paper: Paper
    question_count: int
    verified_count: int
    unverified_count: int  # unverified or used_unreviewed
    missing_count: int  # no Answer in the chosen style


class PaperService:
    def __init__(self, session: AsyncSession, teacher_id: uuid.UUID) -> None:
        self.session = session
        self.teacher_id = teacher_id

    async def list(self) -> list[PaperSummary]:
        """Every Paper, most recently changed first, with item counts in one query."""
        answer = _answer_for_item_join()
        status = Answer.status
        counts = (
            select(
                PaperItem.paper_id,
                func.count(PaperItem.id).label("questions"),
                func.count(case((status == VerificationStatus.verified, 1))).label("verified"),
                func.count(case((status != VerificationStatus.verified, 1))).label("unverified"),
                func.count(case((Answer.id.is_(None), 1))).label("missing"),
            )
            .outerjoin(Answer, answer)
            .group_by(PaperItem.paper_id)
            .subquery()
        )
        rows = await self.session.execute(
            select(Paper, counts)
            .outerjoin(counts, counts.c.paper_id == Paper.id)
            .where(Paper.teacher_id == self.teacher_id)
            .order_by(Paper.updated_at.desc(), Paper.id.desc())
        )
        return [
            PaperSummary(
                paper=row.Paper,
                question_count=row.questions or 0,
                verified_count=row.verified or 0,
                unverified_count=row.unverified or 0,
                missing_count=row.missing or 0,
            )
            for row in rows
        ]

    async def create(self, title: str, items: Iterable[ItemIn] = ()) -> Paper:
        paper = Paper(teacher_id=self.teacher_id, title=_title(title))
        self.session.add(paper)
        await self.session.flush()
        await self._write_items(paper, list(items), kept_question_ids=set())
        return await self._saved(paper)

    async def get(self, paper_id: uuid.UUID) -> Paper:
        paper = await self.session.scalar(
            select(Paper).where(Paper.id == paper_id, Paper.teacher_id == self.teacher_id)
        )
        if paper is None:
            raise AppError(404, "not_found", "Paper not found.")
        return paper

    async def items(self, paper_id: uuid.UUID) -> builtins.list[PaperItem]:
        """The Paper's items in order."""
        paper = await self.get(paper_id)
        return await self._items(paper.id)

    async def replace(self, paper_id: uuid.UUID, title: str, items: Iterable[ItemIn]) -> Paper:
        """Set the title and the full item list: reorder, add and remove in one call.

        Positions are rewritten 0…n-1. A Question already in the Paper may stay even if it was
        deleted from the bank since; a newly added one must be in the bank.
        """
        paper = await self.get(paper_id)
        old = await self._items(paper.id)
        for item in old:
            await self.session.delete(item)
        await self.session.flush()
        paper.title = _title(title)
        paper.updated_at = datetime.now(UTC)  # item changes alone don't touch the paper row
        await self._write_items(paper, list(items), {item.question_id for item in old})
        return await self._saved(paper)

    async def delete(self, paper_id: uuid.UUID) -> None:
        """Items and exports go with it (ON DELETE CASCADE)."""
        paper = await self.get(paper_id)
        await self.session.delete(paper)
        await self.session.flush()

    async def resolve_items(self, paper_id: uuid.UUID) -> builtins.list[ResolvedItem]:
        """Each item, in order, with its current Answer in the chosen style."""
        items = await self.items(paper_id)
        answers = await _answers_by_style(self.session, items)
        return [ResolvedItem(item, answers.get(_style_key(item))) for item in items]

    async def export_check(self, paper_id: uuid.UUID) -> builtins.list[PaperItem]:
        """Items whose Answer in the chosen style is missing or not `verified`, in Paper order."""
        return [r.item for r in await self.resolve_items(paper_id) if r.needs_check]

    # --- internals ---

    async def _items(self, paper_id: uuid.UUID) -> builtins.list[PaperItem]:
        rows = await self.session.scalars(
            select(PaperItem).where(PaperItem.paper_id == paper_id).order_by(PaperItem.position)
        )
        return list(rows)

    async def _write_items(
        self, paper: Paper, items: Sequence[ItemIn], kept_question_ids: set[uuid.UUID]
    ) -> None:
        seen: set[uuid.UUID] = set()
        for item in items:
            if item.question_id in seen:
                raise AppError(409, "duplicate_item", "That Question is already in this Paper.")
            seen.add(item.question_id)
        await self._check_questions(seen - kept_question_ids)
        self.session.add_all(
            PaperItem(
                paper_id=paper.id,
                position=position,
                question_id=item.question_id,
                style=item.style,
                custom_style_name=_custom_name(item.style, item.custom_style_name),
            )
            for position, item in enumerate(items)
        )
        await self.session.flush()

    async def _check_questions(self, question_ids: set[uuid.UUID]) -> None:
        """Every id is a live Question of this Teacher: not deleted, not merged into another."""
        if not question_ids:
            return
        found = set(
            await self.session.scalars(
                select(Question.id).where(
                    Question.id.in_(question_ids),
                    Question.teacher_id == self.teacher_id,
                    Question.deleted_at.is_(None),
                    Question.merged_into_id.is_(None),
                )
            )
        )
        if found != question_ids:
            raise AppError(404, "not_found", "Question not found.")

    async def _saved(self, paper: Paper) -> Paper:
        await self.session.flush()
        await self.session.refresh(paper)
        return paper


type _StyleKey = tuple[uuid.UUID, AnswerStyle, str]


def _style_key(item: PaperItem | Answer) -> _StyleKey:
    return (item.question_id, item.style, item.custom_style_name or "")


async def _answers_by_style(
    session: AsyncSession, items: Sequence[PaperItem]
) -> dict[_StyleKey, Answer]:
    if not items:
        return {}
    rows = await session.scalars(
        select(Answer).where(Answer.question_id.in_({item.question_id for item in items}))
    )
    return {_style_key(answer): answer for answer in rows}


def _answer_for_item_join() -> ColumnElement[bool]:
    """`paper_item` → its Answer: same Question, style and Custom name (unique, §4)."""
    return and_(
        Answer.question_id == PaperItem.question_id,
        tuple_(Answer.style, func.coalesce(Answer.custom_style_name, ""))
        == tuple_(PaperItem.style, func.coalesce(PaperItem.custom_style_name, "")),
    )


def _title(title: str) -> str:
    title = title.strip()
    if not title:
        raise AppError(422, "validation_error", "title: Give the Paper a title.")
    return title


def _custom_name(style: AnswerStyle, custom_style_name: str | None) -> str | None:
    """Only a Custom style has a name, and it must have one (as for Answers)."""
    if style != AnswerStyle.custom:
        return None
    if not custom_style_name or not custom_style_name.strip():
        raise AppError(422, "validation_error", "A Custom style needs a name.")
    return custom_style_name.strip()

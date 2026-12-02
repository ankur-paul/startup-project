"""Papers: CRUD, reorder, the export check (T11), export and preview (T13). PLAN.md §9.

A Paper item names a Question and an Answer Style, never an Answer. The Answer is looked up by style
each time it's needed (`resolve_items`), so a Revoke after the item was added shows up in the export
check, the export and every Paper that uses that Answer (§4).
"""

import asyncio
import builtins
import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from sqlalchemy import ColumnElement, and_, case, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import verification
from app.bank.models import Answer, AnswerStyle, AnswerVersion, Question, VerificationStatus
from app.bank.verification import VerificationEventKind
from app.errors import AppError
from app.papers import docx_export, pdf
from app.papers.docx_export import ExportItem
from app.papers.models import Paper, PaperExport, PaperItem
from app.storage import file_url, storage_path

ExportFormat = Literal["docx", "pdf"]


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


@dataclass(frozen=True)
class ExportFiles:
    question_paper_url: str
    answer_key_url: str


@dataclass(frozen=True)
class Preview:
    question_paper_html: str
    answer_key_html: str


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

    async def export(
        self, paper_id: uuid.UUID, accept_unverified: bool, fmt: ExportFormat = "docx"
    ) -> ExportFiles:
        """Write the Question Paper and the Answer Key under `exports/` (§9 steps 1–6).

        `fmt` "pdf": the Word files are converted to PDF (T28) and only the PDFs are kept.

        If any item is in the export check (an Answer not Verified, or none in the chosen style)
        and `accept_unverified` is false: 409 `unverified_items`, nothing written. Otherwise each
        exported Unverified Answer becomes Used Unreviewed and a `paper_export` row records what
        went out, all in the caller's transaction. A missing Answer leaves just the Question in the
        Answer Key.
        """
        paper = await self.get(paper_id)
        resolved = await self.resolve_items(paper.id)
        flagged = sum(r.needs_check for r in resolved)
        if flagged and not accept_unverified:
            raise AppError(409, "unverified_items", _unverified_message(flagged))

        items, versions = await self._export_items(resolved)
        stem = f"{_slug(paper.title)}-{uuid.uuid4().hex[:8]}"
        names = {kind: f"{stem}-{kind.replace('_', '-')}.docx" for kind in docx_export.SUBTITLES}
        paths = {kind: storage_path("exports", name) for kind, name in names.items()}
        written = list(paths.values())
        try:
            for kind, path in paths.items():
                md = docx_export.build_markdown(items, kind)
                await asyncio.to_thread(docx_export.render_docx, md, path, paper.title, kind)
            if fmt == "pdf":
                written += [path.with_suffix(".pdf") for path in paths.values()]
                await asyncio.to_thread(pdf.convert_to_pdf, list(paths.values()))
                for path in paths.values():
                    path.unlink()
                names = {kind: Path(name).with_suffix(".pdf").name for kind, name in names.items()}
            await self._record_export(paper, resolved, versions, names)
        except BaseException:
            for path in written:
                path.unlink(missing_ok=True)
            raise
        return ExportFiles(
            question_paper_url=file_url("exports", names["questions"]),
            answer_key_url=file_url("exports", names["answer_key"]),
        )

    async def preview(self, paper_id: uuid.UUID) -> Preview:
        """The same two documents as HTML, image links left as `/files/uploads/…` URLs."""
        items, _ = await self._export_items(await self.resolve_items(paper_id))
        html = {
            kind: await asyncio.to_thread(
                docx_export.render_html,
                docx_export.build_markdown(items, kind, local_images=False),
            )
            for kind in docx_export.SUBTITLES
        }
        return Preview(question_paper_html=html["questions"], answer_key_html=html["answer_key"])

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

    async def _export_items(
        self, resolved: Sequence[ResolvedItem]
    ) -> tuple[builtins.list[ExportItem], dict[uuid.UUID, AnswerVersion]]:
        """The text to print for each item, and each Answer's current version by Answer id."""
        question_ids = {r.item.question_id for r in resolved}
        version_ids = {r.answer.current_version_id for r in resolved if r.answer} - {None}
        questions = {
            q.id: q
            for q in await self.session.scalars(
                select(Question).where(Question.id.in_(question_ids))
            )
        }
        versions = {
            v.answer_id: v
            for v in await self.session.scalars(
                select(AnswerVersion).where(AnswerVersion.id.in_(version_ids))
            )
        }
        items = [
            ExportItem(
                question_md=questions[r.item.question_id].body_md,
                style=r.item.style,
                custom_style_name=r.item.custom_style_name,
                answer_md=versions[r.answer.id].body_md
                if r.answer and r.answer.id in versions
                else None,
            )
            for r in resolved
        ]
        return items, versions

    async def _record_export(
        self,
        paper: Paper,
        resolved: Sequence[ResolvedItem],
        versions: dict[uuid.UUID, AnswerVersion],
        names: dict[str, str],
    ) -> None:
        """Mark exported Unverified Answers Used Unreviewed and write the `paper_export` row.

        `status` in each item is the status the Answer had when it went out.
        """
        exported = [r.answer for r in resolved if r.answer is not None and r.answer.id in versions]
        record = [
            {
                "answer_id": str(answer.id),
                "answer_version_id": str(versions[answer.id].id),
                "status": answer.status.value,
            }
            for answer in exported
        ]
        for answer in exported:
            if answer.status == VerificationStatus.unverified:
                await verification.apply(
                    self.session, answer, VerificationEventKind.export_unreviewed, None
                )
        self.session.add(
            PaperExport(
                paper_id=paper.id,
                question_paper_path=names["questions"],
                answer_key_path=names["answer_key"],
                items=record,
            )
        )
        await self.session.flush()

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


def _unverified_message(count: int) -> str:
    if count == 1:
        return "1 Question in this Paper doesn't have a Verified Answer yet."
    return f"{count} Questions in this Paper don't have a Verified Answer yet."


def _slug(title: str) -> str:
    """A file-name-safe version of the title: `Haloalkanes test` → `haloalkanes-test`."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-")
    return slug or "paper"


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

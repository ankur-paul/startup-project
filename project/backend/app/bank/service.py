"""The two ways into the Answer Bank (PLAN.md §3 "Main design rule", ADR 0001).

- `TeacherBank`: everything. Every write takes a `TeacherAction`, which only the authenticated HTTP
  dependency can issue.
- `AgentBank`: what the chat agent may do. It reads, saves Questions, proposes a Match for the
  Teacher to decide, adds or revises Unverified drafts and builds Papers. It has no method that
  can make an Answer Verified, and the agent's tools only ever get an `AgentBank`.

Both classes are thin: the writes are the module functions below, and every status change goes
through `verification.apply`, which needs a `TeacherAction` for any event the Teacher makes.
"""

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import hooks, search, verification
from app.bank.actions import TeacherAction
from app.bank.models import (
    Answer,
    AnswerStyle,
    AnswerVersion,
    DuplicateCandidate,
    DuplicateOrigin,
    DuplicateState,
    Question,
    QuestionLink,
    QuestionLinkKind,
    QuestionOrigin,
    SourceKind,
    VerificationStatus,
    VersionAuthor,
)
from app.bank.normalize import normalize
from app.bank.search import QuestionFilters
from app.bank.verification import VerificationEventKind as Kind
from app.errors import AppError
from app.papers.models import Paper, PaperExport
from app.papers.service import ItemIn, PaperService


class _Unset:
    def __repr__(self) -> str:
        return "UNSET"


UNSET: Final = _Unset()  # "leave this field as it is" in `update_tags`


class TeacherBank:
    def __init__(self, session: AsyncSession, teacher_id: uuid.UUID) -> None:
        self.session = session
        self.teacher_id = teacher_id

    # --- reading ---

    async def get_question(self, question_id: uuid.UUID) -> Question:
        return await _live_question(self.session, self.teacher_id, question_id)

    async def search(
        self, query: str, limit: int = 8, filters: QuestionFilters | None = None
    ) -> list[Question]:
        """Live Questions that pass `filters`, best match for `query` first (`search.search`)."""
        return await _search(self.session, self.teacher_id, query, limit, filters)

    async def list_questions(
        self, filters: QuestionFilters | None = None, limit: int | None = None, offset: int = 0
    ) -> list[Question]:
        """Live Questions that pass `filters`, newest first. `limit`/`offset` page them (A38);
        without `limit`, every one after `offset`.
        """
        query = (
            select(Question)
            .where(*search.matching(self.teacher_id, filters))
            .order_by(Question.created_at.desc(), Question.id.desc())
            .offset(offset)
        )
        if limit is not None:
            query = query.limit(limit)
        return list(await self.session.scalars(query))

    async def chapter_summaries(self) -> list[tuple[str | None, int, int]]:
        """`(chapter, question_count, to_check_count)` for every chapter of the live Questions:
        the Bank's chapter sections (A39). Sorted ignoring case, with no chapter (`None`) last.
        `to_check_count` counts Questions whose Bank row isn't Verified (`search.needs_attention`).
        """
        rows = await self.session.execute(
            select(
                Question.chapter,
                func.count(),
                func.count().filter(search.needs_attention()),
            )
            .where(*search.live(self.teacher_id))
            .group_by(Question.chapter)
        )
        summaries = [(chapter, int(count), int(to_check)) for chapter, count, to_check in rows]
        return sorted(
            summaries,
            key=lambda s: (s[0] is None, (s[0] or "").casefold(), s[0] or ""),
        )

    async def tags(self) -> tuple[list[str], list[str]]:
        """The distinct chapters and topics of live Questions, each sorted ignoring case: the
        Bank's filters."""
        live = search.live(self.teacher_id)
        chapters = await self.session.scalars(select(Question.chapter).where(*live).distinct())
        topics = await self.session.scalars(
            select(func.unnest(Question.topics)).where(*live).distinct()
        )
        return _sorted_tags(chapters), _sorted_tags(topics)

    async def versions(self, answer_id: uuid.UUID) -> list[AnswerVersion]:
        """Every version of an Answer, oldest first."""
        answer = await _answer(self.session, self.teacher_id, answer_id)
        rows = await self.session.scalars(
            select(AnswerVersion)
            .where(AnswerVersion.answer_id == answer.id)
            .order_by(AnswerVersion.version)
        )
        return list(rows)

    # --- Questions ---

    async def create_question(
        self,
        body_md: str,
        origin: QuestionOrigin,
        chapter: str | None = None,
        topics: Iterable[str] = (),
    ) -> Question:
        """For Import and seeding. It changes no Answer, so it needs no `TeacherAction`."""
        return await _create_question(
            self.session, self.teacher_id, body_md, origin, chapter, topics
        )

    async def update_tags(
        self,
        action: TeacherAction,
        question_id: uuid.UUID,
        chapter: str | None | _Unset = UNSET,
        topics: Iterable[str] | _Unset = UNSET,
    ) -> Question:
        """A field left `UNSET` stays as it is; `chapter=None` clears the chapter."""
        self._check(action)
        question = await _live_question(self.session, self.teacher_id, question_id)
        if not isinstance(chapter, _Unset):
            question.chapter = chapter
        if not isinstance(topics, _Unset):
            question.topics = list(topics)
        return await _saved(self.session, question)

    async def delete_question(self, action: TeacherAction, question_id: uuid.UUID) -> None:
        """Soft delete: the Question and its Answers stay in the database, hidden."""
        self._check(action)
        question = await _live_question(self.session, self.teacher_id, question_id)
        question.deleted_at = datetime.now(UTC)
        await self.session.flush()

    # --- Match decisions (T15) ---

    async def merge_question(
        self, action: TeacherAction | None, new_id: uuid.UUID, into_id: uuid.UUID
    ) -> Question:
        """Same: the new wording becomes an alias of the stored Question (`merged_into_id`).

        It's the same Question, so nothing is copied: an Answer of the new Question in a style the
        stored one lacks moves to it with its status; one in a style the stored one has stays on
        the merged Question, hidden. No Answer is created and no status changes (PLAN.md §5).

        `action=None` is the system actor of the automatic merge on Import, allowed only for an
        identical `normalized_text` (A13). Returns the stored Question.
        """
        if action is not None:
            self._check(action)
        if new_id == into_id:
            raise AppError(422, "validation_error", "A Question can't be merged into itself.")
        new = await _live_question(self.session, self.teacher_id, new_id)
        into = await _live_question(self.session, self.teacher_id, into_id)
        if action is None and new.normalized_text != into.normalized_text:
            raise AppError(403, "forbidden", "Only the Teacher can merge different wordings.")

        answers = await self.session.scalars(select(Answer).where(Answer.question_id == new.id))
        for answer in list(answers):
            if not await _answer_in_style(
                self.session, into.id, answer.style, answer.custom_style_name
            ):
                answer.question_id = into.id
                await self.session.flush()  # the next style check sees the move
        new.merged_into_id = into.id
        await _decide_candidates(self.session, new.id, into.id, DuplicateState.same)
        await self.session.flush()
        return await _saved(self.session, into)

    async def mark_different(
        self, action: TeacherAction, new_id: uuid.UUID, candidate_id: uuid.UUID
    ) -> Question:
        """Different: the candidate is decided `different` and the two become Similar Questions
        (`question_link(kind='similar')`). Returns the new Question.
        """
        self._check(action)
        if new_id == candidate_id:
            raise AppError(422, "validation_error", "A Question can't differ from itself.")
        new = await _live_question(self.session, self.teacher_id, new_id)
        candidate = await _live_question(self.session, self.teacher_id, candidate_id)
        await _decide_candidates(self.session, new.id, candidate.id, DuplicateState.different)
        linked = await self.session.scalar(
            select(QuestionLink.id).where(
                or_(
                    and_(
                        QuestionLink.question_id == new.id,
                        QuestionLink.other_question_id == candidate.id,
                    ),
                    and_(
                        QuestionLink.question_id == candidate.id,
                        QuestionLink.other_question_id == new.id,
                    ),
                )
            )
        )
        if linked is None:
            self.session.add(
                QuestionLink(
                    question_id=new.id,
                    other_question_id=candidate.id,
                    kind=QuestionLinkKind.similar,
                )
            )
        await self.session.flush()
        return new

    # --- Answers ---

    async def save_answer(
        self,
        action: TeacherAction,
        question_id: uuid.UUID,
        style: AnswerStyle,
        body_md: str,
        approve: bool,
        custom_style_name: str | None = None,
    ) -> Answer:
        """Creates the Teacher's Answer in a style, or adds a version if that style has one."""
        self._check(action)
        question = await _live_question(self.session, self.teacher_id, question_id)
        custom_style_name = _custom_name(style, custom_style_name)
        kind = Kind.save_and_approve if approve else Kind.save_unverified
        existing = await _answer_in_style(self.session, question.id, style, custom_style_name)
        if existing is not None:
            return await _add_version(
                self.session, existing, body_md, VersionAuthor.teacher, None, kind, action
            )
        return await _create_answer(
            self.session,
            teacher_id=self.teacher_id,
            question_id=question.id,
            style=style,
            custom_style_name=custom_style_name,
            source=SourceKind.teacher,
            body_md=body_md,
            author=VersionAuthor.teacher,
            web_sources=None,
            derived_from_answer_id=None,
            kind=kind,
            actor=action,
        )

    async def import_answer(
        self,
        action: TeacherAction | None,
        question_id: uuid.UUID,
        style: AnswerStyle,
        body_md: str,
        custom_style_name: str | None = None,
    ) -> Answer:
        """An Answer read from an imported file (`source='import'`). With the Teacher's action from
        `checked_import_action` it's Verified; with None, Unverified (PLAN.md §5, A23).
        409 `answer_exists` when the Question already has an Answer in that style.
        """
        if action is not None:
            self._check(action)
        question = await _live_question(self.session, self.teacher_id, question_id)
        custom_style_name = _custom_name(style, custom_style_name)
        if await _answer_in_style(self.session, question.id, style, custom_style_name):
            raise AppError(
                409, "answer_exists", "This Question already has an Answer in that style."
            )
        return await _create_answer(
            self.session,
            teacher_id=self.teacher_id,
            question_id=question.id,
            style=style,
            custom_style_name=custom_style_name,
            source=SourceKind.import_,
            body_md=body_md,
            author=VersionAuthor.import_,
            web_sources=None,
            derived_from_answer_id=None,
            kind=Kind.import_checked if action is not None else Kind.import_unchecked,
            actor=action,
        )

    async def edit_answer(
        self, action: TeacherAction, answer_id: uuid.UUID, body_md: str, approve: bool
    ) -> Answer:
        """Edit + Save & Approve (`approve=True`) or Save as Unverified; always a new version."""
        self._check(action)
        answer = await _answer(self.session, self.teacher_id, answer_id)
        kind = Kind.save_and_approve if approve else Kind.save_unverified
        return await _add_version(
            self.session, answer, body_md, VersionAuthor.teacher, None, kind, action
        )

    async def delete_answer(self, action: TeacherAction, answer_id: uuid.UUID) -> None:
        """Delete an Answer for good, with its versions and verification events (A34).

        Refused (409 `answer_exported`) once it went out in an exported Paper, or is Used
        Unreviewed: `paper_export` must keep pointing at what students got. A Paper item in its
        style then shows as missing, and a Derived Answer of it keeps its text but loses the link.
        """
        self._check(action)
        answer = await _answer(self.session, self.teacher_id, answer_id)
        if answer.status == VerificationStatus.used_unreviewed or await _exported(
            self.session, answer.id
        ):
            raise AppError(
                409,
                "answer_exported",
                "This Answer went out in an exported Paper, so it's kept as a record of what "
                "students got. Edit it or Revoke it instead.",
            )
        await self.session.execute(
            update(Answer)
            .where(Answer.derived_from_answer_id == answer.id)
            .values(derived_from_answer_id=None)
            .execution_options(synchronize_session="fetch")
        )
        await self.session.delete(answer)  # versions and events go with it (ON DELETE CASCADE)
        await self.session.flush()

    async def approve(self, action: TeacherAction, answer_id: uuid.UUID) -> Answer:
        return await self._change_status(action, answer_id, Kind.approve)

    async def revoke(self, action: TeacherAction, answer_id: uuid.UUID) -> Answer:
        return await self._change_status(action, answer_id, Kind.revoke)

    async def undo_approve(self, action: TeacherAction, answer_id: uuid.UUID) -> Answer:
        """Undo an Approve made in the last `UNDO_WINDOW_SECONDS` (A4), else 409 `undo_expired`."""
        return await self._change_status(action, answer_id, Kind.undo)

    async def _change_status(
        self, action: TeacherAction, answer_id: uuid.UUID, kind: Kind
    ) -> Answer:
        self._check(action)
        answer = await _answer(self.session, self.teacher_id, answer_id)
        await verification.apply(self.session, answer, kind, action)
        return await _saved(self.session, answer)

    def _check(self, action: TeacherAction) -> None:
        if not isinstance(action, TeacherAction) or action.teacher_id != self.teacher_id:
            raise AppError(403, "forbidden", "You can't do that.")


class AgentBank:
    """The agent's view of the bank. Every Answer it writes is a draft; none can be Verified."""

    def __init__(self, session: AsyncSession, teacher_id: uuid.UUID) -> None:
        self.session = session
        self.teacher_id = teacher_id

    async def get_question(self, question_id: uuid.UUID) -> Question:
        return await _live_question(self.session, self.teacher_id, question_id)

    async def search(self, query: str, limit: int = 8) -> list[Question]:
        """The bank's best candidates for `query`, best first. Ranking only: deciding Match vs
        Similar Question is the agent's job, and the Teacher's to confirm.
        """
        return await _search(self.session, self.teacher_id, query, limit, None)

    async def save_question(
        self, body_md: str, chapter: str | None = None, topics: Iterable[str] = ()
    ) -> Question:
        return await _create_question(
            self.session, self.teacher_id, body_md, QuestionOrigin.chat, chapter, topics
        )

    async def propose_match(
        self, new_id: uuid.UUID, candidate_id: uuid.UUID
    ) -> tuple[DuplicateCandidate, Question]:
        """A pending chat `duplicate_candidate` for the Teacher to decide (T20). Decides nothing:
        only the Teacher's Same merges. Proposing the same pair again returns the pending one.
        Returns it with the candidate Question.
        """
        if new_id == candidate_id:
            raise AppError(422, "validation_error", "A Question can't match itself.")
        new = await _live_question(self.session, self.teacher_id, new_id)
        candidate = await _live_question(self.session, self.teacher_id, candidate_id)
        pending = await self.session.scalar(
            select(DuplicateCandidate).where(
                DuplicateCandidate.new_question_id == new.id,
                DuplicateCandidate.candidate_question_id == candidate.id,
                DuplicateCandidate.state == DuplicateState.pending,
            )
        )
        if pending is None:
            pending = DuplicateCandidate(
                teacher_id=self.teacher_id,
                new_question_id=new.id,
                candidate_question_id=candidate.id,
                origin=DuplicateOrigin.chat,
                state=DuplicateState.pending,
            )
            self.session.add(pending)
            await self.session.flush()
        return pending, candidate

    async def add_draft_answer(
        self,
        question_id: uuid.UUID,
        style: AnswerStyle,
        body_md: str,
        source: SourceKind,
        web_sources: Sequence[dict[str, str]] | None = None,
        derived_from_answer_id: uuid.UUID | None = None,
        custom_style_name: str | None = None,
    ) -> Answer:
        """A new Unverified Answer, even when it copies a Verified one word for word (a Derived
        Answer). 409 `answer_exists` when the Question already has an Answer in that style.
        """
        source = SourceKind(source)
        if source not in (SourceKind.ai, SourceKind.web):
            raise AppError(422, "validation_error", "A draft's source is ai or web.")
        question = await _live_question(self.session, self.teacher_id, question_id)
        custom_style_name = _custom_name(style, custom_style_name)
        if await _answer_in_style(self.session, question.id, style, custom_style_name):
            raise AppError(
                409, "answer_exists", "This Question already has an Answer in that style."
            )
        if derived_from_answer_id is not None:
            await _answer(self.session, self.teacher_id, derived_from_answer_id)
        return await _create_answer(
            self.session,
            teacher_id=self.teacher_id,
            question_id=question.id,
            style=style,
            custom_style_name=custom_style_name,
            source=source,
            body_md=body_md,
            author=VersionAuthor.ai,
            web_sources=web_sources,
            derived_from_answer_id=derived_from_answer_id,
            kind=Kind.ai_draft,
            actor=None,
        )

    async def revise_draft_answer(
        self,
        answer_id: uuid.UUID,
        body_md: str,
        web_sources: Sequence[dict[str, str]] | None = None,
    ) -> Answer:
        """A new version of an Unverified draft. A Verified or Used Unreviewed Answer is the
        Teacher's to edit (A2): 409 `not_unverified`.
        """
        answer = await _answer(self.session, self.teacher_id, answer_id)
        if answer.status != VerificationStatus.unverified:
            raise AppError(
                409,
                "not_unverified",
                "Only an Unverified Answer can be revised by the assistant. Use Edit to change it.",
            )
        return await _add_version(
            self.session, answer, body_md, VersionAuthor.ai, web_sources, Kind.agent_revise, None
        )

    async def build_paper(self, title: str, items: Iterable[ItemIn]) -> Paper:
        """A new Paper with `items` in order. An item names a Question and a style, never an
        Answer, so building one changes no Answer: an Unverified Answer becomes Used Unreviewed only
        when the Teacher exports the Paper.

        In a savepoint: a refused item (repeated, or not in the bank) must not leave an empty Paper
        behind, since the chat turn commits after the tool returns the error.
        """
        async with self.session.begin_nested():
            return await PaperService(self.session, self.teacher_id).create(title, items)


# --- writes shared by both interfaces ---


async def _live_question(
    session: AsyncSession, teacher_id: uuid.UUID, question_id: uuid.UUID
) -> Question:
    question = await session.scalar(
        select(Question).where(Question.id == question_id, *search.live(teacher_id))
    )
    if question is None:
        raise AppError(404, "not_found", "Question not found.")
    return question


async def _search(
    session: AsyncSession,
    teacher_id: uuid.UUID,
    query: str,
    limit: int,
    filters: QuestionFilters | None,
) -> list[Question]:
    candidates = await search.search(session, teacher_id, query, limit, filters)
    ids = [c.question_id for c in candidates]
    rows = {q.id: q for q in await session.scalars(select(Question).where(Question.id.in_(ids)))}
    return [rows[i] for i in ids]


async def _answer(session: AsyncSession, teacher_id: uuid.UUID, answer_id: uuid.UUID) -> Answer:
    answer = await session.scalar(
        select(Answer).where(Answer.id == answer_id, Answer.teacher_id == teacher_id)
    )
    if answer is None:
        raise AppError(404, "not_found", "Answer not found.")
    return answer


def _sorted_tags(tags: Iterable[str | None]) -> list[str]:
    return sorted({t for t in tags if t and t.strip()}, key=lambda t: (t.casefold(), t))


async def _exported(session: AsyncSession, answer_id: uuid.UUID) -> bool:
    """Whether any `paper_export` lists this Answer as sent out."""
    found = await session.scalar(
        select(PaperExport.id)
        .where(PaperExport.items.contains([{"answer_id": str(answer_id)}]))
        .limit(1)
    )
    return found is not None


async def _answer_in_style(
    session: AsyncSession,
    question_id: uuid.UUID,
    style: AnswerStyle,
    custom_style_name: str | None,
) -> Answer | None:
    name_matches = (
        Answer.custom_style_name.is_(None)
        if custom_style_name is None
        else Answer.custom_style_name == custom_style_name
    )
    return await session.scalar(
        select(Answer).where(Answer.question_id == question_id, Answer.style == style, name_matches)
    )


async def _decide_candidates(
    session: AsyncSession, new_id: uuid.UUID, candidate_id: uuid.UUID, state: DuplicateState
) -> None:
    """Every pending `duplicate_candidate` for this pair, either way round, gets the decision."""
    await session.execute(
        update(DuplicateCandidate)
        .where(
            DuplicateCandidate.state == DuplicateState.pending,
            or_(
                and_(
                    DuplicateCandidate.new_question_id == new_id,
                    DuplicateCandidate.candidate_question_id == candidate_id,
                ),
                and_(
                    DuplicateCandidate.new_question_id == candidate_id,
                    DuplicateCandidate.candidate_question_id == new_id,
                ),
            ),
        )
        .values(state=state)
        .execution_options(synchronize_session="fetch")
    )


def _custom_name(style: AnswerStyle, custom_style_name: str | None) -> str | None:
    """Only a Custom style has a name, and it must have one."""
    if style != AnswerStyle.custom:
        return None
    if not custom_style_name or not custom_style_name.strip():
        raise AppError(422, "validation_error", "A Custom style needs a name.")
    return custom_style_name.strip()


async def _create_question(
    session: AsyncSession,
    teacher_id: uuid.UUID,
    body_md: str,
    origin: QuestionOrigin,
    chapter: str | None,
    topics: Iterable[str],
) -> Question:
    question = Question(
        teacher_id=teacher_id,
        body_md=body_md,
        normalized_text=normalize(body_md),
        chapter=chapter,
        topics=list(topics),
        origin=origin,
        # Set here: an Import adds many in one transaction, and now() doesn't move inside one.
        created_at=datetime.now(UTC),
    )
    session.add(question)
    await _saved(session, question)
    await hooks.on_question_saved(session, question.id)
    return question


async def _create_answer(
    session: AsyncSession,
    *,
    teacher_id: uuid.UUID,
    question_id: uuid.UUID,
    style: AnswerStyle,
    custom_style_name: str | None,
    source: SourceKind,
    body_md: str,
    author: VersionAuthor,
    web_sources: Sequence[dict[str, str]] | None,
    derived_from_answer_id: uuid.UUID | None,
    kind: Kind,
    actor: TeacherAction | None,
) -> Answer:
    answer = Answer(
        id=uuid.uuid4(),
        teacher_id=teacher_id,
        question_id=question_id,
        style=style,
        custom_style_name=custom_style_name,
        source=source,
        derived_from_answer_id=derived_from_answer_id,
    )
    version = AnswerVersion(
        id=uuid.uuid4(),
        answer_id=answer.id,
        version=1,
        body_md=body_md,
        author=author,
        web_sources=list(web_sources or []),
    )
    # The status comes only from `apply`; it refuses before anything is added to the session.
    await verification.apply(session, answer, kind, actor, version)
    # One flush inserts answer, answer_version, verification_event in foreign-key order; then the
    # answer gets its current version (the two tables point at each other).
    session.add_all([answer, version])
    await session.flush()
    answer.current_version_id = version.id
    return await _saved(session, answer)


async def _add_version(
    session: AsyncSession,
    answer: Answer,
    body_md: str,
    author: VersionAuthor,
    web_sources: Sequence[dict[str, str]] | None,
    kind: Kind,
    actor: TeacherAction | None,
) -> Answer:
    """Append-only: a body change is a new version row and `current_version_id` moves to it."""
    latest = await session.scalar(
        select(func.max(AnswerVersion.version)).where(AnswerVersion.answer_id == answer.id)
    )
    version = AnswerVersion(
        id=uuid.uuid4(),
        answer_id=answer.id,
        version=(latest or 0) + 1,
        body_md=body_md,
        author=author,
        web_sources=list(web_sources or []),
    )
    await verification.apply(session, answer, kind, actor, version)
    session.add(version)
    await session.flush()
    answer.current_version_id = version.id
    return await _saved(session, answer)


async def _saved[T](session: AsyncSession, row: T) -> T:
    """Flush, then reload server-set columns (`created_at`, `updated_at`) for async readers."""
    await session.flush()
    await session.refresh(row)
    return row

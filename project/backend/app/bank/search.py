"""Bank search: ranked candidates for one query (PLAN.md §7). T09; the vector leg is T10.

Each leg ranks the live Questions that pass the filters; reciprocal rank fusion combines the legs.
- keyword: full-text search on `search_tsv` (the `simple` config, so chemical names aren't stemmed)
- trigram: `word_similarity` of the normalised query against `normalized_text` (A22)
- vector: meaning search on `embedding` (T10)

Search ranks; it never decides Match vs Similar Question. The agent does, and the Teacher confirms.
"""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import embedder
from app.bank.models import Answer, AnswerStyle, Question, VerificationStatus
from app.bank.normalize import normalize

RRF_K = 60
LEG_DEPTH = 50  # rows each leg ranks before fusion
WORD_SIMILARITY_THRESHOLD = 0.6  # A22: pg_trgm's default


NO_ANSWER = "none"  # the `status` filter for Questions with no Answer ("Needs an answer")

type StatusFilter = VerificationStatus | Literal["none"]


@dataclass(frozen=True)
class QuestionFilters:
    """Bank list filters (`GET /questions`). `status` and `style` match Questions with such an
    Answer; given both, the same Answer must have that style and that status. `status="none"`
    matches Questions with no Answer, or with none in `style` when that's given.
    """

    status: StatusFilter | None = None
    chapter: str | None = None
    topic: str | None = None
    style: AnswerStyle | None = None
    # Only Questions with no chapter: the Bank's "No chapter" section (A42).
    no_chapter: bool = False


@dataclass(frozen=True)
class Candidate:
    question_id: uuid.UUID
    score: float
    legs: dict[str, int] = field(default_factory=dict)  # leg name → 1-based rank in that leg


def live(teacher_id: uuid.UUID) -> tuple[Any, ...]:
    """A Question this Teacher can see: not deleted, not merged into another."""
    return (
        Question.teacher_id == teacher_id,
        Question.deleted_at.is_(None),
        Question.merged_into_id.is_(None),
    )


def matching(teacher_id: uuid.UUID, filters: QuestionFilters | None) -> list[Any]:
    """Where-clauses for the live Questions that pass `filters`."""
    filters = filters or QuestionFilters()
    conditions = list(live(teacher_id))
    if filters.chapter is not None:
        conditions.append(Question.chapter == filters.chapter)
    if filters.no_chapter:
        conditions.append(Question.chapter.is_(None))
    if filters.topic is not None:
        conditions.append(Question.topics.any_() == filters.topic)
    if filters.status == NO_ANSWER:
        conditions.append(~has_answer(style=filters.style))
    elif filters.status is not None or filters.style is not None:
        statuses = None if filters.status is None else [filters.status]
        conditions.append(has_answer(statuses=statuses, style=filters.style))
    return conditions


def has_answer(
    *, statuses: Sequence[VerificationStatus] | None = None, style: AnswerStyle | None = None
) -> Any:
    """The Question has an Answer with one of `statuses` (any, if None), in `style` (any, if None).
    Negate it for "Needs an answer".
    """
    answer = exists().where(Answer.question_id == Question.id)
    if statuses is not None:
        answer = answer.where(Answer.status.in_(statuses))
    if style is not None:
        answer = answer.where(Answer.style == style)
    return answer


def needs_attention() -> Any:
    """The Question's Bank row status (A36) isn't Verified: it has no Answer, or an Answer that is
    Unverified or Used Unreviewed. `ChapterSummary.to_check_count` counts these (A39).
    """
    return or_(
        ~has_answer(),
        has_answer(statuses=[VerificationStatus.unverified, VerificationStatus.used_unreviewed]),
    )


async def search(
    session: AsyncSession,
    teacher_id: uuid.UUID,
    query: str,
    limit: int = 8,
    filters: QuestionFilters | None = None,
) -> list[Candidate]:
    """The top `limit` live Questions for `query`, best first. A blank query finds nothing."""
    if not query.strip():
        return []
    conditions = matching(teacher_id, filters)
    depth = max(limit, LEG_DEPTH)
    legs = {
        "keyword": await keyword_leg(session, conditions, query, depth),
        "trigram": await trigram_leg(session, conditions, query, depth),
        "vector": await vector_leg(session, conditions, query, depth),
    }
    return fuse(legs, limit)


def fuse(legs: Mapping[str, Sequence[uuid.UUID]], limit: int) -> list[Candidate]:
    """Reciprocal rank fusion: each leg adds `1 / (RRF_K + rank)`. Ties keep first-seen order."""
    scores: dict[uuid.UUID, float] = defaultdict(float)
    ranks: dict[uuid.UUID, dict[str, int]] = defaultdict(dict)
    for name, ids in legs.items():
        for rank, question_id in enumerate(ids, start=1):
            scores[question_id] += 1 / (RRF_K + rank)
            ranks[question_id][name] = rank
    best = sorted(scores, key=lambda q: scores[q], reverse=True)[:limit]
    return [Candidate(q, scores[q], ranks[q]) for q in best]


async def keyword_leg(
    session: AsyncSession, conditions: Sequence[Any], query: str, depth: int
) -> list[uuid.UUID]:
    tsquery = func.websearch_to_tsquery("simple", query)
    rank = func.ts_rank_cd(Question.search_tsv, tsquery)
    rows = await session.scalars(
        select(Question.id)
        .where(*conditions, Question.search_tsv.op("@@")(tsquery))
        .order_by(rank.desc(), Question.created_at.desc(), Question.id)
        .limit(depth)
    )
    return list(rows)


async def trigram_leg(
    session: AsyncSession, conditions: Sequence[Any], query: str, depth: int
) -> list[uuid.UUID]:
    """Fuzzy and formula matches: `t-butyl bromide` finds `tert-butyl bromide` (A22)."""
    normalized = normalize(query)
    if not normalized:
        return []
    # `%>` is `word_similarity(right, left) >= threshold` and can use the GIN trigram index.
    # The threshold is a setting; `true` scopes it to this transaction.
    await session.execute(
        select(
            func.set_config(
                "pg_trgm.word_similarity_threshold", str(WORD_SIMILARITY_THRESHOLD), True
            )
        )
    )
    score = func.word_similarity(normalized, Question.normalized_text)
    rows = await session.scalars(
        select(Question.id)
        .where(*conditions, Question.normalized_text.op("%>")(normalized))
        .order_by(score.desc(), Question.created_at.desc(), Question.id)
        .limit(depth)
    )
    return list(rows)


async def vector_leg(
    session: AsyncSession, conditions: Sequence[Any], query: str, depth: int
) -> list[uuid.UUID]:
    """Meaning search: cosine distance on `embedding`, among Questions embedded by the current
    model (vectors from another model aren't comparable). The query is embedded here, in the
    calling process.
    """
    model = embedder.get_embedder()
    [vector] = await model.embed([query])
    distance = Question.embedding.cosine_distance(vector)
    rows = await session.scalars(
        select(Question.id)
        .where(*conditions, Question.embedding_model == model.name)
        .order_by(distance, Question.created_at.desc(), Question.id)
        .limit(depth)
    )
    return list(rows)


async def trigram_similarity(
    session: AsyncSession, a_question_id: uuid.UUID, normalized_text: str
) -> float:
    """Whole-text `similarity` of a Question's `normalized_text` and another text, for the
    near-duplicate check (A13; T15).
    """
    return float(
        await session.scalar(
            select(func.similarity(Question.normalized_text, normalized_text)).where(
                Question.id == a_question_id
            )
        )
        or 0.0
    )

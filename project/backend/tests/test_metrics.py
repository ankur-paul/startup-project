"""`GET /admin/metrics` on a small hand-made history (T25).

Everything happens in March 2026, so rows other tests create (dated now) never land in the weeks,
days or ids checked here. Times are written in IST, the metrics' clock (A19).
"""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.models import Conversation, LlmCall, Message, MessageRole
from app.bank.models import (
    Answer,
    AnswerStyle,
    AnswerVersion,
    Question,
    QuestionOrigin,
    SourceKind,
    Teacher,
    VerificationActor,
    VerificationEvent,
    VerificationMethod,
    VerificationStatus,
    VersionAuthor,
)
from app.config import get_settings
from app.papers.models import Paper, PaperExport

IST = ZoneInfo("Asia/Kolkata")
UTC = ZoneInfo("UTC")
TOKEN = "test-admin-token"
WEEK1, WEEK2 = "2026-03-02", "2026-03-09"  # Mondays

V = VerificationStatus


def ist(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, day, hour, minute, tzinfo=IST)


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(s, "PRICE_INPUT_PER_MTOK", 4.0)
    monkeypatch.setattr(s, "PRICE_OUTPUT_PER_MTOK", 20.0)
    monkeypatch.setattr(s, "PRICE_CACHE_READ_PER_MTOK", 0.2)


class History:
    def __init__(self, session: AsyncSession, teacher: Teacher) -> None:
        self.session = session
        self.teacher = teacher

    async def add(self, *rows: Any) -> None:
        self.session.add_all(rows)
        await self.session.flush()

    async def answer(
        self, created_at: datetime, source: SourceKind, status: VerificationStatus = V.verified
    ) -> Answer:
        question = Question(
            teacher_id=self.teacher.id,
            body_md="Q",
            normalized_text="q",
            origin=QuestionOrigin.chat,
            created_at=created_at,
        )
        await self.add(question)
        answer = Answer(
            teacher_id=self.teacher.id,
            question_id=question.id,
            style=AnswerStyle.short,
            status=status,
            source=source,
            created_at=created_at,
        )
        await self.add(answer)
        return answer

    async def version(
        self, answer: Answer, number: int, body: str, author: VersionAuthor, at: datetime
    ) -> AnswerVersion:
        version = AnswerVersion(
            answer_id=answer.id, version=number, body_md=body, author=author, created_at=at
        )
        await self.add(version)
        return version

    async def event(
        self,
        answer: Answer,
        version: AnswerVersion,
        to: VerificationStatus,
        method: VerificationMethod,
        at: datetime,
    ) -> None:
        await self.add(
            VerificationEvent(
                answer_id=answer.id,
                to_status=to,
                method=method,
                actor=VerificationActor.teacher,
                answer_version_id=version.id,
                created_at=at,
            )
        )

    async def export(self, paper: Paper, at: datetime, items: list[tuple[Answer, V]]) -> None:
        await self.add(
            PaperExport(
                paper_id=paper.id,
                question_paper_path="q.docx",
                answer_key_path="a.docx",
                items=[
                    {"answer_id": str(a.id), "answer_version_id": None, "status": s.value}
                    for a, s in items
                ],
                created_at=at,
            )
        )


@pytest.fixture
async def history(db_session: AsyncSession, teacher: Teacher) -> dict[str, Any]:
    h = History(db_session, teacher)
    teacher_src, ai, web = SourceKind.teacher, SourceKind.ai, SourceKind.web

    # --- Papers and exports (reuse, build time, export days) ---
    old_verified = await h.answer(ist(1, 9) - timedelta(days=10), teacher_src)
    old_unreviewed = await h.answer(ist(1, 9) - timedelta(days=10), teacher_src, V.used_unreviewed)
    paper1 = Paper(teacher_id=teacher.id, title="Haloalkanes", created_at=ist(3, 10))
    await h.add(paper1)
    # Drafted while building paper1: Verified at export, but not reuse.
    new_verified = await h.answer(ist(3, 10, 30), ai)
    await h.export(
        paper1,
        ist(3, 10, 45),
        [
            (old_verified, V.verified),
            (old_unreviewed, V.used_unreviewed),
            (new_verified, V.verified),
        ],
    )
    # Re-exported the next day after approving old_unreviewed: same week, counted once (A21).
    await h.export(
        paper1,
        ist(4, 9),
        [(old_verified, V.verified), (old_unreviewed, V.verified), (new_verified, V.verified)],
    )
    # Sunday night in UTC, Monday 00:30 in IST: week 2 (A19).
    paper2 = Paper(
        teacher_id=teacher.id, title="Alcohols", created_at=datetime(2026, 3, 8, 18, tzinfo=UTC)
    )
    await h.add(paper2)
    await h.export(paper2, datetime(2026, 3, 8, 19, tzinfo=UTC), [(old_verified, V.verified)])
    never_exported = Paper(teacher_id=teacher.id, title="Draft", created_at=ist(5, 9))
    await h.add(never_exported)

    # --- chat (chat days) ---
    conversation = Conversation(teacher_id=teacher.id, created_at=ist(2, 20))
    await h.add(conversation)
    await h.add(
        Message(
            conversation_id=conversation.id,
            role=MessageRole.user,
            content=[],
            seq=1,
            created_at=ist(2, 20),
        ),
        Message(
            conversation_id=conversation.id,
            role=MessageRole.user,
            content=[],
            seq=2,
            created_at=ist(3, 11),
        ),
        # The assistant answering doesn't make a day active.
        Message(
            conversation_id=conversation.id,
            role=MessageRole.assistant,
            content=[],
            seq=3,
            created_at=ist(6, 9),
        ),
    )

    # --- edits before approve ---
    edited = await h.answer(ist(10, 9), ai)
    e1 = await h.version(edited, 1, "Hello world", VersionAuthor.ai, ist(10, 9))
    e2 = await h.version(edited, 2, "Hello, world!", VersionAuthor.teacher, ist(10, 10))
    e3 = await h.version(edited, 3, "Something else entirely", VersionAuthor.teacher, ist(10, 12))
    await h.event(edited, e1, V.unverified, VerificationMethod.ai_draft, ist(10, 9))
    await h.event(edited, e2, V.verified, VerificationMethod.save_and_approve, ist(10, 10))
    await h.event(edited, e2, V.unverified, VerificationMethod.revoke, ist(10, 11))
    # Approved again later: the first approval is the one measured.
    await h.event(edited, e3, V.verified, VerificationMethod.save_and_approve, ist(10, 12))

    # Only differs after character 255, which levenshtein() doesn't see.
    long_web = await h.answer(ist(10, 9), web)
    await h.version(long_web, 1, "a" * 300, VersionAuthor.ai, ist(10, 9))
    w2 = await h.version(long_web, 2, "a" * 300 + "b", VersionAuthor.teacher, ist(10, 10))
    await h.event(long_web, w2, V.verified, VerificationMethod.save_and_approve, ist(10, 10))

    # Not counted: a Teacher-written Answer, and an AI Answer never approved.
    teacher_written = await h.answer(ist(10, 9), teacher_src)
    t1 = await h.version(teacher_written, 1, "x", VersionAuthor.teacher, ist(10, 9))
    await h.event(teacher_written, t1, V.verified, VerificationMethod.save_and_approve, ist(10, 9))
    unapproved = await h.answer(ist(10, 9), ai, V.unverified)
    u1 = await h.version(unapproved, 1, "draft", VersionAuthor.ai, ist(10, 9))
    await h.event(unapproved, u1, V.unverified, VerificationMethod.ai_draft, ist(10, 9))

    # --- cost: both calls are on 3 March in IST ---
    await h.add(
        LlmCall(
            purpose="chat",
            model="claude-opus-5-5",
            input_tokens=1_000_000,
            output_tokens=100_000,
            cache_read_input_tokens=2_000_000,
            cache_creation_input_tokens=400_000,
            duration_ms=1000,
            created_at=ist(3, 15),
        ),
        LlmCall(
            purpose="tagging",
            model="claude-opus-5-5",
            input_tokens=500_000,
            duration_ms=1000,
            created_at=datetime(2026, 3, 2, 20, tzinfo=UTC),  # 01:30 on 3 March in IST
        ),
    )

    return {
        "paper1": paper1,
        "paper2": paper2,
        "never_exported": never_exported,
        "answers": [edited, long_web, teacher_written, unapproved],
        "edited": (edited, e1, e2),
        "long_web": (long_web, w2),
    }


async def get_metrics(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get("/admin/metrics", headers={"X-Admin-Token": TOKEN})
    assert response.status_code == 200, response.text
    return response.json()


def by(rows: list[dict[str, Any]], key: str) -> dict[Any, dict[str, Any]]:
    return {row[key]: row for row in rows}


async def test_reuse_weekly(client: httpx.AsyncClient, history: dict[str, Any]) -> None:
    weeks = by((await get_metrics(client))["reuseWeekly"], "week")
    assert weeks[WEEK1] == {
        "week": WEEK1,
        "exportedAnswers": 3,
        "reusedAnswers": 2,
        "reuseShare": 0.667,
    }
    assert weeks[WEEK2] == {
        "week": WEEK2,
        "exportedAnswers": 1,
        "reusedAnswers": 1,
        "reuseShare": 1.0,
    }
    assert "2026-02-23" not in weeks  # the UTC week of paper2's export


async def test_paper_build_time(client: httpx.AsyncClient, history: dict[str, Any]) -> None:
    papers = by((await get_metrics(client))["paperBuildTime"], "paperId")
    assert papers[str(history["paper1"].id)]["buildMinutes"] == 45.0
    assert papers[str(history["paper1"].id)]["title"] == "Haloalkanes"
    assert papers[str(history["paper2"].id)]["buildMinutes"] == 60.0
    assert str(history["never_exported"].id) not in papers


async def test_edits_before_approve(client: httpx.AsyncClient, history: dict[str, Any]) -> None:
    answers = by((await get_metrics(client))["editsBeforeApprove"], "answerId")
    edited, e1, e2 = history["edited"]
    long_web, w2 = history["long_web"]
    assert {str(a.id) for a in history["answers"]} & answers.keys() == {
        str(edited.id),
        str(long_web.id),
    }

    row = answers[str(edited.id)]
    assert row["source"] == "ai"
    assert row["firstAiVersionId"] == str(e1.id)
    assert row["approvedVersionId"] == str(e2.id)
    assert row["editDistance"] == 2  # "Hello world" -> "Hello, world!"

    row = answers[str(long_web.id)]
    assert row["source"] == "web"
    assert row["approvedVersionId"] == str(w2.id)
    assert row["editDistance"] == 0


async def test_active_days_weekly(client: httpx.AsyncClient, history: dict[str, Any]) -> None:
    weeks = by((await get_metrics(client))["activeDaysWeekly"], "week")
    # Chat on 2 and 3 March, exports on 3 and 4 March.
    assert weeks[WEEK1] == {"week": WEEK1, "activeDays": 3, "chatDays": 2, "exportDays": 2}
    assert weeks[WEEK2] == {"week": WEEK2, "activeDays": 1, "chatDays": 0, "exportDays": 1}


async def test_cost_daily(client: httpx.AsyncClient, history: dict[str, Any]) -> None:
    days = by((await get_metrics(client))["costDaily"], "day")
    assert "2026-03-02" not in days
    assert days["2026-03-03"] == {
        "day": "2026-03-03",
        "calls": 2,
        "inputTokens": 1_500_000,
        "outputTokens": 100_000,
        "cacheReadInputTokens": 2_000_000,
        "cacheCreationInputTokens": 400_000,
        # 1.5 × 4 + 0.1 × 20 + 2 × 0.2 + 0.4 × 4 × 1.25
        "costUsd": 10.4,
    }


async def test_empty_history_returns_every_metric(client: httpx.AsyncClient) -> None:
    body = await get_metrics(client)
    assert set(body) == {
        "reuseWeekly",
        "paperBuildTime",
        "editsBeforeApprove",
        "activeDaysWeekly",
        "costDaily",
    }


@pytest.mark.parametrize("headers", [{}, {"X-Admin-Token": "wrong"}, {"X-Admin-Token": ""}])
async def test_bad_token_is_401(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    response = await client.get("/admin/metrics", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "bad_admin_token"


async def test_no_admin_token_setting_lets_nobody_in(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ADMIN_TOKEN", None)
    response = await client.get("/admin/metrics", headers={"X-Admin-Token": TOKEN})
    assert response.status_code == 401


async def test_teacher_session_is_not_enough(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.get("/admin/metrics")
    assert response.status_code == 401

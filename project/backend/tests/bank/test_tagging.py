"""Background chapter and topic tags (T17)."""

import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.models import LlmCall
from app.bank import tagging
from app.bank.models import Question, QuestionOrigin
from app.bank.search import QuestionFilters
from app.bank.tag_jobs import tag_question
from app.jobs.models import Job, JobState
from app.jobs.registry import load_handlers
from app.worker import run_once
from tests.fixtures.llm import reply, text

MANUAL = QuestionOrigin.manual
SN1 = "Why does tert-butyl bromide undergo SN1 hydrolysis faster than ethyl bromide?"


def tags_reply(chapter: str, topics: list[str]) -> dict:
    return reply(text(json.dumps({"chapter": chapter, "topics": topics})))


async def _jobs(session: AsyncSession, question: Question) -> list[Job]:
    rows = await session.scalars(
        select(Job).where(Job.payload["question_id"].astext == str(question.id))
    )
    return list(rows)


async def _tag(session: AsyncSession, question: Question) -> None:
    await tag_question(session, {"question_id": str(question.id)})


async def test_saving_a_question_enqueues_tag_question(db_session, teacher_bank):
    question = await teacher_bank.create_question(SN1, MANUAL)
    jobs = await _jobs(db_session, question)
    assert {job.kind for job in jobs} == {"embed_question", "tag_question"}
    assert all(job.state == JobState.queued for job in jobs)


async def test_the_handler_sets_chapter_and_topics(db_session, teacher_bank, fake_anthropic):
    question = await teacher_bank.create_question(SN1, MANUAL)
    fake_anthropic.queue(
        tags_reply("Haloalkanes and Haloarenes", ["SN1 mechanism", "carbocation stability"])
    )
    await _tag(db_session, question)
    assert question.chapter == "Haloalkanes and Haloarenes"
    assert question.topics == ["SN1 mechanism", "carbocation stability"]


async def test_the_request_names_every_chapter_and_is_logged(
    db_session, teacher_bank, fake_anthropic
):
    question = await teacher_bank.create_question(SN1, MANUAL)
    fake_anthropic.queue(tags_reply("Haloalkanes and Haloarenes", ["SN1 mechanism"]))
    await _tag(db_session, question)
    [sent] = fake_anthropic.requests
    assert sent["messages"] == [{"role": "user", "content": SN1}]
    assert sent["output_config"]["effort"] == "low"
    schema = sent["output_config"]["format"]["schema"]
    assert schema["properties"]["chapter"]["enum"] == list(tagging.CHAPTERS)
    for chapter in tagging.CHAPTERS:
        assert chapter in sent["system"]
    [call] = await db_session.scalars(select(LlmCall))
    assert call.purpose == "tagging"


async def test_a_question_with_a_chapter_is_left_alone(db_session, teacher_bank, fake_anthropic):
    question = await teacher_bank.create_question(SN1, MANUAL, chapter="Amines", topics=["mine"])
    await _tag(db_session, question)  # no reply queued: a model call would fail
    assert fake_anthropic.requests == []
    assert (question.chapter, question.topics) == ("Amines", ["mine"])


async def test_tags_set_by_hand_during_the_model_call_win(db_session, teacher_bank, monkeypatch):
    question = await teacher_bank.create_question(SN1, MANUAL)

    async def teacher_tags_meanwhile(session, q):
        await session.execute(
            update(Question).where(Question.id == q.id).values(chapter="Amines", topics=["mine"])
        )
        return tagging.Tags(chapter="Haloalkanes and Haloarenes", topics=["SN1 mechanism"])

    monkeypatch.setattr(tagging, "tag", teacher_tags_meanwhile)
    await _tag(db_session, question)
    assert (question.chapter, question.topics) == ("Amines", ["mine"])


async def test_hidden_questions_are_skipped(db_session, teacher_bank, fake_anthropic):
    deleted = await teacher_bank.create_question(SN1, MANUAL)
    deleted.deleted_at = datetime.now(UTC)
    kept = await teacher_bank.create_question("SN1 of t-BuBr", MANUAL)
    merged = await teacher_bank.create_question("SN1 of tert-butyl bromide", MANUAL)
    merged.merged_into_id = kept.id
    await db_session.flush()
    await _tag(db_session, deleted)
    await _tag(db_session, merged)
    assert fake_anthropic.requests == []


async def test_the_handler_skips_a_question_that_is_gone(db_session):
    await tag_question(db_session, {"question_id": "00000000-0000-4000-8000-000000000000"})


def test_topics_are_trimmed_deduplicated_and_capped():
    tags = tagging.Tags(
        chapter="Equilibrium",
        topics=[" Le Chatelier ", "", "le chatelier", "Kp", "Kc", "buffers", "pH"],
    )
    assert tags.topics == ["Le Chatelier", "Kp", "Kc", "buffers"]


def test_a_chapter_off_the_list_is_rejected():
    with pytest.raises(ValidationError):
        tagging.Tags(chapter="Organic Chemistry", topics=[])


async def test_after_the_worker_runs_the_chapter_filter_finds_it(
    db_session, teacher_bank, fake_anthropic
):
    load_handlers()
    halo = await teacher_bank.create_question(SN1, MANUAL)
    other = await teacher_bank.create_question("State Hund's rule.", MANUAL)
    fake_anthropic.queue(
        tags_reply("Haloalkanes and Haloarenes", ["SN1 mechanism"]),
        tags_reply("Structure of Atom", ["Hund's rule"]),
    )
    while await run_once(db_session):
        pass
    assert all(job.state == JobState.done for job in await _jobs(db_session, halo))
    found = await teacher_bank.list_questions(QuestionFilters(chapter="Haloalkanes and Haloarenes"))
    assert [q.id for q in found] == [halo.id]
    assert other.id not in [q.id for q in found]

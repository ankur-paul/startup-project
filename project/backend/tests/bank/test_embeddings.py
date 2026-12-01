"""Embeddings and the vector search leg (T10)."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank import search
from app.bank.embed_jobs import embed_question
from app.bank.embedder import FastEmbedder
from app.bank.models import EMBEDDING_DIMS, Question, QuestionOrigin
from app.bank.service import TeacherBank
from app.jobs.models import Job, JobState
from app.jobs.registry import load_handlers
from app.worker import run_once

MANUAL = QuestionOrigin.manual


async def _jobs(session: AsyncSession, question: Question) -> list[Job]:
    return list(
        await session.scalars(
            select(Job).where(
                Job.kind == "embed_question",
                Job.payload["question_id"].astext == str(question.id),
            )
        )
    )


async def _embedded(session: AsyncSession, bank: TeacherBank, body: str) -> Question:
    question = await bank.create_question(body, MANUAL)
    await embed_question(session, {"question_id": str(question.id)})
    return question


async def test_saving_a_question_enqueues_embed_question(db_session, teacher_bank):
    question = await teacher_bank.create_question("What is an SN1 reaction?", MANUAL)
    [job] = await _jobs(db_session, question)
    assert job.state == JobState.queued
    assert question.embedding is None


async def test_the_worker_fills_embedding_and_model(db_session, teacher_bank, fake_embedder):
    load_handlers()
    question = await teacher_bank.create_question("What is an SN1 reaction?", MANUAL)
    assert await run_once(db_session)
    [job] = await _jobs(db_session, question)
    assert job.state == JobState.done
    await db_session.refresh(question)
    assert question.embedding_model == fake_embedder.name
    assert list(question.embedding) == pytest.approx(fake_embedder.vector(question.body_md))


async def test_the_handler_skips_a_question_that_is_gone(db_session):
    await embed_question(db_session, {"question_id": "00000000-0000-4000-8000-000000000000"})


async def test_vector_leg_ranks_by_distance(db_session, teacher_bank, bank_teacher):
    far = await _embedded(db_session, teacher_bank, "Balance the redox equation for permanganate")
    near = await _embedded(db_session, teacher_bank, "Why is tert-butyl bromide hydrolysed fast")
    nearer = await _embedded(db_session, teacher_bank, "tert-butyl bromide hydrolysed in water")
    conditions = search.matching(bank_teacher.id, None)
    ranked = await search.vector_leg(
        db_session, conditions, "tert-butyl bromide hydrolysed in water", 10
    )
    assert ranked == [nearer.id, near.id, far.id]


async def test_vector_leg_is_part_of_the_fused_ranking(db_session, teacher_bank, bank_teacher):
    # The keyword leg needs every word and the trigram leg a close spelling, so only the vector
    # leg finds this Question.
    question = await _embedded(db_session, teacher_bank, "Rate of hydrolysis of an alkyl halide")
    [candidate] = await search.search(db_session, bank_teacher.id, "hydrolysis rate quickly")
    assert candidate.question_id == question.id
    assert candidate.legs == {"vector": 1}


async def test_vector_leg_skips_another_models_embeddings(db_session, teacher_bank, bank_teacher):
    current = await _embedded(db_session, teacher_bank, "SN1 hydrolysis of tert-butyl bromide")
    old = await _embedded(db_session, teacher_bank, "SN1 hydrolysis of tert-butyl chloride")
    old.embedding_model = "an-older-model"
    unembedded = await teacher_bank.create_question("SN1 hydrolysis of 2-bromobutane", MANUAL)
    await db_session.flush()
    conditions = search.matching(bank_teacher.id, None)
    ranked = await search.vector_leg(db_session, conditions, "SN1 hydrolysis", 10)
    assert ranked == [current.id]
    assert unembedded.id not in ranked


async def test_vector_leg_keeps_to_live_questions(db_session, teacher_bank, bank_teacher):
    kept = await _embedded(db_session, teacher_bank, "SN1 hydrolysis of tert-butyl bromide")
    merged = await _embedded(db_session, teacher_bank, "SN1 hydrolysis of t-butyl bromide")
    merged.merged_into_id = kept.id
    await db_session.flush()
    conditions = search.matching(bank_teacher.id, None)
    assert await search.vector_leg(db_session, conditions, "SN1", 10) == [kept.id]


@pytest.mark.slow
async def test_the_real_model_returns_384_dims():
    model = FastEmbedder("BAAI/bge-small-en-v1.5")
    assert model.dims == EMBEDDING_DIMS == 384
    [vector] = await model.embed(["Why does tert-butyl bromide undergo SN1 hydrolysis?"])
    assert len(vector) == 384

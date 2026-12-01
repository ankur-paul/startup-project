import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.jobs.models import Job, JobState
from app.jobs.queue import claim_next, enqueue
from app.jobs.registry import job_handler, load_handlers
from app.worker import run_job, run_once

LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)


@job_handler("test_boom")
async def boom(session: AsyncSession, payload: dict[str, Any]) -> None:
    # Writes something first, so the tests can see the failed attempt's writes roll back.
    await enqueue(session, "test_side_effect", {})
    raise RuntimeError("boom")


@job_handler("test_bad_sql")
async def bad_sql(session: AsyncSession, payload: dict[str, Any]) -> None:
    await session.execute(text("select * from no_such_table"))


async def count_kind(session: AsyncSession, kind: str) -> int:
    stmt = select(func.count()).select_from(Job).where(Job.kind == kind)
    return (await session.execute(stmt)).scalar_one()


async def test_enqueue_claim_done(db_session: AsyncSession) -> None:
    load_handlers()
    job_id = await enqueue(db_session, "ping", {"message": "hi"})

    job = await claim_next(db_session)
    assert job is not None and job.id == job_id
    assert job.state == JobState.queued and job.payload == {"message": "hi"}

    await run_job(db_session, job)
    assert job.state == JobState.done and job.last_error is None
    assert await claim_next(db_session) is None


async def test_a_job_waits_for_its_run_after(db_session: AsyncSession) -> None:
    await enqueue(db_session, "ping", {}, run_after=datetime.now(UTC) + timedelta(hours=1))
    assert await claim_next(db_session) is None


async def test_a_raising_handler_retries_with_growing_backoff_then_fails(
    db_session: AsyncSession,
) -> None:
    job_id = await enqueue(db_session, "test_boom", {})
    waits = []
    for attempt in (1, 2, 3):
        started = datetime.now(UTC)
        assert await run_once(db_session)
        job = await db_session.get(Job, job_id)
        assert job is not None
        assert job.attempts == attempt
        assert job.last_error == "RuntimeError: boom"
        if attempt < 3:
            assert job.state == JobState.queued
            waits.append((job.run_after - started).total_seconds())
            assert await claim_next(db_session) is None  # not due yet
            job.run_after = LONG_AGO  # skip the wait

    assert job.state == JobState.failed
    assert await claim_next(db_session) is None
    assert 10 <= waits[0] < 12 and 20 <= waits[1] < 22
    # Each failed attempt's writes were rolled back with its savepoint.
    assert await count_kind(db_session, "test_side_effect") == 0


async def test_a_database_error_in_a_handler_is_recorded(db_session: AsyncSession) -> None:
    job_id = await enqueue(db_session, "test_bad_sql", {})
    assert await run_once(db_session)
    await db_session.flush()  # the session is still usable after the handler's SQL error
    job = await db_session.get(Job, job_id)
    assert job is not None and job.attempts == 1 and job.state == JobState.queued
    assert job.last_error is not None and "no_such_table" in job.last_error


async def test_an_unknown_kind_fails_at_once(db_session: AsyncSession) -> None:
    job_id = await enqueue(db_session, "test_no_such_kind", {})
    assert await run_once(db_session)
    job = await db_session.get(Job, job_id)
    assert job is not None
    assert job.state == JobState.failed and job.last_error == "no handler" and job.attempts == 1


async def test_two_concurrent_claims_never_get_the_same_job(db_engine: AsyncEngine) -> None:
    # Needs committed rows and two connections, so it can't use the rolled-back db_session.
    async with AsyncSession(db_engine) as setup:
        ids = [await enqueue(setup, "ping", {"n": n}, run_after=LONG_AGO) for n in range(2)]
        await setup.commit()
    try:
        async with AsyncSession(db_engine) as a, AsyncSession(db_engine) as b:
            first, second = await asyncio.gather(claim_next(a), claim_next(b))
            assert first is not None and second is not None
            assert first.id != second.id
            await a.rollback()
            await b.rollback()
    finally:
        async with AsyncSession(db_engine) as cleanup:
            await cleanup.execute(delete(Job).where(Job.id.in_(ids)))
            await cleanup.commit()


def test_load_handlers_finds_ping() -> None:
    assert "ping" in load_handlers()

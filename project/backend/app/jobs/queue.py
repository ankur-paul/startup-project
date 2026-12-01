"""The job queue on the `job` table (PLAN.md §2 "Background jobs", ASSUMPTIONS.md A16).

`enqueue` only adds the row: the caller commits, so a job is queued together with the work that
asked for it. The worker claims a job with `claim_next`, which locks the row until its transaction
ends, runs the handler and marks the job in that same transaction.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs.models import Job, JobState

MAX_ATTEMPTS = 3
BACKOFF_BASE = timedelta(seconds=10)


async def enqueue(
    session: AsyncSession, kind: str, payload: dict[str, Any], run_after: datetime | None = None
) -> UUID:
    job = Job(kind=kind, payload=payload)
    if run_after is not None:
        job.run_after = run_after
    session.add(job)
    await session.flush()
    return job.id


async def claim_next(session: AsyncSession) -> Job | None:
    """The oldest due queued job, locked until the transaction ends; other workers skip it."""
    stmt = (
        select(Job)
        .where(Job.state == JobState.queued, Job.run_after <= func.now())
        .order_by(Job.run_after, Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def mark_done(job: Job) -> None:
    job.state = JobState.done
    job.last_error = None


def mark_failed(job: Job, error: str, *, retry: bool = True) -> None:
    """Count a failed attempt: queue a retry after `10s × 2^attempt`, or fail for good after the
    third attempt. `retry=False` fails it now, for errors a retry can't fix (no handler)."""
    attempt = job.attempts  # 0 on the first try, so retries wait 10s, then 20s
    job.attempts = attempt + 1
    job.last_error = error
    if not retry or job.attempts >= MAX_ATTEMPTS:
        job.state = JobState.failed
    else:
        job.run_after = datetime.now(UTC) + BACKOFF_BASE * 2**attempt

"""Background worker: `python -m app.worker` (ASSUMPTIONS.md A16).

Each job runs in its own session and transaction: claim the row, run the handler inside a
savepoint, mark the job, commit. A failing handler's writes roll back with the savepoint while the
job row keeps its lock, so the failure is recorded before any other worker can claim the job again.
"""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_sessionmaker
from app.jobs.models import Job
from app.jobs.queue import claim_next, mark_done, mark_failed
from app.jobs.registry import get_handler, load_handlers

log = logging.getLogger("app.worker")

POLL_SECONDS = 1.0


async def run_job(session: AsyncSession, job: Job) -> None:
    """Run a claimed job's handler and mark the job. The caller commits."""
    handler = get_handler(job.kind)
    if handler is None:
        mark_failed(job, "no handler", retry=False)
        log.error("job %s failed (%s): no handler", job.kind, job.id)
        return
    try:
        async with session.begin_nested():
            await handler(session, job.payload)
    except Exception as exc:
        mark_failed(job, f"{type(exc).__name__}: {exc}")
        log.warning(
            "job %s failed (%s), attempt %d, now %s",
            job.kind,
            job.id,
            job.attempts,
            job.state.value,
            exc_info=True,
        )
    else:
        mark_done(job)
        log.info("job %s done (%s)", job.kind, job.id)


async def run_once(session: AsyncSession) -> bool:
    """Claim and run one job; False if none was due. The caller commits."""
    job = await claim_next(session)
    if job is None:
        return False
    await run_job(session, job)
    return True


async def run() -> None:
    handlers = load_handlers()
    log.info("worker started, handlers: %s", ", ".join(sorted(handlers)) or "none")
    sessionmaker = get_sessionmaker()
    while True:
        try:
            async with sessionmaker() as session:
                worked = await run_once(session)
                await session.commit()
        except Exception:
            log.exception("worker loop error")
            worked = False
        if not worked:
            await asyncio.sleep(POLL_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        log.info("worker stopped")


if __name__ == "__main__":
    main()

"""`ping`: logs its payload. Queue one with `python -m app.cli enqueue-ping` to check the worker."""

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs.registry import job_handler

log = logging.getLogger("app.jobs.ping")


@job_handler("ping")
async def ping(session: AsyncSession, payload: dict[str, Any]) -> None:
    log.info("ping %s", payload)

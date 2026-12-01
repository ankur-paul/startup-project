"""`import_file`: runs the Import of one uploaded file (PLAN.md §8). Queued by `POST /imports`."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.imports.pipeline import run_import
from app.jobs.registry import job_handler

KIND = "import_file"


@job_handler(KIND)
async def import_file(session: AsyncSession, payload: dict[str, Any]) -> None:
    await run_import(session, uuid.UUID(payload["import_job_id"]))

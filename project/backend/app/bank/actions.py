"""Proof that the Teacher asked for something (ADR 0001, PLAN.md §3 "Main design rule").

Every `TeacherBank` write takes a `TeacherAction`, and `verification.apply` needs one for every
event the Teacher makes. It can only be built with `TeacherAction.issue(teacher_id, key=ISSUE_KEY)`.

`ISSUE_KEY` is private to this module: only `app/auth/deps.py` (the authenticated HTTP dependency)
and tests import it. Agent code never does; `tests/bank/test_teacher_action.py` scans the source to
keep it so.

The one other source is `checked_import_action`: an Import the Teacher marked as their own checked
work (ASSUMPTIONS.md A23).
"""

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

ISSUE_KEY = object()


@dataclass(frozen=True)
class TeacherAction:
    teacher_id: UUID
    _key: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._key is not ISSUE_KEY:
            raise TypeError(
                "A TeacherAction comes only from TeacherAction.issue(..., key=ISSUE_KEY)"
            )

    @classmethod
    def issue(cls, teacher_id: UUID, *, key: object) -> "TeacherAction":
        return cls(teacher_id, key)


async def checked_import_action(session: AsyncSession, import_job_id: UUID) -> TeacherAction | None:
    """The Teacher's action for an Import they marked "my own checked work", or None if unmarked.

    The import runs in the worker, where no request can issue a `TeacherAction`. The proof is the
    `import_job` row, loaded here from the database: only the logged-in `POST /imports` writes it,
    with the Teacher's checkbox in `own_checked_work` (ASSUMPTIONS.md A23). Agent code never calls
    this.
    """
    from app.imports.models import ImportJob  # app.imports depends on app.bank, not the reverse

    job = await session.get(ImportJob, import_job_id)
    if job is None or not job.own_checked_work:
        return None
    return TeacherAction.issue(job.teacher_id, key=ISSUE_KEY)

"""Route dependencies for the logged-in Teacher.

`current_teacher` guards every router (main.py adds it on `include_router`). Routes that need the
Teacher object take it again as `teacher: CurrentTeacher`; FastAPI runs it once per request.
"""

from typing import Annotated

from fastapi import Depends, Request

from app.auth.session import session_teacher_id
from app.bank.actions import ISSUE_KEY, TeacherAction
from app.bank.models import Teacher
from app.bank.service import TeacherBank
from app.db.session import DbSession
from app.errors import AppError


async def current_teacher(request: Request, session: DbSession) -> Teacher:
    """The Teacher in the session cookie; 401 `not_logged_in` without a valid one."""
    teacher_id = session_teacher_id(request)
    teacher = await session.get(Teacher, teacher_id) if teacher_id else None
    if teacher is None:
        raise AppError(401, "not_logged_in", "Please log in.")
    return teacher


CurrentTeacher = Annotated[Teacher, Depends(current_teacher)]


# --- teacher actions (T05) ---


async def teacher_action(teacher: CurrentTeacher) -> TeacherAction:
    """Proof that the logged-in Teacher made this request (ADR 0001, PLAN.md §10).

    The only production caller of `TeacherAction.issue`. Approve, revoke, unapprove and every
    Answer write take their `TeacherAction` from here, never from the request body.
    """
    return TeacherAction.issue(teacher.id, key=ISSUE_KEY)


CurrentAction = Annotated[TeacherAction, Depends(teacher_action)]


async def teacher_bank(teacher: CurrentTeacher, session: DbSession) -> TeacherBank:
    return TeacherBank(session, teacher.id)


Bank = Annotated[TeacherBank, Depends(teacher_bank)]

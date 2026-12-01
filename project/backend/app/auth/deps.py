"""Route dependencies for the logged-in Teacher.

`current_teacher` guards every router (main.py adds it on `include_router`). Routes that need the
Teacher object take it again as `teacher: CurrentTeacher`; FastAPI runs it once per request.
"""

from typing import Annotated

from fastapi import Depends, Request

from app.auth.session import session_teacher_id
from app.bank.models import Teacher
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

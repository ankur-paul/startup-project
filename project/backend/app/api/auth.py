"""Login, logout and the current Teacher (`/auth/*`, `/me`). T03.

Routes carry their full path; main.py includes this router with no prefix. It's the one router
main.py doesn't guard as a whole: login is public, so each other route takes the Teacher itself.
"""

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select

from app.api.schemas import ChangePasswordRequest, LoginRequest, Me
from app.auth.deps import CurrentTeacher, current_teacher
from app.auth.passwords import hash_password, needs_rehash, password_problem, verify_password
from app.auth.session import clear_session_cookie, set_session_cookie
from app.bank.models import Teacher
from app.db.session import DbSession
from app.errors import AppError

router = APIRouter()

# Checked when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = hash_password("not-a-real-password")


def normalize_email(email: str) -> str:
    return email.strip().lower()


@router.post("/auth/login", response_model=Me)
async def login(body: LoginRequest, response: Response, session: DbSession) -> Teacher:
    teacher = await session.scalar(
        select(Teacher).where(func.lower(Teacher.email) == normalize_email(body.email))
    )
    if teacher is None:
        verify_password(body.password, _DUMMY_HASH)
        raise AppError(401, "bad_login", "That email and password don't match.")
    if not verify_password(body.password, teacher.password_hash):
        raise AppError(401, "bad_login", "That email and password don't match.")

    if needs_rehash(teacher.password_hash):
        teacher.password_hash = hash_password(body.password)
        await session.commit()
    set_session_cookie(response, teacher.id)
    return teacher


@router.post("/auth/logout", status_code=204, dependencies=[Depends(current_teacher)])
async def logout(response: Response) -> None:
    clear_session_cookie(response)


@router.get("/me", response_model=Me)
async def me(teacher: CurrentTeacher) -> Teacher:
    return teacher


@router.post("/auth/password", status_code=204)
async def change_password(
    body: ChangePasswordRequest, teacher: CurrentTeacher, session: DbSession
) -> None:
    if not verify_password(body.current_password, teacher.password_hash):
        raise AppError(400, "bad_password", "Your current password isn't right.")
    if problem := password_problem(body.new_password):
        raise AppError(422, "validation_error", problem)
    teacher.password_hash = hash_password(body.new_password)
    await session.commit()

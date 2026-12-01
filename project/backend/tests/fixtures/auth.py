"""Auth fixtures (T03).

- `teacher`: a Teacher in `db_session`, password `TEACHER_PASSWORD`.
- `auth_client`: `client` carrying that Teacher's session cookie.
"""

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import hash_password
from app.auth.session import COOKIE_NAME, make_session_token
from app.bank.models import Teacher

TEACHER_EMAIL = "teacher@example.com"
TEACHER_PASSWORD = "correct horse battery"


@pytest.fixture
async def teacher(db_session: AsyncSession) -> Teacher:
    teacher = Teacher(
        email=TEACHER_EMAIL,
        name="Test Teacher",
        password_hash=hash_password(TEACHER_PASSWORD),
        preferred_sites=[],
    )
    db_session.add(teacher)
    await db_session.flush()
    return teacher


@pytest.fixture
async def auth_client(client: httpx.AsyncClient, teacher: Teacher) -> httpx.AsyncClient:
    client.cookies.set(COOKIE_NAME, make_session_token(teacher.id))
    return client

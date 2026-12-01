"""A Teacher, a `TeacherAction` for them, and both bank interfaces on `db_session`."""

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank.actions import ISSUE_KEY, TeacherAction
from app.bank.models import Teacher
from app.bank.service import AgentBank, TeacherBank


@pytest.fixture
async def bank_teacher(db_session: AsyncSession) -> Teacher:
    teacher = Teacher(email=f"{uuid.uuid4()}@example.com", password_hash="x", name="Bank Teacher")
    db_session.add(teacher)
    await db_session.flush()
    return teacher


@pytest.fixture
def bank_action(bank_teacher: Teacher) -> TeacherAction:
    return TeacherAction.issue(bank_teacher.id, key=ISSUE_KEY)


@pytest.fixture
def teacher_bank(db_session: AsyncSession, bank_teacher: Teacher) -> TeacherBank:
    return TeacherBank(db_session, bank_teacher.id)


@pytest.fixture
def agent_bank(db_session: AsyncSession, bank_teacher: Teacher) -> AgentBank:
    return AgentBank(db_session, bank_teacher.id)

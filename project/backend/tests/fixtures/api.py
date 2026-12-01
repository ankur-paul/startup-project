"""Bank access for the logged-in test Teacher (`teacher` / `auth_client`), to set up API tests."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank.actions import ISSUE_KEY, TeacherAction
from app.bank.models import Teacher
from app.bank.service import AgentBank, TeacherBank


@pytest.fixture
def api_action(teacher: Teacher) -> TeacherAction:
    return TeacherAction.issue(teacher.id, key=ISSUE_KEY)


@pytest.fixture
def api_bank(db_session: AsyncSession, teacher: Teacher) -> TeacherBank:
    return TeacherBank(db_session, teacher.id)


@pytest.fixture
def api_agent_bank(db_session: AsyncSession, teacher: Teacher) -> AgentBank:
    return AgentBank(db_session, teacher.id)

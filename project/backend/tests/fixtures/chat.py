"""Chat fixtures (T18).

- `conversation`: an empty Conversation of `teacher`.
- `turn_sessions`: chat turns started by `POST /conversations/{id}/messages` use `db_session`
  instead of a session of their own, so the test sees what they wrote. While
  `turn_sessions.gate` is clear, a turn waits before it starts. `await turn_sessions.wait()`
  returns once every running turn has finished.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.models import Conversation
from app.api import conversations
from app.bank.models import Teacher


@pytest.fixture
async def conversation(db_session: AsyncSession, teacher: Teacher) -> Conversation:
    row = Conversation(teacher_id=teacher.id)
    db_session.add(row)
    await db_session.flush()
    return row


class TurnSessions:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.gate = asyncio.Event()
        self.gate.set()

    @asynccontextmanager
    async def open(self) -> AsyncIterator[AsyncSession]:
        await self.gate.wait()
        yield self.session

    async def wait(self) -> None:
        await asyncio.wait_for(asyncio.gather(*conversations.running_turns), timeout=5)


@pytest.fixture
def turn_sessions(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> TurnSessions:
    sessions = TurnSessions(db_session)
    monkeypatch.setattr(conversations, "open_turn_session", sessions.open)
    return sessions

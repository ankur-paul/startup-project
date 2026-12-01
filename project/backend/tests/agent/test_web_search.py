"""Web search in a chat turn: the server tool, its status line, preferred websites, web drafts."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import history, runner
from app.agent.events import AnswerEvent, StatusEvent
from app.agent.models import Conversation
from app.bank.models import Teacher
from app.bank.service import AgentBank
from app.config import get_settings
from tests.agent.test_runner import turn, user_text
from tests.fixtures.llm import FakeAnthropic, reply, tool_use

QUESTION = "What is the pKa of hypochlorous acid at 25 °C, with a source?"
SOURCE = {"title": "Hypochlorous acid", "url": "https://chem.libretexts.org/hocl"}


def search_call(id: str = "srvtoolu_fake_1") -> dict[str, Any]:
    query = "site:chem.libretexts.org hypochlorous acid pKa"
    return {"type": "server_tool_use", "id": id, "name": "web_search", "input": {"query": query}}


def search_result(id: str = "srvtoolu_fake_1") -> dict[str, Any]:
    result = {
        "type": "web_search_result",
        "url": SOURCE["url"],
        "title": SOURCE["title"],
        "encrypted_content": "enc-abc",
        "page_age": None,
    }
    return {"type": "web_search_tool_result", "tool_use_id": id, "content": [result]}


def system_messages(stored: list[dict[str, Any]]) -> list[str]:
    return [m["content"] for m in stored if m["role"] == "system"]


async def set_sites(session: AsyncSession, teacher: Teacher, sites: list[str]) -> None:
    teacher.preferred_sites = sites
    await session.flush()


async def test_request_includes_web_search_with_max_uses(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("OK"))

    await turn(db_session, teacher, conversation, "Hi")

    tools = fake_anthropic.requests[0]["tools"]
    assert tools[-1] == {
        "type": "web_search_20260209",
        "name": "web_search",
        "max_uses": get_settings().WEB_SEARCH_MAX_USES,
    }


async def test_web_search_sends_status_and_the_draft_keeps_its_sources(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    question = await AgentBank(db_session, teacher.id).save_question(QUESTION)
    body = {
        "question_id": str(question.id),
        "style": "short",
        "body_md": "$\\mathrm{p}K_a \\approx 7.5$",
        "source": "web",
        "web_sources": [SOURCE],
    }
    searched = reply(search_call(), search_result(), tool_use("add_draft_answer", body))
    fake_anthropic.queue(searched, reply("Drafted from LibreTexts."))

    events = await turn(db_session, teacher, conversation, QUESTION)

    statuses = [e.text for e in events if isinstance(e, StatusEvent)]
    assert statuses == [runner.SEARCHING_WEB, runner.WRITING]
    [answer] = [e for e in events if isinstance(e, AnswerEvent)]
    assert answer.answer.source == "web"
    assert [s.model_dump() for s in answer.answer.web_sources] == [SOURCE]
    stored = await history.load(db_session, conversation.id)
    assert stored[1]["content"][:2] == [search_call(), search_result()]


async def test_search_from_code_also_shows_the_status(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    code = 'r = await web_search({"query": "HOCl pKa"})'
    call = {
        "type": "server_tool_use",
        "id": "srvtoolu_c",
        "name": "code_execution",
        "input": {"code": code},
    }
    fake_anthropic.queue(reply(call, "Found it."))

    events = await turn(db_session, teacher, conversation, QUESTION)

    assert [e.text for e in events if isinstance(e, StatusEvent)] == [runner.SEARCHING_WEB]


async def test_preferred_sites_go_in_once_after_the_new_message(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    await set_sites(db_session, teacher, ["chem.libretexts.org"])
    fake_anthropic.queue(reply("One."), reply("Two."))

    await turn(db_session, teacher, conversation, "First")
    await turn(db_session, teacher, conversation, "Second")

    note = runner.sites_note(["chem.libretexts.org"])
    assert "site:" in note and "chem.libretexts.org" in note
    first, second = fake_anthropic.requests
    assert first["messages"] == [user_text("First"), {"role": "system", "content": note}]
    assert system_messages(second["messages"]) == [note]
    assert second["messages"][-1] == user_text("Second")


async def test_changed_sites_append_exactly_one_new_note(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    await set_sites(db_session, teacher, ["chem.libretexts.org"])
    fake_anthropic.queue(reply("One."), reply("Two."), reply("Three."))
    await turn(db_session, teacher, conversation, "First")

    await set_sites(db_session, teacher, ["chem.libretexts.org", "pubchem.ncbi.nlm.nih.gov"])
    await turn(db_session, teacher, conversation, "Second")
    await set_sites(db_session, teacher, [])
    await turn(db_session, teacher, conversation, "Third")

    stored = await history.load(db_session, conversation.id)
    assert system_messages(stored) == [
        runner.sites_note(["chem.libretexts.org"]),
        runner.sites_note(["chem.libretexts.org", "pubchem.ncbi.nlm.nih.gov"]),
        runner.sites_note([]),
    ]


async def test_no_sites_ever_sends_no_note(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("OK"))

    await turn(db_session, teacher, conversation, "Hi")

    assert system_messages(fake_anthropic.requests[0]["messages"]) == []

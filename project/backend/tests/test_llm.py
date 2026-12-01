import anthropic
import pytest
from anthropic import beta_async_tool
from pydantic import BaseModel
from sqlalchemy import select

from app import llm
from app.agent.models import LlmCall
from tests.fixtures.llm import reply, text, tool_use


async def _calls(db_session) -> list[LlmCall]:
    return list((await db_session.scalars(select(LlmCall).order_by(LlmCall.created_at))).all())


async def test_create_logs_one_call_with_token_counts(fake_anthropic, db_session):
    fake_anthropic.queue(
        reply(
            "OK",
            input_tokens=120,
            output_tokens=7,
            cache_read_input_tokens=100,
            cache_creation_input_tokens=3,
        )
    )

    message = await llm.create(
        db_session, "test", messages=[{"role": "user", "content": "Reply with OK"}]
    )

    assert message.content[0].text == "OK"
    [call] = await _calls(db_session)
    assert call.purpose == "test"
    assert call.model == "claude-opus-5-5"
    assert (call.input_tokens, call.output_tokens) == (120, 7)
    assert (call.cache_read_input_tokens, call.cache_creation_input_tokens) == (100, 3)
    assert call.stop_reason == "end_turn"
    assert call.duration_ms >= 0
    assert fake_anthropic.requests[0]["model"] == "claude-opus-5-5"


async def test_create_passes_params_through(fake_anthropic, db_session):
    fake_anthropic.queue(reply("hi"))

    await llm.create(
        db_session,
        "test",
        model="claude-haiku-5-5",
        max_tokens=64,
        messages=[{"role": "user", "content": "hello"}],
    )

    sent = fake_anthropic.requests[0]
    assert (sent["model"], sent["max_tokens"]) == ("claude-haiku-5-5", 64)


class Count(BaseModel):
    n: int


async def test_parse_returns_the_parsed_object(fake_anthropic, db_session):
    fake_anthropic.queue(reply(text('{"n": 2}')))

    message = await llm.parse(
        db_session, "extract", Count, messages=[{"role": "user", "content": "How many?"}]
    )

    assert message.parsed_output == Count(n=2)
    assert fake_anthropic.requests[0]["output_config"]["format"]["type"] == "json_schema"
    [call] = await _calls(db_session)
    assert call.purpose == "extract"


async def test_fake_tool_runner_replays_two_turns(fake_anthropic):
    seen = []

    @beta_async_tool
    async def search_bank(query: str) -> str:
        """Search the bank.

        Args:
            query: What to search for.
        """
        seen.append(query)
        return "2 similar questions"

    fake_anthropic.queue(
        reply(tool_use("search_bank", {"query": "SN1"})),
        reply("Found 2 similar questions."),
    )

    runner = llm.get_client().beta.messages.tool_runner(
        model="claude-opus-5-5",
        max_tokens=1024,
        tools=[search_bank],
        messages=[{"role": "user", "content": "Any SN1 questions?"}],
    )
    turns = [message async for message in runner]

    assert [t.stop_reason for t in turns] == ["tool_use", "end_turn"]
    assert turns[-1].content[0].text == "Found 2 similar questions."
    assert seen == ["SN1"]
    tool_result = fake_anthropic.requests[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result"
    assert tool_result["content"] == "2 similar questions"


async def test_call_with_nothing_queued_fails_clearly(fake_anthropic, db_session):
    with pytest.raises(anthropic.BadRequestError, match="no reply queued"):
        await llm.create(db_session, "test", messages=[{"role": "user", "content": "hi"}])

import asyncio
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import history, runner
from app.agent.events import ChatEvent, TextDeltaEvent
from app.agent.models import Conversation, LlmCall, MessageRole
from app.bank.models import Teacher
from tests.fixtures.llm import FakeAnthropic, reply, tool_use

THINKING = {"type": "thinking", "thinking": "", "signature": "sig-abc123"}


def user_text(text: str) -> dict[str, Any]:
    return {"role": "user", "content": [{"type": "text", "text": text}]}


async def turn(
    session: AsyncSession, teacher: Teacher, conversation: Conversation, text: str
) -> list[ChatEvent]:
    """Save `text` as the Teacher's message, run one turn and return its events."""
    await history.append(session, conversation.id, MessageRole.user, user_text(text)["content"])
    events: asyncio.Queue[ChatEvent] = asyncio.Queue()
    ctx = runner.TurnContext(
        session=session, teacher_id=teacher.id, conversation_id=conversation.id, events=events
    )
    await runner.run_turn(ctx)
    return [events.get_nowait() for _ in range(events.qsize())]


def names(events: list[ChatEvent]) -> list[str]:
    return [event.event_name for event in events]


async def test_reply_streams_text_deltas_then_done(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply(THINKING, "Hello world"))

    events = await turn(db_session, teacher, conversation, "Hi")

    assert names(events) == ["text_delta", "text_delta", "done"]
    assert [event.text for event in events[:2]] == ["Hello ", "world"]


async def test_reply_is_stored_exactly_and_resent_unchanged(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    first = reply(THINKING, "Electronegativity is how strongly an atom pulls electrons.")
    fake_anthropic.queue(first, reply("Fluorine."))

    await turn(db_session, teacher, conversation, "What is electronegativity?")
    stored = await history.load(db_session, conversation.id)
    assert stored == [
        user_text("What is electronegativity?"),
        {"role": "assistant", "content": first["content"]},
    ]

    await turn(db_session, teacher, conversation, "Which element has the highest?")
    assert fake_anthropic.requests[1]["messages"] == [
        *stored,
        user_text("Which element has the highest?"),
    ]


async def test_request_params(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("OK"))

    await turn(db_session, teacher, conversation, "Hi")

    sent = fake_anthropic.requests[0]
    assert sent["thinking"] == {"type": "adaptive"}
    assert sent["cache_control"] == {"type": "ephemeral"}
    assert sent["fallbacks"] == "default"
    assert sent["max_tokens"] == 16000
    assert "thread" not in sent


async def test_refusal_sends_error_and_stores_nothing(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("I", stop_reason="refusal"))

    events = await turn(db_session, teacher, conversation, "Hi")

    assert names(events)[-2:] == ["error", "done"]
    assert events[-2].message == runner.REFUSAL_MESSAGE
    assert await history.load(db_session, conversation.id) == [user_text("Hi")]


async def test_max_tokens_keeps_partial_text_and_sends_error(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("A long", stop_reason="max_tokens"))

    events = await turn(db_session, teacher, conversation, "Hi")

    assert names(events) == ["text_delta", "text_delta", "error", "done"]
    assert events[2].message == runner.CUT_OFF_MESSAGE
    stored = await history.load(db_session, conversation.id)
    assert stored[-1]["content"][0]["text"] == "A long"


async def test_cut_off_tool_call_is_answered_not_run(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    call = tool_use("search_bank", {"query": "SN1"}, id="toolu_cut")
    fake_anthropic.queue(reply(call, stop_reason="max_tokens"))

    await turn(db_session, teacher, conversation, "Hi")

    stored = await history.load(db_session, conversation.id)
    assert stored[-1]["role"] == "user"
    assert stored[-1]["content"] == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_cut",
            "content": runner.CUT_OFF_TOOL_RESULT,
            "is_error": True,
        }
    ]


async def test_failed_call_sends_error_then_done(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    # Nothing queued: the fake answers 400.
    events = await turn(db_session, teacher, conversation, "Hi")

    assert names(events) == ["error", "done"]
    assert events[0].message == runner.FAILED_MESSAGE


async def test_each_call_is_logged(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("OK", input_tokens=120, output_tokens=7, cache_read_input_tokens=90))

    await turn(db_session, teacher, conversation, "Hi")

    calls = list(await db_session.scalars(select(LlmCall).where(LlmCall.purpose == "chat")))
    assert len(calls) == 1
    assert (calls[0].input_tokens, calls[0].output_tokens) == (120, 7)
    assert calls[0].cache_read_input_tokens == 90
    assert calls[0].stop_reason == "end_turn"


async def test_later_replies_in_a_turn_are_separated(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(
        reply("Let me check your bank.", tool_use("search_bank", {"query": "SN1"})),
        reply(THINKING, "Nothing like it yet."),
    )

    events = await turn(db_session, teacher, conversation, "SN1?")

    text = "".join(e.text for e in events if isinstance(e, TextDeltaEvent))
    assert text == "Let me check your bank.\n\nNothing like it yet."


async def test_a_note_left_by_a_refused_turn_is_not_sent_before_the_next_message(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    fake_anthropic: FakeAnthropic,
) -> None:
    # The API takes a system message only last or before an assistant turn: [user, system, user]
    # would fail every later request in this chat.
    teacher.preferred_sites = ["chem.libretexts.org"]
    await db_session.flush()
    fake_anthropic.queue(reply("I", stop_reason="refusal"), reply("Sure."))

    await turn(db_session, teacher, conversation, "First")
    await turn(db_session, teacher, conversation, "Second")

    note = runner.sites_note(["chem.libretexts.org"])
    assert fake_anthropic.requests[1]["messages"] == [
        user_text("First"),
        user_text("Second"),
        {"role": "system", "content": note},  # sent again, where the API takes it
    ]

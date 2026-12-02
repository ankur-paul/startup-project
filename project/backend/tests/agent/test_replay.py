"""A stored chat replays the events its turns showed live (`GET /conversations/{id}`, A33)."""

import uuid
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import history, replay, runner
from app.agent.models import Conversation, MessageRole
from app.api import conversations, matches
from app.bank.actions import TeacherAction
from app.bank.models import Answer, AnswerStyle, Question, QuestionOrigin
from app.bank.service import TeacherBank
from tests.agent.test_match_flow import ask_reworded, decision, stored  # noqa: F401, F811
from tests.agent.test_web_search import search_call, search_result
from tests.api.test_conversations import sse_events
from tests.fixtures.chat import TurnSessions
from tests.fixtures.llm import FakeAnthropic, last_tool_result, reply, tool_use

QUESTION = r"Why is \ce{CH3CHO} more reactive than \ce{CH3COCH3} towards nucleophiles?"
UI_ONLY = ("status", "text_delta", "done")


def live(events: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    """The live domain events in the stored shape: `{"type": name, ...data}`."""
    return [{"type": name, **data} for name, data in events if name not in UI_ONLY]


async def send(
    client: httpx.AsyncClient, conversation: Conversation, sessions: TurnSessions, text: str
) -> list[tuple[str, Any]]:
    response = await client.post(f"/conversations/{conversation.id}/messages", json={"text": text})
    await sessions.wait()
    assert response.status_code == 200, response.text
    return sse_events(response.text)


async def stored_chat(client: httpx.AsyncClient, conversation: Conversation) -> list[dict]:
    response = await client.get(f"/conversations/{conversation.id}")
    assert response.status_code == 200, response.text
    return response.json()["messages"]


def draft_and_paper(reference_id: uuid.UUID):
    def save_then_draft(request: dict[str, Any]) -> dict[str, Any]:
        body = {
            "question_id": last_tool_result(request)["questionId"],
            "style": "short",
            "body_md": "One alkyl group: less steric hindrance and less +I.",
            "reference_answer_ids": [str(reference_id)],
        }
        return reply("Drafting it now.", tool_use("add_draft_answer", body))

    def paper(request: dict[str, Any]) -> dict[str, Any]:
        answer_id = last_tool_result(request)["answerId"]
        question_id = last_tool_result(request)["questionId"]
        item = {"question_id": question_id, "style": "short"}
        return reply(
            tool_use("build_paper", {"title": "Carbonyls", "items": [item]}),
            tool_use("request_approval", {"answer_id": answer_id}),
        )

    return save_then_draft, paper


async def test_a_turn_replays_as_one_message_with_the_live_events(
    auth_client: httpx.AsyncClient,
    db_session: AsyncSession,
    api_bank: TeacherBank,
    api_action: TeacherAction,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    example = await api_bank.create_question("Why are aldehydes reactive?", QuestionOrigin.manual)
    verified = await api_bank.save_answer(
        api_action, example.id, AnswerStyle.short, "Less hindered.", approve=True
    )
    save_then_draft, paper = draft_and_paper(verified.id)
    fake_anthropic.queue(
        reply(tool_use("save_question", {"body_md": QUESTION})),
        save_then_draft,
        paper,
        reply("Made the paper. Press Approve after reading."),
    )

    events = await send(auth_client, conversation, turn_sessions, QUESTION)
    messages = await stored_chat(auth_client, conversation)

    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["text"] == QUESTION
    assert messages[0]["events"] == []
    # The live text, replies separated the same way.
    live_text = "".join(data["text"] for name, data in events if name == "text_delta")
    assert messages[1]["text"] == live_text
    assert live_text == "Drafting it now.\n\nMade the paper. Press Approve after reading."
    assert messages[1]["events"] == live(events)
    assert [e["type"] for e in messages[1]["events"]] == [
        "question_saved",
        "answer",
        "paper_created",
        "approval_requested",
    ]
    assert messages[1]["events"][1]["references"] == [str(verified.id)]


async def test_replay_shows_an_answer_as_it_is_now(
    auth_client: httpx.AsyncClient,
    db_session: AsyncSession,
    api_bank: TeacherBank,
    api_action: TeacherAction,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    example = await api_bank.create_question("Why are aldehydes reactive?", QuestionOrigin.manual)
    verified = await api_bank.save_answer(
        api_action, example.id, AnswerStyle.short, "Less hindered.", approve=True
    )
    save_then_draft, paper = draft_and_paper(verified.id)
    fake_anthropic.queue(
        reply(tool_use("save_question", {"body_md": QUESTION})),
        save_then_draft,
        paper,
        reply("Done."),
    )
    await send(auth_client, conversation, turn_sessions, QUESTION)
    draft = await db_session.scalar(select(Answer).where(Answer.question_id != example.id))
    assert draft is not None
    await api_bank.approve(api_action, draft.id)

    [_, assistant] = await stored_chat(auth_client, conversation)

    types = [e["type"] for e in assistant["events"]]
    assert "approval_requested" not in types  # nothing left to approve
    [answer] = [e for e in assistant["events"] if e["type"] == "answer"]
    assert answer["answer"]["status"] == "verified"


async def test_a_turn_with_no_reply_shows_an_error(
    auth_client: httpx.AsyncClient,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("I", stop_reason="refusal"), reply("Fine."))

    await send(auth_client, conversation, turn_sessions, "First")
    await send(auth_client, conversation, turn_sessions, "Second")
    messages = await stored_chat(auth_client, conversation)

    assert [(m["role"], m["text"]) for m in messages] == [
        ("user", "First"),
        ("assistant", ""),
        ("user", "Second"),
        ("assistant", "Fine."),
    ]
    assert messages[1]["events"] == [{"type": "error", "message": replay.NO_REPLY_MESSAGE}]
    assert messages[3]["events"] == []


async def test_a_cut_off_tool_call_replays_the_cut_off_error(
    auth_client: httpx.AsyncClient,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    call = tool_use("search_bank", {"query": "SN1"})
    fake_anthropic.queue(reply("Let me look", call, stop_reason="max_tokens"))

    events = await send(auth_client, conversation, turn_sessions, "SN1?")
    [_, assistant] = await stored_chat(auth_client, conversation)

    assert assistant["text"] == "Let me look"
    assert assistant["events"] == live(events)
    assert assistant["events"] == [{"type": "error", "message": runner.CUT_OFF_MESSAGE}]


async def test_a_running_turn_shows_no_error_yet(
    auth_client: httpx.AsyncClient, db_session: AsyncSession, conversation: Conversation
) -> None:
    hi = [{"type": "text", "text": "Hi"}]
    await history.append(db_session, conversation.id, MessageRole.user, hi)
    conversations.claim_turn(conversation.id)
    try:
        messages = await stored_chat(auth_client, conversation)
    finally:
        conversations.release_turn(conversation.id)

    assert [m["role"] for m in messages] == ["user"]
    assert [m["role"] for m in await stored_chat(auth_client, conversation)] == [
        "user",
        "assistant",
    ]


async def test_a_pending_match_replays_its_prompt(
    auth_client,
    conversation,
    turn_sessions,
    fake_anthropic,
    stored: Question,  # noqa: F811
) -> None:
    events, _ = await ask_reworded(auth_client, conversation, turn_sessions, fake_anthropic, stored)

    [_, assistant] = await stored_chat(auth_client, conversation)

    assert assistant["events"] == live(events)
    assert [e["type"] for e in assistant["events"]] == ["question_saved", "match_candidate"]


async def test_same_replays_the_verified_answer_not_the_prompt(
    auth_client,
    conversation,
    turn_sessions,
    fake_anthropic,
    stored: Question,  # noqa: F811
) -> None:
    _, new_id = await ask_reworded(auth_client, conversation, turn_sessions, fake_anthropic, stored)
    response = await auth_client.post(
        "/match-decisions", json=decision(new_id, stored, "same", conversation)
    )
    same_events = sse_events(response.text)

    [_, assistant] = await stored_chat(auth_client, conversation)

    # Live: the Same answers streamed into the turn that proposed the Match. The merged Question
    # is no longer saved on its own, so "Saved to your bank" goes, as it does live.
    assert assistant["text"] == matches.SAME_REPLY
    assert assistant["events"] == live(same_events)
    assert [e["type"] for e in assistant["events"]] == ["answer"]


async def test_text_after_a_search_is_separated_live_and_in_replay(
    auth_client: httpx.AsyncClient,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    # Within one reply: text, a web search, then text split in two blocks (as citations split it).
    fake_anthropic.queue(
        reply("Let me search.", search_call(), search_result(), "The pKa is ", "7.5.")
    )

    events = await send(auth_client, conversation, turn_sessions, "pKa of HOCl?")
    [_, assistant] = await stored_chat(auth_client, conversation)

    live_text = "".join(data["text"] for name, data in events if name == "text_delta")
    assert live_text == "Let me search.\n\nThe pKa is 7.5."
    assert assistant["text"] == live_text

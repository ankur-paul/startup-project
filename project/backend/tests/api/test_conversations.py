import json
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import history
from app.agent.models import Conversation, MessageRole
from app.api import conversations
from app.auth.session import COOKIE_NAME, make_session_token
from app.bank.models import Teacher
from app.config import get_settings
from app.db.session import get_session
from app.main import create_app
from tests.fixtures.chat import TurnSessions
from tests.fixtures.llm import FakeAnthropic, reply


def sse_events(body: str) -> list[tuple[str, Any]]:
    """`(event, data)` pairs from an SSE body; comments (heartbeats) skipped."""
    events = []
    for chunk in body.replace("\r\n", "\n").split("\n\n"):
        fields = dict(
            line.split(": ", 1) for line in chunk.split("\n") if line and not line.startswith(":")
        )
        if "event" in fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


async def test_create_and_list(auth_client: httpx.AsyncClient) -> None:
    created = await auth_client.post("/conversations")
    assert created.status_code == 201
    body = created.json()
    assert body["title"] is None
    assert set(body) == {"id", "title", "createdAt"}

    listed = await auth_client.get("/conversations")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [body["id"]]


async def test_send_message_streams_events_in_order(
    auth_client: httpx.AsyncClient,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("Pulls electrons."))

    response = await auth_client.post(
        f"/conversations/{conversation.id}/messages", json={"text": "What is electronegativity?"}
    )
    await turn_sessions.wait()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = sse_events(response.text)
    assert events == [
        ("text_delta", {"text": "Pulls "}),
        ("text_delta", {"text": "electrons."}),
        ("done", {}),
    ]


async def test_conversation_shows_user_and_assistant_text(
    auth_client: httpx.AsyncClient,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    long_text = "Explain why fluorine is the most electronegative element in the periodic table."
    thinking = {"type": "thinking", "thinking": "", "signature": "sig"}
    fake_anthropic.queue(reply(thinking, "Small radius, high nuclear charge."))

    await auth_client.post(f"/conversations/{conversation.id}/messages", json={"text": long_text})
    await turn_sessions.wait()

    body = (await auth_client.get(f"/conversations/{conversation.id}")).json()
    assert body["title"] == long_text[:60]
    assert [(m["role"], m["text"]) for m in body["messages"]] == [
        ("user", long_text),
        ("assistant", "Small radius, high nuclear charge."),
    ]


async def test_disconnect_still_saves_the_turn(
    db_session: AsyncSession,
    teacher: Teacher,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    app = create_app()

    async def _session():
        yield db_session

    app.dependency_overrides[get_session] = _session
    fake_anthropic.queue(reply("Saved anyway."))
    turn_sessions.gate.clear()  # the turn waits until the client has gone

    request_body = json.dumps({"text": "Hi"}).encode()
    sent_body = False
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": request_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    cookie = f"{COOKIE_NAME}={make_session_token(teacher.id)}"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": f"/conversations/{conversation.id}/messages",
        "raw_path": f"/conversations/{conversation.id}/messages".encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"test"),
            (b"content-type", b"application/json"),
            (b"cookie", cookie.encode()),
        ],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }
    await app(scope, receive, send)

    assert sent[0]["status"] == 200
    assert len(await history.load(db_session, conversation.id)) == 1  # only the user's message

    turn_sessions.gate.set()
    await turn_sessions.wait()

    stored = await history.load(db_session, conversation.id)
    assert stored[-1]["role"] == "assistant"
    assert stored[-1]["content"][0]["text"] == "Saved anyway."


async def test_message_cap_returns_409(
    auth_client: httpx.AsyncClient,
    db_session: AsyncSession,
    conversation: Conversation,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "CONVERSATION_MAX_MESSAGES", 2)
    for text in ("one", "two"):
        await history.append(
            db_session, conversation.id, MessageRole.user, [{"type": "text", "text": text}]
        )

    response = await auth_client.post(
        f"/conversations/{conversation.id}/messages", json={"text": "three"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conversation_too_long"


async def test_unknown_or_other_teachers_conversation_is_404(
    auth_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    other = Teacher(email="other@example.com", name="Other", password_hash="x", preferred_sites=[])
    db_session.add(other)
    await db_session.flush()
    theirs = Conversation(teacher_id=other.id)
    db_session.add(theirs)
    await db_session.flush()

    for conversation_id in (theirs.id, uuid.uuid4()):
        assert (await auth_client.get(f"/conversations/{conversation_id}")).status_code == 404
        response = await auth_client.post(
            f"/conversations/{conversation_id}/messages", json={"text": "Hi"}
        )
        assert response.status_code == 404


async def test_a_blank_message_is_refused_and_not_stored(
    auth_client: httpx.AsyncClient, db_session: AsyncSession, conversation: Conversation
) -> None:
    # A blank text block is rejected by the API, so storing one would break the chat for good.
    response = await auth_client.post(
        f"/conversations/{conversation.id}/messages", json={"text": "  \n "}
    )

    assert response.status_code == 422
    assert await history.load(db_session, conversation.id) == []


async def test_the_title_is_the_first_message_on_one_line(
    auth_client: httpx.AsyncClient,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    fake_anthropic.queue(reply("OK"))

    await auth_client.post(
        f"/conversations/{conversation.id}/messages",
        json={"text": "  Make a paper\n\non aldehydes  "},
    )
    await turn_sessions.wait()

    body = (await auth_client.get(f"/conversations/{conversation.id}")).json()
    assert body["title"] == "Make a paper on aldehydes"


async def test_a_message_while_a_turn_runs_is_refused(
    auth_client: httpx.AsyncClient,
    db_session: AsyncSession,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
) -> None:
    # Two turns writing one history would interleave tool calls and results and break the chat.
    conversations.claim_turn(conversation.id)
    try:
        response = await auth_client.post(
            f"/conversations/{conversation.id}/messages", json={"text": "Again"}
        )
    finally:
        conversations.release_turn(conversation.id)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "turn_running"
    assert await history.load(db_session, conversation.id) == []

    # Once the turn has ended the chat takes messages again.
    fake_anthropic.queue(reply("One."), reply("Two."))
    for text in ("First", "Second"):
        response = await auth_client.post(
            f"/conversations/{conversation.id}/messages", json={"text": text}
        )
        await turn_sessions.wait()
        assert response.status_code == 200
    assert conversation.id not in conversations.busy_conversations

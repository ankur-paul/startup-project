"""The Match flow in chat (T20, PLAN.md §6.4, ASSUMPTIONS.md A29), with scripted model turns.

`propose_match` ends the turn with a `match_candidate`; `POST /match-decisions` then answers in the
same chat: Same streams the stored Verified Answer without a model call, Different streams a new
turn that drafts with the candidate as a reference.
"""

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import history
from app.agent.models import Conversation
from app.agent.tools import MATCH_PROPOSED
from app.api import conversations, matches
from app.bank.actions import TeacherAction
from app.bank.models import (
    Answer,
    AnswerStyle,
    DuplicateCandidate,
    DuplicateOrigin,
    DuplicateState,
    Question,
    QuestionLink,
    QuestionOrigin,
)
from app.bank.service import TeacherBank
from tests.api.test_conversations import sse_events
from tests.fixtures.chat import TurnSessions
from tests.fixtures.llm import FakeAnthropic, last_tool_result, reply, tool_use

STORED = r"How does tert-butyl bromide, \ce{(CH3)3CBr}, react with water by SN1?"
REWORDED = "How does t-butyl bromide react with water by SN1?"
VERIFIED_BODY = r"1. \ce{(CH3)3C-Br -> (CH3)3C+ + Br-} (slow). 2. Water attacks. 3. Loses \ce{H+}."
UI_ONLY = ("status", "text_delta")


def domain(events: list[tuple[str, Any]]) -> list[str]:
    return [name for name, _ in events if name not in UI_ONLY]


@pytest.fixture
async def stored(api_bank: TeacherBank, api_action: TeacherAction) -> Question:
    """A bank Question with a Verified step-by-step Answer."""
    question = await api_bank.create_question(STORED, QuestionOrigin.manual)
    await api_bank.save_answer(
        api_action, question.id, AnswerStyle.step_by_step, VERIFIED_BODY, approve=True
    )
    return question


def propose(stored: Question):
    """Propose a Match between the Question `save_question` just returned and `stored`."""

    def build(request: dict[str, Any]) -> dict[str, Any]:
        new_id = last_tool_result(request)["questionId"]
        body = {
            "new_question_id": new_id,
            "candidate_question_id": str(stored.id),
            "reason": "Same question: t-butyl is tert-butyl.",
        }
        return reply(tool_use("propose_match", body))

    return build


async def ask_reworded(
    auth_client: httpx.AsyncClient,
    conversation: Conversation,
    turn_sessions: TurnSessions,
    fake_anthropic: FakeAnthropic,
    stored: Question,
) -> tuple[list[tuple[str, Any]], uuid.UUID]:
    """The Teacher asks the reworded Question; the model proposes the Match. Returns the turn's
    events and the new Question's id."""
    fake_anthropic.queue(
        reply(tool_use("search_bank", {"query": REWORDED})),
        reply(tool_use("save_question", {"body_md": REWORDED})),
        propose(stored),
        # Nothing more queued: one more model call would fail the turn with an error event.
    )
    response = await auth_client.post(
        f"/conversations/{conversation.id}/messages", json={"text": REWORDED}
    )
    await turn_sessions.wait()
    events = sse_events(response.text)
    [(_, saved)] = [(n, d) for n, d in events if n == "question_saved"]
    return events, uuid.UUID(saved["questionId"])


def decision(new_id: uuid.UUID, stored: Question, choice: str, conversation: Conversation) -> dict:
    return {
        "newQuestionId": str(new_id),
        "candidateQuestionId": str(stored.id),
        "decision": choice,
        "conversationId": str(conversation.id),
    }


async def test_propose_match_ends_the_turn_with_a_match_candidate(
    auth_client, db_session: AsyncSession, conversation, turn_sessions, fake_anthropic, stored
) -> None:
    events, new_id = await ask_reworded(
        auth_client, conversation, turn_sessions, fake_anthropic, stored
    )

    assert domain(events) == ["question_saved", "match_candidate", "done"]
    [(_, candidate)] = [(n, d) for n, d in events if n == "match_candidate"]
    assert candidate["newQuestionId"] == str(new_id)
    assert candidate["candidate"]["id"] == str(stored.id)
    assert [a["status"] for a in candidate["candidate"]["answers"]] == ["verified"]
    assert len(fake_anthropic.requests) == 3  # no closing reply after propose_match
    pending = await db_session.scalar(select(DuplicateCandidate))
    assert pending is not None
    assert (pending.origin, pending.state) == (DuplicateOrigin.chat, DuplicateState.pending)
    # The history ends on the tool result, where the decision's system note can go (A29).
    last = (await history.load(db_session, conversation.id))[-1]
    assert last["role"] == "user"
    assert last["content"][0]["type"] == "tool_result"
    assert last["content"][0]["content"] == MATCH_PROPOSED


async def test_same_streams_the_verified_answer_without_a_model_call(
    auth_client, db_session: AsyncSession, conversation, turn_sessions, fake_anthropic, stored
) -> None:
    _, new_id = await ask_reworded(auth_client, conversation, turn_sessions, fake_anthropic, stored)
    calls = len(fake_anthropic.requests)

    response = await auth_client.post(
        "/match-decisions", json=decision(new_id, stored, "same", conversation)
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    assert len(fake_anthropic.requests) == calls  # no model call
    events = sse_events(response.text)
    assert events[0] == ("text_delta", {"text": matches.SAME_REPLY})
    assert domain(events) == ["answer", "done"]
    answer = events[1][1]["answer"]
    assert (answer["questionId"], answer["status"], answer["body"]) == (
        str(stored.id),
        "verified",
        VERIFIED_BODY,
    )
    new = await db_session.get(Question, new_id)
    assert new is not None and new.merged_into_id == stored.id
    stored_history = await history.load(db_session, conversation.id)
    assert stored_history[-2:] == [
        {"role": "system", "content": matches.same_note(new_id, stored.id)},
        {"role": "assistant", "content": [{"type": "text", "text": matches.SAME_REPLY}]},
    ]

    # The next message sends a history the API accepts: the system note follows a user message
    # and an assistant turn follows it.
    fake_anthropic.queue(reply("Done."))
    await auth_client.post(
        f"/conversations/{conversation.id}/messages", json={"text": "Thanks, make a paper later."}
    )
    await turn_sessions.wait()
    roles = [m["role"] for m in fake_anthropic.requests[-1]["messages"]]
    assert roles[-4:] == ["user", "system", "assistant", "user"]


async def test_different_starts_a_turn_that_drafts_with_the_candidate(
    auth_client, db_session: AsyncSession, conversation, turn_sessions, fake_anthropic, stored
) -> None:
    _, new_id = await ask_reworded(auth_client, conversation, turn_sessions, fake_anthropic, stored)
    verified_id = await db_session.scalar(select(Answer.id).where(Answer.question_id == stored.id))
    draft = {
        "question_id": str(new_id),
        "style": "step_by_step",
        "body_md": r"1. \ce{C-Br} breaks (slow). 2. Water attacks the carbocation.",
        "reference_answer_ids": [str(verified_id)],
    }
    fake_anthropic.queue(reply(tool_use("add_draft_answer", draft)), reply("Drafted it."))

    response = await auth_client.post(
        "/match-decisions", json=decision(new_id, stored, "different", conversation)
    )
    await turn_sessions.wait()

    assert response.status_code == 200, response.text
    events = sse_events(response.text)
    assert domain(events) == ["answer", "done"]
    answer = events[[n for n, _ in events].index("answer")][1]
    assert answer["answer"]["questionId"] == str(new_id)
    assert answer["answer"]["status"] == "unverified"
    assert answer["references"] == [str(verified_id)]
    [link] = (await db_session.scalars(select(QuestionLink))).all()
    assert (link.question_id, link.other_question_id) == (new_id, stored.id)
    # The new turn's first request ends with the decision's system note, after the tool result.
    first = fake_anthropic.requests[-2]["messages"]
    assert first[-1] == {"role": "system", "content": matches.different_note(new_id, stored.id)}
    assert first[-2]["role"] == "user"


async def test_a_chat_decision_needs_its_conversation(
    auth_client, conversation, turn_sessions, fake_anthropic, stored
) -> None:
    _, new_id = await ask_reworded(auth_client, conversation, turn_sessions, fake_anthropic, stored)
    body = decision(new_id, stored, "same", conversation)
    del body["conversationId"]

    response = await auth_client.post("/match-decisions", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["message"] == matches.NEEDS_CONVERSATION


async def test_a_decision_after_the_chat_moved_on_is_refused(
    auth_client, db_session: AsyncSession, conversation, turn_sessions, fake_anthropic, stored
) -> None:
    _, new_id = await ask_reworded(auth_client, conversation, turn_sessions, fake_anthropic, stored)
    fake_anthropic.queue(reply("Sure."))
    await auth_client.post(f"/conversations/{conversation.id}/messages", json={"text": "Hm."})
    await turn_sessions.wait()

    response = await auth_client.post(
        "/match-decisions", json=decision(new_id, stored, "same", conversation)
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "match_out_of_date"
    new = await db_session.get(Question, new_id)
    assert new is not None and new.merged_into_id is None


async def test_a_decision_while_a_turn_runs_is_refused(
    auth_client, db_session: AsyncSession, conversation, turn_sessions, fake_anthropic, stored
) -> None:
    _, new_id = await ask_reworded(auth_client, conversation, turn_sessions, fake_anthropic, stored)
    conversations.claim_turn(conversation.id)
    try:
        response = await auth_client.post(
            "/match-decisions", json=decision(new_id, stored, "same", conversation)
        )
    finally:
        conversations.release_turn(conversation.id)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "turn_running"
    new = await db_session.get(Question, new_id)
    assert new is not None and new.merged_into_id is None

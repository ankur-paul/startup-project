"""`POST /match-decisions` for Review's possible duplicates (T15, PLAN.md §6.4). Chat: T20."""

import pytest
from sqlalchemy import select

from app.bank.dedupe import dedupe_question
from app.bank.models import (
    Answer,
    AnswerStyle,
    DuplicateCandidate,
    DuplicateOrigin,
    DuplicateState,
    QuestionLink,
    QuestionOrigin,
    VerificationStatus,
)

IMPORT = QuestionOrigin.import_
STORED = r"Write the mechanism of the SN2 reaction of \ce{CH3CH2Br} with aqueous \ce{OH-}."
REWORDED = r"Write down the mechanism of the SN2 reaction of \ce{CH3CH2Br} with aqueous \ce{OH-}."


@pytest.fixture
async def pair(db_session, teacher, api_bank, api_action):
    """A stored Question with a Verified short Answer, and a reworded copy from an Import with an
    Unverified detailed Answer, waiting in Review as a possible duplicate."""
    stored = await api_bank.create_question(STORED, IMPORT)
    await api_bank.save_answer(api_action, stored.id, AnswerStyle.short, "SN2.", approve=True)
    new = await api_bank.create_question(REWORDED, IMPORT)
    await api_bank.import_answer(None, new.id, AnswerStyle.detailed, "Backside attack.")
    outcome = await dedupe_question(db_session, teacher.id, new.id, DuplicateOrigin.import_)
    assert outcome == "candidate"
    return stored, new


def _decision(new, stored, decision: str) -> dict:
    return {
        "newQuestionId": str(new.id),
        "candidateQuestionId": str(stored.id),
        "decision": decision,
    }


async def _verified(db_session) -> dict:
    """Answer id → Question id, for every Verified Answer."""
    rows = await db_session.execute(
        select(Answer.id, Answer.question_id).where(Answer.status == VerificationStatus.verified)
    )
    return dict(rows.all())


async def test_same_merges_and_hides_the_new_question(auth_client, db_session, pair):
    stored, new = pair
    verified_before = await _verified(db_session)

    response = await auth_client.post("/match-decisions", json=_decision(new, stored, "same"))

    assert response.status_code == 200, response.text
    question = response.json()["question"]
    assert question["id"] == str(stored.id)
    assert sorted((a["style"], a["status"]) for a in question["answers"]) == [
        ("detailed", "unverified"),
        ("short", "verified"),
    ]
    listed = [q["id"] for q in (await auth_client.get("/questions")).json()]
    assert listed == [str(stored.id)]
    assert (await auth_client.get(f"/questions/{new.id}")).status_code == 404
    review = (await auth_client.get("/review")).json()
    assert review["possibleDuplicates"] == []
    # The Verified Answer is the stored Question's own; no other Answer became Verified.
    assert await _verified(db_session) == verified_before


async def test_different_links_them_as_similar(auth_client, db_session, pair):
    stored, new = pair
    verified_before = await _verified(db_session)

    response = await auth_client.post("/match-decisions", json=_decision(new, stored, "different"))

    assert response.status_code == 200, response.text
    question = response.json()["question"]
    assert question["id"] == str(new.id)
    assert question["similarQuestionIds"] == [str(stored.id)]
    assert [(a["style"], a["status"]) for a in question["answers"]] == [("detailed", "unverified")]
    [link] = (await db_session.scalars(select(QuestionLink))).all()
    assert (link.question_id, link.other_question_id) == (new.id, stored.id)
    candidate = await db_session.scalar(select(DuplicateCandidate))
    assert candidate.state == DuplicateState.different
    listed = {q["id"] for q in (await auth_client.get("/questions")).json()}
    assert listed == {str(stored.id), str(new.id)}
    assert (await auth_client.get("/review")).json()["possibleDuplicates"] == []
    # A Verified status never appears on a Question that didn't have it (§5).
    assert await _verified(db_session) == verified_before


async def test_a_decided_pair_is_not_waiting_any_more(auth_client, pair):
    stored, new = pair
    await auth_client.post("/match-decisions", json=_decision(new, stored, "different"))

    again = await auth_client.post("/match-decisions", json=_decision(new, stored, "same"))

    assert again.status_code == 404
    assert again.json()["error"]["code"] == "not_found"


async def test_a_pair_that_was_never_a_candidate_is_not_found(auth_client, api_bank, pair):
    stored, _ = pair
    unrelated = await api_bank.create_question("What is the Cannizzaro reaction?", IMPORT)

    response = await auth_client.post("/match-decisions", json=_decision(unrelated, stored, "same"))

    assert response.status_code == 404


async def test_a_chat_candidate_needs_its_conversation(auth_client, db_session, pair):
    """Chat-origin decisions stream in their chat (tests/agent/test_match_flow.py)."""
    stored, new = pair
    candidate = await db_session.scalar(select(DuplicateCandidate))
    candidate.origin = DuplicateOrigin.chat
    await db_session.flush()

    response = await auth_client.post("/match-decisions", json=_decision(new, stored, "same"))

    assert response.status_code == 422
    assert new.merged_into_id is None

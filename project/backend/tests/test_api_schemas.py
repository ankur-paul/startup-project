"""API types speak camelCase JSON (A17); every chat event knows its SSE name."""

import json
import uuid
from datetime import UTC, datetime

import pytest

from app.agent import events
from app.api import schemas

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def _answer() -> schemas.Answer:
    return schemas.Answer(
        id=uuid.uuid4(),
        question_id=uuid.uuid4(),
        style=schemas.AnswerStyle.step_by_step,
        body="\\ce{H2O}",
        status=schemas.VerificationStatus.used_unreviewed,
        source=schemas.SourceKind.web,
        web_sources=[schemas.WebSource(title="NCERT", url="https://ncert.nic.in")],
        version=2,
        updated_at=NOW,
    )


def _question() -> schemas.Question:
    return schemas.Question(id=uuid.uuid4(), body="Q", answers=[_answer()], created_at=NOW)


def _paper() -> schemas.Paper:
    item = schemas.PaperItem(question_id=uuid.uuid4(), answer_style=schemas.AnswerStyle.short)
    return schemas.Paper(id=uuid.uuid4(), title="Test 1", items=[item], updated_at=NOW)


def test_answer_serialises_with_camel_case_keys() -> None:
    data = json.loads(_answer().model_dump_json(by_alias=True))
    keys = {"questionId", "webSources", "customStyleName", "derivedFromAnswerId", "updatedAt"}
    assert keys <= set(data)
    assert data["status"] == "used_unreviewed"
    assert data["source"] == "web"
    assert data["style"] == "step_by_step"


def test_requests_accept_camel_case() -> None:
    request = schemas.MatchDecisionRequest.model_validate(
        {
            "newQuestionId": str(uuid.uuid4()),
            "candidateQuestionId": str(uuid.uuid4()),
            "decision": "same",
        }
    )
    assert request.decision == "same"
    assert schemas.ExportRequest.model_validate({"acceptUnverified": True}).accept_unverified


@pytest.mark.parametrize(
    ("event", "name"),
    [
        (events.StatusEvent(text="Searching the web…"), "status"),
        (events.TextDeltaEvent(text="Hi"), "text_delta"),
        (
            events.MatchCandidateEvent(new_question_id=uuid.uuid4(), candidate=_question()),
            "match_candidate",
        ),
        (events.AnswerEvent(answer=_answer(), references=[uuid.uuid4()]), "answer"),
        (events.QuestionSavedEvent(question_id=uuid.uuid4()), "question_saved"),
        (
            events.PaperCreatedEvent(
                paper=_paper(),
                summary=events.PaperSummary(questions=1, verified=0, unverified=0, missing=1),
            ),
            "paper_created",
        ),
        (events.ApprovalRequestedEvent(answer_id=uuid.uuid4()), "approval_requested"),
        (events.DoneEvent(), "done"),
        (events.ErrorEvent(message="Something went wrong."), "error"),
    ],
)
def test_each_event_has_its_sse_name(event: events.ChatEvent, name: str) -> None:
    sse = event.to_sse()
    assert sse["event"] == name
    json.loads(sse["data"])  # data is JSON


def test_every_event_is_covered() -> None:
    assert len(events.ALL_EVENTS) == 9


def test_event_data_is_camel_case() -> None:
    data = json.loads(events.QuestionSavedEvent(question_id=uuid.uuid4()).to_sse()["data"])
    assert set(data) == {"questionId"}

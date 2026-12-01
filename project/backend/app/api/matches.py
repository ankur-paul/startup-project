"""The Teacher's Match decisions (`/match-decisions`). T15, T20.

Routes carry their full path; main.py includes this router with no prefix.

A decision answers one pending `duplicate_candidate`. Import origin (Review's "Possible duplicates")
returns the Question; chat origin is T20's, which streams the next turn over SSE.
"""

from fastapi import APIRouter

from app.api import schemas, serializers
from app.auth.deps import Bank, CurrentAction
from app.bank.dedupe import pending_candidate
from app.bank.models import DuplicateOrigin
from app.errors import AppError

router = APIRouter()


@router.post("/match-decisions", response_model=schemas.MatchDecisionResponse)
async def decide(
    body: schemas.MatchDecisionRequest, bank: Bank, action: CurrentAction
) -> schemas.MatchDecisionResponse:
    """`same` merges the new Question into the candidate and returns the stored Question;
    `different` links them as Similar Questions and returns the new one. 404 `not_found` when the
    pair isn't waiting for a decision."""
    candidate = await pending_candidate(
        bank.session, bank.teacher_id, body.new_question_id, body.candidate_question_id
    )
    if candidate.origin == DuplicateOrigin.chat:
        raise AppError(501, "not_yet", "Deciding a Match from chat isn't available yet.")  # T20
    if body.decision == "same":
        question = await bank.merge_question(
            action, body.new_question_id, body.candidate_question_id
        )
    else:
        question = await bank.mark_different(
            action, body.new_question_id, body.candidate_question_id
        )
    await bank.session.commit()
    return schemas.MatchDecisionResponse(
        question=await serializers.question_out(bank.session, question)
    )

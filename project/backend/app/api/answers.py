"""Answers: edit, approve, revoke, undo, versions, delete (`/answers`). T05.

Routes carry their full path; main.py includes this router with no prefix. Every status change
takes its `TeacherAction` from the session dependency and nothing else (PLAN.md §10). Each write
returns the updated `Answer`.
"""

import uuid

from fastapi import APIRouter, Response

from app.api import schemas, serializers
from app.auth.deps import Bank, CurrentAction
from app.bank.models import Answer

router = APIRouter()


async def _done(bank: Bank, answer: Answer) -> schemas.Answer:
    await bank.session.commit()
    return await serializers.answer_out_loaded(bank.session, answer)


@router.put("/answers/{answer_id}", response_model=schemas.Answer)
async def save_answer(
    answer_id: uuid.UUID, body: schemas.SaveAnswerRequest, bank: Bank, action: CurrentAction
) -> schemas.Answer:
    """Save & Approve (`approve: true`) or Save as Unverified; always a new version."""
    return await _done(bank, await bank.edit_answer(action, answer_id, body.body, body.approve))


@router.post("/answers/{answer_id}/approve", response_model=schemas.Answer)
async def approve(answer_id: uuid.UUID, bank: Bank, action: CurrentAction) -> schemas.Answer:
    return await _done(bank, await bank.approve(action, answer_id))


@router.post("/answers/{answer_id}/revoke", response_model=schemas.Answer)
async def revoke(answer_id: uuid.UUID, bank: Bank, action: CurrentAction) -> schemas.Answer:
    return await _done(bank, await bank.revoke(action, answer_id))


@router.post("/answers/{answer_id}/unapprove", response_model=schemas.Answer)
async def unapprove(answer_id: uuid.UUID, bank: Bank, action: CurrentAction) -> schemas.Answer:
    """Undo an Approve within the window (A4); 409 `undo_expired` after it."""
    return await _done(bank, await bank.undo_approve(action, answer_id))


@router.get("/answers/{answer_id}/versions", response_model=list[schemas.AnswerVersionOut])
async def versions(answer_id: uuid.UUID, bank: Bank) -> list[schemas.AnswerVersionOut]:
    """Oldest first."""
    return await serializers.versions_out(bank.session, await bank.versions(answer_id))


@router.delete("/answers/{answer_id}", status_code=204)
async def delete_answer(answer_id: uuid.UUID, bank: Bank, action: CurrentAction) -> Response:
    """For good, with its versions (A34). 409 `answer_exported` once it went out in an export."""
    await bank.delete_answer(action, answer_id)
    await bank.session.commit()
    return Response(status_code=204)

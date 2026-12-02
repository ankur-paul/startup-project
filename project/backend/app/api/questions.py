"""Questions: search, detail, tags, delete, new Answers (`/questions`, `/tags`). T05, T09, T23.

Routes carry their full path; main.py includes this router with no prefix. No business logic here:
routes call `TeacherBank` and serialise. Deleted and merged Questions answer 404.
"""

import uuid

from fastapi import APIRouter, Response

from app.agent.drafting import draft_answer
from app.api import schemas, serializers
from app.api.schemas import AnswerStyle
from app.auth.deps import Bank, CurrentAction
from app.bank.search import StatusFilter
from app.bank.service import UNSET, QuestionFilters
from app.errors import AppError

router = APIRouter()

SEARCH_LIMIT = 50


@router.get("/questions", response_model=list[schemas.Question])
async def list_questions(
    bank: Bank,
    status: StatusFilter | None = None,
    chapter: str | None = None,
    topic: str | None = None,
    style: AnswerStyle | None = None,
    q: str | None = None,
) -> list[schemas.Question]:
    """With `q`: the best `SEARCH_LIMIT` matches, best first. Without: all of them, newest first.

    `status=none`: Questions with no Answer (in `style`, if given).
    """
    filters = QuestionFilters(status=status, chapter=chapter, topic=topic, style=style)
    if q is not None and q.strip():
        questions = await bank.search(q, SEARCH_LIMIT, filters)
    else:
        questions = await bank.list_questions(filters)
    return await serializers.questions_out(bank.session, questions)


@router.get("/tags", response_model=schemas.Tags)
async def tags(bank: Bank) -> schemas.Tags:
    """The chapters and topics in use on the Teacher's live Questions, sorted: the Bank filters."""
    chapters, topics = await bank.tags()
    return schemas.Tags(chapters=chapters, topics=topics)


@router.get("/questions/{question_id}", response_model=schemas.Question)
async def get_question(question_id: uuid.UUID, bank: Bank) -> schemas.Question:
    return await serializers.question_out(bank.session, await bank.get_question(question_id))


@router.patch("/questions/{question_id}", response_model=schemas.Question)
async def update_tags(
    question_id: uuid.UUID,
    body: schemas.UpdateQuestionTagsRequest,
    bank: Bank,
    action: CurrentAction,
) -> schemas.Question:
    """Fields left out stay as they are; `"chapter": null` clears the chapter."""
    sent = body.model_fields_set
    question = await bank.update_tags(
        action,
        question_id,
        chapter=body.chapter if "chapter" in sent else UNSET,
        topics=body.topics if body.topics is not None else UNSET,
    )
    await bank.session.commit()
    return await serializers.question_out(bank.session, question)


@router.delete("/questions/{question_id}", status_code=204)
async def delete_question(question_id: uuid.UUID, bank: Bank, action: CurrentAction) -> Response:
    await bank.delete_question(action, question_id)
    await bank.session.commit()
    return Response(status_code=204)


@router.post("/questions/{question_id}/answers", response_model=schemas.Answer)
async def create_answer(
    question_id: uuid.UUID,
    body: schemas.CreateAnswerRequest,
    bank: Bank,
    action: CurrentAction,
) -> schemas.Answer:
    """The Teacher's own Answer: Save & Approve (`approve: true`) or Save as Unverified.

    With `draft: true`, "Draft with AI": an Unverified AI Answer written by one model call (T23).
    """
    if body.draft:
        answer = await draft_answer(
            bank.session, bank.teacher_id, question_id, body.style, body.custom_style_name
        )
        await bank.session.commit()
        return await serializers.answer_out_loaded(bank.session, answer)
    if body.body is None or not body.body.strip():
        raise AppError(422, "validation_error", "body: Write the Answer before saving.")
    answer = await bank.save_answer(
        action,
        question_id,
        style=body.style,
        body_md=body.body,
        approve=body.approve,
        custom_style_name=body.custom_style_name,
    )
    await bank.session.commit()
    return await serializers.answer_out_loaded(bank.session, answer)

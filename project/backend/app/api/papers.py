"""Papers, export check, export and preview (`/papers`). T11, T13.

Routes carry their full path; main.py includes this router with no prefix. No business logic here:
routes call `PaperService` and serialise. Each item's `answerId` is the Answer in its style right
now, looked up at call time (PLAN.md §4).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api import schemas
from app.auth.deps import CurrentTeacher
from app.db.session import DbSession
from app.papers.models import Paper
from app.papers.service import ItemIn, PaperService, ResolvedItem

router = APIRouter()


async def paper_service(teacher: CurrentTeacher, session: DbSession) -> PaperService:
    return PaperService(session, teacher.id)


Papers = Annotated[PaperService, Depends(paper_service)]


@router.get("/papers", response_model=list[schemas.PaperListItem])
async def list_papers(papers: Papers) -> list[schemas.PaperListItem]:
    """Most recently changed first."""
    return [
        schemas.PaperListItem(
            id=s.paper.id,
            title=s.paper.title,
            question_count=s.question_count,
            verified_count=s.verified_count,
            unverified_count=s.unverified_count,
            missing_count=s.missing_count,
            updated_at=s.paper.updated_at,
        )
        for s in await papers.list()
    ]


@router.post("/papers", response_model=schemas.Paper)
async def create_paper(body: schemas.CreatePaperRequest, papers: Papers) -> schemas.Paper:
    paper = await papers.create(body.title, _items_in(body.items))
    await papers.session.commit()
    return await _paper_out(papers, paper)


@router.get("/papers/{paper_id}", response_model=schemas.Paper)
async def get_paper(paper_id: uuid.UUID, papers: Papers) -> schemas.Paper:
    return await _paper_out(papers, await papers.get(paper_id))


@router.put("/papers/{paper_id}", response_model=schemas.Paper)
async def replace_paper(
    paper_id: uuid.UUID, body: schemas.UpdatePaperRequest, papers: Papers
) -> schemas.Paper:
    """The full item list in order: reorder, add and remove in one call."""
    paper = await papers.replace(paper_id, body.title, _items_in(body.items))
    await papers.session.commit()
    return await _paper_out(papers, paper)


@router.delete("/papers/{paper_id}", status_code=204)
async def delete_paper(paper_id: uuid.UUID, papers: Papers) -> Response:
    await papers.delete(paper_id)
    await papers.session.commit()
    return Response(status_code=204)


@router.get("/papers/{paper_id}/export-check", response_model=schemas.ExportCheckResponse)
async def export_check(paper_id: uuid.UUID, papers: Papers) -> schemas.ExportCheckResponse:
    """Items whose Answer in the chosen style is missing or not Verified, with their `answerId`
    when there is one, so the UI can open it for checking."""
    resolved = await papers.resolve_items(paper_id)
    return schemas.ExportCheckResponse(unverified=[_item_out(r) for r in resolved if r.needs_check])


@router.post("/papers/{paper_id}/export", response_model=schemas.ExportResponse)
async def export_paper(
    paper_id: uuid.UUID, body: schemas.ExportRequest, papers: Papers
) -> schemas.ExportResponse:
    """Both files, as Word or PDF (`format`). 409 `unverified_items` if an item isn't Verified
    and `acceptUnverified` is false; the list comes from `export-check`."""
    files = await papers.export(paper_id, body.accept_unverified, body.format)
    await papers.session.commit()
    return schemas.ExportResponse(
        question_paper_url=files.question_paper_url, answer_key_url=files.answer_key_url
    )


@router.get("/papers/{paper_id}/preview", response_model=schemas.PreviewResponse)
async def preview_paper(paper_id: uuid.UUID, papers: Papers) -> schemas.PreviewResponse:
    preview = await papers.preview(paper_id)
    return schemas.PreviewResponse(
        question_paper_html=preview.question_paper_html, answer_key_html=preview.answer_key_html
    )


def _items_in(items: list[schemas.PaperItemIn]) -> list[ItemIn]:
    return [ItemIn(i.question_id, i.answer_style, i.custom_style_name) for i in items]


async def _paper_out(papers: PaperService, paper: Paper) -> schemas.Paper:
    resolved = await papers.resolve_items(paper.id)
    return schemas.Paper(
        id=paper.id,
        title=paper.title,
        items=[_item_out(r) for r in resolved],
        updated_at=paper.updated_at,
    )


def _item_out(resolved: ResolvedItem) -> schemas.PaperItem:
    item = resolved.item
    return schemas.PaperItem(
        question_id=item.question_id,
        answer_style=item.style,
        custom_style_name=item.custom_style_name,
        answer_id=resolved.answer.id if resolved.answer else None,
    )

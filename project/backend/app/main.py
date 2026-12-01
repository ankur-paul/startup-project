"""The FastAPI app: `uvicorn app.main:app`.

Every area router is included here once (ASSUMPTIONS.md A18). Tickets add routes to their own
`app/api/<area>.py` and don't edit this file.
"""

from fastapi import FastAPI

from app.api import (
    admin,
    answers,
    auth,
    conversations,
    files,
    imports,
    matches,
    papers,
    questions,
    review,
    settings,
    uploads,
)
from app.config import get_settings
from app.errors import register_error_handlers
from app.middleware import OriginCheckMiddleware

ROUTERS = [
    auth.router,
    settings.router,
    conversations.router,
    questions.router,
    answers.router,
    matches.router,
    review.router,
    imports.router,
    papers.router,
    uploads.router,
    files.router,
    admin.router,
]


def create_app() -> FastAPI:
    app = FastAPI(title="Chemistry Teaching Copilot")
    app.add_middleware(OriginCheckMiddleware, allowed_origins=get_settings().ALLOWED_ORIGINS)
    register_error_handlers(app)

    for router in ROUTERS:
        app.include_router(router)

    @app.get("/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    return app


app = create_app()

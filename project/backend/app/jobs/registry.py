"""Job handlers by kind (ASSUMPTIONS.md A18).

Register a handler in a module named `jobs.py` or `*_jobs.py` anywhere under `app/`:

    @job_handler("embed_question")
    async def embed_question(session: AsyncSession, payload: dict[str, Any]) -> None: ...

The worker calls `load_handlers()` at start, which imports those modules. A handler runs inside the
worker's transaction: it doesn't commit, and if it raises, its writes are rolled back.
"""

import importlib
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

Handler = Callable[[AsyncSession, dict[str, Any]], Awaitable[None]]

_handlers: dict[str, Handler] = {}

APP_DIR = Path(__file__).resolve().parents[1]


def job_handler(kind: str) -> Callable[[Handler], Handler]:
    def register(handler: Handler) -> Handler:
        existing = _handlers.get(kind)
        if existing is not None and existing is not handler:
            raise ValueError(f"two handlers for job kind {kind!r}")
        _handlers[kind] = handler
        return handler

    return register


def get_handler(kind: str) -> Handler | None:
    return _handlers.get(kind)


def _is_jobs_name(name: str) -> bool:
    return name == "jobs" or name.endswith("_jobs")


def load_handlers() -> dict[str, Handler]:
    """Import every module under `app/` named `jobs` or `*_jobs`; returns the handlers by kind."""
    for path in sorted(APP_DIR.rglob("*.py")):
        relative = path.relative_to(APP_DIR.parent).with_suffix("")
        if "__pycache__" in relative.parts:
            continue
        if path.stem == "__init__":
            relative = relative.parent  # a package named `jobs`
        if _is_jobs_name(relative.name):
            importlib.import_module(".".join(relative.parts))
    return dict(_handlers)

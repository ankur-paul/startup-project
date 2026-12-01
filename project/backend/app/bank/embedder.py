"""Text embeddings for meaning search (PLAN.md §7, ASSUMPTIONS.md A1).

Call `embedder.get_embedder()` through the module (`from app.bank import embedder`), not a direct
import of the function: tests swap it for a fake.
"""

import asyncio
import threading
from functools import lru_cache
from typing import Any, Protocol

from app.config import get_settings


class Embedder(Protocol):
    name: str  # stored in `question.embedding_model`
    dims: int

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedder:
    """A local `fastembed` model. It loads on the first `embed`, once per process."""

    def __init__(self, model_name: str) -> None:
        from fastembed import TextEmbedding

        known = {m["model"]: m for m in TextEmbedding.list_supported_models()}
        if model_name not in known:
            raise ValueError(f"fastembed doesn't know the model {model_name!r}")
        self.name = model_name
        self.dims: int = known[model_name]["dim"]
        self._model: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                self._model = TextEmbedding(self.name)
            return self._model

    def _embed(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._load().embed(texts)]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        # The model is CPU-bound; keep it off the event loop (A18).
        return await asyncio.to_thread(self._embed, texts)


@lru_cache
def get_embedder() -> Embedder:
    return FastEmbedder(get_settings().EMBEDDING_MODEL)

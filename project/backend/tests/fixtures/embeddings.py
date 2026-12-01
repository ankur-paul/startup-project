"""Every test gets `FakeEmbedder` in place of the real model (T10). A test that needs the real one
is marked `slow` and calls `FastEmbedder` itself.
"""

import hashlib
import math
import re

import pytest

from app.bank import embedder
from app.bank.models import EMBEDDING_DIMS


class FakeEmbedder:
    """Deterministic vectors: each word adds weight to a few hashed dimensions, so texts that share
    words are close. Not meaning, but enough to test ranking by distance.
    """

    name = "fake-embedder"
    dims = EMBEDDING_DIMS

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self.vector(text) for text in texts]

    def vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dims
        for word in re.findall(r"\w+", text.lower()):
            digest = hashlib.sha256(word.encode()).digest()
            for i in range(0, 6, 2):
                vector[int.from_bytes(digest[i : i + 2]) % self.dims] += 1.0
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        vector = [x / norm for x in vector]
        if not any(vector):
            vector[0] = 1.0  # cosine distance is undefined for a zero vector
        return vector


@pytest.fixture(autouse=True)
def fake_embedder(monkeypatch: pytest.MonkeyPatch) -> FakeEmbedder:
    fake = FakeEmbedder()
    monkeypatch.setattr(embedder, "get_embedder", lambda: fake)
    return fake

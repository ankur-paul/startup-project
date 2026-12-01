# T10 — Embeddings and meaning search
**Status:** DONE
**Prereqs:** T07, T09 · **Branch:** t10-embeddings

## Goal
Search finds Questions by meaning, not only by shared words. Every saved or edited Question gets an embedding in the
background. Closes M2 (PLAN.md §7, ASSUMPTIONS.md A1).

## Scope / files
Paths under `project/backend/`.
- `app/bank/embedder.py`: `class Embedder(Protocol)` with `name: str`, `dims: int`,
  `async def embed(texts: list[str]) -> list[list[float]]`; `FastEmbedder` using `fastembed.TextEmbedding(
  settings.EMBEDDING_MODEL)` (run in `asyncio.to_thread`, model loaded once per process); `get_embedder()`.
- `app/bank/embed_jobs.py`: `@job_handler("embed_question")`: embeds `body_md` and sets `embedding` and
  `embedding_model`.
- `app/bank/hooks.py`: in `on_question_saved`, enqueue `embed_question` (the first line of the function body).
- `app/bank/search.py`: implement `vector_leg`: cosine distance (`<=>`) on `embedding` for Questions whose
  `embedding_model` matches the current embedder; the query is embedded in the API process.
- `app/cli.py` under `# --- dev ---`: `reembed-all` (enqueues a job per Question; used after a model switch).
- Dockerfile: pre-download the model at build time so the first job doesn't stall.

## Details
- Tests use a `FakeEmbedder` (deterministic hash-based vectors) installed via `get_embedder` override; one test
  marked `slow` runs the real model.
- Done as built: `FakeEmbedder` lives in `tests/fixtures/embeddings.py` as an autouse fixture that monkeypatches
  `embedder.get_embedder`, so no test loads the real model by accident; callers use `embedder.get_embedder()`
  through the module for that reason.
- Done as built: `pyproject.toml` registers the `slow` marker and deselects it by default; run it with
  `pytest -m slow`.
- Done as built: nothing edits a Question's body yet, so only creates enqueue `embed_question` today. Whatever
  adds a body edit must call `hooks.on_question_saved`.
- Done as built: `reembed-all` queues every Question, deleted and merged ones too, so a restored Question never
  keeps an old model's vector.
- Done as built: the vector leg has no distance cutoff. A query with nothing related in the bank still returns
  the nearest Questions (`Nernst equation` finds the Kc and aldol Questions), where T09 returned none.

## Tests
- `tests/bank/test_embeddings.py`: saving a Question enqueues `embed_question`; the handler fills both columns;
  `vector_leg` ranks by distance with the fake embedder; Questions with another `embedding_model` are skipped.
- `slow`: the real model returns 384 dims.

## Check
After `seed-demo` and the worker has run: `GET /questions?q=how fast does an alkyl halide react in water` (no
keyword overlap with the SN1 Question's wording) returns the SN1 Question in the top 3.

## Done when
- [x] Saved and edited Questions get embeddings from the worker
- [x] Vector leg is part of the fused ranking
- [x] `reembed-all` exists
- [x] Committed: `T10: embeddings and meaning search`

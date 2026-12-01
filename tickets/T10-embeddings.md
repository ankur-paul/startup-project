# T10 — Embeddings and meaning search
**Status:** IN PROGRESS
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

## Tests
- `tests/bank/test_embeddings.py`: saving a Question enqueues `embed_question`; the handler fills both columns;
  `vector_leg` ranks by distance with the fake embedder; Questions with another `embedding_model` are skipped.
- `slow`: the real model returns 384 dims.

## Check
After `seed-demo` and the worker has run: `GET /questions?q=how fast does an alkyl halide react in water` (no
keyword overlap with the SN1 Question's wording) returns the SN1 Question in the top 3.

## Done when
- [ ] Saved and edited Questions get embeddings from the worker
- [ ] Vector leg is part of the fused ranking
- [ ] `reembed-all` exists
- [ ] Committed: `T10: embeddings and meaning search`

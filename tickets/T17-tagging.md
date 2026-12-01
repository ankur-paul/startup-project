# T17 — Tag chapter and topics in the background
**Status:** DONE
**Prereqs:** T06, T10 · **Branch:** t17-tagging

## Goal
Every Question gets a chapter and topics without the Teacher typing them, so Bank filters work after an Import.
Tags aren't verified and the Teacher can edit them (PLAN.md §8 step 5).

## Scope / files
Paths under `project/backend/app/bank/`.
- `tagging.py`: `class Tags(BaseModel)`: `chapter: str`, `topics: list[str]` (max 4). `async def tag(session,
  question) -> Tags` via `llm.parse(purpose="tagging", …)`, with a fixed list of chapter names for the Indian
  senior-secondary chemistry syllabus in the prompt so chapters stay consistent; topics are free text.
- `tag_jobs.py`: `@job_handler("tag_question")`: skips Questions whose tags the Teacher set by hand (add nothing to
  the schema: skip when `chapter` is already set).
- `hooks.py`: in `on_question_saved`, enqueue `tag_question` on the line **after** the `embed_question` enqueue.

## Details
- Ordering prereq T10: both T10 and T17 add a line to the same spot in `on_question_saved`.
- Batch nothing in v1; one call per Question is fine at trial size.
- Done as built:
  - `chapter` is a `Literal` of 30 NCERT Class 11/12 chapter titles (`tagging.CHAPTERS`), so the output schema
    enforces the list as an enum, not just the prompt. It keeps the chapters the 2023 rationalised syllabus
    dropped (the Teacher's older files have them) and adds `"Other"` for lab and general questions.
  - The API can't enforce a list length, so a validator trims `topics` to 4 (and drops blanks and repeats)
    instead of failing the job.
  - Tagging runs at effort `low`: it's a short classification.
  - The handler re-checks `chapter IS NULL` in its `UPDATE`, so tags the Teacher sets while the model is
    answering still win. It also skips deleted and merged Questions.
  - "Edited Questions": a Question's body can't be edited in v1, so `on_question_saved` runs on create only;
    editing tags never re-tags.
  - Check: T14's Import isn't merged yet, so instead four Questions were created against the test database and
    the worker ran with the real model (all rolled back). Both haloalkane Questions got `Haloalkanes and
    Haloarenes`, and the chapter filter returned exactly those two.

## Tests
- `tests/bank/test_tagging.py`: with `fake_anthropic`, saving a Question enqueues `tag_question`; the handler sets
  chapter and topics; a Question with a chapter already set is left alone.

## Check
Import a fixture file; after the worker runs, `GET /questions?chapter=Haloalkanes and Haloarenes` returns the
haloalkane Questions.

## Done when
- [x] New and edited Questions get chapter and topics from the worker
- [x] Hand-set tags are never overwritten
- [x] Committed: `T17: tagging`

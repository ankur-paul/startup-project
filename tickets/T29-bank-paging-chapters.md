# T29 — Bank API: paging and chapters
**Status:** DONE
**Prereqs:** — · **Branch:** t29-bank-paging-chapters

## Goal
`GET /questions` returns every Question in the bank, with every Answer's text. That's fine with 15 Questions, but slow
once the Teacher has imported years of Word files. This ticket adds paging and a chapter summary, so T32 can show
the Bank as chapter sections that load 50 Questions at a time.

This is part 1 of the Bank cleanup: T29 → T32, with T30 and T31 running beside them. The spec is in
`project/frontend/PLAN.md` §5.3 and §8, and `project/backend/ASSUMPTIONS.md` A38 and A39.

## Scope / files
Backend:
- `app/api/questions.py` `list_questions`: optional `limit: int | None = Query(None, ge=1, le=100)` and
  `offset: int = Query(0, ge=0)`. Without `q`, pass them to `bank.list_questions`. With `q`, leave search as it is
  (the best `SEARCH_LIMIT`) and ignore `limit`/`offset`.
- `no_chapter: bool = False` on `list_questions`: only Questions with no chapter, for T32's "No chapter" section (A42).
  Add it to `search.QuestionFilters` (and `matching`) so search and list both honour it. Given with `chapter`, 422.
- `app/bank/service.py` `TeacherBank.list_questions(filters, limit=None, offset=0)`: same order (newest first, then
  id), with `.limit()`/`.offset()` when `limit` is given.
- New `GET /chapters` in `app/api/questions.py`, next to `GET /tags`, returning `list[schemas.ChapterSummary]`.
  - `schemas.ChapterSummary`: `chapter: str | None`, `question_count: int`, `to_check_count: int` (camelCase on the
    wire, like every other schema).
  - `TeacherBank.chapter_summaries()`: one grouped query over `search.live(teacher_id)`.
  - `to_check_count` counts Questions with no Answers, or with any Answer that is Unverified or Used Unreviewed (A36,
    A39). Reuse what `search.matching` does for `status="none"` and for status filters, rather than writing new
    rules for "has an Answer with status X".
  - Sorted by chapter ignoring case (like `_sorted_tags`), with `None` last.

Frontend contract (no UI change in this ticket):
- `src/lib/types.ts`: `QuestionFilters` gains `limit?: number; offset?: number; noChapter?: boolean`. Add
  `interface ChapterSummary { chapter: string | null; questionCount: number; toCheckCount: number }`.
- `src/lib/api.ts`: `questions` sends `limit`, `offset` and `no_chapter=true` when `noChapter` is set. Add `chapters: () => request<ChapterSummary[]>('GET', '/chapters')`.
- `src/lib/queries.ts`: `keys.chapters = ['chapters']`, `useChapters()`, and add `'chapters'` to `BANK_ROOTS` so
  approving, editing or deleting refreshes the counts.
- `src/mocks/handlers.ts`: `/questions` honours `no_chapter` and slices by `limit`/`offset` when `limit` is given, and a new `/chapters`
  handler computed from `liveQuestions()`. Mock mode has to behave like the real API.
- `src/pages/PaperBuilder.tsx` `AddPanel`: `useQuestions({ q: q || undefined, limit: 50 })` (A38).

## Details
- Without `limit` the response is exactly what it is today, so the Bank, chat tools and every existing test keep
  working until T32 switches the Bank over.
- `offset` without `limit` is allowed and skips rows. That isn't useful, but it isn't an error either.
- The PLAN §8 rows for both endpoints are already written. If you build anything differently, update them.
- Done as built: `search.has_answer()` and `search.needs_attention()` are the shared "has an Answer with
  status X" rules; `matching` and `chapter_summaries` both use them. The mock `/questions` also caps a search at the
  best 50, like the real one. The Add questions panel was checked against the real API (local Postgres, demo seed)
  rather than mock mode, because the browser used for the check couldn't register MSW's service worker.

## Tests
- `tests/api/test_questions.py`: `limit=2&offset=2` returns the 3rd and 4th newest; `limit=0` and `limit=101` are 422;
  with `q`, `limit` is ignored; without `limit`, nothing changes; `no_chapter=true` returns only Questions with no
  chapter, and with `chapter` it's 422.
- `tests/api/test_questions.py` (or `tests/bank/test_service.py`) for `/chapters`: the counts, the `None` chapter last,
  ordering that ignores case, deleted and merged Questions not counted, another Teacher's Questions not counted, and a
  Question with one Verified and one Unverified Answer counted in `to_check_count`.

## Check
`docker compose exec api pytest -q` passes. With the demo seed loaded:
`curl -b <session cookie> 'localhost:8000/questions?limit=2&offset=2'` returns two Questions, and
`curl … localhost:8000/chapters` lists chapters with counts. In mock mode (`npm run dev:mock`), the Paper builder's
Add questions panel still lists Questions.

## Done when
- [x] `GET /questions` takes `limit`, `offset` and `no_chapter`; `GET /chapters` exists, with tests
- [x] `api.chapters`, `useChapters` and the `limit`/`offset` filters exist in the frontend, and the mock server serves both
- [x] The Add questions panel asks for `limit=50`
- [x] Backend tests, frontend build, lint and tests pass
- [x] Committed: `T29: Bank paging and GET /chapters`

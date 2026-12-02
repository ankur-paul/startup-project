# T16 — Import other formats with AI extraction
**Status:** IN PROGRESS
**Prereqs:** T06, T15 · **Branch:** t16-import-other-format

## Goal
The Teacher can import any of their past Word files, not just ours: the AI pulls out Questions and Answers in the
Teacher's own wording, and they wait in Review for Accept or Discard. Closes the M4 demo: past files → a searchable
bank (PLAN.md §8 step 3).

## Scope / files
Paths under `project/backend/`.
- `tests/fixtures/imports/make_fixtures.py` (A14): writes 3 made-up Teacher-style files with `python-docx`:
  numbered Questions with answers below ("Ans."), a table layout, and a Questions-only worksheet; formulas typed
  with real subscript runs; one image. Commit the generated `.docx` files next to it.
- `app/imports/extract.py`:
  - `class ExtractedItem(BaseModel)`: `question_md: str`, `answer_md: str | None`, `style_guess: AnswerStyle`.
    `class Extraction(BaseModel)`: `items: list[ExtractedItem]`.
  - `split_chunks(md) -> list[str]`: split Pandoc Markdown at headings into chunks of roughly 6–10 pages
    (~3,000–5,000 words), never inside a Question.
  - `async def extract(session, md_chunk) -> Extraction` via `llm.parse(purpose="import_extract", …)` with a prompt
    that says: keep the Teacher's wording exactly, only restructure, write formulas as `\ce{}`, don't invent
    answers.
- `app/imports/pipeline.py`: replace the `extract_other` placeholder: Pandoc → Markdown with images extracted to
  `uploads/`, `chem.pandoc_to_ce`, chunks → `extract` → `import_result` rows (`pending`); `needsReview` count.
- `app/api/imports.py`: `POST /import-results/{id}/accept` (body may carry edited `questionMd`/`answerMd`;
  creates the Question and Answer with the file's status, then runs `dedupe_question`) and
  `POST /import-results/{id}/discard`. Add them after `GET /imports/{id}`.

## Details
- Tests use `fake_anthropic` with a queued `Extraction`; one test marked `eval` calls the real API on the fixtures.
- If the real Teacher files arrive later, add them next to the generated ones and rerun the `eval` test.

## Tests
- `tests/imports/test_extract.py`: chunking never splits a Question; a fake extraction becomes `pending` results;
  accept creates Question + Answer with the right status; discard hides it; an edited accept uses the edited
  text.
- `eval` (manual, costs money): real extraction on the fixtures finds every Question with wording unchanged.

## Check
`curl -b jar -F files=@tests/fixtures/imports/numbered_with_answers.docx -F ownCheckedWork=true …/imports`; after
the worker runs, `GET /review` lists the extracted items under `importResults`; accepting one makes it appear in
`GET /questions` as `verified`.

## Done when
- [ ] Fixture files and their generator are committed
- [ ] Other-format files become pending import results through the AI
- [ ] Accept and Discard work, and Accept dedupes
- [ ] Committed: `T16: import other formats`

# T14 — Import our own format, with the round-trip test
**Status:** IN PROGRESS
**Prereqs:** T07, T13 · **Branch:** t14-import-own-format

## Goal
The Teacher uploads Word files; files in our own exported format go straight into the bank with the status the
Teacher chose per file, and progress and a summary are visible. Exporting a Paper and importing it gives the same
Questions and Answers back. Part 1 of M4 (PLAN.md §8).

## Scope / files
Paths under `project/backend/app/imports/`.
- `safety.py`: accept only `.docx` (zip with `word/document.xml`), max `MAX_UPLOAD_MB`, total uncompressed size
  max `MAX_UNZIPPED_MB`; never run macros (we only parse). Raise `AppError(400, "unreadable_file", …)` with a plain
  reason.
- `own_format.py`: `is_own_format(path) -> bool` (`cc-format` property and the `CC …` styles);
  `read_own(path) -> list[ParsedItem(question_md, answers: list[(style, custom_style_name, body_md)])]`: walk
  paragraphs by style with `python-docx`, convert each block to Markdown with Pandoc, then `chem.pandoc_to_ce`.
- `pipeline.py`: `async def run_import(session, job_id)` with these steps, each its own function so later tickets
  fill one each:
  1. `detect_format(job)`;
  2. own → `store_own(job, items)` (via `TeacherBank.create_question` / `save_answer`, `import_checked` or
     `import_unchecked` status from `own_checked_work`);
  3. other → `extract_other(job)`: for now sets the job `state='failed'` with error "Only our own format is
     supported yet" (T16 replaces it);
  4. `dedupe(job, question_ids)`: no-op for now (T15 fills it);
  5. `write_summary(job)` → `{questionsAdded, possibleDuplicates, needsReview, unreadable}`.
- `jobs.py`: `@job_handler("import_file")` → `run_import`.
- `app/api/imports.py`: `POST /imports` (multipart: `files[]` and `ownCheckedWork[]` booleans in the same order)
  stores each file under `storage_path("imports", …)`, creates one `import_job` and one `import_file` job per file,
  returns the job ids; `GET /imports/{id}` → state, summary, error.

## Details
- Own-format detection is exact; anything else goes to `extract_other`.
- Imported Answers keep `source='import'`.

## Tests
- `tests/imports/test_round_trip.py`: seed a bank, export a Paper (T13), import the Answer Key file into an empty
  bank, compare Questions and Answers (text, style, chemistry) with the originals. Both checkbox values give the
  right statuses.
- `tests/imports/test_safety.py`: `.pdf` renamed to `.docx` → unreadable; a zip bomb over the limit → unreadable;
  oversize file → refused.
- `tests/api/test_imports.py`: upload two files → two jobs; after the worker handler runs, `GET /imports/{id}`
  shows the summary.

## Check
Export a Paper, then `curl -b jar -F files=@answer_key.docx -F ownCheckedWork=true localhost:8000/imports`;
after the worker runs, `GET /imports/<id>` → `{"state":"done","summary":{"questionsAdded":N,…}}` and the Questions
appear in `GET /questions`.

## Done when
- [ ] Upload with per-file flag, job, and summary work end to end
- [ ] Own-format reader passes the round-trip test
- [ ] File type and size limits are enforced
- [ ] `pipeline.py` has the five step functions, with `extract_other` and `dedupe` as placeholders
- [ ] Committed: `T14: import own format`

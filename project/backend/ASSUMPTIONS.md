# Backend Assumptions

Defaults chosen where `PLAN.md` left a detail open. Each one was approved with a ticket pass. Tickets cite them by
number (`A7`). To change one, edit it here and in the tickets that cite it; never renumber.

## Pass 1: backend tickets T01–T26 (approved 2026-12-01)

**A1. Embeddings: local model.** `fastembed` with `BAAI/bge-small-en-v1.5` (384 dimensions), run in the worker.
`question.embedding` is `vector(384)` and `question.embedding_model` (text) stores the model name, so switching
models means re-embedding. No ANN index in v1: an exact scan is fast enough at trial size. Closes PLAN §13
"Embedding model".

**A2. The agent can't modify a Verified or Used Unreviewed Answer** (PLAN §13 option a). It explains, and the
Teacher uses Edit.

**A3. Model and effort.** `claude-opus-5-5` everywhere, including tagging and import extraction. Chat effort
is `medium` (`EFFORT` setting), decided by the T24 eval: 27/27 cases passed at both `medium` and `high`, and `high`
only added 7% more output tokens and 3% more time (results in `evals/results/2026-12-02-*.json`).

**A4. Undo window for Approve: 5 minutes** (`UNDO_WINDOW_SECONDS=300`). `POST /answers/:id/unapprove` works only
when the Answer's latest `verification_event` is an `approve` made within the window; otherwise `409` with code
`undo_expired`.

**A5. File storage on a disk volume.** `STORAGE_DIR` holds `uploads/`, `exports/` and `imports/`.
`app/storage.py` gives `storage_path(area, name)` and `file_url(area, name)`; files are served at
`GET /files/{area}/{name}`, behind the session.

**A6. Hosting: one AWS Lightsail instance in Mumbai runs the whole app** (decided in T26, 2026-12-17). Docker
Compose runs Postgres with pgvector, the API, the worker and Caddy, which serves the frontend and gets the HTTPS
certificate. Frontend and API share one origin (A43). The Teacher is in India, so Mumbai. No Vercel: one machine,
one link, and no proxy between the browser and the chat stream. `docs/deploy.md` has the steps (approved 2026-12-17).

**A7. Tooling and tests.** `uv`, `ruff`, Python 3.12, `pytest` + `pytest-asyncio`. Tests use the database
`copilot_test` in the compose Postgres, migrated with Alembic once per test session; each test runs in a
transaction that is rolled back.

**A8. Async throughout.** SQLAlchemy 2.0 asyncio with `asyncpg`, `AsyncAnthropic`, `@beta_async_tool`. Blocking
work (Pandoc, `python-docx`, `fastembed`) runs in `asyncio.to_thread`.

**A9. No `POST /questions`.** The frontend has no "new Question" screen: Questions come from chat and Import. A dev
CLI `seed-demo` fills a local bank for testing.

**A10. Contract additions** (T02 writes them into `../frontend/PLAN.md` §8): `POST /auth/password`
`{ currentPassword, newPassword }`, and the error format `{ "error": { "code", "message" } }`.

**A11. `/admin/metrics`** is guarded by an `X-Admin-Token` header equal to the `ADMIN_TOKEN` setting, not by the
Teacher's session.

**A12. Conversation cap: 200 messages.** Past it, `POST /conversations/:id/messages` returns `409` with code
`conversation_too_long` and the message "This chat is long. Start a new chat to keep going."

**A13. Duplicates.** Identical normalised text: automatic merge. Otherwise, if the top fused search candidate has
`pg_trgm` similarity ≥ `NEAR_DUP_TRIGRAM` (default 0.6) on `normalized_text`, create a `duplicate_candidate`.

**A14. Import fixtures are generated.** No real Teacher files yet: `tests/fixtures/imports/make_fixtures.py`
writes made-up "other format" `.docx` files. Real files replace them when they arrive.

**A15. "Draft with AI" outside chat** is one model call with the chat system prompt and `search_bank` results as
references. No conversation is stored; the draft goes through `AgentBank.add_draft_answer`.

**A16. Jobs.** 3 attempts, backoff `10s × 2^attempt`. The worker polls every second with
`SELECT … FOR UPDATE SKIP LOCKED`.

**A17. IDs and JSON.** UUID v4 ids, `timestamptz` in UTC, camelCase JSON in the API (Pydantic `to_camel` alias).

**A18. Shared seams, fixed up front so parallel tickets don't collide:**

- `app/main.py` registers a router from every `app/api/<area>.py` (T01). Tickets fill in their own area file.
- Every dependency is in `pyproject.toml` from T01, and every setting is in `app/config.py`.
- All tables and indexes come from the single T02 migration. No other ticket adds a migration unless its Scope says
  so.
- `tests/conftest.py` auto-loads every `tests/fixtures/*.py` as a pytest plugin (T01).
- `app/cli.py` has one section comment per area (`# --- auth ---`, `# --- dev ---`, `# --- llm ---`); commands go
  under their own section.
- Job handlers register with `@job_handler("kind")` in modules named `jobs.py` or `*_jobs.py`; the worker
  auto-imports them (T07).
- `app/bank/hooks.py` `on_question_saved(session, question_id)` is called on every Question create or edit (T04).
- API request and response types live in `app/api/schemas.py`, SSE event types in `app/agent/events.py` (T02).

## Pass 2: trial metrics, T25 (approved 2026-12-01)

**A19. Metrics count days and weeks in `Asia/Kolkata`.** Timestamps stay UTC (A17); the metric views convert them
before taking the date, so an evening session isn't split across two days. Weeks start on Monday.

**A20. Cache writes cost 1.25 × the input price** (Anthropic's 5-minute cache write rate). There is no separate
setting; `/admin/metrics` derives it from `PRICE_INPUT_PER_MTOK`.

**A21. Reuse counts each Answer once per Paper per week.** Exporting the same Paper again that week (say, after a
typo fix) doesn't add to the count; the Answer counts as Verified if any of those exports had it Verified.

## Pass 3: search, T09 (approved 2026-12-01)

**A22. The fuzzy search leg scores with `word_similarity`, threshold 0.6.** `similarity(normalized_text, q)` compares
a short query against a whole Question, so `t-butyl bromide` scores 0.16 against the tert-butyl bromide Question and
`\ce{CH3CH2Br}` 0.12 against the SN2 one: both below T09's original 0.2. `word_similarity(normalize(q),
normalized_text)` matches the query against the best stretch of the Question (0.87 and 1.0); 0.6 is pg_trgm's
default and keeps out the demo data's noise (0.56 at most). It uses the same GIN index through `<%`. Question vs
Question similarity for duplicates (A13, `trigram_similarity`) stays whole-text `similarity`.

## Pass 4: import, T14 (approved 2026-12-01)

**A23. A checked Import gets its `TeacherAction` from the `import_job` row.** The import runs in the worker, with no
request to issue a `TeacherAction` from. `app/bank/actions.py` gives `checked_import_action(session, import_job_id)`:
it loads the job from the database and issues a `TeacherAction` for the job's Teacher only when `own_checked_work` is
true. Only the logged-in `POST /imports` writes that row, so the checkbox at upload is the Teacher's action (PLAN §5).
Agent code never calls it; `tests/bank/test_teacher_action.py` scans for it. `TeacherBank.import_answer` takes that
action (Verified, `import_checked`) or `None` (Unverified, `import_unchecked`).

## Pass 5: duplicates and Review, T15 (approved 2026-12-01)

**A24. A new Question is checked only against older ones.** `dedupe_question` looks for an identical text, and for
the top fused candidate, among live Questions created before it. Two copies in one Import pair up once: the newer
points at the older.

**A25. The automatic merge needs identical text.** `TeacherBank.merge_question(None, …)` is the system actor of the
Import merge, and it refuses (403) unless both Questions have the same `normalized_text`. A Teacher's Same decision
passes a `TeacherAction` and may merge different wordings. So no merge the Teacher didn't confirm can move a Verified
Answer onto a reworded Question.

**A26. Review's "Possible duplicates" lists only import-origin candidates.** Pending, with both Questions live.
Chat-origin ones are decided in chat (T20, A29).

**A27. A Match decision returns the Question the Teacher keeps working with.** Same returns the stored Question (with
any Answers that moved to it); Different returns the new Question (with the candidate in `similarQuestionIds`).

**A28. `answersToCheck` breaks time ties by file order, then style.** Used Unreviewed first, then oldest Answer
first. Answers from one Import share `created_at` (one transaction), so ties fall back to the Question's
`created_at` (file order), then Answer Style.

## Pass 6: Match flow in chat, T20 (approved 2026-12-02)

**A29. A chat Match decision keeps every mid-conversation system message where the API accepts it.** The API takes a
`system` message only right after a `user` message, and only as the last message or followed by an `assistant` turn.
So:
- the turn ends as soon as `propose_match`'s tool result is stored, with no closing model call, and the history
  ends on that `user` (tool result) message;
- **Different** appends the system note and starts a new turn, whose reply follows the note;
- **Same** appends the system note, then a fixed `assistant` text line (no model call) saying the stored Verified
  Answer is shown, so the Teacher's next message never lands straight after a system message.

**A30. A chat Match decision is refused once the chat has moved on.** If the Teacher sends another message instead of
picking Same or Different, the chat no longer ends on the `propose_match` result, and a `system` note there would
make the API reject every later request in that chat. So `POST /match-decisions` answers 409 `match_out_of_date`
and changes nothing; the candidate stays pending.

## Pass 7: chat review fixes, T27 (approved 2026-12-02)

**A31. Web search is called directly, with no code execution.** `web_search_20260209` defaults to
`allowed_callers: ["code_execution_20260120"]` (dynamic filtering): the API gives the model a code execution
sandbox for the request, and anything the model copies to `$OUTPUT_DIR` there goes to the Anthropic Files API. Asked
for "two PDFs", the model wrote them with reportlab and told the Teacher they were attached, but the app never shows
those files. We set `allowed_callers: ["direct"]`, which turns dynamic filtering off, so the model has no sandbox and
can't make files. Same tool version and search price ($10 per 1,000 searches). The cost: every search's full results
go into the context instead of the filtered part, so a turn that searches uses more input tokens, and those results
stay in the chat's history (cached on later requests). `max_uses` now counts every search in the turn. Changes PLAN.md
§6.1's web search tool. The Teacher's files are a Paper's Word export; the system prompt says so.

**A32. One chat runs one turn at a time.** A message or chat Match decision sent while a turn is running in that chat
gets 409 `turn_running`. Two turns writing one history would interleave tool calls and results, which the API then
rejects on every later request. The check lives in the API process, which is enough while the API is one uvicorn
process; more processes would need a database lock.

**A33. A stored chat is rebuilt from its history for display.** `GET /conversations/{id}` returns the Teacher's
messages (`user`) and, for each, one `assistant` message with everything until the Teacher's next message, as the
chat shows it live. Each `assistant` message has `events` (`{"type": <SSE event name>, ...data}`) rebuilt from the
stored tool calls, with Questions, Answers and Papers as they are now; nothing extra is stored. A turn that left
nothing (a refusal or a failed call) shows a "no reply was saved" error; a cut-off reply shows the cut-off error. The
contract in `../frontend/PLAN.md` §8 gains `events`.

**A34. Deleting an Answer removes it for good, unless it went out to students.** `DELETE /answers/:id` (204) deletes
the Answer row; its versions and verification events go with it (`ON DELETE CASCADE`). It's refused with 409
`answer_exported` when any `paper_export` lists the Answer, or it's Used Unreviewed: `paper_export` is the record of
what students got (PLAN §4), so the Answer and its versions must stay. The Teacher can Edit or Revoke it instead, and
deleting the Paper (which deletes its exports) makes it deletable again unless it's Used Unreviewed. A Paper item in
its style shows as missing until the Teacher writes a new one; a Derived Answer of it keeps its text and loses
`derivedFromAnswerId`. Another Teacher's Answer is 404. No soft delete: an Answer has no `deleted_at`, and a deleted
one has no use the export rule doesn't already cover.

**A35. A file is served only to the Teacher it belongs to.** `GET /files/uploads/{name}` needs an `upload` row of the
Teacher's with that name; `GET /files/exports/{name}` needs a `paper_export` of one of their Papers. Anything else is
404, like a missing file, so another Teacher's file names can't be probed. A file with no row (an export of a deleted
Paper) is no longer served.

## Pass 8: Bank cleanup, T29–T32 (approved 2026-12-15)

**A36. A Bank row shows the status that most needs attention.** The row's badge is the first of these that applies:
Used Unreviewed, Unverified, Needs an answer (only when the Question has no Answers at all), Verified. Before this
it showed the best status, so a Question with a Verified Step-by-step Answer and an Unverified Short one looked done.
Under the Question text, the row lists each Answer Style with its status icon (icon only, the status word for
screen readers, like the Question page's style tabs): built-in styles in `BUILT_IN_STYLES` order, then custom ones,
at most three, then "+N". This replaces "2 answers".

**A37. Verified is the quiet badge.** The Verified badge has no fill: green icon and word on whatever is behind it.
Unverified, Used Unreviewed and Needs an answer keep their filled pills, so the eye goes to what needs work. It
applies everywhere `StatusBadge` is used. `scripts/check-contrast.mjs` checks `verified-fg` on `bg`, `surface` and
`surface-2` in both themes.

**A38. The Bank list comes in pages of 50.** `GET /questions` takes optional `limit` (1–100) and `offset` (0 or
more). Without `limit` it returns every match as before. The Bank asks for 50 at a time and shows a **Show more**
button (not infinite scroll) while the last page was full. With `q`, search still returns the best 50 and the Bank
shows no Show more. The Paper builder's Add questions panel asks for `limit=50`. Paging is by offset, newest first:
a Question added while the Teacher browses can shift one row, which is fine for one Teacher.

**A39. `GET /chapters` gives the chapter view its headings.** It returns
`[{ chapter: string | null, questionCount: number, toCheckCount: number }]` for live Questions, sorted by chapter
ignoring case, with `null` (shown as "No chapter") last. `toCheckCount` counts Questions whose A36 status isn't
Verified. Chapters with no live Questions don't appear.

**A40. Browsing the Bank shows chapters; searching shows one list.** With the search box and every filter empty,
the Bank shows one closed section per chapter. Opening a section loads that chapter's Questions, newest first, 50 at
a time. The open chapters are kept in the URL (`?open=Haloalkanes&open=Electrochemistry`), so the Question page's
Back link brings them back open. Any search text or filter replaces the sections with one flat list, as before.

**A41. A chapter heading shows its count, and what needs attention.** Each heading shows the chapter name, the
Question count in grey, and "N need attention" in the Unverified colour only when N is above zero. The grey count
bends PLAN §2 rule 4 on purpose: it tells the Teacher how big a chapter is before opening it.

**A42. `no_chapter=true` asks for Questions with no chapter.** `GET /questions` takes `no_chapter: bool` (default
false), so the Bank's "No chapter" section (A40) can load its Questions. It's a field of `search.QuestionFilters`, so
search and list both honour it. Sending it together with `chapter` is 422. Added after the T29–T32 split was approved
(approved 2026-12-15).

**A43. Caddy, not FastAPI, serves the frontend.** The frontend's own paths (`/papers`, `/settings`) are also API
paths, so one server can't serve both at the root. Caddy routes like the Vite dev proxy: `/api/*` to FastAPI with
the prefix stripped, `/files/*` to FastAPI unchanged, everything else to the built frontend with `index.html` as the
fallback. `FRONTEND_DIST` is removed. Changes T26's Scope (approved 2026-12-17).

**A44. The demo account stands in for the Teacher's for now.** `demo@example.com` on the live site, its bank filled
with `seed-demo` and one Paper, is the account the trial starts with. The real Teacher's account is made with
`create-teacher` when they're known. Backups are Lightsail's daily snapshots; the nightly dump in `docs/deploy.md` is
optional (approved 2026-12-17).

# Backend Plan: Chemistry Teaching Copilot

The build plan for the backend. Read it with:

- `../../GLOSSARY.md`: domain terms. Use them in code too (`Question`, `Answer`, `AnswerStyle`, `VerificationStatus`, `Paper`, …).
- `../../docs/adr/`: the decisions behind this plan. **ADR 0001 (only the Teacher verifies) is the rule the backend exists to enforce.**
- `ASSUMPTIONS.md`: defaults approved with each ticket pass (A1, A2, …). Tickets cite them.
- `../frontend/PLAN.md` §8: the proposed API contract the frontend is building against. The backend owns the contract. If you change it, update that section.

## 1. What the backend does

1. Stores the Teacher's **Answer Bank** (Questions, Answers, versions, Verification Status) and enforces the verification rules.
2. Runs the **chat agent** (Claude via the Anthropic Python SDK Tool Runner, with web search). It saves chemistry Questions automatically and writes Unverified Answers.
3. **Imports** Word files: reads our own format exactly and has the AI extract Questions and Answers from any other file into a review list.
4. **Searches** the bank by keyword and by meaning, so the agent can sort results into Match and Similar Question.
5. Builds **Papers** and **exports** them as a Question Paper and an Answer Key (`.docx`) in our own template.

## 2. Stack

| Area | Choice | Why |
|---|---|---|
| Language | Python 3.12+ | Decided (Q6) |
| Web framework | FastAPI | Async, Pydantic models, and Server-Sent Events (SSE) support for streaming chat |
| Database | Postgres 16 with `pgvector` and `pg_trgm` | Decided (Q25). One database for the bank, chat, jobs and embeddings |
| ORM and migrations | SQLAlchemy 2.0 + Alembic | |
| AI | `anthropic` SDK, `client.beta.messages.tool_runner`, model `claude-opus-5-5` | Decided (Q18, ADR 0003) |
| Web search | The `web_search_20260209` server tool | Runs on Anthropic's side and returns sources |
| Embeddings | Local `fastembed` model `BAAI/bge-small-en-v1.5` (ASSUMPTIONS.md A1), behind an `Embedder` interface | Anthropic has no embeddings API |
| Word conversion | Pandoc (via `pypandoc`) + `python-docx` | Pandoc converts Markdown ↔ docx, including subscripts, images and maths. `python-docx` handles template styles |
| Markdown parsing | `markdown-it-py` | For our `\ce{}` preprocessing |
| Background jobs | A small job table in Postgres plus a worker process | Imports and tagging run in the background; no Redis needed |
| Auth | Cookie session, `argon2` password hash, one Teacher seeded from the command line | Q24: one login |
| Tests | `pytest`, `httpx.AsyncClient`, a test database | |
| Local dev | `docker compose` (Postgres with pgvector, the API, the worker) | |

## 3. Project layout

```
backend/
  app/
    main.py              FastAPI app, routers, middleware
    config.py            settings from env (DB URL, API key, model, effort, ...)
    db/                  engine, session, Alembic migrations
    auth/                login, session cookie, current_teacher dependency
    bank/                ← the core module. The ONLY code that writes Questions/Answers/status
      models.py          SQLAlchemy tables
      service.py         TeacherBank (full) and AgentBank (restricted) interfaces
      verification.py    status state machine + verification_event log
      search.py          keyword + trigram + vector search, rank fusion
      normalize.py       text normalisation for exact-duplicate detection
    agent/
      prompt.py          system prompt (stable, cacheable)
      tools.py           @beta_tool functions wrapping AgentBank
      runner.py          runs a turn, maps SDK stream → our SSE events, saves history
      events.py          SSE event types (match the frontend contract)
    imports/
      own_format.py      exact reader for our exported template
      extract.py         AI extraction for any other docx (structured output)
      pipeline.py        job: read → dedupe → review list / bank
    papers/
      service.py         Papers CRUD, export-check, export, preview
      chem.py            \ce{} → Pandoc Markdown (subscripts, superscripts, arrows)
      docx_export.py     Pandoc + reference template → Question Paper and Answer Key
      template/          reference.docx (our designed Word template)
    api/                 thin routers, one per area; no business logic here
    worker.py            background job loop
  tests/
  PLAN.md
```

**Main design rule:** `bank/service.py` offers two interfaces.

- `TeacherBank`: everything, including `approve`, `revoke`, `undo_approve`, `delete_question`, and `save_answer(..., approve=True)`. Every one of these needs a `TeacherAction` argument, which only the authenticated HTTP dependency can create.
- `AgentBank`: search, read, `save_question`, `add_draft_answer`, `revise_draft_answer`, `build_paper`. **It has no method that can set `verified`.**

The agent's tools only receive an `AgentBank`. This makes ADR 0001 a rule the code itself enforces, instead of one that depends on a prompt. A future MCP server wraps the same `AgentBank`.

## 4. Data model

Every table has an `id` (UUID) and `created_at`. Bank tables also carry `teacher_id`, so multiple Teachers stay possible later (Q4).

| Table | Key columns | Notes |
|---|---|---|
| `teacher` | email, password_hash, name, preferred_sites (jsonb) | One row in v1 |
| `question` | body_md, normalized_text, chapter, topics (text[]), embedding (vector), search_tsv (tsvector), origin (`import`/`chat`/`manual`), merged_into_id, deleted_at | `merged_into_id` is set when the Teacher confirms a Match: the newer wording becomes an alias of the stored Question |
| `answer` | question_id, style, custom_style_name, status, source (`teacher`/`import`/`ai`/`web`), current_version_id, derived_from_answer_id | Unique on `(question_id, style, custom_style_name)`: at most one Answer per Answer Style |
| `answer_version` | answer_id, version, body_md, author (`teacher`/`ai`/`import`), web_sources (jsonb: title, url) | Append-only. Editing creates a new row |
| `verification_event` | answer_id, from_status, to_status, method (`approve`, `save_and_approve`, `import`, `undo`, `revoke`, `save_unverified`, `export_unreviewed`), actor (`teacher`/`system`), answer_version_id | An audit log of every status change. It's how you'll show the verification rules are followed, and it feeds the metrics |
| `duplicate_candidate` | new_question_id, candidate_question_id, origin (`chat`/`import`), state (`pending`/`same`/`different`) | Drives MatchPrompt and the Review "Possible duplicates" list |
| `question_link` | question_id, other_question_id, kind (`similar`) | Created when the Teacher picks Different |
| `conversation` | title | |
| `message` | conversation_id, role, content (jsonb: **the raw API content blocks, unchanged**), seq | Append-only, see §6.5 |
| `import_job` | filename, stored_path, own_checked_work, format (`own`/`other`), state, summary (jsonb), error | |
| `import_result` | import_job_id, question_md, answer_md, style_guess, state (`pending`/`accepted`/`discarded`) | Only for `other`-format files |
| `paper` | title | |
| `paper_item` | paper_id, position, question_id, style, custom_style_name | The Answer is looked up by style at export time, so a Revoke affects every Paper using it |
| `paper_export` | paper_id, question_paper_path, answer_key_path, items (jsonb: answer_id, answer_version_id, status at export) | A record of exactly what went to students |
| `upload` | path, mime, size | Images for answers (ChemDraw PNGs) |
| `job` | kind, payload, state, attempts, run_after, last_error | Background job queue |
| `llm_call` | purpose, model, input/output/cache tokens, stop_reason, duration_ms | Cost and debugging log |

## 5. Verification rules

All status changes go through `bank/verification.py`. Nothing else writes `answer.status`.

| From | Event | To | Who |
|---|---|---|---|
| (new) | AI or web draft created | `unverified` | system (agent) |
| (new) | Teacher writes an Answer + Save & Approve | `verified` | teacher |
| (new) | Teacher writes an Answer + Save as Unverified | `unverified` | teacher |
| (new) | Import, file marked "own checked work" | `verified` | teacher (the checkbox choice at Import) |
| (new) | Import, file not marked | `unverified` | system |
| `unverified` / `used_unreviewed` | Approve | `verified` | teacher |
| any | Edit + Save & Approve | `verified` (new version) | teacher |
| `verified` | Edit + Save as Unverified | `unverified` (new version) | teacher |
| `verified` | Revoke | `unverified` | teacher |
| `verified` | Undo of an Approve made in the last few minutes | the status before the Approve | teacher |
| `unverified` | Exported with `acceptUnverified: true` | `used_unreviewed` | system |
| `used_unreviewed` | Edit + Save as Unverified | stays `used_unreviewed` | teacher |
| any | Agent revises a draft | **must currently be `unverified`**; stays `unverified` | system (agent) |

Things that must **never** happen. Write a test for each:

- The agent (or any `AgentBank` method) moves an Answer to `verified`.
- The agent changes the text of a `verified` or `used_unreviewed` Answer.
- A Derived Answer, or a copy of a Verified Answer attached to a different Question, starts as anything but `unverified`.
- A Match carries Verified status to a different Question. A confirmed Match **merges** the new wording into the stored Question, so the same Question and Answer pair stays Verified. There's no copying.

## 6. Chat agent

### 6.1 One turn

1. `POST /conversations/:id/messages` saves the Teacher's message and opens an SSE response.
2. `agent/runner.py` loads the conversation's stored content blocks, adds the new user message, and starts the Tool Runner with streaming on:
   - `model="claude-opus-5-5"`, `thinking={"type": "adaptive"}`, and `output_config={"effort": settings.EFFORT}`. Set effort explicitly: Opus 5.5 defaults to `medium`. Effort is `medium`, chosen with the eval (§11, §13).
   - `tools=[...agent tools..., {"type": "web_search_20260209", "name": "web_search", "max_uses": 5, "allowed_callers": ["direct"]}]`: direct calls only, so the model gets no code execution sandbox that could make files (ASSUMPTIONS.md A31)
   - `stream=True`, which yields one stream per model turn. Text deltas become `text_delta` events. Our own tool functions send domain events (`question_saved`, `answer`, `match_candidate`, `paper_created`, `approval_requested`) through a per-turn event queue that the SSE response reads from.
3. After each model turn, append `stream.get_final_message()` content **unchanged** to `message`. Then append the tool results from `runner.generate_tool_call_response()` (when not `None`).
4. Check `stop_reason`. On `refusal`, send an `error` event with a plain message. On `max_tokens`, send the partial text and an error.
5. Send `done`.

Turn on refusal fallbacks (`betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`) if the Tool Runner passes these parameters through. Check this against the SDK docs when you build it. Chemistry refusals should be rare, but a fallback beats a dead chat.

Minimal shape, from the SDK docs (stream handling is left out):

```python
from anthropic import Anthropic, beta_tool

client = Anthropic()

@beta_tool
def search_bank(query: str, limit: int = 8) -> str:
    """Search the Teacher's Answer Bank for Questions related to `query`.

    Args:
        query: The question text or keywords, chemistry written in \\ce{}.
        limit: Maximum number of candidates to return.
    """
    return agent_bank.search(query, limit).to_tool_json()

runner = client.beta.messages.tool_runner(
    model="claude-opus-5-5",
    max_tokens=16000,
    tools=[search_bank, ..., {"type": "web_search_20260209", "name": "web_search"}],
    messages=history,
    stream=True,
)
```

In real code the tools need the `AgentBank` and the event queue for the current request. Build them per request inside a factory function (a closure) rather than relying on module globals.

### 6.2 Agent tools

All of these wrap `AgentBank`. Inputs are validated with Pydantic.

| Tool | What it does | Event sent |
|---|---|---|
| `search_bank(query, limit)` | Hybrid search. Returns candidates with Question text, Answer styles and statuses, and the **text of the Verified Answers** (examples of the Teacher's own wording) | none |
| `get_question(question_id)` | Full Question with all Answers | none |
| `save_question(body_md, chapter?, topics?)` | Saves a chemistry Question asked in chat. Not for instructions | `question_saved` |
| `propose_match(new_question_id, candidate_question_id, reason)` | Creates a pending `duplicate_candidate`. The tool result tells the model to **end its turn and wait** for the Teacher's decision | `match_candidate` |
| `add_draft_answer(question_id, style, body_md, source, web_sources?, derived_from_answer_id?, reference_answer_ids?)` | Always creates an `unverified` Answer. Fails if an Answer in that style already exists (use `revise_draft_answer` instead) | `answer` |
| `revise_draft_answer(answer_id, body_md, web_sources?)` | New version. **Refuses** unless the Answer is `unverified` | `answer` |
| `build_paper(title, items[{question_id, style}])` | Creates a Paper. Verified Answers are used first; the model drafts any gaps before calling this | `paper_created` |
| `request_approval(answer_id)` | Changes nothing. Asks the UI to highlight the Approve button | `approval_requested` |
| `web_search` (server tool) | Web search with sources | none (the sources go into `add_draft_answer`) |

There's deliberately **no** `approve`, `revoke`, `delete` or `edit_verified` tool. A test should check that the tool list contains none of them.

### 6.3 System prompt essentials

Keep it stable, with nothing that changes per request, so it caches well (see §6.6). It covers:

- Who it's helping, and that every answer it writes is a draft the Teacher will check.
- **Chemistry Questions → always `save_question`**. Instructions ("make it shorter") → never.
- **Always `search_bank` before drafting.** If one candidate is clearly the same question with trivial wording differences → `propose_match` and stop. Otherwise, use the Similar Questions' Verified Answers as **examples of wording and style**, then draft.
- Different compound, value or condition means a **Similar Question, never a Match**.
- Write chemistry in `\ce{}` and maths in `$…$`. Use the requested Answer Style.
- When it uses the web, prefer the Teacher's preferred websites (search with `site:` first) and pass the sources to `add_draft_answer`.
- If the Teacher asks it to approve something → `request_approval`, and explain that approving is done with the button.
- Papers: use Verified Answers first and draft only what's missing.
- Keep the chat reply short. The answer appears on its card, so don't repeat it in the chat text.

The preferred websites list changes rarely. Put it in a mid-conversation system message when it changes, not in the system prompt, so the cache isn't reset.

### 6.4 The Teacher's decisions on Match prompts

`POST /match-decisions` (`same` / `different`):

- **same**: merge (`new.merged_into_id = candidate`). Append a mid-conversation `{"role": "system"}` message to the conversation saying so. **Send an `answer` event with the stored Verified Answer directly, without calling the model.**
- **different**: mark the candidate `different`, add a `question_link(kind="similar")`, append a system message ("Teacher says these are different; draft a new Answer using the candidate as a reference"), and **start a new agent turn**. The response streams over SSE like a normal message.

The same endpoint handles Review's "Possible duplicates" (origin `import`). That case needs no chat turn.

Where each system message goes, so the API accepts it, is ASSUMPTIONS.md A29: the turn ends at `propose_match`'s tool result, and Same adds a fixed assistant line after its note.

### 6.5 Conversation history

- Store the **raw content blocks** from each response, including `thinking` blocks, and send them back **unchanged** on the next request. Opus 5.5 checks that earlier thinking hasn't been edited. History is **append-only**: never edit or delete stored messages. Teacher decisions and setting changes are added as new `system` messages.
- Long chats: in v1, cap a conversation's length and suggest starting a new chat. Compaction comes later if needed.

### 6.6 Cost controls

- Use automatic prompt caching (`cache_control` on the request). Keep the order fixed: tools → system → messages. Never put the current time or IDs into the system prompt.
- Log `usage` for every call to `llm_call` (input, output and cache-read tokens). Check `cache_read_input_tokens > 0` on repeat turns.
- `web_search.max_uses` limits searches per turn.
- Use a cheaper model for tagging and import extraction **only if you decide to** (open decision §13). Default to `claude-opus-5-5` everywhere.

## 7. Search

`bank/search.py` returns ranked candidates for one query:

1. **Keyword**: Postgres full-text search on `search_tsv`, with the `simple` configuration so chemical names aren't stemmed.
2. **Fuzzy and formula**: `pg_trgm` similarity on `normalized_text`. This catches `tert-butyl bromide` vs `t-butyl bromide`, and `\ce{CH3CH2Br}`.
3. **Meaning**: `pgvector` cosine distance on `embedding`.
4. Combine the three lists with **reciprocal rank fusion** and return the top N.

The search code doesn't decide Match vs Similar Question. The agent does (in chat), and the Teacher confirms.

**Exact duplicates** (Import): `normalize.py` lowercases, removes numbering ("Q1.", "(a)"), extra spaces and punctuation, and standardises `\ce{}` contents. An identical normalised text means an automatic merge. A close but not identical result (a high fused score) means a `duplicate_candidate` for Review.

Embeddings are computed in a background job whenever a Question is created or edited.

## 8. Import

`POST /imports` stores each file and creates an `import_job` per file (with its `own_checked_work` flag). The worker then:

1. **Detects the format.** Our exported template sets a custom document property (for example `cc-format=1`) and uses named paragraph styles (`CC Question`, `CC Answer`, `CC Answer Style`). If they're present, the file is `own` format.
2. **Own format**: walk the paragraphs by style with `python-docx`, convert each block to Markdown with Pandoc, and turn the subscript and superscript runs Pandoc produces (`H~2~O`) back into `\ce{}` (the reverse of `papers/chem.py`). Questions and Answers go **straight into the bank** with the status from the file's flag.
3. **Other format**: convert the whole file to Markdown with Pandoc (with images extracted), split it into chunks of roughly 6–10 pages at headings, and send each chunk to Claude with **structured output** (`client.messages.parse` with a Pydantic schema: a list of `{question_md, answer_md | null, style_guess}`). Tell the model to keep the Teacher's wording **exactly**, only restructuring it and converting formulas to `\ce{}`. Results become `import_result` rows (`pending`) for Review. Accepting one creates the Question and Answer with the file's status.
4. **Dedupe** each new Question (§7): merge exact duplicates, and create `duplicate_candidate`s for near-duplicates.
5. **Tag** chapter and topic (a background job; tags aren't verified).
6. Write the `summary`: `{questionsAdded, possibleDuplicates, needsReview, unreadable}`.

Safety: accept only `.docx`, limit the file size (for example 20 MB) and the uncompressed size (a `.docx` is a zip file), and never run macros (we only parse the files).

**This is the riskiest part.** Get 2–3 of the Teacher's real files early (Q32), and add them, anonymised if needed, as test fixtures.

## 9. Papers and export

- CRUD on `paper` and `paper_item`. Reordering is a single `PUT /papers/:id` with the full list of items.
- `GET /papers/:id/export-check` lists the items whose chosen Answer is not `verified`, or that have no Answer in the chosen style.
- `POST /papers/:id/export {acceptUnverified}`:
  1. If there are Unverified items and `acceptUnverified` is false → `409` with the list.
  2. Build two Markdown documents (the Question Paper, and the Answer Key with each Question followed by its Answer).
  3. `chem.py` rewrites `\ce{…}` into Pandoc Markdown: `H2SO4` → `H~2~SO~4~`, charges → `^2+^`, `->` → `→`, `<=>` → `⇌`, states `(aq)`, coefficients, and `^` / `v` for gas and precipitate arrows. Leave other `$…$` maths for Pandoc to turn into Word equations.
  4. Run Pandoc `md → docx` with `--reference-doc=template/reference.docx`, then post-process with `python-docx`: set the `cc-format` property, apply the `CC Question` and `CC Answer` styles, and add the header and footer (centre name, Paper title, page numbers).
  5. Change the exported Unverified Answers to `used_unreviewed` (one transaction, with a `verification_event` each), and write `paper_export`.
  6. Return the download URLs.
- `GET /papers/:id/preview`: the same pipeline, but `md → html`, so the preview matches the Word file.
- **Round-trip test:** export a Paper, Import the file, and check that you get the same Questions and Answers back. This test protects the own-format reader.

The template (`reference.docx`) is ours to design (Q30). Keep it clean: one serif body font, clear numbering, generous margins, and the centre's name in the header.

## 10. HTTP API

Implement the endpoints and SSE events in `../frontend/PLAN.md` §8. Backend-specific notes:

- Every route except `/auth/login` requires the session cookie. `approve`, `revoke`, `unapprove`, `PUT /answers/:id` with `approve: true`, and `match-decisions` take a `TeacherAction` from the session dependency and nothing else.
- Serve the API and the frontend from **one origin** (a reverse proxy, or FastAPI serving the built files). Set the cookie as `HttpOnly; Secure; SameSite=Lax`. Also check the `Origin` header on POST, PUT, PATCH and DELETE requests.
- Errors: `{ "error": { "code": "...", "message": "plain words for the UI" } }`.
- SSE: send a heartbeat comment every 15 seconds. If the client disconnects, let the current model turn finish and save it, so history stays consistent.
- Generate an OpenAPI schema from FastAPI and share it with the frontend builder. It replaces the hand-written contract once both sides agree.

## 11. Testing

| Layer | What to test |
|---|---|
| Verification | Every row of the §5 table, and every "must never" in §5. These are the most important tests in the repo |
| Agent tools | No approve, revoke, delete or edit-verified tool exists. `add_draft_answer` always creates `unverified`. `revise_draft_answer` refuses `verified` and `used_unreviewed`. Tools only receive an `AgentBank` |
| Search | Normalisation cases; exact duplicates merge; near-duplicates create candidates; a different compound is **not** an exact duplicate |
| `chem.py` | A table of `\ce{}` inputs → expected Pandoc Markdown, in both directions |
| Import | Own-format round trip; fixture files in other formats → expected `import_result`s; file-size and type limits |
| Export | Unverified → 409 without the flag; with the flag → statuses become `used_unreviewed`; both files are created and open in `python-docx` |
| API | Auth required everywhere; the SSE event sequence for a mocked agent turn |
| Agent behaviour (eval) | 20–30 realistic chemistry prompts, plus some with a planted Match and a planted Similar Question. Check that it saved the Question, proposed a Match only when the questions really are the same, used Similar Answers as references, and saved instructions as nothing. Run it when you change the prompt, effort or model. Running it costs money, so keep it small |

Mock the Anthropic client in unit tests. Only the eval calls the real API.

## 12. Milestones

Each milestone ends with something you can demo or test.

| # | Milestone | Done when |
|---|---|---|
| M0 | Skeleton | `docker compose up` starts Postgres (with pgvector and pg_trgm), the API and the worker; Alembic runs; login works; `/me` returns the Teacher |
| M1 | Bank core | Tables, `TeacherBank` and `AgentBank`, the verification state machine with event log, and Questions/Answers/versions/approve/revoke endpoints. All §5 tests pass |
| M2 | Search | Hybrid search with fused ranking, background embedding job, `GET /questions?q=` with filters |
| M3 | Papers and export | `chem.py`, template, export-check, export (with the change to `used_unreviewed`), preview |
| M4 | Import | Own-format reader (round-trip test passes), AI extraction for other files, dedupe, Review endpoints, tagging. **Demo: the Teacher's past files → a searchable bank** |
| M5 | Chat agent | Tools, streaming SSE, stored history, Match flow, Papers from chat, web search with sources. Eval passes |
| M6 | Ready for the trial | Error handling, refusal handling, `llm_call` cost log, metrics queries (§14), deployed, Teacher account created |

M3 comes before M4 because the own-format reader reads what the exporter writes. Build the writer first and test it with the round trip.

## 13. Open decisions

| Decision | Options | Suggested |
|---|---|---|
| Embedding model | A hosted embeddings API, or a local open-source model run in the worker | **Decided: local** (ASSUMPTIONS.md A1). Keep the `Embedder` interface so you can switch later. The model name is stored with each vector, so a switch means re-computing embeddings |
| Agent revising a **Verified** Answer ("fix step 2 of my answer") | (a) v1: the agent can't modify it; it explains and the Teacher uses Edit. (b) A "proposed version": an Unverified version shown next to the Verified one, which the Teacher accepts or discards | (a) for v1. (b) needs frontend changes, so add it after the trial if it comes up often |
| Cheaper model for tagging and import extraction | Keep `claude-opus-5-5`, or use a cheaper model for these background tasks | Your call. Measure cost from `llm_call` after M4 first |
| Effort level for chat | `medium` (the Opus 5.5 default) vs `high` | **Decided: `medium`** (T24, ASSUMPTIONS.md A3). The eval (`python -m evals.run`, 27 cases) passed 27/27 at both levels on 2026-12-02. `high` wrote 7% more output tokens and took 3% longer for no change in behaviour. Medium run: $2.38, high: $1.38, but the two ran together and shared the prompt cache, so medium paid most of the cache writes. Rerun the eval when the prompt, tools or model change |
| Undo window for Approve | Seconds vs minutes | 5 minutes. After that, use Revoke |
| Hosting | Any host with managed Postgres that supports pgvector, plus one container for the API and worker (Pandoc installed in the image) | Pick at M6 |
| File storage | A disk volume or S3-compatible storage for uploads and exports | A disk volume for the trial |

## 14. Metrics for the trial (Q29)

Everything below comes from existing tables. No separate analytics system.

- **Main measure: reuse.** For each week, the share of exported Answers (`paper_export.items`) that were `verified` and existed **before** the Paper was created.
- **Time to build a Paper**: `paper.created_at` → first `paper_export.created_at`.
- **Edits before approving**: for Answers whose source is `ai` or `web` and that were later approved, the edit distance between the first AI version and the approved version.
- **Ongoing use**: days with at least one chat message or export during the week.
- **Cost**: tokens and estimated cost per day from `llm_call`.

Write these as SQL views (or a single `GET /admin/metrics` endpoint only you can call), so the feedback step is one query.

## 15. Out of scope for v1

Same as the frontend: anything students see, notes and lesson plans, drawing structures, automatic chemistry checks, the MCP server (but `AgentBank` keeps it a small job later), more than one Teacher, mobile.

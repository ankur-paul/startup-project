# T02 — Contract: every table, API types and SSE event types
**Status:** DONE
**Prereqs:** T01 · **Branch:** t02-schema-contract

## Goal
Every table in PLAN.md §4 exists in one migration, and every API and SSE type in the frontend contract exists as
a Pydantic model, so the tickets after this run in parallel without adding migrations or shared types (A18).
Contract ticket for the whole pass.

## Scope / files
Paths under `project/backend/`.
- Models (SQLAlchemy 2.0 typed `Mapped[...]`), split by area:
  - `app/bank/models.py`: `Teacher`, `Question`, `Answer`, `AnswerVersion`, `VerificationEvent`,
    `DuplicateCandidate`, `QuestionLink`, `Upload`.
  - `app/agent/models.py`: `Conversation`, `Message`, `LlmCall`.
  - `app/imports/models.py`: `ImportJob`, `ImportResult`.
  - `app/papers/models.py`: `Paper`, `PaperItem`, `PaperExport`.
  - `app/jobs/models.py`: `Job`.
  - `app/db/models.py` imports all of them so Alembic sees them.
- Columns exactly as PLAN.md §4, plus:
  - `question.embedding vector(384)` nullable and `question.embedding_model text` nullable (A1);
    `question.search_tsv` as a generated column `to_tsvector('simple', body_md)`; `question.updated_at`.
  - `answer.updated_at`; `answer.status` and every other enum as Postgres enums named after the glossary
    (`verification_status`: `verified`, `unverified`, `used_unreviewed`; `answer_style`: `short`, `detailed`,
    `step_by_step`, `with_mechanism`, `custom`; `source_kind`: `teacher`, `import`, `ai`, `web`; …).
  - `answer` unique on `(question_id, style, coalesce(custom_style_name, ''))`.
  - `message.content jsonb` stores the raw API content (§6.5); `message.role` allows `user`, `assistant`, `system`.
- One Alembic migration `0001_initial`: `CREATE EXTENSION vector`, `CREATE EXTENSION pg_trgm`, all tables, and the
  indexes search needs: GIN on `question.search_tsv`, GIN `gin_trgm_ops` on `question.normalized_text`, btree on
  every foreign key and on `job (state, run_after)`.
- `app/api/schemas.py`: Pydantic models with camelCase aliases (A17) for every type in `../frontend/PLAN.md` §8 Core
  types (`VerificationStatus`, `SourceKind`, `AnswerStyle`, `WebSource`, `Answer`, `Question`, `PaperItem`,
  `Paper`) and the request/response bodies of every endpoint in §8 (e.g. `SaveAnswerRequest {body, approve}`,
  `CreateAnswerRequest {style, customStyleName?, body?, draft?}`, `MatchDecisionRequest`, `ExportRequest`,
  `ExportResponse`, `ExportCheckResponse`, `ReviewResponse`, `ImportStatus`, `Settings`, `ChangePasswordRequest`,
  `LoginRequest`, `Me`), plus `AnswerVersionOut` for `GET /answers/:id/versions`.
- `app/agent/events.py`: one Pydantic model per SSE event in §8 "Chat stream events" (`StatusEvent`,
  `TextDeltaEvent`, `MatchCandidateEvent`, `AnswerEvent`, `QuestionSavedEvent`, `PaperCreatedEvent`,
  `ApprovalRequestedEvent`, `DoneEvent`, `ErrorEvent`), each with `event_name: ClassVar[str]` and
  `to_sse() -> dict` (`{"event": name, "data": json}`).
- `../frontend/PLAN.md` §8: add `POST /auth/password` and the error format (A10), and `GET /files/{area}/{name}`
  for download URLs (A5).

## Details
- Decisions: PLAN.md §4, ASSUMPTIONS.md A1, A10, A17, A18. Glossary names in code.
- No business logic here: only shapes.
- Done as built:
  - §4 has **17 tables**, so `\dt` lists 18 rows with `alembic_version`, not 19 as the Check said.
  - `teacher_id` is on the owner tables only: `question`, `answer`, `duplicate_candidate`, `conversation`,
    `import_job`, `paper`, `upload`. Child rows reach the Teacher through their parent.
  - Python enums live in each area's `models.py` (`app.bank.models.AnswerStyle`, …) and `schemas.py` reuses them.
    A member named after a keyword has a trailing underscore (`SourceKind.import_ = "import"`).
  - Postgres enums: `verification_status`, `answer_style`, `source_kind`, `question_origin`, `version_author`,
    `verification_method`, `verification_actor`, `duplicate_origin`, `duplicate_state`, `question_link_kind`,
    `message_role`, `import_format`, `import_state`, `import_result_state`, `job_state`.
  - `verification_method` has T04's `VerificationEventKind` values (`ai_draft`, `save_and_approve`,
    `save_unverified`, `import_checked`, `import_unchecked`, `approve`, `revoke`, `undo`, `export_unreviewed`,
    `agent_revise`): PLAN §4's single `import` is split by the file's checkbox.
  - Extra integrity constraints: unique `teacher.email`, `answer_version (answer_id, version)` and
    `message (conversation_id, seq)`. Child tables (`answer_version`, `verification_event`, `message`,
    `paper_item`, `paper_export`, `import_result`) cascade on delete of their parent.
  - `llm_call` has `cache_creation_input_tokens` too (T06 logs it). `conversation.title` is nullable until the
    first message.
  - The migration creates the enum types once up front (several columns share them) and adds
    `answer.current_version_id`'s FK after `answer_version` exists. Downgrade drops the tables and types and
    leaves the extensions. `alembic check` reports no drift between models and migration.
  - `app/db/types.py`: `pg_enum(enum, name)` and `updated_at_column()` for later models.
  - The downgrade/upgrade test runs on a scratch database it creates and drops, so it never drops tables under
    the shared `copilot_test` connections. `tests/fixtures/db.py` gained `alembic_config(url)` for it.
  - Frontend §8 also got every request/response body, `PaperItem.customStyleName`, the `paper_created` summary
    shape, the error codes, and "optional fields come back as `null`".
  - The error format has no room for a list, so T13's 409 `unverified_items` carries only code and message; the
    UI gets the list from `GET /papers/:id/export-check`.
  - `POST /imports` returns `{ imports: ImportStatus[] }` (the job ids are inside). `GET /admin/metrics`'s shape
    is left to T25.

## Tests
- `tests/test_schema.py`: after `upgrade head`, every table in §4 exists; inserting two Answers with the same
  `(question_id, style)` and no custom name fails; `search_tsv` is filled on insert; `alembic downgrade base`
  then `upgrade head` works.
- `tests/test_api_schemas.py`: `Answer` serialises with camelCase keys (`questionId`, `webSources`); each event's
  `to_sse()` has the right event name.

## Check
`docker compose exec db psql -U postgres copilot -c '\dt'` lists all 19 tables after `alembic upgrade head`;
`pytest tests/test_schema.py tests/test_api_schemas.py -q` is green.

## Done when
- [x] All §4 tables, enums and indexes are created by `0001_initial`
- [x] `app/api/schemas.py` covers every §8 type and request/response body
- [x] `app/agent/events.py` covers every §8 SSE event
- [x] Frontend §8 lists `POST /auth/password`, the error format and `/files/...`
- [x] Committed: `T02: schema and API contract`

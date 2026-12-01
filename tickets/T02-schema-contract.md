# T02 — Contract: every table, API types and SSE event types
**Status:** IN PROGRESS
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
- [ ] All §4 tables, enums and indexes are created by `0001_initial`
- [ ] `app/api/schemas.py` covers every §8 type and request/response body
- [ ] `app/agent/events.py` covers every §8 SSE event
- [ ] Frontend §8 lists `POST /auth/password`, the error format and `/files/...`
- [ ] Committed: `T02: schema and API contract`

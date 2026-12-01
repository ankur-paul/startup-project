# T05 — Questions and Answers API
**Status:** DONE
**Prereqs:** T03, T04 · **Branch:** t05-questions-answers-api

## Goal
The Teacher can open a Question, write or edit Answers, Approve, Undo, Revoke, delete a Question, edit tags and see
version history over HTTP, in the contract shapes. Closes M1 (PLAN.md §12).

## Scope / files
Paths under `project/backend/`.
- `app/auth/deps.py`: add `teacher_action(teacher=Depends(current_teacher)) -> TeacherAction` (the only
  production caller of `TeacherAction.issue`).
- `app/api/serializers.py`: `question_out(q) -> schemas.Question` (with `answers`, `similarQuestionIds` from
  `question_link`, `usedInPaperIds` from `paper_item`), `answer_out(a) -> schemas.Answer`.
- `app/api/questions.py`: `GET /questions` (plain list newest first with `status`, `chapter`, `topic`, `style`
  filters; T09 adds `q`), `GET /questions/{id}`, `PATCH /questions/{id}` (tags), `DELETE /questions/{id}`.
  Deleted and merged Questions are hidden (404).
- `app/api/answers.py`: `POST /questions/{id}/answers` (Teacher-written `{style, body, customStyleName?,
  approve?}`; `draft: true` returns 501 `not_yet` until T23), `PUT /answers/{id}` `{body, approve}`,
  `POST /answers/{id}/approve`, `/revoke`, `/unapprove`, `GET /answers/{id}/versions`. Approve-type routes take
  `teacher_action` and nothing else (PLAN.md §10).
- `app/cli.py` under `# --- dev ---`: `seed-demo`: about 12 chemistry Questions (SN1/SN2, haloalkanes, aldehydes,
  equilibrium) with a mix of Verified and Unverified Answers, for manual checks (A9).

## Details
- No business logic in routers: they call `TeacherBank` and serialise.
- Response for every answer write is the updated `Answer`.
- Done as built: the serializers are async and take the session (`questions_out` batches answers, links and
  Paper use, so a list costs the same queries as one Question); `answer_out(answer, version)` takes the current
  version. `deps.py` also gives a `Bank` dependency (`TeacherBank` for the session's Teacher).
- Done as built: the seed data lives in `app/seed_demo.py`; `cli.py` has only the `seed-demo` command. It writes
  Verified Answers with `teacher_action(teacher)` (the CLI user already has the database) and AI drafts through
  `AgentBank`. It skips Questions already in the bank, so it is safe to run twice.
- Done as built: Answers in a Question are ordered by style (declared order), then custom style name.
  `AnswerVersion.status` is the `to_status` of the version's latest `verification_event`.
- Done as built: the curl Check used a minted session cookie for the existing dev Teacher instead of
  `/auth/login` (password unknown); login itself is covered by T03's tests.

## Tests
- `tests/api/test_questions.py`: detail, tags, delete hides the Question, filters.
- `tests/api/test_answers.py`: write + approve → `verified`; edit + Save as Unverified → `unverified` new version;
  revoke; unapprove inside the window works and after it → 409 `undo_expired`; versions list grows; `draft: true`
  → 501.

## Check
After `seed-demo`: log in with curl, `GET /questions` lists the seeded Questions, `PUT /answers/<id>`
`{"body":"…","approve":true}` → `status: verified`, `POST /answers/<id>/revoke` → `unverified`,
`GET /answers/<id>/versions` shows both versions.

## Done when
- [x] Every endpoint above answers in the §8 shapes
- [x] Approve, revoke, unapprove and `approve: true` only work through `teacher_action`
- [x] `seed-demo` fills a usable demo bank
- [x] Committed: `T05: questions and answers API`

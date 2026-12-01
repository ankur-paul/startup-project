# T04 — Bank core: verification rules, TeacherBank and AgentBank
**Status:** DONE
**Prereqs:** T02 · **Branch:** t04-bank-core

## Goal
The Answer Bank enforces ADR 0001 in code: only a `TeacherAction` can make an Answer Verified, and the agent's
interface has no way to do it. Every row and every "must never" of PLAN.md §5 has a passing test. The most
important ticket of the pass (M1).

## Scope / files
Paths under `project/backend/app/bank/`.
- `actions.py`: `@dataclass(frozen=True) class TeacherAction(teacher_id: UUID)` that can only be built with
  `TeacherAction.issue(teacher_id, key=ISSUE_KEY)`; `ISSUE_KEY` is a module-private sentinel. Only
  `app/auth/deps.py` (T05) and tests import it.
- `verification.py`: the §5 state machine. `class VerificationEventKind(StrEnum)` (`ai_draft`,
  `save_and_approve`, `save_unverified`, `import_checked`, `import_unchecked`, `approve`, `revoke`, `undo`,
  `export_unreviewed`, `agent_revise`), `apply(session, answer, kind, actor, version) -> None` that checks the
  §5 table, sets `answer.status`, and writes a `verification_event`. Raises `AppError(409, "bad_transition", …)`
  for anything the table doesn't allow. **Nothing else writes `answer.status`.**
- `service.py`:
  - `TeacherBank(session, teacher_id)`: `get_question`, `list_questions(filters)` (no search yet; T09 adds it),
    `update_tags(action, question_id, chapter, topics)`, `delete_question(action, question_id)` (soft delete),
    `save_answer(action, question_id, style, body_md, approve: bool, custom_style_name=None)` (creates or
    versions), `edit_answer(action, answer_id, body_md, approve: bool)`, `approve(action, answer_id)`,
    `revoke(action, answer_id)`, `undo_approve(action, answer_id)` (A4), `versions(answer_id)`,
    `create_question(body_md, origin, chapter=None, topics=())` for import and seeding.
  - `AgentBank(session, teacher_id)`: `get_question`, `save_question(body_md, chapter=None, topics=())` (origin
    `chat`), `add_draft_answer(question_id, style, body_md, source, web_sources=None,
    derived_from_answer_id=None, custom_style_name=None)` (always `unverified`; 409 `answer_exists` when that
    style exists), `revise_draft_answer(answer_id, body_md, web_sources=None)` (409 `not_unverified` unless the
    Answer is `unverified`). **No method can set `verified`.**
- `normalize.py`: `normalize(text) -> str` per PLAN.md §7 (lowercase, strip numbering like `Q1.`, `(a)`, collapse
  spaces, drop punctuation, standardise `\ce{}` contents). Saved into `question.normalized_text` on create/edit.
- `hooks.py`: `async def on_question_saved(session, question_id) -> None: pass`, called on every Question create
  and body edit (A18). T10 and T17 add work here.

## Details
- PLAN.md §3 "Main design rule", §5 table and "must never" list, ADR 0001.
- A Derived Answer (`derived_from_answer_id` set) is always `unverified` even when its text equals a Verified one.
- `used_unreviewed` + Edit + Save as Unverified stays `used_unreviewed` (§5).
- Versions are append-only: every body change is a new `answer_version`; `answer.current_version_id` moves.
- Done as built: `verification.apply` is async (Undo reads the log) and takes `actor: TeacherAction | None`.
  The Teacher's kinds (`save_and_approve`, `save_unverified`, `import_checked`, `approve`, `revoke`, `undo`)
  need a `TeacherAction` for the Answer's Teacher, or 403. **T14 note:** the Import worker has no request, so
  `import_checked` needs a decision there on how the worker gets a `TeacherAction`.
- Done as built: `VerificationEventKind` is an alias of T02's `VerificationMethod`, which has the same values.
- Done as built: every `apply` call logs a `verification_event`, including the ones that keep the status
  (`agent_revise`, Save as Unverified on `used_unreviewed`). The table also allows `save_unverified` on an
  `unverified` Answer (the Teacher editing a draft without approving it), which §5 doesn't list.
- Done as built: `apply` and Question creation set `created_at` in Python, because Postgres `now()` doesn't
  move inside a transaction: Undo needs the event order and the bank list needs "newest first".
- Done as built: `normalize` keeps case, charges and digits inside `\ce{}` (`\ce{CO}` ≠ `\ce{Co}`) and only
  removes spacing, braces and Unicode arrow and minus variants there. Outside `\ce{}` apostrophes are dropped
  and decimal points kept.
- Done as built: `list_questions` takes `QuestionFilters(status, chapter, topic, style)`. `update_tags` takes
  `UNSET` defaults so a field left out stays as it is. `AgentBank.add_draft_answer` refuses a `source` other
  than `ai`/`web` (422). A non-Custom style drops `custom_style_name`; Custom requires one (422).
- Done as built: the fourth "must never" (a Match carrying Verified to another Question) needs Match
  decisions, so T15 tests it. Shared test fixtures: `tests/fixtures/bank.py` (`bank_teacher`, `bank_action`,
  `teacher_bank`, `agent_bank`).

## Tests
- `tests/bank/test_verification.py`: one test per §5 row (13 rows), named after the row.
- `tests/bank/test_must_never.py`: one per "must never": no `AgentBank` method yields `verified` (call every public
  method and check); `revise_draft_answer` refuses `verified` and `used_unreviewed`; a Derived Answer starts
  `unverified`; `AgentBank` has no attribute named `approve`, `revoke`, `undo_approve`, `delete_question`.
- `tests/bank/test_teacher_action.py`: `TeacherAction(...)` without the key raises; no module under `app/agent/`
  imports `ISSUE_KEY` (scan the source).
- `tests/bank/test_normalize.py`: cases from §7, including `tert-butyl bromide` ≠ `t-butyl bromide` after
  normalising (they're near, not exact) and `Q1. (a)` prefixes stripped.

## Check
`pytest tests/bank -q -v` lists every §5 row and every "must never" as a passing test.

## Done when
- [x] `verification.apply` is the only writer of `answer.status` (grep shows no other assignment)
- [x] `TeacherBank` and `AgentBank` exist with the methods above; `AgentBank` cannot verify
- [x] Tests for all 13 §5 rows and all 4 "must never" pass
- [x] `normalize` and `on_question_saved` exist and are called on create/edit
- [x] Committed: `T04: bank core and verification rules`

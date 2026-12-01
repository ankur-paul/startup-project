# T15 — Duplicates on Import, match decisions and the Review list
**Status:** IN PROGRESS
**Prereqs:** T09, T14 · **Branch:** t15-dedupe-review

## Goal
Importing the same Questions twice doesn't fill the bank with copies: exact duplicates merge, near duplicates show
up in Review as "Possible duplicates", and the Teacher decides Same or Different. `GET /review` gives the Teacher's
to-do list. Part 2 of M4 (PLAN.md §6.4, §7, §8 step 4; ASSUMPTIONS.md A13).

## Scope / files
Paths under `project/backend/`.
- `app/bank/dedupe.py`: `async def dedupe_question(session, teacher_id, question_id, origin) -> Literal["merged",
  "candidate", "new"]`: identical `normalized_text` with another live Question → merge; otherwise top fused
  candidate (`search.search`) with `trigram_similarity ≥ NEAR_DUP_TRIGRAM` → `duplicate_candidate(pending)`.
- `app/bank/service.py`: add to `TeacherBank`, right after `delete_question`:
  `merge_question(action, new_id, into_id)`: sets `merged_into_id`. Answers of the new Question in styles the
  stored one lacks move to the stored Question with their status (it is the same Question, so nothing is copied);
  Answers in styles the stored one already has stay on the merged Question, hidden. Never creates an Answer and
  never copies a status to a different Question (§5) and `mark_different(action, new_id, candidate_id)`
  (candidate `different` + `question_link(kind='similar')`). The automatic exact-duplicate merge uses the same
  function with a system actor.
- `app/imports/pipeline.py`: fill `dedupe(job, question_ids)` with `dedupe_question` and count
  `possibleDuplicates`.
- `app/api/matches.py`: `POST /match-decisions` `{newQuestionId, candidateQuestionId, decision}`: `same` →
  `merge_question`, `different` → `mark_different`; returns `{ question: Question }`. Import origin only for now;
  T20 adds the chat branch (a chat-origin candidate returns 501 `not_yet`).
- `app/api/review.py`: `GET /review` → `{answersToCheck, possibleDuplicates, importResults}`: Answers
  `unverified` or `used_unreviewed`, Used Unreviewed first then oldest first; pending candidates with both
  Questions; pending `import_result` rows (empty until T16).

## Details
- A different compound is never an exact duplicate (`normalize` keeps formulas).
- Merged Questions stay hidden from lists and search (T05, T09 already filter them).

## Tests
- `tests/bank/test_dedupe.py`: identical text merges; a reworded copy creates a candidate; a different compound
  creates neither when trigram is below the threshold.
- `tests/api/test_match_decisions.py`: same → merged and hidden; different → linked as similar; both remove the
  item from `GET /review`; a Verified status never appears on a Question that didn't have it before (§5).
- `tests/api/test_review.py`: ordering of `answersToCheck`.

## Check
Import the same own-format file twice → the second summary says `questionsAdded: 0`; import a copy with one
reworded Question → `GET /review` lists it under `possibleDuplicates`; `POST /match-decisions` with `same` makes
it disappear from Review.

## Done when
- [ ] Exact duplicates merge and near duplicates become candidates on Import
- [ ] `POST /match-decisions` handles import-origin same/different
- [ ] `GET /review` returns all three groups in the right order
- [ ] Committed: `T15: import dedupe and review`

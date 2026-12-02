# T20 — Match flow in chat
**Status:** IN PROGRESS
**Prereqs:** T15, T19 · **Branch:** t20-chat-match-flow

## Goal
When the Teacher asks a Question already in the bank in other words, the chat asks "Same question?" before
drafting. Same shows the stored Verified Answer at once; Different lets the AI draft a new Answer using the stored
one as a reference. Part 3 of M5 (PLAN.md §6.2 `propose_match`, §6.4).

## Scope / files
Paths under `project/backend/app/`.
- `agent/tools.py`: add `propose_match(new_question_id, candidate_question_id, reason)` right after
  `save_question`: creates a pending `duplicate_candidate` (origin `chat`), sends `MatchCandidateEvent` with the
  candidate Question, and returns "Wait for the Teacher's decision. End your turn now without drafting."
- `api/matches.py`: replace the chat-origin 501 with:
  - `same` → `merge_question`; append a `system` message to the conversation ("The Teacher confirmed this is the
    same Question as … ; its Answers apply."); respond as SSE with one `AnswerEvent` per Verified Answer of the
    stored Question, then `done`. No model call.
  - `different` → `mark_different`; append a `system` message ("Teacher says these are different; draft a new
    Answer using the candidate as a reference."); respond as SSE from a new agent turn.
  - The request needs the conversation: look it up from the `question_saved` message history or add
    `conversationId` to `MatchDecisionRequest` (Scope allows that schema change; mirror it in frontend §8).
- `agent/runner.py`: add `async def run_after_decision(ctx)` **at the end of the file** (it calls `run_turn`
  without a new user message).

## Details
- T22 edits `request_params()` and history building in `runner.py` at the same time; keep this ticket's runner
  change to the new function at the end of the file.
- Different compound, value or condition must stay a Similar Question (prompt §6.3, already written in T19).

## Tests
- `tests/agent/test_match_flow.py` (scripted turns): a `propose_match` call ends the turn with
  `match_candidate`; `same` → `answer` events with `status: verified` and no model call (the fake records zero
  calls); `different` → a new streamed turn and a `question_link`; history contains both system messages.

## Check
With a real key, after `seed-demo`: ask "How does t-butyl bromide react with water by SN1?" (reworded seed
Question) → `match_candidate`; `POST /match-decisions {"decision":"same",…}` streams the Verified Answer. Ask
again in a new chat and choose `different` → a new Unverified draft streams.

## Done when
- [ ] `propose_match` stops the turn with a MatchPrompt event
- [ ] Same returns stored Verified Answers without a model call
- [ ] Different starts a new turn that drafts with the candidate as reference
- [ ] Committed: `T20: match flow in chat`

# T20 — Match flow in chat
**Status:** DONE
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
- Done as built:
  - The turn ends as soon as `propose_match`'s tool result is stored, with no closing model call (a 2-line
    `ctx.end_after_tools` exit in `run_turn`, since T22 was merged by then). The API takes a mid-conversation
    `system` message only right after a `user` message, and only as the last message or followed by an
    `assistant` turn, so the ticket's flow (model's closing line, then the note) would have been rejected
    (ASSUMPTIONS.md A29).
  - Same adds its `system` note, then a fixed assistant line ("Same question: here's the Verified Answer from
    your bank.", or the plural or "no Verified Answer yet" form). The stream sends that line as a `text_delta`
    before the `answer` events, so the live chat matches the history.
  - `conversationId` was added to `MatchDecisionRequest` (frontend §8 updated); a chat-origin decision without
    it is 422. A decision after the chat has moved on is 409 `match_out_of_date` and changes nothing (A30).
  - The notes name both Question ids, so the model knows which id to use from now on.
  - `AgentBank.propose_match` creates the candidate (proposing the same pair again returns the pending one), so
    every agent write still goes through `AgentBank`; `tests/bank/test_must_never.py` has its case.
  - `conversations.start_turn` takes the turn to run, and `conversations.stream(events)` builds the SSE
    response for both routes.
  - Check run 2026-12-02 with the real key, inside the test fixtures (test DB rolled back), after `seed-demo`.
    The ticket's wording ("How does t-butyl bromide react with water by SN1?") asks for less than the seed
    Question, so the model correctly treated it as a Similar Question and drafted. A true rewording ("Why does
    t-butyl bromide, (CH3)3CBr, undergo SN1 hydrolysis so much faster than methyl bromide, CH3Br?") gave
    `match_candidate`; Same streamed the Verified Short Answer, and a follow-up message on that history went
    through. In a new chat, Different streamed an Unverified draft with 1 reference. 13 calls, 117k tokens read
    from the cache. The Pandoc export and import tests weren't run (no Pandoc on this machine; they fail the
    same way on main).

## Tests
- `tests/agent/test_match_flow.py` (scripted turns): a `propose_match` call ends the turn with
  `match_candidate`; `same` → `answer` events with `status: verified` and no model call (the fake records zero
  calls); `different` → a new streamed turn and a `question_link`; history contains both system messages.

## Check
With a real key, after `seed-demo`: ask "How does t-butyl bromide react with water by SN1?" (reworded seed
Question) → `match_candidate`; `POST /match-decisions {"decision":"same",…}` streams the Verified Answer. Ask
again in a new chat and choose `different` → a new Unverified draft streams.

## Done when
- [x] `propose_match` stops the turn with a MatchPrompt event
- [x] Same returns stored Verified Answers without a model call
- [x] Different starts a new turn that drafts with the candidate as reference
- [x] Committed: `T20: match flow in chat`

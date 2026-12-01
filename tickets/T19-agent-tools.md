# T19 — Agent tools and system prompt
**Status:** DONE
**Prereqs:** T09, T18 · **Branch:** t19-agent-tools

## Goal
In chat, every chemistry Question is saved to the bank and answered as an Unverified draft on its own card; the
agent searches the bank first and uses the Teacher's Verified Answers as examples of wording; "make it shorter"
revises the draft; "approve it" only highlights the Approve button. Part 2 of M5 (PLAN.md §6.2, §6.3).

## Scope / files
Paths under `project/backend/app/agent/`.
- `prompt.py`: the real `SYSTEM_PROMPT` covering every bullet of PLAN.md §6.3, including the Match and Paper rules
  (T20 and T21 add those tools; the prompt is written once here so they don't edit it). Stable text only: no dates,
  ids or settings (§6.6).
- `tools.py`: `def make_tools(ctx: TurnContext, bank: AgentBank) -> list` returning `@beta_async_tool` functions,
  in this order: `search_bank`, `get_question`, `save_question`, `add_draft_answer`, `revise_draft_answer`,
  `request_approval`. Inputs validated with Pydantic. Each tool that changes something puts its event on
  `ctx.events` (`QuestionSavedEvent`, `AnswerEvent` with `references` = ids of Verified Answers passed as
  `reference_answer_ids`, `ApprovalRequestedEvent`). `search_bank` returns Question text, Answer styles and
  statuses, and the text of Verified Answers. Tools return short JSON strings; on an `AppError` they return the
  error message as the tool result so the model can recover.
- `runner.py`: `build_tools(ctx)` returns `make_tools(ctx, AgentBank(ctx.session, ctx.teacher_id))`; emit
  `StatusEvent` ("Searching your bank…", "Writing an answer…") when a tool call starts.

## Details
- Tools only ever receive an `AgentBank` (§3, ADR 0001). No `approve`, `revoke`, `delete` or edit-verified tool.
- T20 adds `propose_match` right after `save_question`; T21 adds `build_paper` right before `request_approval`.
  Keep the list one item per line so those edits merge cleanly.
- Done as built:
  - The prompt says to call `search_bank` **before** `save_question`, and to ignore the just-saved Question in a
    later search. Saving first would make the new Question its own best candidate, and once T20 lands the model
    could propose a Match with itself.
  - `references` on the `answer` event keeps only the `reference_answer_ids` that are this Teacher's Verified
    Answers; any other id is dropped.
  - Bank refusals come back as `{"error": "<message>"}` (not `is_error`), from one `_recoverable` wrapper in
    `tools.py`. `request_approval` checks that the Answer exists and is the Teacher's before it sends its event.
  - Status lines: "Searching your bank…" for `search_bank` and `get_question`, "Writing an answer…" for
    `add_draft_answer` and `revise_draft_answer`, sent on the tool call's `content_block_start` (`TOOL_STATUS` in
    `runner.py`). `save_question` and `request_approval` show none.
  - `tests/fixtures/llm.py`: `fake_anthropic.queue` also takes a function of the request, and
    `last_tool_result(request)` reads the latest tool result, so a scripted call can use an id a tool returned.
  - Check run on 2026-12-01 against a throwaway database: the three messages gave `question_saved` + `answer`
    (v1, `unverified`), then `answer` v2 for the same id with no new Question, then `approval_requested` with the
    Answer still `unverified`. `cache_read_input_tokens > 0` from the second call on.

## Tests
- `tests/agent/test_tools.py`: the tool name list contains none of `approve`, `revoke`, `delete`,
  `edit_verified`, `unapprove`; every tool's closure holds an `AgentBank` and never a `TeacherBank`;
  `add_draft_answer` creates `unverified`; `revise_draft_answer` on a Verified Answer returns the refusal text.
- `tests/agent/test_turn_events.py` with scripted tool-runner turns: save + draft → `question_saved`, `answer`,
  `done`; an approve request → `approval_requested` and the Answer stays `unverified`.

## Check
With a real key, in a new chat: "Explain the SN1 mechanism of tert-butyl bromide with water" → the stream has
`question_saved` and an `answer` with `status: unverified`, and the Question is in `GET /questions`; then "make it
shorter" → a new `answer` event for the same Answer id (version 2) and no new Question; then "approve it" →
`approval_requested`, and the Answer is still `unverified`.

## Done when
- [x] Six tools wrap `AgentBank` and send their events
- [x] The system prompt covers every §6.3 bullet
- [x] No tool can approve, revoke, delete or edit a Verified Answer (tested)
- [x] Committed: `T19: agent tools and prompt`

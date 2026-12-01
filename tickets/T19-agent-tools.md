# T19 — Agent tools and system prompt
**Status:** IN PROGRESS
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
- [ ] Six tools wrap `AgentBank` and send their events
- [ ] The system prompt covers every §6.3 bullet
- [ ] No tool can approve, revoke, delete or edit a Verified Answer (tested)
- [ ] Committed: `T19: agent tools and prompt`

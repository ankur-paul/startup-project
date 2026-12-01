# T21 — Build Papers from chat
**Status:** IN PROGRESS
**Prereqs:** T11, T19 · **Branch:** t21-chat-papers

## Goal
"Make a test of 15 questions on aldehydes" in chat produces a Paper, using Verified Answers first and drafting only
what's missing, and the chat shows one summary card with an Open Paper button. Part 4 of M5 (PLAN.md §6.2
`build_paper`; frontend §5.1).

## Scope / files
Paths under `project/backend/app/`.
- `bank/service.py`: add `AgentBank.build_paper(title, items: list[(question_id, style)]) -> Paper` right after
  `revise_draft_answer`; it calls `PaperService.create`.
- `agent/tools.py`: add `build_paper(title, items)` right before `request_approval`; sends `PaperCreatedEvent`
  with the Paper and `summary` = `{questions, verified, unverified, missing}`.

## Details
- T15 adds methods to `TeacherBank` in the same file at the same time; this ticket only touches `AgentBank`.
- T20 adds `propose_match` after `save_question` in `tools.py` at the same time; this ticket only adds before
  `request_approval`.
- The prompt rule "Verified Answers first, draft only what's missing" is already in T19's prompt.

## Tests
- `tests/agent/test_build_paper.py`: the tool creates a Paper with items in order; the summary counts are right;
  `AgentBank.build_paper` never changes any Answer's status.

## Check
With a real key, after `seed-demo`: "Make a short test of 4 questions on haloalkanes" → one `paper_created` event
with a summary; `GET /papers/<id>` has 4 items; Verified ones were reused, not redrafted.

## Done when
- [ ] `build_paper` tool creates the Paper and sends one summary event
- [ ] Committed: `T21: papers from chat`

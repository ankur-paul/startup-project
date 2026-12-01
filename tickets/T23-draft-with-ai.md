# T23 — "Draft with AI" outside chat
**Status:** IN PROGRESS
**Prereqs:** T19 · **Branch:** t23-draft-with-ai

## Goal
From a Question page or the Paper builder, "Draft with AI" creates an Unverified Answer in the chosen style without
opening a chat (frontend §5.3, §5.4; `POST /questions/:id/answers` with `draft: true`; ASSUMPTIONS.md A15).

## Scope / files
Paths under `project/backend/app/`.
- `agent/drafting.py`: `async def draft_answer(session, teacher_id, question_id, style, custom_style_name=None) ->
  Answer`: runs `AgentBank.search` for references, makes one `llm.create(purpose="draft", system=SYSTEM_PROMPT,
  …)` call asking for only the Answer body in that style, then `AgentBank.add_draft_answer(source="ai",
  reference ids …)`. No conversation stored.
- `api/answers.py`: replace the T05 `draft: true` 501 with a call to `draft_answer`; returns the `Answer`
  (status `unverified`). 409 `answer_exists` when that style exists.

## Details
- Uses the same system prompt as chat so wording rules match; the user message names the Question, style and the
  reference Answers' text.

## Tests
- `tests/agent/test_drafting.py` with `fake_anthropic`: the endpoint returns an `unverified` Answer with
  `source: ai`; the prompt sent includes the Verified reference text; an existing style → 409.

## Check
With a real key, after `seed-demo`: `POST /questions/<id>/answers {"style":"short","draft":true}` on a Question
with no Short Answer → an `unverified` Answer with a body.

## Done when
- [ ] `draft: true` creates an Unverified AI Answer through `AgentBank`
- [ ] Committed: `T23: draft with AI`

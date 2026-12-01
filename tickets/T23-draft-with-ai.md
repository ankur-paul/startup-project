# T23 — "Draft with AI" outside chat
**Status:** DONE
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
- Done as built: the `draft: true` branch is in `api/questions.py`, where `POST /questions/:id/answers` lives (not
  `api/answers.py`); the T05 501 test in `tests/api/test_answers.py` is removed.
- Done as built: reference ids aren't passed to `AgentBank.add_draft_answer`, which has no such parameter and stores
  none; outside chat there is no `answer` event to carry them. The references are the Verified Answers of the
  Question itself (other styles) and of the top 5 `AgentBank.search` results, never Unverified text.
- Done as built: the 409 `answer_exists` check (and the 422 for a Custom style with no name) runs before the model
  call, so a taken style costs nothing. A refusal, a `max_tokens` cut-off, empty text or an API error answers 502
  `draft_failed` ("The AI couldn't write a draft this time. Please try again."); the `llm_call` row is still
  committed. The call uses adaptive thinking and `settings.EFFORT`, like chat.
- Check run 2026-12-01 with the real key on a throwaway database after `seed-demo`: a Short draft on the
  Cannizzaro Question (Verified Detailed only) came back `unverified`, `source: ai`, with a body in \ce{} (6 s;
  `llm_call` purpose `draft`, 1672 in / 285 out tokens). A second request for that style gave 409. The Pandoc
  export and import tests weren't run (no Pandoc or Docker on this machine).

## Tests
- `tests/agent/test_drafting.py` with `fake_anthropic`: the endpoint returns an `unverified` Answer with
  `source: ai`; the prompt sent includes the Verified reference text; an existing style → 409.

## Check
With a real key, after `seed-demo`: `POST /questions/<id>/answers {"style":"short","draft":true}` on a Question
with no Short Answer → an `unverified` Answer with a body.

## Done when
- [x] `draft: true` creates an Unverified AI Answer through `AgentBank`
- [x] Committed: `T23: draft with AI`

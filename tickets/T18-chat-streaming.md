# T18 — Chat: conversations and streaming replies
**Status:** DONE
**Prereqs:** T03, T06 · **Branch:** t18-chat-streaming

## Goal
The Teacher can start a chat, send a message and see the reply stream back word by word; history is stored exactly
as the API returned it. No bank tools yet (T19). Part 1 of M5 (PLAN.md §6.1, §6.5, §6.6, §10).

## Scope / files
Paths under `project/backend/app/`.
- `agent/prompt.py`: `SYSTEM_PROMPT` placeholder text ("You help a chemistry teacher …"); T19 writes the real one.
- `agent/history.py`: `load(session, conversation_id) -> list[dict]` (messages in `seq` order, `system` rows sent
  as `{"role": "system", ...}` mid-conversation messages); `append(session, conversation_id, role, content)`
  (append-only, never update or delete).
- `agent/runner.py`:
  - `class TurnContext(session, teacher_id, conversation_id, events: asyncio.Queue)`.
  - `def request_params() -> dict`: `model`, `max_tokens=16000`, `thinking={"type": "adaptive"}`,
    `output_config={"effort": settings.EFFORT}`, `system=SYSTEM_PROMPT`, `cache_control` for automatic caching
    (§6.6). T22 adds the web search tool here.
  - `def build_tools(ctx) -> list`: returns `[]` for now; T19 fills it.
  - `async def run_turn(ctx)`: runs `client.beta.messages.tool_runner(..., stream=True)`; for each model turn
    stream text deltas as `TextDeltaEvent`, then append `stream.get_final_message()` content unchanged and the
    tool results from `runner.generate_tool_call_response()` when not `None`; log each call to `llm_call`
    (`purpose="chat"`); `refusal` → `ErrorEvent` with a plain message; `max_tokens` → keep the partial text and send
    an error; finally `DoneEvent`.
  - Check in the SDK docs whether the Tool Runner passes `betas=["server-side-fallback-2026-07-01"]` and
    `fallbacks="default"` through; turn them on if it does (§6.1), and note the result under Details when done.
- `api/conversations.py`: `GET /conversations` (title, date), `POST /conversations`, `GET /conversations/{id}`
  (messages for display: user text, assistant text, and the stored domain events are out of scope here),
  `POST /conversations/{id}/messages` `{text}`: saves the user message, then an SSE response (`sse-starlette`)
  reading from the event queue, heartbeat comment every 15 s. Title = first 60 characters of the first message.
  Over `CONVERSATION_MAX_MESSAGES` → 409 `conversation_too_long` (A12).
- If the client disconnects, keep the turn running to the end and save it (§10).

## Details
- Opus 5.5 checks that earlier thinking blocks are unchanged: store and resend content blocks exactly (§6.5).
- Done as built: refusal fallbacks are on. The SDK's Tool Runner (`anthropic` 2.15) passes `fallbacks` and
  `betas` through, so `request_params()` sends `fallbacks="default"` with `server-side-fallback-2026-07-01`.
- Done as built: the runner is created with `thread=False`. This SDK's Tool Runner uses a message thread by
  default (the API keeps the conversation up to an hour, and later requests send only new messages; not ZDR
  eligible). Off, every request sends the stored history exactly as `history.load` returns it (§6.5).
- Done as built: a refused reply is not stored. Its partial output is discarded, as the API docs advise, and an
  empty reply in history would break the next request. The `llm_call` row is still written.
- Done as built: a reply cut off at `max_tokens` that contains `tool_use` blocks gets an error `tool_result` for
  each one appended, so the history stays valid. Its tools never run.
- Done as built: each turn runs as its own asyncio task with its own DB session
  (`conversations.open_turn_session`); the SSE response only reads its event queue, so a disconnect doesn't stop
  the turn. `POST /conversations` returns 201.
- Done as built: two messages sent to the same conversation at once aren't serialised; the second turn's append
  can hit the `(conversation_id, seq)` unique constraint and that turn ends with an `error`. Fine for v1.
- Done as built: Check run with a real key on 2026-12-01. Three messages streamed `text_delta`s then `done`
  (~5 s each). The placeholder prompt is below Opus 5.5's 512-token cache minimum, so the first request didn't
  cache; the second wrote 630 tokens, the third read them (`cache_read_input_tokens = 630`). Turns 2 and 3 resent
  stored thinking blocks and the API accepted them. The heartbeat (sse-starlette `ping=15`) wasn't seen live
  since no turn lasted 15 s.

## Tests
- `tests/agent/test_runner.py` with `fake_anthropic`: a scripted two-delta reply produces `text_delta`,
  `text_delta`, `done`; the stored assistant content equals the fake message's content exactly (thinking block
  included); a second turn sends the stored history back unchanged; `refusal` → `error`; `llm_call` rows written.
- `tests/api/test_conversations.py`: SSE event order over HTTP; disconnect still saves the turn; message cap → 409.

## Check
With a real key: `curl -N -b jar -X POST -H 'Content-Type: application/json' -d '{"text":"What is
electronegativity?"}' localhost:8000/conversations/<id>/messages` streams `event: text_delta` lines then
`event: done`; send a second message and `select cache_read_input_tokens from llm_call order by created_at desc
limit 1` is above 0.

## Done when
- [x] Messages stream over SSE with heartbeats and a final `done`
- [x] History is append-only and resent unchanged
- [x] Refusal and max_tokens produce an `error` event
- [x] Repeat turns read from the prompt cache
- [x] Committed: `T18: chat streaming`

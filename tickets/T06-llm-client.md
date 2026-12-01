# T06 — LLM client wrapper and cost log
**Status:** TODO
**Prereqs:** T02 · **Branch:** t06-llm-client

## Goal
Every model call goes through one place that logs tokens and timing to `llm_call`, and tests get a fake client, so
chat, extraction and tagging never call the real API in tests. Prefactoring for T16–T23 (PLAN.md §6.6, §11).

## Scope / files
Paths under `project/backend/`.
- `app/llm.py`:
  - `get_client() -> AsyncAnthropic` (cached; reads `ANTHROPIC_API_KEY`). Overridable for tests via
    `set_client_for_tests(client)`.
  - `async def log_call(session, purpose: str, message, duration_ms: int) -> None`: writes `llm_call` with model,
    `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `stop_reason`.
  - `async def create(session, purpose, **params)` and `async def parse(session, purpose, output_format, **params)`:
    thin wrappers over `client.messages.create` / `client.messages.parse` that default `model=settings.MODEL`,
    time the call and log it.
- `tests/fixtures/llm.py`: `fake_anthropic` fixture: a fake `AsyncAnthropic` whose `messages.create`/`parse`
  return queued responses (`fake.queue(message)`), and whose `beta.messages.tool_runner` replays a scripted list of
  model turns (text blocks, tool_use blocks, a final `stop_reason`). Installs itself with `set_client_for_tests`.
  T18 and T19 build on it; keep the scripting API small and documented in the module docstring.
- `app/cli.py` under `# --- llm ---`: `llm-ping`: one tiny real call ("Reply with OK"), prints the reply and the
  token counts.

## Details
- No retries here beyond the SDK's defaults.
- Never log message content to `llm_call`, only counts and metadata.

## Tests
- `tests/test_llm.py`: `create` with the fake client writes one `llm_call` row with the token counts from the fake
  `usage`; `parse` returns the parsed object; the fake tool runner replays two turns.

## Check
With a real key in `.env`: `docker compose exec api python -m app.cli llm-ping` prints `OK` and token counts, and
`select purpose, input_tokens from llm_call` shows the row.

## Done when
- [ ] `app/llm.py` wraps create/parse and logs every call
- [ ] `fake_anthropic` fixture can script plain replies and tool-runner turns
- [ ] `llm-ping` works against the real API
- [ ] Committed: `T06: llm client and cost log`

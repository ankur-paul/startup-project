"""Every model call goes through here, so each one is timed and logged to `llm_call` (PLAN.md §6.6).

- `create(session, purpose, **params)` and `parse(session, purpose, output_format, **params)` wrap
  `client.messages.create` / `client.messages.parse`. They default `model` to `settings.MODEL`, time
  the call and write one `llm_call` row.
- Code that runs its own loop (the chat agent's tool runner) calls `get_client()` directly and
  `log_call()` once per model reply.
- Tests swap the client with `set_client_for_tests()`; the `fake_anthropic` fixture
  (`tests/fixtures/llm.py`) does that for you.

`log_call` adds the row and flushes; the caller's commit saves it. Only counts and metadata are
logged, never message content. No retries beyond the SDK's defaults.
"""

import time
from typing import Any

from anthropic import AsyncAnthropic
from anthropic.types import Message
from anthropic.types.parsed_message import ParsedMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.models import LlmCall
from app.config import get_settings

DEFAULT_MAX_TOKENS = 16000

_client: AsyncAnthropic | None = None


def get_client() -> AsyncAnthropic:
    """The shared client, made on first use from `ANTHROPIC_API_KEY`."""
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=get_settings().ANTHROPIC_API_KEY)
    return _client


def set_client_for_tests(client: AsyncAnthropic | None) -> None:
    """Use `client` for every call until reset with `None`."""
    global _client
    _client = client


async def log_call(session: AsyncSession, purpose: str, message: Any, duration_ms: int) -> None:
    """Write one `llm_call` row for a reply (a `Message` or `BetaMessage`)."""
    usage = message.usage
    session.add(
        LlmCall(
            purpose=purpose,
            model=message.model,
            input_tokens=usage.input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
            cache_read_input_tokens=usage.cache_read_input_tokens or 0,
            cache_creation_input_tokens=usage.cache_creation_input_tokens or 0,
            stop_reason=message.stop_reason,
            duration_ms=duration_ms,
        )
    )
    await session.flush()


def _with_defaults(params: dict[str, Any]) -> dict[str, Any]:
    return {"model": get_settings().MODEL, "max_tokens": DEFAULT_MAX_TOKENS, **params}


def _elapsed_ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


async def create(session: AsyncSession, purpose: str, **params: Any) -> Message:
    """`client.messages.create(**params)`, logged under `purpose`."""
    start = time.perf_counter()
    message = await get_client().messages.create(**_with_defaults(params))
    await log_call(session, purpose, message, _elapsed_ms(start))
    return message


async def parse[T](
    session: AsyncSession, purpose: str, output_format: type[T], **params: Any
) -> ParsedMessage[T]:
    """`client.messages.parse(output_format=..., **params)`, logged under `purpose`.

    The validated object is `result.parsed_output`.
    """
    start = time.perf_counter()
    message = await get_client().messages.parse(
        output_format=output_format, **_with_defaults(params)
    )
    await log_call(session, purpose, message, _elapsed_ms(start))
    return message

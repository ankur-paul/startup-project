"""One chat turn: run the Tool Runner, stream the reply, store every message (PLAN.md §6.1).

`run_turn(ctx)` loads the conversation (the Teacher's new message is already saved), runs
`client.beta.messages.tool_runner(..., stream=True)` and, for each model reply:

- puts a `TextDeltaEvent` on `ctx.events` for every text delta (with `TEXT_SEPARATOR` before text
  that follows another block), and a `StatusEvent` when a call to one of our tools starts (the tools
  themselves send the domain events);
- logs the call to `llm_call` (`purpose="chat"`);
- appends the reply's content blocks unchanged, then the tool results when tools ran;
- commits, so a turn that fails later keeps the replies before it.

Before the first request it adds a `system` message with the Teacher's preferred websites when
they differ from the last ones this conversation was told (§6.3), so the system prompt stays fixed.

A tool can end the turn early (`ctx.end_after_tools`): `propose_match` does, so the Teacher decides
before anything is drafted, and `run_after_decision` carries on from there.

It always ends with a `DoneEvent`. A refusal, a reply cut off at `max_tokens`, or a failed call
send an `ErrorEvent` first.

The runner sends the full history on every request (`thread=False`), so what the API sees is
exactly what `history.load` returns.
"""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.agent import history
from app.agent.events import ChatEvent, DoneEvent, ErrorEvent, StatusEvent, TextDeltaEvent
from app.agent.models import MessageRole
from app.agent.prompt import SYSTEM_PROMPT
from app.agent.tools import make_tools
from app.bank.models import Teacher
from app.bank.service import AgentBank
from app.config import get_settings

log = logging.getLogger(__name__)

PURPOSE = "chat"

REFUSAL_MESSAGE = "I can't help with that request. Try asking it a different way."
CUT_OFF_MESSAGE = "The reply was too long and got cut off. Try asking for a shorter answer."
FAILED_MESSAGE = "Something went wrong getting a reply. Please try again."
CUT_OFF_TOOL_RESULT = "Not run: the reply was cut off before this call finished."

SEARCHING = "Searching your bank…"
WRITING = "Writing an answer…"
SEARCHING_WEB = "Searching the web…"
TOOL_STATUS = {
    "search_bank": SEARCHING,
    "get_question": SEARCHING,
    "add_draft_answer": WRITING,
    "revise_draft_answer": WRITING,
    "web_search": SEARCHING_WEB,
}
"""The status line shown while a tool call (ours or the server's) streams in. Others show none.

Web search is called directly, never from code (`web_search_tool`), so there is no code execution
step to show.
"""

TEXT_SEPARATOR = "\n\n"
"""Sent before text that follows a tool call, thinking or an earlier reply in the same turn, so
"I'll check your bank." and "Found it." don't run together. Text blocks next to each other (a reply
split by citations) join as they are."""

SITES_NOTE_PREFIX = "The Teacher's preferred websites:"


@dataclass
class TurnContext:
    session: AsyncSession
    teacher_id: uuid.UUID
    conversation_id: uuid.UUID
    events: asyncio.Queue[ChatEvent]
    end_after_tools: bool = False
    """Set by a tool (`propose_match`): end the turn once this reply's tool results are stored,
    without another model call, so the history ends on that `user` message (ASSUMPTIONS.md A29)."""


def request_params() -> dict[str, Any]:
    """Everything sent on each request except `messages` and `tools`.

    Nothing here changes per request, so the prefix caches (§6.6). Refusals fall back to another
    model on the server (§6.1).
    """
    settings = get_settings()
    return {
        "model": settings.MODEL,
        "max_tokens": llm.DEFAULT_MAX_TOKENS,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": settings.EFFORT},
        "system": SYSTEM_PROMPT,
        "cache_control": {"type": "ephemeral"},
        "betas": ["server-side-fallback-2026-07-01"],
        "fallbacks": "default",
    }


def web_search_tool() -> dict[str, Any]:
    """The server's web search, limited to `WEB_SEARCH_MAX_USES` searches per turn (§6.6).

    `allowed_callers: ["direct"]` turns off dynamic filtering. Without it the API gives the model a
    code execution sandbox that can write files to the Files API, which the app never shows, and
    the model then tells the Teacher it attached them (ASSUMPTIONS.md A31).
    """
    return {
        "type": "web_search_20260209",
        "name": "web_search",
        "max_uses": get_settings().WEB_SEARCH_MAX_USES,
        "allowed_callers": ["direct"],
    }


def build_tools(ctx: TurnContext) -> list[Any]:
    """The agent's tools for this turn. They only ever get an `AgentBank` (ADR 0001)."""
    return make_tools(ctx, AgentBank(ctx.session, ctx.teacher_id))


def sites_note(sites: list[str]) -> str:
    """The system message that tells the model the Teacher's preferred websites."""
    if not sites:
        return f"{SITES_NOTE_PREFIX} none."
    return f"{SITES_NOTE_PREFIX} {', '.join(sites)}. Search these first with `site:`."


def _last_sites_note(messages: list[dict[str, Any]]) -> str | None:
    for message in reversed(messages):
        content = message["content"]
        if (
            message["role"] == "system"
            and isinstance(content, str)
            and content.startswith(SITES_NOTE_PREFIX)
        ):
            return content
    return None


async def _add_sites_note(ctx: TurnContext, messages: list[dict[str, Any]]) -> None:
    """Append the preferred websites as a `system` message when they changed (§6.3).

    It goes after the Teacher's new message: the API takes a system message only after a user
    message. When the history ends any other way (e.g. a Match decision's system message), the note
    waits for the next turn.
    """
    if not messages or messages[-1]["role"] != MessageRole.user:
        return
    teacher = await ctx.session.get(Teacher, ctx.teacher_id)
    sites = teacher.preferred_sites if teacher is not None else []
    last = _last_sites_note(messages)
    note = sites_note(sites)
    if note == last or (last is None and not sites):
        return
    await history.append(ctx.session, ctx.conversation_id, MessageRole.system, note)
    await ctx.session.commit()
    messages.append({"role": MessageRole.system.value, "content": note})


def _content(message: Any) -> list[dict[str, Any]]:
    """The reply's content blocks as the API sent them."""
    return [block.to_dict(mode="json") for block in message.content]


def _cut_off_tool_results(content: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Error results for the tool calls in a cut-off reply, so the history stays valid."""
    return [
        {
            "type": "tool_result",
            "tool_use_id": block["id"],
            "content": CUT_OFF_TOOL_RESULT,
            "is_error": True,
        }
        for block in content
        if block.get("type") == "tool_use"
    ]


async def _emit(ctx: TurnContext, event: ChatEvent) -> None:
    await ctx.events.put(event)


async def run_turn(ctx: TurnContext) -> None:
    session = ctx.session
    runner = None
    try:
        messages = await history.load(session, ctx.conversation_id)
        await _add_sites_note(ctx, messages)
        runner = llm.get_client().beta.messages.tool_runner(
            **request_params(),
            tools=[*build_tools(ctx), web_search_tool()],  # web search last: a fixed order caches
            messages=messages,
            stream=True,
            thread=False,
        )
        start = time.perf_counter()
        sent_text = False  # any text sent in this turn yet
        gap = False  # a new reply, or a block other than text, since the last text sent
        async for stream in runner:
            gap = True
            async for event in stream:
                if event.type == "content_block_delta" and event.delta.type == "text_delta":
                    if sent_text and gap:
                        await _emit(ctx, TextDeltaEvent(text=TEXT_SEPARATOR))
                    sent_text, gap = True, False
                    await _emit(ctx, TextDeltaEvent(text=event.delta.text))
                elif event.type == "content_block_start" and event.content_block.type != "text":
                    gap = True
                    if event.content_block.type in ("tool_use", "server_tool_use"):
                        status = TOOL_STATUS.get(event.content_block.name)
                        if status is not None:
                            await _emit(ctx, StatusEvent(text=status))
            message = await stream.get_final_message()
            duration_ms = round((time.perf_counter() - start) * 1000)
            await llm.log_call(session, PURPOSE, message, duration_ms)

            if message.stop_reason == "refusal":
                # Every fallback model declined too. The partial reply is discarded, not stored (an
                # empty or half reply would break the next request).
                await session.commit()
                await _emit(ctx, ErrorEvent(message=REFUSAL_MESSAGE))
                break

            content = _content(message)
            if content:
                await history.append(session, ctx.conversation_id, MessageRole.assistant, content)

            if message.stop_reason == "max_tokens":
                # Keep the partial text. Never run the tools of a cut-off reply.
                tool_results = _cut_off_tool_results(content)
                if tool_results:
                    await history.append(
                        session, ctx.conversation_id, MessageRole.user, tool_results
                    )
                await session.commit()
                await _emit(ctx, ErrorEvent(message=CUT_OFF_MESSAGE))
                break

            if message.stop_reason == "tool_use":
                response = await runner.generate_tool_call_response()
                if response is not None:
                    await history.append(
                        session, ctx.conversation_id, MessageRole.user, list(response["content"])
                    )
            await session.commit()
            if ctx.end_after_tools:
                break
            start = time.perf_counter()
    except Exception:
        log.exception("Chat turn failed (conversation %s)", ctx.conversation_id)
        await session.rollback()
        await _emit(ctx, ErrorEvent(message=FAILED_MESSAGE))
    finally:
        if runner is not None:
            await runner.close()
        await _emit(ctx, DoneEvent())


async def run_after_decision(ctx: TurnContext) -> None:
    """The turn after the Teacher picks Different on a Match prompt (PLAN.md §6.4, T20).

    No new Teacher message: the history ends with `propose_match`'s tool result and the decision's
    `system` note, and the model replies to that. The preferred-websites note waits for the next
    Teacher message, since a system message can't follow another one here.
    """
    await run_turn(ctx)

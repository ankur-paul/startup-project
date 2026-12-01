"""`fake_anthropic`: a model that replies with what the test queued, never the real API.

The fake is a real `AsyncAnthropic` whose HTTP transport is replaced: each request to
`/v1/messages` takes the next queued reply. So `messages.create`, `messages.parse` (with its
parsing) and `beta.messages.tool_runner` all run the SDK's own code, and the tool runner really
calls your tool functions for the `tool_use` blocks you script. The fixture installs itself with
`app.llm.set_client_for_tests` and resets it afterwards.

Scripting API:

    from tests.fixtures.llm import reply, text, tool_use

    fake_anthropic.queue(reply("OK"))                          # one plain text reply
    fake_anthropic.queue(reply(text('{"n": 2}')))              # what `parse` validates
    fake_anthropic.queue(                                      # a tool-runner turn ...
        reply(tool_use("search_bank", {"query": "SN1"})),      #   stop_reason "tool_use"
        reply("Found 2 similar questions."),                   #   ... then the final reply
    )
    fake_anthropic.queue(lambda request: reply(...))           # built when the request comes in
    fake_anthropic.requests      # the JSON bodies sent, oldest first

- `reply(*blocks, stop_reason=None, input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
  cache_creation_input_tokens=0, model=None)` builds one Message. A bare string is a text block.
  `stop_reason` defaults to `"tool_use"` when there's a `tool_use` block, else `"end_turn"`.
- `text(s)` and `tool_use(name, input, id=None)` build content blocks; pass other block shapes
  (thinking, server tool results) as plain dicts in the API's wire format.
- A queued function gets the request's JSON body and returns the reply, so a scripted tool call can
  use an id an earlier tool returned (`last_tool_result(request)`).
- A request with nothing queued fails with a 400 whose message says so.

Streaming: a request with `"stream": true` (`messages.stream`, `tool_runner(..., stream=True)`)
gets the same queued reply as SSE events. Each text block streams one `text_delta` per word, so
`reply("Hello world")` streams "Hello " then "world"; thinking blocks stream their text and
signature, `tool_use` blocks their input as one `input_json_delta`, other blocks arrive whole.
"""

import copy
import itertools
import json
import re
from collections import deque
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from anthropic import AsyncAnthropic

from app import llm
from app.config import get_settings

_ids = itertools.count(1)


def text(s: str) -> dict[str, Any]:
    return {"type": "text", "text": s, "citations": None}


def tool_use(name: str, input: dict[str, Any], id: str | None = None) -> dict[str, Any]:
    block_id = id or f"toolu_fake_{next(_ids)}"
    return {"type": "tool_use", "id": block_id, "name": name, "input": input}


def reply(
    *blocks: str | dict[str, Any],
    stop_reason: str | None = None,
    input_tokens: int = 10,
    output_tokens: int = 5,
    cache_read_input_tokens: int = 0,
    cache_creation_input_tokens: int = 0,
    model: str | None = None,
) -> dict[str, Any]:
    content = [text(b) if isinstance(b, str) else b for b in blocks]
    if stop_reason is None:
        stop_reason = "tool_use" if any(b["type"] == "tool_use" for b in content) else "end_turn"
    return {
        "id": f"msg_fake_{next(_ids)}",
        "type": "message",
        "role": "assistant",
        "model": model or get_settings().MODEL,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_read_input_tokens": cache_read_input_tokens,
            "cache_creation_input_tokens": cache_creation_input_tokens,
        },
    }


def last_tool_result(request: dict[str, Any]) -> Any:
    """The JSON of the last tool result in `request`'s messages."""
    for block in reversed(request["messages"][-1]["content"]):
        if block.get("type") == "tool_result":
            return json.loads(block["content"])
    raise AssertionError("the request's last message has no tool result")


Reply = dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]]


class FakeAnthropic(AsyncAnthropic):
    def __init__(self) -> None:
        self._replies: deque[Reply] = deque()
        self.requests: list[dict[str, Any]] = []
        transport = httpx2.MockTransport(self._handle)
        super().__init__(
            api_key="test-key",
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=transport),
        )

    def queue(self, *replies: Reply) -> None:
        """Add replies, served one per request in order. A function is called with the request."""
        self._replies.extend(replies)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        if not request.url.path.endswith("/v1/messages"):
            return _error(404, f"fake_anthropic doesn't serve {request.url.path}")
        body = json.loads(request.content)
        self.requests.append(body)
        if not self._replies:
            return _error(400, "fake_anthropic: a model call was made with no reply queued")
        queued = self._replies.popleft()
        message = queued(body) if callable(queued) else queued
        if body.get("stream"):
            return httpx2.Response(
                200,
                content=_sse_body(message),
                headers={"content-type": "text/event-stream"},
            )
        return httpx2.Response(200, json=message)


def _words(s: str) -> list[str]:
    return re.findall(r"\s*\S+\s*", s) or ([s] if s else [])


def _block_events(index: int, block: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """`content_block_start`, its deltas and `content_block_stop` for one block."""
    kind = block["type"]
    if kind == "text":
        start = {**block, "text": ""}
        deltas = [{"type": "text_delta", "text": word} for word in _words(block["text"])]
    elif kind == "thinking":
        start = {**block, "thinking": "", "signature": ""}
        deltas = []
        if block["thinking"]:
            deltas.append({"type": "thinking_delta", "thinking": block["thinking"]})
        deltas.append({"type": "signature_delta", "signature": block["signature"]})
    elif kind == "tool_use":
        start = {**block, "input": {}}
        deltas = [{"type": "input_json_delta", "partial_json": json.dumps(block["input"])}]
    else:
        start, deltas = block, []
    yield {"type": "content_block_start", "index": index, "content_block": start}
    for delta in deltas:
        yield {"type": "content_block_delta", "index": index, "delta": delta}
    yield {"type": "content_block_stop", "index": index}


def _sse_body(message: dict[str, Any]) -> bytes:
    """`message` as the API streams it."""
    started = copy.deepcopy(message)
    started.update(content=[], stop_reason=None, stop_sequence=None)
    started["usage"]["output_tokens"] = 0
    events = [{"type": "message_start", "message": started}]
    for index, block in enumerate(message["content"]):
        events.extend(_block_events(index, block))
    events.append(
        {
            "type": "message_delta",
            "delta": {"stop_reason": message["stop_reason"], "stop_sequence": None},
            "usage": {"output_tokens": message["usage"]["output_tokens"]},
        }
    )
    events.append({"type": "message_stop"})
    return "".join(
        f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events
    ).encode()


def _error(status: int, message: str) -> httpx2.Response:
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": message}}
    return httpx2.Response(status, json=body)


@pytest.fixture
def fake_anthropic() -> Iterator[FakeAnthropic]:
    fake = FakeAnthropic()
    llm.set_client_for_tests(fake)
    try:
        yield fake
    finally:
        llm.set_client_for_tests(None)

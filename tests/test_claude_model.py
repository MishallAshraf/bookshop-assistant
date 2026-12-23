"""The adapter, through the real SDK, with a fake network underneath."""

import asyncio
import json
from typing import Any

import anthropic
import httpx2
import pytest

from bookshop.application.ports import ModelError, ModelTurn, TextDelta
from bookshop.infrastructure.claude_model import ClaudeModel

TOOLS = [{"name": "search_books", "description": "d", "input_schema": {"type": "object"}}]


def sse(*events: dict[str, Any]) -> str:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


REPLY = sse(
    {"type": "message_start", "message": {
        "id": "m1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
        "content": [], "stop_reason": None, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 1, "cache_read_input_tokens": 90,
                  "cache_creation_input_tokens": 0}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Look"}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "ing"}},
    {"type": "content_block_stop", "index": 0},
    {"type": "content_block_start", "index": 1, "content_block": {
        "type": "tool_use", "id": "toolu_1", "name": "search_books", "input": {}}},
    {"type": "content_block_delta", "index": 1, "delta": {
        "type": "input_json_delta", "partial_json": '{"query": "br'}},
    {"type": "content_block_delta", "index": 1, "delta": {
        "type": "input_json_delta", "partial_json": 'ead"}'}},
    {"type": "content_block_stop", "index": 1},
    {"type": "message_delta", "delta": {"stop_reason": "tool_use", "stop_sequence": None},
     "usage": {"output_tokens": 20}},
    {"type": "message_stop"},
)


def run(handler: Any, messages: Any = None) -> list[Any]:
    async def collect() -> list[Any]:
        http = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))
        async with anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0) as c:
            model = ClaudeModel(c, "claude-opus-5-6", "low")
            asked = messages or [{"role": "user", "content": "hi"}]
            return [item async for item in model.stream("sys", TOOLS, asked)]

    return asyncio.run(collect())


def test_streams_text_then_one_turn() -> None:
    sent: list[Any] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append((json.loads(request.content), request.headers))
        return httpx2.Response(200, text=REPLY, headers={"content-type": "text/event-stream"})

    *text, turn = run(handler)
    assert text == [TextDelta("Look"), TextDelta("ing")]
    assert isinstance(turn, ModelTurn) and turn.stop_reason == "tool_use"
    assert turn.tool_calls[0].arguments == {"query": "bread"}
    assert (turn.input_tokens, turn.output_tokens) == (100, 20)

    body, headers = sent[0]
    assert body["stream"] is True and body["output_config"] == {"effort": "low"}
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in headers["anthropic-beta"]

    # The SDK's own blocks must survive being sent back on the next step.
    result = {"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}", "is_error": False}
    run(handler, [{"role": "user", "content": "hi"}, {"role": "assistant", "content": turn.content},
                  {"role": "user", "content": [result]}])
    replayed = sent[1][0]["messages"][1]["content"]
    assert replayed[1]["type"] == "tool_use" and replayed[1]["input"] == {"query": "bread"}


@pytest.mark.parametrize("status, words", [(401, "set up"), (429, "busy"), (500, "problem")])
def test_errors_are_safe_to_show(status: int, words: str) -> None:
    error = {"type": "error", "error": {"type": "x", "message": "secret detail"}}
    with pytest.raises(ModelError, match=words) as caught:
        run(lambda _: httpx2.Response(status, json=error))
    assert "secret" not in str(caught.value)

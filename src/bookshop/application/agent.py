"""The agent loop: ask the model, run the tools it wants, repeat."""

import asyncio
import time
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from bookshop.application.ports import ChatModel, ModelError, ModelTurn, TextDelta, ToolCall
from bookshop.application.prompt import system_prompt
from bookshop.application.tools import Toolbox, ToolResult
from bookshop.domain.models import Viewer


@dataclass(frozen=True)
class ToolStarted:
    id: str
    name: str
    arguments: Any


@dataclass(frozen=True)
class ToolFinished:
    id: str
    name: str
    ok: bool
    content: str
    milliseconds: int


@dataclass(frozen=True)
class Finished:
    messages: list[dict[str, Any]]
    steps: int
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Failed:
    message: str


Event = TextDelta | ToolStarted | ToolFinished | Finished | Failed

STOP_MESSAGES = {
    "refusal": "I can't help with that request.",
    "max_tokens": "The answer was too long to finish. Try a narrower question.",
}


@dataclass(frozen=True)
class Agent:
    model: ChatModel
    toolbox: Toolbox
    max_steps: int = 8
    max_seconds: float = 120

    async def run(
        self, viewer: Viewer, history: list[dict[str, Any]], question: str
    ) -> AsyncGenerator[Event]:
        """Ends with exactly one Finished or Failed. `history` is never changed."""
        messages = [*history, {"role": "user", "content": question}]
        system, tools = system_prompt(viewer), self.toolbox.definitions()
        deadline = time.monotonic() + self.max_seconds
        tokens_in = tokens_out = 0

        for step in range(1, self.max_steps + 1):
            turn: ModelTurn | None = None
            try:
                # aclosing ends the model request at once if the user stops the reply.
                async with aclosing(self.model.stream(system, tools, messages)) as stream:
                    async for item in stream:
                        if isinstance(item, ModelTurn):
                            turn = item
                        else:
                            yield item
            except ModelError as error:
                yield Failed(str(error))
                return
            if turn is None:
                yield Failed("The reply ended early. Please try again.")
                return

            tokens_in += turn.input_tokens
            tokens_out += turn.output_tokens
            messages.append({"role": "assistant", "content": turn.content})
            if turn.stop_reason == "end_turn":
                yield Finished(messages, step, tokens_in, tokens_out)
                return
            # Any other stop can leave a half-written tool call, which must not run.
            if turn.stop_reason != "tool_use" or not turn.tool_calls:
                message = STOP_MESSAGES.get(turn.stop_reason, "The reply could not be finished.")
                yield Failed(message)
                return

            for call in turn.tool_calls:
                yield ToolStarted(call.id, call.name, call.arguments)
            outcomes = await asyncio.gather(*(self._run(viewer, c) for c in turn.tool_calls))
            for call, (result, ms) in zip(turn.tool_calls, outcomes, strict=True):
                yield ToolFinished(call.id, call.name, result.ok, result.content, ms)
            # All results go back in one message, as the API expects.
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": call.id, "content": result.content,
                 "is_error": not result.ok}
                for call, (result, _) in zip(turn.tool_calls, outcomes, strict=True)
            ]})
            if time.monotonic() > deadline:
                yield Failed("This took too long, so I stopped. Try a narrower question.")
                return
        yield Failed("This needed too many steps, so I stopped. Try a narrower question.")

    async def _run(self, viewer: Viewer, call: ToolCall) -> tuple[ToolResult, int]:
        started = time.monotonic()
        # Tools block on SQLite, so keep them off the event loop.
        result = await asyncio.to_thread(self.toolbox.run, viewer, call)
        return result, round((time.monotonic() - started) * 1000)

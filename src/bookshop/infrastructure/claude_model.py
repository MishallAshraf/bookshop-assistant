import logging
from collections.abc import AsyncGenerator
from typing import Any

import anthropic

from bookshop.application.ports import ModelError, ModelTurn, TextDelta, ToolCall

log = logging.getLogger(__name__)
MAX_TOKENS = 16_000


class ClaudeModel:
    def __init__(self, client: anthropic.AsyncAnthropic, model: str, effort: str) -> None:
        self._client, self._model, self._effort = client, model, effort

    async def stream(
        self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> AsyncGenerator[TextDelta | ModelTurn]:
        request: dict[str, Any] = {
            "model": self._model,
            "max_tokens": MAX_TOKENS,
            "system": system,
            "messages": messages,
            # Inputs arrive unchecked with eager streaming; Toolbox validates them.
            "tools": [{**tool, "eager_input_streaming": True} for tool in tools],
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": self._effort},
            "cache_control": {"type": "ephemeral"},
            # If safety checks wrongly decline, the API retries on another model.
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
        try:
            async with self._client.beta.messages.stream(**request) as stream:
                async for event in stream:
                    if event.type == "text":
                        yield TextDelta(event.text)
                final = await stream.get_final_message()
        except anthropic.AuthenticationError as error:
            log.error("Claude rejected the credentials: %s", error)
            raise ModelError("The assistant is not set up correctly.") from error
        except anthropic.RateLimitError as error:
            raise ModelError("The assistant is busy. Please try again in a minute.") from error
        except anthropic.APIConnectionError as error:
            raise ModelError("The assistant could not be reached. Please try again.") from error
        except anthropic.AnthropicError as error:
            log.exception("Claude request failed")
            raise ModelError("The assistant had a problem. Please try again.") from error
        except ValueError as error:
            # The SDK raises this for a tool input it cannot parse at all.
            log.warning("Unreadable tool input from the model: %s", error)
            raise ModelError("The assistant had a problem. Please try again.") from error

        usage = final.usage
        yield ModelTurn(
            stop_reason=final.stop_reason or "unknown",
            content=final.content,
            tool_calls=[
                ToolCall(block.id, block.name, block.input)
                for block in final.content
                if block.type == "tool_use"
            ],
            input_tokens=usage.input_tokens
            + (usage.cache_read_input_tokens or 0)
            + (usage.cache_creation_input_tokens or 0),
            output_tokens=usage.output_tokens,
        )

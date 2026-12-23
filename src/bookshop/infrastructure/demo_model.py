"""A rule-based stand-in, so the app runs with no account and no network.

It understands a handful of phrasings. It proves the plumbing, not the intelligence.
"""

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

from bookshop.application.ports import ModelTurn, TextDelta, ToolCall

DATA_WORDS = ("how many", "best-selling", "best selling", "sold", "sales", "revenue", "in stock")
GENRES = (
    "fantasy", "science fiction", "mystery", "thriller", "cookery", "gardening", "history",
    "romance", "children", "self-help",
)


class DemoModel:
    def __init__(self, delay: float = 0.02) -> None:
        self._delay = delay

    async def stream(
        self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> AsyncGenerator[TextDelta | ModelTurn]:
        start = max(i for i, m in enumerate(messages) if isinstance(m["content"], str))
        question = messages[start]["content"].lower()
        results = [
            json.loads(block["content"])
            for message in messages[start + 1 :] if message["role"] == "user"
            for block in message["content"]
        ]
        wants_data = any(word in question for word in DATA_WORDS)
        if not results:
            name, arguments = (
                ("describe_data", {}) if wants_data
                else ("search_books", {"query": question[:300], "limit": 3})
            )
            yield _call(name, arguments, len(messages))
            return
        if wants_data and len(results) == 1:
            yield _call("query_data", _plan(question), len(messages))
            return

        text = _answer(results[-1])
        for word in text.split(" "):
            await asyncio.sleep(self._delay)
            yield TextDelta(word + " ")
        yield ModelTurn("end_turn", [{"type": "text", "text": text}])


def _call(name: str, arguments: dict[str, Any], position: int) -> ModelTurn:
    call = ToolCall(f"demo_{position}", name, arguments)
    block = {"type": "tool_use", "id": call.id, "name": name, "input": arguments}
    return ModelTurn("tool_use", [block], [call])


def _plan(question: str) -> dict[str, Any]:
    stock = "stock" in question
    plan: dict[str, Any] = {
        "dataset": "stock" if stock else "sales",
        "measures": ["copies"] if stock else ["revenue" if "revenue" in question else "units"],
        "filters": [{"field": "genre", "values": [g]} for g in GENRES if g in question],
        "limit": 5,
    }
    for word in ("genre", "author", "branch", "month"):
        if word in question:
            plan["group_by"] = [word]
            break
    else:
        if "best" in question:
            plan["group_by"] = ["title"]
    if plan.get("group_by") == ["month"]:
        plan |= {"sort": "label", "limit": 12}
    return plan


def _answer(result: dict[str, Any]) -> str:
    if "problems" in result:
        return "I could not look that up: " + " ".join(result["problems"])
    if "books" in result:
        if not result["books"]:
            return "I could not find a book like that."
        lines = [f"- {b['title']} by {b['author']}: {b['description']}" for b in result["books"]]
        return "You might like:\n" + "\n".join(lines)
    lines = ["- " + ", ".join(f"{k}: {v}" for k, v in row.items()) for row in result["rows"]]
    return "\n".join([*(lines and ["Here is what I found:"]), *lines, *result["notes"]])

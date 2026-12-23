"""What the application needs from the outside world."""

from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from bookshop.application.plan import QueryPlan
from bookshop.domain.models import Book


@dataclass(frozen=True)
class QueryResult:
    rows: list[dict[str, Any]]
    truncated: bool


class Shelf(Protocol):
    def get(self, book_id: str) -> Book | None: ...
    def get_many(self, book_ids: Sequence[str]) -> list[Book]: ...
    def stock(self, book_id: str) -> dict[str, int]: ...


class Ranker(Protocol):
    def rank(self, query: str, genre: str | None, limit: int) -> list[str]:
        """Book ids, best first. Leaves out anything too weak to be useful."""


class Warehouse(Protocol):
    def run(self, plan: QueryPlan, only_branch: str | None) -> QueryResult: ...
    def known_values(self) -> dict[str, list[str]]:
        """Allowed values for fields with few of them, such as genre."""


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Any  # unchecked model output


@dataclass(frozen=True)
class ModelTurn:
    stop_reason: str
    # Provider's own blocks. Sent back unchanged on the next step.
    content: Any
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class ModelError(Exception):
    """The model could not answer. The message is safe to show to a user."""


class ChatModel(Protocol):
    def stream(
        self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> AsyncGenerator[TextDelta | ModelTurn]:
        """Yield text as it arrives, then exactly one ModelTurn."""

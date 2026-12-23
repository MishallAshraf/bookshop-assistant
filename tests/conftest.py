import socket
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from pathlib import Path
from typing import Any

import pytest

from bookshop.application.ports import ModelTurn, TextDelta, ToolCall
from bookshop.config import Settings
from bookshop.domain.models import Role, Viewer
from bookshop.infrastructure.database import create_if_missing

CUSTOMER = Viewer("casey", "Casey", Role.CUSTOMER)
STAFF = Viewer("sam", "Sam", Role.STAFF, "Harbour")
MANAGER = Viewer("morgan", "Morgan", Role.MANAGER)


class NetworkUsed(BaseException):
    """Not an Exception, so no error handler can hide it."""


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real = socket.socket.connect

    def connect(self: socket.socket, address: Any) -> None:
        # Windows event loops connect to themselves over loopback.
        if self.family != getattr(socket, "AF_UNIX", None) and address[0] not in (
            "127.0.0.1", "::1"
        ):
            raise NetworkUsed(address)
        real(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)


@pytest.fixture(scope="session")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("db") / "test.db"
    create_if_missing(path)
    return path


@pytest.fixture
def settings(database: Path) -> Settings:
    return Settings(database=database)


Step = list[TextDelta | ModelTurn | Exception] | Callable[[], AsyncGenerator[Any]]


class ScriptedModel:
    """Plays back prepared turns and remembers what it was sent."""

    def __init__(self, *steps: Step) -> None:
        self.steps = list(steps)
        self.seen: list[list[dict[str, Any]]] = []

    async def stream(self, system: str, tools: Any, messages: Any) -> AsyncGenerator[Any]:
        self.seen.append(list(messages))
        step = self.steps.pop(0)
        if callable(step):
            async with aclosing(step()) as items:
                async for item in items:
                    yield item
            return
        for item in step:
            if isinstance(item, Exception):
                raise item
            yield item


def says(text: str) -> Step:
    return [TextDelta(text), ModelTurn("end_turn", [{"type": "text", "text": text}])]


def calls(*wanted: tuple[str, Any], stop: str = "tool_use") -> Step:
    made = [ToolCall(f"t{i}", name, arguments) for i, (name, arguments) in enumerate(wanted)]
    blocks = [
        {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments} for c in made
    ]
    return [ModelTurn(stop, blocks, made)]

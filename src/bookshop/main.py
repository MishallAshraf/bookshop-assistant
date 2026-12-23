"""The one place that chooses real implementations and connects them.

    python -m bookshop.main
"""

import logging
from dataclasses import dataclass

import uvicorn
from fastapi import FastAPI

from bookshop.api.app import create_app
from bookshop.application.agent import Agent
from bookshop.application.conversations import ChatService
from bookshop.application.ports import ChatModel
from bookshop.application.search import SearchService
from bookshop.application.tools import Toolbox
from bookshop.config import Settings, from_environment
from bookshop.infrastructure.database import create_if_missing
from bookshop.infrastructure.demo_model import DemoModel
from bookshop.infrastructure.meaning_ranker import MeaningRanker
from bookshop.infrastructure.shelf import SqliteShelf
from bookshop.infrastructure.warehouse import SqliteWarehouse
from bookshop.infrastructure.word_ranker import WordRanker


@dataclass(frozen=True)
class Parts:
    search: SearchService
    agent: Agent


def build_parts(settings: Settings, model: ChatModel | None = None) -> Parts:
    path = settings.database
    create_if_missing(path)
    shelf = SqliteShelf(path)
    search = SearchService(shelf, WordRanker(path), MeaningRanker(shelf.all()))
    toolbox = Toolbox(search, shelf, SqliteWarehouse(path))
    return Parts(search, Agent(model or choose_model(settings), toolbox))


def choose_model(settings: Settings) -> ChatModel:
    if settings.model == "demo":
        return DemoModel()
    # Imported here because the SDK is slow to load and demo mode never needs it.
    import anthropic

    from bookshop.infrastructure.claude_model import ClaudeModel

    client = anthropic.AsyncAnthropic(timeout=60)
    return ClaudeModel(client, settings.claude_model, settings.effort)


def build_app(settings: Settings, model: ChatModel | None = None) -> FastAPI:
    return create_app(ChatService(build_parts(settings, model).agent), mode=settings.model)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # Local only: the sign-in is a demo, so do not expose this to a network.
    uvicorn.run(build_app(from_environment()), host="127.0.0.1", port=8000)

import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import replace
from typing import Any

import pytest
from conftest import CUSTOMER, MANAGER, ScriptedModel, calls, says

from bookshop.application.agent import Agent, Event, Failed, Finished, ToolFinished
from bookshop.application.conversations import ChatService
from bookshop.application.ports import ModelError, TextDelta
from bookshop.config import Settings
from bookshop.main import build_parts


def agent(settings: Settings, model: ScriptedModel, **changes: Any) -> Agent:
    return replace(build_parts(settings, model).agent, **changes)


def ask(chat: ChatService, conversation: Any, question: str = "hi") -> list[Event]:
    async def collect() -> list[Event]:
        return [e async for e in chat.reply(CUSTOMER, conversation, question)]

    return asyncio.run(collect())


def test_runs_tools_then_answers(settings: Settings) -> None:
    model = ScriptedModel(
        calls(("search_books", {"query": "bread"}), ("get_book", {"book_id": "b99"})), says("Done")
    )
    chat = ChatService(agent(settings, model))
    conversation = chat.open(CUSTOMER, None)
    events = ask(chat, conversation)

    assert [e.ok for e in events if isinstance(e, ToolFinished)] == [True, False]
    assert isinstance(events[-1], Finished) and events[-1].steps == 2
    results = model.seen[1][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t0", "t1"]
    assert [r["is_error"] for r in results] == [False, True]


def test_follow_up_includes_earlier_turns(settings: Settings) -> None:
    model = ScriptedModel(says("one"), says("two"))
    chat = ChatService(agent(settings, model))
    conversation = chat.open(CUSTOMER, None)
    ask(chat, conversation, "first")
    ask(chat, conversation, "second")
    assert [m["role"] for m in model.seen[1]] == ["user", "assistant", "user"]
    assert model.seen[1][:1] == model.seen[0]  # history only ever grows


@pytest.mark.parametrize("stop", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_half_finished_tool_calls_never_run(settings: Settings, stop: str) -> None:
    model = ScriptedModel(calls(("search_books", {"query": "x"}), stop=stop))
    chat = ChatService(agent(settings, model))
    conversation = chat.open(CUSTOMER, None)
    events = ask(chat, conversation)
    assert len(events) == 1 and isinstance(events[0], Failed)
    assert conversation is not None and conversation.messages == []


def test_step_limit(settings: Settings) -> None:
    model = ScriptedModel(*[calls(("describe_data", {}))] * 3)
    chat = ChatService(agent(settings, model, max_steps=3))
    last = ask(chat, chat.open(CUSTOMER, None))[-1]
    assert isinstance(last, Failed) and "too many steps" in last.message


def test_model_failure_keeps_history_clean(settings: Settings) -> None:
    model = ScriptedModel([TextDelta("Hal"), ModelError("Busy.")], says("ok"))
    chat = ChatService(agent(settings, model))
    conversation = chat.open(CUSTOMER, None)
    assert ask(chat, conversation)[-1] == Failed("Busy.")
    assert isinstance(ask(chat, conversation)[-1], Finished)
    assert len(model.seen[1]) == 1


def test_stopping_closes_the_model_stream_and_frees_the_chat(settings: Settings) -> None:
    closed = []

    async def stuck() -> AsyncGenerator[Any]:
        try:
            yield TextDelta("Hello")
            await asyncio.sleep(60)
        finally:
            closed.append(True)

    model = ScriptedModel(stuck, says("again"))
    chat = ChatService(agent(settings, model))
    conversation = chat.open(CUSTOMER, None)
    assert conversation is not None

    async def scenario() -> None:
        got_text = asyncio.Event()

        async def listen() -> None:
            async with aclosing(chat.reply(CUSTOMER, conversation, "hi")) as events:
                async for _ in events:
                    got_text.set()

        task = asyncio.create_task(listen())
        await got_text.wait()
        second = [e async for e in chat.reply(CUSTOMER, conversation, "me too")]
        assert second == [Failed("Still answering your last question.")]
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert closed == [True] and not conversation.busy and conversation.messages == []
    assert isinstance(ask(chat, conversation)[-1], Finished)


def test_leaving_between_words_also_closes_the_model_stream(settings: Settings) -> None:
    closed = []

    async def chatty() -> AsyncGenerator[Any]:
        try:
            while True:
                yield TextDelta("word ")
        finally:
            closed.append(True)

    model = ScriptedModel(chatty)
    chat = ChatService(agent(settings, model))
    conversation = chat.open(CUSTOMER, None)
    assert conversation is not None

    async def scenario() -> None:
        kept = []  # a live reference, so garbage collection cannot do the closing
        real = model.stream

        def remember(*args: Any) -> Any:
            kept.append(real(*args))
            return kept[0]

        model.stream = remember  # type: ignore[method-assign]
        reply = chat.reply(CUSTOMER, conversation, "hi")
        await anext(reply)
        await reply.aclose()
        assert closed == [True] and not conversation.busy

    asyncio.run(scenario())


def test_conversations_belong_to_one_viewer(settings: Settings) -> None:
    chat = ChatService(agent(settings, ScriptedModel()))
    conversation = chat.open(CUSTOMER, None)
    assert conversation is not None
    assert chat.open(CUSTOMER, conversation.id) is conversation
    assert chat.open(MANAGER, conversation.id) is None


def test_oldest_conversation_is_dropped(settings: Settings) -> None:
    chat = ChatService(agent(settings, ScriptedModel()), max_conversations=1)
    first = chat.open(CUSTOMER, None)
    chat.open(CUSTOMER, None)
    assert first is not None and chat.open(CUSTOMER, first.id) is None

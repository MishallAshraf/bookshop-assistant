import secrets
from collections import OrderedDict
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any

from bookshop.application.agent import Agent, Event, Failed, Finished
from bookshop.domain.models import Viewer


@dataclass
class Conversation:
    id: str
    viewer_id: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    turns: int = 0
    busy: bool = False


class ChatService:
    """Keeps conversations in this process. Restarting forgets them.

    With several server processes this needs a shared store instead.
    """

    def __init__(self, agent: Agent, max_conversations: int = 500, max_turns: int = 30) -> None:
        self._agent = agent
        self._max_conversations, self._max_turns = max_conversations, max_turns
        self._conversations: OrderedDict[str, Conversation] = OrderedDict()

    def open(self, viewer: Viewer, conversation_id: str | None) -> Conversation | None:
        """Start a conversation, or find one. None if it is not this viewer's."""
        if conversation_id is None:
            found = Conversation(secrets.token_urlsafe(16), viewer.id)
            self._conversations[found.id] = found
            while len(self._conversations) > self._max_conversations:
                self._conversations.popitem(last=False)
            return found
        known = self._conversations.get(conversation_id)
        if known is None or known.viewer_id != viewer.id:
            return None
        self._conversations.move_to_end(known.id)
        return known

    async def reply(
        self, viewer: Viewer, conversation: Conversation, question: str
    ) -> AsyncGenerator[Event]:
        if conversation.busy:
            yield Failed("Still answering your last question.")
            return
        if conversation.turns >= self._max_turns:
            yield Failed("This conversation is full. Please start a new one.")
            return
        conversation.busy = True
        try:
            async with aclosing(
                self._agent.run(viewer, conversation.messages, question)
            ) as events:
                async for event in events:
                    if isinstance(event, Finished):
                        # Saved only when complete, so a stopped or failed reply
                        # cannot leave a tool call without its result.
                        conversation.messages = event.messages
                        conversation.turns += 1
                    yield event
        finally:
            conversation.busy = False

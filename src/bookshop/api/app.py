import json
from collections.abc import AsyncGenerator
from contextlib import aclosing
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from bookshop.application.agent import Event, Failed, Finished, ToolFinished, ToolStarted
from bookshop.application.conversations import ChatService
from bookshop.domain.models import Role, Viewer

PAGE = Path(__file__).parent / "static" / "index.html"

# Stand-in for real sign-in. Anyone can claim to be anyone, so this is for local use.
DEMO_USERS = {
    viewer.id: viewer
    for viewer in (
        Viewer("casey", "Casey", Role.CUSTOMER),
        Viewer("sam", "Sam", Role.STAFF, "Harbour"),
        Viewer("morgan", "Morgan", Role.MANAGER),
    )
}


def current_viewer(x_demo_user: Annotated[str, Header()] = "") -> Viewer:
    viewer = DEMO_USERS.get(x_demo_user)
    if viewer is None:
        raise HTTPException(401, "Unknown demo user.")
    return viewer


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(None, max_length=64)


def frame(event: str, data: dict[str, Any]) -> str:
    # json.dumps escapes newlines, which would otherwise end the frame early.
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def to_frame(event: Event) -> str:
    match event:
        case ToolStarted():
            data = {"id": event.id, "name": event.name, "arguments": event.arguments}
            return frame("tool_started", data)
        case ToolFinished():
            return frame("tool_finished", {
                "id": event.id, "name": event.name, "ok": event.ok, "content": event.content,
                "milliseconds": event.milliseconds,
            })
        case Finished():
            return frame("finished", {
                "steps": event.steps, "input_tokens": event.input_tokens,
                "output_tokens": event.output_tokens,
            })
        case Failed():
            return frame("failed", {"message": event.message})
        case _:
            return frame("text", {"text": event.text})


def create_app(chat: ChatService, mode: str) -> FastAPI:
    app = FastAPI(title="Bookshop assistant")
    # Stops a malicious web page from reaching this local server through its own domain.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(PAGE)

    @app.get("/api/info")
    def info() -> dict[str, Any]:
        users = [
            {"id": v.id, "label": f"{v.name} ({v.role}{', ' + v.branch if v.branch else ''})"}
            for v in DEMO_USERS.values()
        ]
        return {"mode": mode, "users": users}

    @app.post("/api/chat")
    async def ask(
        body: ChatRequest, viewer: Annotated[Viewer, Depends(current_viewer)]
    ) -> StreamingResponse:
        conversation = chat.open(viewer, body.conversation_id)
        if conversation is None:
            raise HTTPException(404, "Conversation not found.")

        async def frames() -> AsyncGenerator[str]:
            yield frame("started", {"conversation_id": conversation.id})
            async with aclosing(chat.reply(viewer, conversation, body.question)) as events:
                async for event in events:
                    yield to_frame(event)

        return StreamingResponse(
            frames(), media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    return app

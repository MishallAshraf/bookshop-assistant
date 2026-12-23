import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bookshop.config import Settings, from_environment
from bookshop.infrastructure.demo_model import DemoModel
from bookshop.main import build_app


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(build_app(settings, DemoModel(delay=0)), base_url="http://localhost")


def ask(client: TestClient, question: str, user: str = "casey", chat: str | None = None) -> Any:
    response = client.post(
        "/api/chat", json={"question": question, "conversation_id": chat},
        headers={"X-Demo-User": user},
    )
    assert response.status_code == 200, response.text
    pairs = [block.split("\n", 1) for block in response.text.strip().split("\n\n")]
    return [(name[7:], json.loads(data[6:])) for name, data in pairs]


def text_of(events: Any) -> str:
    return "".join(data["text"] for name, data in events if name == "text")


def test_search_question_end_to_end(client: TestClient) -> None:
    events = ask(client, "Something spooky set in the Arctic")
    assert events[0][0] == "started" and events[-1][0] == "finished"
    assert "Cold Signal" in text_of(events)


def test_permissions_hold_end_to_end(client: TestClient) -> None:
    question = "What is the total revenue?"
    assert "revenue:" in text_of(ask(client, question, "morgan"))
    assert "Harbour branch only" in text_of(ask(client, question, "sam"))
    assert "not available" in text_of(ask(client, question, "casey"))


def test_follow_up_and_foreign_conversation(client: TestClient) -> None:
    chat = ask(client, "bread")[0][1]["conversation_id"]
    assert ask(client, "gardening", chat=chat)[-1][0] == "finished"
    stolen = client.post("/api/chat", json={"question": "hi", "conversation_id": chat},
                         headers={"X-Demo-User": "sam"})
    assert stolen.status_code == 404


def test_rejects_bad_requests(client: TestClient) -> None:
    assert client.post("/api/chat", json={"question": "hi"}).status_code == 401
    user = {"X-Demo-User": "casey"}
    assert client.post("/api/chat", json={"question": ""}, headers=user).status_code == 422
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/").status_code == 200


def test_settings_reject_typos() -> None:
    with pytest.raises(ValueError):
        from_environment({"BOOKSHOP_MODEL": "cluade"})

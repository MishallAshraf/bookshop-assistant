"""Record the running app into one static page that needs no server.

    python -m tools.build_replay docs/replay.html
    python -m tools.build_replay docs/replay.html --claude   # real model: costs money

Every event comes from the real app. Only the timing is made up.
"""

import argparse
import json
import sys
import tempfile
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from bookshop.api.app import DEMO_USERS, PAGE
from bookshop.config import from_environment
from bookshop.main import build_app

QUESTIONS = [
    "What is the total revenue?",
    "What are the best-selling genres?",
    "How many fantasy books are in stock by branch?",
    "Something spooky set in the Arctic",
    "Vegetarian recipes from my garden",
]
REPO = "https://github.com/MishallAshraf/bookshop-assistant"
NOTICES = {
    "demo": "Recorded replay on {day}, in offline demo mode: simple rules pick the tools, not an "
    "AI model. The search, data and permissions are real. All data is made up.",
    "claude": "Recorded replay on {day}, answered by {model}. Answers are unedited. "
    "All data is made up.",
}

# Stands in for the server by answering fetch() from the recording.
SHIM = """
<script>
const RECORDED = %s;
let theme = "dark";
try { theme = localStorage.getItem("theme") ?? theme; } catch {}
document.documentElement.style.colorScheme = theme === "light" ? "light" : "dark";
window.fetch = async (url, options = {}) => {
  if (url === "/api/info") return Response.json(RECORDED.info);
  const user = options.headers["X-Demo-User"], { question } = JSON.parse(options.body);
  const frames = RECORDED.replies[user][question], signal = options.signal;
  const body = new ReadableStream({
    async start(out) {
      signal.addEventListener("abort", () => out.error(signal.reason), { once: true });
      for (const frame of frames) {
        const pause = { "event: text": 25, "event: tool": 350 }[frame.slice(0, 11)] ?? 0;
        await new Promise(done => setTimeout(done, pause));
        if (signal.aborted) return;
        out.enqueue(new TextEncoder().encode(frame));
      }
      out.close();
    },
  });
  return new Response(body);
};
</script>
"""


def record(use_claude: bool) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as folder:
        settings = replace(
            from_environment(), database=Path(folder) / "replay.db",
            model="claude" if use_claude else "demo",
        )
        with TestClient(build_app(settings), base_url="http://localhost") as client:
            replies: dict[str, dict[str, list[str]]] = {}
            for user in DEMO_USERS:
                replies[user] = {}
                for question in QUESTIONS:
                    response = client.post(
                        "/api/chat", json={"question": question}, headers={"X-Demo-User": user}
                    )
                    response.raise_for_status()
                    if "event: finished" not in response.text:
                        sys.exit(f"No complete answer for {user}: {question}\n{response.text}")
                    frames = response.text.split("\n\n")[:-1]
                    replies[user][question] = [frame + "\n\n" for frame in frames]
            info = client.get("/api/info").json()
    notice = NOTICES[settings.model].format(day=date.today(), model=settings.claude_model)
    return {"info": {**info, "replay": notice, "examples": QUESTIONS}, "replies": replies}


def build(recording: dict[str, Any]) -> str:
    # Escaped so that no reply can close the script tag.
    data = json.dumps(recording).replace("<", "\\u003c")
    page = PAGE.read_text("utf-8")
    page = page.replace("<script>", (SHIM % data).strip() + "\n<script>", 1)
    link = f'<a href="{REPO}">Code</a>'
    return page.replace('<button id="new"', f'{link}\n  <button id="new"', 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--claude", action="store_true", help="use the real model (costs money)")
    options = parser.parse_args()
    options.output.write_text(build(record(options.claude)), "utf-8", newline="\n")
    print(options.output, options.output.stat().st_size, "bytes")

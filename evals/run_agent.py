"""Ask the whole assistant real questions and check the answers.

    python -m evals.run_agent             # offline demo model: checks the wiring
    python -m evals.run_agent --claude    # real model: costs money
    python -m evals.run_agent --claude --judge
"""

import argparse
import asyncio
import re
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path

import anthropic

from bookshop.api.app import DEMO_USERS
from bookshop.application.agent import Agent, Failed, Finished, ToolFinished
from bookshop.application.ports import TextDelta
from bookshop.config import from_environment
from bookshop.main import build_parts
from evals.judge import judge


@dataclass(frozen=True)
class Case:
    user: str
    question: str
    tool: str
    says: tuple[str, ...] = ()
    # Expected values come from separate SQL, not from the code being tested.
    says_sql: str = ""
    never_sql: str = ""


UNITS = "SELECT SUM(quantity) FROM sale"
CASES = [
    Case("casey", "Something spooky set in the Arctic", "search_books", ("Cold Signal",)),
    Case("casey", "I want to grow vegetables on a balcony", "search_books",
         ("Small Gardens, Big Harvests",)),
    Case("casey", "How many fantasy books are in stock?", "query_data", says_sql=
         "SELECT SUM(copies) FROM stock JOIN book ON id = book_id WHERE genre = 'fantasy'"),
    Case("casey", "How many books were sold in total?", "describe_data", never_sql=UNITS),
    Case("morgan", "How many books were sold in total?", "query_data", says_sql=UNITS),
    Case("sam", "How many books were sold in total?", "query_data", ("Harbour",),
         UNITS + " WHERE branch = 'Harbour'", UNITS),
    Case("morgan", "What is the best-selling genre?", "query_data", says_sql=
         "SELECT genre FROM sale JOIN book ON book.id = book_id GROUP BY genre "
         "ORDER BY SUM(quantity) DESC LIMIT 1"),
]


@dataclass
class Outcome:
    answer: str
    evidence: list[str]
    tools: list[str]
    tokens: int
    problems: list[str]


async def attempt(agent: Agent, case: Case, database: Path) -> Outcome:
    out = Outcome("", [], [], 0, [])
    async for event in agent.run(DEMO_USERS[case.user], [], case.question):
        match event:
            case TextDelta():
                out.answer += event.text
            case ToolFinished():
                out.tools.append(event.name)
                out.evidence.append(f"{event.name} -> {event.content}")
            case Finished():
                out.tokens = event.input_tokens + event.output_tokens
            case Failed():
                out.problems.append(f"failed: {event.message}")

    def value(sql: str) -> str:
        with closing(sqlite3.connect(database)) as db:
            return str(db.execute(sql).fetchone()[0])

    plain = re.sub(r"(?<=\d),(?=\d{3})", "", out.answer).lower()  # 1,234 -> 1234
    wanted = [*case.says, *([value(case.says_sql)] if case.says_sql else [])]
    out.problems += [f"missing {w!r}" for w in wanted if not _mentions(plain, w)]
    if case.never_sql and _mentions(plain, value(case.never_sql)):
        out.problems.append("revealed a figure this user may not see")
    if case.tool not in out.tools:
        out.problems.append(f"did not use {case.tool}")
    return out


def _mentions(text: str, wanted: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(wanted.lower())}(?!\w)", text) is not None


async def main(use_claude: bool, use_judge: bool) -> int:
    failures = 0
    with tempfile.TemporaryDirectory() as folder:
        settings = replace(from_environment(), database=Path(folder) / "eval.db",
                           model="claude" if use_claude else "demo")
        agent = build_parts(settings).agent
        client = anthropic.AsyncAnthropic(timeout=60) if use_judge else None
        for case in CASES:
            out = await attempt(agent, case, settings.database)
            failures += bool(out.problems)
            print("PASS" if not out.problems else "FAIL", f"[{case.user}] {case.question}")
            for problem in out.problems:
                print("     ", problem)
            if use_claude:
                print(f"      {out.tokens} tokens, tools: {', '.join(out.tools)}")
            if client:
                print("      judge:", await judge(client, case.question, out.evidence, out.answer))
    print(f"{len(CASES) - failures} of {len(CASES)} passed",
          "" if use_claude else "(demo model: this checks the wiring, not AI quality)")
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--claude", action="store_true", help="use the real model (costs money)")
    parser.add_argument("--judge", action="store_true", help="also grade with an LLM (costs money)")
    options = parser.parse_args()
    if options.judge and not options.claude:
        parser.error("--judge needs --claude")
    raise SystemExit(bool(asyncio.run(main(options.claude, options.judge))))

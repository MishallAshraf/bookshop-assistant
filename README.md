# Bookshop assistant

[![checks](https://github.com/MishallAshraf/bookshop-assistant/actions/workflows/checks.yml/badge.svg)](https://github.com/MishallAshraf/bookshop-assistant/actions/workflows/checks.yml)

A small AI agent for a made-up bookshop. It finds books, answers questions about stock
and sales, streams its replies, and only shows people what they are allowed to see.

It runs offline with no account. All books, people and figures are invented.

**[Try the recorded demo](https://mishallashraf.github.io/demos/bookshop/)** in your browser.

![Sam, who works at the Harbour branch, asks for the best-selling genres. The opened step shows the query plan, and the answer covers Harbour only.](docs/screenshot.jpg)

The demo and screenshot use the offline mode, where simple rules stand in for the AI model.

## Run it

Needs Python 3.11 or newer.

```
python -m venv .venv
.venv\Scripts\activate              # macOS and Linux: source .venv/bin/activate
pip install -r requirements.lock
pip install -e . --no-deps
python -m bookshop.main
```

Open http://localhost:8000. Ask "What is the total revenue?" as Morgan, Sam and Casey to
see permissions at work.

By default a few simple rules stand in for the AI model. To use Claude:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Then set `BOOKSHOP_MODEL=claude` and start the app. This costs money per question. Other
settings are in [.env.example](.env.example).

## How it works

```
browser ─ SSE ─ api ─ agent loop ─ model (Claude or demo)
                          │
                          ├─ search_books ── word search + meaning search, merged by rank
                          ├─ get_book
                          ├─ describe_data ─ what this user may query
                          └─ query_data ──── checked plan → SQL
```

| Folder | Holds |
|---|---|
| `domain/` | Rules: roles, the data catalogue, rank fusion |
| `application/` | Agent loop, tools, plans, conversations |
| `infrastructure/` | SQLite, rankers, Claude and demo models |
| `api/` | HTTP, streaming, the page |
| `main.py` | Connects them |

Imports only point inwards, and [a test](tests/test_architecture.py) enforces it.

## Ideas worth a look

- **The model never writes SQL.** It fills in a form that is checked against an allowlist.
  See [decision 1](docs/decisions/0001-query-plans.md).
- **Permissions live in code, not the prompt.** Staff queries get their branch added after
  the model has finished.
- **Tool errors teach.** Every problem is listed at once, with the valid choices.
  Unexpected errors return only a reference number.
- **Half-finished tool calls never run**, and only complete replies are saved.
- **Stopping a reply closes the model request**, so it stops costing money.

## Tests and evaluation

```
pip install -e .[dev]
pytest
ruff check .
mypy
python -m evals.run_search
python -m evals.run_agent            # add --claude for the real model (costs money)
```

GitHub runs all of these on every push, using the offline model.

To rebuild the recorded demo: `python -m tools.build_replay replay.html`.

Search results, as the average share of wanted books in the top five:

| Questions | Words | Meaning | Both |
|---|---|---|---|
| Names (5) | 1.00 | 1.00 | 1.00 |
| Topics (10) | 1.00 | 1.00 | 1.00 |
| Reworded (7) | 0.43 | 0.43 | 0.43 |
| No such book, correctly empty (4) | 0.50 | 0.50 | 0.50 |

**Combining the two did not help here.** The offline "meaning" search only knows words
from 40 short descriptions, so it cannot tell that "whodunnit" means mystery. See
[decision 2](docs/decisions/0002-offline-search.md).

## Limits

- Choosing a user is not a real sign-in. Run this locally only.
- Conversations are kept in memory and lost on restart.
- The search questions were written by the author of the catalogue, and there are few.
- The Claude connection is tested with the real SDK against fake replies. It has not been
  run against the live service yet, so there are no quality results for it.
- The LLM judge has not been compared with human ratings.

## Licence

[MIT](LICENSE)

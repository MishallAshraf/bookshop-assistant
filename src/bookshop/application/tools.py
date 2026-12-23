"""The tools the model can call, and the boundary that keeps failures safe."""

import json
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import Field, ValidationError

from bookshop.application.plan import PlanError, QueryPlan, Strict, check_plan
from bookshop.application.ports import Shelf, ToolCall, Warehouse
from bookshop.application.search import SearchService
from bookshop.domain.catalogue import branch_limit, visible_to
from bookshop.domain.models import Viewer

log = logging.getLogger(__name__)


class SearchBooks(Strict):
    query: str = Field(min_length=1, max_length=300, description="Topic, mood, title or author")
    genre: str | None = Field(None, max_length=50, description="Exact genre, if the user named one")
    limit: int = Field(5, ge=1, le=10)


class GetBook(Strict):
    book_id: str = Field(max_length=20, description="Id from search_books, such as b07")


class DescribeData(Strict):
    pass


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    content: str


@dataclass(frozen=True)
class Tool:
    description: str
    arguments: type[Strict]
    run: Callable[[Viewer, Any], dict[str, Any]]


class Toolbox:
    def __init__(self, search: SearchService, shelf: Shelf, warehouse: Warehouse) -> None:
        self._search, self._shelf, self._warehouse = search, shelf, warehouse
        self._tools = {
            "search_books": Tool(
                "Find books by topic, mood, title or author, best match first. Returns a "
                "sample, not every match, so never count these results. For counts, totals "
                "or rankings use query_data.",
                SearchBooks,
                self._search_books,
            ),
            "get_book": Tool(
                "Full details, price and stock per branch for one book. Needs a book_id "
                "from search_books.",
                GetBook,
                self._get_book,
            ),
            "describe_data": Tool(
                "List the datasets, measures, fields and known values that query_data "
                "accepts for this user. Call it once before the first query_data.",
                DescribeData,
                self._describe_data,
            ),
            "query_data": Tool(
                "Count, total or rank sales and stock. Use names from describe_data. "
                "Example: best-selling genres are dataset 'sales', measures ['units'], "
                "group_by ['genre'].",
                QueryPlan,
                self._query_data,
            ),
        }

    def definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "description": tool.description,
                "input_schema": tool.arguments.model_json_schema(),
            }
            for name, tool in self._tools.items()
        ]

    def run(self, viewer: Viewer, call: ToolCall) -> ToolResult:
        """Never raises: the model gets data, or something it can act on."""
        tool = self._tools.get(call.name)
        if tool is None:
            return _failure([f"unknown tool {call.name!r}; use {sorted(self._tools)}"])
        try:
            arguments = tool.arguments.model_validate(call.arguments)
            return ToolResult(True, json.dumps(tool.run(viewer, arguments), ensure_ascii=False))
        except ValidationError as error:
            return _failure(
                [f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in error.errors()]
            )
        except PlanError as error:
            return _failure(error.problems)
        except Exception:
            reference = secrets.token_hex(4)
            log.exception("tool %s failed, reference %s", call.name, reference)
            return _failure([f"The lookup failed, which is not the same as finding nothing. "
                             f"Reference {reference}."])

    def _search_books(self, viewer: Viewer, args: SearchBooks) -> dict[str, Any]:
        genres = self._warehouse.known_values()["genre"]
        if args.genre is not None and args.genre.lower() not in genres:
            raise PlanError([f"unknown genre {args.genre!r}; use {genres}"])
        books = self._search.search(args.query, args.genre, args.limit)
        return {
            "books": [
                {"book_id": b.id, "title": b.title, "author": b.author, "genre": b.genre,
                 "description": b.description}
                for b in books
            ],
            "note": "Best matches only." if books else "No book matched this search.",
        }

    def _get_book(self, viewer: Viewer, args: GetBook) -> dict[str, Any]:
        book = self._shelf.get(args.book_id)
        if book is None:
            raise PlanError([f"no book has id {args.book_id!r}; get ids from search_books"])
        return {
            "book_id": book.id, "title": book.title, "author": book.author, "genre": book.genre,
            "year": book.year, "price_pounds": book.price_cents / 100,
            "description": book.description, "stock_by_branch": self._shelf.stock(book.id),
        }

    def _describe_data(self, viewer: Viewer, args: DescribeData) -> dict[str, Any]:
        known = self._warehouse.known_values()
        described = {}
        for name, data in visible_to(viewer).items():
            only = branch_limit(data, viewer)
            values = {f: known[f] for f in data.fields if f in known}
            if only:
                values["branch"] = [only]
            described[name] = {
                "description": data.description, "measures": data.measures,
                "fields": data.fields, "known_values": values,
            }
        return {"datasets": described}

    def _query_data(self, viewer: Viewer, plan: QueryPlan) -> dict[str, Any]:
        data = check_plan(plan, viewer)
        only = branch_limit(data, viewer)
        result = self._warehouse.run(plan, only)
        notes = []
        if only:
            notes.append(f"Covers the {only} branch only, which is all this user may see.")
        if result.truncated:
            notes.append(f"Cut to {plan.limit} rows; there are more.")
        if not result.rows:
            notes.append("No rows matched. Check filter values against describe_data.")
        return {"rows": result.rows, "notes": notes}


def _failure(problems: list[str]) -> ToolResult:
    return ToolResult(False, json.dumps({"problems": problems}, ensure_ascii=False))

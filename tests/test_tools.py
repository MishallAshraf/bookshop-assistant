import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from conftest import CUSTOMER, MANAGER, STAFF

from bookshop.application.ports import ToolCall
from bookshop.application.tools import Toolbox
from bookshop.config import Settings
from bookshop.domain.catalogue import CATALOGUE
from bookshop.domain.models import Role, Viewer
from bookshop.infrastructure.warehouse import TABLES
from bookshop.main import build_parts


@pytest.fixture
def toolbox(settings: Settings) -> Toolbox:
    return build_parts(settings).agent.toolbox


def use(toolbox: Toolbox, viewer: Viewer, name: str, arguments: Any) -> tuple[bool, Any]:
    result = toolbox.run(viewer, ToolCall("t", name, arguments))
    return result.ok, json.loads(result.content)


def sql(path: Path, query: str, *values: Any) -> Any:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(query, values).fetchone()[0]


def test_catalogue_and_sql_offer_the_same_names() -> None:
    assert CATALOGUE.keys() == TABLES.keys()
    for name, data in CATALOGUE.items():
        assert data.measures.keys() == TABLES[name].measures.keys()
        assert data.fields.keys() == TABLES[name].fields.keys()


def test_manager_total_matches_plain_sql(toolbox: Toolbox, database: Path) -> None:
    ok, data = use(toolbox, MANAGER, "query_data", {"dataset": "sales", "measures": ["units"]})
    assert ok and data["rows"] == [{"units": sql(database, "SELECT SUM(quantity) FROM sale")}]


def test_staff_only_see_their_branch(toolbox: Toolbox, database: Path) -> None:
    ok, data = use(toolbox, STAFF, "query_data", {"dataset": "sales", "measures": ["units"]})
    mine = sql(database, "SELECT SUM(quantity) FROM sale WHERE branch = ?", "Harbour")
    assert ok and data["rows"] == [{"units": mine}]
    assert "Harbour" in data["notes"][0]


def test_staff_cannot_filter_their_way_to_another_branch(toolbox: Toolbox) -> None:
    plan = {"dataset": "sales", "measures": ["units"],
            "filters": [{"field": "branch", "values": ["Market", "Harbour"]}],
            "group_by": ["branch"]}
    _, data = use(toolbox, STAFF, "query_data", plan)
    assert [row["branch"] for row in data["rows"]] == ["Harbour"]


def test_customers_cannot_see_sales(toolbox: Toolbox) -> None:
    ok, data = use(toolbox, CUSTOMER, "query_data", {"dataset": "sales", "measures": ["units"]})
    unknown = use(toolbox, CUSTOMER, "query_data", {"dataset": "nope", "measures": ["units"]})[1]
    assert not ok
    # A hidden dataset looks exactly like one that does not exist.
    assert data["problems"][0].replace("sales", "nope") == unknown["problems"][0]
    assert list(use(toolbox, CUSTOMER, "describe_data", {})[1]["datasets"]) == ["stock"]


def test_staff_without_a_branch_is_refused() -> None:
    with pytest.raises(ValueError):
        Viewer("x", "X", Role.STAFF)


def test_every_problem_is_reported_at_once(toolbox: Toolbox) -> None:
    ok, data = use(toolbox, MANAGER, "query_data", {
        "dataset": "sales", "measures": ["profit"], "group_by": ["colour"],
        "filters": [{"field": "genre", "op": "from", "values": ["a"]}],
    })
    assert not ok and len(data["problems"]) == 3


@pytest.mark.parametrize("arguments", [
    None, [], "text", {}, {"dataset": "sales"},
    {"dataset": "sales", "measures": ["units"], "sql": "x"},
    {"dataset": "sales", "measures": ["units"], "limit": 9999},
])
def test_malformed_arguments_become_guidance(toolbox: Toolbox, arguments: Any) -> None:
    ok, data = use(toolbox, MANAGER, "query_data", arguments)
    assert not ok and data["problems"]


def test_injection_is_only_a_value(toolbox: Toolbox, database: Path) -> None:
    ok, data = use(toolbox, MANAGER, "query_data", {
        "dataset": "sales", "measures": ["units"],
        "filters": [{"field": "genre", "values": ["x') OR 1=1; DROP TABLE sale; --"]}],
    })
    assert ok and data["rows"] == [] and "No rows" in data["notes"][0]
    assert sql(database, "SELECT COUNT(*) FROM sale") > 0


def test_month_range_and_cut_off_note(toolbox: Toolbox) -> None:
    plan = {"dataset": "sales", "measures": ["orders"], "group_by": ["month"], "sort": "label",
            "limit": 2, "filters": [{"field": "month", "op": "from", "values": ["2026-03"]}]}
    _, data = use(toolbox, MANAGER, "query_data", plan)
    assert [row["month"] for row in data["rows"]] == ["2026-03", "2026-04"]
    assert "there are more" in data["notes"][0]


def test_unexpected_errors_do_not_leak(toolbox: Toolbox, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr(type(toolbox._shelf), "get", broken)
    ok, data = use(toolbox, CUSTOMER, "get_book", {"book_id": "b01"})
    assert not ok and "hunter2" not in str(data) and "Reference" in data["problems"][0]


def test_unknown_tool_and_book(toolbox: Toolbox) -> None:
    assert not use(toolbox, CUSTOMER, "delete_everything", {})[0]
    assert not use(toolbox, CUSTOMER, "get_book", {"book_id": "b99"})[0]

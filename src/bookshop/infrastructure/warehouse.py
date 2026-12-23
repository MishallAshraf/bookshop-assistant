"""Turns a checked QueryPlan into SQL.

Names only ever select fragments written here. Values are only ever bound parameters.
"""

from dataclasses import dataclass
from pathlib import Path

from bookshop.application.plan import QueryPlan
from bookshop.application.ports import QueryResult
from bookshop.infrastructure.database import read


@dataclass(frozen=True)
class Table:
    source: str
    measures: dict[str, str]
    fields: dict[str, str]


_BOOK = {"title": "b.title", "author": "b.author", "genre": "b.genre"}

TABLES = {
    "sales": Table(
        source="sale t JOIN book b ON b.id = t.book_id",
        measures={
            "orders": "COUNT(*)",
            "units": "SUM(t.quantity)",
            "revenue": "ROUND(SUM(t.quantity * t.unit_cents) / 100.0, 2)",
        },
        fields={**_BOOK, "branch": "t.branch", "month": "substr(t.sold_on, 1, 7)"},
    ),
    "stock": Table(
        source="stock t JOIN book b ON b.id = t.book_id",
        measures={
            "copies": "SUM(t.copies)",
            "titles": "COUNT(DISTINCT CASE WHEN t.copies > 0 THEN b.id END)",
        },
        fields={**_BOOK, "branch": "t.branch"},
    ),
}
_COMPARE = {"is_not": "<>", "from": ">=", "to": "<="}


def compile_sql(plan: QueryPlan, only_branch: str | None) -> tuple[str, list[str | int]]:
    table = TABLES[plan.dataset]
    groups = [table.fields[name] for name in plan.group_by]
    columns = [
        *(f"{table.fields[name]} AS {name}" for name in plan.group_by),
        *(f"{table.measures[name]} AS {name}" for name in plan.measures),
        "COUNT(*) AS matched",
    ]
    conditions, values = [], list[str | int]()
    if only_branch is not None:
        conditions.append(f"{table.fields['branch']} = ?")
        values.append(only_branch)
    for f in plan.filters:
        column = table.fields[f.field]
        if f.op == "is":
            conditions.append(f"{column} COLLATE NOCASE IN ({', '.join('?' for _ in f.values)})")
        else:
            conditions.append(f"{column} {_COMPARE[f.op]} ? COLLATE NOCASE")
        values.extend(f.values)

    sql = f"SELECT {', '.join(columns)} FROM {table.source}"
    if conditions:
        sql += f" WHERE {' AND '.join(conditions)}"
    if groups:
        sql += f" GROUP BY {', '.join(groups)}"
    first = plan.measures[0]
    by_measure = {"highest": [f"{first} DESC"], "lowest": [first], "label": []}
    # Labels break ties, so the same question always gives the same order.
    order = [*by_measure[plan.sort], *plan.group_by] or [first]
    # One extra row shows whether anything was cut off.
    return f"{sql} ORDER BY {', '.join(order)} LIMIT ?", [*values, plan.limit + 1]


@dataclass(frozen=True)
class SqliteWarehouse:
    path: Path

    def run(self, plan: QueryPlan, only_branch: str | None) -> QueryResult:
        sql, values = compile_sql(plan, only_branch)
        with read(self.path) as db:
            rows = [dict(row) for row in db.execute(sql, values)]
        # Without group_by, SQL returns one row of nulls when nothing matched.
        rows = [row for row in rows if row.pop("matched")]
        return QueryResult(rows[: plan.limit], truncated=len(rows) > plan.limit)

    def known_values(self) -> dict[str, list[str]]:
        with read(self.path) as db:
            return {
                "genre": [r[0] for r in db.execute("SELECT DISTINCT genre FROM book ORDER BY 1")],
                "branch": [
                    r[0] for r in db.execute("SELECT DISTINCT branch FROM stock ORDER BY 1")
                ],
            }

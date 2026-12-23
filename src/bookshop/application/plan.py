"""A question about data, written as a small form instead of SQL."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from bookshop.domain.catalogue import Dataset, visible_to
from bookshop.domain.models import Viewer

MAX_ROWS = 50
Text = Annotated[str, Field(max_length=200)]


class Strict(BaseModel):
    # A misspelt argument should be reported, not ignored.
    model_config = ConfigDict(extra="forbid")


class Filter(Strict):
    field: Text
    op: Literal["is", "is_not", "from", "to"] = Field(
        "is", description="'from' and 'to' are inclusive and only work on month."
    )
    values: list[Text] = Field(
        min_length=1, max_length=20, description="'is' matches any of these. Others take one."
    )


class QueryPlan(Strict):
    dataset: Text
    measures: list[Text] = Field(min_length=1, max_length=3)
    group_by: list[Text] = Field(default_factory=list, max_length=2)
    filters: list[Filter] = Field(default_factory=list, max_length=6)
    sort: Literal["highest", "lowest", "label"] = Field(
        "highest", description="By the first measure, or by label. Use label for months."
    )
    limit: int = Field(10, ge=1, le=MAX_ROWS)


class PlanError(ValueError):
    """Lists every problem, so the model can fix them in one go."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def check_plan(plan: QueryPlan, viewer: Viewer) -> Dataset:
    allowed = visible_to(viewer)
    data = allowed.get(plan.dataset)
    if data is None:
        # Same words for hidden and unknown, so this does not reveal what exists.
        raise PlanError([f"dataset {plan.dataset!r} is not available; use {sorted(allowed)}"])

    problems = [
        f"unknown measure {name!r}; use {sorted(data.measures)}"
        for name in plan.measures
        if name not in data.measures
    ]
    for name in [*plan.group_by, *(f.field for f in plan.filters)]:
        if name not in data.fields:
            problems.append(f"unknown field {name!r}; use {sorted(data.fields)}")
    for names, label in ((plan.measures, "measures"), (plan.group_by, "group_by")):
        if len(set(names)) != len(names):
            problems.append(f"{label} has a repeated name")
    for f in plan.filters:
        if f.op in ("from", "to") and f.field in data.fields and f.field not in data.ordered:
            problems.append(f"{f.op!r} does not work on {f.field!r}; use 'is'")
        if f.op != "is" and len(f.values) != 1:
            problems.append(f"{f.op!r} takes exactly one value")
    if problems:
        raise PlanError(problems)
    return data

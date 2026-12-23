"""The data the assistant may query, in business words.

This is an allowlist. Physical tables and columns live in infrastructure.
"""

from dataclasses import dataclass, field

from bookshop.domain.models import Role, Viewer

EVERYONE = frozenset(Role)


@dataclass(frozen=True)
class Dataset:
    description: str
    measures: dict[str, str]
    fields: dict[str, str]
    roles: frozenset[Role] = EVERYONE
    # Staff only see rows for their own branch.
    branch_scoped: bool = False
    # Fields that can be compared with "from" and "to".
    ordered: frozenset[str] = field(default_factory=frozenset)


_BOOK_FIELDS = {"title": "Book title", "author": "Author name", "genre": "Genre"}

CATALOGUE: dict[str, Dataset] = {
    "sales": Dataset(
        description="Sales from January to June 2026.",
        measures={
            "orders": "Number of sales",
            "units": "Copies sold",
            "revenue": "Money taken, in pounds",
        },
        fields={**_BOOK_FIELDS, "branch": "Shop branch", "month": "Month, as YYYY-MM"},
        roles=frozenset({Role.STAFF, Role.MANAGER}),
        branch_scoped=True,
        ordered=frozenset({"month"}),
    ),
    "stock": Dataset(
        description="Copies on the shelf now.",
        measures={"copies": "Copies in stock", "titles": "Number of different books in stock"},
        fields={**_BOOK_FIELDS, "branch": "Shop branch"},
    ),
}


def visible_to(viewer: Viewer) -> dict[str, Dataset]:
    return {name: data for name, data in CATALOGUE.items() if viewer.role in data.roles}


def branch_limit(data: Dataset, viewer: Viewer) -> str | None:
    """The only branch this viewer may see, or None for all."""
    if data.branch_scoped and viewer.role is not Role.MANAGER:
        return viewer.branch
    return None

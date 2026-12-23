from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    CUSTOMER = "customer"
    STAFF = "staff"
    MANAGER = "manager"


@dataclass(frozen=True)
class Viewer:
    """Who is asking. Comes from sign-in, never from the model."""

    id: str
    name: str
    role: Role
    branch: str | None = None

    def __post_init__(self) -> None:
        # Without this, a staff account missing its branch would see every branch.
        if self.role is Role.STAFF and not self.branch:
            raise ValueError("staff must belong to a branch")


@dataclass(frozen=True)
class Book:
    id: str
    title: str
    author: str
    genre: str
    year: int
    price_cents: int
    description: str

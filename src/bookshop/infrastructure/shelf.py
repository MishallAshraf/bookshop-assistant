from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from bookshop.domain.models import Book
from bookshop.infrastructure.database import read


@dataclass(frozen=True)
class SqliteShelf:
    path: Path

    def get(self, book_id: str) -> Book | None:
        return next(iter(self.get_many([book_id])), None)

    def get_many(self, book_ids: Sequence[str]) -> list[Book]:
        """Books in the order asked for."""
        marks = ", ".join("?" for _ in book_ids)
        with read(self.path) as db:
            rows = db.execute(f"SELECT * FROM book WHERE id IN ({marks})", list(book_ids))
            found = {row["id"]: Book(**dict(row)) for row in rows}
        return [found[i] for i in book_ids if i in found]

    def all(self) -> list[Book]:
        with read(self.path) as db:
            return [Book(**dict(row)) for row in db.execute("SELECT * FROM book ORDER BY id")]

    def stock(self, book_id: str) -> dict[str, int]:
        with read(self.path) as db:
            rows = db.execute(
                "SELECT branch, copies FROM stock WHERE book_id = ? ORDER BY branch", (book_id,)
            )
            return {row["branch"]: row["copies"] for row in rows}

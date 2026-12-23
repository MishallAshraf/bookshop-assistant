from dataclasses import dataclass
from pathlib import Path

from bookshop.infrastructure.database import read
from bookshop.infrastructure.text import keywords


@dataclass(frozen=True)
class WordRanker:
    """Full-text search (BM25). Strong on names and exact words."""

    path: Path

    def rank(self, query: str, genre: str | None, limit: int) -> list[str]:
        words = keywords(query)
        if not words:
            return []
        # keywords() already drops punctuation. Quoting is a second guard against FTS5 syntax.
        match = " OR ".join(f'"{word}"' for word in words)
        with read(self.path) as db:
            rows = db.execute(
                """SELECT book_text.id FROM book_text JOIN book ON book.id = book_text.id
                   WHERE book_text MATCH ? AND (? IS NULL OR book.genre = ? COLLATE NOCASE)
                   ORDER BY bm25(book_text, 0, 5, 5, 1), book_text.id LIMIT ?""",
                (match, genre, genre, limit),
            )
            return [row["id"] for row in rows]

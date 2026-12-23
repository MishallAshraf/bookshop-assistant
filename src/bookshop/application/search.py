from dataclasses import dataclass

from bookshop.application.ports import Ranker, Shelf
from bookshop.domain.fusion import fuse
from bookshop.domain.models import Book

CANDIDATES = 20


@dataclass(frozen=True)
class SearchService:
    shelf: Shelf
    by_words: Ranker
    by_meaning: Ranker

    def search(self, query: str, genre: str | None = None, limit: int = 5) -> list[Book]:
        rankings = [
            ranker.rank(query, genre, CANDIDATES) for ranker in (self.by_words, self.by_meaning)
        ]
        return self.shelf.get_many(fuse(rankings)[:limit])

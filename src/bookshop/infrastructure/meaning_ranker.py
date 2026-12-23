"""Vector search with Latent Semantic Analysis, computed locally with numpy.

LSA learns which words appear together in this catalogue, so it is far weaker than a
modern embedding model: it cannot know a synonym it has never seen. It is here because
it runs offline and shows the same design. Replace it by writing another Ranker.
"""

import re
from collections import Counter
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from bookshop.domain.models import Book
from bookshop.infrastructure.text import keywords

DIMENSIONS = 24
MIN_SIMILARITY = 0.35


def _stem(word: str) -> str:
    """Crude, but it only has to treat books and queries the same way."""
    return re.sub(r"(ing|ies|es|ed|s|y|e)$", "", word) if len(word) > 4 else word


def _terms(text: str) -> list[str]:
    return [_stem(word) for word in keywords(text)]


class MeaningRanker:
    def __init__(self, books: Sequence[Book], min_similarity: float = MIN_SIMILARITY) -> None:
        self._ids = [book.id for book in books]
        self._genres = [book.genre.lower() for book in books]
        self._min_similarity = min_similarity
        documents = [
            Counter(_terms(f"{b.title} {b.author} {b.genre} {b.description}")) for b in books
        ]
        vocabulary = sorted({term for document in documents for term in document})
        self._column = {term: i for i, term in enumerate(vocabulary)}
        counts = np.array(
            [[document[term] for term in vocabulary] for document in documents], dtype=np.float64
        )
        self._idf = np.log((1 + len(books)) / (1 + (counts > 0).sum(axis=0))) + 1
        weighted = _unit(counts * self._idf)
        _, _, axes = np.linalg.svd(weighted, full_matrices=False)
        self._axes = axes[:DIMENSIONS].T
        self._vectors = _unit(weighted @ self._axes)

    def rank(self, query: str, genre: str | None, limit: int) -> list[str]:
        counts = np.zeros(len(self._column))
        for term in _terms(query):
            if term in self._column:
                counts[self._column[term]] += 1
        if not counts.any():
            return []
        scores = self._vectors @ _unit((counts * self._idf)[None, :] @ self._axes)[0]
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], self._ids[i]))
        return [
            self._ids[i]
            for i in order
            if scores[i] >= self._min_similarity
            and (genre is None or self._genres[i] == genre.lower())
        ][:limit]


def _unit(rows: NDArray[np.float64]) -> NDArray[np.float64]:
    length = np.linalg.norm(rows, axis=1, keepdims=True)
    result: NDArray[np.float64] = rows / np.where(length == 0, 1, length)
    return result

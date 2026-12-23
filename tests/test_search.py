import pytest

from bookshop.config import Settings
from bookshop.domain.fusion import fuse
from bookshop.main import build_parts


def test_fusion_prefers_items_found_by_both() -> None:
    assert fuse([["a", "b", "c"], ["b", "d"]])[0] == "b"
    assert fuse([[], ["x"]]) == ["x"]
    assert fuse([["b"], ["a"]]) == ["a", "b"]  # ties always come out the same


@pytest.mark.parametrize("query, title", [
    ("Hester Plumley", "Death at Low Tide"),
    ("spooky submarine in the Arctic", "Cold Signal"),
    ("the quiet hour", "The Quiet Hour"),
])
def test_finds_books(settings: Settings, query: str, title: str) -> None:
    assert title in [b.title for b in build_parts(settings).search.search(query)]


def test_genre_limits_results(settings: Settings) -> None:
    books = build_parts(settings).search.search("winter evenings", genre="Cookery")
    assert books and {b.genre for b in books} == {"cookery"}


@pytest.mark.parametrize(
    "query", ['"', "title:x OR *", "NEAR(a b)", "'; DROP TABLE book", "", "the"]
)
def test_odd_queries_are_just_text(settings: Settings, query: str) -> None:
    build_parts(settings).search.search(query)

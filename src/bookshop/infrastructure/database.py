"""SQLite file with made-up data. The numbers are random but always the same."""

import json
import os
import random
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date, timedelta
from importlib.resources import files
from pathlib import Path

BRANCHES = ("Harbour", "Market", "Station")
SCHEMA_VERSION = 1
QUERY_SECONDS = 2.0

_SCHEMA = f"""
CREATE TABLE book (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL, genre TEXT NOT NULL,
    year INTEGER NOT NULL, price_cents INTEGER NOT NULL, description TEXT NOT NULL
);
CREATE TABLE sale (
    id INTEGER PRIMARY KEY, book_id TEXT NOT NULL REFERENCES book(id), branch TEXT NOT NULL,
    sold_on TEXT NOT NULL, quantity INTEGER NOT NULL, unit_cents INTEGER NOT NULL
);
CREATE INDEX sale_branch_day ON sale (branch, sold_on);
CREATE TABLE stock (
    book_id TEXT NOT NULL REFERENCES book(id), branch TEXT NOT NULL, copies INTEGER NOT NULL,
    PRIMARY KEY (book_id, branch)
);
CREATE VIRTUAL TABLE book_text USING fts5 (
    id UNINDEXED, title, author, description, tokenize = 'porter unicode61'
);
PRAGMA user_version = {SCHEMA_VERSION};
"""


def create_if_missing(path: Path) -> None:
    if path.exists():
        with closing(sqlite3.connect(path)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            raise RuntimeError(f"{path} is not a current bookshop database. Use another path.")
        return
    # Build beside the target, so an interrupted start cannot leave half a database.
    draft = path.with_name(f"{path.name}.{os.getpid()}.tmp.db")
    try:
        with closing(sqlite3.connect(draft)) as db, db:
            db.executescript(_SCHEMA)
            _fill(db)
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)


def _fill(db: sqlite3.Connection) -> None:
    text = files("bookshop.infrastructure").joinpath("data/books.json").read_text("utf-8")
    books = json.loads(text)
    db.executemany(
        "INSERT INTO book VALUES (:id, :title, :author, :genre, :year, :price_cents, :description)",
        books,
    )
    db.execute("INSERT INTO book_text SELECT id, title, author, description FROM book")

    rng = random.Random(2026)
    popularity = {book["id"]: rng.uniform(0.3, 2.0) for book in books}
    branch_size = {"Harbour": 1.0, "Market": 1.6, "Station": 0.7}
    first, days = date(2026, 1, 1), 181  # to 30 June
    sales = []
    for branch in BRANCHES:
        for _ in range(int(900 * branch_size[branch])):
            book = rng.choices(books, weights=[popularity[b["id"]] for b in books])[0]
            sales.append((
                book["id"], branch, (first + timedelta(days=rng.randrange(days))).isoformat(),
                rng.choices((1, 2, 3), weights=(8, 2, 1))[0], book["price_cents"],
            ))
    db.executemany(
        "INSERT INTO sale (book_id, branch, sold_on, quantity, unit_cents) VALUES (?, ?, ?, ?, ?)",
        sales,
    )
    db.executemany(
        "INSERT INTO stock VALUES (?, ?, ?)",
        [(b["id"], branch, rng.choice((0, 1, 2, 3, 5, 8))) for b in books for branch in BRANCHES],
    )


@contextmanager
def read(path: Path) -> Iterator[sqlite3.Connection]:
    """A read-only connection that gives up on slow queries."""
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        db.row_factory = sqlite3.Row
        deadline = time.monotonic() + QUERY_SECONDS
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        yield db
    finally:
        db.close()

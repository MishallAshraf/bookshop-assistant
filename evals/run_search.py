"""Compare word search, meaning search and both together.

    python -m evals.run_search
"""

import json
import tempfile
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from bookshop.config import Settings
from bookshop.main import build_parts

CASES = json.loads(Path(__file__).with_name("search_cases.json").read_text("utf-8"))
TOP = 5


def score(find: Callable[[str], list[str]]) -> dict[str, float]:
    """Per kind: share of wanted books in the top 5, or for "none", share left empty."""
    scores: dict[str, list[float]] = defaultdict(list)
    for case in CASES:
        found, wanted = find(case["query"])[:TOP], set(case["relevant"])
        scores[case["kind"]].append(
            len(wanted & set(found)) / len(wanted) if wanted else float(not found)
        )
        if wanted:
            first = next((i for i, b in enumerate(found, 1) if b in wanted), None)
            scores["first-hit rank (MRR)"].append(1 / first if first else 0)
    return {kind: sum(values) / len(values) for kind, values in scores.items()}


def main() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as folder:
        search = build_parts(Settings(database=Path(folder) / "eval.db")).search
        ways: dict[str, Callable[[str], list[str]]] = {
            "words": lambda q: search.by_words.rank(q, None, 20),
            "meaning": lambda q: search.by_meaning.rank(q, None, 20),
            "both": lambda q: [b.id for b in search.search(q, limit=TOP)],
        }
        table = {name: score(find) for name, find in ways.items()}
    kinds = list(table["both"])
    print(f"{'':22}" + "".join(f"{name:>9}" for name in table))
    for kind in kinds:
        count = sum(c["kind"] == kind for c in CASES) or sum(bool(c["relevant"]) for c in CASES)
        print(f"{kind + f' ({count})':<25}"[:25].ljust(22)
              + "".join(f"{table[name][kind]:>9.2f}" for name in table))
    return table


if __name__ == "__main__":
    main()

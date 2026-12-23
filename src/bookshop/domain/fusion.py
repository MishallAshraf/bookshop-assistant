from collections import defaultdict
from collections.abc import Sequence


def fuse(rankings: Sequence[Sequence[str]], k: int = 60) -> list[str]:
    """Reciprocal Rank Fusion: merge ranked ids by position, ignoring scores.

    Word-match and vector scores are on different scales, so they cannot be added.
    """
    totals: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            totals[item] += 1 / (k + position)
    return sorted(totals, key=lambda item: (-totals[item], item))

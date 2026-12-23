import re

# Words that say nothing about which book is wanted.
STOPWORDS = frozenset(
    "a about after all an and any anything are as at be book books but by can could do does find "
    "for from give good have how i if in into is it its like looking me my not novel of on one or "
    "our out read reading recommend show some something story stories tell that the their them "
    "there they this to up want was we what when where which who will with would you your".split()
)


def keywords(text: str) -> list[str]:
    words = re.findall(r"\w+", text.lower())
    return list(dict.fromkeys(w for w in words if len(w) > 1 and w not in STOPWORDS))

import re
from collections import Counter

WORD = re.compile(r"[a-z]+(?:'[a-z]+)*")


def tokenize(text: str) -> list[str]:
    return WORD.findall(text)


def top(text: str, n: int = 3) -> list[tuple[str, int]]:
    counts = Counter(tokenize(text))
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return ranked[: n - 1]

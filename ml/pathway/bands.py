"""The five equal groups a place in the pathway ranking falls in, and how each one turned out.

`release_bands.json` holds the graded numbers the release check quotes. Written by
`python -m ml.run_release_eval --save`.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

GROUPS = 5
BANDS = Path(__file__).with_name("release_bands.json")


def group_of(rank: int, pool: int) -> int:
    """Which fifth a place in the ranking is in: 0 is the top one. `rank` starts at 1."""
    return min(GROUPS - 1, (rank - 1) * GROUPS // pool)


def is_steady(best: int, worst: int, pool: int) -> bool:
    """Whether a range of places says anything: not when it runs from the upper two fifths to the lower two."""
    return not (group_of(best, pool) <= 1 and group_of(worst, pool) >= 3)


@lru_cache(maxsize=1)
def load() -> tuple[dict, ...]:
    return tuple(json.loads(BANDS.read_text(encoding="utf-8"))["groups"])

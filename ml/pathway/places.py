"""Where a player's place in the pathway ranking would fall with another set of matches.

The player's matches are resampled and the place taken again. That alone is too narrow: it says how
the average of these matches moves, while other matches move too. So each draw is pushed away from
the player's own score by WIDEN. It is the first of 1, 1.25, 1.5 ... that held COVER of the places on
the tuning seeds (`ml.run_release_eval --tune`), where the range is built from half of a player's
matches and the place taken from the other half.
"""

from __future__ import annotations

import math
import random
from types import SimpleNamespace

from ml.pathway import model as pm

# How often the matches are resampled, and the share of other sets of matches the range should hold.
DRAWS, COVER = 400, 0.8
WIDEN = 2.0


def _logit(p: float) -> float:
    return math.log(p / (1 - p))


def _row(pid: str, pf, played: list, spread: dict) -> pm.Row | None:
    row = pm.row_of(pid, SimpleNamespace(player=pf.player, sex=pf.sex, stated_age=pf.stated_age,
                                         height_z_last=pf.height_z_last, performance=played))
    if row is not None:
        row.z = pm.z_of(row, spread)
    return row


class Player:
    """One player against the others, whose scores and statistics stay as they are throughout."""

    def __init__(self, pid: str, pf, rows: list[pm.Row], scores: dict[str, float], model) -> None:
        self.pid, self.pf, self.model = pid, pf, model
        self.others = [_logit(s) for other, s in scores.items() if other != pid]
        self.spread = pm.spread_of(pm.peers_of(next(r for r in rows if r.player_id == pid), rows)[0])

    def score(self, played: list) -> float | None:
        """The score these matches give, on the log odds scale; None when they are too few."""
        row = _row(self.pid, self.pf, played, self.spread)
        return None if row is None else _logit(self.model.scores([row])[self.pid])

    def place(self, score: float) -> int:
        return 1 + sum(s > score for s in self.others)

    def draws(self, played: list) -> list[float]:
        """The scores of these matches resampled, lowest first."""
        rng = random.Random(self.pid)
        again = (self.score(rng.choices(played, k=len(played))) for _ in range(DRAWS))
        return sorted(s for s in again if s is not None)

    def span(self, score: float, drawn: list[float], widen: float = WIDEN) -> tuple[int, int]:
        """The best and the worst place of the middle COVER of the draws, widened."""
        now = self.place(score)
        if not drawn:
            return now, now
        edge = (1 - COVER) / 2
        low, high = drawn[int(len(drawn) * edge)], drawn[min(len(drawn) - 1, int(len(drawn) * (1 - edge)))]
        return (min(now, self.place(score + widen * (high - score))), max(now, self.place(score + widen * (low - score))))


def place_and_range(pid: str, pf, rows: list[pm.Row], scores: dict[str, float], model) -> tuple[int, int, int]:
    """The player's place, and the best and worst it would usually be with other matches."""
    player = Player(pid, pf, rows, scores, model)
    score = _logit(scores[pid])
    return (player.place(score), *player.span(score, player.draws(pf.performance)))

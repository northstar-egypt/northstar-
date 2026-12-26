"""Three small models that read one moment of a match from where the players stand.

- `danger`: the chance the team on the ball shoots within the next ten seconds.
- `pass_chance`: the chance a pass to a teammate arrives.
- `shot_chance`: the chance a shot is scored (expected goals), from what a video can show.

They are logistic regressions, so running one is a weighted sum: only numpy is needed, and the
weights are in weights.json. `python -m ml.run_danger_eval` fits them on StatsBomb's open data and
grades them on matches they never saw (ml/README.md, "Danger").

Everything is in metres on a pitch where the team on the ball attacks towards x = LENGTH, and `foes`
are outfield players only. The inputs are only what our own tracks also give: nothing about who the
players are, body parts, or how high the ball is.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

LENGTH, WIDTH = 105.0, 68.0
POST = 3.66  # half the goal
WEIGHTS = Path(__file__).with_name("weights.json")

DANGER = ("distance", "log_distance", "angle", "nearest", "in_the_way", "goal_side")
PASS = ("log_length", "lane", "marking", "pressure", "forward")
SHOT = ("distance", "log_distance", "angle", "in_the_way", "nearest_defender")

NEAR_CAP, SIDE_AHEAD, WAY_AHEAD = 10.0, 25.0, 30.0
LANE_CAP = 4.0


def _points(p) -> np.ndarray:
    return np.asarray(p, float).reshape(-1, 2)


def goal_angle(x: float, y: float) -> float:
    """The angle between the posts, in radians."""
    ahead = max(LENGTH - x, 0.1)
    return abs(math.atan2(WIDTH / 2 + POST - y, ahead) - math.atan2(WIDTH / 2 - POST - y, ahead))


def in_the_way(x: float, y: float, foes: np.ndarray, spare: float) -> int:
    """Defenders between the ball and the goal: in the triangle to the posts, `spare` metres wider."""
    ahead = foes[foes[:, 0] > x]
    if not len(ahead):
        return 0
    part = (ahead[:, 0] - x) / max(LENGTH - x, 0.1)
    low = y + (WIDTH / 2 - POST - y) * part - spare
    high = y + (WIDTH / 2 + POST - y) * part + spare
    return int(((ahead[:, 1] > low) & (ahead[:, 1] < high) & (ahead[:, 0] - x < WAY_AHEAD)).sum())


def danger_features(ball, foes) -> dict[str, float]:
    x, y = min(max(float(ball[0]), 0.0), LENGTH), min(max(float(ball[1]), 0.0), WIDTH)
    foes = _points(foes)
    distance = math.hypot(LENGTH - x, WIDTH / 2 - y)
    nearest = float(np.hypot(foes[:, 0] - x, foes[:, 1] - y).min()) if len(foes) else NEAR_CAP
    return {
        "distance": distance, "log_distance": math.log(distance + 3), "angle": goal_angle(x, y),
        # Room on the ball matters near the goal and hardly at all far from it.
        "nearest": min(nearest, NEAR_CAP) * math.exp(-distance / 20),
        "in_the_way": min(in_the_way(x, y, foes, 3.0), 6),
        "goal_side": min(int(((foes[:, 0] > x) & (foes[:, 0] - x < SIDE_AHEAD)).sum()), 8),
    }


def pass_features(passer, target, foes) -> dict[str, float]:
    p, q, foes = np.asarray(passer, float), np.asarray(target, float), _points(foes)
    length = max(float(np.hypot(*(q - p))), 0.1)
    along = (q - p) / length
    lane = LANE_CAP
    if len(foes):
        far = (foes - p) @ along
        off = np.abs((foes - p) @ np.array([-along[1], along[0]]))
        between = (far > 1) & (far < length + 1)
        if between.any():
            # The longer the ball has travelled, the more time a defender has to step across.
            lane = min(float((off[between] / (1 + 0.35 * far[between])).min()), LANE_CAP)

    def near(point) -> float:
        return min(float(np.hypot(*(foes - point).T).min()), NEAR_CAP) if len(foes) else NEAR_CAP

    return {"log_length": math.log(length + 3), "lane": lane, "marking": near(q), "pressure": near(p),
            "forward": float((q[0] - p[0]) / length)}


def shot_features(ball, foes) -> dict[str, float]:
    x, y, foes = float(ball[0]), float(ball[1]), _points(foes)
    distance = math.hypot(LENGTH - x, WIDTH / 2 - y)
    nearest = float(np.hypot(foes[:, 0] - x, foes[:, 1] - y).min()) if len(foes) else NEAR_CAP
    return {"distance": distance, "log_distance": math.log(distance + 3), "angle": goal_angle(x, y),
            "in_the_way": min(in_the_way(x, y, foes, 0.0), 6), "nearest_defender": min(nearest, NEAR_CAP)}


@lru_cache(maxsize=1)
def weights() -> dict:
    return json.loads(WEIGHTS.read_text(encoding="utf-8"))


def score(name: str, features: dict[str, float]) -> float:
    w = weights()[name]
    z = w["intercept"] + sum(c * (features[k] - m) / s
                             for k, m, s, c in zip(w["features"], w["mean"], w["scale"], w["coef"]))
    return 1 / (1 + math.exp(-z))


def danger(ball, foes) -> float:
    return score("danger", danger_features(ball, foes))


def pass_chance(passer, target, foes) -> float:
    return score("pass", pass_features(passer, target, foes))


def shot_chance(ball, foes) -> float:
    return score("shot", shot_features(ball, foes))


# What a change in danger means. The lines were chosen on the training matches (run_danger_eval.py).
OPENED, OPENED_RISE = 0.12, 0.05
FORWARD_RISE = 0.02


def verdict(before: float, after: float) -> str:
    """opened: it became dangerous. threat: it was dangerous and still is. forward: closer, but not
    dangerous. calm: nothing broke."""
    if after >= OPENED:
        return "opened" if after - before >= OPENED_RISE else "threat"
    return "forward" if after - before >= FORWARD_RISE else "calm"

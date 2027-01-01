"""The scouts' track records: what must and must not move a scout's mark (ml/scout_eye.py)."""

from __future__ import annotations

import math
import random
from dataclasses import replace

import pytest

from ml import scout_eye
from ml.scout_eye import GROUPS, Judgement


def scout(eye: float, n: int, seed: int, generosity: float = 0.0, base: float = 1.28, best: str | None = None):
    """n judgements by a scout whose rating correlates `eye` with the player's level; a player turns
    professional when his level passes `base` (about one in ten at 1.28)."""
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        group, level = rng.choice(GROUPS), rng.gauss(0, 1)
        e = 0.95 if group == best else eye
        sees = e * level + math.sqrt(1 - e * e) * rng.gauss(0, 1) + generosity
        out.append(Judgement(group, sees, "sign" if sees > 0.9 else "drop" if sees < 0.2 else "watch", level > base))
    return out


@pytest.fixture(scope="module")
def department():
    eyes = {f"s{i}": e for i, e in enumerate((0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85))}
    return eyes, {s: scout(e, 300, i) for i, (s, e) in enumerate(eyes.items())}


def test_a_better_eye_gets_a_better_mark(department):
    eyes, scouts = department
    found, _ = scout_eye.estimate(scouts)
    assert found["s9"].eye > found["s5"].eye > found["s0"].eye
    assert found["s9"].says == "better" and found["s0"].says == "worse"
    assert all(f.low <= f.eye <= f.high and f.decisions == 300 for f in found.values())


def test_generosity_changes_nothing(department):
    _, scouts = department
    kinder = {s: [replace(j, rating=3 * j.rating + 7) for j in js] if s == "s4" else js for s, js in scouts.items()}
    a, _ = scout_eye.estimate(scouts)
    b, _ = scout_eye.estimate(kinder)
    assert b["s4"].eye == pytest.approx(a["s4"].eye, abs=1e-6)


def test_being_sent_where_the_good_players_are_is_not_an_eye(department):
    """A guesser on a rich round signs more future professionals than a good scout on a poor one.
    The simple count is fooled; the track record is not."""
    _, scouts = department
    rich, poor = scout(0.0, 300, 71, base=0.2), scout(0.75, 300, 72, base=1.9)
    assert scout_eye.signings_made_it(rich) > scout_eye.signings_made_it(poor)
    found, _ = scout_eye.estimate(scouts | {"rich": rich, "poor": poor})
    assert found["poor"].eye > found["rich"].eye


def test_nothing_is_said_about_a_beginner(department):
    _, scouts = department
    lucky = [Judgement("forward", 5, "sign", True), Judgement("forward", 1, "drop", False), Judgement("defender", 1, "drop", False)]
    found, population = scout_eye.estimate(scouts | {"lucky": lucky})
    assert scout_eye.raw_ranking(lucky) == 1.0  # the simple count calls him perfect
    assert found["lucky"].says is None
    assert found["lucky"].high - found["lucky"].low > found["s9"].high - found["s9"].low
    assert abs(found["lucky"].eye - population[2]) < abs(found["s9"].eye - population[2])


def test_no_decisions_or_one_rating_for_everybody_is_no_evidence(department):
    _, scouts = department
    same = [replace(j, rating=3.0) for j in scouts["s9"]]
    found, population = scout_eye.estimate(scouts | {"new": [], "same": same})
    for s in ("new", "same"):
        assert found[s].says is None
        assert found[s].eye == pytest.approx(population[2], abs=0.05)
    assert found["new"].best_group == pytest.approx({g: 1 / 3 for g in GROUPS}, abs=1e-6)


def test_the_best_position_leans_the_right_way(department):
    _, scouts = department
    found, _ = scout_eye.estimate(scouts | {"keen": scout(0.05, 600, 9, best="midfielder")})
    chances = found["keen"].best_group
    assert max(chances, key=chances.get) == "midfielder" and sum(chances.values()) == pytest.approx(1)


def test_marking_one_more_judge_moves_nobody(department):
    _, scouts = department
    found, population = scout_eye.estimate(scouts)
    one, same = scout_eye.estimate({"s7": scouts["s7"]}, population=population)
    assert same == population and one["s7"].eye == pytest.approx(found["s7"].eye)


def test_a_dropped_player_nobody_heard_of_again_is_not_a_failure(department):
    """His rating still sets the scout's scale; his outcome counts for nothing, in any count."""
    _, scouts = department
    unknown = {s: [replace(j, turned_pro=None) if j.verdict == "drop" else j for j in js] for s, js in scouts.items()}
    found, population = scout_eye.estimate(unknown)
    assert found["s9"].eye > found["s0"].eye
    nothing, _ = scout_eye.estimate({"s9": [replace(j, turned_pro=None) for j in scouts["s9"]]}, population=population)
    assert nothing["s9"].says is None and nothing["s9"].eye == pytest.approx(population[2], abs=0.05)
    dropped = [Judgement("forward", 1, "drop", None)]
    assert scout_eye.decisions_right(dropped) is None and scout_eye.raw_ranking(dropped) is None


def test_the_simple_counts():
    js = [Judgement("forward", 5, "sign", True), Judgement("forward", 4, "sign", False),
          Judgement("forward", 3, "watch", True), Judgement("forward", 1, "drop", False)]
    assert scout_eye.signings_made_it(js) == 0.5
    assert scout_eye.decisions_right(js) == pytest.approx(2 / 3)
    assert scout_eye.raw_ranking(js) == 0.75
    assert scout_eye.signings_made_it(js[2:]) is None and scout_eye.raw_ranking(js[3:]) is None

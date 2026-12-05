"""The policy simulation (ml/simulation/policy.py) on small invented groups."""

from __future__ import annotations

import random

from data.pipelines.synthetic import attrition
from ml.decisions import scouting as sc
from ml.simulation import policy as ps


def _truths(n=400, seed=1):
    rng = random.Random(seed)
    return [ps.Truth(f"p{i}", "M", rng.gauss(0, 0.3), rng.gauss(175, 7)) for i in range(n)]


def _group(n=200, seed=2):
    rng = random.Random(seed)
    return [ps.Reviewed(f"p{i}", "M", 13 + rng.random() * 3, rng.gauss(0, 1), rng.gauss(0, 1),
                        rng.gauss(0, 1) if i % 5 else None) for i in range(n)]


def test_the_top_share_reaches_the_pro_game():
    out = ps.world(_truths(), 0.0, 7)
    assert sum(hit for hit, _ in out.values()) == round(len(out) * ps.PRO_SHARE)


def test_height_does_not_matter_in_the_generators_world():
    ts = _truths()
    taller = [ps.Truth(t.player_id, t.sex, t.log_level, t.adult_height_cm + random.Random(i).gauss(0, 10))
              for i, t in enumerate(ts)]
    assert ps.world(ts, 0.0, 7) == ps.world(taller, 0.0, 7)
    assert ps.world(ts, 1.0, 7) != ps.world(taller, 1.0, 7)


def test_every_policy_releases_the_same_number():
    group = _group()
    out = ps.world([ps.Truth(g.player_id, "M", random.Random(i).gauss(0, 0.3), 175) for i, g in enumerate(group)], 0, 3)
    pathway = {g.player_id: random.Random(g.player_id).random() for g in group}
    k = ps.release_count(group)
    assert 0 < k < len(group)
    for policy in ps.RELEASE_POLICIES:
        assert len(ps.release(group, k, policy, pathway, out, 5)) == k


def test_release_count_is_the_attrition_rules_expectation():
    group = [ps.Reviewed(f"p{i}", "M", 14, z, 0, None) for i, z in enumerate((-3, -1, 0, 1, 2))]
    expected = sum(min(attrition.MAX_P, attrition.BASE_P + attrition.SLOPE_P * max(0.0, -z))
                   for z in (-3, -1, 0, 1, 2))
    assert ps.release_count(group) == round(expected)


def test_today_releases_the_smallest_and_the_oracle_keeps_the_most_pros():
    group = _group()
    truths = [ps.Truth(g.player_id, "M", random.Random(i).gauss(0, 0.3), 175) for i, g in enumerate(group)]
    out = ps.world(truths, 0.0, 3)
    pathway = {g.player_id: random.Random(g.player_id).random() for g in group}
    k = ps.release_count(group)
    smallest = sorted(group, key=lambda g: g.height_z)[:k]
    assert ps.release(group, k, "smallest for age (today)", pathway, out, 5) == {g.player_id for g in smallest}
    populations = {g: 1_000_000 for g in sc.CAPITALS}
    result = ps.run_seed(group, out, pathway, pathway, populations, 20, 30, 9)
    assert result.kept["oracle"] == max(result.kept.values())
    assert result.found["oracle"] >= max(result.found.values())
    assert all(v <= result.pros for v in result.found.values())


def test_scouting_values_only_count_boys_still_at_the_academy():
    region = {"a": "EG-C", "b": "EG-C"}
    members = {"a": ["x", "y"], "b": ["z"]}
    cost = {"a": 1, "b": 1}
    chance = {"x": 0.9, "y": 0.9, "z": 0.5}
    # x and y were released: academy b is the one worth the visit.
    assert ps.scout("pathway knapsack", region, members, cost, {"z"}, chance, {}, 1, 0) == {"b"}
    assert ps.scout("pathway knapsack", region, members, cost, {"x", "y", "z"}, chance, {}, 1, 0) == {"a"}


def test_test_day_uses_the_latest_test_and_negates_times():
    class R:
        def __init__(self, pid):
            self.player_id, self.sex, self.age = pid, "M", 14.2

    tables = {"measurements": [
        {"player_id": "fast", "metric": "dribble_slalom_s", "value": 20.0, "measured_at": "2025-01-01"},
        {"player_id": "fast", "metric": "dribble_slalom_s", "value": 10.0, "measured_at": "2025-06-01"},
        {"player_id": "slow", "metric": "dribble_slalom_s", "value": 15.0, "measured_at": "2025-06-01"},
    ]}
    z = ps.test_day_z(tables, [R("fast"), R("slow"), R("none")])
    assert z["fast"] > z["slow"]
    assert "none" not in z

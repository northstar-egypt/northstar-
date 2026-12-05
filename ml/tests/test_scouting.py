"""ml/decisions/scouting.py: travel days, the national world, and the knapsack."""

from ml.decisions import scouting as sc


def test_travel_days_grow_with_distance_from_cairo():
    assert sc.days("EG-C") == sc.days("EG-GZ") == 1
    assert sc.days("EG-ASN") > sc.days("EG-AST") > sc.days("EG-DK")


def test_academies_follow_population_and_every_player_is_placed():
    pops = {"EG-C": 10, "EG-ASN": 1}
    region, members = sc.national_world([f"p{i}" for i in range(100)], pops, 11, seed=1)
    assert sum(1 for g in region.values() if g == "EG-C") == 10
    assert sum(len(v) for v in members.values()) == 100


def test_the_knapsack_beats_greedy_by_value_when_costs_differ():
    value = {"near": 3.0, "far1": 2.5, "far2": 2.5}
    cost = {"near": 3, "far1": 2, "far2": 2}
    assert sc.knapsack(value, cost, budget=4) == {"far1", "far2"}
    assert sc.greedy(["near", "far1", "far2"], cost, 4) == {"near"}


def test_fair_coverage_visits_every_governorate_the_budget_allows_before_value():
    region = {"c1": "EG-C", "c2": "EG-C", "c3": "EG-C", "asn": "EG-ASN"}
    value = {"c1": 5.0, "c2": 5.0, "c3": 5.0, "asn": 0.1}
    cost = {"c1": 1, "c2": 1, "c3": 1, "asn": 3}
    # The plain knapsack takes the three valuable Cairo academies; fair coverage must go to Aswan.
    assert sc.knapsack(value, cost, budget=4) == {"c1", "c2", "c3"}
    fair = sc.fair_knapsack(value, cost, region, budget=4)
    assert "asn" in fair and len(fair) == 2
    # With too few days to reach Aswan, it covers what it can and still takes the best value.
    short = sc.fair_knapsack(value, cost, region, budget=2)
    assert len(short) == 2 and "asn" not in short
    assert sum(cost[a] for a in sc.fair_knapsack(value, cost, region, budget=4)) <= 4

"""Where scouts should go: academies to visit on a budget of travel days (team plan 7.5B).

A visit to an academy lets a scout see all its players. Visits cost days, more the further the
academy is from Cairo, where the scouts are based. With a season's budget of scout-days, choose the
academies to visit. Policies (graded by ml/run_scouting_eval.py):

- nearest first: Cairo and its neighbours, then outwards (today's habit);
- biggest first: the academies with the most players;
- spread by population: each governorate's share of visits follows its population;
- pathway: a knapsack integer program (scipy milp) maximising the expected number of future
  professionals seen, the sum of the pathway model's calibrated chances (ml/pathway);
- pathway, every governorate: the same knapsack, but it must first visit as many governorates as
  the budget allows (all 27 from 40 scout-days), and only then spend the rest where the model
  expects the most future pros (`fair_knapsack`). A national body cannot write off a governorate
  because it is far from Cairo;
- oracle: the same knapsack on the true number of future pros, the upper bound.
"""

from __future__ import annotations

import math
import random

# Approximate coordinates of each governorate's capital (public geography), for travel distance.
CAPITALS = {
    "EG-ALX": (31.20, 29.92), "EG-ASN": (24.09, 32.90), "EG-AST": (27.18, 31.18), "EG-BH": (31.04, 30.47),
    "EG-BNS": (29.07, 31.10), "EG-C": (30.04, 31.24), "EG-DK": (31.04, 31.38), "EG-DT": (31.42, 31.81),
    "EG-FYM": (29.31, 30.84), "EG-GH": (30.79, 31.00), "EG-GZ": (30.01, 31.21), "EG-IS": (30.60, 32.27),
    "EG-KFS": (31.11, 30.94), "EG-LX": (25.69, 32.64), "EG-MT": (31.35, 27.24), "EG-MN": (28.11, 30.74),
    "EG-MNF": (30.55, 31.01), "EG-WAD": (25.44, 30.55), "EG-SIN": (31.13, 33.80), "EG-PTS": (31.26, 32.30),
    "EG-KB": (30.46, 31.18), "EG-KN": (26.16, 32.72), "EG-BA": (27.26, 33.81), "EG-SHR": (30.59, 31.50),
    "EG-SHG": (26.56, 31.69), "EG-JS": (28.24, 33.62), "EG-SUZ": (29.97, 32.53),
}
BASE = "EG-C"
KM_PER_EXTRA_DAY = 250
GREATER_CAIRO_AND_ALEX = ("EG-C", "EG-GZ", "EG-KB", "EG-ALX")


def km(a: str, b: str) -> float:
    (la1, lo1), (la2, lo2) = CAPITALS[a], CAPITALS[b]
    p1, p2 = math.radians(la1), math.radians(la2)
    d = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(d))


def days(region: str) -> int:
    """A visit's cost: one day, plus a day per full 250 km from Cairo (there and back folded in)."""
    return 1 + math.floor(km(BASE, region) / KM_PER_EXTRA_DAY)


def national_world(player_ids: list[str], populations: dict[str, int], n_academies: int, seed: int):
    """Academies in every governorate in proportion to population (largest remainder), and the
    players spread across them at random. Returns ({academy: region}, {academy: [player ids]})."""
    total = sum(populations.values())
    quota = {g: n_academies * p / total for g, p in populations.items()}
    count = {g: max(1, int(q)) for g, q in quota.items()}
    for g in sorted(quota, key=lambda g: -(quota[g] - int(quota[g]))):
        if sum(count.values()) >= n_academies:
            break
        count[g] += 1
    region = {f"{g}-{i}": g for g, n in sorted(count.items()) for i in range(n)}
    academies = sorted(region)
    rng = random.Random(seed)
    members = {a: [] for a in academies}
    for pid in player_ids:
        members[rng.choice(academies)].append(pid)
    return region, members


def knapsack(value: dict[str, float], cost: dict[str, int], budget: int) -> set[str]:
    """Academies maximising total value within the budget (scipy milp, binary variables)."""
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    names = sorted(value)
    c = -np.array([value[a] for a in names])
    a_ub = np.array([[cost[a] for a in names]])
    res = milp(c, constraints=LinearConstraint(a_ub, 0, budget), integrality=np.ones(len(names)),
               bounds=Bounds(0, 1))
    return {a for a, x in zip(names, res.x) if x > 0.5}


def fair_knapsack(value: dict[str, float], cost: dict[str, int], region: dict[str, str], budget: int) -> set[str]:
    """Visit as many governorates as the budget allows, then maximise total value: one integer
    program whose objective puts covering a governorate above any amount of value (each covered
    governorate is worth more than all the value there is), so coverage always comes first and
    the value decides which academies and the days left over."""
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    names = sorted(value)
    govs = sorted({region[a] for a in names})
    weight = sum(abs(v) for v in value.values()) + 1.0
    # Variables: one per academy (visit it), then one per governorate (covered).
    c = -np.array([value[a] for a in names] + [weight] * len(govs))
    rows = [[cost[a] for a in names] + [0] * len(govs)]
    lo, hi = [0], [budget]
    for j, g in enumerate(govs):
        # covered(g) <= academies visited in g
        rows.append([-1 if region[a] == g else 0 for a in names] + [1 if k == j else 0 for k in range(len(govs))])
        lo.append(-np.inf)
        hi.append(0)
    res = milp(c, constraints=LinearConstraint(np.array(rows), lo, hi),
               integrality=np.ones(len(names) + len(govs)), bounds=Bounds(0, 1))
    return {a for a, x in zip(names, res.x[: len(names)]) if x > 0.5}


def greedy(order: list[str], cost: dict[str, int], budget: int) -> set[str]:
    """Take academies in order while the budget allows."""
    chosen, spent = set(), 0
    for a in order:
        if spent + cost[a] <= budget:
            chosen.add(a)
            spent += cost[a]
    return chosen


def policies(region, members, cost, expected, truth, populations, budget, seed) -> dict[str, set[str]]:
    academies = sorted(region)
    rng = random.Random(seed)
    nearest = sorted(academies, key=lambda a: (km(BASE, region[a]), -len(members[a]), a))
    biggest = sorted(academies, key=lambda a: (-len(members[a]), a))
    # Spread: governorates take turns in proportion to population, a random academy each turn.
    pool = {g: [a for a in academies if region[a] == g] for g in populations}
    for g in pool:
        rng.shuffle(pool[g])
    total = sum(populations.values())
    turns, used = [], {g: 0 for g in pool}
    while any(pool[g][used[g]:] for g in pool):
        g = max((g for g in pool if pool[g][used[g]:]),
                key=lambda g: populations[g] / total - used[g] / max(1, len(turns) + 1))
        turns.append(pool[g][used[g]])
        used[g] += 1
    exp_value = {a: sum(expected[p] for p in members[a]) for a in academies}
    true_value = {a: sum(truth[p] for p in members[a]) for a in academies}
    return {
        "nearest first (today)": greedy(nearest, cost, budget),
        "biggest first": greedy(biggest, cost, budget),
        "spread by population": greedy(turns, cost, budget),
        "pathway knapsack": knapsack(exp_value, cost, budget),
        "pathway, every governorate": fair_knapsack(exp_value, cost, region, budget),
        "oracle": knapsack(true_value, cost, budget),
    }

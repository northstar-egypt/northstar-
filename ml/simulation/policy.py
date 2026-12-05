"""The policy simulation: how many future professionals each way of running the pipeline keeps.

Team plan 7.6. Run by `ml/run_policy_sim.py`; results in ml/README.md, "Policy simulation".

One synthetic national academy system goes through the two decisions that lose players today:

1. **The review.** On one review day, academies decide which of their under-14 and under-15
   boys (13 to 15 on that day) to let go. Every policy releases the same number of boys, the
   number today's practice releases (`release_count`); only who is released changes.
2. **Scouting.** After the review, scouts visit academies on a fixed budget of scout-days and
   see the boys who are still there (ml/decisions/scouting.py).

A future professional counts as **found** when he is still at his academy after the review and
his academy is visited. That is the number each pipeline is graded on.

Every decision sees only what existed on the review day: the tables are cut at that date
(`ml.backtest.as_of`), the features and the pathway model's inputs are built from the cut
tables, and the model is trained on cut tables of other datasets. The outcome (who reaches the
professional game) is never an input.

Release policies, all releasing `k` boys from the reviewed group:

- random;
- **smallest for age** (today's practice): the lowest height for age, the rule
  data/pipelines/synthetic/attrition.py models;
- match output: the lowest shots plus key passes per 90 (each a z score within age group);
- test day: the slowest dribbling and passing tests (#142, each a z score within age group);
- **pathway**: the lowest chance from the pathway model (ml/pathway/model.py);
- oracle: the lowest true outcome score, the upper bound.

The worlds
----------
The generator decides who reaches the professional game from football skill and luck, never from
height (data/pipelines/synthetic/pathway.py). Releasing small boys then loses talent by
construction, so a result on that world alone would be circular. The simulation therefore builds
its own outcome in a family of worlds where height matters by a weight `w`:

    outcome score = z(log adult level) + w * z(adult height, within sex) + luck

with luck scaled to the generator's own ratio of luck to skill, and the top PRO_SHARE of academy
footballers reaching the professional game. `w = 0` is the generator's world; at `w = 1` adult
height counts as much as football level. In each world the pathway model is retrained on that
world's outcomes (it still never sees height), and the result says at which weight releasing by
size stops costing talent.
"""

from __future__ import annotations

import math
import random
import statistics as st
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from data.pipelines.synthetic import attrition, pathway as gen_pathway

REVIEW_BEFORE_END_DAYS = 365
REVIEW_AGES = (13.0, 16.0)            # 13 <= age on the review day < 16
PRO_SHARE = gen_pathway.PRO_SHARE
TEST_METRICS = ("dribble_slalom_s", "lspt_s")
RELEASE_POLICIES = ("random", "smallest for age (today)", "match output", "test day", "pathway", "oracle")
# Its own random stream for the worlds' luck: never the generator's.
_LUCK_OFFSET = 70001


# ---------------------------------------------------------------------------
# The worlds
# ---------------------------------------------------------------------------


@dataclass
class Truth:
    """One academy footballer's hidden facts, from the generator's profile."""
    player_id: str
    sex: str
    log_level: float
    adult_height_cm: float


def truths(profiles) -> list[Truth]:
    out = []
    for p in profiles:
        if p.player.primary_sport != "football" or p.player.tier != "youth":
            continue
        out.append(Truth(str(p.id), p.sex, math.log(gen_pathway.adult_level(p)), p.adult_height_cm))
    return out


def _z(values: list[float]) -> list[float]:
    if len(values) < 2:
        return [0.0] * len(values)
    m, s = st.fmean(values), st.pstdev(values)
    return [(v - m) / s if s else 0.0 for v in values]


def world(ts: list[Truth], w: float, seed: int) -> dict[str, tuple[bool, float]]:
    """{player: (reaches the pro game, outcome score)} in the world with height weight `w`."""
    if not ts:
        return {}
    rng = random.Random(seed * 1_000_003 + _LUCK_OFFSET)
    level = _z([t.log_level for t in ts])
    sd_level = st.pstdev([t.log_level for t in ts]) or 1.0
    luck_sd = gen_pathway.LUCK_SD / sd_level      # the generator's ratio of luck to skill
    height = [0.0] * len(ts)
    for sex in {t.sex for t in ts}:
        idx = [i for i, t in enumerate(ts) if t.sex == sex]
        for i, z in zip(idx, _z([ts[i].adult_height_cm for i in idx])):
            height[i] = z
    score = {t.player_id: level[i] + w * height[i] + rng.gauss(0.0, luck_sd) for i, t in enumerate(ts)}
    ranked = sorted(score.values())
    cut = ranked[min(len(ranked) - 1, int(len(ranked) * (1 - PRO_SHARE)))]
    return {pid: (s >= cut, s) for pid, s in score.items()}


# ---------------------------------------------------------------------------
# The review
# ---------------------------------------------------------------------------


def review_day(tables: dict) -> date:
    from ml.detectors.features import _as_date

    last = max(_as_date(m["measured_at"]) for m in tables["measurements"])
    return last - timedelta(days=REVIEW_BEFORE_END_DAYS)


@dataclass
class Reviewed:
    """A boy in the reviewed group, with what the academy knew on the review day."""
    player_id: str
    sex: str
    age: float
    height_z: float | None
    output_z: float
    test_z: float | None
    row: object = field(repr=False, default=None)


def test_day_z(tables_then: dict, rows) -> dict[str, float]:
    """Each boy's latest skill tests before the review, as one z score within sex and age year
    (higher is better: a time is negated). A boy with no test has none."""
    from ml.detectors.features import _as_date

    latest: dict[tuple[str, str], tuple[date, float]] = {}
    for m in tables_then["measurements"]:
        if m["metric"] in TEST_METRICS and m.get("value") is not None:
            key, when = (m["player_id"], m["metric"]), _as_date(m["measured_at"])
            if key not in latest or when > latest[key][0]:
                latest[key] = (when, float(m["value"]))
    groups = defaultdict(list)
    for r in rows:
        groups[(r.sex, int(r.age))].append(r.player_id)
    out: dict[str, float] = {}
    for members in groups.values():
        per_metric = {}
        for metric in TEST_METRICS:
            have = [(pid, latest[(pid, metric)][1]) for pid in members if (pid, metric) in latest]
            for (pid, _), z in zip(have, _z([-v for _, v in have])):
                per_metric.setdefault(pid, []).append(z)
        out.update({pid: st.fmean(zs) for pid, zs in per_metric.items()})
    return out


def reviewed_group(features_then, rows_then, tables_then, day: date) -> list[Reviewed]:
    """Academy outfield footballers aged 13 to 15 on the review day, still being measured (a
    height within the backtest's ACTIVE_WITHIN_DAYS), with enough matches on record for the
    pathway model (its own minimum). Boys the generator already released at 14 have no rows
    after their release and so drop out here: the review is of the boys still at an academy."""
    from ml.backtest import ACTIVE_WITHIN_DAYS

    tests = test_day_z(tables_then, rows_then)
    out = []
    for r in rows_then:
        if not REVIEW_AGES[0] <= r.age < REVIEW_AGES[1]:
            continue
        pf = features_then.players[r.player_id]
        if not pf.heights or (day - pf.heights[-1][0]).days > ACTIVE_WITHIN_DAYS:
            continue
        out.append(Reviewed(r.player_id, r.sex, r.age, pf.height_z_last,
                            r.z["shots"] + r.z["key_passes"], tests.get(r.player_id), r))
    return out


def release_count(group: list[Reviewed]) -> int:
    """How many boys today's practice releases from this group: the expected number under the
    release rule in data/pipelines/synthetic/attrition.py (chance rising as a boy is smaller
    for his age)."""
    expected = sum(min(attrition.MAX_P, attrition.BASE_P + attrition.SLOPE_P * max(0.0, -(g.height_z or 0.0)))
                   for g in group)
    return round(expected)


def release(group: list[Reviewed], k: int, policy: str, pathway_score: dict[str, float],
            outcome: dict[str, tuple[bool, float]], seed: int) -> set[str]:
    """The k boys a policy releases: the lowest k by its score. Ties and missing values are
    broken at random, the same way for every policy."""
    rng = random.Random(seed)
    jitter = {g.player_id: rng.random() * 1e-9 for g in group}
    if policy == "random":
        score = {g.player_id: rng.random() for g in group}
    elif policy == "smallest for age (today)":
        score = {g.player_id: g.height_z if g.height_z is not None else 0.0 for g in group}
    elif policy == "match output":
        score = {g.player_id: g.output_z for g in group}
    elif policy == "test day":
        score = {g.player_id: g.test_z if g.test_z is not None else 0.0 for g in group}
    elif policy == "pathway":
        score = {g.player_id: pathway_score[g.player_id] for g in group}
    elif policy == "oracle":
        score = {g.player_id: outcome[g.player_id][1] for g in group}
    else:
        raise ValueError(policy)
    order = sorted(group, key=lambda g: (score[g.player_id] + jitter[g.player_id], g.player_id))
    return {g.player_id for g in order[:k]}


# ---------------------------------------------------------------------------
# Scouting after the review, and the whole pipeline
# ---------------------------------------------------------------------------

PIPELINES = (
    # name, scouting, release
    ("today", "nearest first", "smallest for age (today)"),
    ("today's scouting, pathway release", "nearest first", "pathway"),
    ("pathway scouting, today's release", "pathway knapsack", "smallest for age (today)"),
    ("NorthStar", "pathway knapsack", "pathway"),
    ("NorthStar with test day release", "pathway knapsack", "test day"),
    ("random", "random", "random"),
    ("oracle", "oracle", "oracle"),
)


def scout(policy: str, region, members, cost, kept: set[str], chance: dict[str, float],
          truth: dict[str, int], budget: int, seed: int) -> set[str]:
    """Academies visited. Values count only boys still at the academy after the review."""
    from ml.decisions import scouting as sc

    academies = sorted(region)
    if policy == "nearest first":
        order = sorted(academies, key=lambda a: (sc.km(sc.BASE, region[a]), -len(members[a]), a))
        return sc.greedy(order, cost, budget)
    if policy == "random":
        order = academies[:]
        random.Random(seed).shuffle(order)
        return sc.greedy(order, cost, budget)
    values = chance if policy == "pathway knapsack" else truth
    if policy not in ("pathway knapsack", "oracle"):
        raise ValueError(policy)
    return sc.knapsack({a: sum(values[p] for p in members[a] if p in kept) for a in academies}, cost, budget)


@dataclass
class SeedResult:
    group: int
    released: int
    pros: int
    small_pros: int
    kept: dict[str, int] = field(default_factory=dict)          # release policy: pros kept
    small_kept: dict[str, int] = field(default_factory=dict)    # release policy: small pros kept
    found: dict[str, int] = field(default_factory=dict)         # pipeline: pros kept and seen


def run_seed(group: list[Reviewed], outcome: dict[str, tuple[bool, float]], pathway_score: dict[str, float],
             chance: dict[str, float], populations: dict[str, int], academies: int, budget: int,
             seed: int) -> SeedResult:
    from ml.decisions import scouting as sc

    ids = [g.player_id for g in group]
    truth = {pid: int(outcome[pid][0]) for pid in ids}
    small = {g.player_id for g in group if g.height_z is not None and g.height_z < 0}
    k = release_count(group)
    result = SeedResult(len(group), k, sum(truth.values()), sum(truth[p] for p in small))
    gone = {name: release(group, k, name, pathway_score, outcome, seed) for name in RELEASE_POLICIES}
    for name, out in gone.items():
        result.kept[name] = sum(truth[p] for p in ids if p not in out)
        result.small_kept[name] = sum(truth[p] for p in small if p not in out)
    region, members = sc.national_world(ids, populations, academies, seed)
    cost = {a: sc.days(region[a]) for a in region}
    for name, scouting_policy, release_policy in PIPELINES:
        kept = set(ids) - gone[release_policy]
        chosen = scout(scouting_policy, region, members, cost, kept, chance, truth, budget, seed)
        result.found[name] = sum(truth[p] for a in chosen for p in members[a] if p in kept)
    return result


def paired_interval(per_seed: list[float], reps: int = 4000, seed: int = 0) -> tuple[float, float]:
    """95% interval of a mean over seeds, resampling seeds."""
    if not per_seed:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    n = len(per_seed)
    means = sorted(st.fmean(rng.choice(per_seed) for _ in range(n)) for _ in range(reps))
    return means[int(0.025 * reps)], means[int(0.975 * reps) - 1]

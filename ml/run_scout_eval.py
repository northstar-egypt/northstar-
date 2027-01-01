"""Can NorthStar tell which scouts judge players well, and after how many decisions?

    python -m ml.run_scout_eval --tune     # seeds 101, 202 and 303: where the settings came from
    python -m ml.run_scout_eval            # the five reported seeds, scored once

Each seed is a synthetic country of 2,000 players with 60 simulated scouts, each with a hidden eye
(data/pipelines/synthetic/scouts.py). The method (ml/scout_eye.py) reads their ratings and
decisions and who turned professional, never the hidden eye, and is graded on it.

How far apart real scouts are nobody has measured, so the first table is for three spreads of the
hidden eye, and twice each: with every outcome known, and with most of the outcomes of dropped
players unknown, since an academy does not hear what became of the boys it let go.

Then, at the middle spread and with every outcome known, two settings:

- **the same number of decisions for everyone**, 10 to 320: how much is needed;
- **scouts with very different numbers**, 10 to 320 in one group, which is what a real scouting
  department looks like, and where a simple count puts a lucky beginner on top.
"""

from __future__ import annotations

import argparse
import statistics as st
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from ml import scout_eye
from ml.scout_eye import Judgement

TUNING = (101, 202, 303)
REPORTED = (20260827, 7, 99, 404, 555)
PLAYERS = 2000
DECISIONS = (10, 20, 40, 80, 160, 320)
TOP = 6  # of 60: the scouts a department would call its best
USE = "rating"
# Fixed before the reported run: the answer means something once a scout's place among his
# colleagues follows his hidden eye at least this closely.
MEANS_SOMETHING = 0.5
# Fixed in advance: half, the same and half again the spread the scouts were first given.
SPREADS = (0.09, 0.18, 0.27)
# The share of dropped players whose outcome is heard of. Also an assumption.
HEARD_OF = 0.2
NAIVE = {
    "signings who made it": scout_eye.signings_made_it,
    "decisions that were right": scout_eye.decisions_right,
    "raw ranking, no shrinkage": scout_eye.raw_ranking,
}


@dataclass
class Country:
    seed: int
    scouts: dict[str, list[Judgement]]
    truth: dict[str, dict]
    northstar: list[Judgement]
    northstar_eye: float
    # For each spread of the hidden eye, with every outcome known and with most dropped players' unknown:
    # how closely the track record follows the eye after each number of decisions.
    by_spread: dict[tuple[float, bool], list[float]]


def judgements(cases: list, entries: list, outcome: dict) -> dict[str, list[Judgement]]:
    """Each scout's decisions, in the order he made them."""
    from ml.pathway import model as pm

    player = {c.id: str(c.player_id) for c in cases}
    ratings, verdicts = defaultdict(list), {}
    for e in entries:
        k = (str(e.author_user_id), player[e.case_id])
        if e.kind == "report":
            ratings[k].append(e.rating)
        else:
            verdicts[k] = e.verdict  # in the order the decisions were made
    scouts = defaultdict(list)
    for (sid, pid), verdict in verdicts.items():
        o = outcome[pid]
        scouts[sid].append(Judgement(pm.GROUPS[o["position"]], st.fmean(ratings[(sid, pid)]), verdict, o["reaches_pro"]))
    return dict(scouts)


def forget_dropped(scouts: dict[str, list[Judgement]], seed: int) -> dict[str, list[Judgement]]:
    """The same judgements with the outcome of most dropped players unknown."""
    rng = np.random.default_rng(seed)
    return {s: [replace(j, turned_pro=None) if j.verdict == "drop" and rng.random() >= HEARD_OF else j for j in js]
            for s, js in scouts.items()}


def load(seed: int, tmp: Path) -> Country:
    from data.pipelines.synthetic.config import GeneratorConfig, ScoutsConfig
    from data.pipelines.synthetic.dataset import build_dataset
    from data.pipelines.synthetic.ground_truth import write as write_gt
    from data.pipelines.synthetic.scouts import generate_scouting
    from data.pipelines.synthetic.writer import export_json
    from ml.detectors.features import FeatureSet
    from ml.pathway import model as pm

    config = GeneratorConfig(seed=seed, scouts=ScoutsConfig(enabled=True)).scaled(PLAYERS)
    ds = build_dataset(config)
    outcome = ds.ground_truth["pathway"]["players"]
    scouts, truth = judgements(ds.scout_cases, ds.scout_case_entries, outcome), ds.ground_truth["scouting"]["scouts"]
    by_spread = {}
    for sd in SPREADS:
        # The same country and the same scouts, with their eyes closer together or further apart.
        _, cases, entries, key = generate_scouting(replace(config, scouts=replace(config.scouts, eye_sd=sd)), ds.profiles,
                                                   ds.scout_cases[0].organization_id)
        everything = judgements(cases, entries, outcome)
        eye = [average_eye(key["scouts"][s]) for s in everything]
        for known, told in ((True, everything), (False, forget_dropped(everything, seed))):
            marks = ({s: js[:d] for s, js in told.items()} for d in DECISIONS)
            by_spread[sd, known] = [spearman([e.eye for e in scout_eye.estimate(seen, USE)[0].values()], eye)
                                    for seen in marks]

    # NorthStar's own picks: the pathway model the app runs, on the same country. A player it rates
    # is a player with enough minutes; the rest it has no view on.
    out = tmp / str(seed)
    write_gt(ds.ground_truth, out / "ground_truth.json")
    ds.scout_cases, ds.scout_case_entries = [], []  # not needed on disk
    export_json(ds, out)
    rows = [r for r in pm.rows(FeatureSet(out)) if r.player_id in outcome]
    score = pm.load().scores(rows)
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(rows))
    mine = [Judgement(rows[i].group, float(np.log(score[rows[i].player_id] / (1 - score[rows[i].player_id]))), "watch",
                      outcome[rows[i].player_id]["reaches_pro"]) for i in order]
    level = np.log([outcome[r.player_id]["adult_level"] for r in rows])
    said = np.log([score[r.player_id] / (1 - score[r.player_id]) for r in rows])
    return Country(seed, scouts, truth, mine, float(np.corrcoef(level, said)[0, 1]), by_spread)


def average_eye(truth: dict) -> float:
    return st.fmean(truth["eye_by_group"].values())


def spearman(a: list[float], b: list[float]) -> float:
    from scipy.stats import spearmanr

    return float(spearmanr(a, b).statistic) if len(set(a)) > 1 else 0.0


@dataclass
class Score:
    follows: list[float]
    top: int = 0
    said: int = 0
    right: int = 0
    group_said: int = 0
    group_right: int = 0
    specialists: int = 0
    guessed: int = 0

    @property
    def follow(self) -> float:
        return st.fmean(self.follows)

    @property
    def spread(self) -> str:
        return f"({min(self.follows):.2f} to {max(self.follows):.2f} by country)"


def grade(countries: list[Country], count, use: str) -> dict[str, Score]:
    """Every method on every country, where scout number i of a country is read on his first
    `count(i)` decisions."""
    scores = {name: Score([]) for name in ("track record", *NAIVE)}
    for c in countries:
        ids = list(c.scouts)
        seen = {s: c.scouts[s][: count(i)] for i, s in enumerate(ids)}
        eye = {s: average_eye(c.truth[s]) for s in ids}
        middle = st.fmean(eye.values())
        best = set(sorted(ids, key=lambda s: -eye[s])[:TOP])
        found, _ = scout_eye.estimate(seen, use)
        values = {"track record": {s: found[s].eye for s in ids}}
        for name, f in NAIVE.items():
            got = {s: f(seen[s]) for s in ids}
            known = [v for v in got.values() if v is not None]
            fill = st.fmean(known) if known else 0.0  # no signings yet: nothing for or against him
            values[name] = {s: fill if v is None else v for s, v in got.items()}
        for name, v in values.items():
            scores[name].follows.append(spearman([v[s] for s in ids], [eye[s] for s in ids]))
            scores[name].top += len(best & set(sorted(ids, key=lambda s: (-v[s], s))[:TOP]))
        t = scores["track record"]
        for s in ids:
            if found[s].says:
                t.said += 1
                t.right += (found[s].says == "better") == (eye[s] > middle)
            group, p = max(found[s].best_group.items(), key=lambda kv: kv[1])
            if c.truth[s]["specialism"]:  # his most likely group, however unsure
                t.specialists += 1
                t.guessed += group == c.truth[s]["specialism"]
            if p >= scout_eye.SURE:
                t.group_said += 1
                t.group_right += group == c.truth[s]["specialism"]
    return scores


def mixed(i: int) -> int:
    return DECISIONS[i % len(DECISIONS)]


def share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({part / whole:.0%})" if whole else "0 of 0"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run_scout_eval", description=__doc__.split("\n")[0])
    parser.add_argument("--tune", action="store_true", help="the tuning seeds, both inputs")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    seeds = TUNING if args.tune else REPORTED
    with tempfile.TemporaryDirectory(prefix="northstar-scouts-") as tmp:
        with ProcessPoolExecutor(max_workers=2) as run:
            countries = list(run.map(load, seeds, [Path(tmp)] * len(seeds)))
    n = sum(len(c.scouts) for c in countries)
    print(f"{'Tuning' if args.tune else 'Reported'} seeds {', '.join(map(str, seeds))}: {n} simulated scouts")
    print("\nHow closely the track record follows the hidden eye, for three spreads of the eye. \"unknown\": "
          f"the outcome is heard of for only {HEARD_OF:.0%} of dropped players")
    columns = {k: [st.fmean(c.by_spread[k][i] for c in countries) for i in range(len(DECISIONS))]
               for k in countries[0].by_spread}
    print(f"  {'decisions':<12}" + "".join(f"{f'{sd} ' + ('known' if known else 'unknown'):>14}" for sd, known in columns))
    for i, d in enumerate(DECISIONS):
        print(f"  {f'after {d}':<12}" + "".join(f"{column[i]:>14.2f}" for column in columns.values()))
    first = [next((str(d) for d, v in zip(DECISIONS, column) if v >= MEANS_SOMETHING), "never") for column in columns.values()]
    print(f"  {f'first {MEANS_SOMETHING}':<12}" + "".join(f"{x:>14}" for x in first))
    for use in (("rating", "verdict") if args.tune else (USE,)):
        print(f"\nReading each scout's {use}s")
        print("The same number of decisions for everyone")
        for d in DECISIONS:
            r = grade(countries, lambda i, d=d: d, use)
            t = r["track record"]
            print(f"  {d:>3} decisions   follows the hidden eye {t.follow:.2f} {t.spread}   best {TOP} found {share(t.top, TOP * len(countries))}"
                  f"   speaks about {share(t.said, n)}   right {share(t.right, t.said)}"
                  f"   sure of a best position {t.group_said}, right {t.group_right}; best guess for a specialist {share(t.guessed, t.specialists)}")
            print("                  " + "   ".join(f"{name} {r[name].follow:.2f}" for name in NAIVE))
        r = grade(countries, mixed, use)
        t = r["track record"]
        print(f"Scouts with {DECISIONS[0]} to {DECISIONS[-1]} decisions together")
        for name, s in r.items():
            print(f"  {name:<28} follows the hidden eye {s.follow:.2f} {s.spread}   best {TOP} found {share(s.top, TOP * len(countries))}")
        ahead = [a - b for a, b in zip(t.follows, r["raw ranking, no shrinkage"].follows)]
        print(f"  ahead of the raw ranking in {sum(a > 0 for a in ahead)} of {len(ahead)} countries ({min(ahead):+.2f} to {max(ahead):+.2f})")
        print(f"  speaks about {share(t.said, n)}   right {share(t.right, t.said)}")
        print("NorthStar's own picks, marked the same way (320 players)")
        for c in countries:
            found, population = scout_eye.estimate({s: j[:320] for s, j in c.scouts.items()}, use)
            us, _ = scout_eye.estimate({"NorthStar": c.northstar[:320]}, "rating", population)
            us = us["NorthStar"]
            place = 1 + sum(f.eye > us.eye for f in found.values())
            really = 1 + sum(average_eye(t) > c.northstar_eye for t in c.truth.values())
            print(f"  seed {c.seed}: marked {us.eye:.2f} ({us.low:.1f} to {us.high:.1f}), the average scout {population[2]:.2f}; "
                  f"place {place} of {len(found) + 1}, really {really}   (its hidden eye {c.northstar_eye:.2f})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

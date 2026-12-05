"""The policy simulation (ml/simulation/policy.py): future professionals found by each pipeline.

    python -m ml.run_policy_sim                     # the reported run
    python -m ml.run_policy_sim --seeds 101 --players 2000 --weights 0   # a quick look

The pathway model is trained on seeds 3100 to 3119 (never reported), cut at their review day,
and calibrated (Platt) on 101, 202 and 303 at national scale. The reported seeds are the five
the scout allocation reports (20260827, 7, 99, 404, 555), at 8,000 players and 120 academies
in all 27 governorates, with 60 scout-days. Nothing is tuned: the review ages, the release
count (today's rule), the budget and the height weights were fixed before the first run.
"""

from __future__ import annotations

import argparse
import json
import statistics as st
import sys
import tempfile
from pathlib import Path

TRAIN = tuple(range(3100, 3120))
CALIBRATION = (101, 202, 303)
REPORTED = (20260827, 7, 99, 404, 555)
PLAYERS = 8000
ACADEMIES = 120
BUDGET = 60
WEIGHTS = (0.0, 0.25, 0.5, 1.0)


def prepare(seed: int, players: int | None, tmp: Path):
    """One dataset as the academies saw it on the review day: the reviewed group's rows, the
    features, the cut tables, and the hidden truths for the worlds."""
    from data.pipelines.synthetic.config import GeneratorConfig
    from data.pipelines.synthetic.dataset import build_dataset
    from data.pipelines.synthetic.writer import export_json
    from ml.backtest import as_of, load_tables
    from ml.detectors.features import FeatureSet
    from ml.pathway import model as pm
    from ml.simulation import policy as ps

    config = GeneratorConfig(seed=seed)
    if players:
        config = config.scaled(players)
    ds = build_dataset(config)
    out = tmp / str(seed)
    export_json(ds, out)
    tables, _ = load_tables(out)
    day = ps.review_day(tables)
    then = as_of(tables, day)
    features = FeatureSet(out, raw=then)
    rows = pm.rows(features)
    truths = ps.truths(ds.profiles)
    return rows, ps.reviewed_group(features, rows, then, day), truths


def key_of(outcome: dict) -> dict:
    return {pid: {"reaches_pro": hit} for pid, (hit, _) in outcome.items()}


def main(argv: list[str] | None = None) -> int:
    import numpy as np
    from sklearn.linear_model import LogisticRegression

    from ml import sport_modules  # noqa: F401  (puts apps/api on the path)
    from app.regions import GOVERNORATES
    from ml.decisions import scouting as sc
    from ml.pathway import model as pm
    from ml.simulation import policy as ps

    parser = argparse.ArgumentParser(prog="run_policy_sim", description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, nargs="+", default=list(REPORTED))
    parser.add_argument("--players", type=int, default=PLAYERS)
    parser.add_argument("--budget", type=int, default=BUDGET)
    parser.add_argument("--weights", type=float, nargs="+", default=list(WEIGHTS))
    parser.add_argument("--json", type=Path, default=None, help="also write the per-seed results here")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    populations = {g: GOVERNORATES[g].population for g in sc.CAPITALS}

    def log(text):
        print(text, file=sys.stderr, flush=True)

    with tempfile.TemporaryDirectory(prefix="northstar-policy-") as tmp:
        tmp = Path(tmp)
        log("training datasets ...")
        train = []
        for s in TRAIN:
            rows, _, truths = prepare(s, None, tmp)
            train.append((s, rows, truths))
        log("calibration datasets ...")
        calib = []
        for s in CALIBRATION:
            rows, group, truths = prepare(s, args.players, tmp)
            calib.append((s, group, truths))
        models = {}
        for w in args.weights:
            model = pm.fit([(rows, key_of(ps.world(truths, w, s))) for s, rows, truths in train])
            xs, ys = [], []
            for s, group, truths in calib:
                outcome = ps.world(truths, w, s)
                raw = model.scores([g.row for g in group])
                xs += [raw[g.player_id] for g in group]
                ys += [int(outcome[g.player_id][0]) for g in group]
            platt = LogisticRegression().fit(np.array(xs).reshape(-1, 1), np.array(ys))
            models[w] = (model, platt)
        del train, calib

        per = {w: [] for w in args.weights}
        for seed in args.seeds:
            log(f"reported seed {seed} at {args.players} players ...")
            _, group, truths = prepare(seed, args.players, tmp)
            for w in args.weights:
                model, platt = models[w]
                outcome = ps.world(truths, w, seed)
                raw = model.scores([g.row for g in group])
                ids = [g.player_id for g in group]
                chance = dict(zip(ids, platt.predict_proba(np.array([raw[i] for i in ids]).reshape(-1, 1))[:, 1]))
                per[w].append(ps.run_seed(group, outcome, raw, chance, populations, ACADEMIES, args.budget, seed))

    print(render(per, args))
    if args.json:
        args.json.write_text(json.dumps({str(w): [vars(r) for r in rs] for w, rs in per.items()}, indent=1),
                             encoding="utf-8")
    return 0


def _ci(values: list[float]) -> str:
    from ml.simulation import policy as ps

    lo, hi = ps.paired_interval(values)
    return f"{lo:+.1f} to {hi:+.1f}"


def render(per: dict, args) -> str:
    from ml.simulation import policy as ps

    lines = [f"Policy simulation: {len(args.seeds)} seeds at {args.players} players, {ACADEMIES} academies, "
             f"{args.budget} scout-days; reviewed: boys 13 to 15, one year before the end of the data", ""]
    for w, rs in per.items():
        n = len(rs)
        pros, small = sum(r.pros for r in rs), sum(r.small_pros for r in rs)
        lines.append(f"Height weight {w:g}: reviewed {sum(r.group for r in rs) / n:.0f} a seed, released "
                     f"{sum(r.released for r in rs) / n:.0f}, future pros among them {pros / n:.1f} "
                     f"({small / n:.1f} small for their age)")
        lines.append("  At the review: future pros still at an academy (mean a seed; difference from today, 95% interval over seeds)")
        base = [r.kept["smallest for age (today)"] for r in rs]
        base_small = [r.small_kept["smallest for age (today)"] for r in rs]
        for name in ps.RELEASE_POLICIES:
            kept = [r.kept[name] for r in rs]
            sk = [r.small_kept[name] for r in rs]
            lines.append(f"    {name:<26} {st.fmean(kept):6.1f} of {pros / n:.1f}   "
                         f"vs today {_ci([a - b for a, b in zip(kept, base)]):>14}   "
                         f"small kept {st.fmean(sk):5.1f} of {small / n:.1f}  vs today {_ci([a - b for a, b in zip(sk, base_small)])}")
        lines.append("  Whole pipeline: future pros still at an academy and seen by a scout")
        base = [r.found["today"] for r in rs]
        for name, scouting_policy, release_policy in ps.PIPELINES:
            found = [r.found[name] for r in rs]
            lines.append(f"    {name:<36} {st.fmean(found):6.1f}   vs today {_ci([a - b for a, b in zip(found, base)])}"
                         f"   ({scouting_policy}; release: {release_policy})")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())

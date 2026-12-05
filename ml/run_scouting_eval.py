"""Grade where scouts go (ml/decisions/scouting.py) by the future professionals they get to see.

    python -m ml.run_scouting_eval

Pathway model trained on seeds 3100 to 3119, its scores calibrated (Platt) on 101, 202 and 303,
then five reported seeds at national scale (8,000 players each) spread over 120 academies in all
27 governorates in proportion to population. Budgets of 30, 60 and 120 scout-days a season.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

TRAIN = tuple(range(3100, 3120))
CALIBRATION = (101, 202, 303)
REPORTED = (20260827, 7, 99, 404, 555)
PLAYERS = 8000
ACADEMIES = 120
BUDGETS = (30, 60, 120)


def _rows(seed: int, tmp: Path, players: int | None = None):
    from data.pipelines.synthetic.config import GeneratorConfig
    from data.pipelines.synthetic.dataset import build_dataset
    from data.pipelines.synthetic.ground_truth import write as write_gt
    from data.pipelines.synthetic.writer import export_json
    from ml.detectors.features import FeatureSet
    from ml.pathway import model as pm

    config = GeneratorConfig(seed=seed)
    if players:
        config = config.scaled(players)
    ds = build_dataset(config)
    out = tmp / str(seed)
    write_gt(ds.ground_truth, out / "ground_truth.json")
    export_json(ds, out)
    key = json.loads((out / "ground_truth.json").read_text(encoding="utf-8"))["pathway"]["players"]
    return [r for r in pm.rows(FeatureSet(out)) if r.player_id in key], key


def main(argv: list[str] | None = None) -> int:
    import numpy as np
    from sklearn.linear_model import LogisticRegression

    from ml import sport_modules  # noqa: F401  (puts apps/api on the path)
    from app.regions import GOVERNORATES
    from ml.decisions import scouting as sc
    from ml.pathway import model as pm

    sys.stdout.reconfigure(encoding="utf-8")
    populations = {g: GOVERNORATES[g].population for g in sc.CAPITALS}
    with tempfile.TemporaryDirectory(prefix="northstar-scouting-") as tmp:
        tmp = Path(tmp)
        print("training the pathway model ...", file=sys.stderr, flush=True)
        model = pm.fit([_rows(s, tmp) for s in TRAIN])
        scores, ys = [], []
        for s in CALIBRATION:
            rows, key = _rows(s, tmp)
            sc_ = model.scores(rows)
            scores += [sc_[r.player_id] for r in rows]
            ys += [int(key[r.player_id]["reaches_pro"]) for r in rows]
        platt = LogisticRegression().fit(np.array(scores).reshape(-1, 1), np.array(ys))
        results = {b: {} for b in BUDGETS}
        for seed in REPORTED:
            print(f"reported seed {seed} at {PLAYERS} players ...", file=sys.stderr, flush=True)
            rows, key = _rows(seed, tmp, PLAYERS)
            raw = model.scores(rows)
            ids = [r.player_id for r in rows]
            expected = dict(zip(ids, platt.predict_proba(np.array([raw[i] for i in ids]).reshape(-1, 1))[:, 1]))
            truth = {i: int(key[i]["reaches_pro"]) for i in ids}
            region, members = sc.national_world(ids, populations, ACADEMIES, seed)
            cost = {a: sc.days(region[a]) for a in region}
            for b in BUDGETS:
                for name, chosen in sc.policies(region, members, cost, expected, truth, populations, b, seed).items():
                    seen = [p for a in chosen for p in members[a]]
                    pros = sum(truth[p] for p in seen)
                    outside = sum(truth[p] for a in chosen if region[a] not in sc.GREATER_CAIRO_AND_ALEX for p in members[a])
                    r = results[b].setdefault(name, {"pros": 0, "outside": 0, "academies": 0, "all": 0, "governorates": 0})
                    r["governorates"] += len({region[a] for a in chosen})
                    r["pros"] += pros
                    r["outside"] += outside
                    r["academies"] += len(chosen)
                    r["all"] += sum(truth.values())
    print(f"Scout allocation, {len(REPORTED)} reported seeds at {PLAYERS} players, {ACADEMIES} academies in 27 governorates")
    print("Future professionals the scouts get to see (summed over the seeds); outside = not Greater Cairo or Alexandria\n")
    for b in BUDGETS:
        oracle = results[b]["oracle"]["pros"]
        print(f"budget {b} scout-days a season")
        for name, r in results[b].items():
            print(f"  {name:<24} {r['pros']:>5} pros ({r['pros'] / max(1, r['all']):5.1%} of all, "
                  f"{r['pros'] / max(1, oracle):5.1%} of the oracle)   outside: {r['outside']:>4}   "
                  f"academies visited: {r['academies'] / len(REPORTED):.0f} a seed   "
                  f"governorates: {r['governorates'] / len(REPORTED):.1f} of 27")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())

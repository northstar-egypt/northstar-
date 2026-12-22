"""Grade the talent pathway model (ml/pathway/model.py) against today's practice.

    python -m ml.run_pathway_eval
    python -m ml.run_pathway_eval --save-weights    # also write the model the application runs

Trains on datasets from seeds 3100 to 3119, never reported anywhere, and scores the 20 reported
seeds (20260827, 7, 99, 404, 555, 1000 to 1014) once. The answer key is the generator's
(data/pipelines/synthetic/pathway.py): who reaches the professional game by 20, from football
skill and luck, never from height.

Every method ranks the academy outfield players of a dataset, and is scored on:

- AUC: the chance a player who reaches the pro game is ranked above one who does not (0.5 is
  chance);
- top 10%: of the players a method ranks in the top tenth of each dataset (a scout's shortlist),
  how many reach the pro game, and what share of all who do it finds;
- small players: of the players who reach the pro game while shorter than the median for their
  age, what share each method puts in its top tenth. This is the question the platform exists
  for: does it find the good small players today's practice passes over.

Methods: the model; the model with height added (does height add anything?); the tallest for
their age (today's practice: height z); the best single skill (each player's highest statistic z);
attacking output (shots and key passes z); and chance. 95% intervals on the differences from the
tallest-for-age baseline resample datasets, not players.
"""

from __future__ import annotations

import json
import random
import sys
import tempfile
from pathlib import Path

TRAIN = tuple(range(3100, 3120))
REPORTED = (20260827, 7, 99, 404, 555, *range(1000, 1015))
SHORTLIST = 0.10


def dataset(seed: int, tmp: Path):
    from ml.detectors.features import FeatureSet
    from ml.pathway import model as pm
    from ml.run_eval import _generate

    out = tmp / str(seed)
    _generate(seed, out)
    key = json.loads((out / "ground_truth.json").read_text(encoding="utf-8"))["pathway"]["players"]
    rows = pm.rows(FeatureSet(out))
    return [r for r in rows if r.player_id in key], key


def auc(scores: dict, truth: dict) -> float | None:
    pos = [scores[i] for i in scores if truth[i]]
    neg = [scores[i] for i in scores if not truth[i]]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def shortlist(scores: dict) -> set:
    k = max(1, round(len(scores) * SHORTLIST))
    return {i for i, _ in sorted(scores.items(), key=lambda t: -t[1])[:k]}


def methods(rows, model, model_h, rng) -> dict[str, dict]:
    return {
        "pathway model": model.scores(rows),
        "pathway model + height": model_h.scores(rows),
        "tallest for age (today)": {r.player_id: (r.height_z if r.height_z is not None else -9.0) for r in rows},
        "best single skill": {r.player_id: max(r.z[s] for s in ("goals", "assists", "shots", "key_passes",
                                                                  "passes_attempted", "tackles")) for r in rows},
        "attacking output": {r.player_id: (r.z["shots"] + r.z["key_passes"]) / 2 for r in rows},
        "chance": {r.player_id: rng.random() for r in rows},
    }


def score_dataset(rows, key, scored: dict) -> dict:
    truth = {r.player_id: bool(key[r.player_id]["reaches_pro"]) for r in rows}
    heights = sorted(r.height_z for r in rows if r.height_z is not None)
    median = heights[len(heights) // 2] if heights else 0.0
    small_pros = {r.player_id for r in rows if truth[r.player_id] and r.height_z is not None and r.height_z < median}
    out = {}
    for name, s in scored.items():
        top = shortlist(s)
        out[name] = {
            "auc": auc(s, truth),
            "top": len(top), "top_pros": sum(truth[i] for i in top), "pros": sum(truth.values()),
            "small_pros": len(small_pros), "small_found": len(small_pros & top),
        }
    return out


def _pool(per: list[dict], name: str) -> dict:
    rows = [p[name] for p in per]
    aucs = [r["auc"] for r in rows if r["auc"] is not None]
    t = {k: sum(r[k] for r in rows) for k in ("top", "top_pros", "pros", "small_pros", "small_found")}
    return {"auc": sum(aucs) / len(aucs), **t}


def interval(per: list[dict], name: str, base: str, field: str, reps: int = 2000) -> tuple[float, float]:
    rng = random.Random(0)
    diffs = []
    for _ in range(reps):
        pick = [rng.choice(per) for _ in per]
        a, b = _pool(pick, name), _pool(pick, base)
        if field == "auc":
            diffs.append(a["auc"] - b["auc"])
        else:
            diffs.append(a[field] / max(1, a["pros" if field == "top_pros" else "small_pros"])
                         - b[field] / max(1, b["pros" if field == "top_pros" else "small_pros"]))
    diffs.sort()
    return diffs[int(0.025 * reps)], diffs[int(0.975 * reps) - 1]


def main(argv: list[str] | None = None) -> int:
    from ml.pathway import model as pm

    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="northstar-pathway-") as tmp:
        training = []
        for seed in TRAIN:
            print(f"train seed {seed} ...", file=sys.stderr, flush=True)
            training.append(dataset(seed, Path(tmp)))
        model, model_h = pm.fit(training), pm.fit(training, with_height=True)
        if "--save-weights" in (sys.argv[1:] if argv is None else argv):
            pm.save(model, f"synthetic seeds {TRAIN[0]} to {TRAIN[-1]}")
        per = []
        rng = random.Random(1)
        for seed in REPORTED:
            print(f"reported seed {seed} ...", file=sys.stderr, flush=True)
            rows, key = dataset(seed, Path(tmp))
            per.append(score_dataset(rows, key, methods(rows, model, model_h, rng)))
    base = "tallest for age (today)"
    names = list(per[0])
    print(f"Talent pathway, {len(REPORTED)} reported seeds, trained on seeds {TRAIN[0]} to {TRAIN[-1]}")
    print("Academy outfield players with 270+ minutes; the top tenth of each dataset is the shortlist.\n")
    print(f"  {'method':<26}{'AUC':>7}{'pros in top 10%':>22}{'share of pros found':>22}{'small pros found':>20}")
    for name in names:
        p = _pool(per, name)
        print(f"  {name:<26}{p['auc']:7.3f}{p['top_pros']:>12} of {p['top']:<7}"
              f"{p['top_pros'] / max(1, p['pros']):>17.1%}     "
              f"{p['small_found']:>6} of {p['small_pros']:<4} ({p['small_found'] / max(1, p['small_pros']):.0%})")
    print(f"\nDifferences from '{base}', 95% intervals resampling datasets:")
    for name in ("pathway model", "pathway model + height", "best single skill", "attacking output"):
        a = interval(per, name, base, "auc")
        t = interval(per, name, base, "top_pros")
        s = interval(per, name, base, "small_found")
        print(f"  {name:<26} AUC {a[0]:+.3f} to {a[1]:+.3f}   share of pros found {t[0]:+.1%} to {t[1]:+.1%}"
              f"   small pros found {s[0]:+.1%} to {s[1]:+.1%}")
    # The fair comparison: the generator makes height irrelevant by construction (pathway.py), so
    # beating "tallest for age" is guaranteed. Against the football baselines it is not.
    for other in ("attacking output", "best single skill"):
        a = interval(per, "pathway model", other, "auc")
        t = interval(per, "pathway model", other, "top_pros")
        sm = interval(per, "pathway model", other, "small_found")
        print(f"  pathway model vs {other:<18} AUC {a[0]:+.3f} to {a[1]:+.3f}   share of pros found "
              f"{t[0]:+.1%} to {t[1]:+.1%}   small pros found {sm[0]:+.1%} to {sm[1]:+.1%}")
    print("\nWhat the model reads, weight per standard deviation:")
    for feat, w in pm.weights(model):
        print(f"  {feat:<20}{w:+.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

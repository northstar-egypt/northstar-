"""Fit and grade the models that read one moment (ml/danger).

    python -m ml.run_danger_eval --data-dir D:/northstar-data/statsbomb --shots D:/northstar-data/xg_shots.json [--save-weights]

Danger and pass chances are fitted on 44 matches of the 2022 World Cup and graded on the other 20.
Shot chances are fitted on the 2015/16 leagues and graded on the tournaments, as run_xg_eval.py does.
The data stays outside the repository; ml/README.md, "Danger", has the numbers this prints.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

from ml.danger import data, model
from ml.xg import data as shot_data

YARD = model.LENGTH / 120


def fit(rows: list[dict], y: np.ndarray, names: tuple[str, ...]) -> dict:
    X = np.array([[r[n] for n in names] for r in rows])
    scaler = StandardScaler().fit(X)
    fitted = LogisticRegression(C=1.0, max_iter=2000).fit(scaler.transform(X), y)
    return {"features": list(names), "mean": [round(float(v), 5) for v in scaler.mean_],
            "scale": [round(float(v), 5) for v in scaler.scale_],
            "coef": [round(float(v), 5) for v in fitted.coef_[0]], "intercept": round(float(fitted.intercept_[0]), 5)}


def run(w: dict, rows: list[dict]) -> np.ndarray:
    X = np.array([[r[n] for n in w["features"]] for r in rows])
    return 1 / (1 + np.exp(-(w["intercept"] + (X - w["mean"]) / w["scale"] @ np.array(w["coef"]))))


def line(name: str, y: np.ndarray, p: np.ndarray, base: float) -> str:
    return (f"  {name:<28} log loss {log_loss(y, p):.4f} (always {base:.3f}: {log_loss(y, np.full(len(y), base)):.4f})"
            f"   AUC {roc_auc_score(y, p):.3f}   predicted {p.mean():.3f}, happened {y.mean():.3f}")


def verdicts(name: str, pairs: list[tuple[float, float, bool]]) -> None:
    print(f"  {name}, {len(pairs)}:")
    called = [model.verdict(b, a) for b, a, _ in pairs]
    for v in ("opened", "threat", "forward", "calm"):
        hit = [s for (_, _, s), c in zip(pairs, called) if c == v]
        print(f"    {v:<8} {len(hit) / len(pairs):6.1%} of them, a shot within 10 s after {np.mean(hit) if hit else float('nan'):6.1%}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--shots", required=True, type=Path, help="run_xg_eval.py's cache of shots")
    parser.add_argument("--save-weights", action="store_true")
    args = parser.parse_args(argv)

    train, test = data.load(args.data_dir)
    # Fitted only where the camera showed the ground ahead, or missing defenders would look like room.
    seen = [r for r in train if r["ahead_seen"] and r["kind"] not in data.WON]
    out = {}

    def features(rows):
        return [model.danger_features(r["ball"], r["foes"]) for r in rows]

    y = np.array([r["shot"] for r in seen])
    out["danger"] = fit(features(seen), y, model.DANGER)
    place = fit(features(seen), y, ("distance", "log_distance", "angle"))
    held = [r for r in test if r["kind"] not in data.WON]
    truth, base = np.array([r["shot"] for r in held]), float(y.mean())
    print(f"Danger: fitted on {len(seen)} moments, graded on {len(held)} from {len({r['match'] for r in held})} matches it never saw")
    print(line("distance and angle only", truth, run(place, features(held)), base))
    print(line("with the defenders", truth, run(out["danger"], features(held)), base))

    def passes(rows):
        rows = [(r, data.target(r)) for r in rows if r["kind"] == "Pass"]
        rows = [(r, t) for r, t in rows if t is not None]
        return [model.pass_features(r["ball"], t, r["foes"]) for r, t in rows], np.array([r["complete"] for r, _ in rows])

    fx, fy = passes(train)
    tx, ty = passes(test)
    out["pass"] = fit(fx, fy, model.PASS)
    p = run(out["pass"], tx)
    print(f"Passes: fitted on {len(fy)}, graded on {len(ty)}")
    print(line("pass arrives", ty, p, float(fy.mean())))
    for low, high in ((0, .6), (.6, .75), (.75, .9), (.9, 1.01)):
        some = (p >= low) & (p < high)
        print(f"    said {low:.0%} to {min(high, 1):.0%}: {some.sum()} passes, {ty[some].mean():.1%} arrived")

    def shots(rows):
        found = []
        for r in rows:
            f = r["features"]
            d = f["distance"] * YARD
            found.append({"distance": d, "log_distance": float(np.log(d + 3)), "angle": f["angle"],
                          "in_the_way": min(f["defenders_in_cone"], 6), "nearest_defender": min(f["nearest_defender"] * YARD, model.NEAR_CAP)})
        return found, np.array([r["goal"] for r in rows])

    old, new = shot_data.load(args.data_dir, args.shots)
    sx, sy = shots(old)
    gx, gy = shots(new)
    out["shot"] = fit(sx, sy, model.SHOT)
    print(f"Shots: fitted on {len(sy)}, graded on {len(gy)}")
    print(line("goal, from a video's view", gy, run(out["shot"], gx), float(sy.mean())))
    print(line("goal, StatsBomb's own", gy, np.array([r["statsbomb_xg"] for r in new]), float(sy.mean())))

    for name, rows in (("training matches (the lines were chosen here)", train), ("matches it never saw", test)):
        print(f"What the verdicts mean, {name}:")
        value = dict(zip([r["id"] for r in rows], run(out["danger"], features(rows))))
        by_id = {r["id"]: r for r in rows}
        verdicts("completed passes", [(value[r["id"]], value[r["receipt"]], by_id[r["receipt"]]["shot"]) for r in rows
                                      if r["kind"] == "Pass" and r["complete"] and r["receipt"] in value])
        after = [(r, n) for r, n in zip(rows, rows[1:]) if r["kind"] == "Carry" and n["kind"] == "Pass" and n["match"] == r["match"]]
        verdicts("runs with the ball", [(value[r["id"]], value[n["id"]], n["shot"]) for r, n in after])
        won = [(value[r["id"]], r["shot"]) for r in rows if r["kind"] in data.WON]
        for label, some in (("in a dangerous place", [s for v, s in won if v >= model.OPENED]),
                            ("anywhere else", [s for v, s in won if v < model.OPENED])):
            print(f"  ball won {label}: {len(some)}, the winners shot within 10 s after {np.mean(some):.1%}")

    if args.save_weights:
        model.WEIGHTS.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
        print("wrote", model.WEIGHTS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Grade the overlooked-talent list the application shows (ml/detectors/overlooked.py).

    python -m ml.run_overlooked_eval

Runs the saved pathway weights on the 20 reported seeds and counts, against the answer key, how
many of the listed players reach the professional game. Beside it, on the same players: the
late-bloomer rule it replaces, and the list as it would be without the age check, which shows how
many players with a false age that check keeps off it.
"""

from __future__ import annotations

import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from ml.run_pathway_eval import REPORTED


NAMES = ("overlooked talent", "without the age check", "late-bloomer rule (old)")


def grade(seed: int) -> dict:
    """One dataset: the players, the future professionals, and what each list holds."""
    from ml.detectors import late_bloomer, overlooked
    from ml.detectors.features import FeatureSet
    from ml.pathway import model as pm
    from ml.run_eval import _generate

    with tempfile.TemporaryDirectory(prefix="northstar-overlooked-") as tmp:
        _generate(seed, Path(tmp))
        truth = json.loads((Path(tmp) / "ground_truth.json").read_text(encoding="utf-8"))
        features = FeatureSet(Path(tmp))
    key = truth["pathway"]["players"]
    false_age = {c["player_id"] for c in truth["cases"]["fraud"] if c["fraud_type"] == "age_misrepresentation"}
    rows = pm.rows(features)
    pool = {r.player_id for r in rows if r.player_id in key}
    scores = pm.load().scores(rows)
    top = sorted(scores, key=lambda i: (-scores[i], i))[: max(1, round(len(rows) * overlooked.SHARE))]
    lists = ({f.player_id for f in overlooked.detect(features)}, set(top), set(late_bloomer.detect(features)))
    pros = {i for i in pool if key[i]["reaches_pro"]}
    return {
        "players": len(pool), "pros": len(pros),
        "lists": [(len(x & pool), len(x & pros), len(x & false_age)) for x in lists],
    }


def main() -> int:
    with ProcessPoolExecutor(max_workers=3) as run:
        per = list(run.map(grade, REPORTED))
    players, pros = sum(p["players"] for p in per), sum(p["pros"] for p in per)
    print(f"Overlooked talent, {len(REPORTED)} reported seeds: {players} academy outfield players, "
          f"{pros} of them future professionals ({pros / players:.0%})\n")
    print(f"  {'list':<26}{'players':>9}{'future pros':>13}{'right':>8}{'of all pros':>13}{'false age':>11}")
    for n, name in enumerate(NAMES):
        listed, found, cheats = (sum(p["lists"][n][k] for p in per) for k in range(3))
        print(f"  {name:<26}{listed:>9}{found:>13}{found / max(1, listed):>8.0%}{found / pros:>13.0%}{cheats:>11}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

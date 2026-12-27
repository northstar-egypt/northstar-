"""How far to trust the release check (apps/api/app/services/release.py).

    python -m ml.run_release_eval           # about a minute
    python -m ml.run_release_eval --save    # also write the numbers the application quotes

Academy outfield players are ranked by the saved pathway model, without the players the age rule
suspects, and cut into five equal groups. For each group: how many reached the professional game in
the answer key of the 20 reported seeds, with a 95% interval from resampling whole datasets. The
five groups were fixed before the first run and nothing is fitted here.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from ml.pathway.bands import BANDS, GROUPS, group_of
from ml.run_pathway_eval import REPORTED


def grade(seed: int) -> list[tuple[int, int]]:
    """(players, future professionals) in each group of one dataset."""
    from ml.detectors import fraud
    from ml.detectors.features import FeatureSet
    from ml.pathway import model as pm
    from ml.run_eval import _generate

    with tempfile.TemporaryDirectory(prefix="northstar-release-") as tmp:
        _generate(seed, Path(tmp))
        key = json.loads((Path(tmp) / "ground_truth.json").read_text(encoding="utf-8"))["pathway"]["players"]
        features = FeatureSet(Path(tmp))
    suspected = fraud.detect_age_misrepresentation(features).keys()
    rows = [r for r in pm.rows(features) if r.player_id not in suspected]
    scores = pm.load().scores(rows)
    ranked = sorted(scores, key=lambda i: (-scores[i], i))
    out = [[0, 0] for _ in range(GROUPS)]
    for rank, pid in enumerate(ranked, start=1):
        if pid in key:
            cell = out[group_of(rank, len(ranked))]
            cell[0] += 1
            cell[1] += bool(key[pid]["reaches_pro"])
    return [tuple(cell) for cell in out]


def bands(per: list[list[tuple[int, int]]], draws: int = 2000) -> list[dict]:
    """Each group's share of future professionals, with its interval over datasets."""
    rng = random.Random(0)
    samples = [[rng.choice(per) for _ in per] for _ in range(draws)]
    out = []
    for g in range(GROUPS):
        def share(datasets, g=g):
            return sum(d[g][1] for d in datasets) / max(1, sum(d[g][0] for d in datasets))

        spread = sorted(share(s) for s in samples)
        out.append({"players": sum(d[g][0] for d in per), "pros": sum(d[g][1] for d in per),
                    "share": round(share(per), 3), "low": round(spread[int(draws * 0.025)], 3),
                    "high": round(spread[int(draws * 0.975) - 1], 3)})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--save", action="store_true", help=f"write {BANDS.name}")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as run:
        per = list(run.map(grade, REPORTED))
    found = bands(per)
    pros = sum(b["pros"] for b in found)
    print(f"Release check, {len(REPORTED)} reported seeds: {sum(b['players'] for b in found)} academy outfield "
          f"players, {pros} of them future professionals\n")
    print(f"  {'ranked in the':<16}{'players':>9}{'future pros':>13}{'share':>8}{'95% interval':>16}{'of all pros':>13}")
    for name, b in zip(("top fifth", "second fifth", "middle fifth", "fourth fifth", "bottom fifth"), found):
        print(f"  {name:<16}{b['players']:>9}{b['pros']:>13}{b['share']:>8.1%}{b['low']:>9.1%} to{b['high']:>6.1%}"
              f"{b['pros'] / pros:>12.0%}")
    if args.save:
        BANDS.write_text(json.dumps({"seeds": list(REPORTED), "groups": found}, indent=2) + "\n",
                         encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

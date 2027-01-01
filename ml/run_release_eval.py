"""How far to trust the release check (apps/api/app/services/release.py).

    python -m ml.run_release_eval           # about a minute
    python -m ml.run_release_eval --save    # also write the numbers the application quotes
    python -m ml.run_release_eval --tune    # seeds 101, 202 and 303: how far to widen the range of places

Academy outfield players are ranked by the saved pathway model, without the players the age rule
suspects, and cut into five equal groups. For each group: how many reached the professional game in
the answer key of the 20 reported seeds, with a 95% interval from resampling whole datasets. The
five groups were fixed before the first run.

The range of places the application gives (ml/pathway/places.py) is graded too. A player's matches are
split in two at random, five times over: the range is built from one half, and the place taken from the other half.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from ml.pathway import places
from ml.pathway.bands import BANDS, GROUPS, group_of, is_steady
from ml.run_pathway_eval import REPORTED


TUNING = (101, 202, 303)
# One split of each player's matches is too noisy a grade: it moved by ten points from one to the next.
SPLITS = 5
WIDENS = (1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0)


def halves_agree(pf, player: places.Player, widens: tuple[float, ...], split: int) -> list[bool] | None:
    """For each width, whether the range from half of his matches holds the place from the other half.
    None when a half is too short for the model to read."""
    played = [e for e in pf.performance if e.get("schema_ref") == "football.match.v1"]
    random.Random(f"{split} {player.pid}").shuffle(played)
    one, other = played[::2], played[1::2]
    score, target = player.score(one), player.score(other)
    if score is None or target is None:
        return None
    drawn, place = player.draws(one), player.place(target)
    return [low <= place <= high for low, high in (player.span(score, drawn, w) for w in widens)]


def grade(seed: int, widens: tuple[float, ...] = (places.WIDEN,)) -> tuple[list[tuple[int, int]], Counter]:
    """(players, future professionals) in each group of one dataset, and counts about the range."""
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
    model = pm.load()
    scores = model.scores(rows)
    ranked = sorted(scores, key=lambda i: (-scores[i], i))
    out = [[0, 0] for _ in range(GROUPS)]
    for rank, pid in enumerate(ranked, start=1):
        if pid in key:
            cell = out[group_of(rank, len(ranked))]
            cell[0] += 1
            cell[1] += bool(key[pid]["reaches_pro"])

    count: Counter = Counter()
    for rank, pid in enumerate(ranked, start=1):
        pf = features.players[pid]
        player = places.Player(pid, pf, rows, scores, model)
        for split in range(SPLITS):
            held = halves_agree(pf, player, widens, split)
            if held is not None:
                count["halves"] += 1
                count.update(f"held {w}" for w, yes in zip(widens, held) if yes)
        if pid in key and group_of(rank, len(ranked)) <= 1:
            pro = bool(key[pid]["reaches_pro"])
            warned = is_steady(*places.place_and_range(pid, pf, rows, scores, model)[1:], len(ranked))
            count.update({"high": 1, "high pros": pro, "warned": warned, "warned pros": warned and pro})
    return [tuple(cell) for cell in out], count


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
    parser.add_argument("--tune", action="store_true", help="the tuning seeds: how wide the range must be")
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as run:
        results = list(run.map(partial(grade, widens=WIDENS), TUNING) if args.tune else run.map(grade, REPORTED))
    counts = [count for _, count in results]
    total = sum(counts, Counter())
    if args.tune:
        print(f"Tuning seeds {', '.join(map(str, TUNING))}: the range from half of a player's matches holds the "
              f"place from the other half, {total['halves']} splits")
        for w in WIDENS:
            print(f"  widened {w:.2f} times   {total[f'held {w}'] / total['halves']:.1%}")
        return 0
    per = [groups for groups, _ in results]
    found = bands(per)
    pros = sum(b["pros"] for b in found)
    print(f"Release check, {len(REPORTED)} reported seeds: {sum(b['players'] for b in found)} academy outfield "
          f"players, {pros} of them future professionals\n")
    print(f"  {'ranked in the':<16}{'players':>9}{'future pros':>13}{'share':>8}{'95% interval':>16}{'of all pros':>13}")
    for name, b in zip(("top fifth", "second fifth", "middle fifth", "fourth fifth", "bottom fifth"), found):
        print(f"  {name:<16}{b['players']:>9}{b['pros']:>13}{b['share']:>8.1%}{b['low']:>9.1%} to{b['high']:>6.1%}"
              f"{b['pros'] / pros:>12.0%}")
    held = [c[f"held {places.WIDEN}"] / c["halves"] for c in counts]
    inside = total[f"held {places.WIDEN}"]
    print(f"\n  range of places: held the place from the other half of the matches for {inside} of {total['halves']} "
          f"splits, {inside / total['halves']:.1%} (by seed {min(held):.0%} to {max(held):.0%})")
    print(f"  of {total['high']} players in the top two fifths, enough matches to warn about {total['warned']}: "
          f"{total['warned pros']} of their {total['high pros']} future pros")
    if args.save:
        BANDS.write_text(json.dumps({"seeds": list(REPORTED), "groups": found}, indent=2) + "\n",
                         encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Grade movement.py: the same numbers from our tracks and from the hand-drawn boxes.

    python -m ml.vision.evaluate_movement --clip TRACKS.csv PITCH_MAP.json CLIP.txt [--clip ...]

Each of our tracks is held against the drawn player it is on most of the time, over the same stretch. A
sprint is real when a drawn player of that team reached sprint speed (7 m/s) within two seconds of it.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np

from ml.vision.evaluate import read_truth
from ml.vision.evaluate_moments import true_series
from ml.vision.moments import replay_block
from ml.vision.movement import _array, _speeds, players, sprints
from ml.vision.pitch import PanoramaMap
from ml.vision.stats import FULL_SIZE, SPRINT_SPEED, series_from_rows

NUMBERS = ("room_m", "final_third")


def pairs(ours: dict, key: dict) -> list[tuple[dict, dict]]:
    """Our numbers for a player beside the key's, over the stretch our track covers: a track that broke
    says less, not something wrong."""
    mine = {p["track"]: p for p in players(ours, FULL_SIZE)}
    drawn = [(t, _array(t)) for t in key["tracks"]]
    out = []
    for t in ours["tracks"]:
        if t["track"] not in mine:
            continue
        xy, best = _array(t), (0, None, None)
        for k, (d, theirs) in enumerate(drawn):
            a, b = max(t["start"], d["start"]), min(t["start"] + len(xy), d["start"] + len(theirs))
            if a < b:
                far = np.hypot(*(theirs[a - d["start"]:b - d["start"]] - xy[a - t["start"]:b - t["start"]]).T)
                # The drawn player our track is on most of the time. Where it strayed still counts.
                on = int((far < 2).sum())
                if on > best[0]:
                    best = (on, k, (a, b))
        if best[1] is None:
            continue
        d, (a, b) = drawn[best[1]][0], best[2]
        kept = [p if q is not None else None for p, q in zip(d["xy"][a - d["start"]:b - d["start"]], t["xy"][a - t["start"]:b - t["start"]])]
        cut = {**key, "tracks": [{**q, "start": a, "xy": kept} if q is d else q for q in key["tracks"]]}
        real = next((p for p in players(cut, FULL_SIZE) if p["track"] == d["track"]), None)
        if real is not None:
            out.append((mine[t["track"]], real))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--clip", nargs=3, action="append", required=True, metavar=("TRACKS", "PITCH_MAP", "TRUTH"))
    args = parser.parse_args(argv)
    matched, shown, real_ones = [], 0, 0
    for tracks, pitch_map, boxes in args.clip:
        rows = list(csv.DictReader(Path(tracks).open(encoding="utf-8")))
        pitch = PanoramaMap.from_file(Path(pitch_map))
        step = float(np.median(np.diff(sorted({float(r["seconds"]) for r in rows}))))
        ours, key = (replay_block(s, step, FULL_SIZE) for s in
                     (series_from_rows(rows, pitch), true_series(read_truth(boxes), rows, pitch)))
        matched += pairs(ours, key)
        mine, drawn = sprints(ours), _fast(key)
        hit = sum(any(team == m["team"] and abs(t - m["t"]) <= 2 for t, team in drawn) for m in mine)
        shown, real_ones = shown + len(mine), real_ones + hit
        print(Path(tracks).name, f"{len(mine)} sprints shown, {hit} real")
    print(len(matched), "tracks compared")
    for k in NUMBERS:
        both = np.array([(m[k], r[k]) for m, r in matched if m[k] is not None and r[k] is not None], float)
        off = np.abs(both[:, 0] - both[:, 1])
        rank = [np.argsort(np.argsort(both[:, c])) for c in (0, 1)]
        print(f"  {k:<12} {len(both)} tracks, typical {np.median(both[:, 1]):.2f}, off by {np.median(off):.2f} (median), "
              f"{np.percentile(off, 90):.2f} (worst tenth); rank agreement {np.corrcoef(*rank)[0, 1]:.2f}")
    print(f"  sprints: {shown} shown, {real_ones} real ({real_ones / max(1, shown):.0%})")
    return 0


def _fast(replay: dict) -> list[tuple[float, int]]:
    """Every sample at which a drawn player moved at stats.py's sprint speed."""
    return [((t["start"] + i) * replay["step"], t["team"]) for t in replay["tracks"]
            for i in np.flatnonzero(_speeds(_array(t), replay["step"]) >= SPRINT_SPEED)]


if __name__ == "__main__":
    raise SystemExit(main())

"""Does the team that owns the space get the ball? Annotated passes and lost balls, our tracks.

For every one: who `space.owned` says would be first at the place the ball was next taken, at the moment it
was played, against the team that took it. Two simple guesses to beat: the pass always arrives, and whoever
stands closest to that place gets it.

    python -m ml.vision.evaluate_space --clip TRACKS.csv PITCH_MAP.json CLIP.txt EVENTS.json BALL.npz HALF START [--clip ...]
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from ml.vision.evaluate_ball import read_ball_track, team_sides, window_events
from ml.vision.evaluate_reading import actions, ask
from ml.vision.moments import replay_block
from ml.vision.pitch import PanoramaMap
from ml.vision.reading import positions
from ml.vision.space import owned
from ml.vision.stats import FULL_SIZE, series_from_rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--clip", nargs=7, action="append", required=True,
                        metavar=("TRACKS", "PITCH_MAP", "TRUTH", "EVENTS", "BALL", "HALF", "START"))
    args = parser.parse_args(argv)
    seen = []
    for tracks, pitch_map, _, events, ball, half, start in args.clip:
        rows = list(csv.DictReader(Path(tracks).open(encoding="utf-8")))
        step = float(np.median(np.diff(sorted({float(r["seconds"]) for r in rows}))))
        replay = replay_block(series_from_rows(rows, PanoramaMap.from_file(Path(pitch_map))), step, FULL_SIZE)
        found = window_events(json.loads(Path(events).read_text(encoding="utf-8")), int(half), int(start),
                              max(int(r["frame"]) for r in rows) + 1)
        for action in actions(found, read_ball_track(Path(ball)), int(start), team_sides(rows)):
            got = ask(replay, action)
            if got is None or got["second"] is None or got["second"] == got["first"]:
                continue
            here, end = positions(replay, got["kick"]), positions(replay, got["arrive"])
            if got["first"] not in here or got["second"] not in end:
                continue
            spot, by = end[got["second"]]["xy"], here[got["first"]]["team"]
            sure = owned(replay, got["kick"], np.array([spot]))
            if sure is None:
                continue
            near = min((p for k, p in here.items() if k != got["first"]), key=lambda p: np.hypot(*(p["xy"] - spot)))
            mine = float(sure[0]) if by == 0 else 1 - float(sure[0])
            seen.append((mine, near["team"] == by, got["kind"] == "pass", got["metres"] or 0.0))
    s = np.array(seen, float)
    kept = s[:, 2] == 1
    print(f"{len(s)} passes and lost balls, {kept.mean():.1%} kept by the team that played them")
    for name, rows_ in (("all", s), ("15 m or longer", s[s[:, 3] >= 15])):
        k = rows_[:, 2] == 1
        own = rows_[:, 0] >= 0.5
        lost_seen = (~own & ~k).sum() / max(1, (~k).sum())
        print(f"  {name}, {len(rows_)}: the owner got it {(own == k).mean():.1%}, always kept {k.mean():.1%}, "
              f"closest player's team {((rows_[:, 1] == 1) == k).mean():.1%}; lost balls foreseen {lost_seen:.1%}")
    for low, high in ((0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)):
        part = s[(s[:, 0] >= low) & (s[:, 0] < high)]
        if len(part):
            print(f"  owned {low:.0%} to {min(1, high):.0%}: {len(part)}, kept {part[:, 2].mean():.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

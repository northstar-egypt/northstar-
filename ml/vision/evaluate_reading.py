"""Grade reading.py on the match video: do our tracks and a rough click give the answer the hand-drawn
boxes give with an exact one?

    python -m ml.vision.evaluate_reading --clip TRACKS.csv PITCH_MAP.json CLIP.txt EVENTS.json BALL.npz HALF START [--clip ...]

Every annotated pass, in any direction, not only the forward ones evaluate_moments.py uses, from the
frame it was played to the next annotated event. When the next event is the other team's, it is a lost
ball. The same arguments as evaluate_moments.py.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np

from ml.vision.evaluate import read_truth
from ml.vision.evaluate_ball import PASS_LABELS, read_ball_track, team_sides, window_events
from ml.vision.evaluate_moments import FPS, true_series
from ml.vision.moments import replay_block
from ml.vision.pitch import PanoramaMap
from ml.vision.reading import NotAMoment, freeze, positions, read
from ml.vision.stats import FULL_SIZE, series_from_rows

CLICKS, NEAR_M = 3, 5.0


def actions(events: list[dict], ball: dict, start: int, sides: dict) -> list[dict]:
    events = sorted(events, key=lambda e: e["clip_frame"])
    out = []
    for e, after in zip(events, events[1:]):
        a, b = e["clip_frame"], after["clip_frame"]
        p, q = ball.get(a + start), ball.get(b + start)
        if e["label"] not in PASS_LABELS or p is None or q is None or not 0.4 <= (b - a) / FPS <= 8:
            continue
        if e["team"] in sides and after["team"] in sides:
            out.append({"teams": (sides[e["team"]], sides[after["team"]]), "at": (a / FPS, b / FPS), "ball": (p, q)})
    return out


def picked(replay: dict, team: int, t: float, point) -> int | None:
    seen = [(float(np.hypot(*(p["xy"] - point))), k) for k, p in positions(replay, t).items() if p["team"] == team]
    return min(seen)[1] if seen and min(seen)[0] <= NEAR_M else None


def ask(replay: dict, action: dict, off=(0.0, 0.0), miss=(np.zeros(2), np.zeros(2))) -> dict | None:
    t = [max(0.0, s + o) for s, o in zip(action["at"], off)]
    who = [picked(replay, team, s, np.array(p) + m) for team, s, p, m in zip(action["teams"], t, action["ball"], miss)]
    if None in who or who[0] == who[1]:
        return None
    try:
        return read(replay, FULL_SIZE, who[0], t[0], who[1], t[1])
    except NotAMoment:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--clip", nargs=7, action="append", required=True,
                        metavar=("TRACKS", "PITCH_MAP", "TRUTH", "EVENTS", "BALL", "HALF", "START"))
    args = parser.parse_args(argv)
    rng = np.random.default_rng(0)
    table: dict[str, Counter] = {"pass": Counter(), "lost": Counter()}
    asked = Counter()
    options, gaps, shape, flags = [], [], [], Counter()
    for tracks, pitch_map, boxes, events, ball, half, start in args.clip:
        rows = list(csv.DictReader(Path(tracks).open(encoding="utf-8")))
        pitch = PanoramaMap.from_file(Path(pitch_map))
        step = float(np.median(np.diff(sorted({float(r["seconds"]) for r in rows}))))
        ours, key = (replay_block(s, step, FULL_SIZE) for s in
                     (series_from_rows(rows, pitch), true_series(read_truth(boxes), rows, pitch)))
        last = max(int(r["frame"]) for r in rows) + 1
        found = window_events(json.loads(Path(events).read_text(encoding="utf-8")), int(half), int(start), last)
        n = 0
        for action in actions(found, read_ball_track(Path(ball)), int(start), team_sides(rows)):
            true = ask(key, action)
            # Without the check for a shaky click: an exact one is what the key is.
            if true is None or true["after"] is None:
                continue
            n += 1
            real = _exact(true)
            for _ in range(CLICKS):
                got = ask(ours, action, rng.uniform(-0.4, 0.4, 2), rng.normal(0, 1, (2, 2)))
                asked["asked"] += 1
                if got is None or got["kind"] != true["kind"]:
                    asked["no answer"] += 1
                    continue
                table[true["kind"]][(got["verdict"], real)] += 1
            got = ask(ours, action)
            if got and got["options"] and true["options"]:
                # The same teammate in both, by where they stood.
                here, there = positions(ours, got["kick"]), positions(key, true["kick"])
                for o in got["options"]:
                    near = min(true["options"], key=lambda k: np.hypot(*np.subtract(here[o["track"]]["xy"], there[k["track"]]["xy"])))
                    if np.hypot(*np.subtract(here[o["track"]]["xy"], there[near["track"]]["xy"])) < 2:
                        flags[(o["offside"], near["offside"])] += 1
                options.append((len([o for o in got["options"] if o["on"]]), len([o for o in true["options"] if o["on"]]),
                                [o["better"] for o in got["options"][:1]] == [o["better"] for o in true["options"][:1]]))
        for t in np.arange(2, last / FPS - 2, 4):
            a, b = (({k["team"]: k for k in freeze(r, FULL_SIZE, float(t))["teams"]}) for r in (ours, key))
            for team in a.keys() & b.keys():
                if a[team]["gap"]:
                    gaps.append(abs(a[team]["gap"]["metres"] - b[team]["gap"]["metres"]) if b[team]["gap"] else 99.0)
                shape.append((abs(a[team]["width"] - b[team]["width"]), abs(a[team]["depth"] - b[team]["depth"]),
                              abs(a[team]["area"] - b[team]["area"]) / b[team]["area"]))
        print(Path(tracks).name, n, "actions")
    print(dict(asked))
    for kind, counts in table.items():
        total = sum(counts.values())
        sure = {k: v for k, v in counts.items() if k[0] is not None}
        right = sum(v for (a, b), v in sure.items() if a == b)
        print(f"{kind}: {total} clicks answered, a verdict given on {sum(sure.values()) / max(1, total):.1%}, right {right / max(1, sum(sure.values())):.1%}")
        for (a, b), v in sorted(counts.items(), key=lambda c: (str(c[0][0]), -c[1])):
            print(f"    said {a or 'not sure'}, was {b}: {v}")
        big = "opened" if kind == "pass" else "exposed"
        calm = sum(v for (_, b), v in counts.items() if b == "calm")
        print(f"    calm ones called {big}: {counts[(big, 'calm')]} of {calm}")
        print(f"    calm ones called dangerous at all: {sum(v for (a, b), v in counts.items() if b == 'calm' and a in ('opened', 'threat', 'exposed'))}")
        said = sum(v for (a, _), v in counts.items() if a == big)
        print(f"    of {said} called {big}, {counts[(big, big)]} were")
    o = np.array(options, float)
    print(f"options: passes that were on, off by {np.abs(o[:, 0] - o[:, 1]).mean():.2f} on average of {o[:, 1].mean():.1f}; "
          f"whether a better one was on, same answer {o[:, 2].mean():.1%} of {len(o)}")
    print(f"offside: {flags[(True, True)]} of {flags[(True, True)] + flags[(True, False)]} flagged were, "
          f"{flags[(False, True)]} missed, of {sum(flags.values())} teammates")
    print(f"widest space in the back line: off by {np.median(gaps):.1f} m (median), within 3 m {np.mean(np.array(gaps) <= 3):.1%} of {len(gaps)}")
    s = np.array(shape)
    print(f"shape: width off by {np.median(s[:, 0]):.1f} m, depth {np.median(s[:, 1]):.1f} m, area {np.median(s[:, 2]):.1%} (medians)")
    return 0


def _exact(reading: dict) -> str:
    from ml.vision.reading import _call

    return _call(reading["kind"], reading["before"] or 0.0, reading["after"])


if __name__ == "__main__":
    raise SystemExit(main())

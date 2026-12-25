"""Grade moments.py: do our tracks give the same answers as the hand-made ones?

    python -m ml.vision.evaluate_moments --clip TRACKS.csv PITCH_MAP.json CLIP.txt EVENTS.json BALL.npz HALF START \\
        [--clip ...]

The passes are SoccerTrack's annotated ones that went at least 8 m towards the other goal, from the
frame they were played to the next annotated event. The passer and the receiver are the players of
that team nearest the ball at each end. Each pass is explained twice: from our tracks, marked as
roughly as a coach would (0.4 s and 1 m off, 20 draws), and exactly from the hand-drawn boxes. A pass
with nobody of the team near one end is left out. A question counts where both can answer it. "guess" is how often always giving the
commoner answer would be right: an answer worth showing has to beat it.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from ml.vision.evaluate import iou, read_truth
from ml.vision.evaluate_ball import PASS_LABELS, read_ball_track, team_sides, window_events
from ml.vision.moments import MAX_PASS_SECONDS, explain, replay_block
from ml.vision.pitch import PanoramaMap, feet
from ml.vision.stats import FULL_SIZE, Series, own_goal, series_from_rows

FPS = 25.0
FORWARD_M = 8.0
DRAWS, OFF_SECONDS, OFF_M = 20, 0.4, 1.0
NEAR_M = 5.0  # the player a click means is this close to it, as on the screen


def true_series(truth: dict, rows: list[dict], pitch: PanoramaMap, every: int = 5) -> dict[int, Series]:
    """The hand-drawn boxes as tracks. They carry no team, so each player takes the team and role of
    the tracks of ours that cover them most often."""
    ours = defaultdict(list)
    for r in rows:
        ours[int(r["frame"])].append(r)
    says: dict[int, Counter] = defaultdict(Counter)
    for f in sorted(ours)[::5]:
        drawn, found = truth.get(f, []), ours[f]
        if not drawn:
            continue
        overlap = iou(np.array([b for _, b in drawn]),
                      np.array([[float(r[k]) for k in ("x1", "y1", "x2", "y2")] for r in found]))
        for i, j in zip(*linear_sum_assignment(-overlap)):
            if overlap[i, j] >= 0.5:
                says[drawn[i][0]][(int(found[j]["team"]), found[j]["role"])] += 1
    boxes: dict[int, list] = defaultdict(list)
    for f, drawn in truth.items():
        if f % every == 0:
            for who, box in drawn:
                boxes[who].append((f, box))
    out = {}
    for who, seen in boxes.items():
        if not says[who]:
            continue
        (team, role), _ = says[who].most_common(1)[0]
        if role == "official" or team < 0:
            continue
        seen.sort(key=lambda s: s[0])
        out[who] = Series(np.array([f for f, _ in seen]) / FPS, pitch.to_metres(feet(np.array([b for _, b in seen]))),
                          role, team)
    return out


def ends(tracks: dict[int, Series]) -> dict[int, float]:
    """The goal line each team defends. Taken together, because over a few minutes a team camped in
    the other half looks as if it defends that end; a goalkeeper settles it when only one was seen."""
    kept = {s.team for s in tracks.values() if s.role == "keeper"}
    if len(kept) == 1:
        team = kept.pop()
        line = own_goal(tracks, team)
        return {team: line, 1 - team: FULL_SIZE[0] - line}
    mean = {t: np.mean(np.concatenate([s.xy[:, 0] for s in tracks.values() if s.team == t
                                       and (s.role == "keeper" or not kept)])) for t in (0, 1)}
    left = 0 if mean[0] < mean[1] else 1
    return {left: 0.0, 1 - left: FULL_SIZE[0]}


def true_passes(events: list[dict], ball: dict, start: int, sides: dict, goals: dict[int, float]) -> list[dict]:
    """Annotated passes that went forward: team, times in seconds, and where the ball was."""
    events = sorted(events, key=lambda e: e["clip_frame"])
    out = []
    for e, following in zip(events, events[1:]):
        a, b = e["clip_frame"], following["clip_frame"]
        p, q = ball.get(a + start), ball.get(b + start)
        if e["label"] not in PASS_LABELS or e["team"] not in sides or p is None or q is None:
            continue
        if not 0.4 <= (b - a) / FPS <= MAX_PASS_SECONDS:
            continue
        team = sides[e["team"]]
        target = goals[1 - team]
        if abs(p[0] - target) - abs(q[0] - target) >= FORWARD_M:
            out.append({"team": team, "kick": a / FPS, "arrive": b / FPS, "from": p, "to": q})
    return out


def picked(replay: dict, team: int, seconds: float, point) -> int | None:
    """The player of `team` a click at this moment lands on."""
    i = round(seconds / replay["step"])
    seen = []
    for t in replay["tracks"]:
        k = i - t["start"]
        if t["team"] == team and 0 <= k < len(t["xy"]) and t["xy"][k] is not None:
            seen.append((float(np.hypot(t["xy"][k][0] - point[0], t["xy"][k][1] - point[1])), t["track"]))
    return min(seen)[1] if seen and min(seen)[0] <= NEAR_M else None


def ask(replay: dict, team: int, kick: float, arrive: float, start, end) -> dict | None:
    passer, receiver = picked(replay, team, kick, start), picked(replay, team, arrive, end)
    if passer is None or receiver is None or passer == receiver:
        return None
    return explain(replay, passer, receiver, kick, arrive)


def compare(ours: dict, key: dict, passes: list[dict], rng: np.random.Generator) -> dict[str, list]:
    """question -> (our yes, key's yes, how far apart the numbers are), for every pass and draw."""
    out: dict[str, list] = {"pressure": [], "pace": [], "asked": [], "passes": []}
    for p in passes:
        real = ask(key, p["team"], p["kick"], p["arrive"], p["from"], p["to"])
        if real is None:
            continue
        out["passes"].append(1)
        for _ in range(DRAWS):
            kick = max(0.0, p["kick"] + rng.uniform(-OFF_SECONDS, OFF_SECONDS))
            arrive = min(max(kick + 0.2, p["arrive"] + rng.uniform(-OFF_SECONDS, OFF_SECONDS)), kick + MAX_PASS_SECONDS)
            got = ask(ours, p["team"], kick, arrive, np.array(p["from"]) + rng.normal(0, OFF_M, 2),
                      np.array(p["to"]) + rng.normal(0, OFF_M, 2)) or {"pressure": None, "pace": None}
            out["asked"].append((got["pressure"] is not None, got["pace"] is not None))
            if got["pressure"] and real["pressure"]:
                out["pressure"].append((got["pressure"]["free"], real["pressure"]["free"],
                                        abs(got["pressure"]["metres"] - real["pressure"]["metres"])))
            if got["pace"] and real["pace"]:
                gap = [x["pace"]["kmh"] - x["pace"]["defender_kmh"] for x in (got, real)]
                out["pace"].append((got["pace"]["faster"], real["pace"]["faster"], abs(gap[0] - gap[1])))
    return out


def summary(results: dict[str, list]) -> dict:
    out = {"answered": {q: round(float(np.mean([a[k] for a in results["asked"]])), 3)
                        for k, q in enumerate(("pressure", "pace"))}}
    for q in ("pressure", "pace"):
        rows = results[q]
        yes = float(np.mean([r[1] for r in rows]))
        out[q] = {"compared": len(rows), "agree": round(float(np.mean([r[0] == r[1] for r in rows])), 3),
                  "guess": round(max(yes, 1 - yes), 3), "off_median": round(float(np.median([r[2] for r in rows])), 2)}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--clip", nargs=7, action="append", required=True,
                        metavar=("TRACKS", "PITCH_MAP", "TRUTH", "EVENTS", "BALL", "HALF", "START"))
    args = parser.parse_args(argv)
    pooled: dict[str, list] = {"pressure": [], "pace": [], "asked": [], "passes": []}
    for tracks, pitch_map, boxes, events, ball, half, start in args.clip:
        with Path(tracks).open(encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        pitch = PanoramaMap.from_file(Path(pitch_map))
        times = sorted({float(r["seconds"]) for r in rows})
        step = float(np.median(np.diff(times)))
        ours, key = series_from_rows(rows, pitch), true_series(read_truth(boxes), rows, pitch)
        last = max(int(r["frame"]) for r in rows) + 1
        found = window_events(json.loads(Path(events).read_text(encoding="utf-8")), int(half), int(start), last)
        goals = ends(key)
        passes = true_passes(found, read_ball_track(Path(ball)), int(start), team_sides(rows), goals)
        results = compare(replay_block(ours, step, FULL_SIZE), replay_block(key, step, FULL_SIZE), passes,
                          np.random.default_rng(0))
        for q in pooled:
            pooled[q] += results[q]
        print(Path(tracks).name, len(results["passes"]), "of", len(passes), "passes", summary(results) if results["pressure"] and results["pace"] else "")
    print("ALL", len(pooled["passes"]), "passes", json.dumps(summary(pooled)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

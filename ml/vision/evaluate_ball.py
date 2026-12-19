"""Grade ball.py against SoccerTrack v2's annotated ball events.

    python -m ml.vision.evaluate_ball --ball ball.json --tracks tracks.csv \\
        --events MATCH_12_class_events.json --ball-track MATCH_1st_ball.npz --half 1 --start 9000

SoccerTrack's events (`bas/`) give, for every pass, dribble, tackle and so on, the frame of the
half it happens on, the acting team's side and the player. Its ball track (`ball/`) is anchored
at those events, so at an event frame it says where the ball really was. The 4-minute clips
begin 9000 frames (6:00) into a half: 118577 and 132877 the first half, 118578 the second. That
is not documented; it was found by sliding the hand-drawn players along the ball track until
they stand on the ball at event frames (ml/vision/README.md).

Graded:
- the ball: at each event, whether we saw it within 2 frames, and how far off we were;
- possession: at each event, whether the team we say had the ball is the acting team;
- passes: ours against theirs (PASS, HIGH PASS, CROSS), matched one to one within 1 second and
  the same team; precision, recall and F1.
The team sides ("left", "right") are matched to our teams by the goal each team defends.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

PASS_LABELS = {"PASS", "HIGH PASS", "CROSS"}


def window_events(events: dict, half: int, start: int, frames: int) -> list[dict]:
    """Events inside the clip, with their frame counted from the clip's start."""
    out = []
    for a in events["actions"]:
        if not a["gameTime"].startswith(f"{half} "):
            continue
        f = int(a["frame"]) - start
        if 0 <= f < frames:
            out.append({**a, "clip_frame": f})
    return out


def team_sides(rows: list[dict]) -> dict[str, int]:
    """'left' and 'right' to our team numbers: in each frame with at least 3 outfield players of
    each team, the team whose median player stands further left votes 'left'; most votes win.
    An average over the whole clip was fooled on 128057, where stray boxes in one team pulled
    its average across; the frame vote matches the answer key on all 10 SoccerTrack clips."""
    frames: dict[int, dict[int, list[float]]] = {}
    for r in rows:
        team = int(r["team"])
        if team >= 0 and r["role"] == "player":
            frames.setdefault(int(r["frame"]), {}).setdefault(team, []).append((float(r["x1"]) + float(r["x2"])) / 2)
    votes = {0: 0, 1: 0}
    for teams in frames.values():
        if len(teams.get(0, [])) >= 3 and len(teams.get(1, [])) >= 3:
            votes[0 if np.median(teams[0]) < np.median(teams[1]) else 1] += 1
    if not any(votes.values()):
        return {}
    left = max(votes, key=lambda t: votes[t])
    return {"left": left, "right": 1 - left}


def grade(report: dict, rows: list[dict], events: list[dict], ball_track: dict[int, tuple[float, float]],
          start: int, fps: float = 25.0, tolerance_s: float = 1.0) -> dict:
    sides = team_sides(rows)
    ball = {b["frame"]: b for b in report["ball"]}
    seen_frames = np.array(sorted(ball)) if ball else np.zeros(0, int)

    # The ball at each event.
    errors, seen = [], 0
    for e in events:
        if not len(seen_frames):
            break
        k = int(seen_frames[np.argmin(np.abs(seen_frames - e["clip_frame"]))])
        if abs(k - e["clip_frame"]) > 2:
            continue
        seen += 1
        truth = ball_track.get(e["clip_frame"] + start)
        if truth is not None:
            errors.append(float(np.hypot(ball[k]["x_m"] - truth[0], ball[k]["y_m"] - truth[1])))

    # Possession at each event: the touch covering it (or nearest within the tolerance).
    tol = round(tolerance_s * fps)
    touches = report["touches"]
    right_team = judged = 0
    for e in events:
        near = [t for t in touches if t["first_frame"] - tol <= e["clip_frame"] <= t["last_frame"] + tol]
        if not near or e["team"] not in sides:
            continue
        t = min(near, key=lambda t: 0 if t["first_frame"] <= e["clip_frame"] <= t["last_frame"]
                else min(abs(t["first_frame"] - e["clip_frame"]), abs(t["last_frame"] - e["clip_frame"])))
        judged += 1
        right_team += int(t["team"] == sides[e["team"]])

    # Passes, one to one.
    truth_passes = [e for e in events if e["label"] in PASS_LABELS]
    ours = [p for p in report["passes"] if p["complete"]]
    used: set[int] = set()
    hits, timing = 0, []
    for p in sorted(ours, key=lambda p: p["frame"]):
        best, best_dt = None, tol + 1
        for i, e in enumerate(truth_passes):
            dt = abs(p["frame"] - e["clip_frame"])
            if i in used or dt > tol or sides.get(e["team"]) != p["team"]:
                continue
            if dt < best_dt:
                best, best_dt = i, dt
        if best is not None:
            used.add(best)
            hits += 1
            timing.append(best_dt / fps)
    precision = hits / len(ours) if ours else 0.0
    recall = hits / len(truth_passes) if truth_passes else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "events": len(events),
        "ball_seen_at_events": round(seen / len(events), 3) if events else 0.0,
        "ball_error_median_m": round(float(np.median(errors)), 2) if errors else None,
        "possession_judged": judged,
        "possession_team_right": round(right_team / judged, 3) if judged else None,
        "true_passes": len(truth_passes), "our_passes": len(ours), "matched": hits,
        "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
        "timing_error_median_s": round(float(np.median(timing)), 2) if timing else None,
    }


def read_ball_track(path: Path) -> dict[int, tuple[float, float]]:
    """SoccerTrack's ball track in our pitch metres (theirs has its origin at the centre spot)."""
    z = np.load(path)
    return {int(f): (float(x) + 52.5, float(y) + 34.0)
            for f, x, y, s in zip(z["frame"], z["x"], z["y"], z["status"]) if s > 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--ball", required=True, type=Path)
    parser.add_argument("--tracks", required=True, type=Path)
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--ball-track", required=True, type=Path)
    parser.add_argument("--half", type=int, required=True)
    parser.add_argument("--start", type=int, default=9000, help="the clip's first frame in the half")
    args = parser.parse_args(argv)
    report = json.loads(args.ball.read_text(encoding="utf-8"))
    with args.tracks.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    last = max(int(r["frame"]) for r in rows) + 1
    events = window_events(json.loads(args.events.read_text(encoding="utf-8")), args.half, args.start, last)
    for k, v in grade(report, rows, events, read_ball_track(args.ball_track), args.start).items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

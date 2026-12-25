"""Find the match ball, who has it, and the passes, from one fixed camera.

    python -m ml.vision.ball --cache det.npz --tracks tracks.csv --pitch-map keypoints.json \\
        --pitch outline.json --out ball.json

Input is what track.py already made: its detections cache (which keeps the detector's "sports
ball" candidates) and its player tracks. Four steps, each simple enough to check by eye:

1. Candidates. Every ball the detector saw, minus spares (a ball that sits on the same few
   pixels for a long part of the clip is lying beside the pitch) and minus anything on a
   person standing off the pitch (the detector takes an assistant referee's flag for a ball).
2. The path. The match ball is the chain of candidates that scores highest while moving no
   faster than a ball can (40 m/s), allowed to vanish for a while (a ball in a crowd or in the
   air is often missed) and to start again. Solved exactly by dynamic programming over frames.
3. Possession. At each moment the ball is seen, the player whose feet are nearest to it, if
   within `reach` box heights in the picture. Measured in the picture, not in pitch metres,
   because a ball in the air is projected to the wrong place on the pitch.
4. Passes. Possession moving from one player to another of the same team is a pass; moving to
   the other team is a turnover. A player keeps the ball through short gaps when it is not seen.
   With `--sure` (what the match video screen uses) possession is taken as spells of one team
   (team_spells) and only the passes we are fairly sure of are kept (sure_passes).

What it cannot do yet: tell a pass from a dribble that loses the ball, see a pass that goes
out of play, or know who touched the ball when it is never seen near them. Graded against
SoccerTrack's annotated events by evaluate_ball.py; numbers in ml/vision/README.md.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from ml.vision.pitch import PITCH_LENGTH, PITCH_WIDTH, PanoramaMap, PitchMap, feet

MAX_BALL_SPEED = 40.0  # m/s, a hard shot; nothing in the path moves faster


@dataclass(frozen=True)
class BallPoint:
    frame: int
    x_px: float
    y_px: float
    x_m: float
    y_m: float
    score: float


@dataclass(frozen=True)
class Touch:
    """A stretch of possession by one track."""
    track: int
    team: int
    first_frame: int
    last_frame: int


@dataclass(frozen=True)
class Pass:
    from_track: int
    to_track: int
    team: int
    frame: int  # when the passer last had it
    received_frame: int
    complete: bool  # False: the other team got it next (a turnover)
    from_xy: tuple[float, float]
    to_xy: tuple[float, float]


def candidates(cache: dict, frames: list[int]) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Ball candidates per frame (centres in pixels, scores) from track.py's cache."""
    out = {}
    for f in frames:
        boxes = cache.get(f"k{f}", np.zeros((0, 4)))
        scores = cache.get(f"q{f}", np.zeros(0))
        centres = np.stack([(boxes[:, 0] + boxes[:, 2]) / 2, (boxes[:, 1] + boxes[:, 3]) / 2], axis=1)
        out[f] = (centres.reshape(-1, 2), np.asarray(scores, float))
    return out


def drop_spares(cands: dict[int, tuple[np.ndarray, np.ndarray]], cell: float = 8.0,
                share: float = 0.2) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Remove balls that do not move: a spot (cell by cell pixels) holding a candidate in more
    than `share` of all frames."""
    seen: dict[tuple[int, int], set[int]] = defaultdict(set)
    for f, (c, _) in cands.items():
        for x, y in c:
            seen[(int(x // cell), int(y // cell))].add(f)
    total = max(len(cands), 1)
    static = {k for k, fs in seen.items() if len(fs) / total > share}

    def still(x: float, y: float) -> bool:
        gx, gy = int(x // cell), int(y // cell)
        return any((gx + dx, gy + dy) in static for dx in (-1, 0, 1) for dy in (-1, 0, 1))

    out = {}
    for f, (c, s) in cands.items():
        keep = np.array([not still(x, y) for x, y in c], dtype=bool)
        out[f] = (c[keep] if len(c) else c, s[keep] if len(s) else s)
    return out


def drop_bystanders(cands: dict[int, tuple[np.ndarray, np.ndarray]], cache: dict, outline: np.ndarray,
                   pad: float = 0.2) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Remove candidates on a person standing off the pitch: the detector takes an assistant
    referee's flag for a ball. Off the pitch means what it means to the tracker (track.on_pitch
    with the same outline), so it uses the detector's person boxes for the same frame."""
    from ml.vision.track import on_pitch

    out = {}
    for f, (c, s) in cands.items():
        boxes = np.asarray(cache.get(f"b{f}", np.zeros((0, 4))), float).reshape(-1, 4)
        if not len(c) or not len(boxes):
            out[f] = (c, s)
            continue
        keep = np.ones(len(c), dtype=bool)
        for x1, y1, x2, y2 in boxes[~on_pitch(boxes, outline)]:
            w, h = (x2 - x1) * pad, (y2 - y1) * pad
            keep &= ~((c[:, 0] >= x1 - w) & (c[:, 0] <= x2 + w) & (c[:, 1] >= y1 - h) & (c[:, 1] <= y2 + h))
        out[f] = (c[keep], s[keep])
    return out


def drop_on_bodies(cands: dict[int, tuple[np.ndarray, np.ndarray]], cache: dict,
                   body: float = 2 / 3) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Remove candidates on the upper `body` share of any detected person: a ball being played
    is at the feet, while white shirts and heads look like a ball to a small detector. A ball
    passing in front of a body for a few frames is lost there and bridged by ball_path."""
    out = {}
    for f, (c, s) in cands.items():
        boxes = np.asarray(cache.get(f"b{f}", np.zeros((0, 4))), float).reshape(-1, 4)
        if not len(c) or not len(boxes):
            out[f] = (c, s)
            continue
        x, y = c[:, :1], c[:, 1:]
        top = boxes[:, 1] + (boxes[:, 3] - boxes[:, 1]) * body
        hit = (x >= boxes[:, 0]) & (x <= boxes[:, 2]) & (y >= boxes[:, 1]) & (y <= top)
        keep = ~hit.any(axis=1)
        out[f] = (c[keep], s[keep])
    return out


def ball_path(cands: dict[int, tuple[np.ndarray, np.ndarray]], pitch: PitchMap | PanoramaMap, fps: float,
              floor: float = 0.1, per_frame: int = 8, max_gap_s: float = 2.0,
              gap_cost: float = 0.4, restart_cost: float = 3.0, metre_cost: float = 0.05,
              margin: float = 3.0) -> list[BallPoint]:
    """The best chain of candidates: each one earns log(score / floor), each frame skipped costs
    `gap_cost`, each metre moved `metre_cost`, starting a new chain `restart_cost`. Links faster
    than MAX_BALL_SPEED or longer than `max_gap_s` are not allowed."""
    frames = sorted(cands)
    nodes: list[tuple[int, np.ndarray, np.ndarray, float]] = []  # frame index, px, m, reward
    by_frame: list[list[int]] = []
    for t, f in enumerate(frames):
        c, s = cands[f]
        order = np.argsort(-s)[:per_frame]
        c, s = c[order], s[order]
        metres = pitch.to_metres(c) if len(c) else np.zeros((0, 2))
        on = ((metres[:, 0] > -margin) & (metres[:, 0] < PITCH_LENGTH + margin)
              & (metres[:, 1] > -margin) & (metres[:, 1] < PITCH_WIDTH + margin)) if len(c) else np.zeros(0, bool)
        ids = []
        for k in np.where(on & (s > floor))[0]:
            ids.append(len(nodes))
            nodes.append((t, c[k], metres[k], float(np.log(s[k] / floor))))
        by_frame.append(ids)
    if not nodes:
        return []
    step = (frames[1] - frames[0]) / fps if len(frames) > 1 else 1.0 / fps
    max_gap = max(1, round(max_gap_s / step))
    best = np.full(len(nodes), -np.inf)
    back = np.full(len(nodes), -1)
    best_before = np.zeros(len(frames) + 1)  # best chain ending before frame t (0: nothing yet)
    best_node_before = np.full(len(frames) + 1, -1)
    for t in range(len(frames)):
        best_before[t + 1], best_node_before[t + 1] = best_before[t], best_node_before[t]
        for j in by_frame[t]:
            _, _, mj, rj = nodes[j]
            score, prev = best_before[t] - restart_cost, int(best_node_before[t])
            if best_before[t] - restart_cost < -restart_cost:  # nothing worth keeping before
                score, prev = -restart_cost, -1
            for dt in range(1, max_gap + 1):
                if t - dt < 0:
                    break
                for i in by_frame[t - dt]:
                    if not np.isfinite(best[i]):
                        continue
                    dist = float(np.linalg.norm(nodes[i][2] - mj))
                    if dist > MAX_BALL_SPEED * dt * step + 1.0:
                        continue
                    cand = best[i] - gap_cost * (dt - 1) - metre_cost * dist
                    if cand > score:
                        score, prev = cand, i
            best[j] = score + rj
            back[j] = prev
            if best[j] > best_before[t + 1]:
                best_before[t + 1], best_node_before[t + 1] = best[j], j
    path = []
    j = int(best_node_before[len(frames)])
    while j >= 0:
        t, px, m, r = nodes[j]
        path.append(BallPoint(frames[t], float(px[0]), float(px[1]), float(m[0]), float(m[1]),
                              float(np.exp(r) * floor)))
        j = int(back[j])
    return path[::-1]


def possession(ball: list[BallPoint], players: dict[int, list[dict]], reach: float = 0.6) -> list[tuple[int, int, int]]:
    """(frame, track, team) for each ball point near a player's feet, in box heights. The ball
    may be searched more often than the players; each ball point uses the nearest frame with
    players, if it is at most 2 frames away."""
    out = []
    tracked = np.array(sorted(players)) if players else np.zeros(0, int)
    for b in ball:
        if not len(tracked):
            break
        near = int(tracked[np.argmin(np.abs(tracked - b.frame))])
        if abs(near - b.frame) > 2:
            continue
        rows = [r for r in players[near] if r["role"] != "official" and int(r["team"]) >= 0]
        if not rows:
            continue
        boxes = np.array([[float(r[k]) for k in ("x1", "y1", "x2", "y2")] for r in rows])
        f = feet(boxes)
        height = boxes[:, 3] - boxes[:, 1]
        d = np.linalg.norm(f - [b.x_px, b.y_px], axis=1) / np.maximum(height, 1.0)
        k = int(np.argmin(d))
        if d[k] <= reach:
            out.append((b.frame, int(rows[k]["track"]), int(rows[k]["team"])))
    return out


def touches(owned: list[tuple[int, int, int]], fps: float, hold_s: float = 3.0) -> list[Touch]:
    """Join possession moments of one track into stretches, through gaps up to `hold_s`."""
    out: list[Touch] = []
    for frame, track, team in owned:
        last = out[-1] if out else None
        if last and last.track == track and (frame - last.last_frame) / fps <= hold_s:
            out[-1] = Touch(track, team, last.first_frame, frame)
        else:
            out.append(Touch(track, team, frame, frame))
    return out


def passes(stretches: list[Touch], ball: list[BallPoint], fps: float, max_flight_s: float = 4.0) -> list[Pass]:
    """A change of possessor within `max_flight_s`: a pass within a team, else a turnover."""
    where = {b.frame: (round(b.x_m, 1), round(b.y_m, 1)) for b in ball}
    out = []
    for a, b in zip(stretches, stretches[1:]):
        if a.track == b.track or (b.first_frame - a.last_frame) / fps > max_flight_s:
            continue
        out.append(Pass(a.track, b.track, a.team, a.last_frame, b.first_frame, a.team == b.team,
                        where.get(a.last_frame, (0.0, 0.0)), where.get(b.first_frame, (0.0, 0.0))))
    return out


def team_spells(ball: list[BallPoint], players: dict[int, list[dict]], reach: float = 0.6,
                switch_cost: float = 8.0, dead_s: float = 6.0) -> list[tuple[int, int, int]]:
    """Possession as spells of one team: like possession(), but the team in possession may only
    change when the nearest-player evidence says so for a while. Between gaps longer than
    `dead_s` (the ball out of play or lost) the team at each moment is chosen by dynamic
    programming, a change of team costing `switch_cost` disagreeing moments. A moment whose
    nearest player is on the other team is dropped, so a defender standing close to the ball
    carrier for an instant does not make a turnover and a pass."""
    owned = possession(ball, players, reach=reach)
    out: list[tuple[int, int, int]] = []
    runs: list[list[tuple[int, int, int]]] = []
    for o in owned:
        if runs and (o[0] - runs[-1][-1][0]) / 25.0 <= dead_s:
            runs[-1].append(o)
        else:
            runs.append([o])
    for run_ in runs:
        teams = [o[2] for o in run_]
        cost = np.zeros((len(teams), 2))
        back = np.zeros((len(teams), 2), dtype=int)
        cost[0] = [teams[0] != 0, teams[0] != 1]
        for i in range(1, len(teams)):
            for s in (0, 1):
                stay, switch = cost[i - 1, s], cost[i - 1, 1 - s] + switch_cost
                cost[i, s] = min(stay, switch) + (teams[i] != s)
                back[i, s] = s if stay <= switch else 1 - s
        state = int(np.argmin(cost[-1]))
        path = [state]
        for i in range(len(teams) - 1, 0, -1):
            state = int(back[i, state])
            path.append(state)
        out += [o for o, team in zip(run_, reversed(path)) if o[2] == team]
    return out


def sure_passes(found: list[Pass], stretches: list[Touch], owned: list[tuple[int, int, int]],
                min_receiver_moments: int = 2, min_metres: float = 5.0,
                flight_s: tuple[float, float] = (0.6, 2.0), fps: float = 25.0) -> list[Pass]:
    """Only the passes we are fairly sure of: completed within a team, the receiver had the ball
    for at least `min_receiver_moments` moments, the ball moved at least `min_metres`, and it
    took between `flight_s` seconds (shorter is two players near the ball trading the label,
    longer is a loose ball). Chosen on training clips only; on clips nothing was tuned on, about
    two in three shown are real and about a third of real passes are shown
    (ml/vision/README.md)."""
    moments: dict[tuple[int, int], int] = {}
    for t in stretches:
        moments[(t.track, t.first_frame)] = sum(1 for o in owned if o[1] == t.track and t.first_frame <= o[0] <= t.last_frame)
    starts = {t.first_frame: t for t in stretches}
    out = []
    for p in found:
        receiver = starts.get(p.received_frame)
        flight = (p.received_frame - p.frame) / fps
        metres = float(np.hypot(p.from_xy[0] - p.to_xy[0], p.from_xy[1] - p.to_xy[1]))
        if (p.complete and receiver is not None and moments[(receiver.track, receiver.first_frame)] >= min_receiver_moments
                and metres >= min_metres and flight_s[0] <= flight <= flight_s[1]):
            out.append(p)
    return out


def run(cache_path: Path, tracks_path: Path, pitch_path: Path, outline_path: Path, fps: float = 25.0,
        floor: float = 0.1, sure: bool = False) -> dict:
    cache = dict(np.load(cache_path))
    with tracks_path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    players: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        players[int(r["frame"])].append(r)
    frames = sorted(int(k[1:]) for k in cache if k.startswith("b"))
    pitch = PanoramaMap.from_file(pitch_path)
    outline = np.array(json.loads(outline_path.read_text(encoding="utf-8")), dtype=float)
    cands = drop_on_bodies(drop_bystanders(drop_spares(candidates(cache, frames)), cache, outline), cache)
    ball = ball_path(cands, pitch, fps, floor=floor)
    if sure:
        owned = team_spells(ball, players)
        stretches = touches(owned, fps)
        found = sure_passes(passes(stretches, ball, fps), stretches, owned, fps=fps)
    else:
        stretches = touches(possession(ball, players), fps)
        found = passes(stretches, ball, fps)
    return {"frames": len(frames), "ball_seen": len(ball), "sure_passes_only": sure,
            "ball": [asdict(b) for b in ball], "touches": [asdict(t) for t in stretches],
            "passes": [asdict(p) for p in found]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", required=True, type=Path, help="track.py's detections cache (.npz)")
    parser.add_argument("--tracks", required=True, type=Path)
    parser.add_argument("--pitch-map", required=True, type=Path)
    parser.add_argument("--pitch", required=True, type=Path, help="the pitch outline track.py used (JSON)")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--floor", type=float, default=0.1,
                        help="weakest candidate worth following: 0.1 for YOLOX, 0.3 for ballnet.py")
    parser.add_argument("--sure", action="store_true",
                        help="team spells and only the passes we are sure of (what the screen shows)")
    args = parser.parse_args(argv)
    out = run(args.cache, args.tracks, args.pitch_map, args.pitch, floor=args.floor, sure=args.sure)
    args.out.write_text(json.dumps(out), encoding="utf-8")
    done = sum(p["complete"] for p in out["passes"])
    print(f"ball seen in {out['ball_seen']} of {out['frames']} frames, {len(out['touches'])} touches, "
          f"{done} passes, {len(out['passes']) - done} turnovers")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

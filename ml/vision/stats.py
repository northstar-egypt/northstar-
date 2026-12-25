"""Physical and team-shape stats from player tracks in pitch metres.

    python -m ml.vision.stats --tracks tracks.csv --pitch-map keypoints.json --out stats.json

Input is track.py's CSV (one row per track and searched frame) and a calibration (pitch.py).
Positions are where the player stands (bottom centre of the box), in metres, smoothed over
`smooth_seconds` with a centred moving average: box jitter of a few pixels is half a metre at
the far side, and summed over a match it would add kilometres that nobody ran.

Per player track: minutes seen, distance, metres per minute, top speed, sprints (runs of at
least 1 s above 7 m/s, 25.2 km/h) and a heatmap (5 m cells). Per team and searched frame:
width (spread across the pitch), depth (spread along it), compactness (mean distance to the
team's centre), centre, and defensive-line height (metres from the team's own goal line to its
deepest outfield player). Keepers are left out of shape; officials are left out of everything.
Distances are measured at the searched frame rate (5 a second by default); see the README for
how much that loses against 25.

With `--ball` (ball.py's output) the report also gets a `ball` block for the screen: the ball's
path, each team's share of the moments the ball was at a player's feet, and the passes. With
`--ball-events` it is graded against the clip's annotated events (evaluate_ball.py), so the
screen can say how far to trust it.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ml.vision.moments import replay_block
from ml.vision.pitch import PITCH_LENGTH, PITCH_WIDTH, CameraMap, PanoramaMap, PitchMap, feet, picture_grid

SPRINT_SPEED = 7.0  # m/s
SPRINT_SECONDS = 1.0
CELL = 5.0  # heatmap cell, metres


@dataclass
class Series:
    """One track's positions over time: seconds (n), metres (n by 2), with its role and team."""

    seconds: np.ndarray
    xy: np.ndarray
    role: str = "player"
    team: int = -1


@dataclass
class PlayerStats:
    track: int
    role: str
    team: int
    minutes: float
    distance_m: float
    metres_per_minute: float
    top_speed_ms: float
    sprints: int


def series_from_rows(rows: Iterable[dict], pitch: PitchMap | CameraMap | PanoramaMap) -> dict[int, Series]:
    """track.py rows -> one Series per track (officials dropped), in pitch metres."""
    grouped: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("role", "player") != "official":
            grouped[int(r["track"])].append(r)
    out = {}
    for track, rs in grouped.items():
        rs.sort(key=lambda r: float(r["seconds"]))
        boxes = np.array([[float(r[k]) for k in ("x1", "y1", "x2", "y2")] for r in rs])
        out[track] = Series(np.array([float(r["seconds"]) for r in rs]), pitch.to_metres(feet(boxes)),
                            rs[0].get("role", "player"), int(rs[0].get("team", -1)))
    return out


def _segments(seconds: np.ndarray, gap: float) -> list[slice]:
    """Runs of samples with no hole longer than `gap` seconds."""
    if not len(seconds):
        return []
    cuts = np.flatnonzero(np.diff(seconds) > gap) + 1
    edges = [0, *cuts.tolist(), len(seconds)]
    return [slice(a, b) for a, b in zip(edges, edges[1:])]


def _smooth(xy: np.ndarray, window: int) -> np.ndarray:
    """Centred moving average; near the ends the window shrinks evenly on both sides, so a
    steady run keeps its full length (padding the ends would make the player stand still)."""
    n = len(xy)
    if window <= 1 or n < 3:
        return xy
    half = np.minimum(np.minimum(np.arange(n), np.arange(n)[::-1]), window // 2)
    cum = np.vstack([np.zeros((1, 2)), np.cumsum(xy, axis=0)])
    idx = np.arange(n)
    return (cum[idx + half + 1] - cum[idx - half]) / (2 * half + 1)[:, None]


def player_stats(track: int, s: Series, step: float, smooth_seconds: float = 2.0) -> PlayerStats:
    """`step` is the time between searched frames (0.2 s at 5 frames a second)."""
    distance, top, sprints, seen = 0.0, 0.0, 0, 0.0
    window = max(1, round(smooth_seconds / step)) | 1
    for seg in _segments(s.seconds, gap=1.5 * step):
        t, xy = s.seconds[seg], _smooth(s.xy[seg], window)
        if len(t) < 2:
            continue
        steps = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        speed = steps / np.diff(t)
        distance += float(steps.sum())
        seen += float(t[-1] - t[0])
        # Speeds only where the full window was averaged: the ends of a piece are barely
        # smoothed, and one jittery step there would be the top speed.
        inner = speed[window // 2:len(speed) - window // 2]
        if not len(inner):
            continue
        top = max(top, float(inner.max()))
        fast = inner >= SPRINT_SPEED
        run = 0
        for f in [*fast.tolist(), False]:
            if f:
                run += 1
            else:
                sprints += int(run * step >= SPRINT_SECONDS)
                run = 0
    minutes = seen / 60.0
    return PlayerStats(track, s.role, s.team, round(minutes, 2), round(distance, 1),
                       round(distance / minutes, 1) if minutes else 0.0, round(top, 2), sprints)


FULL_SIZE = (PITCH_LENGTH, PITCH_WIDTH)


def heatmap(s: Series, size: tuple[float, float] = FULL_SIZE) -> np.ndarray:
    """Samples per 5 m cell (rows across the pitch, columns along it)."""
    length, width = size
    bins = [np.arange(0, width + CELL, CELL), np.arange(0, length + CELL, CELL)]
    grid, _, _ = np.histogram2d(np.clip(s.xy[:, 1], 0, width), np.clip(s.xy[:, 0], 0, length), bins=bins)
    return grid


def own_goal(tracks: dict[int, Series], team: int, length: float = PITCH_LENGTH) -> float:
    """x of the goal line a team defends: its keeper's end if seen, else the end its players
    stand nearer on average."""
    keepers = [s for s in tracks.values() if s.role == "keeper" and s.team == team]
    pool = keepers or [s for s in tracks.values() if s.team == team]
    if not pool:
        return 0.0
    mean_x = float(np.mean(np.concatenate([s.xy[:, 0] for s in pool])))
    return 0.0 if mean_x < length / 2 else length


def team_shape(positions: np.ndarray, goal_x: float) -> dict[str, float]:
    """Shape of one team's outfield players in one frame (positions n by 2, metres)."""
    if len(positions) < 2:
        return {}
    centre = positions.mean(axis=0)
    return {
        "width": float(np.ptp(positions[:, 1])),
        "depth": float(np.ptp(positions[:, 0])),
        "compactness": float(np.linalg.norm(positions - centre, axis=1).mean()),
        "centre_x": float(centre[0]),
        "centre_y": float(centre[1]),
        "line_height": float(np.min(np.abs(positions[:, 0] - goal_x))),
    }


def shapes_by_frame(tracks: dict[int, Series], smooth_seconds: float = 2.0,
                    step: float = 0.2, length: float = PITCH_LENGTH) -> dict[int, dict[float, dict[str, float]]]:
    """team -> seconds -> team_shape, outfield players only, from smoothed positions."""
    window = max(1, round(smooth_seconds / step)) | 1
    at: dict[tuple[int, float], list[np.ndarray]] = defaultdict(list)
    for s in tracks.values():
        if s.role != "player" or s.team < 0:
            continue
        for seg in _segments(s.seconds, gap=1.5 * step):
            for t, p in zip(s.seconds[seg], _smooth(s.xy[seg], window)):
                at[(s.team, round(float(t), 2))].append(p)
    goals = {team: own_goal(tracks, team, length) for team in {s.team for s in tracks.values() if s.team >= 0}}
    out: dict[int, dict[float, dict[str, float]]] = defaultdict(dict)
    for (team, t), ps in sorted(at.items()):
        shape = team_shape(np.array(ps), goals[team])
        if shape:
            out[team][t] = shape
    return out


SHAPE_KEYS = ("width", "depth", "compactness", "line_height")


def report(tracks: dict[int, Series], step: float, min_seconds: float = 30.0,
           size: tuple[float, float] = FULL_SIZE) -> dict:
    """Everything the match video screen shows, as plain JSON (data/pipelines/video loads it).

    players: tracks seen at least `min_seconds` (shorter ones are fragments of a player whose
    track broke; they still count in team shape), each with its numbers (the sport module's
    video_player schema), mean position and heatmap. teams: mean shape (video_team schema), the
    goal line it defends, shape once a second, and a heatmap of its outfield players.
    replay: every tracked player over time, for the pitch replay and moments.py.
    Positions are pitch metres, x along and y across, on a pitch of `size` (105 by 68).
    """
    players = []
    for track, s in sorted(tracks.items()):
        if s.team < 0 or len(s.seconds) * step < min_seconds:
            continue
        stats = player_stats(track, s, step)
        players.append({
            "track": track, "team": s.team, "role": s.role,
            "metrics": {"minutes": stats.minutes, "distance_m": stats.distance_m,
                        "metres_per_minute": stats.metres_per_minute,
                        "top_speed_ms": stats.top_speed_ms, "sprints": stats.sprints},
            "mean_xy": [round(float(v), 1) for v in s.xy.mean(axis=0)],
            "heatmap": heatmap(s, size).astype(int).tolist(),
        })
    shapes = shapes_by_frame(tracks, step=step, length=size[0])
    teams = []
    for team in sorted(shapes):
        frames = shapes[team]
        grid = sum((heatmap(s, size) for s in tracks.values() if s.team == team and s.role == "player"),
                   start=np.zeros_like(heatmap(next(iter(tracks.values())), size)))
        timeline = [{"t": t, **{k: round(f[k], 1) for k in (*SHAPE_KEYS, "centre_x", "centre_y")}}
                    for t, f in frames.items() if abs(t - round(t)) < 1e-6]
        teams.append({
            "team": team,
            "own_goal_x": own_goal(tracks, team, size[0]),
            "metrics": {k: round(float(np.mean([f[k] for f in frames.values()])), 1) for k in SHAPE_KEYS},
            "timeline": timeline,
            "heatmap": grid.astype(int).tolist(),
        })
    return {"pitch": {"length": size[0], "width": size[1], "cell": CELL},
            "step_seconds": step, "players": players, "teams": teams,
            "replay": replay_block(tracks, step, size)}


def ball_block(found: dict, model: str, fps: float = 25.0) -> dict:
    """ball.py's output, cut down to what the match video screen draws. Times are seconds from
    the clip's start; positions are pitch metres. Possession share counts the time each team's
    players had the ball at their feet (a touch lasts from first to last moment, plus one frame
    step), out of the time anyone had it."""
    frames = sorted(b["frame"] for b in found["ball"])
    step = float(np.median(np.diff(frames))) / fps if len(frames) > 1 else 0.2
    held: dict[int, float] = defaultdict(float)
    for t in found["touches"]:
        if t["team"] >= 0:
            held[t["team"]] += (t["last_frame"] - t["first_frame"]) / fps + step
    total = sum(held.values())
    return {
        "model": model,
        "sure_passes_only": bool(found.get("sure_passes_only", False)),
        "searched_frames": found["frames"],
        "seen_frames": found["ball_seen"],
        "path": [[round(b["frame"] / fps, 2), round(b["x_m"], 1), round(b["y_m"], 1)] for b in found["ball"]],
        "possession": [{"team": k, "share": round(v / total, 3)} for k, v in sorted(held.items())] if total else [],
        "passes": [{"t": round(p["frame"] / fps, 2), "team": p["team"], "complete": p["complete"],
                    "from_xy": list(p["from_xy"]), "to_xy": list(p["to_xy"])}
                   for p in found["passes"] if p["team"] >= 0],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tracks", required=True, type=Path)
    parser.add_argument("--pitch-map", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--pitch-size", default=None,
                        help="LENGTHxWIDTH in metres, when the pitch is not 105x68")
    parser.add_argument("--few-marks", action="store_true",
                        help="the points are a coach's few clicks: fit an ordinary camera (pitch.CameraMap) "
                             "and add how far it misses them to the report")
    parser.add_argument("--frame-size", default=None,
                        help="WIDTHxHEIGHT of the video in pixels: lets the screen draw on the video")
    parser.add_argument("--truth", type=Path, default=None,
                        help="hand-drawn boxes (MOT) for this clip: adds the measured accuracy")
    parser.add_argument("--ball", type=Path, default=None, help="ball.py's output for the same tracks")
    parser.add_argument("--ball-model", default="", help="which ball detector made it, shown on the screen")
    parser.add_argument("--ball-events", type=Path, default=None,
                        help="SoccerTrack's annotated events for this match: grades the ball block")
    parser.add_argument("--ball-track", type=Path, default=None, help="SoccerTrack's ball track for this half")
    parser.add_argument("--half", type=int, default=1)
    parser.add_argument("--start", type=int, default=9000, help="the clip's first frame in the half")
    args = parser.parse_args(argv)
    with args.tracks.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    times = sorted({float(r["seconds"]) for r in rows})
    step = float(np.median(np.diff(times))) if len(times) > 1 else 0.2
    pitch = (CameraMap if args.few_marks else PanoramaMap).from_file(args.pitch_map)
    length, width = (float(v) for v in args.pitch_size.split("x")) if args.pitch_size else FULL_SIZE
    out = report(series_from_rows(rows, pitch), step, size=(length, width))
    if args.frame_size:
        frame = tuple(int(v) for v in args.frame_size.split("x"))
        out["view"] = picture_grid(pitch, frame, (length, width))
    if isinstance(pitch, CameraMap):
        out["pitch"]["map_error_m"] = round(pitch.error_m, 2)
    if args.truth:
        from ml.vision.evaluate import evaluate, read_tracks, read_truth
        from ml.vision.evaluate_stats import grade

        truth = read_truth(str(args.truth))
        seen = sorted({int(r["frame"]) for r in rows})
        gap = min(b - a for a, b in zip(seen, seen[1:]))
        tracking = evaluate(truth, read_tracks(str(args.tracks)), list(range(seen[0], seen[-1] + 1, gap)))
        stats = grade(truth, rows, pitch)
        out["accuracy"] = {
            "graded_against": "hand-drawn boxes for every player in every frame",
            "recall": round(tracking["recall"], 3), "precision": round(tracking["precision"], 3),
            "mota": round(tracking["mota"], 3), "idf1": round(tracking["idf1"], 3),
            "distance_error_median": round(stats["distance_error_median"], 3),
            "top_speed_error_median_ms": round(stats["top_speed_error_median_ms"], 2),
            "line_height_error_median_m": round(stats["line_height_error_median_m"], 2),
        }
    if args.ball:
        found = json.loads(args.ball.read_text(encoding="utf-8"))
        out["ball"] = ball_block(found, args.ball_model)
        if args.ball_events and args.ball_track:
            from ml.vision.evaluate_ball import grade as grade_ball
            from ml.vision.evaluate_ball import read_ball_track, window_events

            last = max(int(r["frame"]) for r in rows) + 1
            events = window_events(json.loads(args.ball_events.read_text(encoding="utf-8")), args.half, args.start, last)
            g = grade_ball(found, rows, events, read_ball_track(args.ball_track), args.start)
            out["ball"]["accuracy"] = {
                "graded_against": "the events annotated for this match (passes, dribbles, tackles and so on)",
                **{k: g[k] for k in ("events", "ball_seen_at_events", "ball_error_median_m", "possession_team_right",
                                     "true_passes", "our_passes", "matched", "precision", "recall")},
            }
    args.out.write_text(json.dumps(out), encoding="utf-8")
    print({t["team"]: t["metrics"] for t in out["teams"]}, len(out["players"]), "players")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

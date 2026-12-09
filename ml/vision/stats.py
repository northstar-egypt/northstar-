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
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from ml.vision.pitch import PITCH_LENGTH, PITCH_WIDTH, PitchMap, feet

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


def series_from_rows(rows: Iterable[dict], pitch: PitchMap) -> dict[int, Series]:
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


def heatmap(s: Series) -> np.ndarray:
    """Samples per 5 m cell (rows across the pitch, columns along it)."""
    bins = [np.arange(0, PITCH_WIDTH + CELL, CELL), np.arange(0, PITCH_LENGTH + CELL, CELL)]
    grid, _, _ = np.histogram2d(np.clip(s.xy[:, 1], 0, PITCH_WIDTH), np.clip(s.xy[:, 0], 0, PITCH_LENGTH), bins=bins)
    return grid


def own_goal(tracks: dict[int, Series], team: int) -> float:
    """x of the goal line a team defends: its keeper's end if seen, else the end its players
    stand nearer on average."""
    keepers = [s for s in tracks.values() if s.role == "keeper" and s.team == team]
    pool = keepers or [s for s in tracks.values() if s.team == team]
    if not pool:
        return 0.0
    mean_x = float(np.mean(np.concatenate([s.xy[:, 0] for s in pool])))
    return 0.0 if mean_x < PITCH_LENGTH / 2 else PITCH_LENGTH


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
                    step: float = 0.2) -> dict[int, dict[float, dict[str, float]]]:
    """team -> seconds -> team_shape, outfield players only, from smoothed positions."""
    window = max(1, round(smooth_seconds / step)) | 1
    at: dict[tuple[int, float], list[np.ndarray]] = defaultdict(list)
    for s in tracks.values():
        if s.role != "player" or s.team < 0:
            continue
        for seg in _segments(s.seconds, gap=1.5 * step):
            for t, p in zip(s.seconds[seg], _smooth(s.xy[seg], window)):
                at[(s.team, round(float(t), 2))].append(p)
    goals = {team: own_goal(tracks, team) for team in {s.team for s in tracks.values() if s.team >= 0}}
    out: dict[int, dict[float, dict[str, float]]] = defaultdict(dict)
    for (team, t), ps in sorted(at.items()):
        shape = team_shape(np.array(ps), goals[team])
        if shape:
            out[team][t] = shape
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tracks", required=True, type=Path)
    parser.add_argument("--pitch-map", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    with args.tracks.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    times = sorted({float(r["seconds"]) for r in rows})
    step = float(np.median(np.diff(times))) if len(times) > 1 else 0.2
    tracks = series_from_rows(rows, PitchMap.from_file(args.pitch_map))
    players = [asdict(player_stats(t, s, step)) for t, s in sorted(tracks.items())]
    shapes = shapes_by_frame(tracks, step=step)
    summary = {team: {k: round(float(np.mean([f[k] for f in frames.values()])), 1)
                      for k in ("width", "depth", "compactness", "line_height")}
               for team, frames in shapes.items()}
    args.out.write_text(json.dumps({"players": players, "team_shape_mean": summary}, indent=1), encoding="utf-8")
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

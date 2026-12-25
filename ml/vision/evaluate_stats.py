"""Grade stats.py against the same stats computed from hand-drawn boxes.

    python -m ml.vision.evaluate_stats --truth CLIP.txt --tracks tracks.csv --pitch-map keypoints.json

Both sides go through the same pitch map, smoothing and frame rate, so what is measured is
what detection and tracking cost, not the pitch map (graded on its own, see pitch.py).

- Per labelled player, positions from whichever of our boxes was paired with them in each
  frame (IoU at least 0.5): the error that detection and box placement cause. Distance error is
  relative, top speed error in m/s.
- Per our track (seen at least 30 s), against the labelled player it was paired with most, over
  the same frames: the error a user sees, identity mistakes included.
- Team shape per frame (width, depth, compactness, defensive-line height), our teams against the
  labelled players grouped by the team our tracks gave them (the labels carry no teams).
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from collections.abc import Sequence

import numpy as np
from scipy.optimize import linear_sum_assignment

from ml.vision.evaluate import iou, read_truth
from ml.vision.pitch import PanoramaMap, PitchMap, feet
from ml.vision.stats import Series, player_stats, shapes_by_frame


def _pairs(truth: list, ours: list[dict]) -> list[tuple[int, int]]:
    if not truth or not ours:
        return []
    t = np.array([b for _, b in truth])
    o = np.array([[float(r[k]) for k in ("x1", "y1", "x2", "y2")] for r in ours])
    m = iou(t, o)
    rows, cols = linear_sum_assignment(-m)
    return [(r, c) for r, c in zip(rows, cols) if m[r, c] >= 0.5]


def grade(truth: dict, rows: list[dict], pitch: PitchMap | PanoramaMap, fps_native: float = 25.0) -> dict:
    rows = [r for r in rows if r.get("role", "player") != "official"]
    by_frame: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        by_frame[int(r["frame"])].append(r)
    seen = sorted(by_frame)
    step_frames = min(b - a for a, b in zip(seen, seen[1:]))
    frames = list(range(seen[0], seen[-1] + 1, step_frames))
    step = step_frames / fps_native

    true_xy: dict[int, list] = defaultdict(list)  # player -> (t, x, y)
    paired_xy: dict[int, list] = defaultdict(list)  # player -> our paired box, (t, x, y)
    track_player: dict[int, Counter] = defaultdict(Counter)
    player_team: dict[int, Counter] = defaultdict(Counter)
    player_role: dict[int, Counter] = defaultdict(Counter)
    for f in frames:
        t = truth.get(f, [])
        if not t:
            continue
        xy = pitch.to_metres(feet(np.array([b for _, b in t])))
        for (pid, _), p in zip(t, xy):
            true_xy[pid].append((f / fps_native, *p))
        ours = by_frame.get(f, [])
        pairs = _pairs(t, ours)
        if pairs:
            mine = pitch.to_metres(feet(np.array([[float(ours[c][k]) for k in ("x1", "y1", "x2", "y2")]
                                                  for _, c in pairs])))
            for (r, c), p in zip(pairs, mine):
                pid = t[r][0]
                paired_xy[pid].append((f / fps_native, *p))
                track_player[int(ours[c]["track"])][pid] += 1
                player_team[pid][int(ours[c]["team"])] += 1
                player_role[pid][ours[c]["role"]] += 1

    def series(points: list, role: str = "player", team: int = -1) -> Series:
        a = np.array(points)
        return Series(a[:, 0], a[:, 1:3], role, team)

    team_of = {p: c.most_common(1)[0][0] for p, c in player_team.items()}
    role_of = {p: c.most_common(1)[0][0] for p, c in player_role.items()}
    truth_series = {p: series(v, role_of.get(p, "player"), team_of.get(p, -1)) for p, v in true_xy.items()}

    dist_err, speed_err, true_mpm = [], [], []
    for p, pts in paired_xy.items():
        if len(pts) < 10:
            continue
        mine = player_stats(p, series(pts), step)
        # the truth over the same frames as ours, so a missed stretch is not counted as error
        times = {round(t, 3) for t, _, _ in pts}
        same = [q for q in true_xy[p] if round(q[0], 3) in times]
        ref = player_stats(p, series(same), step)
        if ref.distance_m > 0:
            dist_err.append(abs(mine.distance_m - ref.distance_m) / ref.distance_m)
            speed_err.append(abs(mine.top_speed_ms - ref.top_speed_ms))
        true_mpm.append(player_stats(p, truth_series[p], step).metres_per_minute)

    track_err = []
    ours_by_track: dict[int, list] = defaultdict(list)
    for r in rows:
        ours_by_track[int(r["track"])].append(r)
    for track, rs in ours_by_track.items():
        if track not in track_player or len(rs) * step < 30:
            continue
        pid = track_player[track].most_common(1)[0][0]
        rs.sort(key=lambda r: int(r["frame"]))
        xy = pitch.to_metres(feet(np.array([[float(r[k]) for k in ("x1", "y1", "x2", "y2")] for r in rs])))
        mine = player_stats(track, Series(np.array([int(r["frame"]) / fps_native for r in rs]), xy), step)
        times = {round(int(r["frame"]) / fps_native, 3) for r in rs}
        same = [q for q in true_xy[pid] if round(q[0], 3) in times]
        if len(same) >= 10:
            ref = player_stats(pid, series(same), step)
            if ref.distance_m > 0:
                track_err.append(abs(mine.distance_m - ref.distance_m) / ref.distance_m)

    mine_series = {}
    for track, rs in ours_by_track.items():
        xy = pitch.to_metres(feet(np.array([[float(r[k]) for k in ("x1", "y1", "x2", "y2")] for r in rs])))
        mine_series[track] = Series(np.array([int(r["frame"]) / fps_native for r in rs]), xy,
                                    rs[0].get("role", "player"), int(rs[0].get("team", -1)))
    ours_shape = shapes_by_frame(mine_series, step=step)
    true_shape = shapes_by_frame(truth_series, step=step)
    shape_err: dict[str, list[float]] = defaultdict(list)
    for team, frames_ in true_shape.items():
        for t, ref in frames_.items():
            got = ours_shape.get(team, {}).get(t)
            if got:
                for k in ("width", "depth", "compactness", "line_height"):
                    shape_err[k].append(abs(got[k] - ref[k]))

    def med(v: list[float]) -> float:
        return float(np.median(v)) if v else float("nan")

    return {
        "players_graded": len(dist_err),
        "true_metres_per_minute_median": med(true_mpm),
        "distance_error_median": med(dist_err),
        "distance_error_p90": float(np.percentile(dist_err, 90)) if dist_err else float("nan"),
        "top_speed_error_median_ms": med(speed_err),
        "tracks_graded": len(track_err),
        "track_distance_error_median": med(track_err),
        **{f"{k}_error_median_m": med(v) for k, v in shape_err.items()},
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--truth", required=True)
    parser.add_argument("--tracks", required=True)
    parser.add_argument("--pitch-map", required=True)
    args = parser.parse_args(argv)
    with open(args.tracks, encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    result = grade(read_truth(args.truth), rows, PanoramaMap.from_file(args.pitch_map))
    for key, value in result.items():
        print(f"{key}: {value:.3f}" if isinstance(value, float) else f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

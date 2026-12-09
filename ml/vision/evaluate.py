"""Grade our player tracks against hand-drawn boxes (MOT format), on the frames we searched.

    python -m ml.vision.evaluate --truth 118577.txt --tracks tracks.csv

The truth is MOT: frame,id,x,y,w,h,... (SoccerTrack v2: all 22 players in every frame; no
referees or ball, so a box on a referee counts as a false box). Our tracks are track.py's CSV.

In each searched frame, our boxes and the true ones are paired by the Hungarian method on
overlap (IoU at least 0.5). From those pairs:
- recall: share of true player boxes we found; precision: share of our boxes that are players;
- ID switches: a true player whose paired track id changes from the last frame it was paired;
- MOTA = 1 - (missed + false + switches) / true boxes, the standard CLEAR-MOT score;
- IDF1: each true player is given the one track that covers it most over the whole clip (and
  each track to at most one player), and F1 is computed on frames where that pairing holds, so
  it rewards keeping the same id for the same player.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from collections.abc import Sequence

import numpy as np
from scipy.optimize import linear_sum_assignment


def iou(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """IoU of every box in a (n by 4, x1 y1 x2 y2) with every box in b (m by 4)."""
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    return inter / (area_a[:, None] + area_b[None] - inter + 1e-9)


def read_truth(path: str) -> dict[int, list[tuple[int, np.ndarray]]]:
    out: dict[int, list] = defaultdict(list)
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            f, i, x, y, w, h = (float(v) for v in line.split(",")[:6])
            out[int(f)].append((int(i), np.array([x, y, x + w, y + h])))
    return out


def read_tracks(path: str) -> dict[int, list[tuple[int, np.ndarray]]]:
    out: dict[int, list] = defaultdict(list)
    with open(path, encoding="utf-8") as handle:
        for r in csv.DictReader(handle):
            if r.get("role") == "official":  # we say it is not a player, so it is not claimed as one
                continue
            box = np.array([float(r[k]) for k in ("x1", "y1", "x2", "y2")])
            out[int(r["frame"])].append((int(r["track"]), box))
    return out


def evaluate(truth: dict, ours: dict, frames: Sequence[int], threshold: float = 0.5) -> dict:
    true_n = found = false = switches = 0
    last_track: dict[int, int] = {}
    overlap: dict[tuple[int, int], int] = defaultdict(int)  # (player, track) -> frames paired
    player_frames: dict[int, int] = defaultdict(int)
    track_frames: dict[int, int] = defaultdict(int)
    for frame in frames:
        t = truth.get(frame, [])
        o = ours.get(frame, [])
        true_n += len(t)
        for pid, _ in t:
            player_frames[pid] += 1
        for tid, _ in o:
            track_frames[tid] += 1
        pairs = []
        if t and o:
            m = iou(np.array([b for _, b in t]), np.array([b for _, b in o]))
            rows, cols = linear_sum_assignment(-m)
            pairs = [(r, c) for r, c in zip(rows, cols) if m[r, c] >= threshold]
        found += len(pairs)
        false += len(o) - len(pairs)
        for r, c in pairs:
            pid, tid = t[r][0], o[c][0]
            if pid in last_track and last_track[pid] != tid:
                switches += 1
            last_track[pid] = tid
            overlap[(pid, tid)] += 1
    missed = true_n - found
    players, tracks = sorted(player_frames), sorted(track_frames)
    idtp = 0
    if players and tracks:
        cover = np.array([[overlap.get((p, k), 0) for k in tracks] for p in players])
        rows, cols = linear_sum_assignment(-cover)
        idtp = int(cover[rows, cols].sum())
    ours_n = sum(track_frames.values())
    return {
        "frames": len(frames), "true_boxes": true_n, "our_boxes": ours_n,
        "recall": found / true_n if true_n else float("nan"),
        "precision": found / ours_n if ours_n else float("nan"),
        "id_switches": switches,
        "mota": 1 - (missed + false + switches) / true_n if true_n else float("nan"),
        "idf1": 2 * idtp / (true_n + ours_n) if true_n + ours_n else float("nan"),
        "tracks": len(tracks), "players": len(players),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--truth", required=True)
    parser.add_argument("--tracks", required=True)
    args = parser.parse_args(argv)
    truth, ours = read_truth(args.truth), read_tracks(args.tracks)
    # Every searched frame, including any where we found nobody (they are not in the CSV).
    with open(args.tracks, encoding="utf-8") as handle:
        seen = sorted({int(r["frame"]) for r in csv.DictReader(handle)})
    step = min(b - a for a, b in zip(seen, seen[1:])) if len(seen) > 1 else 1
    frames = list(range(seen[0], seen[-1] + 1, step)) if seen else []
    result = evaluate(truth, ours, frames)
    for key, value in result.items():
        print(f"{key}: {value:.3f}" if isinstance(value, float) else f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

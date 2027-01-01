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


def match(truth: dict, ours: dict, frames: Sequence[int], threshold: float = 0.5) -> list[dict]:
    """One record per searched frame: the true boxes, ours, which pair up, and which pairs are
    an ID switch (with the track the player had before). Switches are followed across all the
    frames given, so cutting the records into minutes afterwards loses none at the boundaries."""
    last_track: dict[int, int] = {}
    out = []
    for frame in frames:
        t = truth.get(frame, [])
        o = ours.get(frame, [])
        pairs = []
        if t and o:
            m = iou(np.array([b for _, b in t]), np.array([b for _, b in o]))
            rows, cols = linear_sum_assignment(-m)
            pairs = [(r, c) for r, c in zip(rows, cols) if m[r, c] >= threshold]
        switches = {}  # index into pairs' true box -> the previous track id
        for r, c in pairs:
            pid, tid = t[r][0], o[c][0]
            if pid in last_track and last_track[pid] != tid:
                switches[r] = last_track[pid]
            last_track[pid] = tid
        out.append({"frame": frame, "truth": t, "ours": o, "pairs": pairs, "switches": switches})
    return out


def score(records: Sequence[dict]) -> dict:
    """The CLEAR-MOT scores and IDF1 of a run of match() records."""
    true_n = found = false = switches = 0
    overlap: dict[tuple[int, int], int] = defaultdict(int)  # (player, track) -> frames paired
    player_frames: dict[int, int] = defaultdict(int)
    track_frames: dict[int, int] = defaultdict(int)
    for rec in records:
        t, o, pairs = rec["truth"], rec["ours"], rec["pairs"]
        true_n += len(t)
        for pid, _ in t:
            player_frames[pid] += 1
        for tid, _ in o:
            track_frames[tid] += 1
        found += len(pairs)
        false += len(o) - len(pairs)
        switches += len(rec["switches"])
        for r, c in pairs:
            overlap[(t[r][0], o[c][0])] += 1
    missed = true_n - found
    players, tracks = sorted(player_frames), sorted(track_frames)
    idtp = 0
    if players and tracks:
        cover = np.array([[overlap.get((p, k), 0) for k in tracks] for p in players])
        rows, cols = linear_sum_assignment(-cover)
        idtp = int(cover[rows, cols].sum())
    ours_n = sum(track_frames.values())
    return {
        "frames": len(records), "true_boxes": true_n, "our_boxes": ours_n,
        "recall": found / true_n if true_n else float("nan"),
        "precision": found / ours_n if ours_n else float("nan"),
        "id_switches": switches,
        "mota": 1 - (missed + false + switches) / true_n if true_n else float("nan"),
        "idf1": 2 * idtp / (true_n + ours_n) if true_n + ours_n else float("nan"),
        "tracks": len(tracks), "players": len(players),
    }


def evaluate(truth: dict, ours: dict, frames: Sequence[int], threshold: float = 0.5) -> dict:
    return score(match(truth, ours, frames, threshold))


def minute_of(frame: int, fps: float = 25.0) -> int:
    """0 for the first minute. The frame at exactly 60 s belongs to the minute it ends, as in the
    published first-minute runs (track.py --seconds 60 keeps frames 0 to 1500)."""
    return max(frame - 1, 0) // round(60 * fps)


def per_minute(records: Sequence[dict], fps: float = 25.0) -> list[dict]:
    """score() of each minute on its own (IDF1 pairs players and tracks within the minute)."""
    minutes: dict[int, list[dict]] = defaultdict(list)
    for rec in records:
        minutes[minute_of(rec["frame"], fps)].append(rec)
    return [{"minute": m + 1, **score(minutes[m])} for m in sorted(minutes)]


def errors(records: Sequence[dict]) -> list[dict]:
    """Every error: a missed player (the true box), a false box (ours), an ID switch (ours)."""
    out = []
    for rec in records:
        t, o = rec["truth"], rec["ours"]
        paired_t = {r for r, _ in rec["pairs"]}
        paired_o = {c for _, c in rec["pairs"]}

        def add(kind: str, box: np.ndarray, player=None, track=None, previous=None, frame=rec["frame"]):
            out.append({"frame": frame, "kind": kind, "player": player, "track": track,
                        "previous_track": previous, "box": [float(v) for v in box]})

        for r, (pid, box) in enumerate(t):
            if r not in paired_t:
                add("missed", box, player=pid)
        for c, (tid, box) in enumerate(o):
            if c not in paired_o:
                add("false", box, track=tid)
        for r, c in rec["pairs"]:
            if r in rec["switches"]:
                add("switch", o[c][1], player=t[r][0], track=o[c][0], previous=rec["switches"][r])
    return out


def searched_frames(tracks_path: str) -> list[int]:
    """Every searched frame, including any where we found nobody (they are not in the CSV)."""
    with open(tracks_path, encoding="utf-8") as handle:
        seen = sorted({int(r["frame"]) for r in csv.DictReader(handle)})
    step = min(b - a for a, b in zip(seen, seen[1:])) if len(seen) > 1 else 1
    return list(range(seen[0], seen[-1] + 1, step)) if seen else []


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--truth", required=True)
    parser.add_argument("--tracks", required=True)
    args = parser.parse_args(argv)
    truth, ours = read_truth(args.truth), read_tracks(args.tracks)
    frames = searched_frames(args.tracks)
    result = evaluate(truth, ours, frames)
    for key, value in result.items():
        print(f"{key}: {value:.3f}" if isinstance(value, float) else f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

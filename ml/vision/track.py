"""Follow each player through a fixed-camera clip: detect (detect.py), then link boxes over time.

    python -m ml.vision.track --video CLIP --model yolox_s.onnx --out tracks.csv \\
        [--fps 5] [--seconds 10] [--region x1,y1,x2,y2]

Linking uses ml/vision/tracker.py. Each track gets a team by shirt colour: the middle
of each box is averaged over the track and the tracks are split into two groups by k-means on
that colour (a third, small group, such as referees, is a later step). Writes one row per track
and frame: frame, seconds, track, team, x1, y1, x2, y2, score. Clips and outputs stay outside
the repository.
"""

from __future__ import annotations

import argparse
import csv
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from ml.vision.detect import PersonDetector
from ml.vision.tracker import Tracker


def shirt_colour(frame: np.ndarray, box: np.ndarray) -> np.ndarray:
    """Mean colour (Lab) of the middle of a box, where the shirt is from any angle."""
    import cv2

    x1, y1, x2, y2 = box.astype(int)
    w, h = x2 - x1, y2 - y1
    patch = frame[max(y1 + h // 4, 0):max(y2 - h // 4, 0), max(x1 + w // 4, 0):max(x2 - w // 4, 0)]
    if patch.size == 0:
        return np.full(3, np.nan)
    return cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).reshape(-1, 3).mean(axis=0)


def two_teams(colours: dict[int, np.ndarray]) -> dict[int, int]:
    """Track -> 0 or 1 by k-means (k = 2) on the tracks' mean shirt colours."""
    ids = [t for t, c in colours.items() if np.isfinite(c).all()]
    if len(ids) < 2:
        return {t: 0 for t in ids}
    x = np.array([colours[t] for t in ids], dtype=float)
    centres = x[[int(np.argmin(x[:, 0])), int(np.argmax(x[:, 0]))]]
    for _ in range(20):
        label = np.argmin(((x[:, None, :] - centres[None]) ** 2).sum(-1), axis=1)
        new = np.array([x[label == k].mean(0) if (label == k).any() else centres[k] for k in (0, 1)])
        if np.allclose(new, centres):
            break
        centres = new
    return dict(zip(ids, label.tolist()))


def run(video: str, model: str, fps: float, seconds: float | None,
        region: tuple[int, int, int, int] | None) -> tuple[list[dict], dict]:
    import cv2

    cap = cv2.VideoCapture(video)
    native = cap.get(cv2.CAP_PROP_FPS) or 25.0
    step = max(1, round(native / fps))
    detector = PersonDetector(model)
    tracker = Tracker(patience=2 * round(native / step))
    rows, colours = [], defaultdict(list)
    frame_no, started = 0, time.time()
    while True:
        ok, frame = cap.read()
        if not ok or (seconds is not None and frame_no / native > seconds):
            break
        if frame_no % step == 0:
            found = detector.detect(frame, region)
            for track, box, score in tracker.update(found.boxes, found.scores):
                rows.append({"frame": frame_no, "seconds": round(frame_no / native, 2), "track": int(track),
                             "x1": round(float(box[0]), 1), "y1": round(float(box[1]), 1),
                             "x2": round(float(box[2]), 1), "y2": round(float(box[3]), 1),
                             "score": round(float(score), 3)})
                colours[int(track)].append(shirt_colour(frame, box))
        frame_no += 1
    teams = two_teams({t: np.nanmean(c, axis=0) for t, c in colours.items()})
    for r in rows:
        r["team"] = teams.get(r["track"], -1)
    stats = {"frames_read": frame_no, "frames_searched": len({r["frame"] for r in rows}),
             "tracks": len(colours), "seconds_taken": round(time.time() - started, 1)}
    return rows, stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--video", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--fps", type=float, default=5.0)
    parser.add_argument("--seconds", type=float, default=None)
    parser.add_argument("--region", default=None, help="x1,y1,x2,y2: only search the pitch")
    args = parser.parse_args(argv)
    region = tuple(int(v) for v in args.region.split(",")) if args.region else None
    rows, stats = run(args.video, args.model, args.fps, args.seconds, region)  # type: ignore[arg-type]
    fields = ["frame", "seconds", "track", "team", "x1", "y1", "x2", "y2", "score"]
    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

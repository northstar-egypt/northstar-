"""Follow each player through a fixed-camera clip: detect (detect.py), then link boxes over time.

    python -m ml.vision.track --video CLIP --model yolox_s.onnx --out tracks.csv \\
        [--fps 5] [--seconds 10] [--region x1,y1,x2,y2]

Linking uses ml/vision/tracker.py. Each track gets a team by shirt colour: the upper body of
each box, without grass, is taken over the track and the tracks are split into two groups by
k-means on hue (a third, small group, such as referees, is a later step). Writes one row per track
and frame: frame, seconds, track, team, x1, y1, x2, y2, score. Clips and outputs stay outside
the repository.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from ml.vision.detect import PersonDetector
from ml.vision.tracker import Tracker


def box_colour(frame: np.ndarray, box: np.ndarray) -> np.ndarray:
    """Mean colour (Lab) of the middle half of a box: a smooth frame-to-frame look for the
    tracker (it beat shirt_colour there: IDF1 0.841 against 0.783, see ml/vision/README.md)."""
    import cv2

    x1, y1, x2, y2 = box.astype(int)
    w, h = x2 - x1, y2 - y1
    patch = frame[max(y1 + h // 4, 0):max(y2 - h // 4, 0), max(x1 + w // 4, 0):max(x2 - w // 4, 0)]
    if patch.size == 0:
        return np.full(3, np.nan)
    return cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).reshape(-1, 3).mean(axis=0)


def shirt_colour(frame: np.ndarray, box: np.ndarray) -> np.ndarray:
    """Median colour (Lab) of the upper body (15% to 50% down the box, middle 60% across),
    leaving out grass-green and dark shadow pixels: far players are thin, so a plain patch is
    mostly pitch. NaN when too few pixels are left."""
    import cv2

    x1, y1, x2, y2 = box.astype(int)
    w, h = x2 - x1, y2 - y1
    patch = frame[max(y1 + int(h * 0.15), 0):max(y1 + int(h * 0.5), 0),
                  max(x1 + int(w * 0.2), 0):max(x2 - int(w * 0.2), 0)]
    if patch.size == 0:
        return np.full(3, np.nan)
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    lab = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float)
    grass = (hsv[:, 0] >= 30) & (hsv[:, 0] <= 90) & (hsv[:, 1] >= 40)
    keep = ~grass & (hsv[:, 2] >= 40)
    return np.median(lab[keep], axis=0) if keep.sum() >= 3 else np.full(3, np.nan)


def two_teams(colours: dict[int, np.ndarray], weights: dict[int, float] | None = None) -> dict[int, int]:
    """Track -> 0 or 1 by k-means (k = 2) on the tracks' shirt colour, hue only (Lab a and b):
    brightness follows sun and shade across the pitch more than it follows the shirt.

    Every pair of tracks is tried as the two starting centres and the split with the smallest
    within-group spread wins, each track weighted by its length (`weights`, default 1). Seeding
    from the two most extreme colours let one odd shirt, a goalkeeper, take a group alone."""
    ids = [t for t, c in colours.items() if np.isfinite(c).all()]
    if len(ids) < 2:
        return {t: 0 for t in ids}
    x = np.array([colours[t][1:] for t in ids], dtype=float)
    w = np.array([(weights or {}).get(t, 1.0) for t in ids], dtype=float)
    best: tuple[float, np.ndarray] | None = None
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            if np.allclose(x[i], x[j]):
                continue
            centres = x[[i, j]]
            for _ in range(50):
                label = np.argmin(((x[:, None, :] - centres[None]) ** 2).sum(-1), axis=1)
                new = np.array([np.average(x[label == k], axis=0, weights=w[label == k])
                                if (label == k).any() else centres[k] for k in (0, 1)])
                if np.allclose(new, centres):
                    break
                centres = new
            spread = float((w * ((x - centres[label]) ** 2).sum(-1)).sum())
            if best is None or spread < best[0] - 1e-9:
                best = (spread, label.copy())
    label = best[1] if best is not None else np.zeros(len(ids), dtype=int)
    if label[0] != 0:  # stable naming: the first track's group is team 0
        label = 1 - label
    return dict(zip(ids, label.tolist()))


def on_pitch(boxes: np.ndarray, pitch: np.ndarray | None, margin: float = 10.0) -> np.ndarray:
    """True for boxes whose feet (bottom centre) are inside the pitch outline, or within
    `margin` pixels of it, so a player on the line counts. No outline: every box counts."""
    import cv2

    if pitch is None or not len(boxes):
        return np.ones(len(boxes), dtype=bool)
    contour = pitch.astype(np.float32).reshape(-1, 1, 2)
    feet = np.stack([(boxes[:, 0] + boxes[:, 2]) / 2, boxes[:, 3]], axis=1)
    return np.array([cv2.pointPolygonTest(contour, (float(x), float(y)), True) >= -margin
                     for x, y in feet], dtype=bool)


def run(video: str, model: str, fps: float, seconds: float | None,
        region: tuple[int, int, int, int] | None, pitch: np.ndarray | None = None,
        cache: Path | None = None) -> tuple[list[dict], dict]:
    import cv2

    cap = cv2.VideoCapture(video)
    native = cap.get(cv2.CAP_PROP_FPS) or 25.0
    step = max(1, round(native / fps))
    cached = dict(np.load(cache, allow_pickle=True)) if cache and cache.exists() else {}
    store: dict[str, np.ndarray] = {}
    detector = None if cached else PersonDetector(model)
    # Tuned on SoccerTrack v2 clip 118577 (training group), first minute; see ml/vision/README.md.
    tracker = Tracker(gate=1.5, patience=round(5 * native / step), high=0.6, colour_weight=0.5)
    rows, colours = [], defaultdict(list)
    frame_no, started = 0, time.time()
    while True:
        ok, frame = cap.read()
        if not ok or (seconds is not None and frame_no / native > seconds):
            break
        if frame_no % step == 0:
            key = str(frame_no)
            if cached:
                boxes, scores = cached[f"b{key}"], cached[f"s{key}"]
            else:
                found = detector.detect(frame, region)  # type: ignore[union-attr]
                boxes, scores = found.boxes, found.scores
            store[f"b{key}"], store[f"s{key}"] = boxes, scores
            keep = on_pitch(boxes, pitch)
            boxes, scores = boxes[keep], scores[keep]
            looks = np.array([box_colour(frame, b) for b in boxes]).reshape(-1, 3)
            for track, box, score in tracker.update(boxes, scores, looks):
                colours[int(track)].append(shirt_colour(frame, box))
                rows.append({"frame": frame_no, "seconds": round(frame_no / native, 2), "track": int(track),
                             "x1": round(float(box[0]), 1), "y1": round(float(box[1]), 1),
                             "x2": round(float(box[2]), 1), "y2": round(float(box[3]), 1),
                             "score": round(float(score), 3)})
        frame_no += 1
    if cache and not cached:
        np.savez_compressed(cache, **store)
    teams = two_teams({t: np.nanmedian(c, axis=0) for t, c in colours.items()},
                      {t: float(len(c)) for t, c in colours.items()})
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
    parser.add_argument("--pitch", type=Path, default=None,
                        help="JSON list of [x, y] points outlining the pitch, marked once per camera")
    parser.add_argument("--cache", type=Path, default=None,
                        help="detections file (.npz): written on the first run, reused after")
    args = parser.parse_args(argv)
    region = tuple(int(v) for v in args.region.split(",")) if args.region else None
    pitch = np.array(json.loads(args.pitch.read_text()), dtype=float) if args.pitch else None
    rows, stats = run(args.video, args.model, args.fps, args.seconds, region,  # type: ignore[arg-type]
                      pitch, args.cache)
    fields = ["frame", "seconds", "track", "team", "x1", "y1", "x2", "y2", "score"]
    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

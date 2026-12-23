"""Follow each player through a fixed-camera clip: detect (detect.py), then link boxes over time.

    python -m ml.vision.track --video CLIP --model yolox_s.onnx --out tracks.csv \\
        [--fps 5] [--seconds 10] [--region x1,y1,x2,y2]

Linking uses ml/vision/tracker.py. Each track gets a team by shirt colour: the upper body of
each box, without grass, is taken over the track and the tracks are split into two groups by
k-means on hue; then roles() marks goalkeepers and officials by an odd shirt and where they stand. Writes one row per track
and frame: frame, seconds, track, role (player, keeper or official), team, x1, y1, x2, y2, score. Clips and outputs stay outside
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
    within-group spread wins, each track weighted by its length (`weights`, default 1). If one
    group holds under 20% of the weight it is an odd shirt (a goalkeeper in yellow), not a team:
    it is set aside and the split is fitted again on the rest, at most twice. Every track is
    then given the nearer of the two centres."""
    ids = [t for t, c in colours.items() if np.isfinite(c).all()]
    if len(ids) < 2:
        return {t: 0 for t in ids}
    x = np.array([colours[t][1:] for t in ids], dtype=float)
    w = np.array([(weights or {}).get(t, 1.0) for t in ids], dtype=float)
    keep = np.ones(len(ids), dtype=bool)
    for _ in range(3):
        centres = _two_means(x[keep], w[keep])
        label = np.argmin(((x[:, None, :] - centres[None]) ** 2).sum(-1), axis=1)
        share = [w[keep][label[keep] == k].sum() / w[keep].sum() for k in (0, 1)]
        if min(share) >= 0.2 or keep.sum() - (label[keep] == int(np.argmin(share))).sum() < 2:
            break
        keep &= label != int(np.argmin(share))
    if label[0] != 0:  # stable naming: the first track's group is team 0
        label = 1 - label
    return dict(zip(ids, label.tolist()))


def _two_means(x: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted k-means (k = 2), every pair of points tried as seeds; the tightest split's centres."""
    best: tuple[float, np.ndarray] | None = None
    for i in range(len(x)):
        for j in range(i + 1, len(x)):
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
                best = (spread, centres)
    return best[1] if best is not None else np.array([x[0], x[0]])


def roles(colours: dict[int, np.ndarray], lengths: dict[int, float], mean_x: dict[int, float],
          teams: dict[int, int], odd: float = 4.0, floor: float = 3.0) -> dict[int, tuple[str, int]]:
    """Track -> (role, team): ("player", 0 or 1), ("keeper", 0 or 1) or ("official", -1).

    - Odd shirt: more than `odd` team spreads from both teams' shirt colour (weighted median of
      the team's tracks), each Lab axis scaled by that team's own spread on it (at least `floor`).
      Hue alone cannot tell a referee in black from a team in grey, and one fixed radius either
      cuts blue shirts that vary in hue at night or keeps dark staff by the touchline.
    - Keeper: at each end (mean_x, 0 to 1 along the pitch, outside the middle third) the
      longest odd track, plus odd tracks there with nearly the same colour (a keeper's track
      broken in two). The keeper joins the team whose players stand nearer that end on average:
      a guess, since the labels we grade on carry no teams.
    - Every other odd track (referee, someone on the touchline) is an official, not a player.
    """
    ids = [t for t in teams if t in colours and np.isfinite(colours[t]).all()]
    out = {t: ("player", teams[t]) for t in teams}
    if not ids:
        return out

    def centre(group: list[int]) -> np.ndarray:
        x = np.array([colours[t] for t in group])
        w = np.array([lengths.get(t, 1.0) for t in group])
        order = np.argsort(x, axis=0)
        cum = np.cumsum(w[order], axis=0)
        half = np.argmax(cum >= w.sum() / 2, axis=0)
        return np.array([x[order[half[d], d], d] for d in range(3)])

    centres = {k: centre([t for t in ids if teams[t] == k]) for k in (0, 1) if any(teams[t] == k for t in ids)}
    # Each team's spread per colour axis (weighted median absolute deviation, at least `floor`):
    # under floodlights one kit varies in hue, another in brightness, so one radius fits neither.
    spread = {}
    for k, c in centres.items():
        group = [t for t in ids if teams[t] == k]
        dev = np.abs(np.array([colours[t] for t in group]) - c)
        w = np.array([lengths.get(t, 1.0) for t in group])
        order = np.argsort(dev, axis=0)
        half = np.argmax(np.cumsum(w[order], axis=0) >= w.sum() / 2, axis=0)
        spread[k] = np.maximum([dev[order[half[d], d], d] for d in range(3)], floor)
    gap = {(t, k): float(np.linalg.norm((colours[t] - c) / spread[k])) for t in ids for k, c in centres.items()}
    odd_ids = [t for t in ids if all(gap[(t, k)] > odd for k in centres)]
    side = {k: np.average([mean_x[t] for t in ids if teams[t] == k and t not in odd_ids],
                          weights=[lengths.get(t, 1.0) for t in ids if teams[t] == k and t not in odd_ids])
            for k in centres if any(teams[t] == k and t not in odd_ids for t in ids)}
    for end, outer in ((0.0, lambda x: x < 1 / 3), (1.0, lambda x: x > 2 / 3)):
        here = [t for t in odd_ids if outer(mean_x.get(t, 0.5))]
        if not here:
            continue
        keeper = max(here, key=lambda t: lengths.get(t, 0.0))
        team = min(side, key=lambda k: abs(side[k] - end)) if side else -1
        for t in here:
            if t == keeper or np.linalg.norm(colours[t] - colours[keeper]) <= 10.0:
                out[t] = ("keeper", team)
    for t in odd_ids:
        if out[t][0] != "keeper":
            out[t] = ("official", -1)
    if len(side) == 2:  # two keepers on one team means the side guess failed: say nothing
        kept = {t: r for t, r in out.items() if r[0] == "keeper"}
        if len({r[1] for r in kept.values()}) == 1 and len({round(mean_x[t]) for t in kept}) == 2:
            for t in kept:
                out[t] = ("keeper", -1)
    return out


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
        cache: Path | None = None, frame_size: tuple[int, int] | None = None) -> tuple[list[dict], dict]:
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
        if seconds is not None and frame_no / native > seconds:
            break
        if frame_no % step:  # skipped frames are only advanced past, not converted to pixels
            if not cap.grab():
                break
            frame_no += 1
            continue
        ok, frame = cap.read()
        if not ok:
            break
        if frame_size and (frame.shape[1], frame.shape[0]) != frame_size:
            raise SystemExit(f"the video's picture is {frame.shape[1]}x{frame.shape[0]}, and the pitch was "
                             f"marked on {frame_size[0]}x{frame_size[1]}")
        key = str(frame_no)
        if cached:
            boxes, scores = cached[f"b{key}"], cached[f"s{key}"]
        else:
            found = detector.detect(frame, region)  # type: ignore[union-attr]
            boxes, scores = found.boxes, found.scores
            # Ball candidates ride along in the cache for ml/vision/ball.py.
            store[f"k{key}"], store[f"q{key}"] = found.balls, found.ball_scores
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
    shirts = {t: np.nanmedian(c, axis=0) for t, c in colours.items()}
    lengths = {t: float(len(c)) for t, c in colours.items()}
    teams = two_teams(shirts, lengths)
    if pitch is not None:
        left, right = float(pitch[:, 0].min()), float(pitch[:, 0].max())
    else:
        left, right = 0.0, float(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1.0)
    feet: dict[int, list[float]] = defaultdict(list)
    for r in rows:
        feet[r["track"]].append(((r["x1"] + r["x2"]) / 2 - left) / max(right - left, 1.0))
    role = roles(shirts, lengths, {t: float(np.mean(v)) for t, v in feet.items()}, teams)
    for r in rows:
        r["role"], r["team"] = role.get(r["track"], ("player", -1))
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
    parser.add_argument("--frame-size", default=None,
                        help="WIDTHxHEIGHT the pitch was marked on: stop if the video's picture differs")
    args = parser.parse_args(argv)
    region = tuple(int(v) for v in args.region.split(",")) if args.region else None
    pitch = np.array(json.loads(args.pitch.read_text()), dtype=float) if args.pitch else None
    rows, stats = run(args.video, args.model, args.fps, args.seconds, region,  # type: ignore[arg-type]
                      pitch, args.cache,
                      tuple(int(v) for v in args.frame_size.split("x")) if args.frame_size else None)
    fields = ["frame", "seconds", "track", "role", "team", "x1", "y1", "x2", "y2", "score"]
    if not rows:
        raise SystemExit("nobody was found on the pitch")
    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

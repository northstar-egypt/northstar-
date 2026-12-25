"""Grade a ball model on frames no model trained on, next to the published round 7.

    python -m ml.vision.train.grade --model my_model.onnx --kit kit --clips CLIPS

Three tests, the same ones as in ml/vision/README.md:
- hard: balls hand-marked at players' feet in the first 70 s of 118578 and 132877. Found means a
  candidate scoring 0.3 or more within 8 px of the click. A false alarm is one more than 16 px
  away, inside the 640x360 picture the marker saw.
- new: balls on two cameras round 7 never trained on. "Later part" is the half to compare a model
  that did train on the earlier part of those two clips. Needs no video.
- passes: ball.py's passes in the first minute of three clips, against SoccerTrack's answer key.

`--only hard,new` skips the passes, the slow part without a graphics card. Running this does not
change a model, but choosing between many models on the same test frames does wear the test out:
choose on the val pictures (fit.py prints them), then grade once.
"""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
from pathlib import Path

import numpy as np

from ml.vision.ballnet import BallNet

FLOOR = 0.3   # a candidate this strong counts; chosen on training minutes
NEAR = 8.0    # px from the click
REGION = (0, 40, 4096, 800)  # the part of the picture the pitch is in, on these three clips
PASS_CLIPS = {"118577": (1, 9000), "118578": (2, 9000), "132877": (1, 9000)}  # half, first frame in it
TESTS = ("hard", "new", "passes")

# ml/vision/README.md, round 7. Compare with these, do not edit them to match a new model.
PUBLISHED = {
    "hard balls found": "26 of 42 (62%)", "hard false alarms per picture": "0.17",
    "new cameras found": "5 of 106 (5%)", "new cameras, later part found": "5 of 54 (9%)",
    "pass F1 118577": "0.58", "pass F1 118578": "0.47", "pass F1 132877": "0.48",
    "pass F1, all three": "0.51 (21 matched, 38 called, 45 real)",
}


def judge(boxes: np.ndarray, scores: np.ndarray, mark: dict) -> tuple[bool | None, int]:
    """One marked picture: was the ball found (None when it holds no ball), and how many false alarms."""
    x0, y0 = float(mark["x0"]), float(mark["y0"])
    centres = (boxes[:, :2] + boxes[:, 2:]) / 2
    inside = ((centres >= (x0, y0)) & (centres < (x0 + 640, y0 + 360))).all(1) & (scores >= FLOOR)
    if mark["status"] != "ball":
        return None, int(inside.sum())
    away = np.hypot(centres[:, 0] - float(mark["x"]), centres[:, 1] - float(mark["y"]))
    return bool((inside & (away <= NEAR)).any()), int((inside & (away > 2 * NEAR)).sum())


def share(judged: list[tuple[bool | None, int]]) -> str:
    found = [hit for hit, _ in judged if hit is not None]
    return f"{sum(found)} of {len(found)} ({np.mean(found):.0%})" if found else "no balls"


def read_marks(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def new_cameras(net: BallNet, test: Path) -> dict[str, str]:
    import cv2

    judged, later = [], []
    for m in read_marks(test / "new_camera.csv"):
        path = test / "new_camera" / f"{m['clip']}_{m['frame']}.jpg"
        picture = cv2.imread(str(path))
        if picture is None:
            raise SystemExit(f"cannot open {path}")
        height, width = picture.shape[:2]
        boxes, scores = net.detect(picture, (0, 0, width, height))
        result = judge(boxes + np.tile([float(m["x0"]), float(m["y0"])], 2), scores, m)
        judged.append(result)
        if m["part"] == "later":
            later.append(result)
    return {"new cameras found": share(judged), "new cameras, later part found": share(later)}


def on_video(net: BallNet, test: Path, clips: Path, hard: bool, passes: bool) -> dict[str, str]:
    """The hard balls and the passes share clips, so each video is read once."""
    import cv2

    marks: dict[str, dict[int, dict]] = {}
    if hard:
        for m in read_marks(test / "hard_balls.csv"):
            marks.setdefault(m["clip"], {})[int(m["frame"])] = m
    judged, out, total = [], {}, np.zeros(3, int)
    for clip, (half, start) in PASS_CLIPS.items():
        cache = dict(np.load(test / f"{clip}_players.npz")) if passes else {}
        wanted = {int(k[1:]) for k in cache if k[0] == "b"}
        mine = marks.get(clip, {})
        if not wanted | set(mine):
            continue
        path = clips / f"{clip}.mp4"
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            raise SystemExit(f"cannot open {path}")
        balls = {k: v for k, v in cache.items() if k[0] not in "kq"}
        for f in range(max(wanted | set(mine)) + 1):
            if not cap.grab():
                raise SystemExit(f"{path} ends at frame {f}: the download may be cut short")
            if f in wanted or f in mine:
                boxes, scores = net.detect(cap.retrieve()[1], REGION)
                if f in wanted:
                    balls[f"k{f}"], balls[f"q{f}"] = boxes, scores
                if f in mine:
                    judged.append(judge(boxes, scores, mine[f]))
            if f and f % 500 == 0:
                print(f"  {clip}: frame {f}", flush=True)
        cap.release()
        if passes:
            result = grade_passes(balls, test, clip, half, start)
            out[f"pass F1 {clip}"] = f"{result['f1']:.2f}"
            total += [result["matched"], result["our_passes"], result["true_passes"]]
    if passes:
        matched, ours, real = total
        out["pass F1, all three"] = f"{2 * matched / max(ours + real, 1):.2f} ({matched} matched, {ours} called, {real} real)"
    if hard:
        out["hard balls found"] = share(judged)
        out["hard false alarms per picture"] = f"{np.mean([n for _, n in judged]):.2f}"
    return out


def grade_passes(cache: dict, test: Path, clip: str, half: int, start: int) -> dict:
    from ml.vision import ball
    from ml.vision.evaluate_ball import grade, read_ball_track, window_events

    tracks = test / f"{clip}_tracks.csv"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "cache.npz"
        np.savez(path, **cache)
        report = ball.run(path, tracks, test / f"{clip}_keypoints.json", test / "pitch.json", floor=FLOOR)
    rows = read_marks(tracks)
    events = json.loads((test / f"{clip}_events.json").read_text(encoding="utf-8"))
    window = window_events(events, half, start, max(int(r["frame"]) for r in rows) + 1)
    return grade(report, rows, window, read_ball_track(test / f"{clip}_ball.npz"), start)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", required=True, type=Path, help="the .onnx file from export.py")
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--clips", type=Path, help="folder with 118577.mp4, 118578.mp4 and 132877.mp4")
    parser.add_argument("--only", default=",".join(TESTS), help="any of hard,new,passes")
    args = parser.parse_args(argv)
    only = set(args.only.split(","))
    if only - set(TESTS):
        parser.error(f"--only takes {', '.join(TESTS)}")
    if only & {"hard", "passes"} and not args.clips:
        parser.error("hard and passes need --clips; use --only new without the videos")
    net, test = BallNet(args.model), args.kit / "test"
    ours: dict[str, str] = {}
    if "new" in only:
        ours |= new_cameras(net, test)
    if only & {"hard", "passes"}:
        ours |= on_video(net, test, args.clips, "hard" in only, "passes" in only)
    print(f"\n{'':32}{'this model':44}published round 7")
    for name, published in PUBLISHED.items():
        if name in ours:
            print(f"{name:32}{ours[name]:44}{published}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

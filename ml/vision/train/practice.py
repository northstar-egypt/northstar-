"""Try the whole kit in a minute or two, on a normal processor, with nothing downloaded.

    python -m ml.vision.train.practice

Draws a short made-up match video, then runs the real steps on it: marks, cut, fit, export, and the
ball model as the app runs it. It shows that this PC can train. The little model it makes has only
ever seen a drawing, so its score says nothing about football and it is thrown away.
"""

from __future__ import annotations

import argparse
import csv
import tempfile
import time
from pathlib import Path

import numpy as np

WIDTH, HEIGHT, FRAMES = 960, 540, 60


def ball_at(f: int) -> tuple[float, float]:
    return 80 + 13.0 * f, 270 + 150 * float(np.sin(f / 6))


def draw(f: int, rng: np.random.Generator) -> np.ndarray:
    import cv2

    picture = np.full((HEIGHT, WIDTH, 3), (60, 130, 60), np.uint8)
    picture[:, (np.arange(WIDTH) // 80) % 2 == 0] = (66, 142, 66)
    cv2.line(picture, (WIDTH // 2, 0), (WIDTH // 2, HEIGHT), (225, 225, 225), 2)
    for p in range(12):  # players in red and black
        x, y = 60 + p * 75 + int(15 * np.sin(f / 9 + p)), 60 + (p * 137) % 420
        cv2.rectangle(picture, (x, y), (x + 12, y + 32), (30, 30, 200) if p % 2 else (25, 25, 25), -1)
    x, y = ball_at(f)
    cv2.circle(picture, (round(x), round(y)), 4, (250, 250, 250), -1, cv2.LINE_AA)
    return np.clip(picture + rng.normal(0, 4, picture.shape), 0, 255).astype(np.uint8)


def practice(folder: Path, epochs: int = 3) -> dict:
    import cv2

    from ml.vision.ballnet import BallNet
    from ml.vision.train import export, patches
    from ml.vision.train.fit import fit

    rng = np.random.default_rng(0)
    video = cv2.VideoWriter(str(folder / "practice.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 25, (WIDTH, HEIGHT))
    if not video.isOpened():
        raise SystemExit("OpenCV cannot write a video here; reinstall opencv-python-headless")
    for f in range(FRAMES):
        video.write(draw(f, rng))
    video.release()
    with (folder / "marks.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["clip", "frame", "status", "x", "y"])
        writer.writerows(["practice", f, "ball", *ball_at(f)] for f in range(FRAMES))

    patches.main(["marks", "--marks", str(folder / "marks.csv"), "--clips", str(folder), "--out", str(folder / "list.csv")])
    patches.main(["cut", "--list", str(folder / "list.csv"), "--clips", str(folder), "--out", str(folder / "patches")])
    history = fit(folder / "patches", None, folder / "practice.pth", epochs=epochs, lr=3e-3)
    export.export(folder / "practice.pth", folder / "practice.onnx")

    net, found = BallNet(folder / "practice.onnx"), 0
    fresh = [f + 0.5 for f in range(5, 45, 4)]  # moments the video does not contain
    for f in fresh:
        boxes, scores = net.detect(draw(f, rng), (0, 0, WIDTH, HEIGHT))
        if len(scores):
            centre = (boxes[0, :2] + boxes[0, 2:]) / 2
            found += bool(np.hypot(*(centre - ball_at(f))) <= 8)
    return {"loss_first": history[0]["loss"], "loss_last": history[-1]["loss"], "found": found, "of": len(fresh)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--threads", type=int, help="processor threads; fewer keeps the PC usable")
    args = parser.parse_args(argv)
    if args.threads:
        import torch

        torch.set_num_threads(args.threads)
    t0 = time.time()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        result = practice(Path(folder))
    print(f"\nloss {result['loss_first']:.2f} -> {result['loss_last']:.2f}; drawn balls found "
          f"{result['found']} of {result['of']}; {time.time() - t0:.0f} s")
    if result["loss_last"] >= result["loss_first"]:
        print("The loss did not fall, so the training did not work on this PC. Tell the lead what it printed.")
        return 1
    print("Every step works on this PC. Next: the real pictures, see ml/vision/train/README.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

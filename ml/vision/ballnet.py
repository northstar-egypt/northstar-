"""Ball candidates from FootAndBall, a ball detector fine-tuned on SoccerTrack, in place of YOLOX's.

    python -m ml.vision.ballnet --video CLIP.mp4 --model fab_r6b.onnx --cache CLIP_det25_60s.npz \\
        --region 0,40,4096,800 --out CLIP_fab_60s.npz
    python -m ml.vision.ball --cache CLIP_fab_60s.npz --floor 0.3 ...    (as before)

It reads track.py's detections cache, runs the ball model on the same frames, and writes a copy
of the cache whose ball candidates (`k<frame>`, `q<frame>`) are FootAndBall's. Players are
untouched, so ball.py runs on it unchanged. Use `--floor 0.3` there: this model scores far more
weak peaks than YOLOX, and 0.3 was chosen on training minutes before grading.

The model (ONNX, about 0.7 MB, MIT licence like FootAndBall) is a release asset of this repo and
stays outside the repository, like YOLOX. Input: the region as normalised RGB, any size (padded
to a multiple of 32). Output: a ball probability for every 4x4 pixel cell; candidates are the
local peaks. Training and grading: ml/vision/README.md.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
CELL = 4  # output pixels per cell


def peaks(prob: np.ndarray, low: float = 0.05, keep: int = 20) -> tuple[np.ndarray, np.ndarray]:
    """Cells that are a local maximum (3x3) and at least `low`, the `keep` strongest.
    Returns cell centres in region pixels (n, 2) and their scores."""
    import cv2

    top = (prob == cv2.dilate(prob, np.ones((3, 3), np.uint8))) & (prob >= low)
    ys, xs = np.nonzero(top)
    scores = prob[ys, xs]
    order = np.argsort(-scores)[:keep]
    centres = np.stack([xs[order] * CELL + (CELL - 1) / 2, ys[order] * CELL + (CELL - 1) / 2], 1)
    return centres.astype(np.float32), scores[order].astype(np.float32)


class BallNet:
    def __init__(self, model_path: str | Path) -> None:
        import onnxruntime as ort

        wanted = ["DmlExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"]
        self.session = ort.InferenceSession(str(model_path),
                                            providers=[p for p in wanted if p in ort.get_available_providers()])

    def detect(self, frame_bgr: np.ndarray, region: tuple[int, int, int, int]) -> tuple[np.ndarray, np.ndarray]:
        """Ball candidates in one frame: boxes (n, 4) in frame pixels, 8 px wide, and scores."""
        import cv2

        x1, y1, x2, y2 = region
        crop = cv2.cvtColor(frame_bgr[y1:y2, x1:x2], cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        h, w = crop.shape[:2]
        img = np.zeros(((h + 31) // 32 * 32, (w + 31) // 32 * 32, 3), np.float32)
        img[:h, :w] = (crop - MEAN) / STD
        prob = self.session.run(None, {"image": img.transpose(2, 0, 1)[None]})[0][0]
        centres, scores = peaks(prob)
        centres += np.array([x1, y1], np.float32)
        boxes = np.concatenate([centres - 4, centres + 4], 1)
        return boxes, scores


def run(video: Path, model: Path, cache_path: Path, region: tuple[int, int, int, int]) -> dict:
    import cv2

    cache = dict(np.load(cache_path))
    frames = set(int(k[1:]) for k in cache if k.startswith("b"))
    net = BallNet(model)
    cap = cv2.VideoCapture(str(video))
    out = {k: v for k, v in cache.items() if k[0] not in "kq"}
    f, last = 0, max(frames)
    while f <= last:
        if not cap.grab():
            break
        if f in frames:
            ok, frame = cap.retrieve()
            if not ok:
                break
            out[f"k{f}"], out[f"q{f}"] = net.detect(frame, region)
        f += 1
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--cache", required=True, type=Path, help="track.py's detections cache (.npz)")
    parser.add_argument("--region", required=True, help="x1,y1,x2,y2: the same region track.py searched")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    region = tuple(int(v) for v in args.region.split(","))
    out = run(args.video, args.model, args.cache, region)  # type: ignore[arg-type]
    np.savez_compressed(args.out, **out)
    n = sum(1 for k in out if k.startswith("q"))
    print(f"ball candidates for {n} frames -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

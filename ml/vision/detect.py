"""Find people in a video frame with YOLOX (Apache-2.0) on ONNX Runtime, no PyTorch.

What it is for: the first step of NorthStar making its own match data from one fixed camera.
A whole-pitch camera makes players small (often 20 to 40 pixels tall in 4K), and the model
looks at 640 by 640 pixels, so the frame is cut into overlapping tiles at full resolution,
each tile is searched, and the boxes are merged. Only the COCO class "person" is kept.

The model file is downloaded once, outside the repository:
    https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

INPUT = 640
STRIDES = (8, 16, 32)
PERSON = 0


@dataclass(frozen=True)
class Detections:
    boxes: np.ndarray  # n by 4, x1 y1 x2 y2 in frame pixels
    scores: np.ndarray  # n


def _grids() -> tuple[np.ndarray, np.ndarray]:
    grids, strides = [], []
    for s in STRIDES:
        n = INPUT // s
        xv, yv = np.meshgrid(np.arange(n), np.arange(n))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((n * n, 1), s))
    return np.concatenate(grids).astype(np.float32), np.concatenate(strides).astype(np.float32)


_GRID, _STRIDE = _grids()


def decode(raw: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """YOLOX's raw output (8400 by 85) as person boxes (x1 y1 x2 y2, model pixels) and scores."""
    xy = (raw[:, :2] + _GRID) * _STRIDE
    wh = np.exp(raw[:, 2:4]) * _STRIDE
    scores = raw[:, 4] * raw[:, 5 + PERSON]
    boxes = np.concatenate([xy - wh / 2, xy + wh / 2], axis=1)
    return boxes, scores


def nms(boxes: np.ndarray, scores: np.ndarray, iou: float = 0.45) -> np.ndarray:
    """Indices kept by non-maximum suppression, best first."""
    order = np.argsort(-scores)
    keep = []
    area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    while order.size:
        i = order[0]
        keep.append(i)
        rest = order[1:]
        x1 = np.maximum(boxes[i, 0], boxes[rest, 0])
        y1 = np.maximum(boxes[i, 1], boxes[rest, 1])
        x2 = np.minimum(boxes[i, 2], boxes[rest, 2])
        y2 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
        overlap = inter / (area[i] + area[rest] - inter + 1e-9)
        order = rest[overlap < iou]
    return np.array(keep, dtype=int)


def tiles(width: int, height: int, size: int = INPUT, overlap: int = 96) -> list[tuple[int, int]]:
    """Top-left corners of overlapping size-by-size tiles covering the frame."""
    def starts(total: int) -> list[int]:
        if total <= size:
            return [0]
        step = size - overlap
        out = list(range(0, total - size, step))
        return out + [total - size]

    return [(x, y) for y in starts(height) for x in starts(width)]


class PersonDetector:
    def __init__(self, model_path: str, threshold: float = 0.3) -> None:
        import onnxruntime as ort

        # The graphics card when an ONNX Runtime build for it is installed (onnxruntime-directml on
        # Windows, onnxruntime-gpu with CUDA), otherwise the processor. Same results either way.
        available = ort.get_available_providers()
        wanted = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in available]
        self.session = ort.InferenceSession(model_path, providers=[*wanted, "CPUExecutionProvider"])
        self.device = self.session.get_providers()[0]
        self.input = self.session.get_inputs()[0].name
        self.threshold = threshold

    def detect(self, frame: np.ndarray, region: tuple[int, int, int, int] | None = None) -> Detections:
        """People in a BGR frame. `region` (x1, y1, x2, y2) limits the search to the pitch."""
        x0, y0, x1, y1 = region or (0, 0, frame.shape[1], frame.shape[0])
        crop = frame[y0:y1, x0:x1]
        h, w = crop.shape[:2]
        corners = tiles(w, h)
        batch = np.full((len(corners), 3, INPUT, INPUT), 114, dtype=np.float32)
        for k, (tx, ty) in enumerate(corners):
            piece = crop[ty:ty + INPUT, tx:tx + INPUT]
            batch[k, :, :piece.shape[0], :piece.shape[1]] = piece.transpose(2, 0, 1)
        all_boxes, all_scores = [], []
        for k, (tx, ty) in enumerate(corners):
            raw = self.session.run(None, {self.input: batch[k:k + 1]})[0][0]
            boxes, scores = decode(raw)
            keep = scores >= self.threshold
            # A player cut by a tile's inner edge is whole in the overlapping neighbour tile, so
            # the cut box is dropped (it would otherwise survive as a second, partial box).
            margin = 2.0
            inner = np.array([tx > 0, ty > 0, tx + INPUT < w, ty + INPUT < h])
            cut = ((boxes[:, 0] <= margin) & inner[0]) | ((boxes[:, 1] <= margin) & inner[1])                 | ((boxes[:, 2] >= INPUT - margin) & inner[2]) | ((boxes[:, 3] >= INPUT - margin) & inner[3])
            keep &= ~cut
            all_boxes.append(boxes[keep] + np.array([tx + x0, ty + y0, tx + x0, ty + y0]))
            all_scores.append(scores[keep])
        boxes = np.concatenate(all_boxes) if all_boxes else np.zeros((0, 4))
        scores = np.concatenate(all_scores) if all_scores else np.zeros(0)
        if not len(scores):
            return Detections(np.zeros((0, 4), np.float32), np.zeros(0, np.float32))
        kept = nms(boxes, scores)
        return Detections(boxes[kept].astype(np.float32), scores[kept].astype(np.float32))

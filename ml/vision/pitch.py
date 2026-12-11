"""Screen pixels to pitch metres for one fixed camera.

A calibration is a JSON object of pitch points marked once per camera: keys "(x,y)" in metres
(x 0 to 105 along the pitch, y 0 to 68 across, origin at a corner), values [u, v] in pixels.
This is the format of SoccerTrack v2's per-match keypoints (raw/<match>_keypoints.json).

The mapping is a homography for the overall perspective plus a thin-plate spline on what the
homography leaves over: a stitched panorama bends straight lines, which no single homography
can follow. On SoccerTrack clip 118577 (65 marked points, each left out in turn) the median error
is 1.1 m against 6.5 m for the homography alone; see ml/vision/README.md. It needs points along
all the lines: fitted on 14 corner and box points only, the median error is 5.2 m.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

PITCH_LENGTH, PITCH_WIDTH = 105.0, 68.0


def read_keypoints(path: str | Path) -> tuple[np.ndarray, np.ndarray]:
    """(pixels n by 2, metres n by 2) from a calibration file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    pixels, metres = [], []
    for key, (u, v) in raw.items():
        x, y = (float(s) for s in key.strip("() ").split(","))
        metres.append((x, y))
        pixels.append((float(u), float(v)))
    return np.array(pixels), np.array(metres)


class PitchMap:
    def __init__(self, pixels: np.ndarray, metres: np.ndarray, smoothing: float = 1.0) -> None:
        import cv2
        from scipy.interpolate import RBFInterpolator

        pixels, metres = np.asarray(pixels, float), np.asarray(metres, float)
        if len(pixels) < 4:
            raise ValueError("a pitch map needs at least 4 marked points")
        self._h, _ = cv2.findHomography(pixels, metres, 0)
        self._rest = RBFInterpolator(pixels, metres - self._homography(pixels),
                                     kernel="thin_plate_spline", smoothing=smoothing)

    @classmethod
    def from_file(cls, path: str | Path) -> PitchMap:
        return cls(*read_keypoints(path))

    def _homography(self, pixels: np.ndarray) -> np.ndarray:
        import cv2

        return cv2.perspectiveTransform(pixels.reshape(-1, 1, 2).astype(np.float64), self._h).reshape(-1, 2)

    def to_metres(self, pixels: np.ndarray) -> np.ndarray:
        """Pixels (n by 2) to pitch metres (n by 2)."""
        pixels = np.asarray(pixels, float).reshape(-1, 2)
        if not len(pixels):
            return np.zeros((0, 2))
        return self._homography(pixels) + self._rest(pixels)


def feet(boxes: np.ndarray) -> np.ndarray:
    """Bottom centre of each box (x1, y1, x2, y2): where the player stands."""
    boxes = np.asarray(boxes, float).reshape(-1, 4)
    return np.stack([(boxes[:, 0] + boxes[:, 2]) / 2, boxes[:, 3]], axis=1)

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


class CameraMap:
    """The same mapping for a coach's own camera, from the few points a coach can click.

    `PitchMap` was made for 65 careful marks on a stitched panorama. With 7 to 19 clicks its spline
    follows every small slip of the hand. This is an ordinary camera instead: a homography and one
    number for how much the lens bends lines, fitted so the marks land where they were clicked, in
    pixels. Measured in ml/vision/README.md, "A coach's marks".
    """

    MIN_POINTS = 7  # 14 numbers for 9 unknowns

    def __init__(self, pixels: np.ndarray, metres: np.ndarray) -> None:
        import cv2
        from scipy.optimize import least_squares

        pixels, metres = np.asarray(pixels, float), np.asarray(metres, float)
        if len(pixels) < self.MIN_POINTS:
            raise ValueError(f"a camera map needs at least {self.MIN_POINTS} marked points")
        self._centre = np.array([(pixels[:, 0].min() + pixels[:, 0].max()) / 2, pixels[:, 1].mean()])
        self._scale = np.ptp(pixels[:, 0]) / 2
        self._middle, self._size = metres.mean(axis=0), np.ptp(metres[:, 0]) / 2
        seen, marks = (pixels - self._centre) / self._scale, (metres - self._middle) / self._size

        def miss(q: np.ndarray) -> np.ndarray:
            out = _bend(_apply(np.append(q[:8], 1).reshape(3, 3), marks), q[8]) - seen
            return np.clip(np.nan_to_num(out, nan=1e3, posinf=1e3, neginf=-1e3), -1e3, 1e3).ravel()

        fits = []
        for bend in (0.0, -0.15, 0.15):
            h, _ = cv2.findHomography(marks, _straighten(seen, bend), 0)
            if h is not None and abs(h[2, 2]) > 1e-9:
                fits.append(least_squares(miss, np.append((h / h[2, 2]).ravel()[:8], bend), x_scale="jac",
                                          max_nfev=200))
        if not fits:
            raise ValueError("the marked points do not make a pitch")
        best = min(fits, key=lambda f: f.cost)
        self._bend = float(best.x[8])
        self._back = np.linalg.inv(np.append(best.x[:8], 1).reshape(3, 3))
        off = np.linalg.norm(self.to_metres(pixels) - metres, axis=1)
        # Median miss at the marks in metres, scaled up for the 9 numbers fitted to them.
        self.error_m = float(np.median(off) * np.sqrt(2 * len(pixels) / (2 * len(pixels) - 9)))

    @classmethod
    def from_file(cls, path: str | Path) -> CameraMap:
        return cls(*read_keypoints(path))

    def to_metres(self, pixels: np.ndarray) -> np.ndarray:
        """Pixels (n by 2) to pitch metres (n by 2)."""
        pixels = np.asarray(pixels, float).reshape(-1, 2)
        if not len(pixels):
            return np.zeros((0, 2))
        straight = _straighten((pixels - self._centre) / self._scale, self._bend)
        return _apply(self._back, straight) * self._size + self._middle


def _apply(h: np.ndarray, points: np.ndarray) -> np.ndarray:
    out = np.c_[points, np.ones(len(points))] @ h.T
    return out[:, :2] / out[:, 2:]


def _straighten(points: np.ndarray, bend: float) -> np.ndarray:
    """What a lens without bend would have seen (the division model)."""
    return points / (1 + bend * (points ** 2).sum(axis=1, keepdims=True))


def _bend(points: np.ndarray, bend: float) -> np.ndarray:
    """The inverse of `_straighten`."""
    r2 = (points ** 2).sum(axis=1, keepdims=True)
    return points * 2 / (1 + np.sqrt(np.maximum(1 - 4 * bend * r2, 1e-9)))


def main(argv: list[str] | None = None) -> int:
    """Print how far a camera map misses its own marks, before hours of tracking rest on it."""
    import argparse

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--points", required=True, type=Path, help="a coach's marks, in the calibration format")
    args = parser.parse_args(argv)
    print(json.dumps({"map_error_m": round(CameraMap.from_file(args.points).error_m, 2)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

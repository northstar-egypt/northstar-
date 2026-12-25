"""Screen pixels to pitch metres for one fixed camera.

A calibration is a JSON object of pitch points marked once per camera: keys "(x,y)" in metres
(x 0 to 105 along the pitch, y 0 to 68 across, origin at a corner), values [u, v] in pixels.
This is the format of SoccerTrack v2's per-match keypoints (raw/<match>_keypoints.json).

Three maps, measured in ml/vision/README.md, "Pitch map":
- `PanoramaMap`, for a wide video stitched from fixed cameras (20 marks or more). What stats.py and
  ball.py use: 0.5 m median error between the marks.
- `CameraMap`, for a coach's ordinary camera and 7 or more clicks (`stats.py --few-marks`).
- `PitchMap`, the first version: a homography plus a spline. Right at the marks, 1.6 m off between
  them. Kept to compare against, and for tools/ball_marker, so its picks can be made again.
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


class PanoramaMap:
    """The mapping for a wide video stitched from cameras standing in one place.

    A stitched panorama puts equal angles at equal distances, so this fits where the camera stands
    and points (9 numbers), and a very stiff spline takes up what the stitching bent on top of it.
    `PitchMap` instead starts from a flat homography and asks its spline to do the bending, which
    holds at the marks and drifts between them. Compared in ml/vision/README.md, "Pitch map".
    """

    STIFFNESS = 30_000.0
    MIN_POINTS = 20

    def __init__(self, pixels: np.ndarray, metres: np.ndarray) -> None:
        from scipy.interpolate import RBFInterpolator
        from scipy.optimize import least_squares

        pixels, metres = np.asarray(pixels, float), np.asarray(metres, float)
        if len(pixels) < self.MIN_POINTS:
            raise ValueError(f"a panorama map needs at least {self.MIN_POINTS} marked points")
        wide, middle = np.ptp(pixels[:, 0]), metres.mean(axis=0)

        fits = []
        for rows_are_heights in (False, True):  # equal angles down the picture, or a cylinder

            def miss(q: np.ndarray, tall: bool = rows_are_heights) -> np.ndarray:
                out = _panorama_pixels(q, metres, tall) - pixels
                return np.clip(np.nan_to_num(out, nan=1e3), -1e4, 1e4).ravel()

            for back in (45, 60):
                for high in (6, 14):
                    start = [middle[0], -(middle[1] + back), high, 0.3, 0, 0, 0.4 * wide, pixels[:, 0].mean(),
                             pixels[:, 1].min() - 0.05 * wide]
                    fit = least_squares(miss, start, x_scale=[10, 10, 5, 0.1, 0.1, 0.1, 300, 200, 200],
                                        loss="soft_l1", f_scale=3, max_nfev=400)
                    fits.append((fit.cost, rows_are_heights, fit.x))
        _, self._tall, self.camera = min(fits, key=lambda f: f[0])
        self._rest = RBFInterpolator(pixels, metres - self._ground(pixels), kernel="thin_plate_spline",
                                     smoothing=self.STIFFNESS)

    @classmethod
    def from_file(cls, path: str | Path) -> PanoramaMap:
        return cls(*read_keypoints(path))

    def _ground(self, pixels: np.ndarray) -> np.ndarray:
        """Where the line of sight through each pixel meets the grass."""
        from scipy.spatial.transform import Rotation

        q = self.camera
        across, up = (pixels[:, 0] - q[7]) / q[6], -(pixels[:, 1] - q[8]) / q[6]
        if self._tall:
            up = np.arctan(up)
        ray = np.c_[np.sin(across) * np.cos(up), np.cos(across) * np.cos(up), np.sin(up)]
        ray = ray @ Rotation.from_rotvec(q[3:6]).as_matrix()
        # a pixel at or above the horizon meets no grass: put it hundreds of metres off the pitch
        reach = -q[2] / np.minimum(ray[:, 2], -0.01)
        return np.c_[q[0] + reach * ray[:, 0], -(q[1] + reach * ray[:, 1])]

    def to_metres(self, pixels: np.ndarray) -> np.ndarray:
        """Pixels (n by 2) to pitch metres (n by 2)."""
        pixels = np.asarray(pixels, float).reshape(-1, 2)
        if not len(pixels):
            return np.zeros((0, 2))
        return self._ground(pixels) + self._rest(pixels)


def _panorama_pixels(q: np.ndarray, metres: np.ndarray, tall: bool) -> np.ndarray:
    """Where a panorama camera q (place 3, turn 3, pixels per radian, centre 2) sees pitch points."""
    from scipy.spatial.transform import Rotation

    ray = np.c_[metres[:, 0], -metres[:, 1], np.zeros(len(metres))] - q[:3]
    ray = ray @ Rotation.from_rotvec(q[3:6]).as_matrix().T
    across = np.arctan2(ray[:, 0], ray[:, 1])
    down = np.arctan2(-ray[:, 2], np.hypot(ray[:, 0], ray[:, 1]))
    return np.c_[across, np.tan(down) if tall else down] * q[6] + q[7:9]


def picture_grid(pitch: PanoramaMap | CameraMap, frame: tuple[int, int], size: tuple[float, float],
                 every: float = 2.5, margin: float = 5.0) -> dict:
    """Where the grass is in the picture: the pixel of a point every `every` metres, to `margin`
    outside the lines. The screen draws rings and paths on the video by reading between them.

    `x` and `y` are [first metre, metres between points, how many]; `pixels` runs along x first,
    null where the point cannot be placed. The maps only go from picture to pitch, so each point is
    searched for: the nearest of a coarse grid of pixels, then Newton steps."""
    axes = [np.linspace(-margin, s + margin, int(np.ceil((s + 2 * margin) / every)) + 1) for s in size]
    want = np.stack(np.meshgrid(*axes), axis=-1).reshape(-1, 2)
    w, h = frame
    look = np.stack(np.meshgrid(np.linspace(-0.05 * w, 1.05 * w, 111), np.linspace(-0.05 * h, 1.05 * h, 61)),
                    axis=-1).reshape(-1, 2)
    there = pitch.to_metres(look)
    at = look[np.array([np.argmin(((there - p) ** 2).sum(axis=1)) for p in want])]
    for _ in range(25):
        off = pitch.to_metres(at) - want
        slope = np.stack([pitch.to_metres(at + d) - pitch.to_metres(at - d) for d in np.eye(2)], axis=2) / 2
        flat = np.abs(np.linalg.det(slope)) < 1e-9
        slope[flat] = np.eye(2)
        move = np.linalg.solve(slope, off[..., None])[..., 0]
        far = np.linalg.norm(move, axis=1, keepdims=True)
        at = at - move * np.minimum(1, 100 / np.maximum(far, 1e-9))
    found = np.linalg.norm(pitch.to_metres(at) - want, axis=1) < 0.05
    return {"frame": [int(w), int(h)],
            **{k: [round(float(a[0]), 3), round(float(a[1] - a[0]), 5), len(a)] for k, a in zip("xy", axes)},
            "pixels": [[round(float(u), 1), round(float(v), 1)] if ok else None for (u, v), ok in zip(at, found)]}


def left_out_errors(kind: type, pixels: np.ndarray, metres: np.ndarray) -> np.ndarray:
    """Error in metres at each mark, with every mark in its line across the pitch left out of the fit."""
    off = np.zeros(len(pixels))
    for x in np.unique(metres[:, 0]):
        out = metres[:, 0] == x
        off[out] = np.linalg.norm(kind(pixels[~out], metres[~out]).to_metres(pixels[out]) - metres[out], axis=1)
    return off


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

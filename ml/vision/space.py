"""Who would get there first: which team owns each patch of grass at a moment.

Everybody keeps their speed for the time it takes to react, then runs straight to the place at a steady pace
(the usual simple model of pitch control). The team whose first player arrives earlier owns the patch, and how
much earlier says how surely. Graded by who really got the ball on annotated passes: `GRADED`, from
evaluate_space.py.
"""

from __future__ import annotations

import numpy as np

from ml.vision.reading import positions

REACT_S = 0.7
RUN_MS = 5.0
SPREAD_S = 0.45  # arrival times this far apart are 73% to 27%
CELL_M = 3.0
LEVELS = "0123456789abcdefghijklmnopqrstuvwxyz"
# evaluate_space.py on ten 4-minute clips; the screen shows these.
GRADED = {"passes": 323, "owner_got_it": 0.923, "closest_got_it": 0.892}


def arrival(replay: dict, t: float, points: np.ndarray) -> dict[int, np.ndarray]:
    """team -> seconds until its first player could be at each point. Teams with nobody in the tracks are absent."""
    here = positions(replay, t)
    before, after = positions(replay, t - 0.4), positions(replay, t + 0.4)
    out: dict[int, np.ndarray] = {}
    for team in {p["team"] for p in here.values()}:
        times = []
        for track, p in here.items():
            if p["team"] != team:
                continue
            a, b = before.get(track, p)["xy"], after.get(track, p)["xy"]
            over = 0.4 * ((track in before) + (track in after))
            v = (np.asarray(b) - a) / over if over else np.zeros(2)
            v = v * min(1.0, 9.0 / max(1e-6, float(np.hypot(*v))))
            times.append(REACT_S + np.hypot(*(points - (np.asarray(p["xy"]) + v * REACT_S)).T) / RUN_MS)
        out[team] = np.min(times, axis=0)
    return out


def owned(replay: dict, t: float, points: np.ndarray) -> np.ndarray | None:
    """How surely team 0 would be at each point first, 0 to 1. None when a team is not in the tracks."""
    first = arrival(replay, t, points)
    if len(first) < 2:
        return None
    return 1 / (1 + np.exp(-(first[1] - first[0]) / SPREAD_S))


def over_time(replay: dict, size: tuple[float, float], start: float, seconds: float) -> dict:
    """The whole pitch at every sample: one of 36 levels a patch, 0 to 9 then a to z, row by row:
    0 is surely team 1's and z surely team 0's."""
    cols, rows = (max(1, round(v / CELL_M)) for v in size)
    x, y = (np.arange(cols) + 0.5) * size[0] / cols, (np.arange(rows) + 0.5) * size[1] / rows
    points = np.stack([a.ravel() for a in np.meshgrid(x, y)], axis=1)
    step, frames = replay["step"], []
    last = max((t["start"] + len(t["xy"]) for t in replay["tracks"]), default=0)
    first = round(start / step)
    for i in range(first, min(last, first + round(seconds / step) + 1)):
        sure = owned(replay, i * step, points)
        frames.append(None if sure is None else "".join(LEVELS[k] for k in np.minimum(35, (sure * 36).astype(int))))
    return {"cols": cols, "rows": rows, "step": step, "first": first, "frames": frames}

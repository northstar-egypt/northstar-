"""Why a pass opened a team up: what the players around it were doing.

A coach marks one pass on the match video screen: who kicked it and when, and which teammate got it
and when. From the tracked players this answers two questions:

- pressure: how far the nearest defender was from the passer when the ball was kicked;
- pace: how fast the receiver ran, against the defender who was closest to them at the kick.

The coach marks the pass because our ball detector is not good enough to find these moments by
itself (README, "Why a pass opened a team up"). An answer the tracks cannot give is None, never a
guess. Only numpy is needed: the API calls `explain` (apps/api/app/routers/video.py), and
evaluate_moments.py grades the same function.

The tracks come from the report's `replay` block (`replay_block`): every tracked player at a fixed
step, smoothed over a second, with holes of up to a second filled in and longer ones left empty.
"""

from __future__ import annotations

import numpy as np

FILL_SECONDS = 1.0  # a longer hole in a track stays a hole
SMOOTH_STEPS = 2  # on each side: one second at 5 samples a second
OFF_PITCH_M = 8.0  # further out than this is a bad box, not a player
FREE_M = 3.0  # nobody within this of the passer at the kick: no pressure
FASTER_KMH = 3.0  # the receiver this much faster than the defender: could not be caught
AFTER_SECONDS = 1.0  # the run is timed until this long after the ball arrived
MAX_SPEED = 10.5  # m/s; faster is a track that jumped to someone else
MAX_PASS_SECONDS = 8.0

# How often each answer is the one the hand-made tracks give, marked as roughly as a coach would
# (evaluate_moments.py, ten 4-minute clips). The screen shows these next to the answers.
GRADED = {"passes": 111, "pressure_agrees": 0.87, "pace_agrees": 0.857, "pace_answered": 0.64}


def on_grid(seconds: np.ndarray, xy: np.ndarray, grid: np.ndarray, step: float) -> np.ndarray:
    """One track's positions at the grid's times, smoothed; NaN where it was not seen."""
    out = np.stack([np.interp(grid, seconds, xy[:, k]) for k in (0, 1)], axis=1)
    after = np.searchsorted(seconds, grid - 1e-6)
    left = seconds[np.clip(after - 1, 0, len(seconds) - 1)]
    right = seconds[np.clip(after, 0, len(seconds) - 1)]
    on_sample = np.abs(right - grid) < step / 2
    out[(grid < seconds[0] - 1e-6) | (grid > seconds[-1] + 1e-6)
        | ((right - left > FILL_SECONDS + 1e-6) & ~on_sample)] = np.nan
    seen = ~np.isnan(out[:, 0])
    total = np.zeros_like(out)
    count = np.zeros(len(out))
    for k in range(-SMOOTH_STEPS, SMOOTH_STEPS + 1):
        a, b = max(0, k), len(out) + min(0, k)
        total[a - k:b - k] += np.where(seen[a:b, None], out[a:b], 0.0)
        count[a - k:b - k] += seen[a:b]
    return np.where(seen[:, None], total / np.maximum(count, 1)[:, None], np.nan)


def replay_block(tracks: dict, step: float, size: tuple[float, float]) -> dict:
    """Every tracked player over time, from stats.py's Series, small enough to keep in the report.
    `start` is a track's first sample; `xy` runs from there, null where the player was not seen."""
    known = {k: s for k, s in tracks.items() if s.team >= 0 and len(s.seconds)}
    if not known:
        return {"step": round(step, 3), "tracks": []}
    grid = np.arange(0, max(float(s.seconds[-1]) for s in known.values()) + step / 2, step)
    out = []
    for track, s in sorted(known.items()):
        xy = on_grid(s.seconds, s.xy, grid, step)
        off = (xy < -OFF_PITCH_M).any(axis=1) | (xy > np.array(size) + OFF_PITCH_M).any(axis=1)
        xy[off] = np.nan
        seen = np.flatnonzero(~np.isnan(xy[:, 0]))
        if not len(seen):
            continue
        part = xy[seen[0]:seen[-1] + 1]
        out.append({"track": int(track), "team": int(s.team), "role": s.role, "start": int(seen[0]),
                    "xy": [None if np.isnan(p[0]) else [round(float(p[0]), 1), round(float(p[1]), 1)] for p in part]})
    return {"step": round(step, 3), "tracks": out}


def window(replay: dict, start: float, seconds: float) -> list[dict]:
    """The tracks between two times, in the replay block's own shape."""
    first = max(0, round(start / replay["step"]))
    last = round((start + seconds) / replay["step"])
    out = []
    for t in replay["tracks"]:
        a, b = max(first, t["start"]), min(last + 1, t["start"] + len(t["xy"]))
        if a < b:
            out.append({**t, "start": a, "xy": t["xy"][a - t["start"]:b - t["start"]]})
    return out


def _speed(xy: np.ndarray, a: int, b: int, step: float) -> float | None:
    """Top speed between two samples, m/s, each measured over one second. None when the player was
    lost for part of it, or when the number is not a human one."""
    span = max(1, round(1.0 / step))
    piece = xy[max(0, a - span // 2):b + 1 + span // 2]
    if len(piece) <= span or np.isnan(piece).any():
        return None
    top = float(np.linalg.norm(piece[span:] - piece[:-span], axis=1).max() / (span * step))
    return top if top <= MAX_SPEED else None


def explain(replay: dict, passer: int, receiver: int, kick: float, arrive: float) -> dict:
    """What the players around one pass, from track to track, were doing. `pressure` and `pace` are
    None when the tracks cannot say. Raises ValueError on what is not a pass."""
    if not 0 < arrive - kick <= MAX_PASS_SECONDS:
        raise ValueError(f"The ball has to arrive after the kick, within {MAX_PASS_SECONDS:.0f} seconds.")
    team = {t["track"]: t["team"] for t in replay["tracks"]}
    if passer not in team or receiver not in team:
        raise ValueError("That player is not in this clip.")
    if passer == receiver or team[passer] != team[receiver]:
        raise ValueError("A pass goes to another player of the same team.")
    step = replay["step"]
    pad = 2.0  # seconds kept around the pass
    at0 = max(0, round((kick - pad) / step))
    n = round((arrive + AFTER_SECONDS + pad) / step) - at0 + 1
    a, b = round(kick / step) - at0, round(arrive / step) - at0
    runs, defenders = {}, []
    for t in window(replay, at0 * step, (n - 1) * step):
        xy = np.full((n, 2), np.nan)
        for i, p in enumerate(t["xy"], start=t["start"] - at0):
            if p is not None and 0 <= i < n:
                xy[i] = p
        runs[t["track"]] = xy
        if t["team"] != team[passer] and t["role"] == "player":
            defenders.append(t["track"])

    def nearest(who: int):
        """The defender closest to a player at the kick: (metres, track)."""
        if who not in runs or np.isnan(runs[who][a, 0]):
            return None
        seen = [(float(np.hypot(*(runs[d][a] - runs[who][a]))), d) for d in defenders if not np.isnan(runs[d][a, 0])]
        return min(seen) if seen else None

    closest = nearest(passer)
    pressure = None if closest is None else {
        "track": closest[1], "metres": round(closest[0], 1), "free": closest[0] > FREE_M}

    pace = None
    marker = nearest(receiver)
    if marker is not None:
        end = b + round(AFTER_SECONDS / step)
        fast, chase = (_speed(runs[who], a, end, step) for who in (receiver, marker[1]))
        if fast is not None and chase is not None:
            pace = {"track": receiver, "kmh": round(fast * 3.6, 1), "defender": marker[1],
                    "defender_kmh": round(chase * 3.6, 1), "metres_apart": round(marker[0], 1),
                    "faster": (fast - chase) * 3.6 > FASTER_KMH}
    return {"pressure": pressure, "pace": pace}

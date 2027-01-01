"""What every player did without the ball, and when they sprinted, with nobody clicking anything.

Both come from the players' tracks alone, so they do not depend on finding the ball: `players` gives
each followed player's room and time in the last third, and `sprints` lists the clearest
sprints, so a coach can go straight to them.

evaluate_movement.py grades every number here against the hand-drawn boxes. Runs in behind the last
defender and wide spaces in a back line were tried as well and left out: from our tracks only about half
of the ones listed were real, because one lost defender looks like both. So was the distance run fast,
off by a third.
"""

from __future__ import annotations

import numpy as np

from ml.vision.reading import attacks_right

SPRINT, SPRINT_SECONDS = 7.5, 1.0  # above the 7 m/s of stats.py, so a small error is still a sprint
MAX_SPEED = 10.5  # faster is a track that jumped to someone else
MIN_FOES = 7  # with fewer opponents tracked, the nearest one could simply be missing
MIN_SECONDS = 30.0

# Against the hand-drawn boxes, ten 4-minute clips (evaluate_movement.py). The screen shows these.
GRADED = {"clips": 10, "sprints": 39, "sprints_real": 37, "room_off_m": 0.4}


def _array(track: dict) -> np.ndarray:
    return np.array([(np.nan, np.nan) if p is None else p for p in track["xy"]], float).reshape(-1, 2)


def _speeds(xy: np.ndarray, step: float) -> np.ndarray:
    """Metres a second at each sample, over the second around it."""
    half = max(1, round(0.5 / step))
    out = np.full(len(xy), np.nan)
    if len(xy) > 2 * half:
        out[half:-half] = np.hypot(*(xy[2 * half:] - xy[:-2 * half]).T) / (2 * half * step)
    out[out > MAX_SPEED] = np.nan
    return out


def _nearest(track: dict, xy: np.ndarray, others: list[tuple[dict, np.ndarray]]) -> np.ndarray:
    """How far the nearest opponent was at each sample; not a number when too few were tracked."""
    near, seen = np.full(len(xy), np.inf), np.zeros(len(xy), int)
    for other, theirs in others:
        a = max(track["start"], other["start"])
        b = min(track["start"] + len(xy), other["start"] + len(theirs))
        if a >= b:
            continue
        far = np.hypot(*(theirs[a - other["start"]:b - other["start"]] - xy[a - track["start"]:b - track["start"]]).T)
        here, there = slice(a - track["start"], b - track["start"]), ~np.isnan(far)
        near[here] = np.where(there, np.minimum(near[here], far), near[here])
        seen[here] += there
    return np.where(seen >= MIN_FOES, near, np.nan)


def _directions(replay: dict, size: tuple[float, float]) -> np.ndarray:
    """+1 where team 0 attacks to the right, -1 to the left, 0 unknown, for each sample."""
    n = max((t["start"] + len(t["xy"]) for t in replay["tracks"]), default=0)
    out, every = np.zeros(n), max(1, round(60 / replay["step"]))
    for a in range(0, n, every):
        right = attacks_right(replay, 0, (a + every / 2) * replay["step"], size[0])
        out[a:a + every] = 0 if right is None else 1 if right else -1
    return out


def players(replay: dict, size: tuple[float, float]) -> list[dict]:
    """One row for each player followed for half a minute or more. `room_m` is the usual (median)
    distance to the nearest opponent, `final_third` the share of the time spent in the last third."""
    step, way = replay["step"], _directions(replay, size)
    teams: dict[int, list] = {0: [], 1: []}
    for track in replay["tracks"]:
        if track["role"] == "player":
            teams[track["team"]].append((track, _array(track)))
    out = []
    for team, some in teams.items():
        for track, xy in some:
            seen = ~np.isnan(xy[:, 0])
            if seen.sum() * step < MIN_SECONDS:
                continue
            room = _nearest(track, xy, teams[1 - team])
            room = room[~np.isnan(room)]
            sign = way[track["start"]:track["start"] + len(xy)] * (1 if team == 0 else -1)
            there = seen & (sign != 0)
            final = (np.where(sign > 0, xy[:, 0], size[0] - xy[:, 0]) > size[0] * 2 / 3)[there]
            out.append({
                "track": track["track"], "team": team,
                "room_m": round(float(np.median(room)), 1) if len(room) * step >= MIN_SECONDS else None,
                "final_third": round(float(final.mean()), 2) if there.sum() * step >= MIN_SECONDS else None,
            })
    return sorted(out, key=lambda p: p["track"])


def sprints(replay: dict) -> list[dict]:
    """Every clear sprint, in the order they happened: when it was fastest, who, and how fast."""
    step, out = replay["step"], []
    for track in replay["tracks"]:
        if track["role"] != "player":
            continue
        pace, first = _speeds(_array(track), step), None
        for i, fast in enumerate([*(pace >= SPRINT).tolist(), False]):
            if fast and first is None:
                first = i
            elif not fast and first is not None:
                if (i - first) * step >= SPRINT_SECONDS - 1e-6:
                    top = first + int(np.argmax(pace[first:i]))
                    out.append({"track": track["track"], "team": track["team"], "start": round((track["start"] + first) * step, 1),
                                "t": round((track["start"] + top) * step, 1), "kmh": round(float(pace[top]) * 3.6, 1)})
                first = None
    return sorted(out, key=lambda m: (m["start"], m["track"]))

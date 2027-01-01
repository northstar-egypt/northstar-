"""Moments, passes and shots from StatsBomb's open data, for run_danger_eval.py.

Only the 2022 World Cup is used for danger and passes: it is the one competition in our copy where
the players around every action were recorded ("360" frames; those out of the picture are missing).
Shots come with the players around them in every competition (ml/xg/data.py). The files stay outside
the repository.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np

from ml.danger.model import LENGTH, WIDTH

SECONDS = 10.0
TEST_MATCHES = 20
RESTARTS = {"Corner", "Free Kick", "Throw-in", "Goal Kick", "Kick Off"}
WON = {"Ball Recovery", "Interception"}
KINDS = {"Pass", "Carry", "Ball Receipt*"} | WON
AIM_DEGREES = 12.0


def metres(point) -> tuple[float, float]:
    return point[0] * LENGTH / 120, point[1] * WIDTH / 80


def _seconds(event: dict) -> float:
    h, m, s = event["timestamp"].split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _inside(point, polygon: np.ndarray) -> bool:
    x, y = point
    a, b = polygon, np.roll(polygon, -1, axis=0)
    crosses = (a[:, 1] > y) != (b[:, 1] > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        at = a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return bool((crosses & (x < at)).sum() % 2)


def moments(events: list[dict], frames: list[dict], match: int) -> list[dict]:
    """Every action with the ball in open play that has a frame: where the ball and players were, and
    whether that team shot within ten seconds."""
    around = {f["event_uuid"]: f for f in frames}
    by_id = {e["id"]: e for e in events}
    shots = [(e["period"], _seconds(e), e["team"]["id"]) for e in events
             if e["type"]["name"] == "Shot" and e["period"] < 5 and e["shot"]["type"]["name"] != "Penalty"]
    out = []
    for e in events:
        kind = e["type"]["name"]
        if kind not in KINDS or e["period"] > 4 or e["id"] not in around or "location" not in e:
            continue
        if "ball_receipt" in e or "outcome" in e.get("ball_recovery", {}) or e.get("ball_recovery", {}).get("recovery_failure"):
            continue
        if kind == "Pass" and e["pass"].get("type", {}).get("name") in RESTARTS:
            continue
        seen, ball = around[e["id"]], metres(e["location"])
        area = np.array([metres(p) for p in np.array(seen["visible_area"]).reshape(-1, 2)])
        now = _seconds(e)
        row = {
            "id": e["id"], "match": match, "kind": kind, "ball": ball,
            "mates": [metres(p["location"]) for p in seen["freeze_frame"] if p["teammate"] and not p["actor"] and not p["keeper"]],
            "foes": [metres(p["location"]) for p in seen["freeze_frame"] if not p["teammate"] and not p["keeper"]],
            # Was the camera showing the ground between the ball and the goal?
            "ahead_seen": len(area) > 2 and _inside((min(LENGTH - 1, ball[0] + 20), ball[1] / 2 + WIDTH / 4), area),
            "shot": any(p == e["period"] and t == e["team"]["id"] and 0 <= s - now <= SECONDS for p, s, t in shots),
        }
        if kind == "Pass":
            row["complete"] = "outcome" not in e["pass"]
            row["aim"] = metres(e["pass"]["end_location"])
            row["receipt"] = next((r for r in e.get("related_events", []) if r in by_id
                                   and by_id[r]["type"]["name"] == "Ball Receipt*" and "ball_receipt" not in by_id[r]), None)
        out.append(row)
    return out


def target(row: dict) -> tuple[float, float] | None:
    """The teammate a pass was aimed at: the one nearest its direction. A pass cut out ends where it was
    cut out, so its end alone would give the answer away; its direction does not."""
    mates, ball = np.array(row["mates"]).reshape(-1, 2), np.array(row["ball"])
    way = np.array(row["aim"]) - ball
    if not len(mates) or np.hypot(*way) < 2:
        return None
    to = mates - ball
    turn = np.arctan2(to[:, 1], to[:, 0]) - np.arctan2(way[1], way[0])
    turn = np.abs((turn + np.pi) % (2 * np.pi) - np.pi)
    ok = (turn < np.radians(AIM_DEGREES)) & (np.hypot(to[:, 0], to[:, 1]) > 3)
    if not ok.any():
        return None
    return tuple(mates[ok][turn[ok].argmin()])


def load(folder: Path) -> tuple[list[dict], list[dict]]:
    """(training matches', held-out matches') moments. The split is fixed, by match."""
    comps = json.loads((folder / "competitions.json").read_text(encoding="utf-8"))
    cup = next(c for c in comps if c["competition_name"] == "FIFA World Cup" and c["season_name"] == "2022")
    listed = json.loads((folder / "matches" / str(cup["competition_id"]) / f"{cup['season_id']}.json").read_text(encoding="utf-8"))
    ids = sorted(m["match_id"] for m in listed if (folder / "three-sixty" / f"{m['match_id']}.json").exists())
    random.Random(7).shuffle(ids)
    held, train, test = set(ids[:TEST_MATCHES]), [], []
    for match in ids:
        read = [json.loads((folder / part / f"{match}.json").read_text(encoding="utf-8")) for part in ("events", "three-sixty")]
        (test if match in held else train).extend(moments(*read, match))
    return train, test

"""Reading any moment a person marks on the match video, dangerous or not.

`read` takes who had the ball and when, and what happened next: a pass to a teammate, a run with the
ball, a lost ball, or a shot. It first says whether anything opened up (ml/danger), and only then
what the players did. `freeze` reads a paused moment: each team's shape, the widest space in its back
line, and, when somebody is said to have the ball, who they could pass to.

A click is never exact, so every verdict is asked again with the marks moved about as much as a
person misses by. When the answer changes too often, the verdict is None: not sure. Nothing the
tracks cannot give is guessed.
"""

from __future__ import annotations

import math

import numpy as np

from ml.danger import model
from ml.vision.moments import explain

KINDS = ("pass", "carry", "lost", "shot")
DRAWS, OFF_SECONDS, OFF_M = 40, 0.4, 1.0  # how far a click is off, as moments.py was graded
SURE = 0.8  # the share of those draws that have to agree
MAX_SECONDS = 12.0
SIDES_SECONDS = 150.0  # which way a team attacks is read from this long around the moment
MIN_DEFENDERS = 6  # fewer tracked than this, and a hole in the tracking would look like space
SHAPE_PLAYERS = (8, 10)  # with fewer or more than this tracked, the outline would not be the team's
BACK_LINE = 4
TOO_WIDE_M = 20.0  # a space this wide was a defender we lost two times out of three
LIKELY = 0.75  # a pass at least this likely to arrive is one that was on
# Our tracks and a rough click against the hand-drawn boxes and an exact one, ten 4-minute clips
# (evaluate_reading.py), and what the verdicts were worth on 20 matches (run_danger_eval.py). The screen
# shows these.
GRADED = {"actions": 383, "clicks": 895, "verdict_given": 0.913, "verdict_right": 0.984, "calm_clicks": 721,
          "calm_called_dangerous": 2, "shot_after_opened": 0.275, "shot_after_calm": 0.015}
MIN_OPTION_M = 4.0
FREE_M = 3.0
OFFSIDE_M = 1.0  # the tracks are half a metre out, so level players get the benefit of the doubt


class NotAMoment(ValueError):
    """What was marked cannot be one action. The message is written for the person who marked it."""


def positions(replay: dict, t: float) -> dict[int, dict]:
    """track -> its team, role and place at a moment, between the two nearest samples."""
    out = {}
    for track in replay["tracks"]:
        i = t / replay["step"] - track["start"]
        a, b = math.floor(i + 1e-6), math.ceil(i - 1e-6)
        if a < 0 or b >= len(track["xy"]) or track["xy"][a] is None or track["xy"][b] is None:
            continue
        p, q, f = np.array(track["xy"][a]), np.array(track["xy"][b]), max(0.0, i - a)
        out[track["track"]] = {"team": track["team"], "role": track["role"], "xy": p + (q - p) * f}
    return out


def attacks_right(replay: dict, team: int, t: float, length: float) -> bool | None:
    """Which way a team attacks around a moment. A goalkeeper settles it; without one, the team standing
    further left on average defends the left goal. None when only one team is seen."""
    a, b = round((t - SIDES_SECONDS) / replay["step"]), round((t + SIDES_SECONDS) / replay["step"])
    places: dict[tuple[int, str], list[float]] = {}
    for track in replay["tracks"]:
        some = track["xy"][max(0, a - track["start"]):max(0, b - track["start"])]
        places.setdefault((track["team"], track["role"]), []).extend(p[0] for p in some if p is not None)
    keepers = {k: float(np.median(places[(k, "keeper")])) for k in (0, 1) if places.get((k, "keeper"))}
    if len(keepers) == 2:
        return keepers[team] < keepers[1 - team]
    if keepers:
        (who, x), = keepers.items()
        return (x < length / 2) == (who == team)
    if not places.get((0, "player")) or not places.get((1, "player")):
        return None
    return float(np.mean(places[(team, "player")])) < float(np.mean(places[(1 - team, "player")]))


class _Scene:
    """The players at one moment, turned so that `team` attacks to the right on a 105 by 68 pitch."""

    def __init__(self, replay: dict, t: float, team: int, right: bool, size: tuple[float, float]):
        self.team, self.right, self.size = team, right, size
        self.at = positions(replay, t)
        self.foes = self.turn([p["xy"] for p in self.at.values() if p["team"] != team and p["role"] == "player"])

    def line(self) -> float:
        """Where the last defender but one stood. A keeper we did not see is taken to be the last."""
        keeper = [q["xy"] for q in self.at.values() if q["team"] != self.team and q["role"] == "keeper"]
        deep = np.sort(np.concatenate([self.foes[:, 0], self.turn(keeper)[:, 0] if keeper else [model.LENGTH]]))
        return float(deep[-2])

    def offside(self, p: np.ndarray, ball: np.ndarray) -> bool:
        return bool(p[0] > max(self.line(), ball[0], model.LENGTH / 2) + OFFSIDE_M)

    def line_on_pitch(self) -> float | None:
        """The offside line in the clip's own metres, when enough defenders were followed to trust it."""
        if len(self.foes) < MIN_DEFENDERS or self.line() < model.LENGTH / 2:
            return None
        x = self.line() if self.right else model.LENGTH - self.line()
        return _metres(x * self.size[0] / model.LENGTH)

    def turn(self, xy) -> np.ndarray:
        xy = np.asarray(xy, float).reshape(-1, 2) * (model.LENGTH / self.size[0], model.WIDTH / self.size[1])
        return xy if self.right else np.array([model.LENGTH, model.WIDTH]) - xy

    def where(self, track: int) -> np.ndarray | None:
        return self.turn(self.at[track]["xy"])[0] if track in self.at else None


def _metres(v) -> float:
    return round(float(v), 1)


def _options(scene: _Scene, holder: int) -> list[dict]:
    """Every teammate in the picture: how likely a pass to them was to arrive, and how dangerous they
    would have been with the ball. Best first: likely passes by the danger they lead to."""
    ball = scene.where(holder)
    if ball is None or len(scene.foes) < MIN_DEFENDERS:
        return []
    now, out = model.danger(ball, scene.foes), []
    for track, p in scene.at.items():
        if track == holder or p["team"] != scene.team or p["role"] != "player":
            continue
        to = scene.where(track)
        if float(np.hypot(*(to - ball))) < MIN_OPTION_M:
            continue
        near = float(np.hypot(*(scene.foes - to).T).min())
        out.append({"track": track, "chance": round(model.pass_chance(ball, to, scene.foes), 2),
                    "danger": round(model.danger(to, scene.foes), 3), "space": _metres(near),
                    "offside": scene.offside(to, ball), "metres": _metres(np.hypot(*(to - ball)))})
    for o in out:
        o["on"] = o["chance"] >= LIKELY and not o["offside"]
        o["better"] = o["on"] and o["danger"] - now >= model.FORWARD_RISE
    return sorted(out, key=lambda o: (-o["better"], -o["on"], -o["danger"]))


def _danger_change(replay, first, second, kick, arrive, kind, sides, size, off=(0.0, 0.0, np.zeros(2), np.zeros(2))):
    """(before, after) for the team that matters: the one on the ball, or the one that won it."""
    team = sides["winner"] if kind == "lost" else sides["team"]
    right = sides["right"] if team == sides["team"] else not sides["right"]
    a, b = (_Scene(replay, max(0.0, t), team, right, size) for t in (kick + off[0], arrive + off[1]))
    p, q = a.where(first), b.where(second)
    if q is None or len(b.foes) < MIN_DEFENDERS:
        return None
    after = model.danger(q + off[3], b.foes)
    if kind == "lost":
        return 0.0, after
    if p is None or len(a.foes) < MIN_DEFENDERS:
        return None
    return model.danger(p + off[2], a.foes), after


def _verdict(replay, first, second, kick, arrive, kind, sides, size) -> dict:
    """The answer most of the slightly different clicks give, or None when they do not agree."""
    exact = _danger_change(replay, first, second, kick, arrive, kind, sides, size)
    if exact is None:
        return {"verdict": None, "agree": None, "before": None, "after": None}
    rng, said = np.random.default_rng(0), []
    for _ in range(DRAWS):
        off = (rng.uniform(-OFF_SECONDS, OFF_SECONDS), rng.uniform(-OFF_SECONDS, OFF_SECONDS),
               rng.normal(0, OFF_M, 2), rng.normal(0, OFF_M, 2))
        got = _danger_change(replay, first, second, kick, arrive, kind, sides, size, off)
        if got is not None:
            said.append(_call(kind, *got))
    call = _call(kind, *exact)
    agree = said.count(call) / DRAWS
    return {"verdict": call if agree >= SURE else None, "agree": round(agree, 2),
            "before": None if kind == "lost" else round(exact[0], 3), "after": round(exact[1], 3)}


def _call(kind: str, before: float, after: float) -> str:
    if kind == "lost":
        return "exposed" if after >= model.OPENED else "calm"
    return model.verdict(before, after)


def read(replay: dict, size: tuple[float, float], first: int, kick: float,
         second: int | None = None, arrive: float | None = None) -> dict:
    """One marked action. The second player says which: nobody, a shot; the same one, a run with the
    ball; a teammate, a pass; an opponent, a lost ball."""
    team = {t["track"]: t["team"] for t in replay["tracks"]}
    if first not in team or (second is not None and second not in team):
        raise NotAMoment("That player is not in this clip.")
    if second is None:
        kind = "shot"
    else:
        kind = "carry" if second == first else "pass" if team[second] == team[first] else "lost"
        if arrive is None:
            raise NotAMoment("Mark when it ended as well.")
        if arrive < kick:  # marked backwards: the earlier one is the start
            first, second, kick, arrive = second, first, arrive, kick
        if arrive - kick < replay["step"] / 2:
            raise NotAMoment("Both marks are at the same moment. Move on to when it ended.")
        if arrive - kick > MAX_SECONDS:
            raise NotAMoment(f"That is {arrive - kick:.0f} seconds. Mark one action at a time, up to {MAX_SECONDS:.0f} seconds.")
    right = attacks_right(replay, team[first], kick, size[0])
    sides = {"team": team[first], "winner": 1 - team[first], "right": right}
    scene = _Scene(replay, kick, team[first], bool(right), size)
    ball = scene.where(first)
    out = {"kind": kind, "first": first, "second": second, "kick": kick, "arrive": arrive, "verdict": None,
           "agree": None, "before": None, "after": None, "pressure": None, "pace": None, "options": [], "shot": None,
           "metres": None, "forward": None, "behind_ball": None, "won": None, "attacks_right": right,
           "offside_line": None}
    if right is None:
        return out
    out["offside_line"] = scene.line_on_pitch()
    if ball is not None and len(scene.foes):
        near = min((float(np.hypot(*(scene.turn(p["xy"])[0] - ball))), t) for t, p in scene.at.items()
                   if p["team"] != team[first] and p["role"] == "player")
        out["pressure"] = {"track": near[1], "metres": _metres(near[0]), "free": near[0] > FREE_M}
    if kind == "shot":
        if ball is not None and len(scene.foes) >= MIN_DEFENDERS:
            seen = model.shot_features(ball, scene.foes)
            out["shot"] = {"xg": round(model.shot_chance(ball, scene.foes), 3), "metres": _metres(seen["distance"]),
                           "angle": round(math.degrees(seen["angle"])), "in_the_way": int(seen["in_the_way"])}
            out["options"] = _options(scene, first)
        return out
    out |= _verdict(replay, first, second, kick, arrive, kind, sides, size)
    end = _Scene(replay, arrive, team[first], bool(right), size)
    to = end.where(second)
    if ball is not None and to is not None:
        out["metres"], out["forward"] = _metres(np.hypot(*(to - ball))), _metres(to[0] - ball[0])
    if kind == "pass":
        if arrive - kick <= 8:
            said = explain(replay, first, second, kick, arrive)
            out["pressure"], out["pace"] = said["pressure"], said["pace"]
        out["options"] = _options(scene, first)
    if kind == "lost" and to is not None:
        out["options"] = _options(scene, first)
        ours = end.turn([p["xy"] for p in end.at.values() if p["team"] == team[first] and p["role"] == "player"])
        out["behind_ball"] = int((ours[:, 0] < to[0]).sum())
        out["won"] = _metres(to[0])  # metres from the goal of the team that lost it
    return out


def _hull(points: np.ndarray) -> np.ndarray:
    pts = sorted(map(tuple, points))

    def half(seq):
        line: list = []
        for p in seq:
            while len(line) > 1 and ((line[-1][0] - line[-2][0]) * (p[1] - line[-2][1])
                                     - (line[-1][1] - line[-2][1]) * (p[0] - line[-2][0])) <= 0:
                line.pop()
            line.append(p)
        return line[:-1]

    return np.array(half(pts) + half(pts[::-1]))


def _outfield(at: dict[int, dict], team: int, right: bool, size: tuple[float, float]) -> list[int]:
    """The team's outfield players on the pitch, its deepest first. When no goalkeeper was recognised and
    eleven are standing there, the deepest is the goalkeeper."""
    who = [k for k, p in at.items() if p["team"] == team and p["role"] == "player"
           and (p["xy"] > -1).all() and (p["xy"] < np.array(size) + 1).all()]
    who.sort(key=lambda k: at[k]["xy"][0] * (1 if right else -1))
    keeper = any(p["team"] == team and p["role"] == "keeper" for p in at.values())
    return who[1:] if len(who) == 11 and not keeper else who


def freeze(replay: dict, size: tuple[float, float], t: float, holder: int | None = None) -> dict:
    """A paused moment. Each team with enough players tracked: the outline of its outfield players, how
    wide, deep and big it is, and the widest space between neighbours in its back line. The space is None
    when it is so wide that a lost defender is the likelier reason."""
    teams, options = [], []
    at = positions(replay, t)
    for team in (0, 1):
        right = attacks_right(replay, team, t, size[0])
        if right is None:
            continue
        who = _outfield(at, team, right, size)
        if not SHAPE_PLAYERS[0] <= len(who) <= SHAPE_PLAYERS[1]:
            continue
        xy = np.array([at[k]["xy"] for k in who])
        hull = _hull(xy)
        x, y = hull.T
        back = sorted(who[:BACK_LINE], key=lambda k: at[k]["xy"][1])
        gaps = [(float(at[b]["xy"][1] - at[a]["xy"][1]), a, b) for a, b in zip(back, back[1:])]
        wide = max(gaps)
        teams.append({
            "team": team, "players": len(who), "outline": [[_metres(a), _metres(b)] for a, b in hull],
            "width": _metres(np.ptp(xy[:, 1])), "depth": _metres(np.ptp(xy[:, 0])),
            "area": round(float(abs(x @ np.roll(y, 1) - y @ np.roll(x, 1)) / 2)),
            "back": back,
            "gap": None if wide[0] >= TOO_WIDE_M else {"metres": _metres(wide[0]), "between": [wide[1], wide[2]]},
        })
    danger = right = line = None
    if holder is not None:
        if holder not in at:
            raise NotAMoment("That player was not followed at this moment.")
        team = at[holder]["team"]
        right = attacks_right(replay, team, t, size[0])
        if right is not None:
            scene = _Scene(replay, t, team, right, size)
            options, line = _options(scene, holder), scene.line_on_pitch()
            if len(scene.foes) >= MIN_DEFENDERS:
                danger = round(model.danger(scene.where(holder), scene.foes), 3)
    return {"t": t, "teams": teams, "holder": holder, "danger": danger, "options": options,
            "attacks_right": right if holder is not None else None, "offside_line": line}

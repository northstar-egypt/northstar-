"""Overlooked talent: academy players who stand out on football, for their age and position.

This replaced the late-bloomer rule in the application (docs/decisions/0015). That rule reads
height and growth only, and how tall a boy is says nothing about how well he plays. This one
never reads height: it ranks academy outfield players with the talent pathway model
(ml/pathway/model.py), which reads goals, assists, shots, key passes, passes, tackles, pass
completion, minutes and age, and it lists the top tenth.

The one body check
------------------
A boy recorded younger than he is outplays "his age group" because he is older than it, so a
list like this one is where an age cheat would surface. Players the age rule already suspects
(fraud.detect_age_misrepresentation) are left out, and the next player takes the place. Leaving
the place empty instead was compared on the calibration seeds 101, 202 and 303: it found 7 of
their 29 future professionals against 10.

What the detector does not know is whether anybody has noticed the player. The scout's home
applies that part when it is read, by leaving out players already on a shortlist.

Graded by ml/run_overlooked_eval.py; results in ml/README.md, "Overlooked talent".
"""

from __future__ import annotations

from dataclasses import dataclass

from ml.pathway import model as pm

from . import fraud
from .features import FeatureSet

SHARE = 0.10
# Below this many players a "top tenth" is one or two names picked from very little.
MIN_POOL = 20
NAMES = {
    "goals": "goals", "assists": "assists", "shots": "shots", "key_passes": "key passes",
    "passes_attempted": "passes", "tackles": "tackles",
}


@dataclass(frozen=True)
class Found:
    player_id: str
    rank: int
    pool: int
    reason: str
    points: list[str]


def _peers(r: pm.Row, rs: list[pm.Row]) -> tuple[list[pm.Row], bool]:
    """The players his z scores were taken against, and whether they are his age (as in pm)."""
    group = [o for o in rs if o.sex == r.sex and o.group == r.group]
    same_age = [o for o in group if int(o.age) == int(r.age)]
    return (same_age, True) if len(same_age) >= pm.MIN_COHORT else (group, False)


def _explain(r: pm.Row, rs: list[pm.Row]) -> tuple[str, list[str]]:
    peers, same_age = _peers(r, rs)
    best = sorted(NAMES, key=lambda s: (-r.z[s], s))[:2]
    who = f"academy {r.group}s aged {int(r.age)}" if same_age else f"academy {r.group}s of all ages"
    places = [f"{1 + sum(o.rates[s] > r.rates[s] for o in peers)} for {NAMES[s]}" for s in best]
    reason = (
        f"Stands out on the pitch: among {len(peers)} {who}, number {places[0]} and "
        f"number {places[1]} per 90 minutes."
    )
    points = [f"{r.rates[s]:.1f} {NAMES[s]} per 90 minutes" for s in best]
    points.append(f"{r.minutes:.0f} minutes on record")
    points.append("Height is not used")
    return reason, points


def detect(
    features: FeatureSet, model: pm.Frozen | None = None, doubted: frozenset[str] = frozenset()
) -> list[Found]:
    """The top tenth, best first, without the players whose recorded age is in doubt. `doubted`
    names more to leave out: the application's players with a fraud flag not settled in their
    favour. The evaluation passes none."""
    rs = pm.rows(features)
    if len(rs) < MIN_POOL:
        return []
    scores = (model or pm.load()).scores(rs)
    suspected = fraud.detect_age_misrepresentation(features).keys() | doubted
    ranked = sorted((r for r in rs if r.player_id not in suspected),
                    key=lambda r: (-scores[r.player_id], r.player_id))
    return [Found(r.player_id, rank, len(rs), *_explain(r, rs))
            for rank, r in enumerate(ranked[: max(1, round(len(rs) * SHARE))], start=1)]

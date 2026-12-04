"""Who reaches the professional game: the answer key for the talent pathway model (ml/pathway).

Every academy footballer gets an outcome: whether, by PRO_AGE, he plays professionally. It is
written to the answer key only. No row of data changes, and the luck below draws from its own
stream, so adding this moves no other value in the dataset and no published number.

The rule
--------
A player's adult football level is his overall ability times the average of his four ball skills
(finishing, creating, passing, defending; see players.draw_skills), at full development. Reaching
the professional game also takes luck: injuries, a coach who rates him, a club with a place. So
the outcome is

    reaches_pro = log(adult level) + N(0, LUCK_SD)  is in the top PRO_SHARE of academy footballers

Height, maturity timing and how big a player is for his age play no part in it, on purpose:
football is not decided by size, and the platform's pathway model is graded on whether it finds
the players who get there, including the small ones. Goalkeepers get an outcome too, but no
goalkeeping skill is generated, so the model leaves them out.

The constants are a model, not a measurement. In real academies a few percent of boys reach a
professional contract; PRO_SHARE is set higher so that a dataset of a thousand players has enough
of them to grade a model on.
"""

from __future__ import annotations

import math

from .config import GeneratorConfig
from .orm import enums
from .players import PlayerProfile
from .rng import Rng

PRO_AGE = 20
PRO_SHARE = 0.10
LUCK_SD = 0.15
BALL_SKILLS = ("finishing", "creating", "passing", "defending")

# Its own stream; every generator stream needs a distinct offset (tests/test_stream_offsets.py).
_PATHWAY_STREAM_OFFSET = 12553


def adult_level(profile: PlayerProfile) -> float:
    """Overall ability times the mean of the ball skills, fully developed."""
    skills = [profile.skills.get(area, 1.0) for area in BALL_SKILLS]
    return profile.ability * sum(skills) / len(skills)


def outcomes(config: GeneratorConfig, profiles: list[PlayerProfile]) -> dict:
    """The answer key: each academy footballer's adult level and whether he reaches the pro game."""
    rng = Rng(config.seed + _PATHWAY_STREAM_OFFSET, config.name_locale)
    academy = [p for p in profiles
               if p.player.primary_sport == enums.Sport.FOOTBALL.value and p.player.tier == "youth"]
    scored = []
    for p in academy:
        level = adult_level(p)
        scored.append((math.log(level) + rng.gauss(0.0, LUCK_SD), p, level))
    if not scored:
        return {"pro_age": PRO_AGE, "share": PRO_SHARE, "players": {}}
    ranked = sorted(s for s, _, _ in scored)
    cut = ranked[min(len(ranked) - 1, int(len(ranked) * (1 - PRO_SHARE)))]
    return {
        "pro_age": PRO_AGE,
        "share": PRO_SHARE,
        "about": "data/pipelines/synthetic/pathway.py",
        "players": {
            str(p.id): {"adult_level": round(level, 4), "reaches_pro": s >= cut,
                        "position": p.position}
            for s, p, level in scored
        },
    }

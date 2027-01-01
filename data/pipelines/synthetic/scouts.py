"""Simulated scouts: who judge academy players, some better than others, for one evaluation.

Off by default (`ScoutsConfig.enabled`). The committed dataset and every score reported from it are
the same whether or not this module exists: it runs last and draws from its own stream. It exists
to answer one question before the platform has any real scouts: given what scouts wrote down and
what became of the players, can NorthStar tell who judges players well (ml/scout_eye.py), and how
many decisions does that take?

What a simulated scout is
-------------------------
- **An eye**, hidden, between 0 and 1: the correlation between what the scout sees and the player's
  true adult football level. 0 is guessing, 1 is seeing it exactly. Some scouts are specialists,
  with a better eye for one position group.
- **A generosity**: some scouts mark everybody up and sign often. It says nothing about the eye.
- **A round**: some scouts are sent where the good players are. Their signings turn professional
  more often without the scout being any better.

Generosity and the round are there on purpose. They are what fools a simple count of good signings.

What a scout leaves behind is what the app keeps (decision 0016): a case per player, with match
reports rated 1 to 5 and a decision to sign, watch or drop. The three reports of one scout on one
player share most of their error, because it is one pair of eyes: watching a player again corrects
the day, not the scout.

The constants are a model, not a measurement. Nobody has published how good scouts' judgement is
in these units. They were set before the first evaluation run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import timedelta

from .config import GeneratorConfig
from .orm import CaseEntry, ScoutCase, User, enums
from .pathway import adult_level
from .players import PlayerProfile
from .rng import Rng

GROUPS = {"CB": "defender", "LB": "defender", "RB": "defender",
          "CDM": "midfielder", "CM": "midfielder", "CAM": "midfielder",
          "LW": "forward", "RW": "forward", "ST": "forward"}

EYE_MEAN = 0.40  # the spread is ScoutsConfig.eye_sd
EYE_MIN, EYE_MAX = 0.0, 0.90
SPECIALIST_GAIN = 0.30
GENEROSITY_SD = 0.40
ROUND_SD = 0.50
REPORTS = 3
# How much one match differs from the next for the same scout and player, beside the eye's own error.
DAY_SD = 0.50
# What a scout must see, on a scale where the average player is 0 and the spread is 1.
RATING_CUTS = (-1.2, -0.4, 0.4, 1.2)
SIGN_ABOVE, DROP_BELOW = 0.9, 0.2

# Its own stream; every generator stream needs a distinct offset (tests/test_stream_offsets.py).
_SCOUT_STREAM_OFFSET = 14741


@dataclass
class SimulatedScout:
    user: User
    eye: float
    specialism: str | None
    generosity: float
    round_tilt: float

    def eye_for(self, group: str) -> float:
        return min(EYE_MAX, self.eye + (SPECIALIST_GAIN if group == self.specialism else 0.0))

    def to_dict(self) -> dict:
        return {
            "eye": round(self.eye, 4),
            "specialism": self.specialism,
            "eye_by_group": {g: round(self.eye_for(g), 4) for g in sorted(set(GROUPS.values()))},
            "generosity": round(self.generosity, 4),
            "round_tilt": round(self.round_tilt, 4),
        }


def _standardised_levels(profiles: list[PlayerProfile]) -> list[tuple[PlayerProfile, float]]:
    """Academy outfield footballers with their adult level as a z score. Goalkeepers are left out:
    no goalkeeping skill is generated, so there is nothing to have an eye for."""
    academy = [p for p in profiles
               if p.player.primary_sport == enums.Sport.FOOTBALL.value and p.player.tier == "youth"
               and p.position in GROUPS and p.duplicate_cluster_id is None]
    logs = [math.log(adult_level(p)) for p in academy]
    mean = sum(logs) / len(logs)
    sd = math.sqrt(sum((x - mean) ** 2 for x in logs) / len(logs))
    return [(p, (x - mean) / sd) for p, x in zip(academy, logs)]


def generate_scouting(config: GeneratorConfig, profiles: list[PlayerProfile], organization_id
                      ) -> tuple[list[User], list[ScoutCase], list[CaseEntry], dict]:
    """The scouts, their cases and entries, and the answer key {user id: hidden values}."""
    cfg = config.scouts
    rng = Rng(config.seed + _SCOUT_STREAM_OFFSET, config.name_locale)
    players = _standardised_levels(profiles)
    if len(players) < cfg.decisions_per_scout:
        raise ValueError(f"{len(players)} academy outfield players, but each scout decides on "
                         f"{cfg.decisions_per_scout}: use a larger population or fewer decisions")
    # Decisions are made before the reference date; what became of the players is learned after it.
    last_day = config.population.reference_date - timedelta(days=1)
    cases: dict = {}
    entries: list[CaseEntry] = []
    scouts: list[SimulatedScout] = []
    for n in range(cfg.n_scouts):
        user_id = rng.uuid()
        scouts.append(SimulatedScout(
            user=User(id=user_id, email=f"sim.scout.{n + 1:03d}@northstar.test", password_hash="!",
                      full_name=f"Simulated scout {n + 1}", role=enums.UserRole.SCOUT.value,
                      organization_id=organization_id, linked_player_id=None, is_active=False,
                      last_login_at=None),
            eye=min(EYE_MAX, max(EYE_MIN, rng.gauss(EYE_MEAN, cfg.eye_sd))),
            specialism=rng.choice(sorted(set(GROUPS.values()))) if rng.chance(cfg.specialist_fraction) else None,
            generosity=rng.gauss(0.0, GENEROSITY_SD),
            round_tilt=rng.gauss(0.0, ROUND_SD),
        ))
    for scout in scouts:
        # A weighted draw without repeats (Efraimidis and Spirakis): a tilted round meets more of the
        # better, or the weaker, players.
        keyed = sorted(((rng.random.random() ** math.exp(-scout.round_tilt * z), i)
                        for i, (_, z) in enumerate(players)), reverse=True)
        for _, i in keyed[: cfg.decisions_per_scout]:
            profile, z = players[i]
            eye = scout.eye_for(GROUPS[profile.position])
            sees = eye * z + math.sqrt(1 - eye * eye) * rng.gauss(0.0, 1.0) + scout.generosity
            case = cases.get(profile.id)
            if case is None:
                case = cases[profile.id] = ScoutCase(
                    id=rng.uuid(), organization_id=organization_id, player_id=profile.id,
                    opened_by_user_id=scout.user.id, found_via=enums.CaseSource.SCOUT.value, found_reason="")
            for k in range(REPORTS):
                on_the_day = sees + rng.gauss(0.0, DAY_SD)
                entries.append(CaseEntry(
                    id=rng.uuid(), case_id=case.id, author_user_id=scout.user.id,
                    kind=enums.CaseEntryKind.REPORT.value, body="Simulated report.",
                    watched_on=last_day - timedelta(days=7 * (REPORTS - k)), match_label="Simulated match",
                    rating=1 + sum(on_the_day > cut for cut in RATING_CUTS), verdict=None))
            verdict = (enums.CaseVerdict.SIGN if sees > SIGN_ABOVE
                       else enums.CaseVerdict.DROP if sees < DROP_BELOW else enums.CaseVerdict.WATCH)
            entries.append(CaseEntry(
                id=rng.uuid(), case_id=case.id, author_user_id=scout.user.id,
                kind=enums.CaseEntryKind.DECISION.value, body="Simulated decision.",
                watched_on=None, match_label=None, rating=None, verdict=verdict.value))
    key = {
        "about": "data/pipelines/synthetic/scouts.py",
        "scouts": {str(s.user.id): s.to_dict() for s in scouts},
    }
    return [s.user for s in scouts], list(cases.values()), entries, key

"""The academy test day: field tests twice a season (apps/api/app/services/writes.TEST_DAY).

Each academy footballer aged 9 to 20 is tested on 15 March and 15 September of the two years
before the reference date, missing a test day now and then. The results follow what drives them
in real academies:

- **skill tests** (slalom dribble, Loughborough passing test) follow the player's football skill
  on that day (`PlayerProfile.skill_levels`: dribbling reads `creating`, passing reads
  `passing`), which develops with `skill_tempo` and has nothing to do with height or maturity;
- **physical tests** (30 m sprint, 5-0-5 agility, jump, Yo-Yo endurance) rise with biological
  maturity (the growth curve with the player's maturity offset) and the player's `physical`
  level. So an early maturer leads them at 13 and a late maturer catches up, which is why the
  profile shows the two groups apart.

The age norms are rounded from published youth football test data (boys about 5.2 s for 30 m
at 12 and 4.4 s at 17; Yo-Yo IR1 about 800 m at 12 and 1,900 m at 17; girls slower and lower),
and the noise is each test's usual test-retest error. They are plausible, not fitted to a
dataset, and the generator README says so.

Generated last among the measurement rows, on a random stream of its own, so every other row of
the dataset is the same with or without this module.
"""

from __future__ import annotations

import math
from datetime import date

from . import growth
from .config import GeneratorConfig
from .orm import Measurement, User, enums
from .players import PlayerProfile
from .rng import Rng

_STREAM_OFFSET = 16411
TEST_MONTHS = ((3, 15), (9, 15))
YEARS_BACK = 2
MIN_AGE, MAX_AGE = 9.0, 20.99
ATTENDANCE = 0.85
SKIPPED_TEST = 0.05


def maturity_progress(age: float, sex: str, offset: float) -> float:
    """0 for a child well before the growth spurt, 1 once grown, from the growth curve."""
    return min(1.0, max(0.0, (growth.height_fraction(age, sex, offset) - 0.70) / 0.30))


def expected(metric: str, profile: PlayerProfile, on: date) -> float:
    """A result without the day's noise."""
    age = profile.true_age(on)
    female = profile.sex == "female"
    p = maturity_progress(age, profile.sex, profile.maturity_offset_years)
    physical = (profile.skills or {}).get("physical", 1.0)
    levels = profile.skill_levels(on)
    if metric == "sprint_30m_s":
        return ((5.85 - 0.95 * p) if female else (5.75 - 1.45 * p)) / physical ** 0.25
    if metric == "agility_505_s":
        return ((3.15 - 0.6 * p) if female else (3.05 - 0.75 * p)) / physical ** 0.2
    if metric == "cmj_cm":
        return ((21 + 9 * p) if female else (22 + 20 * p)) * physical ** 0.5
    if metric == "yoyo_ir1_m":
        return ((550 + 650 * p) if female else (700 + 1300 * p)) * physical ** 0.6
    if metric == "dribble_slalom_s":
        return 11.0 / levels["creating"] ** 0.5
    if metric == "lspt_s":
        return max(30.0, 48.0 / levels["passing"] ** 0.6)
    raise KeyError(metric)


# metric: (unit, relative test-retest noise, decimals or a step)
TESTS = {
    "dribble_slalom_s": ("s", 0.04, 2),
    "lspt_s": ("s", 0.06, 1),
    "sprint_30m_s": ("s", 0.015, 2),
    "agility_505_s": ("s", 0.025, 2),
    "cmj_cm": ("cm", 0.05, 1),
    "yoyo_ir1_m": ("m", 0.08, 40),
}


def _days(reference: date) -> list[date]:
    out = []
    for year in range(reference.year - YEARS_BACK, reference.year + 1):
        for month, day in TEST_MONTHS:
            d = date(year, month, day)
            if (reference - d).days >= 0 and (reference - d).days <= YEARS_BACK * 366:
                out.append(d)
    return out


def generate_test_days(config: GeneratorConfig, profiles: list[PlayerProfile], recorders: list[User]) -> list[Measurement]:
    rng = Rng(config.seed + _STREAM_OFFSET, config.name_locale)
    coaches = [u for u in recorders if u.role in (enums.UserRole.COACH.value, enums.UserRole.ADMIN.value)]
    days = _days(config.population.reference_date)
    rows: list[Measurement] = []
    for profile in profiles:
        player = profile.player
        if player.primary_sport != enums.Sport.FOOTBALL.value or player.tier != "youth" or profile.skill_tempo is None:
            continue
        for on in days:
            if not MIN_AGE <= profile.true_age(on) <= MAX_AGE or not rng.chance(ATTENDANCE):
                continue
            recorder = rng.choice(coaches).id if coaches else None
            for metric, (unit, noise, rounding) in TESTS.items():
                if rng.chance(SKIPPED_TEST):
                    continue
                value = expected(metric, profile, on) * math.exp(rng.gauss(0.0, noise))
                value = max(rounding, round(value / rounding) * rounding) if rounding == 40 else round(value, rounding)
                rows.append(Measurement(
                    id=rng.uuid(), player_id=profile.id, measured_at=on, metric=metric, value=value, unit=unit,
                    source=enums.MeasurementSource.COACH_LOGGED.value, recorded_by=recorder,
                    confidence=enums.MeasurementConfidence.MEASURED.value,
                ))
    return rows

"""Player identity and demographics.

Three of the review points are really one point: the player's age must be the
thing the rest of the row is derived from. Tier, minor status, consent, growth
curves and performance rates all hang off it. The previous pass sampled them
independently, which is how four youth-tier players ended up being adults and one
of them 32.

`PlayerProfile` pairs the ORM `Player` with the generation parameters that
produced it. Those parameters are not columns: they are the hidden state the
measurement and performance generators need in order to stay consistent with the
identity, and the state the ground-truth writer needs in order to describe a
planted case honestly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import growth
from .config import GeneratorConfig
from .orm import Player, enums, sports
from .reference import DIASPORA_COUNTRIES, EGYPT, FOOTBALL_POSITIONS, TABLE_TENNIS_STYLES
from .rng import Rng

MINOR_AGE = 18

# Off in every dataset the project reports. When on, an honest early maturer also plays above
# his age group, by the same rule an age cheat does: performance follows how far through
# maturity the body is, not how old the player is. It is the pessimistic case for the
# age-fraud detector, which reads performance to tell a cheat from an early maturer. See
# `python -m ml.run_eval --performance-follows-maturity` and ml/README.md.
PERFORMANCE_FOLLOWS_MATURITY = False

# Football skill by area (`draw_skills`). Each area is what a match row shows of it:
# finishing (shots, so goals), creating (key passes, so assists), passing (passes attempted and
# completed), defending (tackles) and physical (distance run).
SKILL_AREAS = ("finishing", "creating", "passing", "defending", "physical")
# How far one area can sit from the player's overall level: a multiplier exp(N(0, sd)), so a
# player is better at some things than others. At 0.22, one area in six is about a quarter
# above or below the overall level.
SKILL_AREA_SD = 0.22
# Development: a child's skill is SKILL_FLOOR of his adult skill, rising along a logistic
# curve that is halfway at `skill_tempo` (drawn N(SKILL_TEMPO_MEAN, SKILL_TEMPO_SD)) and takes
# about 4 * SKILL_SPREAD_YEARS years to go from a quarter to three quarters of the way. Set so
# that output per 90 roughly doubles between 11 and 18, and so that a player's development
# timing varies by about two years either way.
SKILL_FLOOR = 0.45
SKILL_TEMPO_MEAN = 14.5
SKILL_TEMPO_SD = 1.0
SKILL_SPREAD_YEARS = 1.2


@dataclass
class PlayerProfile:
    """A player plus the hidden parameters that generated them."""

    player: Player

    # Age the body was generated from. Equal to the age implied by
    # `player.date_of_birth` for everyone except planted age-fraud cases, where
    # the recorded date of birth is younger than the true one.
    true_date_of_birth: date

    sex: str
    adult_height_cm: float
    build_offset: float
    talent_offset: float

    # Positive for a late maturer. Shifts the whole growth curve later; see
    # growth.height_fraction.
    maturity_offset_years: float = 0.0

    # Per-90 performance rates, drawn once so a player's match returns are
    # recognisably theirs across the season rather than resampled every row.
    ability: float = 1.0

    # Football skill, area by area, as multipliers on `ability` (see `draw_skills`). Empty means
    # every area at the overall level, and `skill_tempo` None means no development with age:
    # the generator before skills existed.
    skills: dict = field(default_factory=dict)
    # The age, in years, at which this player's football skill is halfway through its growth.
    # Drawn independently of `maturity_offset_years`: how good a player is with the ball has
    # nothing to do with when he grows, so a small, late-maturing boy can be the most skilled
    # in his age group.
    skill_tempo: float | None = None

    position: str | None = None
    is_planted_late_bloomer: bool = False
    is_planted_age_fraud: bool = False
    is_planted_metric_fraud: bool = False
    duplicate_cluster_id: str | None = None
    notes: dict = field(default_factory=dict)

    @property
    def id(self):
        return self.player.id

    def recorded_age(self, on: date) -> float:
        return growth.age_in_years(self.player.date_of_birth, on)

    def true_age(self, on: date) -> float:
        return growth.age_in_years(self.true_date_of_birth, on)

    def effective_ability(self, on: date) -> float:
        """Ability as it shows up in results, given who the player competes against.

        Youth football is played in age groups, so a player's returns depend not
        only on how good they are but on how developed they are relative to the
        age group they were entered in. For everyone honest, true age and
        recorded age are the same and this is exactly `ability`.

        For a planted age-fraud case the recorded age is younger, so the player
        is competing below their development level and their numbers rise. That
        makes "performance outlier for stated age" a property the data actually
        has, rather than a label asserting a signal nobody planted. The exponent
        turns the small ratio between two points on the maturity curve into the
        kind of dominance that is visible in a season's returns.

        The ratio ignores the player's own maturity timing, so an honest early
        maturer is big for his age but plays like everyone else his age. Real
        academies do not work like that; `PERFORMANCE_FOLLOWS_MATURITY` is the
        what-if in which this does not either.
        """
        recorded = max(self.recorded_age(on), 6.0)
        true = max(self.true_age(on), 6.0)
        offset = self.maturity_offset_years if PERFORMANCE_FOLLOWS_MATURITY else 0.0
        ratio = growth.height_fraction(true, self.sex, offset) / growth.height_fraction(
            recorded, self.sex
        )
        return self.ability * (ratio**8)

    def development(self, on: date) -> float:
        """How far this player's football skill has developed, from `SKILL_FLOOR` (a child) to
        1 (an adult), at his true age on this date. 1 when no development is drawn."""
        if self.skill_tempo is None:
            return 1.0
        age = self.true_age(on)
        return SKILL_FLOOR + (1 - SKILL_FLOOR) / (1 + math.exp(-(age - self.skill_tempo) / SKILL_SPREAD_YEARS))

    def skill_levels(self, on: date) -> dict[str, float]:
        """Each area's level on this date: the overall level the player shows against his age
        group (`effective_ability`), times the area's own multiplier, times development."""
        level = self.effective_ability(on) * self.development(on)
        levels = {area: level * self.skills.get(area, 1.0) for area in SKILL_AREAS}
        # Running is not a ball skill and does not double through the teens: distance follows
        # the player's own physical multiplier only.
        levels["physical"] = self.skills.get("physical", 1.0)
        return levels


def _draw_date_of_birth(rng: Rng, reference: date, min_age: int, max_age: int) -> date:
    days = rng.randint(int(min_age * 365.2425), int(max_age * 365.2425))
    return reference - timedelta(days=days)


def _pick_position(rng: Rng, sport: str) -> str:
    if sport == enums.Sport.TABLE_TENNIS.value:
        return rng.choice(TABLE_TENNIS_STYLES)
    names = [p for p, _ in FOOTBALL_POSITIONS]
    weights = [w for _, w in FOOTBALL_POSITIONS]
    return rng.choices(names, weights=weights, k=1)[0]


def derive_tier(age: float, based_abroad: bool) -> str:
    """Tier is a pathway, and the pathway is a function of age and where they play.

    - under 18 and playing in Egypt -> youth, the deep implementation
    - playing abroad and Egypt-eligible -> diaspora, at any age
    - 18 or over and playing in Egypt -> pro

    Deriving it means a youth-tier player can never be 32.
    """
    if based_abroad:
        return enums.FootballTier.DIASPORA.value
    if age < MINOR_AGE:
        return enums.FootballTier.YOUTH.value
    return enums.FootballTier.PRO.value


def generate_players(rng: Rng, config: GeneratorConfig) -> list[PlayerProfile]:
    pop = config.population
    reference = pop.reference_date

    n_minors = round(pop.n_players * pop.minor_fraction)
    n_adults = pop.n_players - n_minors
    n_diaspora = round(n_adults * pop.diaspora_fraction_of_adults)
    # Minors abroad exist too, and they are a real part of the diaspora pipeline.
    n_diaspora_minors = max(1, round(n_minors * 0.10))

    profiles: list[PlayerProfile] = []

    plan: list[tuple[bool, bool]] = []  # (is_minor, based_abroad)
    plan += [(True, True)] * n_diaspora_minors
    plan += [(True, False)] * (n_minors - n_diaspora_minors)
    plan += [(False, True)] * n_diaspora
    plan += [(False, False)] * (n_adults - n_diaspora)
    plan = rng.shuffled(plan)

    for is_minor_target, based_abroad in plan:
        if is_minor_target:
            dob = _draw_date_of_birth(rng, reference, pop.min_age, MINOR_AGE - 1)
        else:
            dob = _draw_date_of_birth(rng, reference, MINOR_AGE, pop.max_age)

        age = growth.age_in_years(dob, reference)
        sex = "female" if rng.chance(pop.female_fraction) else "male"
        sport = (
            enums.Sport.TABLE_TENNIS.value
            if rng.chance(pop.table_tennis_fraction)
            else enums.Sport.FOOTBALL.value
        )
        # The sport module says which genders the sport registers: football is boys only,
        # table tennis is open to both. Gender is still drawn first, so the order of random
        # draws, and with it everything else about the player, stays as it was.
        allowed = sports.registry()[sport].genders
        if sex not in allowed:
            sex = allowed[0]

        if based_abroad:
            # An eligible diaspora player is a dual national. A non-eligible one
            # is on the watchlist but has not committed, which is exactly the
            # distinction is_egypt_eligible exists to record. Hardcoding it True
            # collapsed the two.
            eligible = rng.chance(0.75)
            host = rng.choice(DIASPORA_COUNTRIES)
            nationality = [EGYPT, host] if eligible else [host]
        else:
            eligible = True
            nationality = [EGYPT]

        full_name = rng.faker.eg_full_name(sex)

        external_ids = {}
        if rng.chance(0.55):
            external_ids["footystats"] = f"FS{rng.randint(100000, 999999)}"
        if rng.chance(0.3):
            external_ids["federation_ref"] = f"EFA-{rng.randint(10000, 99999)}"

        player = Player(
            id=rng.uuid(),
            full_name=full_name,
            known_as=full_name.split()[0] if rng.chance(0.35) else None,
            date_of_birth=dob,
            sex=sex,
            nationality=nationality,
            is_egypt_eligible=eligible,
            primary_sport=sport,
            # Tier is a football pathway. The sport module says whether a sport uses it,
            # and table tennis does not.
            tier=derive_tier(age, based_abroad) if sports.registry()[sport].uses_tier else None,
            position=_pick_position(rng, sport),
            is_minor=age < MINOR_AGE,
            external_ids=external_ids,
            status=enums.PlayerStatus.ACTIVE.value,
            merged_into=None,
        )

        profiles.append(
            PlayerProfile(
                player=player,
                true_date_of_birth=dob,
                sex=sex,
                adult_height_cm=growth.draw_adult_height(rng, sex),
                build_offset=rng.gauss(0.0, 1.15),
                talent_offset=rng.gauss(0.0, 0.055),
                ability=max(0.25, rng.gauss(1.0, 0.28)),
                position=player.position,
                notes={"based_abroad": based_abroad},
            )
        )

    return profiles


# Maturity timing draws from its own stream, so turning it on or off changes growth timing and
# nothing else: every name, date of birth, adult height and planted case stays the same.
_TEMPO_STREAM_OFFSET = 6151
# A floor on how early, in years. Only a guard against an absurd draw; at the default spread
# it binds less than once in a million children.
_EARLIEST_TEMPO_YEARS = -4.5


def draw_maturity_tempo(config: GeneratorConfig, profiles: list[PlayerProfile]) -> None:
    """Give every player a maturity timing offset, before any case is planted.

    Drawn from N(0, maturity_tempo_sd_years), redrawn whenever it reaches the planted late
    bloomers' lower bound. Without the redraw, about one child in fourteen would be as late as
    a planted late bloomer without being labelled one, and every detector would be scored as
    wrong for finding them. Planting then overwrites the chosen players' offsets.
    """
    sd = config.measurements.maturity_tempo_sd_years
    if sd <= 0:
        return
    late = config.planted.late_bloomer_offset_years[0]
    rng = Rng(config.seed + _TEMPO_STREAM_OFFSET, config.name_locale)
    for profile in profiles:
        offset = rng.gauss(0.0, sd)
        while not _EARLIEST_TEMPO_YEARS < offset < late:
            offset = rng.gauss(0.0, sd)
        profile.maturity_offset_years = offset


# Skills draw from their own stream too, so adding them changes what players do on the pitch
# and nothing else: every name, date of birth, height, maturity timing and planted case stays
# the same as before skills existed.
_SKILL_STREAM_OFFSET = 7919


def draw_skills(config: GeneratorConfig, profiles: list[PlayerProfile]) -> None:
    """Give every football player a level per skill area and a development timing.

    Before this, one `ability` number drove shots and key passes and nothing else, it never
    changed with age, and tackles, passing and distance were the same draw for every player of
    a position. So a defender's quality was invisible, and nobody ever improved. Skill is drawn
    independently of height and maturity on purpose: the generator should hold small, highly
    skilled children, because real academies do.
    """
    rng = Rng(config.seed + _SKILL_STREAM_OFFSET, config.name_locale)
    for profile in profiles:
        skills = {area: math.exp(rng.gauss(0.0, SKILL_AREA_SD)) for area in SKILL_AREAS}
        tempo = rng.gauss(SKILL_TEMPO_MEAN, SKILL_TEMPO_SD)
        if profile.player.primary_sport == enums.Sport.FOOTBALL.value:
            profile.skills = skills
            profile.skill_tempo = tempo

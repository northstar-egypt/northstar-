"""The explorer: comparable players on two statistics at once, and the leaders of a group.

A scout's question is rarely "how good is this one player" and usually "who stands out on
these two things together": a forward who shoots a lot and scores, a midfielder who passes a
lot and completes them. The scatter plot answers that. The leaders answer the question before
it: "which midfielders of 15 and 16 are best at each thing".

Both use the radar's statistics (`radar.AXES`, from the same match profiles in
ml/similarity.py: per 90 minutes in football, per set in table tennis), so a number here is the
number on the profile. Both pick their group the same way (`_resolve`), and both follow the
radar's and the profile's rules:

- Only players whose analytics consent is in effect are in it at all.
- A player is named only to a caller who may open them (`access.may_view`). The others are
  still counted in the group, its medians and its percentiles, the way a percentile on the
  profile counts everyone, but nothing identifies them.
- Medians and percentiles come only from `cohort.MIN_COHORT` players or more. "Above the
  median of five" is not a finding.
- The group is always named, with how many are in it and how many are shown.
- A governorate (`region`) narrows who is **listed** among the leaders, never who is compared:
  percentiles stay among the whole group, so "90th percentile" means the same in Aswan as on a
  profile, and a small governorate does not fall under `MIN_COHORT`.

TODO: profiles come from `similar._profiles`, which rebuilds per request when data changes.
At national scale this belongs in a batch job.
"""

from __future__ import annotations

import statistics
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import regions, sports
from app.models.organization import Organization
from app.models.player import Player
from app.models.player_organization import PlayerOrganization
from app.services import radar, similar
from app.services.access import Caller, may_view, visible_players
from app.services.cohort import MIN_COHORT, age_label, age_years, percentile_of

from ml import similarity  # noqa: E402  (similar puts ml/ on the path)

GROUPS = ("goalkeeper", "defender", "midfielder", "forward")
# What the plot opens on before anyone picks: the two statistics a scout looks at first.
DEFAULT_AXES = {
    "football": ("shots", "goals"),
    "table_tennis": ("point_share", "unforced_errors"),
}
LEADERS = 5
# Steps in a distribution.
BINS = 12
ADULT_AGE = radar.ADULT_AGE


class ExploreError(ValueError):
    """A request the explorer cannot answer, with a message fit for the screen."""


def stats_for(sport: str, group: str | None) -> list[tuple[str, str, str, bool]]:
    axes = radar.AXES.get(sport, [])
    if group == "goalkeeper":
        return [a for a in axes if a[0] in radar.GOALKEEPER_AXES]
    return list(axes)


@dataclass
class _Group:
    sport: str
    gender: str
    group: str | None
    age_from: int | None
    age_to: int | None
    genders: list[str]
    stats: list[tuple[str, str, str, bool]]
    # Everyone in the group with a match profile, and the subset the caller may open.
    members: list[str]
    shown: set[str]
    profiles: dict[str, similarity.Profile]
    players: dict[str, Player]
    focus: str | None

    def words(self, count: int) -> str:
        gender = {"male": "men and boys", "female": "women and girls"}[self.gender]
        if self.age_from is not None and self.age_to is not None:
            ages = (
                f"aged {self.age_from}" if self.age_from == self.age_to
                else f"aged {self.age_from} to {self.age_to}"
            )
        elif self.age_from is not None:
            ages = f"aged {self.age_from} and over"
        elif self.age_to is not None:
            ages = f"aged {self.age_to} and under"
        else:
            ages = "of every age"
        role = f"{radar.GROUP_WORDS[self.group]}, " if self.group else ""
        return f"{role}{gender} {ages}: {count} with enough on record"

    def enough(self) -> str:
        needed = "450 minutes of football" if self.sport == "football" else "20 sets"
        return f" A player needs {needed} on record and analytics consent to be included."

    def echo(self) -> dict:
        return {
            "sport": self.sport,
            "gender": self.gender,
            "group": self.group,
            "age_from": self.age_from,
            "age_to": self.age_to,
            "stats": [
                {"key": k, "label": label, "unit": unit, "higher_is_better": higher}
                for k, label, unit, higher in self.stats
            ],
            "genders": self.genders,
            "groups": list(GROUPS) if self.sport == "football" else [],
        }

    def person(self, pid: str, today: date) -> dict:
        player = self.players[pid]
        return {
            "player_id": pid,
            "full_name": player.full_name,
            "position": player.position,
            "age_label": age_label(player.date_of_birth, today),
        }


def _resolve(
    db: Session,
    caller: Caller,
    *,
    sport: str | None,
    gender: str | None,
    group: str | None,
    age_from: int | None,
    age_to: int | None,
    focus: Player | None,
    own_age: bool,
    today: date,
) -> _Group:
    every = similar._profiles(db)

    # A focus player (from a profile's link) sets whatever was not asked for.
    focus_profile = every.get(str(focus.id)) if focus is not None else None
    if focus_profile is not None:
        sport = sport or focus_profile.sport
        gender = gender or focus_profile.gender
        if sport == "football" and group is None:
            group = radar._role(sport, focus.position)

    sport = sport or "football"
    module = sports.registry().get(sport)
    if module is None or sport not in radar.AXES:
        raise ExploreError(f"No statistics to plot for a sport called {sport!r}.")
    # Which genders a sport registers is its module's call; they are never pooled.
    gender = gender or module.genders[0]
    if gender not in module.genders:
        raise ExploreError(f"{module.label} on NorthStar does not register {gender} players.")
    if sport != "football" or group == "all":
        group = None
    if group is not None and group not in GROUPS:
        raise ExploreError(f"No position group called {group!r}.")
    if age_from is not None and age_to is not None and age_from > age_to:
        raise ExploreError("The youngest age is above the oldest.")

    candidates = {
        pid: p for pid, p in every.items() if p.sport == sport and p.gender == gender
    }
    players = {
        str(p.id): p
        for p in db.execute(select(Player).where(Player.id.in_(list(candidates)))).scalars()
    } if candidates else {}

    def fits(pid: str, low: int | None, high: int | None) -> bool:
        player = players.get(pid)
        if player is None:
            return False
        if group is not None and radar._role(sport, player.position) != group:
            return False
        age = age_years(player.date_of_birth, today)
        if low is not None and (age is None or int(age) < low):
            return False
        if high is not None and (age is None or int(age) > high):
            return False
        return True

    # Opened from a player with no ages asked for: their own age, as the radar compares them.
    # A 15-year-old is compared with 15-year-olds, widened a year either side at a time when
    # that is too few, then with every age under 18; an adult with adults. The ages used are
    # echoed back and named in the population, so the screen shows what was chosen.
    if own_age and focus_profile is not None and age_from is None and age_to is None:
        age = age_years(focus.date_of_birth, today)
        if age is not None and age >= ADULT_AGE:
            age_from = ADULT_AGE
        elif age is not None:
            me = int(age)
            for spread in (0, 1, 2, None):
                if spread is None:
                    age_from, age_to = None, ADULT_AGE - 1
                    break
                age_from, age_to = max(0, me - spread), min(me + spread, ADULT_AGE - 1)
                if sum(fits(pid, age_from, age_to) for pid in candidates) >= MIN_COHORT:
                    break

    members = [pid for pid in candidates if fits(pid, age_from, age_to)]

    # Named only to a caller who may open them. The rest are counted, not identified.
    visible_ids = {
        str(p.id)
        for p in db.execute(
            visible_players(caller).where(Player.id.in_(members))
        ).scalars()
    } if members else set()
    shown = {
        pid for pid in members if pid in visible_ids and may_view(db, caller, players[pid])[0]
    }

    return _Group(
        sport=sport,
        gender=gender,
        group=group,
        age_from=age_from,
        age_to=age_to,
        genders=list(module.genders),
        stats=stats_for(sport, group),
        members=members,
        shown=shown,
        profiles=candidates,
        players=players,
        focus=str(focus.id) if focus_profile is not None and str(focus.id) in shown else None,
    )


def scatter(
    db: Session,
    caller: Caller,
    *,
    sport: str | None = None,
    gender: str | None = None,
    group: str | None = None,
    age_from: int | None = None,
    age_to: int | None = None,
    x: str | None = None,
    y: str | None = None,
    focus: Player | None = None,
    own_age: bool = True,
    today: date | None = None,
) -> dict:
    today = today or date.today()
    g = _resolve(
        db, caller, sport=sport, gender=gender, group=group, age_from=age_from,
        age_to=age_to, focus=focus, own_age=own_age, today=today,
    )

    keys = [s[0] for s in g.stats]
    default_x, default_y = DEFAULT_AXES[g.sport]
    if g.group == "goalkeeper":
        default_x, default_y = "passes_attempted", "pass_completion"
    x = x or default_x
    y = y or default_y
    for chosen in (x, y):
        if chosen not in keys:
            raise ExploreError(f"{chosen!r} is not a statistic on this plot.")

    raw = g.profiles
    members = [pid for pid in g.members if x in raw[pid].raw and y in raw[pid].raw]
    shown = [pid for pid in members if pid in g.shown]

    # Each statistic over the whole group, for the percentiles and the distributions: the same
    # values, and the same minimum, as the leaders.
    group_values = {}
    for key in keys:
        values = sorted(raw[pid].raw[key] for pid in g.members if key in raw[pid].raw)
        if len(values) >= MIN_COHORT and values[0] != values[-1]:
            group_values[key] = values
    higher = {s[0]: s[3] for s in g.stats}

    def percentile(key: str, value: float) -> int:
        found = percentile_of(group_values[key], value)
        return found if higher[key] else 100 - found

    clubs = _clubs(db, shown)
    points = [
        {
            **g.person(pid, today),
            "tier": g.players[pid].tier,
            "club": clubs.get(pid),
            "values": {k: radar._display(k, raw[pid].raw[k]) for k in keys if k in raw[pid].raw},
            "percentiles": {k: percentile(k, raw[pid].raw[k]) for k in group_values if k in raw[pid].raw},
            "x": radar._display(x, raw[pid].raw[x]),
            "y": radar._display(y, raw[pid].raw[y]),
        }
        for pid in shown
    ]
    points.sort(key=lambda p: p["full_name"])

    medians = None
    if len(members) >= MIN_COHORT:
        medians = {
            "x": radar._display(x, statistics.median(raw[p].raw[x] for p in members)),
            "y": radar._display(y, statistics.median(raw[p].raw[y] for p in members)),
        }

    note = (
        "Each point is a player you may open. The dashed lines are the group's medians, so the "
        "top right quarter is above the middle on both."
    )
    if len(shown) < len(members):
        note += (
            f" {len(members) - len(shown)} of the {len(members)} are counted in the medians but "
            "not drawn, because you may not open their records."
        )
    if medians is None:
        note = (
            f"Fewer than {MIN_COHORT} players in this group, so there are no median lines. "
            "Widen the ages or the positions."
            + (" Each point is a player you may open." if points else "")
        )
    lower = [s[1] for s in g.stats if not s[3] and s[0] in (x, y)]
    if lower:
        note += f" Lower is better for {', '.join(name.lower() for name in lower)}."
    note += g.enough()

    return {
        **g.echo(),
        "x": x,
        "y": y,
        "points": points,
        "medians": medians,
        "distributions": [_distribution(k, v) for k, v in group_values.items()],
        "relation": _relation([(raw[p].raw[x], raw[p].raw[y]) for p in members]) if x != y else None,
        "total": len(members),
        "population": g.words(len(members)),
        "focus": g.focus if g.focus in shown else None,
        "note": note,
    }


def _clubs(db: Session, player_ids) -> dict[str, str]:
    """Each player's club now (an affiliation with no end date)."""
    ids = list(player_ids)
    if not ids:
        return {}
    return {str(pid): name for pid, name in db.execute(
        select(PlayerOrganization.player_id, Organization.name)
        .join(Organization, Organization.id == PlayerOrganization.organization_id)
        .where(PlayerOrganization.player_id.in_(ids), PlayerOrganization.end_date.is_(None))
        .order_by(PlayerOrganization.start_date, Organization.name)
    ).all()}


def _distribution(key: str, values: list[float]) -> dict:
    """`values` sorted, not all equal. Counted in the units on the screen, not the profile's own
    scale, so the bars line up with the axis under them. Equal steps; the last includes its end."""
    median = radar._display(key, statistics.median(values))
    values = [radar._display(key, v) for v in values]
    low, high = min(values), max(values)
    counts = [0] * BINS
    for v in values:
        counts[min(BINS - 1, int((v - low) / ((high - low) or 1) * BINS))] += 1
    return {"key": key, "low": low, "high": high, "median": median, "counts": counts}


def _relation(pairs: list[tuple[float, float]]) -> float | None:
    """How far the two statistics go together: Spearman's rank correlation, which one extreme
    player cannot move much. None for a small group or a statistic where everyone is equal."""
    if len(pairs) < MIN_COHORT:
        return None

    def ranks(values: list[float]) -> list[float]:
        # Tied values share the middle of the places they take.
        ordered = sorted(values)
        return [bisect_left(ordered, v) + bisect_right(ordered, v) for v in values]

    try:
        return round(statistics.correlation(ranks([p[0] for p in pairs]), ranks([p[1] for p in pairs])), 2)
    except statistics.StatisticsError:
        return None


def in_region(db: Session, player_ids, region: str) -> set[str]:
    """The players whose club now (an affiliation with no end date) is in this governorate."""
    ids = list(player_ids)
    if not ids:
        return set()
    return {str(pid) for pid in db.execute(
        select(PlayerOrganization.player_id)
        .join(Organization, Organization.id == PlayerOrganization.organization_id)
        .where(PlayerOrganization.player_id.in_(ids), PlayerOrganization.end_date.is_(None),
               Organization.region == region)
    ).scalars()}


def leaders(
    db: Session,
    caller: Caller,
    *,
    sport: str | None = None,
    gender: str | None = None,
    group: str | None = None,
    age_from: int | None = None,
    age_to: int | None = None,
    region: str | None = None,
    focus: Player | None = None,
    own_age: bool = True,
    today: date | None = None,
) -> dict:
    """For each statistic: the group's median and its best players the caller may open.

    A leader's percentile is among the whole group, not among the players shown, so it means
    what the same number means on the profile. A statistic whose group is too small, or where
    everyone has the same value, has no median, no percentiles and no leaders: ranking players
    who cannot be told apart would be inventing an order.
    """
    today = today or date.today()
    if region is not None and region not in regions.GOVERNORATES:
        raise ExploreError(f"No governorate called {region!r}.")
    g = _resolve(
        db, caller, sport=sport, gender=gender, group=group, age_from=age_from,
        age_to=age_to, focus=focus, own_age=own_age, today=today,
    )
    # Who may be listed: everyone the caller may open, or only those in the governorate asked for.
    listed = g.shown & in_region(db, g.shown, region) if region else g.shown

    boards = []
    for key, label, unit, higher in g.stats:
        have = [pid for pid in g.members if key in g.profiles[pid].raw]
        values = sorted(g.profiles[pid].raw[key] for pid in have)
        board = {
            "key": key,
            "label": label,
            "unit": unit,
            "higher_is_better": higher,
            "compared_with": len(values),
            "median": None,
            "leaders": [],
            "focus": None,
        }
        if len(values) >= MIN_COHORT and values[0] != values[-1]:
            board["median"] = radar._display(key, statistics.median(values))

            def entry(pid: str, key: str, values: list[float], higher: bool) -> dict:
                value = g.profiles[pid].raw[key]
                percentile = percentile_of(values, value)
                return {
                    **g.person(pid, today),
                    "value": radar._display(key, value),
                    "percentile": percentile if higher else 100 - percentile,
                }

            ranked = sorted(
                (pid for pid in have if pid in listed),
                key=lambda pid, key=key: g.profiles[pid].raw[key],
                reverse=higher,
            )
            board["leaders"] = [entry(pid, key, values, higher) for pid in ranked[:LEADERS]]
            # The focus player's own place, so a coach sees where their player stands even
            # when they are not among the leaders.
            if g.focus in ranked:
                board["focus"] = {
                    **entry(g.focus, key, values, higher),
                    "rank": ranked.index(g.focus) + 1,
                }
        boards.append(board)

    note = (
        f"The best {LEADERS} on each statistic among the players you may open. Each percentile "
        "is among the whole group named above, so it reads the same as on a profile."
    )
    hidden = len(g.members) - len(g.shown)
    if hidden:
        note += (
            f" {hidden} of the {len(g.members)} are counted in medians and percentiles but not "
            "listed, because you may not open their records."
        )
    if region:
        where = regions.GOVERNORATES[region].name
        note += (
            f" Only players at a club in {where} are listed ({len(listed)} of them); each is "
            "still ranked against the whole group, across every governorate."
        )
    empty = sum(b["median"] is None for b in boards)
    if empty:
        note += (
            f" {empty} of {len(boards)} statistics have no leaders: fewer than {MIN_COHORT} "
            "players have them on record, or they all have the same value."
        )
    note += g.enough()

    return {
        **g.echo(),
        "boards": boards,
        "total": len(g.members),
        "shown": len(g.shown),
        "population": g.words(len(g.members)),
        "region": region,
        "listed": len(listed),
        "focus": g.focus,
        "note": note,
    }

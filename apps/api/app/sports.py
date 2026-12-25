"""Sport modules: the one place a sport is defined.

A sport is a JSON file in `packages/shared/sports/`. It says what a player's role is called
and which values it takes, whether the football tier applies, and, for each kind of
performance record (keyed by `PerformanceEntry.schema_ref`), which metrics exist, their
labels and units, the rules that make a record impossible, and the summary statistics worth
computing. Everything sport-specific in the product reads it from here: ingest validation,
the add-player screen, and the performance section of the player profile.

That is what makes the architecture's central claim testable. "Adding a sport is a config
change" means: drop a new file in that directory, and validation, logging and rendering work
for it with no code change. `tests/test_sports.py` does exactly that with a sport that exists
nowhere else in the repository.

Why not the `jsonschema` package
--------------------------------
Each module embeds a JSON Schema for its metrics, and a standard validator would read it. The
schemas use a small subset (object, required, additionalProperties false, integer, number,
boolean, string, minimum, maximum, enum), so this module validates that subset with the
standard library rather than adding a core dependency. It is strict about it: a module that
uses any keyword outside the subset is refused when it is loaded, so a schema can never
quietly mean more than is being checked. Swapping in `jsonschema` later is a change to
`_check_schema` alone.

Rules JSON Schema cannot express, such as "no more goals than shots", are the module's
`invariants`. There are four kinds, each generic enough to serve more than one sport:

  lte       [a, b]                       a <= b
  ifZero    field, thenZero: [fields]    if field is 0, every listed field is 0
  raceTo    [a, b], bestOf: field        a finished race: exactly one side reached
                                         best_of // 2 + 1 and the other did not
  atLeast   field, perUnit: f, value: n  field >= n * f

A derived statistic can also be made searchable, which lets a scout ask for it in words
("scoring well") on the search screen (app/concepts.py):

  "search": { "better": "higher" | "lower",
              "minBasis": n,                  records needed before a player counts
              "describe": ["...", ...],       what asking for it sounds like; needed once
                                              per statistic, in whichever period comes first
              "keywords": ["...", ...] }      single words that mean it on their own

A player matches when they are in the better quarter of their sport and tier for it.

Tagged match events (`events`, decision 0005) can carry details a coach picks after the
outcome, and the module says which rates are worth reading from them (decision 0007):

  "details": { key: { "label": "...",
                      "values": { value: label, ... },   ordered
                      "outcomes": [outcome, ...],        optional: only these outcomes have it
                      "grid": [rows, cols] } }           optional: values drawn as a grid,
                                                         row by row (a goal mouth)
  "analyses": { key: { "label": "...",
                       "events": [type, ...],            what counts as an attempt
                       "success": ["type" or "type.outcome", ...],
                       "rateLabel": "...",               "scored", "won"
                       "minAttempts": n } }              before a player's rate is shown

An event type can also carry measures: numbers a data source supplies with each event, which a
coach never picks, such as the expected goals of a shot from StatsBomb's event data:

  "measures": { key: { "label": "...", "minimum": n, "maximum": n } }
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from app.config import get_settings

_SCHEMA_KEYWORDS = {"type", "required", "additionalProperties", "properties"}
_PROPERTY_KEYWORDS = {"type", "minimum", "maximum", "enum", "title", "description", "x-unit"}
_TYPES = {
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float))
    and not isinstance(v, bool)
    and math.isfinite(v),
    "boolean": lambda v: isinstance(v, bool),
    "string": lambda v: isinstance(v, str),
}


class ModuleError(ValueError):
    """A sport module file is malformed. Raised at load, never at request time."""


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    unit: str | None


@dataclass(frozen=True)
class Period:
    schema_ref: str
    period_type: str
    label: str
    schema: dict
    invariants: list[dict]
    derived: list[dict]
    # False for records a screen draws rather than lists, such as a touch map's 96 zone
    # counts: the profile leaves them out of its tables of records.
    show_on_profile: bool = True

    @property
    def metrics(self) -> list[Metric]:
        return [
            Metric(key, spec.get("title", key.replace("_", " ")), spec.get("x-unit"))
            for key, spec in self.schema["properties"].items()
        ]


@dataclass(frozen=True)
class EventOutcome:
    key: str
    label: str
    # Match totals (properties of the module's match period) one such event adds 1 to, so
    # tagged events can be set beside the totals the coach logged for the same match.
    counts: list[str]


@dataclass(frozen=True)
class EventDetail:
    """Something a coach can add to a tagged event: where in the goal a shot went, the stroke
    that won a point. Optional on every tag; a tag without it is still a tag."""

    key: str
    label: str
    # value -> label, in the order the screen shows them.
    values: dict[str, str]
    # The outcomes this detail applies to; empty means all of them. Where a saved shot went in
    # the goal is a detail of goals and saves, not of shots that missed.
    outcomes: list[str] = field(default_factory=list)
    # Drawn as rows x columns, values row by row (a goal mouth seen from the shooter), or None.
    grid: tuple[int, int] | None = None


@dataclass(frozen=True)
class EventMeasure:
    """A number a data source supplies with an event (the expected goals of a shot). Not part of
    tagging: a coach is never asked for one, and the tagging screen does not show them."""

    key: str
    label: str
    minimum: float
    maximum: float

    def problem(self, value) -> str | None:
        """Why `value` is not a valid measure, or None."""
        if isinstance(value, bool) or not isinstance(value, (int, float)) or math.isnan(value):
            return f"{self.label} must be a number"
        if not self.minimum <= value <= self.maximum:
            return f"{self.label} must be between {self.minimum} and {self.maximum}"
        return None


@dataclass(frozen=True)
class EventType:
    key: str
    label: str
    # The keyboard key the tagging screen binds to this type.
    shortcut: str
    outcomes: dict[str, EventOutcome]
    details: dict[str, EventDetail] = field(default_factory=dict)
    measures: dict[str, EventMeasure] = field(default_factory=dict)


@dataclass(frozen=True)
class Analysis:
    """A success rate read from tagged events: shots that became goals, points won. Broken
    down by the details of its event types (services/event_analysis.py)."""

    key: str
    label: str
    # The event types that count as an attempt.
    events: list[str]
    # What counts as a success: a whole type ("point_won") or one outcome ("shot.goal").
    success: list[str]
    # The verb for a success, for sentences: "scored", "won".
    rate_label: str
    # Attempts a player needs before their own rate is shown.
    min_attempts: int

    def is_success(self, event_type: str, outcome: str) -> bool:
        return event_type in self.success or f"{event_type}.{outcome}" in self.success


@dataclass(frozen=True)
class GapAttribute:
    """A player statistic team gap analysis reads: a sum of fields per 90 minutes, or a share."""

    key: str
    label: str
    numerator: list[str]
    denominator: list[str] = field(default_factory=list)
    per90: bool = False
    # Measured: its season figure repeats poorly between half seasons (ml/README.md, "Team gap
    # analysis"), so a percentile on it deserves less weight.
    low_reliability: bool = False
    # Subtracted from the numerator: goals minus penalty goals.
    minus: list[str] = field(default_factory=list)
    # Ranked on its talent estimate (ml/estimates), not on the raw rate: a count per 90 from basic
    # data is mostly chance over a season (ml/README.md, "Talent estimates"). The app computes
    # the estimate and puts it on the row under the attribute's key (app/services/gaps.py).
    estimated: bool = False

    def count(self, metrics: dict) -> float | None:
        """The numerator less `minus`; None when the source does not publish one of them."""
        if any(k not in metrics for k in self.numerator + self.minus):
            return None
        return (sum(float(metrics[k]) for k in self.numerator)
                - sum(float(metrics[k]) for k in self.minus))

    def value(self, metrics: dict) -> float | None:
        if self.estimated:
            value = metrics.get(self.key)
            return float(value) if value is not None else None
        # A statistic the source does not publish is unknown, not zero.
        if any(k not in metrics for k in self.numerator + self.minus + self.denominator):
            return None
        top = self.count(metrics)
        if self.per90:
            minutes = float(metrics.get("minutes_played", 0))
            return top * 90 / minutes if minutes else None
        bottom = sum(float(metrics.get(k, 0)) for k in self.denominator)
        return top / bottom if bottom else None


@dataclass(frozen=True)
class GapGroup:
    key: str
    label: str
    roles: list[str]
    # What the squad coverage shows for this group, in order.
    attributes: list[str]


@dataclass(frozen=True)
class GapLink:
    group: str
    attributes: list[str]


@dataclass(frozen=True)
class GapMetric:
    """A team statistic, its direction, and the player statistics a weakness in it maps to."""

    key: str
    label: str
    numerator: list[str]
    better: str
    minus: list[str] = field(default_factory=list)
    denominator: list[str] = field(default_factory=list)
    percent: bool = False
    links: list[GapLink] = field(default_factory=list)
    # Why a weakness here proposes no players; set exactly when `links` is empty.
    no_player_link: str | None = None
    # Measured: a team's figure repeats between half seasons (ml/README.md, "Team gap
    # analysis"). A bottom-third rank on an unstable statistic is not called a weakness.
    stable: bool = True

    def value(self, metrics: dict) -> float | None:
        # A statistic the source does not publish (set piece goals from FootyStats) is unknown,
        # not zero: the team is left out of that ranking rather than ranked last.
        if any(k not in metrics for k in self.numerator + self.minus + self.denominator):
            return None
        top = sum(float(metrics.get(k, 0)) for k in self.numerator) - sum(
            float(metrics.get(k, 0)) for k in self.minus)
        if not self.denominator:
            return top
        bottom = sum(float(metrics.get(k, 0)) for k in self.denominator)
        return top / bottom if bottom else None


@dataclass(frozen=True)
class TeamGaps:
    """Team gap analysis (decision 0003): which team statistics to rank, which player
    statistics answer a weakness in each, and the position groups players are compared in."""

    team_period: str
    player_period: str
    attributes: dict[str, GapAttribute]
    groups: dict[str, GapGroup]
    metrics: list[GapMetric]
    # The same analysis for a league whose player seasons are basic (`football.season_basic.v1`,
    # FootyStats): the same team statistics, groups by the source's position groups, and links
    # only where a basic statistic answers the weakness. Its groups' roles are position groups.
    basic: TeamGaps | None = None
    # The player season field a basic row's group is read from (its `roles` are its values).
    position_field: str | None = None

    def group_of(self, role: str | None) -> str | None:
        return next((g.key for g in self.groups.values() if role in g.roles), None)


@dataclass(frozen=True)
class ClubHome:
    """The club home page (services/club_home.py), for a league known by its results only: which
    team statistics to rank, and the position group that answers a weakness in each."""

    team_period: str
    match_period: str
    squad_period: str
    # The squad record's field that holds a player's position group.
    group_field: str
    metrics: list[GapMetric]
    # Statistic -> position group. A statistic missing here is not one position's doing.
    groups: dict[str, str]


@dataclass(frozen=True)
class ReportArea:
    key: str
    label: str
    # Team gap attributes (GapAttribute keys) that make up the area.
    attributes: list[str]


@dataclass(frozen=True)
class ScoutingReport:
    """A pro player's scouting report (ml/pro/report.py): areas of the game, each a set of team
    gap statistics, and the areas each position group is graded on. Built on `teamGaps`, whose
    groups, statistics and percentile rules it uses."""

    areas: dict[str, ReportArea]
    # Position group (TeamGaps.groups key) -> the areas its current level is graded on.
    roles: dict[str, list[str]]
    # What the data cannot say about any player, said on every report.
    not_in_data: list[str]
    # Statistic -> a few plain words for being strong in it ("gets into scoring positions"),
    # for the report's lines on what stands out. A statistic without one is named by its label.
    phrases: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SportModule:
    sport: str
    label: str
    role_label: str
    roles: list[str]
    uses_tier: bool
    # Each role in plain words ("CAM" -> "attacking midfielder"), for text written for people.
    # Optional; a role without one is shown as it is stored.
    role_names: dict[str, str] = field(default_factory=dict)
    # Which genders this sport registers. Players are only ever compared within one gender
    # (percentiles, growth curves, forecasts), so a sport open to both keeps them apart.
    genders: list[str] = field(default_factory=lambda: ["male", "female"])
    periods: dict[str, Period] = field(default_factory=dict)
    # A team's records, by schema_ref (models/team_season_stat.py): kept apart from `periods`,
    # which are a player's, so nothing that lists a player's records meets a team's.
    team_periods: dict[str, Period] = field(default_factory=dict)
    # Numbers measured from match video (models/video_analysis.py): one schema per tracked
    # player and one per team's shape. Apart from both, for the same reason.
    video_periods: dict[str, Period] = field(default_factory=dict)
    # What a coach can tag from match video (models/match_event.py). Empty for a sport with no
    # event types yet, whose tagging screen says so.
    events: dict[str, EventType] = field(default_factory=dict)
    # The match period whose totals the events' `counts` name.
    events_period: str | None = None
    # Rates worth reading from the tagged events, by key.
    analyses: dict[str, Analysis] = field(default_factory=dict)
    # Team gap analysis, for a sport with team season records; None otherwise.
    team_gaps: TeamGaps | None = None
    # The pro scouting report, built on team_gaps; None for a sport without one.
    scouting_report: ScoutingReport | None = None
    # The club home page; None for a sport without one.
    club_home: ClubHome | None = None


def default_modules_dir() -> Path:
    configured = get_settings().sport_modules_dir
    if configured:
        return Path(configured)
    # apps/api/app/sports.py -> repository root -> packages/shared/sports
    return Path(__file__).resolve().parents[3] / "packages" / "shared" / "sports"


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def _check_schema(ref: str, schema: dict) -> None:
    unknown = set(schema) - _SCHEMA_KEYWORDS
    if unknown:
        raise ModuleError(f"{ref}: unsupported schema keywords {sorted(unknown)}")
    if schema.get("type") != "object" or schema.get("additionalProperties") is not False:
        raise ModuleError(
            f"{ref}: metrics must be an object with additionalProperties false, so an "
            f"unknown metric is rejected rather than stored unchecked"
        )
    properties = schema.get("properties") or {}
    if not properties:
        raise ModuleError(f"{ref}: no metrics defined")
    for key, spec in properties.items():
        unknown = set(spec) - _PROPERTY_KEYWORDS
        if unknown:
            raise ModuleError(f"{ref}.{key}: unsupported keywords {sorted(unknown)}")
        if spec.get("type") not in _TYPES:
            raise ModuleError(f"{ref}.{key}: type must be one of {sorted(_TYPES)}")
    for key in schema.get("required", []):
        if key not in properties:
            raise ModuleError(f"{ref}: required metric {key!r} is not defined")


def _check_fields(ref: str, rule: dict, names: list[str], properties: dict) -> None:
    for name in names:
        if name not in properties:
            raise ModuleError(f"{ref}: rule {rule} refers to undefined metric {name!r}")


def _check_rules(ref: str, schema: dict, invariants: list[dict], derived: list[dict]) -> None:
    properties = schema["properties"]
    for rule in invariants:
        if "lte" in rule:
            _check_fields(ref, rule, rule["lte"], properties)
        elif "ifZero" in rule:
            _check_fields(ref, rule, [rule["ifZero"], *rule["thenZero"]], properties)
        elif "raceTo" in rule:
            _check_fields(ref, rule, [*rule["raceTo"], rule["bestOf"]], properties)
        elif "atLeast" in rule:
            _check_fields(ref, rule, [rule["atLeast"], rule["perUnit"]], properties)
        else:
            raise ModuleError(f"{ref}: unknown invariant {rule}")
    for stat in derived:
        if "shareWhere" in stat:
            _check_fields(ref, stat, stat["shareWhere"]["gt"], properties)
        else:
            _check_fields(ref, stat, [*stat["numerator"], *stat["denominator"]], properties)
        search = stat.get("search")
        if search is not None:
            unknown = set(search) - {"better", "minBasis", "describe", "keywords"}
            if unknown or search.get("better") not in ("higher", "lower"):
                raise ModuleError(
                    f"{ref}.{stat['key']}: search takes better (higher or lower), minBasis, "
                    f"describe and keywords, got {sorted(search)}"
                )
            keywords = search.get("keywords", [])
            if not isinstance(keywords, list) or not all(
                isinstance(k, str) and k and " " not in k for k in keywords
            ):
                raise ModuleError(f"{ref}.{stat['key']}: search.keywords must be single words")
            if not isinstance(search.get("minBasis"), int) or search["minBasis"] < 1:
                raise ModuleError(f"{ref}.{stat['key']}: search.minBasis must be a whole number >= 1")
            describe = search.get("describe", [])
            if not isinstance(describe, list) or not all(isinstance(d, str) and d for d in describe):
                raise ModuleError(f"{ref}.{stat['key']}: search.describe must be a list of phrases")


def load_module(path: Path) -> SportModule:
    raw = json.loads(path.read_text(encoding="utf-8"))
    try:
        periods = {ref: _period(ref, spec) for ref, spec in raw["periods"].items()}
        team_periods = {ref: _period(ref, spec) for ref, spec in raw.get("teamPeriods", {}).items()}
        video_periods = {ref: _period(ref, spec) for ref, spec in raw.get("videoPeriods", {}).items()}
        clash = set(periods) & set(team_periods)
        if clash:
            raise ModuleError(f"{path.name}: {sorted(clash)} is both a player and a team period")
        clash = set(video_periods) & (set(periods) | set(team_periods))
        if clash:
            raise ModuleError(f"{path.name}: {sorted(clash)} is both a video period and another period")
        described = {
            stat["key"]
            for period in periods.values()
            for stat in period.derived
            if stat.get("search", {}).get("describe")
        }
        for period in periods.values():
            for stat in period.derived:
                if "search" in stat and stat["key"] not in described:
                    raise ModuleError(
                        f"{path.name}: {stat['key']} is searchable but no period describes "
                        f"what asking for it sounds like (search.describe)"
                    )
        events = _events(path.name, raw.get("events"), periods)
        return SportModule(
            sport=raw["sport"],
            label=raw["label"],
            role_label=raw["roles"]["label"],
            roles=list(raw["roles"]["values"]),
            uses_tier=bool(raw["usesTier"]),
            role_names=_role_names(path.name, raw["roles"]),
            genders=_genders(path.name, raw.get("genders", ["male", "female"])),
            periods=periods,
            events=events,
            team_periods=team_periods,
            video_periods=video_periods,
            events_period=(raw.get("events") or {}).get("matchPeriod"),
            analyses=_analyses(path.name, (raw.get("events") or {}).get("analyses"), events),
            team_gaps=(gaps := _team_gaps(path.name, raw.get("teamGaps"), periods, team_periods,
                                          list(raw["roles"]["values"]))),
            scouting_report=_scouting_report(path.name, raw.get("scoutingReport"), gaps),
            club_home=_club_home(path.name, raw.get("clubHome"), periods, team_periods),
        )
    except KeyError as exc:
        raise ModuleError(f"{path.name}: missing {exc}") from exc


def _period(ref: str, spec: dict) -> Period:
    _check_schema(ref, spec["schema"])
    _check_rules(ref, spec["schema"], spec.get("invariants", []), spec.get("derived", []))
    return Period(
        schema_ref=ref,
        period_type=spec["periodType"],
        label=spec["label"],
        schema=spec["schema"],
        invariants=spec.get("invariants", []),
        derived=spec.get("derived", []),
        show_on_profile=bool(spec.get("showOnProfile", True)),
    )


def _events(name: str, raw: dict | None, periods: dict[str, Period]) -> dict[str, EventType]:
    """The module's taggable match events, checked against its own match period."""
    if not raw:
        return {}
    period = periods.get(raw.get("matchPeriod", ""))
    if period is None:
        raise ModuleError(f"{name}: events.matchPeriod must name one of the module's periods")
    totals = set(period.schema["properties"])
    types: dict[str, EventType] = {}
    shortcuts: set[str] = set()
    for key, spec in raw["types"].items():
        shortcut = spec["key"]
        if len(shortcut) != 1 or shortcut in shortcuts:
            raise ModuleError(f"{name}: events.{key}.key must be one character, unique")
        shortcuts.add(shortcut)
        outcomes = {}
        for outcome, detail in spec["outcomes"].items():
            unknown = set(detail.get("counts", [])) - totals
            if unknown:
                raise ModuleError(
                    f"{name}: events.{key}.{outcome} counts {sorted(unknown)}, which are not "
                    f"totals of {period.schema_ref}"
                )
            outcomes[outcome] = EventOutcome(outcome, detail["label"], list(detail.get("counts", [])))
        if not outcomes:
            raise ModuleError(f"{name}: events.{key} has no outcomes")
        types[key] = EventType(
            key, spec["label"], shortcut, outcomes,
            _details(name, key, spec.get("details") or {}, outcomes),
            _measures(name, key, spec.get("measures") or {}, spec.get("details") or {}),
        )
    return types


def _measures(name: str, kind: str, raw: dict, details: dict) -> dict[str, EventMeasure]:
    measures = {}
    for key, spec in raw.items():
        where = f"{name}: events.{kind}.measures.{key}"
        if key in details:
            raise ModuleError(f"{where} has the same key as a detail; both live in an event's details")
        low, high = spec.get("minimum"), spec.get("maximum")
        if not isinstance(low, (int, float)) or not isinstance(high, (int, float)) or low > high:
            raise ModuleError(f"{where} needs a numeric minimum and maximum, minimum first")
        measures[key] = EventMeasure(key, spec["label"], float(low), float(high))
    return measures


def _details(name: str, kind: str, raw: dict, outcomes: dict) -> dict[str, EventDetail]:
    details = {}
    for key, spec in raw.items():
        where = f"{name}: events.{kind}.details.{key}"
        values = spec.get("values") or {}
        if not values:
            raise ModuleError(f"{where} has no values")
        applies = list(spec.get("outcomes") or [])
        unknown = set(applies) - set(outcomes)
        if unknown:
            raise ModuleError(f"{where}.outcomes names outcomes {kind} does not have: {sorted(unknown)}")
        grid = spec.get("grid")
        if grid is not None:
            if len(grid) != 2 or grid[0] * grid[1] != len(values):
                raise ModuleError(f"{where}.grid must be [rows, cols] covering its {len(values)} values")
            grid = (int(grid[0]), int(grid[1]))
        details[key] = EventDetail(key, spec["label"], dict(values), applies, grid)
    return details


def _scouting_report(name: str, raw: dict | None, gaps: TeamGaps | None) -> ScoutingReport | None:
    if raw is None:
        return None
    if gaps is None:
        raise ModuleError(f"{name}: scoutingReport is built on teamGaps, which the module does not define")
    areas = {}
    for spec in raw["areas"]:
        area = ReportArea(spec["key"], spec["label"], list(spec["attributes"]))
        if not area.attributes or any(a not in gaps.attributes for a in area.attributes):
            raise ModuleError(f"{name}: scoutingReport area {area.key} names an unknown statistic")
        areas[area.key] = area
    roles = {group: list(keys) for group, keys in raw["roles"].items()}
    for group, keys in roles.items():
        if group not in gaps.groups:
            raise ModuleError(f"{name}: scoutingReport grades unknown position group {group!r}")
        if not keys or any(k not in areas for k in keys):
            raise ModuleError(f"{name}: scoutingReport role {group} names an unknown area")
    missing = set(gaps.groups) - set(roles)
    if missing:
        raise ModuleError(f"{name}: scoutingReport does not say how to grade {sorted(missing)}")
    phrases = dict(raw.get("phrases", {}))
    unknown = set(phrases) - set(gaps.attributes)
    if unknown:
        raise ModuleError(f"{name}: scoutingReport phrases name unknown statistics {sorted(unknown)}")
    return ScoutingReport(areas, roles, list(raw.get("notInData", [])), phrases)


def _club_home(name: str, raw: dict | None, periods: dict[str, Period],
               team_periods: dict[str, Period]) -> ClubHome | None:
    if raw is None:
        return None
    team, squad = team_periods.get(raw["teamPeriod"]), periods.get(raw["squadPeriod"])
    if team is None or squad is None or raw["matchPeriod"] not in team_periods:
        raise ModuleError(f"{name}: clubHome names a period the module does not define")
    known = squad.schema["properties"].get(raw["groupField"], {}).get("enum")
    if not known:
        raise ModuleError(f"{name}: clubHome.groupField must be a squad field with fixed values")
    metrics, groups = [], {}
    for spec in raw["metrics"]:
        metric = GapMetric(spec["key"], spec["label"], list(spec["numerator"]), spec["better"],
                           denominator=list(spec["denominator"]))
        if metric.better not in ("higher", "lower"):
            raise ModuleError(f"{name}: clubHome metric {metric.key}: better must be higher or lower")
        for f in [*metric.numerator, *metric.denominator]:
            if f not in team.schema["properties"]:
                raise ModuleError(f"{name}: clubHome metric {metric.key} reads unknown field {f!r}")
        if "group" in spec:
            if spec["group"] not in known:
                raise ModuleError(f"{name}: clubHome metric {metric.key} names unknown group {spec['group']!r}")
            groups[metric.key] = spec["group"]
        metrics.append(metric)
    return ClubHome(raw["teamPeriod"], raw["matchPeriod"], raw["squadPeriod"], raw["groupField"], metrics, groups)


def _team_gaps(name: str, raw: dict | None, periods: dict[str, Period],
               team_periods: dict[str, Period], roles: list[str]) -> TeamGaps | None:
    if raw is None:
        return None
    team = team_periods.get(raw["teamPeriod"])
    player = periods.get(raw["playerPeriod"])
    if team is None or player is None:
        raise ModuleError(f"{name}: teamGaps names a period the module does not define")
    team_fields = team.schema["properties"]
    attributes = _gap_attributes(name, "teamGaps", raw["attributes"], player.schema["properties"])
    groups = _gap_groups(name, "teamGaps", raw["groups"], attributes, roles)

    metrics = []
    for spec in raw["metrics"]:
        links = [GapLink(link["group"], list(link["attributes"])) for link in spec.get("links", [])]
        metric = GapMetric(spec["key"], spec["label"], list(spec["numerator"]), spec["better"],
                           list(spec.get("minus", [])), list(spec.get("denominator", [])),
                           bool(spec.get("percent", False)), links, spec.get("noPlayerLink"),
                           bool(spec.get("stable", True)))
        if metric.better not in ("higher", "lower"):
            raise ModuleError(f"{name}: teamGaps metric {metric.key}: better must be higher or lower")
        for f in [*metric.numerator, *metric.minus, *metric.denominator]:
            if f not in team_fields:
                raise ModuleError(f"{name}: teamGaps metric {metric.key} reads unknown field {f!r}")
        if bool(links) == bool(metric.no_player_link):
            raise ModuleError(f"{name}: teamGaps metric {metric.key} needs links or noPlayerLink, exactly one")
        for link in links:
            if link.group not in groups or not link.attributes:
                raise ModuleError(f"{name}: teamGaps metric {metric.key} links to unknown group {link.group!r}")
            for a in link.attributes:
                if a not in attributes:
                    raise ModuleError(f"{name}: teamGaps metric {metric.key} links to unknown attribute {a!r}")
        metrics.append(metric)
    full = TeamGaps(raw["teamPeriod"], raw["playerPeriod"], attributes, groups, metrics)
    if raw.get("basic") is None:
        return full
    return replace(full, basic=_basic_gaps(name, raw["basic"], full, periods))


def _gap_attributes(name: str, where: str, specs: list[dict], player_fields: dict) -> dict[str, GapAttribute]:
    attributes = {}
    for spec in specs:
        attr = GapAttribute(spec["key"], spec["label"], list(spec["numerator"]),
                            list(spec.get("denominator", [])), bool(spec.get("per90", False)),
                            bool(spec.get("lowReliability", False)), list(spec.get("minus", [])),
                            bool(spec.get("estimated", False)))
        if attr.per90 == bool(attr.denominator):
            raise ModuleError(f"{name}: {where} attribute {attr.key} needs per90 or a denominator, not both")
        if attr.estimated and not attr.per90:
            raise ModuleError(f"{name}: {where} attribute {attr.key}: only a count per 90 can be estimated")
        for f in [*attr.numerator, *attr.minus, *attr.denominator]:
            if f not in player_fields:
                raise ModuleError(f"{name}: {where} attribute {attr.key} reads unknown field {f!r}")
        attributes[attr.key] = attr
    return attributes


def _gap_groups(name: str, where: str, specs: dict, attributes: dict[str, GapAttribute],
                roles: list[str]) -> dict[str, GapGroup]:
    groups = {}
    taken: set[str] = set()
    for key, spec in specs.items():
        group = GapGroup(key, spec["label"], list(spec["roles"]), list(spec["attributes"]))
        for role in group.roles:
            if role not in roles or role in taken:
                raise ModuleError(f"{name}: {where} group {key} has unknown or repeated role {role!r}")
            taken.add(role)
        for a in group.attributes:
            if a not in attributes:
                raise ModuleError(f"{name}: {where} group {key} shows unknown attribute {a!r}")
        groups[key] = group
    return groups


def _basic_gaps(name: str, raw: dict, full: TeamGaps, periods: dict[str, Period]) -> TeamGaps:
    """`teamGaps.basic`: the analysis for leagues whose player seasons are basic. The team
    statistics are the full config's; each keeps its own `noPlayerLink`, takes the links given
    here, or, when the full config links it to players and no basic statistic answers it, says
    so with `noPlayerLink` from here."""
    where = "teamGaps.basic"
    player = periods.get(raw["playerPeriod"])
    if player is None:
        raise ModuleError(f"{name}: {where} names a period the module does not define")
    fields = player.schema["properties"]
    position = fields.get(raw["positionField"], {})
    if not position.get("enum"):
        raise ModuleError(f"{name}: {where}.positionField must be a player field with fixed values")
    attributes = _gap_attributes(name, where, raw["attributes"], fields)
    if set(attributes) & set(full.attributes):
        raise ModuleError(f"{name}: {where} attribute keys must differ from teamGaps' own")
    groups = _gap_groups(name, where, raw["groups"], attributes, list(position["enum"]))
    if set(groups) & set(full.groups):
        raise ModuleError(f"{name}: {where} group keys must differ from teamGaps' own")

    links = raw.get("links", {})
    known = {m.key for m in full.metrics}
    if set(links) - known:
        raise ModuleError(f"{name}: {where}.links names unknown metrics {sorted(set(links) - known)}")
    metrics = []
    for metric in full.metrics:
        mine = [GapLink(link["group"], list(link["attributes"])) for link in links.get(metric.key, [])]
        for link in mine:
            if link.group not in groups or not link.attributes:
                raise ModuleError(f"{name}: {where} metric {metric.key} links to unknown group {link.group!r}")
            if any(a not in attributes for a in link.attributes):
                raise ModuleError(f"{name}: {where} metric {metric.key} links to unknown attribute")
        if mine and not metric.links:
            raise ModuleError(f"{name}: {where} links {metric.key}, which teamGaps says no player answers")
        reason = metric.no_player_link if not metric.links else (None if mine else raw["noPlayerLink"])
        metrics.append(GapMetric(metric.key, metric.label, metric.numerator, metric.better, metric.minus,
                                 metric.denominator, metric.percent, mine, reason, metric.stable))
    return TeamGaps(full.team_period, raw["playerPeriod"], attributes, groups, metrics,
                    position_field=raw["positionField"])


def _analyses(name: str, raw: dict | None, events: dict[str, EventType]) -> dict[str, Analysis]:
    out = {}
    for key, spec in (raw or {}).items():
        where = f"{name}: events.analyses.{key}"
        kinds = list(spec.get("events") or [])
        if not kinds or set(kinds) - set(events):
            raise ModuleError(f"{where}.events must name event types of the module")
        for item in spec.get("success") or []:
            kind, _, outcome = item.partition(".")
            if kind not in kinds or (outcome and outcome not in events[kind].outcomes):
                raise ModuleError(f"{where}.success: {item!r} is not one of its events or their outcomes")
        if not spec.get("success"):
            raise ModuleError(f"{where} says nothing counts as a success")
        out[key] = Analysis(
            key, spec["label"], kinds, list(spec["success"]), spec.get("rateLabel", "succeeded"),
            int(spec.get("minAttempts", 10)),
        )
    return out


def _role_names(name: str, roles: dict) -> dict[str, str]:
    names = roles.get("names", {})
    unknown = set(names) - set(roles["values"])
    if unknown:
        raise ModuleError(f"{name}: roles.names has roles not in roles.values: {sorted(unknown)}")
    return dict(names)


_KNOWN_GENDERS = ("male", "female")


def _genders(name: str, values: list) -> list[str]:
    if not values or any(value not in _KNOWN_GENDERS for value in values):
        raise ModuleError(f"{name}: genders must be a non-empty list drawn from {_KNOWN_GENDERS}")
    return list(dict.fromkeys(values))


@lru_cache
def registry(modules_dir: str | None = None) -> dict[str, SportModule]:
    """Every sport module, by sport id. Cached: modules are read once per process."""
    directory = Path(modules_dir) if modules_dir else default_modules_dir()
    if not directory.is_dir():
        raise ModuleError(
            f"No sport modules at {directory}. Set SPORT_MODULES_DIR, or run from the repo."
        )
    modules = {}
    for path in sorted(directory.glob("*.json")):
        module = load_module(path)
        if module.sport in modules:
            raise ModuleError(f"sport {module.sport!r} is defined twice")
        modules[module.sport] = module
    return modules


def period_for(schema_ref: str, modules: dict[str, SportModule] | None = None) -> Period | None:
    for module in (modules or registry()).values():
        if schema_ref in module.periods:
            return module.periods[schema_ref]
        if schema_ref in module.team_periods:
            return module.team_periods[schema_ref]
        if schema_ref in module.video_periods:
            return module.video_periods[schema_ref]
    return None


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate(
    metrics: dict, schema_ref: str, modules: dict[str, SportModule] | None = None
) -> list[str]:
    """Every reason these metrics cannot be a real record. Empty means valid."""
    period = period_for(schema_ref, modules)
    if period is None:
        return [f"no sport module defines {schema_ref!r}"]
    if not isinstance(metrics, dict):
        return ["metrics must be an object"]

    problems: list[str] = []
    properties = period.schema["properties"]
    for key in period.schema.get("required", []):
        if key not in metrics:
            problems.append(f"{key} is missing")
    for key, value in metrics.items():
        spec = properties.get(key)
        if spec is None:
            problems.append(f"{key} is not a {period.label.lower()} metric for this sport")
            continue
        if not _TYPES[spec["type"]](value):
            problems.append(f"{key} must be {spec['type']}")
            continue
        if "enum" in spec and value not in spec["enum"]:
            problems.append(f"{key} must be one of {spec['enum']}")
        if "minimum" in spec and value < spec["minimum"]:
            problems.append(f"{key} is below {spec['minimum']}")
        if "maximum" in spec and value > spec["maximum"]:
            problems.append(f"{key} is above {spec['maximum']}")
    if problems:
        # Cross-field rules assume every field is present and well typed. Checking them on a
        # record that already failed would report confusing knock-on errors.
        return problems

    for rule in period.invariants:
        if not _holds(rule, metrics):
            problems.append(rule.get("message", str(rule)))
    return problems


def impossibilities(
    metrics: dict, schema_ref: str, modules: dict[str, SportModule] | None = None
) -> list[str]:
    """Only the values that cannot be true: out of range, or breaking a cross-field rule.

    Narrower than `validate` on purpose. A missing metric, an unknown extra key or a value of
    the wrong type makes a record incomplete or badly formatted, which is a data-quality
    problem. A goal count above the shot count makes it impossible, which on a
    self-submitted record is an integrity problem. The fraud detector asks the second
    question, and asking the first instead would put fraud flags on partial imports.
    """
    period = period_for(schema_ref, modules)
    if period is None or not isinstance(metrics, dict):
        return []
    properties = period.schema["properties"]
    usable = {
        key: value
        for key, value in metrics.items()
        if key in properties and _TYPES[properties[key]["type"]](value)
    }
    problems = []
    for key, value in usable.items():
        spec = properties[key]
        if "enum" in spec and value not in spec["enum"]:
            problems.append(f"{key} must be one of {spec['enum']}")
        if "minimum" in spec and value < spec["minimum"]:
            problems.append(f"{key} is below {spec['minimum']}")
        if "maximum" in spec and value > spec["maximum"]:
            problems.append(f"{key} is above {spec['maximum']}")
    for rule in period.invariants:
        if not _holds(rule, usable):
            problems.append(rule.get("message", str(rule)))
    return problems


def _holds(rule: dict, m: dict) -> bool:
    # Optional metrics may be absent. A rule over an absent metric is not checked, rather
    # than being read as zero: reading a missing value as 0 is the bug the detector harness
    # already caught once (see ml/README.md).
    def present(*names: str) -> bool:
        return all(name in m for name in names)

    if "lte" in rule:
        a, b = rule["lte"]
        return not present(a, b) or m[a] <= m[b]
    if "ifZero" in rule:
        if not present(rule["ifZero"]) or m[rule["ifZero"]] != 0:
            return True
        return all(m.get(name, 0) == 0 for name in rule["thenZero"])
    if "raceTo" in rule:
        a, b = rule["raceTo"]
        if not present(a, b, rule["bestOf"]):
            return True
        target = m[rule["bestOf"]] // 2 + 1
        return sorted((m[a], m[b])) in ([x, target] for x in range(target))
    if "atLeast" in rule:
        if not present(rule["atLeast"], rule["perUnit"]):
            return True
        return m[rule["atLeast"]] >= rule["value"] * m[rule["perUnit"]]
    return False


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------


def summarise(period: Period, rows: list[dict]) -> list[dict]:
    """The period's derived statistics over a player's records.

    Ratios are pooled (total goals over total minutes), not averaged per record, so one
    ten-minute cameo with a goal cannot make a season look like a scoring streak. A statistic
    with a zero denominator is left out rather than reported as zero.
    """
    out = []
    for stat in period.derived:
        if "shareWhere" in stat:
            a, b = stat["shareWhere"]["gt"]
            usable = [r for r in rows if a in r and b in r]
            if not usable:
                continue
            value = sum(1 for r in usable if r[a] > r[b]) / len(usable)
            basis = len(usable)
        else:
            # Only records that hold every field the ratio needs. Counting a missing optional
            # field as zero would pool "no errors recorded" with "no errors made", and make a
            # player who logs errors on half their matches look twice as consistent.
            keys = [*stat["numerator"], *stat["denominator"]]
            usable = [r for r in rows if all(k in r for k in keys)]
            numerator = sum(r[k] for r in usable for k in stat["numerator"])
            denominator = sum(r[k] for r in usable for k in stat["denominator"])
            if not denominator:
                continue
            value = numerator / denominator * stat.get("scale", 1)
            basis = len(usable)
        out.append(
            {
                "key": stat["key"],
                "label": stat["label"],
                "value": value,
                "format": stat.get("format", "number"),
                "basis": basis,
            }
        )
    return out

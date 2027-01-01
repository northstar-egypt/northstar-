"""Assembling the view models the screens ask for.

Each function here turns rows into one of the shapes in `app.schemas.views`. They are kept
out of the routers so the routers stay about HTTP, and out of the models so the models stay
about the schema.

Two rules hold throughout, both taken from `apps/web/lib/api.ts`:

  Aggregates are computed here. The web app must never fetch rows in order to count them, so
  anything that is a count, a median or a percentage is computed before the response leaves.

  Whatever the caller may not see is not sent. `app.services.access` decides; this module
  applies. There is no field that arrives and is then hidden by the frontend.
"""

from __future__ import annotations

import statistics
import uuid
from datetime import date, timedelta

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app import regions, sports
from app.models.enums import ConsentPurpose, PeriodType, PlayerStatus
from app.models.measurement import Measurement
from app.models.organization import Organization
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.models.player_organization import PlayerOrganization
from app.services import cohort, flags, forecast, merge, pro_compare, radar, rating, video
from app.services.writes import TEST_DAY
from app.services.access import (
    Caller,
    consent_complete,
    consent_state,
    has_consent,
    may_view,
    permissions,
)

# `forecast` above puts ml/ on the path. The detector's own parameters, so the squad's
# "needs height readings" rule cannot drift from the rule the detector applies.
from ml.detectors.fraud import FraudParams  # noqa: E402

# How many recent height readings the squad sparkline shows.
TREND_POINTS = 6

AGE_CHECK = FraudParams()

# A squad row is "stale" past this. The oversight screen counts them.
STALE_AFTER_DAYS = 90


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def current_organization(db: Session, player_id: uuid.UUID) -> Organization | None:
    """The organization a player is currently at, if any."""
    return db.execute(
        select(Organization)
        .join(PlayerOrganization, PlayerOrganization.organization_id == Organization.id)
        .where(PlayerOrganization.player_id == player_id)
        .where(PlayerOrganization.end_date.is_(None))
        .order_by(PlayerOrganization.start_date.desc())
        .limit(1)
    ).scalar_one_or_none()


def organization_names(db: Session, player_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Current organization name per player, in one query rather than one per row."""
    if not player_ids:
        return {}
    rows = db.execute(
        select(PlayerOrganization.player_id, Organization.name)
        .join(Organization, Organization.id == PlayerOrganization.organization_id)
        .where(PlayerOrganization.player_id.in_(player_ids))
        .where(PlayerOrganization.end_date.is_(None))
    ).all()
    return {player_id: name for player_id, name in rows}


def measurement_series(
    db: Session, player_ids: list[uuid.UUID], metric: str
) -> dict[uuid.UUID, list[tuple[date, float]]]:
    """Ascending (date, value) series per player for one metric, in one query."""
    if not player_ids:
        return {}
    rows = db.execute(
        select(Measurement.player_id, Measurement.measured_at, Measurement.value)
        .where(Measurement.player_id.in_(player_ids))
        .where(Measurement.metric == metric)
        # Entered last comes last on the same day, so a corrected reading counts as the latest.
        .order_by(Measurement.player_id, Measurement.measured_at, Measurement.created_at)
    ).all()
    series: dict[uuid.UUID, list[tuple[date, float]]] = {}
    for player_id, measured_at, value in rows:
        if value is not None:
            series.setdefault(player_id, []).append((measured_at, float(value)))
    return series


def latest_value(series: list[tuple[date, float]] | None) -> float | None:
    return series[-1][1] if series else None


# ---------------------------------------------------------------------------
# Squad
# ---------------------------------------------------------------------------


def height_readings_needed(
    date_of_birth: date | None, readings: int, analytics: bool, today: date
) -> int:
    """How many more height readings the age check is waiting on for this player.

    The check needs `min_measurements` readings to see a growth rate, and only looks at ages
    `min_age` to `max_age` (ml/detectors/fraud.py). It is also what keeps a player recorded
    younger than he is off the overlooked-talent list. So a player of that age with too few
    readings is one the coach can help by measuring, which is the nudge.

    Not for a player whose analytics consent is not in effect: the check does not run on them,
    so measuring them for it would be asking for data the platform will not use.
    """
    if date_of_birth is None or not analytics:
        return 0
    age = (today - date_of_birth).days / 365.25
    if not AGE_CHECK.min_age <= age <= AGE_CHECK.max_age:
        return 0
    return max(0, AGE_CHECK.min_measurements - readings)


# A growth rate needs two readings far enough apart that half a centimetre of measuring error
# does not dominate it, and recent enough to say how the player is growing now.
GROWTH_MIN_DAYS = 180
GROWTH_WINDOW_DAYS = 400


def growth_cm_per_year(series: list[tuple[date, float]], dob: date | None, today: date) -> float | None:
    """Height gained per year between the latest reading and the earliest one in the last
    GROWTH_WINDOW_DAYS that is at least GROWTH_MIN_DAYS before it. None for an adult (growth
    has stopped, so the number would only be measuring error) or without two such readings."""
    if dob is None or not series or cohort.age_years(dob, today) >= 18:
        return None
    last_day, last_value = series[-1]
    earlier = [(d, v) for d, v in series
               if (last_day - d).days >= GROWTH_MIN_DAYS and (today - d).days <= GROWTH_WINDOW_DAYS]
    if not earlier:
        return None
    first_day, first_value = earlier[0]
    return round((last_value - first_value) * 365.25 / (last_day - first_day).days, 1)


def build_squad(db: Session, caller: Caller, stmt: Select) -> list[dict]:
    """The coach's squad table.

    Everything the table needs travels with the row. Days since the last log and the
    sparkline are the two that would otherwise become a request per player, which is what the
    TODO in `apps/web/lib/api.ts` warns about.
    """
    players = list(db.execute(stmt).scalars().unique())
    player_ids = [player.id for player in players]

    heights = measurement_series(db, player_ids, "height_cm")
    org_names = organization_names(db, player_ids)
    flag_map = flags.flags_for_players(db, player_ids)

    last_log = dict(
        db.execute(
            select(Measurement.player_id, func.max(Measurement.measured_at))
            .where(Measurement.player_id.in_(player_ids))
            .group_by(Measurement.player_id)
        ).all()
        if player_ids
        else []
    )

    today = date.today()
    best = radar.strengths(db, players, today)
    recent = dict(
        db.execute(
            select(PerformanceEntry.player_id, func.count())
            .where(PerformanceEntry.player_id.in_(player_ids))
            .where(PerformanceEntry.period_type == PeriodType.MATCH.value)
            .where(PerformanceEntry.period_start >= today - timedelta(days=90))
            .group_by(PerformanceEntry.player_id)
        ).all()
        if player_ids
        else []
    )
    rows: list[dict] = []
    for player in players:
        series = heights.get(player.id, [])
        logged_on = last_log.get(player.id)
        state = consent_state(db, player.id)
        rows.append(
            {
                "player": player,
                "age_label": cohort.age_label(player.date_of_birth, today),
                "strength": best.get(str(player.id)),
                "matches_last_90_days": recent.get(player.id, 0),
                "height_cm": latest_value(series),
                "days_since_last_log": (today - logged_on).days if logged_on else None,
                "height_trend": [value for _, value in series[-TREND_POINTS:]],
                "height_readings": len(series),
                "growth_cm_per_year": growth_cm_per_year(series, player.date_of_birth, today),
                "height_readings_needed": height_readings_needed(
                    player.date_of_birth,
                    len(series),
                    state.get(ConsentPurpose.ANALYTICS.value, False),
                    today,
                ),
                "flags": flag_map.get(player.id, []),
                "consent_complete": consent_complete(state),
                "_organization_name": org_names.get(player.id),
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Player profile
# ---------------------------------------------------------------------------


def _test_day(db: Session, player: Player, reference, age: float | None, analysed: bool) -> list[dict]:
    """Each test-day result: latest, the one before, and the age-group percentile (only with
    analytics consent and a big enough cohort; the result itself is shown either way)."""
    out = []
    for metric, group, how in TEST_DAY:
        series = measurement_series(db, [player.id], metric).get(player.id, [])
        if not series:
            continue
        label, unit, higher_is_better = cohort.METRIC_DEFINITIONS[metric]
        at, value = series[-1]
        percentile = population = None
        if analysed and age is not None:
            observations, age_low, age_high = reference.cohort_for(metric, player.sex, age)
            if len(observations) >= cohort.MIN_COHORT:
                percentile = cohort.percentile_of(observations, value)
                population = cohort.population_label(player.sex, age_low, age_high, len(observations))
        out.append({
            "metric": metric, "group": group, "label": label, "unit": unit, "how": how,
            "higher_is_better": higher_is_better, "value": value, "measured_at": at,
            "previous": series[-2][1] if len(series) > 1 else None,
            "previous_at": series[-2][0] if len(series) > 1 else None,
            "percentile": percentile, "population": population,
        })
    return out


def build_profile(db: Session, caller: Caller, player: Player) -> dict:
    """Everything the player profile screen renders, already filtered for the caller."""
    today = date.today()
    reference = cohort.get_reference(db)

    heights = measurement_series(db, [player.id], "height_cm").get(player.id, [])
    weights = measurement_series(db, [player.id], "weight_kg").get(player.id, [])
    sprints = measurement_series(db, [player.id], "sprint_10m_s").get(player.id, [])

    age = cohort.age_years(player.date_of_birth, today)
    height_forecast = forecast.forecast_height(db, player, today=today)

    # Population band behind the growth line: the cohort's p25/p50/p75 at each date the
    # player was actually measured, so the band lines up with their points.
    population: list[dict] = []
    if player.date_of_birth and player.sex:
        for measured_at, _ in heights:
            at_age = (measured_at - player.date_of_birth).days / cohort.DAYS_PER_YEAR
            quantile = cohort.quantiles(
                reference.observations("height_cm", player.sex, at_age)
            )
            if quantile:
                p25, p50, p75 = quantile
                population.append(
                    {"date": measured_at, "p25": p25, "p50": p50, "p75": p75}
                )

    percentiles: list[dict] = []
    percentiles_note = None
    if not has_consent(db, player.id, ConsentPurpose.ANALYTICS.value, today):
        # Ranking a player against their age group is analytics on their data.
        percentiles_note = (
            "Not compared with their age group: analytics consent is not in effect for this "
            "player."
        )
    elif age is not None:
        for metric, series in (
            ("height_cm", heights),
            ("weight_kg", weights),
            ("sprint_10m_s", sprints),
        ):
            value = latest_value(series)
            if value is None:
                continue
            observations, age_low, age_high = reference.cohort_for(metric, player.sex, age)
            if len(observations) < cohort.MIN_COHORT:
                # Too few comparable players to quote a percentile. Omitting it is the
                # honest move; the screen simply shows one bar fewer.
                continue
            label, unit, higher_is_better = cohort.METRIC_DEFINITIONS[metric]
            percentiles.append(
                {
                    "metric": metric,
                    "label": label,
                    "value": value,
                    "unit": unit,
                    "percentile": cohort.percentile_of(observations, value),
                    "population": cohort.population_label(
                        player.sex, age_low, age_high, len(observations)
                    ),
                    "higher_is_better": higher_is_better,
                }
            )

    test_day = _test_day(db, player, reference, age, analysed=percentiles_note is None)

    # Records a screen of their own draws (a touch map, a video clip) must not use up the fifty.
    drawn = [ref for module in sports.registry().values()
             for ref, period in (module.periods | module.video_periods).items() if not period.show_on_profile]
    performance = list(
        db.execute(
            select(PerformanceEntry)
            .where(PerformanceEntry.player_id == player.id)
            .where(PerformanceEntry.schema_ref.not_in(drawn))
            .order_by(PerformanceEntry.period_start.desc())
            .limit(50)
        ).scalars()
    )

    state = consent_state(db, player.id)
    organization = current_organization(db, player.id)

    # Flags are withheld rather than sent-and-hidden. While `flags.py` returned nothing this
    # was moot; now that it returns real rows it is access control, and the rule from
    # apps/web/lib/api.ts applies: if a field must not be seen by the current role, the API
    # must not send it. A player looking at their own record is the case this protects, since
    # there is no route for them to dispute a flag.
    granted = permissions(db, caller, player)
    visible_flags = flags.flags_for_player(db, player.id) if granted["can_see_flags"] else []
    visible_reason = flags.flag_reason(db, player.id) if granted["can_see_flags"] else None

    opponents = opponent_details(db, caller, performance)

    measurement_count = db.execute(
        select(func.count())
        .select_from(Measurement)
        .where(Measurement.player_id == player.id)
    ).scalar_one()
    performance_count = db.execute(
        select(func.count())
        .select_from(PerformanceEntry)
        .where(PerformanceEntry.player_id == player.id)
    ).scalar_one()

    return {
        "player": player,
        "organization_name": organization.name if organization else None,
        "age_label": cohort.age_label(player.date_of_birth, today),
        "latest": {
            "heightCm": latest_value(heights),
            "weightKg": latest_value(weights),
        },
        "growth": {
            "measured": [{"date": at, "value": value} for at, value in heights],
            # The graded model from ml/forecasting, with its walk-forward 80% band. Empty,
            # with the reason in `forecast_note`, when there is not enough to forecast from.
            "forecast": height_forecast.points,
            "forecast_from": height_forecast.origin,
            "forecast_note": height_forecast.note,
            "population": population,
            "unit": "cm",
        },
        # The maturity-offset method is an open board item for the ML track. Returning null
        # makes the screen say there is no estimate, which is true, instead of showing a
        # placeholder number that looks like a result.
        "maturity": None,
        "percentiles": percentiles,
        # Why there are no percentiles, when the reason is not just a thin cohort.
        "percentiles_note": percentiles_note,
        # The academy test day (writes.TEST_DAY): latest result per test, the one before it, and
        # the percentile in the age group when the cohort is big enough.
        "test_day": test_day,
        # Table tennis only: share of points against an average opponent, with its range, or
        # null plus the reason when there is not enough to rate from. See services/rating.py.
        "rating": rating.player_rating(db, player),
        "performance": performance_sections(
            performance, show_problems=granted["can_see_flags"], opponents=opponents
        ),
        "flags": visible_flags,
        "flag_reason": visible_reason,
        # Records merged into this one (services/merge.py). Integrity information, so shown to
        # the roles that see flags; only reviewers may undo a merge.
        "merged_records": [
            {**row, "undoable": row["undoable"] and (caller.is_federation or caller.is_admin)}
            for row in merge.merged_into(db, player.id)
        ]
        if granted["can_see_flags"]
        else [],
        "provenance": {
            "measurement_count": measurement_count,
            "performance_count": performance_count,
            "consents": [
                {"purpose": purpose, "granted": granted} for purpose, granted in state.items()
            ],
        },
        "permissions": granted,
    }


def opponent_details(
    db: Session, caller: Caller, entries: list[PerformanceEntry]
) -> dict[uuid.UUID, dict]:
    """Who each match was against, as much as this caller may know, and how strong they were.

    The opponent is often a child. Their name, and the id that links to their profile, are
    sent only when the caller could open that profile anyway (`may_view`); otherwise the row
    says it was a registered player and nothing more. How strong they were going into that
    month is not identifying and is sent either way, when it was known.
    """
    strengths = rating.opponent_strengths(db, entries)
    # A match against a duplicate record that was later merged is shown as against the record
    # it was merged into: the same person, under the name and link that are still current.
    current = {
        e.opponent_player_id: uuid.UUID(rating.surviving_id(db, e.opponent_player_id))
        for e in entries
        if e.opponent_player_id is not None and e.id in strengths
    }
    ids = set(current.values())
    people = (
        {p.id: p for p in db.execute(select(Player).where(Player.id.in_(ids))).scalars()}
        if ids
        else {}
    )
    visible_ids = {pid for pid, p in people.items() if may_view(db, caller, p)[0]}
    out: dict[uuid.UUID, dict] = {}
    for e in entries:
        if e.id not in strengths:
            continue
        who = people.get(current[e.opponent_player_id]) if e.opponent_player_id else None
        visible = who is not None and who.id in visible_ids
        out[e.id] = {
            "registered": e.opponent_player_id is not None,
            "id": who.id if visible else None,
            "name": who.full_name if visible else None,
            **strengths[e.id],
        }
    return out


def performance_sections(
    entries: list[PerformanceEntry],
    *,
    show_problems: bool,
    opponents: dict[uuid.UUID, dict] | None = None,
) -> list[dict]:
    """Group a player's records by kind and lay each group out from its sport module.

    Sections follow the order the modules define them in, and records whose schema_ref no
    module knows come last, shown with their raw keys rather than dropped. A record that fails
    its module is still listed, because hiding it would hide the problem, but it does not
    count towards the summary statistics.
    """
    modules = sports.registry()
    order = [ref for module in modules.values() for ref in module.periods]
    grouped: dict[str, list[PerformanceEntry]] = {}
    for entry in entries:
        grouped.setdefault(entry.schema_ref, []).append(entry)

    sections = []
    for ref in sorted(grouped, key=lambda r: (order.index(r) if r in order else len(order), r)):
        rows = grouped[ref]
        period = sports.period_for(ref, modules)
        if period is not None and not period.show_on_profile:
            continue  # drawn by a screen of its own (a touch map), not listed as records
        problems = {row.id: sports.validate(row.metrics, ref, modules) for row in rows}
        valid = [row.metrics for row in rows if not problems[row.id]]
        if period is not None:
            columns = [
                {"key": m.key, "label": m.label, "unit": m.unit}
                for m in period.metrics
                if any(m.key in row.metrics for row in rows)
            ]
            summary = sports.summarise(period, valid)
        else:
            keys = list(dict.fromkeys(k for row in rows for k in row.metrics))
            columns = [{"key": k, "label": k.replace("_", " "), "unit": None} for k in keys]
            summary = []
        sections.append(
            {
                "schema_ref": ref,
                "sport": rows[0].sport,
                "period_type": period.period_type if period else rows[0].period_type,
                "label": period.label if period else "Unrecognised records",
                "known": period is not None,
                "columns": columns,
                "summary": summary,
                "excluded_from_summary": len(rows) - len(valid),
                "entries": [
                    {
                        **{
                            c.key: getattr(row, c.key)
                            for c in PerformanceEntry.__table__.columns
                            if hasattr(row, c.key)
                        },
                        "problems": (problems[row.id] or None) if show_problems else None,
                        "opponent": (opponents or {}).get(row.id),
                    }
                    for row in rows
                ],
            }
        )
    return sections


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


def build_comparison(
    db: Session, caller: Caller, players: list[Player], basis: str
) -> dict:
    """Side by side metrics for two to four players.

    Percentiles are deliberately not used here. Every column has to be computed against the
    same stated population or the columns are not comparable, and two players of different
    ages do not share one. Raw values with a unit and a direction are honest; a percentile
    per player against a different cohort would not be.
    """
    today = date.today()
    player_ids = [player.id for player in players]
    heights = measurement_series(db, player_ids, "height_cm")
    weights = measurement_series(db, player_ids, "weight_kg")
    sprints = measurement_series(db, player_ids, "sprint_10m_s")

    metrics: list[dict] = []
    for metric, series_map in (
        ("height_cm", heights),
        ("weight_kg", weights),
        ("sprint_10m_s", sprints),
    ):
        label, unit, higher_is_better = cohort.METRIC_DEFINITIONS[metric]
        values = [latest_value(series_map.get(player.id)) for player in players]
        present = [value for value in values if value is not None]
        # When the spread across players is smaller than ordinary measurement noise, say so
        # instead of ranking them. Two boys 4mm apart are the same height.
        indistinguishable = (
            len(present) > 1 and (max(present) - min(present)) < _NOISE_FLOOR[metric]
        )
        metrics.append(
            {
                "label": label,
                "unit": unit,
                "higher_is_better": higher_is_better,
                "values": values,
                "indistinguishable": indistinguishable or None,
                "note": (
                    "Closer together than a single measurement is accurate to."
                    if indistinguishable
                    else None
                ),
            }
        )

    caveat = None
    ages = [cohort.age_years(player.date_of_birth, today) for player in players]
    known = [age for age in ages if age is not None]
    if basis == "maturity":
        # The maturity-offset method is unsettled, so this basis cannot be honoured yet.
        # Saying so beats quietly returning age-based numbers under a maturity heading.
        caveat = (
            "Maturity-adjusted comparison is not available yet: the ML track has not "
            "settled the maturity-offset method. These figures are raw and age-based."
        )
    elif len(known) > 1 and (max(known) - min(known)) > 1.5:
        caveat = (
            f"These players are {max(known) - min(known):.1f} years apart. At this age "
            f"that difference is larger than most of the gaps below."
        )

    return {
        "players": [
            {
                "player": player,
                "age_label": cohort.age_label(player.date_of_birth, today),
                "maturity_offset_years": None,
            }
            for player in players
        ],
        "basis": basis,
        "caveat": caveat,
        "metrics": metrics,
        "growth": [
            {
                "player_id": player.id,
                "points": [
                    {"date": at, "value": value}
                    for at, value in heights.get(player.id, [])
                ],
            }
            for player in players
        ],
        "seasons": pro_compare.league_seasons(db, players),
    }


# Below this spread, the players are reporting the same number. Height and weight are the
# generator's measurement noise; sprint is the timing resolution of a handheld stopwatch.
_NOISE_FLOOR = {"height_cm": 1.0, "weight_kg": 1.5, "sprint_10m_s": 0.05}


# ---------------------------------------------------------------------------
# Oversight
# ---------------------------------------------------------------------------


def build_oversight(db: Session, caller: Caller, sport: str) -> dict:
    """Federation-level aggregates. Counts only, no player rows leave this endpoint."""
    today = date.today()
    stale_cutoff = today - timedelta(days=STALE_AFTER_DAYS)

    players_tracked = db.execute(
        select(func.count())
        .select_from(Player)
        .where(Player.primary_sport == sport)
        .where(Player.status != PlayerStatus.MERGED)
    ).scalar_one()

    last_log_per_player = (
        select(
            Measurement.player_id.label("player_id"),
            func.max(Measurement.measured_at).label("last_at"),
        )
        .join(Player, Player.id == Measurement.player_id)
        .where(Player.primary_sport == sport)
        # Only growing players: an adult's height does not change, so an old reading is not a
        # stale record, and counting the pro tier would drown out the academies.
        .where(Player.is_minor.is_(True))
        .group_by(Measurement.player_id)
        .subquery()
    )
    stale_players = db.execute(
        select(func.count()).select_from(last_log_per_player).where(
            last_log_per_player.c.last_at < stale_cutoff
        )
    ).scalar_one()
    logged_players = db.execute(
        select(func.count()).select_from(last_log_per_player)
    ).scalar_one()

    age_tier_rows = db.execute(
        select(Player.tier, Player.date_of_birth)
        .where(Player.primary_sport == sport)
        .where(Player.status != PlayerStatus.MERGED)
        .where(Player.date_of_birth.is_not(None))
    ).all()
    by_age: dict[int, dict[str, int]] = {}
    for tier, dob in age_tier_rows:
        age = int((today - dob).days / cohort.DAYS_PER_YEAR)
        bucket = by_age.setdefault(age, {"pro": 0, "youth": 0, "diaspora": 0, "other": 0})
        # Tiers are football's; a player of another sport has none and is counted all the same.
        bucket[tier if tier in ("pro", "youth", "diaspora") else "other"] += 1

    academies = _academy_coverage(db, sport, today)
    by_region, unplaced = _coverage_by_governorate(db, sport)

    diaspora_total = db.execute(
        select(func.count())
        .select_from(Player)
        .where(Player.primary_sport == sport)
        .where(Player.tier == "diaspora")
        .where(Player.status != PlayerStatus.MERGED)
    ).scalar_one()
    diaspora_u21 = db.execute(
        select(func.count())
        .select_from(Player)
        .where(Player.primary_sport == sport)
        .where(Player.tier == "diaspora")
        .where(Player.status != PlayerStatus.MERGED)
        .where(Player.date_of_birth > today - timedelta(days=int(21 * cohort.DAYS_PER_YEAR)))
    ).scalar_one()

    return {
        "sport": sport,
        "players_tracked": players_tracked,
        "academies_reporting": len([row for row in academies if row["player_count"] > 0]),
        "stale_pct": round(100 * stale_players / logged_players, 1) if logged_players else 0.0,
        "open_flags": flags.open_flag_count(db),
        "by_region": by_region,
        "players_without_governorate": unplaced,
        "by_age_tier": [
            {"age": age, **counts} for age, counts in sorted(by_age.items())
        ],
        "academies": academies,
        "diaspora": {
            "total": diaspora_total,
            # Every under-21 player abroad. Who is uncapped would need national team appearances,
            # which nothing ingests yet.
            "under21": diaspora_u21,
            "new_this_month": db.execute(
                select(func.count())
                .select_from(Player)
                .where(Player.primary_sport == sport)
                .where(Player.tier == "diaspora")
                .where(Player.created_at > today - timedelta(days=30))
            ).scalar_one(),
        },
    }


def _coverage_by_governorate(db: Session, sport: str) -> tuple[list[dict], int]:
    """Players of this sport at a club in each governorate, all 27, empty ones included.

    A player counts where they play now (an affiliation with no end date). A governorate with
    no tracked players is listed with 0: that is the gap the federation is looking for, and
    leaving it out would hide it. Ordered by how many players, then by population, so the largest
    governorates nobody covers head the empty ones. Not by players per million: one club in a
    governorate of 400,000 would then outrank Cairo. Also returns how many players are at an
    Egyptian club with no governorate set, so they are not silently missing from the panel.
    """
    current = (
        select(
            Organization.region,
            func.count(func.distinct(PlayerOrganization.player_id)),
            func.count(func.distinct(Organization.id)),
        )
        .join(PlayerOrganization, PlayerOrganization.organization_id == Organization.id)
        .join(Player, Player.id == PlayerOrganization.player_id)
        .where(PlayerOrganization.end_date.is_(None))
        .where(Player.primary_sport == sport)
        .where(Player.status != PlayerStatus.MERGED)
        .where(Organization.country == "EG")
        .group_by(Organization.region)
    )
    counts = {region: (players, clubs) for region, players, clubs in db.execute(current).all()}
    unplaced = counts.pop(None, (0, 0))[0]
    rows = [
        {
            "code": g.code,
            "region": g.name,
            "region_ar": g.name_ar,
            "players": counts.get(g.code, (0, 0))[0],
            "clubs": counts.get(g.code, (0, 0))[1],
            "population_m": round(g.population / 1_000_000, 2),
        }
        for g in regions.GOVERNORATES.values()
    ]
    rows.sort(key=lambda r: (-r["players"], -r["population_m"], r["region"]))
    return rows, unplaced


def _academy_coverage(db: Session, sport: str, today: date) -> list[dict]:
    """Per-organization coverage: how many players, how stale, how much consent. Staleness is over
    the organization's growing players only, and None for one with none (see `build_oversight`)."""
    organizations = list(
        db.execute(
            select(Organization)
            .where(Organization.type.in_(("academy", "club")))
            .order_by(Organization.name)
        ).scalars()
    )

    filmed = video.filmed_by_academy(db, sport, video.season_start(today))
    rows: list[dict] = []
    for organization in organizations:
        player_ids = list(
            db.execute(
                select(PlayerOrganization.player_id)
                .join(Player, Player.id == PlayerOrganization.player_id)
                .where(PlayerOrganization.organization_id == organization.id)
                .where(PlayerOrganization.end_date.is_(None))
                .where(Player.primary_sport == sport)
                .where(Player.status != PlayerStatus.MERGED)
            ).scalars()
        )
        if not player_ids:
            continue

        youth_ids = list(
            db.execute(select(Player.id).where(Player.id.in_(player_ids), Player.is_minor.is_(True))).scalars()
        )
        last_logs = db.execute(
            select(Measurement.player_id, func.max(Measurement.measured_at))
            .where(Measurement.player_id.in_(youth_ids))
            .group_by(Measurement.player_id)
        ).all() if youth_ids else []
        staleness = [(today - last_at).days for _, last_at in last_logs]

        film = filmed.get(organization.id)
        complete = sum(
            1 for player_id in player_ids if consent_complete(consent_state(db, player_id))
        )

        rows.append(
            {
                "organization": organization,
                "player_count": len(player_ids),
                "youth_players": len(youth_ids),
                "last_submission_days": min(staleness) if staleness else None,
                "median_staleness_days": int(statistics.median(staleness)) if staleness else None,
                "consent_complete_pct": (
                    round(100 * complete / len(player_ids), 1) if player_ids else 0.0
                ),
                "open_flags": flags.open_flag_count(db, organization.id),
                "match_videos": film["videos"] if film else 0,
                "last_filmed_on": film["last"] if film else None,
                "players_named_on_video": len(film["players"] & set(player_ids)) if film else 0,
            }
        )
    return rows

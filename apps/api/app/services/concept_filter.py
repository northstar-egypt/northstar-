"""Which players a concept from the search box (app/concepts.py) actually picks out.

Each concept is computed the way the rest of the platform already computes it, so the search
never claims something the profile would not show:

- Height and sprint: the latest reading's percentile against players of the same age and
  gender, exactly as the profile's percentile bars (services/cohort.py). Small for age is the
  bottom quarter of height, tall the top quarter, fast the quickest quarter of 10 m sprint
  times. A player whose cohort is too small for the profile to quote a percentile is never
  matched: the search does not know, so it does not say.
- Fast on video: the median of the player's top speeds in the matches filmed (services/video.py,
  `top_speeds`), against players of the same gender and age on the day they were last filmed, ages
  pooled as the profile pools them. A match where the player was seen for under 20 minutes, all
  tracks added up, says little about a top speed, so it is not used.
- Overlooked talent: a live overlooked-talent flag (open or awaiting information), the same ones the
  profile lists.
- Strong against other players: a table tennis rating the profile would show (its range
  narrow enough), in the top quarter of shown ratings of the same gender. Boys and girls never
  meet, so their ratings are separate scales and are never ranked together. Fewer shown
  ratings in a gender than the profile's minimum cohort means nobody is matched.
- A searchable sport statistic: the player's value from their own records, pooled as the
  profile pools it (sports.summarise), against everyone in the same kind of record and the
  same tier. Better quarter wins. Players with fewer records than the module's `minBasis`,
  or in a group smaller than the profile's minimum cohort, are never matched.

Concepts combine with AND, like every other filter.

Every concept above compares a player with everyone else, so each is analytics on the
player's data. A player whose analytics consent is not in effect is never matched by any of
them, and is left out of the populations the others are ranked against (the cohort reference,
the statistics table, the ratings).
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import date

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app import sports
from app.concepts import Concept
from app.models.enums import ConsentPurpose
from app.models.flag import Flag
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.services import cohort, flags, rating, video, views
from app.services.access import consent_signature, consent_subquery

QUARTER = 25

_BODY = {
    "height_low": ("height_cm", lambda pct: pct <= QUARTER),
    "height_high": ("height_cm", lambda pct: pct >= 100 - QUARTER),
    # Lower sprint time is faster, so the fastest quarter has the lowest percentile.
    "sprint_fast": ("sprint_10m_s", lambda pct: pct <= QUARTER),
}


def matching_ids(
    db: Session, stmt: Select, wanted: list[Concept], today: date
) -> set[uuid.UUID]:
    """Players left by `stmt` that every concept in `wanted` picks out."""
    rows = db.execute(
        stmt.with_only_columns(
            Player.id, Player.sex, Player.date_of_birth, Player.primary_sport, Player.tier
        ).order_by(None)
    ).all()
    remaining = {row.id: row for row in rows}
    if wanted:
        consented = set(
            db.execute(consent_subquery(ConsentPurpose.ANALYTICS.value, today)).scalars()
        )
        remaining = {pid: row for pid, row in remaining.items() if pid in consented}
    for concept in wanted:
        if not remaining:
            break
        if concept.kind in _BODY:
            keep = _body(db, remaining, concept.kind, today)
        elif concept.kind == "video_speed":
            keep = _video_speed(db, remaining, consented)
        elif concept.kind == "flag":
            keep = _flagged(db, set(remaining), concept.key)
        elif concept.kind == "stat":
            keep = _stat(db, remaining, concept)
        elif concept.kind == "rating":
            keep = _rating(db, remaining)
        else:
            keep = set(remaining)  # a no-data concept never filters
        remaining = {pid: row for pid, row in remaining.items() if pid in keep}
    return set(remaining)


def _body(db: Session, rows: dict, kind: str, today: date) -> set[uuid.UUID]:
    metric, test = _BODY[kind]
    reference = cohort.get_reference(db)
    series = views.measurement_series(db, list(rows), metric)
    keep = set()
    for pid, row in rows.items():
        value = views.latest_value(series.get(pid))
        age = cohort.age_years(row.date_of_birth, today)
        if value is None or age is None:
            continue
        observations, _, _ = reference.cohort_for(metric, row.sex, age)
        if len(observations) < cohort.MIN_COHORT:
            continue
        if test(cohort.percentile_of(observations, value)):
            keep.add(pid)
    return keep


def _video_speed(db: Session, rows: dict, consented: set[uuid.UUID]) -> set[uuid.UUID]:
    speeds = video.top_speeds(db, consented)
    who = {pid: (sex, cohort.age_years(born, speeds[pid].day)) for pid, sex, born in db.execute(
        select(Player.id, Player.sex, Player.date_of_birth).where(Player.id.in_(speeds)))}
    reference = cohort.CohortReference()
    for pid, (sex, age) in who.items():
        if sex is not None and age is not None:
            reference.buckets.setdefault(("top_speed_ms", sex, round(age)), []).append(speeds[pid].value)
    for values in reference.buckets.values():
        values.sort()
    keep = set()
    for pid in rows.keys() & who.keys():
        sex, age = who[pid]
        if age is None:
            continue
        peers, _, _ = reference.cohort_for("top_speed_ms", sex, age)
        if len(peers) >= cohort.MIN_COHORT and cohort.percentile_of(peers, speeds[pid].value) >= 100 - QUARTER:
            keep.add(pid)
    return keep


def _flagged(db: Session, ids: set[uuid.UUID], flag_type: str) -> set[uuid.UUID]:
    return set(
        db.execute(
            select(Flag.player_id)
            .where(Flag.player_id.in_(ids))
            .where(Flag.type == flag_type)
            .where(Flag.status.in_(flags.LIVE_STATUSES))
            .where(flags.shown_flags())
        ).scalars()
    )


# ---------------------------------------------------------------------------
# Sport statistics: every player's value, cached like the cohort reference
# ---------------------------------------------------------------------------

_TTL_SECONDS = 300
# (schema_ref, stat key) -> {player id: (value, basis)}
_stats: dict[tuple[str, str], dict[uuid.UUID, tuple[float, int]]] = {}
_stats_built = 0.0
# The consent table as it was when `_stats` was built. A change rebuilds it at once.
_stats_consents: tuple = ()
_lock = threading.Lock()


def _build_stats(db: Session) -> dict:
    modules = sports.registry()
    by_player: dict[tuple[uuid.UUID, str], list[dict]] = {}
    for pid, ref, metrics in db.execute(
        select(
            PerformanceEntry.player_id, PerformanceEntry.schema_ref, PerformanceEntry.metrics
        ).where(
            PerformanceEntry.player_id.in_(consent_subquery(ConsentPurpose.ANALYTICS.value))
        )
    ):
        period = sports.period_for(ref, modules)
        if period is None or sports.validate(metrics, ref, modules):
            continue  # a record that fails its module does not count, as on the profile
        by_player.setdefault((pid, ref), []).append(metrics)
    table: dict[tuple[str, str], dict] = {}
    for (pid, ref), records in by_player.items():
        period = sports.period_for(ref, modules)
        for stat in sports.summarise(period, records):
            table.setdefault((ref, stat["key"]), {})[pid] = (stat["value"], stat["basis"])
    return table


def _stat_table(db: Session) -> dict:
    global _stats, _stats_built, _stats_consents
    consents = consent_signature(db, ConsentPurpose.ANALYTICS.value)
    with _lock:
        if time.time() - _stats_built > _TTL_SECONDS or _stats_consents != consents:
            _stats = _build_stats(db)
            _stats_built = time.time()
            _stats_consents = consents
        return _stats


def reset_cache() -> None:
    global _stats_built
    with _lock:
        _stats_built = 0.0


def _stat(db: Session, rows: dict, concept: Concept) -> set[uuid.UUID]:
    table = _stat_table(db)
    modules = sports.registry()
    tiers = dict(db.execute(select(Player.id, Player.tier)).all())
    keep = set()
    for sport in concept.sports:
        for ref, period in modules[sport].periods.items():
            spec = next((s for s in period.derived if s["key"] == concept.key), None)
            if spec is None or "search" not in spec:
                continue
            min_basis = spec["search"]["minBasis"]
            values = {
                pid: value
                for pid, (value, basis) in table.get((ref, concept.key), {}).items()
                if basis >= min_basis
            }
            groups: dict[str | None, list[float]] = {}
            for pid, value in values.items():
                groups.setdefault(tiers.get(pid), []).append(value)
            for pid in rows:
                if pid not in values:
                    continue
                group = sorted(groups.get(tiers.get(pid), []))
                if len(group) < cohort.MIN_COHORT:
                    continue
                pct = cohort.percentile_of(group, values[pid])
                better = pct >= 100 - QUARTER if concept.better == "higher" else pct <= QUARTER
                if better:
                    keep.add(pid)
    return keep


def _rating(db: Session, rows: dict) -> set[uuid.UUID]:
    shown = rating.shown_strengths(db)
    by_gender: dict[str, list[float]] = {}
    for gender, theta in shown.values():
        by_gender.setdefault(gender, []).append(theta)
    keep = set()
    for pid in rows:
        entry = shown.get(rating.surviving_id(db, pid))
        if entry is None:
            continue
        gender, theta = entry
        group = sorted(by_gender[gender])
        if len(group) < cohort.MIN_COHORT:
            continue
        if cohort.percentile_of(group, theta) >= 100 - QUARTER:
            keep.add(pid)
    return keep

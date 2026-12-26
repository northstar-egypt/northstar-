"""Moments kept from a match video, and what they add up to for each player.

A mark is seen by whoever made it and the people of their organisation, on clips they may open; only
its author can change or delete it. The numbers beside it are the server's own reading of the marks. The
totals count saved moments only, so they are what somebody chose to keep and never a player's whole match.
"""

from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from app.models.video_analysis import VideoAnalysis
from app.models.video_mark import VideoMark
from app.services.access import Caller
from app.services.video import NotFound, Refused

MOST = 500  # marks of one organisation on one clip
SET_UP_SECONDS = 10.0  # a shot this soon after a pass arrived was made by that pass


def _shared(caller: Caller) -> ColumnElement[bool]:
    mine = VideoMark.user_id == caller.user_id
    return mine if caller.organization_id is None else or_(mine, VideoMark.organization_id == caller.organization_id)


def of_clip(db: Session, caller: Caller, clip: VideoAnalysis) -> list[VideoMark]:
    return list(db.scalars(select(VideoMark).where(VideoMark.video_analysis_id == clip.id, _shared(caller))
                           .order_by(VideoMark.kick, VideoMark.created_at, VideoMark.id)))


def keep(db: Session, caller: Caller, clip: VideoAnalysis, said: dict, was_right: bool | None) -> VideoMark:
    """Save a reading. The same moment marked again by the same person is the same mark."""
    arrive = said["arrive"] if said["second"] is not None else None
    again = db.scalar(select(VideoMark).where(
        VideoMark.video_analysis_id == clip.id, VideoMark.user_id == caller.user_id,
        VideoMark.first_track == said["first"], VideoMark.second_track.is_not_distinct_from(said["second"]),
        VideoMark.kick == said["kick"], VideoMark.arrive.is_not_distinct_from(arrive)))
    if again is not None:
        if was_right is not None:
            again.was_right = was_right
        return again
    count = db.scalar(select(func.count()).select_from(VideoMark).where(VideoMark.video_analysis_id == clip.id, _shared(caller)))
    if count >= MOST:
        raise Refused(f"This clip already has {MOST} saved moments. Remove some to save more.")
    mark = VideoMark(
        video_analysis_id=clip.id, user_id=caller.user_id, organization_id=caller.organization_id,
        first_track=said["first"], second_track=said["second"], kick=said["kick"], arrive=arrive, was_right=was_right,
        reading={k: said[k] for k in ("kind", "verdict", "before", "after", "metres", "forward")}
        | {"xg": said["shot"]["xg"] if said["shot"] else None})
    db.add(mark)
    db.flush()
    return mark


def own(db: Session, caller: Caller, clip: VideoAnalysis, mark_id: uuid.UUID) -> VideoMark:
    mark = db.scalar(select(VideoMark).where(VideoMark.id == mark_id, VideoMark.video_analysis_id == clip.id,
                                             VideoMark.user_id == caller.user_id))
    if mark is None:
        raise NotFound("No such saved moment of yours.")
    return mark


def totals(marks: list[VideoMark], same: dict[int, int] | None = None) -> list[dict]:
    """One row per player with a saved moment, the most dangerous first. `same` sends a track to the one that
    stands for its player, when several were given the same name.

    Two people who saved the same moment count once, and a reading somebody called wrong does not count."""
    who = (same or {}).get
    kept: list[tuple[VideoMark, int, int | None]] = []
    for m in sorted(marks, key=lambda m: m.kick):
        first, second = who(m.first_track, m.first_track), who(m.second_track, m.second_track)
        twin = next((k for k, (o, a, b) in enumerate(kept) if (a, b) == (first, second) and m.kick - o.kick < 1.0
                     and o.reading["kind"] == m.reading["kind"]), None)
        if twin is None:
            kept.append((m, first, second))
        elif m.was_right is False:
            kept[twin] = (m, first, second)
    rows: dict[int, dict] = defaultdict(lambda: {
        "passes": 0, "opened": 0, "runs": 0, "lost": 0, "shots": 0, "forward_m": 0.0, "danger_added": 0.0,
        "xg": 0.0, "xa": 0.0})
    passed: tuple[VideoMark, int, int | None] | None = None  # the pass the ball last came from
    for m, first, second in kept:
        r, kind = m.reading, m.reading["kind"]
        if m.was_right is not False:
            row = rows[first]
            row[{"pass": "passes", "carry": "runs", "lost": "lost", "shot": "shots"}[kind]] += 1
            if kind in ("pass", "carry"):
                row["opened"] += r["verdict"] == "opened"
                row["forward_m"] += max(0.0, r["forward"] or 0.0)
                if r["verdict"] and r["before"] is not None and r["after"] is not None:  # a "not sure" adds nothing
                    row["danger_added"] += r["after"] - r["before"]
            if kind == "shot":
                row["xg"] += r["xg"] or 0.0
                if passed and passed[2] == first and passed[1] != first and 0 <= m.kick - passed[0].arrive <= SET_UP_SECONDS:
                    rows[passed[1]]["xa"] += r["xg"] or 0.0
        # A run by whoever got the pass does not break the link from the pass to the shot.
        if kind == "pass":
            passed = (m, first, second)
        elif not (kind == "carry" and passed and passed[2] == first):
            passed = None
    out = [{"track": track, **{k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}}
           for track, row in rows.items()]
    return sorted(out, key=lambda r: (-(r["danger_added"] + r["xg"] + r["xa"]), r["track"]))

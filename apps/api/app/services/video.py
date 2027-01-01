"""Who a tracked player on a match video is, and what a player's file shows of their clips.

The tracker follows people without knowing who they are (models/video_analysis.py). A coach says
who one is, once per track; nothing here ever guesses (decision 0014, point 2). Naming a track
copies its numbers into an ordinary PerformanceEntry, validated by the sport module's video
period, so the player's record holds them and they are deleted, exported and merged with the rest
of it. The clip's report keeps, under "named", which entry belongs to which track. A name is
always read through the entry, so it follows a merged record and goes when the player does.

A coach names players of their own academy only, and only they or an admin can take a name off.
Anyone else sees a name only if they could open that player's file; otherwise the track is
said to be named and not whose it is.

A clip a coach uploaded belongs to their academy: for a coach of another one it does not exist
(`open_to`). Clips of outside footage, loaded by hand, belong to nobody and stay open.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from statistics import median

from sqlalchemy import ColumnElement, delete, or_, select, true
from sqlalchemy.orm import Session

from app import sports
from app.config import get_settings
from app.models.audit_log import AuditLog
from app.models.enums import PerformanceSource
from app.models.match import Match
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.models.video_analysis import VideoAnalysis
from app.models.video_upload import VideoUpload
from app.services.access import Caller, may_view, permissions, visible_players

NAMED = "named"
# A top speed needs time to show: a player filmed for a minute may never have had to sprint. Our
# own choice, not a measured one; 20 minutes in one match is about a quarter of a youth match.
SPEED_MINUTES = 20.0


class NotFound(LookupError):
    """No such clip, track or player for this caller."""


class Refused(ValueError):
    """A name that cannot be given, said in words the coach can act on."""


def open_to(caller: Caller) -> ColumnElement[bool]:
    """The clips this caller may open. Who may read match video at all is the router's check."""
    if caller.is_coach:
        return or_(VideoAnalysis.organization_id.is_(None),
                   VideoAnalysis.organization_id == caller.organization_id)
    return true()


def find(db: Session, caller: Caller, video_id: uuid.UUID) -> VideoAnalysis:
    clip = db.execute(select(VideoAnalysis).where(VideoAnalysis.id == video_id, open_to(caller))).scalar_one_or_none()
    if clip is None:
        raise NotFound("No such video analysis.")
    return clip


def file_name(source: str, external_id: str | None) -> str | None:
    """Where a clip's video is, under VIDEO_DIR. An upload's file is named by the upload. Outside
    footage is put in `clips` by the loader (data/pipelines/video/load.py --video)."""
    if not external_id:
        return None
    if source == PerformanceSource.ACADEMY_VIDEO.value:
        try:
            return f"{uuid.UUID(external_id)}.mp4"
        except ValueError:
            return None
    return "clips/" + re.sub(r"[^A-Za-z0-9-]+", "_", f"{source}-{external_id}") + ".mp4"


def file_of(clip: VideoAnalysis) -> Path | None:
    """The clip's video, or None when this server does not have it."""
    root, name = get_settings().video_dir, file_name(clip.source, clip.external_id)
    path = Path(root) / name if root and name else None
    return path if path is not None and path.is_file() else None


def remove_clip(db: Session, clip: VideoAnalysis) -> int:
    """Delete a clip and the records of the players named on it. Returns how many records."""
    entries = list(clip.report.get(NAMED, {}).values())
    gone = db.execute(delete(PerformanceEntry).where(PerformanceEntry.id.in_(entries))).rowcount if entries else 0
    db.delete(clip)
    db.flush()
    return gone


def _entries(db: Session, clips: list[VideoAnalysis]) -> dict[uuid.UUID, tuple[PerformanceEntry, Player]]:
    """Every entry the clips' names point at that still exists, with its player."""
    ids = [uuid.UUID(i) for clip in clips for i in clip.report.get(NAMED, {}).values()]
    if not ids:
        return {}
    rows = db.execute(select(PerformanceEntry, Player).join(Player, Player.id == PerformanceEntry.player_id)
                      .where(PerformanceEntry.id.in_(ids))).all()
    return {entry.id: (entry, player) for entry, player in rows}


def _named(db: Session, clip: VideoAnalysis) -> dict[int, tuple[PerformanceEntry, Player]]:
    found = _entries(db, [clip])
    pairs = ((int(track), found.get(uuid.UUID(entry))) for track, entry in clip.report.get(NAMED, {}).items())
    return {track: pair for track, pair in pairs if pair is not None}


def _match_day(db: Session, clip: VideoAnalysis) -> date | None:
    match = db.get(Match, clip.match_id) if clip.match_id else None
    if match:
        return match.kickoff.date()
    return db.scalar(select(VideoUpload.played_on).where(VideoUpload.video_analysis_id == clip.id))


def names(db: Session, caller: Caller, clip: VideoAnalysis) -> tuple[dict[int, dict], date | None]:
    """What the caller may know about each named track, and the day the match was played, if known."""
    named = _named(db, clip)
    out = {}
    for track, (_, player) in named.items():
        seen = may_view(db, caller, player)[0]
        out[track] = {"player_id": str(player.id) if seen else None,
                      "full_name": player.full_name if seen else None,
                      "removable": permissions(db, caller, player)["can_log"]}
    day = _match_day(db, clip) or next((entry.period_start for entry, _ in named.values()), None)
    return out, day


def _locked(db: Session, caller: Caller, video_id: uuid.UUID) -> VideoAnalysis:
    """The clip, locked: two coaches naming at once must not overwrite each other's name."""
    clip = db.execute(select(VideoAnalysis).where(VideoAnalysis.id == video_id, open_to(caller)).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()
    if clip is None:
        raise NotFound("No such video analysis.")
    return clip


def _track(clip: VideoAnalysis, track: int) -> dict:
    found = next((p for p in clip.report.get("players", []) if p["track"] == track), None)
    if found is None:
        raise NotFound("No such tracked player in this clip.")
    return found


def _audit(db: Session, caller: Caller, action: str, player_id: uuid.UUID, clip: VideoAnalysis, track: int) -> None:
    db.add(AuditLog(actor_user_id=caller.user_id, action=action, entity_type="player", entity_id=player_id,
                    event_metadata={"video": str(clip.id), "track": track}))


def name_track(db: Session, caller: Caller, video_id: uuid.UUID, track: int, *,
               player_id: uuid.UUID, played_on: date) -> None:
    """Say that a track is this player. Raises NotFound or Refused."""
    player = db.execute(visible_players(caller).where(Player.id == player_id)).scalar_one_or_none()
    if player is None or not permissions(db, caller, player)["can_log"]:
        raise NotFound("No such player.")
    clip = _locked(db, caller, video_id)
    tracked = _track(clip, track)
    if player.primary_sport != clip.sport:
        raise Refused("This player plays another sport.")
    named = _named(db, clip)
    if track in named:
        raise Refused("This player already has a name. Take it off first if it is wrong.")
    teams = {p["track"]: p["team"] for p in clip.report["players"]}
    if any(who.id == player.id and teams.get(other) != tracked["team"] for other, (_, who) in named.items()):
        raise Refused("You already named this player on the other team in this clip.")
    if played_on > date.today():
        raise Refused("The match has not been played yet. Check the date.")
    if played_on < date.today() - timedelta(days=3650):
        raise Refused("Check the date: that is more than ten years ago.")
    if player.date_of_birth and played_on <= player.date_of_birth:
        raise Refused("Check the date: this player was not born yet.")
    known = _match_day(db, clip) or next((entry.period_start for entry, _ in named.values()), None)
    if known is not None and known != played_on:
        raise Refused(f"This clip is already dated {known.isoformat()}. One clip is one match day.")
    problems = sports.validate(tracked["metrics"], clip.player_schema_ref)
    if problems:
        raise Refused(f"These numbers cannot be stored: {problems[0]}.")
    period = sports.period_for(clip.player_schema_ref)
    entry = PerformanceEntry(
        player_id=player.id, sport=clip.sport, period_type=period.period_type, period_start=played_on,
        organization_id=caller.organization_id, metrics=tracked["metrics"], schema_ref=clip.player_schema_ref,
        source=clip.source, is_validated=True)
    db.add(entry)
    db.flush()
    keep = {str(t): str(e.id) for t, (e, _) in named.items()}
    clip.report = clip.report | {NAMED: keep | {str(track): str(entry.id)}}
    _audit(db, caller, "video.name", player.id, clip, track)
    db.flush()


def unname_track(db: Session, caller: Caller, video_id: uuid.UUID, track: int) -> None:
    """Take a name off a track, and its numbers off the player's record."""
    clip = _locked(db, caller, video_id)
    _track(clip, track)
    named = _named(db, clip)
    if track not in named:
        raise NotFound("Nobody is named on this track.")
    entry, player = named.pop(track)
    if not permissions(db, caller, player)["can_log"]:
        raise NotFound("Nobody of yours is named on this track.")
    db.delete(entry)
    clip.report = clip.report | {NAMED: {str(t): str(e.id) for t, (e, _) in named.items()}}
    _audit(db, caller, "video.unname", player.id, clip, track)
    db.flush()


@dataclass(frozen=True)
class TopSpeed:
    value: float  # metres a second, the median of `matches` matches' top speeds
    matches: int
    day: date  # the latest of them
    # The median error of a top speed on the worst graded of those clips, or None when one of them was
    # not graded.
    error: float | None

    def words(self) -> str:
        over = f", the middle of {self.matches} matches" if self.matches > 1 else ""
        trust = f"half of such readings are within {self.error:.2f} m/s" if self.error is not None else "accuracy not measured"
        return f"top speed {self.value:.1f} m/s on video{over}; {trust}"


def top_speeds(db: Session, player_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, TopSpeed]:
    """Each player's usual top speed on match video: the median of his matches' top speeds.

    Not the best of them, which would favour whoever was filmed most: ten matches are ten chances at a
    high number. The tracker loses people, so a coach may name one player on several tracks; a match's
    minutes are added up over them, and the match counts from SPEED_MINUTES."""
    named = {uuid.UUID(entry): (accuracy or {}).get("top_speed_error_median_ms")
             for names_, accuracy in db.execute(select(VideoAnalysis.report[NAMED], VideoAnalysis.report["accuracy"])
                                                .where(VideoAnalysis.report.has_key(NAMED))).all()
             for entry in names_.values()}
    rows = db.execute(select(PerformanceEntry.id, PerformanceEntry.player_id, PerformanceEntry.period_start,
                             PerformanceEntry.metrics).where(PerformanceEntry.id.in_(named))).all()
    wanted = set(player_ids)
    # A player has one match a day, whether it came as one clip or as two halves.
    matches: dict[uuid.UUID, dict[date, list]] = {}
    for entry_id, player_id, day, metrics in rows:
        if player_id in wanted and "top_speed_ms" in metrics:
            matches.setdefault(player_id, {}).setdefault(day, []).append(
                (metrics.get("minutes", 0), metrics["top_speed_ms"], named[entry_id]))
    out: dict[uuid.UUID, TopSpeed] = {}
    for player_id, days in matches.items():
        seen = {day: tracks for day, tracks in days.items() if sum(t[0] for t in tracks) >= SPEED_MINUTES}
        if seen:
            errors = [error for tracks in seen.values() for _, _, error in tracks]
            out[player_id] = TopSpeed(median(max(t[1] for t in tracks) for tracks in seen.values()), len(seen), max(seen),
                                      None if None in errors else max(errors))
    return out


def for_player(db: Session, caller: Caller, player_id: uuid.UUID) -> list[dict]:
    """Every clip this player is named on, newest match first. Raises NotFound."""
    player = db.execute(visible_players(caller).where(Player.id == player_id)).scalar_one_or_none()
    if player is None or not may_view(db, caller, player)[0]:
        raise NotFound("No such player.")
    clips = list(db.execute(select(VideoAnalysis).where(VideoAnalysis.report.has_key(NAMED))
                            .order_by(VideoAnalysis.title)).scalars())
    found = _entries(db, clips)
    out = []
    for clip in clips:
        tracked = {p["track"]: p for p in clip.report.get("players", [])}
        for track, entry_id in clip.report[NAMED].items():
            entry, who = found.get(uuid.UUID(entry_id), (None, None))
            if who is None or who.id != player.id or int(track) not in tracked:
                continue
            # A player's file shows their own part of a clip the reader may not open.
            can_open = not caller.is_coach or clip.organization_id in (None, caller.organization_id)
            out.append({"can_open": can_open, "clip": clip, "played_on": entry.period_start, "track": tracked[int(track)]})
    return sorted(out, key=lambda row: row["played_on"], reverse=True)

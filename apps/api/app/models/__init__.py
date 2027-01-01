"""ORM models for the shared core schema.

Every model module is imported here so that Alembic autogenerate and metadata creation see
the full set of tables on Base.metadata. The concrete tables come from docs/schema.md
(shared core + JSON sport modules; see CLAUDE.md).

Import order matters only in that all models must be imported before the mapper is configured;
relationships use string references, so the modules themselves can be listed in any order.
"""

from app.db import Base  # noqa: F401  (re-exported so Alembic env can import metadata)
from app.models.audit_log import AuditLog
from app.models.consent import Consent
from app.models.flag import Flag, FlagEvent
from app.models.fixture import Fixture
from app.models.match import Match
from app.models.match_event import MatchEvent
from app.models.measurement import Measurement
from app.models.opponent_clip import OpponentClip
from app.models.organization import Organization
from app.models.performance_entry import PerformanceEntry
from app.models.player import Player
from app.models.player_organization import PlayerOrganization
from app.models.player_submission import PlayerSubmission
from app.models.release_decision import ReleaseRecord
from app.models.scout_case import CaseEntry, ScoutCase
from app.models.shortlist_entry import ShortlistEntry
from app.models.team_season_stat import TeamSeasonStat
from app.models.user import User
from app.models.video_analysis import VideoAnalysis
from app.models.video_mark import VideoMark
from app.models.video_upload import VideoUpload

__all__ = [
    "Base",
    "AuditLog",
    "CaseEntry",
    "Consent",
    "Flag",
    "FlagEvent",
    "Fixture",
    "Match",
    "MatchEvent",
    "Measurement",
    "OpponentClip",
    "Organization",
    "PerformanceEntry",
    "Player",
    "PlayerOrganization",
    "PlayerSubmission",
    "ReleaseRecord",
    "ScoutCase",
    "ShortlistEntry",
    "TeamSeasonStat",
    "User",
    "VideoAnalysis",
    "VideoMark",
    "VideoUpload",
]

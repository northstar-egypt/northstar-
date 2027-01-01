"""Controlled value sets for the core schema.

docs/schema.md leaves "Postgres enum vs lookup table vs plain string" as an open question
per enum, and notes that several value sets are not finalized. To avoid locking the database
into values that will change (every change to a native Postgres enum or CHECK constraint is a
migration), the model columns are plain string/text for now. These `StrEnum` classes are the
single reference for the intended values, used by the application and pipeline validation
layers. When the team settles the value sets, we can promote the hot ones to a DB constraint.

TODO (data engineering + security): confirm final value sets at the first meeting, then
decide which of these become native Postgres enums or lookup tables.
"""

from enum import StrEnum


class PlayerSex(StrEnum):
    MALE = "male"
    FEMALE = "female"


class Sport(StrEnum):
    FOOTBALL = "football"
    TABLE_TENNIS = "table_tennis"


class FootballTier(StrEnum):
    PRO = "pro"
    YOUTH = "youth"
    DIASPORA = "diaspora"


class PlayerStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"
    MERGED = "merged"


class OrganizationType(StrEnum):
    CLUB = "club"
    ACADEMY = "academy"
    NATIONAL_TEAM = "national_team"
    FEDERATION = "federation"


class PlayerOrganizationRole(StrEnum):
    PLAYER = "player"
    YOUTH_PROSPECT = "youth_prospect"
    TRIALIST = "trialist"


class MeasurementSource(StrEnum):
    COACH_LOGGED = "coach_logged"
    SELF_SUBMITTED = "self_submitted"
    IMPORT = "import"
    API = "api"


class MeasurementConfidence(StrEnum):
    MEASURED = "measured"
    ESTIMATED = "estimated"


class PeriodType(StrEnum):
    MATCH = "match"
    SESSION = "session"
    TOURNAMENT = "tournament"
    SEASON_AGGREGATE = "season_aggregate"


class PerformanceSource(StrEnum):
    API = "api"
    SCRAPE = "scrape"
    COACH_LOGGED = "coach_logged"
    SELF_SUBMITTED = "self_submitted"
    IMPORT = "import"
    # A match event tagged by a coach from video (models/match_event.py).
    COACH_TAGGED = "coach_tagged"
    # StatsBomb open data, loaded by data/pipelines/statsbomb (decision 0008).
    STATSBOMB = "statsbomb"
    # FootyStats, loaded by data/pipelines/footystats (the professional tier's real source).
    FOOTYSTATS = "footystats"
    # Free public pages, loaded by data/pipelines/egypt (the real Egyptian league's results).
    PUBLIC_RECORD = "public_record"
    # SoccerTrack v2 (CC BY 4.0) fixed-camera footage, analysed by ml/vision; local only.
    SOCCERTRACK = "soccertrack"
    # A coach's own match video, uploaded and analysed by ml/vision (decision 0017).
    ACADEMY_VIDEO = "academy_video"


class UserRole(StrEnum):
    COACH = "coach"
    SCOUT = "scout"
    FEDERATION = "federation"
    PLAYER = "player"
    ADMIN = "admin"


class FlagType(StrEnum):
    """What a flag claims. One queue, three kinds of claim.

    Fraud, duplicate and anomaly are different models with different evidence, but they are
    the same job for the person reviewing: look, decide, move on. `overlooked` and `breakout`
    are not integrity concerns at all; they surface on the player profile and the scout's home
    rather than on the integrity board, and the board filters by type.

    `late_bloomer` is retired (docs/decisions/0015): it read height, not football. Nothing raises
    or shows it, and the value stays so the decisions already made on old rows can be read.
    """

    OVERLOOKED = "overlooked"
    LATE_BLOOMER = "late_bloomer"
    FRAUD = "fraud"
    DUPLICATE = "duplicate"
    ANOMALY = "anomaly"
    BREAKOUT = "breakout"
    CONSENT = "consent"


class FlagStatus(StrEnum):
    OPEN = "open"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"
    NEEDS_INFO = "needs_info"


class FlagAction(StrEnum):
    """Entries in a flag's append-only history."""

    RAISED = "raised"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"
    NEEDS_INFO = "needs_info"
    REOPENED = "reopened"
    COMMENTED = "commented"


class SubmissionStatus(StrEnum):
    """Where a diaspora submission stands (models/player_submission.py, decision 0011)."""

    PENDING = "pending"
    # A minor submitted by someone who cannot record their guardian's consent: the federation
    # records it before anything else happens.
    AWAITING_CONSENT = "awaiting_consent"
    # The reviewer asked for more; the submitter edits and it is pending again.
    NEEDS_INFO = "needs_info"
    APPROVED = "approved"
    REJECTED = "rejected"


class EligibilityBasis(StrEnum):
    """Why a submitted player could play for Egypt, as the submitter claims it. The reviewer
    checks it outside the platform."""

    EGYPTIAN_NATIONALITY = "egyptian_nationality"
    BORN_IN_EGYPT = "born_in_egypt"
    PARENT_BORN_IN_EGYPT = "parent_born_in_egypt"
    GRANDPARENT_BORN_IN_EGYPT = "grandparent_born_in_egypt"
    OTHER = "other"


class ConsentPurpose(StrEnum):
    DATA_STORAGE = "data_storage"
    ANALYTICS = "analytics"
    SCOUTING_VISIBILITY = "scouting_visibility"


class CaseSource(StrEnum):
    """What put a player in front of the scout who opened the case."""

    OVERLOOKED = "overlooked"
    BREAKOUT = "breakout"
    SCOUT = "scout"


class CaseEntryKind(StrEnum):
    REPORT = "report"
    DECISION = "decision"


class ReleaseDecision(StrEnum):
    KEEP = "keep"
    WAIT = "wait"
    RELEASE = "release"


class CaseVerdict(StrEnum):
    SIGN = "sign"
    WATCH = "watch"
    DROP = "drop"

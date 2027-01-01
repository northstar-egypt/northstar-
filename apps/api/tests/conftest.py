"""Test fixtures for the API.

These tests need a real PostgreSQL. The models use JSONB, ARRAY and `gen_random_uuid()`,
none of which SQLite provides, and faking them would mean testing a different schema from the
one that runs. `docker compose -f docker/docker-compose.yml up -d db` is enough. When no
database is reachable the whole suite skips with a message saying how to start one, rather
than failing with a connection error that looks like a broken test.

Each test runs inside a transaction that is rolled back afterwards, so the suite can be run
against a database that already holds the synthetic dataset without disturbing it.

The fixture builds its own small, known population rather than relying on whatever rows
happen to be present. The access-control assertions are about specific players with specific
consent states, and a test that depends on which player the generator happened to make a
minor is a test that fails for the wrong reason six months from now.
"""

from __future__ import annotations

import os
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

DEFAULT_URL = "postgresql+psycopg://northstar:northstar@localhost:5432/northstar"
DATABASE_URL = os.environ.get("DATABASE_URL", DEFAULT_URL)

# Everything the fixture creates is dated relative to this, so ages are stable whenever the
# suite runs.
TODAY = date.today()


def grant_analytics(db, player) -> None:
    """Analytics consent for a player a test builds by hand, as signing up gives everyone.

    Percentiles, search concepts and talent flags only use players who hold it, so a test
    population without it is, correctly, invisible to them.
    """
    from app.models.consent import Consent
    from app.models.enums import ConsentPurpose

    db.add(
        Consent(
            id=uuid.uuid4(),
            player_id=player.id,
            purpose=ConsentPurpose.ANALYTICS.value,
            granted=True,
            granted_by="guardian",
            guardian_name="Test Guardian",
            valid_from=TODAY - timedelta(days=365),
            valid_until=None,
        )
    )


def withdraw_analytics(db, player) -> None:
    """A guardian withdraws analytics consent. There is no endpoint for it yet."""
    from app.models.consent import Consent
    from app.models.enums import ConsentPurpose

    for row in db.query(Consent).filter_by(
        player_id=player.id, purpose=ConsentPurpose.ANALYTICS.value
    ):
        row.granted = False
    db.flush()


def _engine():
    return create_engine(DATABASE_URL, pool_pre_ping=True, future=True)


@pytest.fixture(scope="session")
def engine():
    engine = _engine()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(
            f"No database at {DATABASE_URL} ({type(exc).__name__}). Start one with:\n"
            f"  docker compose -f docker/docker-compose.yml up -d db"
        )
    return engine


@pytest.fixture
def db(engine) -> Session:
    """A session inside a transaction that is always rolled back."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db, monkeypatch):
    """A TestClient whose requests use the rolled-back session."""
    from fastapi.testclient import TestClient

    from app.db import get_db
    from app.main import app
    from app.services import cohort

    # The forecast model is cached too, but it is not reset here: rebuilding it costs about
    # half a second, and only test_forecast.py depends on its contents, which resets it itself.
    # The cohort reference is cached per process and these tests insert new measurements
    # underneath it, so it has to be rebuilt rather than reused from another test.
    from app.rate_limit import login_rate_limiter
    from app.services import concept_filter, release, similar

    cohort.reset_cache()
    concept_filter.reset_cache()
    similar.reset_cache()
    release.reset_cache()
    login_rate_limiter.reset()

    app.dependency_overrides[get_db] = lambda: db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        cohort.reset_cache()
        concept_filter.reset_cache()
        similar.reset_cache()
        release.reset_cache()
        login_rate_limiter.reset()


# ---------------------------------------------------------------------------
# A small, known population
# ---------------------------------------------------------------------------


@pytest.fixture
def world(db):
    """Two academies, five players covering every access case, one user per role.

    The players are chosen to make each access rule falsifiable:

      adult_a       adult at academy A, visible to everyone
      minor_ok_a    minor at academy A WITH scouting consent
      minor_no_a    minor at academy A WITHOUT scouting consent
      adult_b       adult at academy B, outside coach A's scope
      minor_no_b    minor at academy B without consent
    """
    from app.models.consent import Consent
    from app.models.enums import (
        ConsentPurpose,
        FootballTier,
        MeasurementConfidence,
        MeasurementSource,
        OrganizationType,
        PlayerOrganizationRole,
        PlayerSex,
        Sport,
        UserRole,
    )
    from app.models.measurement import Measurement
    from app.models.organization import Organization
    from app.models.player import Player
    from app.models.player_organization import PlayerOrganization
    from app.models.user import User

    def org(name: str) -> Organization:
        row = Organization(
            id=uuid.uuid4(),
            name=name,
            type=OrganizationType.ACADEMY.value,
            sport=Sport.FOOTBALL.value,
            country="EG",
        )
        db.add(row)
        return row

    academy_a, academy_b = org("Test Academy A"), org("Test Academy B")
    db.flush()

    def player(name: str, *, age: float, minor: bool, organization: Organization) -> Player:
        row = Player(
            id=uuid.uuid4(),
            full_name=name,
            date_of_birth=TODAY - timedelta(days=int(age * 365.25)),
            sex=PlayerSex.MALE.value,
            nationality=["EG"],
            is_egypt_eligible=True,
            primary_sport=Sport.FOOTBALL.value,
            tier=(FootballTier.YOUTH if minor else FootballTier.PRO).value,
            position="ST",
            is_minor=minor,
            status="active",
        )
        db.add(row)
        db.flush()
        db.add(
            PlayerOrganization(
                id=uuid.uuid4(),
                player_id=row.id,
                organization_id=organization.id,
                role=PlayerOrganizationRole.PLAYER.value,
                start_date=TODAY - timedelta(days=400),
                end_date=None,
            )
        )
        # Enough height history for a trend, a velocity and a percentile.
        for index in range(6):
            db.add(
                Measurement(
                    id=uuid.uuid4(),
                    player_id=row.id,
                    measured_at=TODAY - timedelta(days=330 - index * 60),
                    metric="height_cm",
                    value=150 + index * 2,
                    unit="cm",
                    source=MeasurementSource.COACH_LOGGED.value,
                    confidence=MeasurementConfidence.MEASURED.value,
                )
            )
        return row

    people = {
        "adult_a": player("Adult A", age=24, minor=False, organization=academy_a),
        "minor_ok_a": player("Minor Consented A", age=15, minor=True, organization=academy_a),
        "minor_no_a": player("Minor Blocked A", age=15, minor=True, organization=academy_a),
        "adult_b": player("Adult B", age=24, minor=False, organization=academy_b),
        "minor_no_b": player("Minor Blocked B", age=14, minor=True, organization=academy_b),
    }

    def consent(player_row: Player, purpose: str, granted: bool) -> None:
        db.add(
            Consent(
                id=uuid.uuid4(),
                player_id=player_row.id,
                purpose=purpose,
                granted=granted,
                granted_by="guardian",
                guardian_name="Test Guardian",
                valid_from=TODAY - timedelta(days=365),
                valid_until=None,
            )
        )

    for person in people.values():
        consent(person, ConsentPurpose.DATA_STORAGE.value, True)
        consent(person, ConsentPurpose.ANALYTICS.value, True)
    consent(people["minor_ok_a"], ConsentPurpose.SCOUTING_VISIBILITY.value, True)
    consent(people["minor_no_a"], ConsentPurpose.SCOUTING_VISIBILITY.value, False)
    consent(people["adult_a"], ConsentPurpose.SCOUTING_VISIBILITY.value, True)
    consent(people["adult_b"], ConsentPurpose.SCOUTING_VISIBILITY.value, True)

    def user(role: str, organization: Organization | None, linked: Player | None = None) -> User:
        from app.security import demo_password_hash

        user_id = uuid.uuid4()
        row = User(
            id=user_id,
            email=f"{role}.{uuid.uuid4().hex[:8]}@test.invalid",
            # A real argon2id hash of the demo password, so the login tests can sign in.
            password_hash=demo_password_hash(user_id),
            full_name=f"Test {role}",
            role=role,
            organization_id=organization.id if organization else None,
            linked_player_id=linked.id if linked else None,
            is_active=True,
        )
        db.add(row)
        return row

    users = {
        "coach_a": user(UserRole.COACH.value, academy_a),
        "coach_b": user(UserRole.COACH.value, academy_b),
        "coach_orphan": user(UserRole.COACH.value, None),
        "scout": user(UserRole.SCOUT.value, None),
        "federation": user(UserRole.FEDERATION.value, None),
        "admin": user(UserRole.ADMIN.value, None),
        "player_self": user(UserRole.PLAYER.value, academy_a, linked=people["adult_a"]),
    }
    inactive = user(UserRole.ADMIN.value, None)
    inactive.is_active = False
    users["inactive"] = inactive

    db.flush()
    from app.services import cohort

    cohort.reset_cache()
    return {
        "orgs": {"a": academy_a, "b": academy_b},
        "players": people,
        "users": users,
    }


@pytest.fixture
def auth(world):
    """Headers acting as a named user from `world`: a real signed session token.

    Sent as a bearer token rather than a cookie, the way a script or the /docs page would.
    The cookie path is tested on its own in test_auth.py.
    """
    from app.security import issue_token

    def _headers(who: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {issue_token(world['users'][who].id)}"}

    return _headers

# ---------------------------------------------------------------------------
# Players with match records, shared by the radar, explorer and assistant tests
# ---------------------------------------------------------------------------


def _add_player(db, org, name, *, age, position, shots, n_matches=6, consent=True):
    from app.models.consent import Consent
    from app.models.enums import ConsentPurpose
    from app.models.performance_entry import PerformanceEntry
    from app.models.player import Player
    from app.models.player_organization import PlayerOrganization

    player = Player(
        id=uuid.uuid4(),
        full_name=name,
        date_of_birth=TODAY - timedelta(days=int(age * 365.25)),
        sex="male",
        nationality=["EG"],
        is_egypt_eligible=True,
        primary_sport="football",
        position=position,
        is_minor=age < 18,
        status="active",
    )
    db.add(player)
    db.flush()
    db.add(
        PlayerOrganization(
            id=uuid.uuid4(), player_id=player.id, organization_id=org.id, role="player",
            start_date=TODAY - timedelta(days=400), end_date=None,
        )
    )
    for purpose in ConsentPurpose:
        db.add(
            Consent(
                id=uuid.uuid4(), player_id=player.id, purpose=purpose.value,
                granted=consent or purpose != ConsentPurpose.ANALYTICS, granted_by="guardian",
                guardian_name="Test Guardian", valid_from=TODAY - timedelta(days=365),
                valid_until=None,
            )
        )
    for i in range(n_matches):
        db.add(
            PerformanceEntry(
                id=uuid.uuid4(), player_id=player.id, sport="football", period_type="match",
                period_start=TODAY - timedelta(days=7 * (i + 1)),
                metrics={
                    "minutes_played": 90, "shots": shots, "shots_on_target": min(1, shots), "goals": 0,
                    "assists": 0, "key_passes": 1, "tackles": 2, "passes_attempted": 40,
                    "passes_completed": 32, "distance_km": 10.0, "yellow_cards": 0,
                    "red_cards": 0,
                },
                schema_ref="football.match.v1", source="coach_logged", is_validated=True,
            )
        )
    return player


@pytest.fixture
def only(monkeypatch):
    """Limit the radar's population to the players a test made.

    The local database also holds the seeded synthetic players, and CI's does not, so a test
    that counted on the whole database would pass in one and fail in the other. The real
    profile building still runs, consent filter included; only its result is narrowed.
    """
    from app.services import similar

    real = similar._profiles
    keep: set[str] = set()

    def narrowed(db):
        return {pid: p for pid, p in real(db).items() if pid in keep}

    monkeypatch.setattr(similar, "_profiles", narrowed)

    def _only(*groups):
        for group in groups:
            keep.update(str(p.id) for p in group)

    return _only


@pytest.fixture
def forwards(db, world, only):
    """Ten 15-year-old forwards with 1 to 10 shots a match, plus one goalkeeper."""
    org = world["orgs"]["a"]
    players = [
        _add_player(db, org, f"Radar Forward {i}", age=15.4, position="ST", shots=i)
        for i in range(1, _min_cohort() + 3)
    ]
    db.flush()
    only(players)
    return players


def _min_cohort() -> int:
    from app.services.cohort import MIN_COHORT

    return MIN_COHORT


def move_to_region(db, players, region: str):
    """Move players to a new club in `region` (an ISO 3166-2:EG code), ending nothing: their
    current affiliation is pointed at the new club, which is where `explore.in_region` looks."""
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.models.player_organization import PlayerOrganization

    club = Organization(
        id=uuid.uuid4(), name=f"Test Club {region}", type="academy", sport="football", country="EG",
        region=region,
    )
    db.add(club)
    db.flush()
    for player in players:
        link = db.execute(
            select(PlayerOrganization).where(
                PlayerOrganization.player_id == player.id, PlayerOrganization.end_date.is_(None)
            )
        ).scalars().one()
        link.organization_id = club.id
    db.flush()
    return club

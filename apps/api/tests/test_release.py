"""The release check (app/services/release.py): who may see it, what it says, and what is saved."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from app.models.audit_log import AuditLog
from app.models.flag import Flag
from app.models.performance_entry import PerformanceEntry
from app.models.release_decision import ReleaseRecord
from tests.conftest import TODAY, _add_player, grant_analytics, withdraw_analytics


def _matches(db, player, *, level: float, n: int = 12) -> None:
    """`n` full matches at a level: every count the model reads rises with it."""
    for i in range(n):
        up = level + 0.3 * (i % 3)
        db.add(PerformanceEntry(
            id=uuid.uuid4(), player_id=player.id, sport="football", period_type="match",
            period_start=TODAY - timedelta(days=7 * (i + 1)), schema_ref="football.match.v1",
            metrics={"minutes_played": 80, "goals": int(up > 4), "assists": int(up > 3), "shots": round(up),
                     "shots_on_target": 0, "key_passes": round(up), "passes_attempted": 20 + round(4 * up),
                     "passes_completed": 15 + round(3 * up), "tackles": round(up)},
            source="coach_logged", is_validated=True))


@pytest.fixture
def academy(db, world):
    """Thirty forwards of 14 at academy A, from the weakest to the strongest on match statistics."""
    boys = []
    for i in range(30):
        boy = _add_player(db, world["orgs"]["a"], f"Release Boy {i}", age=14.4, position="ST", shots=1, n_matches=0)
        boy.tier, boy.is_minor = "youth", True
        grant_analytics(db, boy)
        _matches(db, boy, level=0.5 + i * 0.25)
        boys.append(boy)
    db.flush()
    return boys


def _open(client, auth, player, who="coach_a"):
    return client.get(f"/players/{player.id}/release-check", headers=auth(who))


def _decide(client, auth, player, who="coach_a", **body):
    return client.post(f"/players/{player.id}/release-check/decisions", headers=auth(who),
                       json={"decision": "keep", "reason": "Still learning.", **body})


# ---------------------------------------------------------------------------
# Who
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["scout", "federation", "player_self", "admin"])
def test_only_a_coach_opens_a_release_check(client, auth, world, who):
    minor = world["players"]["minor_ok_a"]
    assert _open(client, auth, minor, who).status_code == 403
    assert _decide(client, auth, minor, who).status_code == 403


def test_another_academys_player_and_an_adult_professional_do_not_exist_here(client, auth, world):
    for key in ("minor_no_b", "adult_a"):
        assert _open(client, auth, world["players"][key]).status_code == 404
        assert _decide(client, auth, world["players"][key]).status_code == 404


def test_the_profile_says_who_may_open_one(client, auth, world):
    minor, adult = world["players"]["minor_ok_a"], world["players"]["adult_a"]

    def may(player, who):
        return client.get(f"/players/{player.id}/profile", headers=auth(who)).json()["permissions"]["canRelease"]

    assert may(minor, "coach_a") is True
    assert may(adult, "coach_a") is False
    assert not any(may(minor, who) for who in ("scout", "federation", "admin"))


# ---------------------------------------------------------------------------
# What it says
# ---------------------------------------------------------------------------


PLACE = ("group", "rank", "rankLow", "rankHigh", "share", "shareLow", "shareHigh")


def test_a_strong_player_gets_a_warning_and_a_weak_one_is_never_talked_down(client, auth, academy):
    strong, weak = (_open(client, auth, p).json()["opinion"] for p in (academy[-1], academy[0]))
    assert strong["available"] and strong["headline"].startswith("Think twice")
    assert strong["group"] == 0
    assert 1 <= strong["rankLow"] <= strong["rank"] <= strong["rankHigh"] <= strong["pool"]
    assert strong["shareLow"] <= strong["share"] <= strong["shareHigh"]
    # Ranked low, it has nothing to add: no place and no share, which would read as a reason to drop him.
    assert weak["steady"] and weak["headline"].startswith("We have nothing to add")
    assert all(weak[k] is None for k in PLACE)
    assert strong["strengths"].startswith("Best numbers: ") and "Stands out" not in weak["strengths"]


def test_the_place_is_the_overlooked_models_own(client, auth, db, academy):
    """The same model and the same players as the overlooked list, so the two never disagree."""
    from datetime import date

    from app.services import release
    from ml.pathway import model as pm

    rows = release._pool(db, date.today()).rows
    scores = pm.load().scores(rows)
    mine = str(academy[-2].id)
    said = _open(client, auth, academy[-2]).json()["opinion"]
    assert said["rank"] == 1 + sum(s > scores[mine] for s in scores.values()) and said["pool"] == len(rows)
    assert said == _open(client, auth, academy[-2]).json()["opinion"], "the same answer every time it is opened"


def test_the_matches_of_the_pool_are_read_once(client, auth, db, academy, monkeypatch):
    from app.services import release

    reads = []
    read = release._read_pool
    monkeypatch.setattr(release, "_read_pool", lambda *a: reads.append(1) or read(*a))
    _open(client, auth, academy[0])
    _open(client, auth, academy[5])
    assert _decide(client, auth, academy[0]).status_code == 201
    assert len(reads) == 1, "saving a decision reads nothing again"
    _matches(db, academy[0], level=9, n=1)
    db.flush()
    _open(client, auth, academy[0])
    assert len(reads) == 2, "a new match does"


def test_a_place_that_other_matches_would_move_across_the_middle_is_no_view(client, auth, db, world, academy):
    """Half very good matches and half very poor ones: the average says little about either."""
    boy = _add_player(db, world["orgs"]["a"], "Up And Down", age=14.4, position="ST",
                      shots=1, n_matches=0)
    boy.tier, boy.is_minor = "youth", True
    grant_analytics(db, boy)
    _matches(db, boy, level=0.2, n=2)
    _matches(db, boy, level=9, n=2)
    db.flush()
    body = _open(client, auth, boy).json()
    assert body["opinion"]["headline"].startswith("The matches on record are not enough")
    assert body["opinion"]["steady"] is False and all(body["opinion"][k] is None for k in PLACE)
    assert next(c for c in body["checks"] if c["key"] == "matches")["state"] == "open"
    settled = _open(client, auth, academy[-1]).json()
    assert next(c for c in settled["checks"] if c["key"] == "matches")["state"] == "ok"


def test_a_short_player_is_flagged_as_a_question_of_size_only(client, auth, db, academy):
    from app.models.measurement import Measurement
    from app.services import cohort

    for i, boy in enumerate(academy):
        db.add(Measurement(id=uuid.uuid4(), player_id=boy.id, measured_at=TODAY, metric="height_cm",
                           value=100.0 if i == 29 else 230.0, unit="cm", source="coach_logged"))
    db.flush()
    cohort.reset_cache()
    before = _open(client, auth, academy[29]).json()
    size = next(c for c in before["checks"] if c["key"] == "size")
    assert size["state"] == "open" and "not the height" in size["detail"]
    assert before["opinion"]["group"] == 0, "height does not move the place"
    assert [c["state"] for c in before["checks"]] == sorted((c["state"] for c in before["checks"]),
                                                            key=["open", "unknown", "ok"].index)


def test_a_record_in_doubt_gets_no_opinion_but_can_be_decided(client, auth, db, academy):
    db.add(Flag(player_id=academy[-1].id, type="fraud", status="open", reason="Older than recorded.",
                detector_name="test", detector_version="1", dedupe_key=str(uuid.uuid4()), evidence={}))
    db.flush()
    body = _open(client, auth, academy[-1]).json()
    assert body["opinion"]["available"] is False and "open question" in body["opinion"]["reason"]
    assert body["opinion"]["rank"] is None
    assert body["checks"][0]["key"] == "age" and body["checks"][0]["state"] == "open"
    assert _decide(client, auth, academy[-1], decision="wait").status_code == 201


def test_without_analytics_consent_there_is_no_opinion(client, auth, db, academy):
    pool = _open(client, auth, academy[0]).json()["opinion"]["pool"]
    withdraw_analytics(db, academy[-1])
    body = _open(client, auth, academy[-1]).json()
    assert body["opinion"]["available"] is False and "Consent" in body["opinion"]["reason"]
    assert not {"size", "matches"} & {c["key"] for c in body["checks"]}
    assert _open(client, auth, academy[0]).json()["opinion"]["pool"] == pool - 1, "nor counted for others"


@pytest.mark.parametrize("position,words", [("GK", "goalkeepers"), ("ST", "270 minutes")])
def test_who_the_model_cannot_read_is_told_why(client, auth, db, world, position, words):
    boy = _add_player(db, world["orgs"]["a"], "Nothing Yet", age=14, position=position, shots=1, n_matches=0)
    boy.tier, boy.is_minor = "youth", True
    grant_analytics(db, boy)
    db.flush()
    said = _open(client, auth, boy).json()["opinion"]
    assert said["available"] is False and words in said["reason"]


# ---------------------------------------------------------------------------
# What is saved
# ---------------------------------------------------------------------------


def test_the_decision_its_reason_and_what_the_screen_said_are_kept(client, auth, db, world, academy):
    boy = academy[-1]
    said = _open(client, auth, boy).json()["opinion"]
    done = _decide(client, auth, boy, decision="release", reason="  Moving to another city.  ")
    assert done.status_code == 201
    (kept,) = done.json()["decisions"]
    assert (kept["decision"], kept["reason"], kept["rank"]) == ("release", "Moving to another city.", said["rank"])
    assert kept["decidedOn"] == TODAY.isoformat() and kept["decidedBy"]

    (row,) = db.query(ReleaseRecord).filter_by(player_id=boy.id).all()
    assert row.organization_id == world["orgs"]["a"].id
    assert {k: v for k, v in row.shown.items() if k != "open_questions"} == {
        "headline": said["headline"], "rank": said["rank"], "rank_low": said["rankLow"],
        "rank_high": said["rankHigh"], "pool": said["pool"]}
    # The audit row is the trace: who, when and what, and not the coach's words about a child.
    (trace,) = db.query(AuditLog).filter_by(action="release.decision", entity_id=boy.id).all()
    assert trace.actor_user_id == row.decided_by_user_id is not None
    assert trace.event_metadata == {"organization": str(row.organization_id), "decision": "release",
                                    "release_decision": str(row.id)}

    # A change of mind is a second row, and the player is still on the coach's list.
    again = _decide(client, auth, boy, decision="keep", reason="The family is staying.").json()
    assert [d["decision"] for d in again["decisions"]] == ["keep", "release"]
    assert client.get(f"/players/{boy.id}/profile", headers=auth("coach_a")).status_code == 200


@pytest.mark.parametrize("body", [{"reason": "   "}, {"reason": ""}, {"decision": "sell"}, {"reason": "x" * 1001}])
def test_a_decision_needs_a_reason_and_a_known_answer(client, auth, db, academy, body):
    assert _decide(client, auth, academy[0], **body).status_code == 422
    assert db.query(ReleaseRecord).filter_by(player_id=academy[0].id).count() == 0


def test_another_academy_never_reads_the_decision(client, auth, db, world, academy):
    """The player moves to academy A from B: what B decided stays B's."""
    db.add(ReleaseRecord(organization_id=world["orgs"]["b"].id, player_id=academy[0].id, decision="release",
                         reason="Private to B", shown={}))
    db.flush()
    assert _open(client, auth, academy[0]).json()["decisions"] == []

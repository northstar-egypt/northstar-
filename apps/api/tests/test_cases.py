"""Scout cases (app/routers/cases.py, app/services/cases.py): an organisation's shared file on a
player, the step it is at, and who may see it."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.enums import ConsentPurpose, FlagStatus, FlagType
from app.models.flag import Flag
from app.models.scout_case import ScoutCase
from app.services import flags
from tests.conftest import TODAY


@pytest.fixture
def scouts(db, world):
    """The fixture's scout at academy A, a colleague there, and a scout at academy B."""
    from app.models.user import User

    first = world["users"]["scout"]
    first.organization_id = world["orgs"]["a"].id
    for name, org in (("colleague", "a"), ("rival", "b")):
        world["users"][name] = User(
            id=uuid.uuid4(), email=f"{name}.{uuid.uuid4().hex[:8]}@northstar.test", role="scout",
            full_name=name.title(), password_hash=first.password_hash, is_active=True,
            organization_id=world["orgs"][org].id)
        db.add(world["users"][name])
    db.flush()
    return world


def _case(client, auth, player, who="scout"):
    return client.get(f"/players/{player.id}/case", headers=auth(who))


def _report(client, auth, player, who="scout", **over):
    body = {"watchedOn": TODAY.isoformat(), "rating": 4, "body": "Beats his man."} | over
    return client.post(f"/players/{player.id}/case/reports", json=body, headers=auth(who))


def _decide(client, auth, player, verdict, reason="Seen enough.", who="scout"):
    return client.post(f"/players/{player.id}/case/decisions", json={"verdict": verdict, "reason": reason},
                       headers=auth(who))


def _fraud(db, player):
    flag, _ = flags.upsert(db, player_id=player.id, flag_type=FlagType.FRAUD.value, reason="Tall for 15.",
                           evidence={}, detector_name="test", detector_version="1")
    db.flush()
    return flag


def test_saving_a_player_opens_one_case_the_whole_organisation_shares(client, auth, scouts):
    player = scouts["players"]["adult_a"]
    assert _case(client, auth, player).json()["case"] is None
    for who in ("scout", "colleague"):
        saved = client.put(f"/shortlist/{player.id}", json={"note": f"private to {who}"}, headers=auth(who))
        assert saved.status_code == 204
    assert _report(client, auth, player, "colleague", matchLabel="vs Test FC").status_code == 201
    seen = _case(client, auth, player)
    case = seen.json()["case"]
    assert case["openedBy"] == scouts["users"]["scout"].full_name and case["foundVia"] == "scout"
    (entry,) = case["entries"]
    assert (entry["author"], entry["mine"], entry["rating"], entry["matchLabel"]) == ("Colleague", False, 4, "vs Test FC")
    assert "private to" not in seen.text


def test_another_organisations_case_is_never_shown(client, auth, scouts):
    player = scouts["players"]["adult_a"]
    _report(client, auth, player, body="Only for academy A.")
    assert _case(client, auth, player, "rival").json()["case"] is None
    assert client.get("/cases", headers=auth("rival")).json()["cases"] == []
    assert _report(client, auth, player, "rival", body="Ours.").status_code == 201
    assert [e["body"] for e in _case(client, auth, player).json()["case"]["entries"]] == ["Only for academy A."]


def test_a_coach_of_the_same_organisation_cannot_read_it(client, auth, scouts):
    player = scouts["players"]["adult_a"]
    _report(client, auth, player)
    assert _case(client, auth, player, "coach_a").status_code == 403


def test_the_case_moves_through_the_steps(client, auth, scouts, db):
    player = scouts["players"]["adult_a"]
    flag = _fraud(db, player)
    steps = [_report(client, auth, player).json()["case"]["step"] for _ in range(3)]
    assert steps == ["watch", "watch", "check"], "three reports, then the open question holds it"

    flag.status = FlagStatus.DISMISSED.value
    db.flush()
    assert _case(client, auth, player).json()["case"]["step"] == "decide"

    assert _decide(client, auth, player, "watch", "See him away from home.").json()["case"]["step"] == "watch"
    assert _report(client, auth, player).json()["case"]["step"] == "decide"
    done = _decide(client, auth, player, "sign", "Best winger we saw.").json()["case"]
    assert done["step"] == "decided"
    assert [e["verdict"] for e in done["entries"] if e["kind"] == "decision"] == ["watch", "sign"], "nothing is replaced"
    (listed,) = client.get("/cases", headers=auth("colleague")).json()["cases"]
    assert listed["playerId"] == str(player.id) and listed["step"] == "decided"


def test_a_confirmed_age_problem_keeps_the_question_open(client, auth, scouts, db):
    player = scouts["players"]["adult_a"]
    _fraud(db, player).status = FlagStatus.CONFIRMED.value
    db.flush()
    (age, _) = _report(client, auth, player).json()["case"]["checks"]
    assert age["state"] == "open" and age["detail"].startswith("The federation confirmed a problem")


def test_a_youth_with_too_few_readings_is_unknown_not_fine(client, auth, scouts, db):
    from app.models.measurement import Measurement

    player = scouts["players"]["minor_ok_a"]
    (age, _) = _report(client, auth, player).json()["case"]["checks"]
    assert age["state"] == "ok"
    db.query(Measurement).filter(Measurement.player_id == player.id,
                                 Measurement.measured_at > TODAY - timedelta(days=300)).delete()
    db.flush()
    (age, _) = _case(client, auth, player).json()["case"]["checks"]
    assert age["state"] == "unknown" and "needs 3 height readings" in age["detail"]


@pytest.mark.parametrize("over", [
    {"body": "   "}, {"rating": 0}, {"rating": 6}, {"watchedOn": (TODAY + timedelta(days=1)).isoformat()},
    {"watchedOn": "1999-01-01"}, {"body": "x" * 2001},
])
def test_a_report_that_says_nothing_or_cannot_be_true_is_refused(client, auth, scouts, over):
    player = scouts["players"]["adult_a"]
    assert _report(client, auth, player, **over).status_code == 422
    assert _case(client, auth, player).json()["case"] is None, "a refused report opens no case"


def test_a_decision_needs_a_reason_and_a_known_verdict(client, auth, scouts):
    player = scouts["players"]["adult_a"]
    assert _decide(client, auth, player, "sign", " ").status_code == 422
    assert _decide(client, auth, player, "buy").status_code == 422


def test_a_player_who_can_no_longer_be_seen_hides_the_case_and_is_counted(client, auth, scouts, db):
    from app.models.consent import Consent

    minor = scouts["players"]["minor_ok_a"]
    assert _report(client, auth, minor).status_code == 201
    db.query(Consent).filter(Consent.player_id == minor.id,
                             Consent.purpose == ConsentPurpose.SCOUTING_VISIBILITY.value).update({"granted": False})
    db.flush()
    assert _case(client, auth, minor).status_code == 404
    assert _report(client, auth, minor).status_code == 404
    assert _decide(client, auth, minor, "drop").status_code == 404
    listing = client.get("/cases", headers=auth("scout")).json()
    assert listing["cases"] == [] and listing["withheld"] == 1


def test_how_an_overlooked_player_was_found_is_kept_but_goes_with_analytics_consent(client, auth, scouts, db):
    from tests.conftest import withdraw_analytics

    minor = scouts["players"]["minor_ok_a"]
    flags.upsert(db, player_id=minor.id, flag_type=FlagType.OVERLOOKED.value, reason="Number 1 for goals.",
                 evidence={"rank": 1}, detector_name="test", detector_version="1")
    db.flush()
    client.put(f"/shortlist/{minor.id}", json={"note": ""}, headers=auth("scout"))
    case = _case(client, auth, minor).json()["case"]
    assert (case["foundVia"], case["foundReason"]) == ("overlooked", "Number 1 for goals.")
    withdraw_analytics(db, minor)
    db.flush()
    seen = _case(client, auth, minor)
    assert seen.json()["case"]["foundVia"] == "scout" and "Number 1" not in seen.text


def test_opening_reporting_and_deciding_are_audited(client, auth, scouts, db):
    player = scouts["players"]["adult_a"]
    _fraud(db, player)
    _report(client, auth, player)
    _decide(client, auth, player, "sign", "Worth the risk.")
    rows = {r.action: r for r in db.execute(select(AuditLog).where(AuditLog.entity_id == player.id)).scalars()}
    assert {"case.open", "case.report", "case.decision"} <= rows.keys()
    decision = rows["case.decision"]
    assert decision.actor_user_id == scouts["users"]["scout"].id
    assert decision.event_metadata["verdict"] == "sign" and decision.event_metadata["reports"] == 1
    assert decision.event_metadata["open_questions"] == ["Can we trust the age and record?"]


def test_a_scout_with_no_organisation_still_has_a_shortlist_but_no_case(client, auth, scouts, db):
    player = scouts["players"]["adult_a"]
    scouts["users"]["scout"].organization_id = None
    db.flush()
    assert client.put(f"/shortlist/{player.id}", json={"note": ""}, headers=auth("scout")).status_code == 204
    assert _case(client, auth, player).json() == {"organization": None, "canOpen": False, "case": None}
    assert _report(client, auth, player).status_code == 422
    assert db.query(ScoutCase).count() == 0


@pytest.mark.parametrize("both", [True, False])
def test_merging_two_records_joins_their_cases_and_undo_parts_them(client, auth, scouts, db, both):
    keep, gone = scouts["players"]["adult_a"], scouts["players"]["adult_b"]
    if both:
        _report(client, auth, keep, body="About A.")
    _report(client, auth, gone, body="About B.")
    flag, _ = flags.upsert(db, player_id=keep.id, flag_type=FlagType.DUPLICATE.value, reason="Same boy.",
                           evidence={}, detector_name="test", detector_version="1", related_player_id=gone.id)
    db.flush()
    merged = client.post(f"/integrity/flags/{flag.id}/decision", headers=auth("federation"),
                         json={"decision": "confirmed", "reason": "Same boy.", "keepPlayerId": str(keep.id)})
    assert merged.status_code == 200, merged.text

    def bodies(player):
        case = _case(client, auth, player).json()["case"]
        return [e["body"] for e in case["entries"]] if case else None

    assert bodies(keep) == (["About A.", "About B."] if both else ["About B."])
    listing = client.get("/cases", headers=auth("scout")).json()
    assert [c["playerId"] for c in listing["cases"]] == [str(keep.id)]
    undone = client.post(f"/integrity/merges/{gone.id}/undo", headers=auth("federation"), json={"reason": "Two boys."})
    assert undone.status_code == 204, undone.text
    assert bodies(gone) == ["About B."]
    assert bodies(keep) == (["About A."] if both else None)
    assert db.execute(select(Flag.status).where(Flag.id == flag.id)).scalar_one() == FlagStatus.OPEN.value

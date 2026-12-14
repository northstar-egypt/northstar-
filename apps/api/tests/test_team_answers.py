"""Ask on teams and matches (app/services/team_reader.py, app/services/team_answers.py).

An invented league in a competition no seed uses, set in seasons later than any seed's, so the
"latest league" default lands on it on CI's empty database and on a seeded local one: six even
clubs over two seasons, one that scores far more than its chances, one that allows almost
nothing in its last five matches.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.services import team_reader

LEAGUE = "Team Answer Test League"


def _side(goals, xg):
    return {"goals": goals, "xg": xg, "shots": 12, "possession_pct": 50.0, "goals_last_15": 0}


@pytest.fixture
def clubs(db, world):
    from app.models.match import Match
    from app.models.organization import Organization

    teams = []
    for i in range(6):
        org = Organization(id=uuid.uuid4(), name=f"Answer Town {i}", type="club", sport="football", country="EG")
        db.add(org)
        teams.append(org)
    db.flush()
    rows = []
    for season, year in (("2040/41", 2040), ("2041/42", 2041)):
        kickoff = datetime(year, 8, 10, 18, tzinfo=timezone.utc)
        for home in teams:
            for away in teams:
                if home is away:
                    continue
                hg = 3 if home is teams[1] else 1
                ag = 3 if away is teams[1] else 1
                rows.append(Match(sport="football", competition=LEAGUE, season=season, kickoff=kickoff,
                                  home_organization_id=home.id, away_organization_id=away.id,
                                  home_score=hg, away_score=ag, schema_ref="football.team_match.v1",
                                  home_metrics=_side(hg, 1.4), away_metrics=_side(ag, 1.4), source="api"))
                kickoff += timedelta(days=1)
    tight = teams[0]
    last = [m for m in rows if m.season == "2041/42" and tight.id in (m.home_organization_id, m.away_organization_id)][-5:]
    for m in last:
        if m.home_organization_id == tight.id:
            m.away_metrics = _side(1, 0.2)
        else:
            m.home_metrics = _side(1, 0.2)
    db.add_all(rows)
    db.flush()
    return teams


def _ask(client, auth, question, who="scout"):
    return client.post("/assistant", json={"question": question}, headers=auth(who)).json()


def test_one_club_is_answered_from_the_rating_and_the_insights(client, auth, clubs):
    body = _ask(client, auth, "how strong is Answer Town 0's defence now")
    assert body["reading"]["intent"] == "team" and body["reading"]["aspect"] == "defence"
    assert body["reader"] == "rules"
    assert body["answer"].startswith(f"Answer Town 0, {LEAGUE} 2041/42, after 10 matches.")
    assert "xG per match against an average side" in body["answer"]
    assert any(row["cells"][0] == "Defence: better than expected" for row in body["rows"])


def test_finishing_names_goals_and_chances(client, auth, clubs):
    body = _ask(client, auth, "how is Answer Town 1's finishing")
    # 10 matches at 1.4 xG, less the 0.2 xG it created against the tight defence.
    assert "scored 30 goals from chances worth 12.8 xG in 10 matches (+17.2, clear; 1 of 6" in body["answer"]


def test_a_table_ranks_the_clubs_of_the_latest_league(client, auth, clubs):
    body = _ask(client, auth, "which team was best in front of goal in 2041/42")
    assert body["reading"]["intent"] == "team_table"
    assert body["answer"].endswith("Answer Town 1.")
    assert body["rows"][0]["cells"][:3] == ["Answer Town 1", "30", "12.8"]


def test_matches_are_filtered_by_result(client, auth, clubs):
    body = _ask(client, auth, "which matches did Answer Town 1 win")
    assert body["reading"]["result"] == "win"
    assert body["answer"].startswith(f"Answer Town 1, {LEAGUE} 2041/42: 10 wins")
    assert all(int(r["cells"][3].split("-")[0]) > int(r["cells"][3].split("-")[1]) for r in body["rows"])


def test_two_clubs_get_the_chances_of_each_result(client, auth, clubs):
    body = _ask(client, auth, "Answer Town 2 vs Answer Town 3, who would win")
    assert body["reading"]["intent"] == "team_matchup"
    home, draw, away = (int(c.rstrip("%")) for c in body["rows"][0]["cells"][1:4])
    assert abs(home + draw + away - 100) <= 1 and home > away  # even sides: home advantage


def test_an_earlier_season_and_a_season_not_on_record(client, auth, clubs):
    assert f"{LEAGUE} 2040/41" in _ask(client, auth, "Answer Town 0's attack last season")["answer"]
    assert "Seasons on record: 2041/42, 2040/41" in _ask(client, auth, "Answer Town 0's attack in 1999/00")["answer"]


def test_what_the_data_cannot_answer_says_why(client, auth, clubs):
    body = _ask(client, auth, "how many passes did Answer Town 0 make")
    assert body["reading"]["missing"] == "player_events"
    assert "does not publish passes" in body["answer"]


@pytest.mark.parametrize("who", ["coach_a", "player_self"])
def test_only_scouts_and_federation_staff_get_team_answers(client, auth, clubs, who):
    assert "for scouts and federation staff" in _ask(client, auth, "how strong is Answer Town 0", who=who)["answer"]


def test_an_arabic_question_is_answered_in_arabic(client, auth, clubs):
    body = _ask(client, auth, "دفاع Answer Town 0 عامل إزاي؟")
    assert body["language"] == "ar" and "بعد 10 ماتش" in body["answer"]


@pytest.mark.parametrize("question", [
    "top 5 strikers for goals under 16",
    "مين أكتر لاعب لعب ماتشات في الدوري الإنجليزي 2021/22",
    "will Omar Hassan make the national team?",
    "Walid Ashraf against Karim Samy on goals",
    "best defenders aged 15",
])
def test_player_questions_are_not_read_as_team_questions(question):
    assert team_reader.read(question) is None


def test_a_one_letter_typo_in_a_club_name_is_forgiven():
    assert team_reader.clubs_in("liverpol defence") == ["Liverpool"]
    assert team_reader.clubs_in("the reader") == []


def test_an_arabic_word_is_not_found_inside_a_club_name():
    # مالك (owner) is inside الزمالك: found on the first held-out run.
    reading = team_reader.read("الزمالك بيضيّع نقط أكتر من المتوقع؟")
    assert reading.intent == "team" and reading.teams == ["Zamalek"] and reading.aspect == "points"


def test_did_one_club_beat_another_lists_their_matches(client, auth, clubs):
    body = _ask(client, auth, "did Answer Town 1 beat Answer Town 2")
    assert body["reading"]["intent"] == "team_matches" and body["reading"]["result"] == "win"
    assert body["answer"].startswith(f"Answer Town 1 against Answer Town 2, {LEAGUE} 2041/42: 2 wins")
    assert {r["cells"][1] for r in body["rows"]} == {"Answer Town 2"}


@pytest.mark.parametrize("question, missing", [
    ("مهاجم الزمالك", "players"),
    ("who won the champions league", "competitions"),
    ("انتقالات يناير للزمالك", "off_pitch"),
])
def test_polite_reasons_for_what_the_data_does_not_hold(question, missing):
    reading = team_reader.read(question)
    assert reading.intent == "unsupported" and reading.missing == missing


def test_a_club_inside_another_clubs_name_is_not_found():
    # البنك الأهلي (National Bank of Egypt) is a club of its own, not Al Ahly.
    assert team_reader.clubs_in("البنك الأهلي") == []
    assert team_reader.clubs_in("national bank ahly") == []
    assert team_reader.clubs_in("الأهلي مستواه عامل إزاي") == ["Al Ahly"]


def test_when_two_clubs_match_the_one_named_exactly_is_answered(client, auth, db, clubs):
    from app.services import team_answers

    for org, name in ((clubs[4], "البنك الأهلي"), (clubs[5], "الأهلي")):
        org.name = name
    db.flush()
    assert team_answers._club_ids(db, "Al Ahly")[0][1] == "الأهلي"


def test_insight_cards_are_in_arabic_for_an_arabic_question(client, auth, clubs):
    body = _ask(client, auth, "دفاع Answer Town 0 عامل إزاي؟")
    assert body["rows"][0]["cells"][0] == "الدفاع: أحسن من المتوقع"
    assert "آخر 5 ماتشات" in body["rows"][0]["cells"][2]


def test_an_arabic_club_name_is_given_in_english_in_an_english_answer(client, auth, db, clubs):
    clubs[2].name, clubs[3].name = "الزمالك", "بيراميدز"
    db.flush()
    body = _ask(client, auth, "Zamalek vs Pyramids, who would win")
    assert body["answer"].startswith("If Zamalek hosted Pyramids now")
    assert body["rows"][0]["cells"][0] == "Zamalek – Pyramids"
    assert _ask(client, auth, "لو الزمالك لعب مع بيراميدز مين هيكسب")["rows"][0]["cells"][0] == "الزمالك – بيراميدز"

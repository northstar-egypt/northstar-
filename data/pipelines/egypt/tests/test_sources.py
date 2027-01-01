"""data/pipelines/egypt on invented pages in the sources' formats.

The club names are the league's, because the parser maps them. Every player, score and table here
is made up.
"""

from __future__ import annotations

from datetime import date

import pytest

from data.pipelines.egypt import fetch, sources

TABLE = """
== League table ==
{{#invoke:Sports table|main|style=WDL
|team_order = AHL, ZAM, SMO
|win_AHL=2 |draw_AHL=0 |loss_AHL=0 |gf_AHL=5 |ga_AHL=1
|win_ZAM=1 |draw_ZAM=0 |loss_ZAM=1 |gf_ZAM=3 |ga_ZAM=3 <!-- |win_ZAM=9 -->
|win_SMO=0 |draw_SMO=0 |loss_SMO=2 |gf_SMO=0 |ga_SMO=4
|name_AHL=[[Al Ahly SC|Al Ahly]]
|name_ZAM=[[Zamalek SC|Zamalek]]
|name_SMO=[[Smouha SC|Smouha]]
}}
{{#invoke:Sports results|main |name_AHL=[[Nobody]] }}
==Top scorers==
{| class="wikitable"
! Rank !! Player !! Club !! Goals
|-
|1
|{{flagicon|EGY}} [[Invented One (footballer)|Invented One]]
|[[Al Ahly SC|Al Ahly]]
|4
|-
|rowspan=2|2
|{{flagicon|EGY}} [[Invented Two]]
|[[Zamalek SC|Zamalek]]
|rowspan=2|2
|-
|{{flagicon|EGY}} [[Invented Three]]
|[[Al Ahly SC|Al Ahly]]
|}
"""
SQUAD = """
==Players==
===Current squad===
{{Fs start}}
{{Fs player|no=1 |nat=EGY|name=[[Invented Keeper]]|pos=GK}}
{{Fs player|no=9|nat=EGY|name=[[Invented One (footballer)|Invented One]]|pos=FW|other=[[Captain (association football)|captain]]}}
{{Fs player|no=—|nat=GHA|name=Invented Four|pos=DF}}
{{Fs end}}
===Out on loan===
{{Fs player|no=2|nat=EGY|name=A|pos=DF}}{{Fs player|no=3|nat=EGY|name=B|pos=DF}}
{{Fs player|no=4|nat=EGY|name=C|pos=DF}}{{Fs player|no=5|nat=EGY|name=D|pos=DF}}
"""


def _event(n, home, away, score, round_=1):
    return {"idEvent": str(n), "dateEvent": f"2030-01-0{n}", "intRound": str(round_), "strHomeTeam": home,
            "strAwayTeam": away, "intHomeScore": None if score is None else str(score[0]),
            "intAwayScore": None if score is None else str(score[1])}


ROUNDS = [{"events": [_event(1, "Al Ahly", "Zamalek", (3, 1)), _event(2, "Smouha", "Al Ahly", (0, 2))]},
          {"events": [_event(3, "Zamalek", "Smouha", (2, 0)), _event(4, "Smouha", "Zamalek", None, 2)]}]


def _raw(rounds):
    year = 2030
    pages = {t: TABLE for t in fetch._titles(year).values()} | {"Al Ahly SC": SQUAD}
    return {"collected": "2030-02-01", "first": year, "pages": pages, "rounds": rounds,
            "people": {"Invented Keeper": {"wikidata": "Q1", "born": "2000-05-05"}}}


def test_the_table_ignores_comments_and_the_results_grid():
    table = sources.table(TABLE)
    assert table["zamalek"] == {"wins": 1, "draws": 0, "losses": 1, "goals_for": 3, "goals_against": 3}
    assert set(table) == {"ahly", "zamalek", "smouha"}


def test_a_table_whose_goals_do_not_add_up_is_refused():
    with pytest.raises(sources.SourceError):
        sources.table(TABLE.replace("gf_AHL=5", "gf_AHL=6"))


def test_the_squad_is_the_senior_list_even_when_the_loan_list_is_longer():
    squad = sources.squad(SQUAD)
    assert [(p["name"], p["group"], p["shirt"]) for p in squad] == [
        ("Invented Keeper", "goalkeeper", 1), ("Invented One", "forward", 9), ("Invented Four", "defender", None)]


def test_a_goals_cell_that_spans_rows_counts_for_each_of_them():
    assert [(s["name"], s["club"], s["goals"]) for s in sources.scorers(TABLE)] == [
        ("Invented One", "ahly", 4), ("Invented Two", "zamalek", 2), ("Invented Three", "ahly", 2)]


def test_an_unknown_club_stops_rather_than_being_dropped():
    with pytest.raises(sources.SourceError):
        sources.matches([{"events": [_event(1, "Invented FC", "Zamalek", (1, 0))]}])


def test_the_league_is_built_when_the_sources_agree():
    league = fetch.build(_raw(ROUNDS))
    assert (len(league["matches"]), len(league["fixtures"])) == (3, 1)
    assert league["squads"]["ahly"][0]["born"] == "2000-05-05"
    assert league["squads"]["smouha"] == []
    season = sources.season(league["matches"])
    assert season["ahly"] | {} == {
        "matches": 2, "wins": 2, "draws": 0, "losses": 0, "points": 6, "goals_for": 5, "goals_against": 1,
        "clean_sheets": 1, "home_matches": 1, "home_points": 3, "away_matches": 1, "away_points": 3}


def test_nothing_is_built_when_the_sources_disagree():
    wrong = [{"events": [_event(1, "Al Ahly", "Zamalek", (3, 2)), *ROUNDS[0]["events"][1:]]}, ROUNDS[1]]
    with pytest.raises(SystemExit, match="zamalek: goals_for is 4 from the matches and 3 in the table"):
        fetch.build(_raw(wrong))


def test_only_a_known_child_is_left_out():
    on = date(2030, 6, 1)
    assert not sources.is_adult("2012-06-02", on)
    assert sources.is_adult("2012-06-01", on)
    assert sources.is_adult(None, on)


def test_the_folder_must_be_outside_the_repository():
    with pytest.raises(SystemExit):
        fetch.main(["--out-dir", str(fetch.REPO / "out")])


def test_a_birthday_is_kept_only_when_the_statements_agree():
    assert sources.birthday({"1997-11-16"}) == "1997-11-16"
    assert sources.birthday({"1997-01-01", "1997-11-16"}) == "1997-11-16"
    assert sources.birthday({"1993-02-10", "1989-05-08"}) is None
    assert sources.birthday(set()) is None

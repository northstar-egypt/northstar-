"""The pro tier analyses (ml/pro): breakouts, finishing against xG, trends, and their evaluation.

The rules each analysis promises a scout, checked on small hand-made seasons, and the evaluation
checked on the tuning seeds only, so a change that quietly weakens the detector fails here
before it moves a number in ml/README.md.
"""

from __future__ import annotations

from datetime import date

import pytest

from ml.pro import breakout, sustainability, trends
from ml.pro import evaluate as pro_eval
from ml.pro.seasons import SeasonRow, consecutive

END_1, END_2 = date(2025, 5, 31), date(2026, 5, 31)


def _row(pid, end, *, club="c", minutes=2700, npxg=4.0, xa=2.0, goals=4, pens=0, age=21.0, **extra):
    metrics = {"minutes_played": minutes, "npxg": npxg, "xa": xa, "goals": goals, "penalty_goals": pens,
               "tackles": 40, "passes_attempted": 1000, "passes_completed": 800, "duels": 100,
               "duels_won": 50, "key_passes": 10, "dribbles_completed": 10, "interceptions": 20} | extra
    dob = date.fromordinal(end.toordinal() - int(age * 365.25))
    return SeasonRow(pid, f"{end.year - 1}/{str(end.year)[-2:]}", end, "League", club, "LW", dob, metrics)


def _team(club="c", players=11):
    return [_row(f"mate{i}", end, club=club, age=27) for i in range(players) for end in (END_1, END_2)]


def test_a_rise_in_share_of_the_teams_chances_is_flagged():
    rows = _team() + [_row("p", END_1, npxg=2.0, xa=1.0), _row("p", END_2, npxg=6.0, xa=3.0)]
    found = {a.player_id: a for a in breakout.detect(rows, END_1.year)}
    assert found["p"].flagged and found["p"].involvement_after > found["p"].involvement_before
    assert not found["mate0"].flagged


def test_a_whole_team_improving_is_not_a_breakout():
    """Every player's rate doubles with the team's: their share is unchanged."""
    rows = [_row(f"m{i}", END_1, age=21) for i in range(12)]
    rows += [_row(f"m{i}", END_2, age=21, npxg=8.0, xa=4.0) for i in range(12)]
    assert not [a for a in breakout.detect(rows, END_1.year) if a.flagged]


def test_a_rise_the_teammates_share_is_the_clubs_and_not_the_players():
    """The striker who made most of the chances is out: everyone else's share goes up together."""
    rows = [_row(f"m{i}", END_1, age=21, npxg=2.0, xa=1.0) for i in range(12)]
    rows += [_row(f"m{i}", END_2, age=21, npxg=2.0, xa=1.0) for i in range(12)]
    rows += [_row("striker", END_1, age=27, npxg=20.0, xa=5.0), _row("striker", END_2, age=27, npxg=2.0, xa=0.5)]
    assert not [a for a in breakout.detect(rows, END_1.year) if a.flagged]
    assert "teammates" in breakout.detect(rows, END_1.year)[0].reason
    assert len([a for a in breakout.detect(rows, END_1.year, against_teammates=False) if a.flagged]) == 12


def test_keeping_a_share_while_the_teammates_fall_reads_as_that_and_not_as_a_rise():
    rows = [_row(f"m{i}", e, age=27, npxg=4.0 if e == END_1 else 2.0) for i in range(12) for e in (END_1, END_2)]
    rows += [_row("star", END_1, age=27, npxg=5.0), _row("star", END_2, age=27, npxg=29.0)]
    rows += [_row("p", END_1), _row("p", END_2)]
    (p,) = [a for a in breakout.detect(rows, END_1.year) if a.player_id == "p"]
    assert p.flagged and p.involvement_after <= p.involvement_before
    assert p.reason.endswith("while teammates' shares typically fell")


def test_a_player_who_changed_clubs_is_not_corrected_by_the_new_clubs_teammates():
    rows = [_row(f"m{i}", e, age=27, npxg=2.0 if e == END_1 else 4.0) for i in range(12) for e in (END_1, END_2)]
    rows += _team(club="old")
    rows += [_row("p", END_1, club="old", npxg=2.0), _row("p", END_2, npxg=8.0)]
    changes = breakout.team_changes(rows, breakout.team_totals(rows))
    assert "p" not in changes[("c", "League", "2025/26")]
    assert breakout.club_shift(rows[-2], rows[-1], changes) == 0.0


def test_breakouts_are_only_judged_in_the_age_window_and_with_minutes_both_seasons():
    rows = _team()
    rows += [_row("old", END_1, npxg=2.0, xa=1.0, age=29), _row("old", END_2, npxg=6.0, xa=3.0, age=29)]
    rows += [_row("bench", END_1, minutes=100), _row("bench", END_2, npxg=6.0, xa=3.0)]
    found = {a.player_id: a for a in breakout.detect(rows, END_1.year)}
    assert found["old"].score is None and "age window" in found["old"].reason
    assert found["bench"].score is None and "season before" in found["bench"].reason
    assert found["old"].flagged is False and found["bench"].flagged is False
    assert breakout.detect(rows, END_1.year, age_window=False)[0].score is not None


def test_a_season_without_the_team_on_record_is_not_scored():
    rows = [_row("abroad", END_1, club="x"), _row("abroad", END_2, club="x", npxg=9.0)]
    (only,) = breakout.detect(rows, END_1.year)
    assert only.score is None and "team is not on record" in only.reason


def test_the_first_season_covered_has_nothing_before_it():
    rows = [_row("p", END_1), _row("p", END_2)]
    assert [this.season for _, this in consecutive(rows, END_1.year)] == ["2025/26"]
    assert consecutive(rows, END_2.year) == []


@pytest.mark.parametrize(("k", "mean", "expected"), [(0, 1.0, 0.3679), (2, 1.0, 0.9197), (10, 8.0, 0.8159)])
def test_poisson_cdf(k, mean, expected):
    assert sustainability.poisson_cdf(k, mean) == pytest.approx(expected, abs=1e-4)


def test_finishing_verdicts():
    assert sustainability.judge(17, 8.0).verdict == "above"
    assert sustainability.judge(10, 8.0).verdict == "in line"
    assert sustainability.judge(2, 8.0).verdict == "below"
    assert sustainability.judge(5, 1.5).verdict == "too few chances"
    f = sustainability.judge(8, 8.0)
    assert (f.low, f.high) == (5, 12)


def test_penalties_are_left_out_of_finishing():
    row = _row("p", END_2, npxg=8.0, goals=17, pens=7)
    assert sustainability.season(row).np_goals == 10 and sustainability.season(row).verdict == "in line"


def test_pooling_seasons_narrows_the_range():
    one = sustainability.judge(12, 8.0)
    three = sustainability.career([_row("p", e, npxg=8.0, goals=12) for e in (END_1, END_2, date(2027, 5, 31))])
    assert one.verdict == "in line" and three.verdict == "above" and three.seasons == 3


def test_trends_need_enough_minutes_in_both_seasons():
    rows = [_row("p", END_1, minutes=2000), _row("p", END_2, minutes=2500)]
    (trend,) = trends.player_trends(rows, END_1.year)
    tackles = next(c for c in trend.changes if c.key == "tackles")
    assert (tackles.before, tackles.after, tackles.unit) == (1.8, 1.44, "per 90")
    passes = next(c for c in trend.changes if c.key == "pass_completion")
    assert (passes.before, passes.unit) == (80.0, "%")
    assert trends.player_trends([_row("p", END_1, minutes=600), _row("p", END_2)], END_1.year) == []


def test_on_the_tuning_seeds_v2_beats_every_comparison():
    """The tuning seeds only: the reporting seeds' numbers live in ml/README.md and are never
    used to choose anything."""
    data = [pro_eval.league_data(seed) for seed in (101, 202, 303)]
    v2 = [pro_eval.score_breakouts(d) for d in data]
    v1 = [pro_eval.score_breakouts(d, against_teammates=False) for d in data]
    per90 = [pro_eval.score_per90(d) for d in data]
    minutes = [pro_eval.score_minutes_only(d, 0.25) for d in data]

    def pooled(scores):
        a, b, c = (sum(getattr(s, k) for s in scores) for k in ("tp", "fp", "fn"))
        return 2 * a / (2 * a + b + c)

    assert pooled(v2) == pytest.approx(0.900, abs=0.001)
    assert pooled(v1) == pytest.approx(0.833, abs=0.001)
    assert pooled(v2) > pooled(v1) > pooled(per90) > pooled(minutes)


def test_on_the_tuning_seeds_xg_predicts_next_season_better_than_goals():
    report = pro_eval.score_finishing(pro_eval.league_data(101))
    assert report.mae["npxG per 90"] < report.mae["goals per 90"]


def test_seasons_are_paired_only_within_one_competition():
    """StatsBomb gives a player a league season, a World Cup and a continental cup: none of them is
    the season before another (decision 0008). One competition per player, as in the synthetic
    league, pairs exactly as before."""
    from ml.pro.seasons import first_years

    league = _row("p", date(2016, 5, 31))
    cup = SeasonRow("p", "2017", date(2017, 7, 1), "World Cup", "n", "LW", None, dict(league.metrics))
    next_league = _row("p", date(2017, 5, 31))
    years = first_years([league, cup, next_league])
    assert years == {"League": 2016, "World Cup": 2017}
    pairs = consecutive([league, cup, next_league], years)
    assert (league, next_league) in pairs
    assert all(this is not cup for _, this in pairs)  # its competition's first season: not assessed
    assert consecutive([league, next_league], 2016) == consecutive([league, next_league], years)


def test_style_finds_the_most_alike_season_from_the_same_source_only():
    """ml/pro/style.py: a near copy of a player's season comes first; a synthetic season never
    turns up among real players' matches; too few minutes means no list at all."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "api"))
    from app import sports
    from ml.pro import style

    config = sports.registry()["football"].team_gaps
    end = date(2016, 5, 31)

    def winger(pid, *, source="statsbomb", minutes=2700, **m):
        metrics = {"minutes_played": minutes, "npxg": 4.0, "xa": 2.0, "shots": 50, "key_passes": 30,
                   "crosses": 40, "dribbles_completed": 40, "tackles": 20, "interceptions": 10,
                   "clearances": 5, "passes_attempted": 900, "passes_completed": 700, "duels": 200,
                   "duels_won": 90, "aerial_duels": 30, "aerial_duels_won": 10} | m
        return SeasonRow(pid, "2015/16", end, "League", "c", "RW", None, metrics, source)

    # Statistics that vary independently of one another, so seasons point different ways.
    pool = [winger(f"w{i}", npxg=1.0 + i, crosses=10 + (i * 7 % 12) * 5, tackles=10 + (i * 5 % 12) * 3,
                   key_passes=20 + (i * 3 % 12) * 4) for i in range(12)]
    me = winger("me", npxg=9.0, crosses=58, tackles=16)
    twin = winger("twin", npxg=9.1, crosses=57, tackles=16)
    fake = winger("fake", source="api", npxg=9.0, crosses=58, tackles=16)
    found = style.similar(config, pool + [me, twin, fake], me)
    assert found[0].player_id == "twin" and found[0].similarity > 0.95
    assert "fake" not in {m.player_id for m in found} and "me" not in {m.player_id for m in found}
    assert style.similar(config, pool + [me], winger("short", minutes=300)) == []


def test_the_style_evaluation_finds_real_styles_and_not_noise():
    """ml/pro/style_eval.py on invented wingers: each with a style of their own, measured twice
    with a little noise, should find their own other half near the top; halves that are pure
    noise should land about where a random ordering does."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "api"))
    from app import sports
    from ml.pro import style_eval

    config = sports.registry()["football"].team_gaps
    import random

    rng = random.Random(3)
    keys = ["npxg", "xa", "shots", "key_passes", "crosses", "dribbles_completed", "tackles", "interceptions",
            "clearances", "passes_attempted"]

    def season(pid, half, style, noise):
        m = {"minutes_played": 1200, "passes_completed": 300, "duels": 100, "duels_won": 50, "aerial_duels": 20,
             "aerial_duels_won": 8}
        for k, base in zip(keys, style):
            m[k] = max(0.0, base * (1 + rng.gauss(0, noise)))
        m["passes_attempted"] = max(m["passes_attempted"], m["passes_completed"] + 1)
        return SeasonRow(pid, half, END_2, "League", "c", "RW", None, m, "statsbomb")

    styles = {f"p{i}": [rng.uniform(1, 30) for _ in keys] for i in range(40)}
    first = [season(p, "first", s, 0.05) for p, s in styles.items()]
    second = [season(p, "second", s, 0.05) for p, s in styles.items()]
    (wingers, overall) = style_eval.evaluate(config, first, second)
    assert overall.players == 40 and overall.top5 > 0.8 and overall.top5 > 4 * overall.random_top5

    noise = [season(p, "second", [rng.uniform(1, 30) for _ in keys], 0.05) for p in styles]
    (_, by_chance) = style_eval.evaluate(config, first, noise)
    assert by_chance.top5 < 0.35

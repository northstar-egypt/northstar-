"""Simulated scouts must be opt-in, change nothing else, and behave as their hidden values say."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace

import pytest

from data.pipelines.synthetic.config import GeneratorConfig, ScoutsConfig
from data.pipelines.synthetic.dataset import build_dataset
from data.pipelines.synthetic.scouts import GROUPS, REPORTS
from data.pipelines.synthetic.writer import row_to_dict

N, EACH = 12, 60


@pytest.fixture(scope="module")
def pair():
    config = GeneratorConfig(seed=31337).scaled(300)
    scouted = replace(config, scouts=ScoutsConfig(enabled=True, n_scouts=N, decisions_per_scout=EACH))
    return build_dataset(config), build_dataset(scouted)


def test_off_by_default_and_kept_when_scaled():
    assert GeneratorConfig().scouts.enabled is False
    on = GeneratorConfig(scouts=ScoutsConfig(enabled=True, n_scouts=3))
    assert on.scaled(500).scouts == on.scouts


def test_the_default_dataset_has_no_trace_of_them(pair):
    plain, _ = pair
    assert "scouting" not in plain.ground_truth
    assert [name for name, _ in plain.in_insert_order() if name.startswith("scout")] == []


def test_switching_them_on_changes_no_other_row(pair):
    plain, scouted = pair
    after = dict(scouted.in_insert_order())
    for name, rows in plain.in_insert_order():
        got = after[name][: len(rows)] if name == "users" else after[name]
        assert [row_to_dict(r) for r in rows] == [row_to_dict(r) for r in got], name
    assert len(after["users"]) == len(plain.users) + N
    assert {k: v for k, v in scouted.ground_truth.items() if k not in ("scouting", "generated_at", "counts")} == \
        {k: v for k, v in plain.ground_truth.items() if k not in ("generated_at", "counts")}


def test_each_scout_leaves_what_the_app_keeps(pair):
    _, scouted = pair
    case = {c.id: c for c in scouted.scout_cases}
    assert len({(c.organization_id, c.player_id) for c in case.values()}) == len(case)  # one per player
    reports, decisions = defaultdict(list), defaultdict(int)
    for e in scouted.scout_case_entries:
        k = (e.author_user_id, e.case_id)
        if e.kind == "report":
            assert 1 <= e.rating <= 5 and e.verdict is None and e.watched_on < GeneratorConfig().population.reference_date
            reports[k].append(e)
        else:
            assert e.verdict in ("sign", "watch", "drop") and e.rating is None and e.watched_on is None
            decisions[k] += 1
    assert len(decisions) == N * EACH and set(decisions.values()) == {1}
    assert {len(v) for v in reports.values()} == {REPORTS}


def test_only_outfield_academy_players_are_judged(pair):
    _, scouted = pair
    profile = {p.id: p for p in scouted.profiles}
    judged = [profile[c.player_id] for c in scouted.scout_cases]
    assert all(p.player.tier == "youth" and p.position in GROUPS for p in judged)


def test_the_answer_key_names_every_scout_and_a_specialist_sees_his_group_better(pair):
    _, scouted = pair
    key = scouted.ground_truth["scouting"]["scouts"]
    assert set(key) == {str(e.author_user_id) for e in scouted.scout_case_entries}
    specialists = [s for s in key.values() if s["specialism"]]
    assert specialists
    for s in specialists:
        others = [v for g, v in s["eye_by_group"].items() if g != s["specialism"]]
        assert s["eye_by_group"][s["specialism"]] > max(others)


def test_the_spread_of_eyes_is_a_setting():
    import statistics

    def spread(sd):
        config = replace(GeneratorConfig(seed=5).scaled(300),
                         scouts=ScoutsConfig(enabled=True, n_scouts=60, decisions_per_scout=5, eye_sd=sd))
        return statistics.stdev(s["eye"] for s in build_dataset(config).ground_truth["scouting"]["scouts"].values())

    assert spread(0.09) < 0.12 < spread(0.18)


def test_too_few_players_is_said_plainly():
    config = replace(GeneratorConfig(seed=5).scaled(60), scouts=ScoutsConfig(enabled=True, decisions_per_scout=500))
    with pytest.raises(ValueError, match="larger population"):
        build_dataset(config)

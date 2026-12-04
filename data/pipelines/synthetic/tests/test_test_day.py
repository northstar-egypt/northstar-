"""The academy test day (test_day.py): its own stream, real ranges, skill apart from maturity."""

from __future__ import annotations

import copy
from datetime import date

import pytest

from data.pipelines.synthetic import test_day
from data.pipelines.synthetic.config import GeneratorConfig
from data.pipelines.synthetic.dataset import build_dataset

TEST_METRICS = set(test_day.TESTS)


@pytest.fixture(scope="module")
def ds():
    return build_dataset(GeneratorConfig(seed=101))


def test_every_other_row_is_the_same_without_the_test_day(ds, monkeypatch):
    monkeypatch.setattr("data.pipelines.synthetic.dataset.generate_test_days", lambda *a, **k: [])
    without = build_dataset(GeneratorConfig(seed=101))
    rows = [(m.id, m.metric, m.value) for m in ds.measurements if m.metric not in TEST_METRICS]
    assert rows == [(m.id, m.metric, m.value) for m in without.measurements]
    assert [e.id for e in ds.performance_entries] == [e.id for e in without.performance_entries]
    # The answer key is the same apart from when it was made and how many measurement rows.
    def key(gt):
        return {k: v for k, v in gt.items() if k not in ("generated_at", "counts")}
    assert key(ds.ground_truth) == key(without.ground_truth)


def test_only_academy_footballers_are_tested_within_the_apps_ranges(ds):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "apps" / "api"))
    from app.services.writes import METRICS

    tested = [m for m in ds.measurements if m.metric in TEST_METRICS]
    assert tested
    by_id = {p.id: p for p in ds.profiles}
    for m in tested:
        p = by_id[m.player_id]
        assert p.player.primary_sport == "football" and p.player.tier == "youth"
        spec = METRICS[m.metric]
        assert m.unit == spec.unit
        assert spec.possible_low <= m.value <= spec.possible_high


def _late_and_early(ds):
    boy = next(p for p in ds.profiles if p.skill_tempo is not None and p.sex == "male")
    early, late = copy.copy(boy), copy.copy(boy)
    early.maturity_offset_years, late.maturity_offset_years = -1.0, 2.0
    return early, late


def test_a_late_maturer_trails_on_physical_tests_but_not_on_skill(ds):
    early, late = _late_and_early(ds)
    born = early.player.date_of_birth
    at_14 = date(born.year + 14, born.month, min(born.day, 28))
    for metric in ("sprint_30m_s", "agility_505_s"):
        assert test_day.expected(metric, late, at_14) > test_day.expected(metric, early, at_14)
    for metric in ("cmj_cm", "yoyo_ir1_m"):
        assert test_day.expected(metric, late, at_14) < test_day.expected(metric, early, at_14)
    for metric in ("dribble_slalom_s", "lspt_s"):
        assert test_day.expected(metric, late, at_14) == test_day.expected(metric, early, at_14)


def test_better_passers_pass_faster():
    ds = build_dataset(GeneratorConfig(seed=202))
    p = next(p for p in ds.profiles if p.skill_tempo is not None)
    on = date(2026, 3, 15)
    worse, better = copy.copy(p), copy.copy(p)
    worse.skills = {**p.skills, "passing": 0.8}
    better.skills = {**p.skills, "passing": 1.25}
    assert test_day.expected("lspt_s", better, on) < test_day.expected("lspt_s", worse, on)

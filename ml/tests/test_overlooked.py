"""ml/detectors/overlooked.py: football only, no suspected age, and the saved weights."""

from __future__ import annotations

import re

import pytest

from ml.detectors import fraud, overlooked
from ml.pathway import model as pm


@pytest.fixture(scope="module")
def features(tmp_path_factory):
    from ml.detectors.features import FeatureSet
    from ml.run_eval import _generate

    d = tmp_path_factory.mktemp("overlooked")
    _generate(3001, d)
    return FeatureSet(d)


def test_the_list_is_a_full_top_tenth_best_first(features):
    found = overlooked.detect(features)
    pool = pm.rows(features)
    assert len(found) == round(len(pool) * overlooked.SHARE)
    assert [f.rank for f in found] == list(range(1, len(found) + 1))
    scores = pm.load().scores(pool)
    listed = [scores[f.player_id] for f in found]
    assert listed == sorted(listed, reverse=True)


def test_a_player_whose_age_is_suspected_is_never_listed(features, monkeypatch):
    first = overlooked.detect(features)[0].player_id
    monkeypatch.setattr(fraud, "detect_age_misrepresentation", lambda _: {first: "older than recorded"})
    assert first not in {f.player_id for f in overlooked.detect(features)}


def test_a_player_the_application_doubts_is_left_out_and_the_next_takes_the_place(features):
    first, *rest = [f.player_id for f in overlooked.detect(features)]
    without = [f.player_id for f in overlooked.detect(features, doubted=frozenset({first}))]
    assert without[: len(rest)] == rest and len(without) == len(rest) + 1


def test_height_changes_nothing(features):
    """The point of the detector: it ranks football. (The age check does read the body.)"""
    rows = pm.rows(features)
    before = pm.load().scores(rows)
    for r in rows:
        r.height_z = 5.0
    assert pm.load().scores(rows) == before


def test_the_reason_is_a_sentence_with_real_places(features):
    for f in overlooked.detect(features):
        m = re.fullmatch(
            r"Stands out on the pitch: among (\d+) academy (?:defender|midfielder|forward)s "
            r"(?:aged \d+|of all ages), number (\d+) for [a-z ]+ and number (\d+) for [a-z ]+ "
            r"per 90 minutes\.", f.reason)
        assert m, f.reason
        assert all(1 <= int(place) <= int(m[1]) for place in m.groups()[1:])


def test_too_few_players_gives_no_list(features, monkeypatch):
    rows = pm.rows(features)[: overlooked.MIN_POOL - 1]
    monkeypatch.setattr(pm, "rows", lambda _: rows)
    assert overlooked.detect(features) == []


def test_saved_weights_score_like_the_model_they_came_from(features, tmp_path):
    rows = pm.rows(features)
    key = {r.player_id: {"reaches_pro": i % 5 == 0} for i, r in enumerate(rows)}
    fitted = pm.fit([(rows, key)])
    pm.save(fitted, "a test", tmp_path / "w.json")
    want, got = fitted.scores(rows), pm.load(tmp_path / "w.json").scores(rows)
    assert all(got[i] == pytest.approx(want[i]) for i in want)

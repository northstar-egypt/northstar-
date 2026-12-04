"""ml/pathway: who the model reads, the z scores, and that it learns the generator's pathway."""

from __future__ import annotations

import json

import pytest

from ml.pathway import model as pm


@pytest.fixture(scope="module")
def two_datasets(tmp_path_factory):
    from ml.detectors.features import FeatureSet
    from ml.run_eval import _generate

    out = []
    for seed in (3001, 3002):
        d = tmp_path_factory.mktemp(f"pathway{seed}")
        _generate(seed, d)
        key = json.loads((d / "ground_truth.json").read_text(encoding="utf-8"))["pathway"]["players"]
        out.append((pm.rows(FeatureSet(d)), key))
    return out


def test_only_academy_outfield_players_with_enough_minutes(two_datasets):
    rows, key = two_datasets[0]
    assert rows
    assert all(r.group in ("defender", "midfielder", "forward") for r in rows)
    assert all(r.minutes >= pm.MIN_MINUTES for r in rows)
    assert all(r.player_id in key for r in rows)


def test_z_scores_are_centred_within_a_cohort(two_datasets):
    rows, _ = two_datasets[0]
    shots = [r.z["shots"] for r in rows]
    assert abs(sum(shots) / len(shots)) < 0.3
    assert set(rows[0].z) == {*pm.STATS, "pass_completion"}


def test_height_is_not_an_input(two_datasets):
    assert "height_z" not in pm.FEATURES
    assert len(pm.vector(two_datasets[0][0][0])) == len(pm.FEATURES)


def test_it_ranks_future_pros_above_the_rest_on_a_dataset_it_never_saw(two_datasets):
    from ml.run_pathway_eval import auc

    train, test = two_datasets
    model = pm.fit([train])
    rows, key = test
    scores = model.scores(rows)
    truth = {r.player_id: bool(key[r.player_id]["reaches_pro"]) for r in rows}
    assert auc(scores, truth) > 0.6

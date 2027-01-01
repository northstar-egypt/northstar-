"""The saved results behind the public map and the federation's simulator say what ml/README.md says."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ml import scouting_map
from ml.decisions.scouting import CAPITALS

README = Path("ml/README.md").read_text(encoding="utf-8")
SAVED = json.loads(scouting_map.OUT.read_text(encoding="utf-8"))
SEEN, VISITED = scouting_map.readme_tables(README)


def test_both_readme_tables_are_read() -> None:
    assert len(SEEN) == len(VISITED) == 3 * len(scouting_map.COLUMNS)


@pytest.mark.parametrize(("budget", "name"), sorted(SEEN))
def test_the_saved_results_equal_the_readme(budget: int, name: str) -> None:
    saved = SAVED["plans"][scouting_map.PLANS[name]][str(budget)]
    # The README sums future pros over the seeds and the screens show the mean.
    assert saved["seen"] == round(SEEN[(budget, name)] / len(SAVED["seeds"]), 1)
    assert sum(saved["seenBySeed"]) == SEEN[(budget, name)] and len(saved["seenBySeed"]) == len(SAVED["seeds"])
    assert saved["governorates"] == VISITED[(budget, name)]


def test_a_budget_never_finds_more_than_there_is() -> None:
    everyone = sum(g["pros"] for g in SAVED["governorates"].values())
    for by_budget in SAVED["plans"].values():
        assert set(by_budget) == {str(b) for b in SAVED["budgets"]}
        for at in by_budget.values():
            assert at["seen"] <= everyone + 0.05
            assert at["governorates"] <= len(SAVED["governorates"]) and at["visits"] <= SAVED["academies"]


def test_every_governorate_is_drawn_at_the_capital_its_travel_days_start_from() -> None:
    assert {code: tuple(g["capital"]) for code, g in SAVED["governorates"].items()} == CAPITALS

"""The talent pathway model: the chance an academy footballer reaches the professional game.

Team plan 7.3. Graded against the generator's answer key (data/pipelines/synthetic/pathway.py)
by ml/run_pathway_eval.py; results in ml/README.md, "Talent pathway".

What it reads, only what an academy has today
---------------------------------------------
For each academy outfield player, every match on record (`football.match.v1`):

- per 90 minutes: goals, assists, shots, key passes, passes, tackles; and pass completion;
- each turned into a z score against players of the same sex, position group and age in whole
  years (pooled across ages when a year has fewer than MIN_COHORT), on log(rate + 0.05) so a
  few large rates do not dominate;
- minutes played (log) and age.

Height is **not** an input. How big a boy is for his age is today's practice for picking
players, and it is the first baseline the model has to beat, not something it learns from. A
version with height added is run beside it to show whether height adds anything.

The model
---------
Logistic regression, standardised inputs, C = 1, classes weighted to balance (a tenth of players
reach the pro game). Fixed before the first run. Its output is a score for ranking players; it is
calibrated against the answer key separately (`calibration` in the evaluation), and only a
calibrated number is ever shown as a chance.

Goalkeepers are left out: no goalkeeping statistic is recorded or generated.
"""

from __future__ import annotations

import json
import math
import statistics as st
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ml.detectors.features import FeatureSet

STATS = ("goals", "assists", "shots", "key_passes", "passes_attempted", "tackles")
GROUPS = {"CB": "defender", "LB": "defender", "RB": "defender",
          "CDM": "midfielder", "CM": "midfielder", "CAM": "midfielder",
          "LW": "forward", "RW": "forward", "ST": "forward"}
MIN_MINUTES = 270
MIN_COHORT = 8
# The fitted model the application runs (ml/detectors/overlooked.py), so nothing retrains to
# raise a flag. Written by `python -m ml.run_pathway_eval --save-weights`.
WEIGHTS = Path(__file__).with_name("weights.json")
FEATURES = tuple(f"{s}_z" for s in STATS) + ("pass_completion_z", "log_minutes", "age")


@dataclass
class Row:
    player_id: str
    group: str
    sex: str
    age: float
    minutes: float
    rates: dict
    height_z: float | None
    z: dict | None = None


def row_of(pid: str, pf) -> Row | None:
    """One player's row before it is compared with anyone, or None when the model does not cover him."""
    p = pf.player
    group = GROUPS.get(p.get("position") or "")
    if p.get("tier") != "youth" or p.get("primary_sport") != "football" or group is None:
        return None
    matches = [e for e in pf.performance if e.get("schema_ref") == "football.match.v1"]
    minutes = sum((e.get("metrics") or {}).get("minutes_played", 0) for e in matches)
    if minutes < MIN_MINUTES:
        return None
    totals = defaultdict(float)
    for e in matches:
        for k, v in (e.get("metrics") or {}).items():
            if isinstance(v, (int, float)):
                totals[k] += v
    rates = {s: totals[s] * 90 / minutes for s in STATS}
    rates["pass_completion"] = (totals["passes_completed"] / totals["passes_attempted"]
                                if totals["passes_attempted"] else None)
    return Row(pid, group, pf.sex, pf.stated_age, minutes, rates, pf.height_z_last)


def rows(features: FeatureSet) -> list[Row]:
    """One row per academy outfield player with MIN_MINUTES of matches."""
    out = [r for pid, pf in features.players.items() if (r := row_of(pid, pf)) is not None]
    _standardise(out)
    return out


def _value(r: Row, key: str) -> float | None:
    return r.rates[key] if key == "pass_completion" else math.log(r.rates[key] + 0.05)


def spread_of(cohort: list[Row]) -> dict:
    """Mean and standard deviation of every statistic among these players; None where there is none."""
    out = {}
    for key in (*STATS, "pass_completion"):
        vals = [v for c in cohort if (v := _value(c, key)) is not None]
        sd = st.pstdev(vals) if len(vals) >= 2 else 0
        out[key] = (st.fmean(vals), sd) if sd else None
    return out


def z_of(r: Row, spread: dict) -> dict:
    out = {}
    for key, at in spread.items():
        mine = _value(r, key)
        out[key] = 0.0 if mine is None or at is None else (mine - at[0]) / at[1]
    return out


def peers_of(r: Row, rs: list[Row]) -> tuple[list[Row], bool]:
    """Who a player is measured against, and whether they are his age: players of the same sex,
    position group and age in whole years, or of every age when those are too few."""
    group = [o for o in rs if o.sex == r.sex and o.group == r.group]
    same_age = [o for o in group if int(o.age) == int(r.age)]
    return (same_age, True) if len(same_age) >= MIN_COHORT else (group, False)


def _standardise(rs: list[Row]) -> None:
    """z scores within sex, position group and age year, pooled over ages when too few."""
    spreads: dict[tuple, dict] = {}
    for r in rs:
        key = (r.sex, r.group, int(r.age))
        if key not in spreads:
            spreads[key] = spread_of(peers_of(r, rs)[0])
        r.z = z_of(r, spreads[key])


def vector(r: Row) -> list[float]:
    return [r.z[s] for s in STATS] + [r.z["pass_completion"], math.log(r.minutes), r.age]


@dataclass
class Pathway:
    estimator: object
    with_height: bool = False

    def scores(self, rs: list[Row]) -> dict[str, float]:
        if not rs:
            return {}
        x = np.array([vector(r) + ([r.height_z or 0.0] if self.with_height else []) for r in rs])
        return dict(zip((r.player_id for r in rs), self.estimator.predict_proba(x)[:, 1]))


def fit(training: list[tuple[list[Row], dict]], with_height: bool = False) -> Pathway:
    """Fit on (rows, answer key) pairs from the training datasets."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    x, y = [], []
    for rs, key in training:
        for r in rs:
            if r.player_id in key:
                x.append(vector(r) + ([r.height_z or 0.0] if with_height else []))
                y.append(1 if key[r.player_id]["reaches_pro"] else 0)
    model = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000))
    model.fit(np.array(x), np.array(y))
    return Pathway(model, with_height)


def weights(pathway: Pathway) -> list[tuple[str, float]]:
    """The logistic regression's weight per standard deviation of each input."""
    names = list(FEATURES) + (["height_z"] if pathway.with_height else [])
    coefs = pathway.estimator[-1].coef_[0]
    return sorted(zip(names, coefs), key=lambda t: -abs(t[1]))


@dataclass
class Frozen:
    """The fitted model as numbers: the same scores as the Pathway it was saved from."""

    mean: list[float]
    scale: list[float]
    coef: list[float]
    intercept: float

    def scores(self, rs: list[Row]) -> dict[str, float]:
        out = {}
        for r in rs:
            t = self.intercept + sum(
                c * (v - m) / s for v, m, s, c in zip(vector(r), self.mean, self.scale, self.coef))
            out[r.player_id] = 1 / (1 + math.exp(-t))
        return out


def save(pathway: Pathway, trained_on: str, path: Path = WEIGHTS) -> None:
    if pathway.with_height:
        raise ValueError("the application's model does not read height")
    scaler, regression = pathway.estimator[0], pathway.estimator[-1]
    path.write_text(json.dumps({
        "trained_on": trained_on,
        "features": list(FEATURES),
        "mean": scaler.mean_.tolist(),
        "scale": scaler.scale_.tolist(),
        "coef": regression.coef_[0].tolist(),
        "intercept": float(regression.intercept_[0]),
    }, indent=2) + "\n", encoding="utf-8", newline="\n")


def load(path: Path = WEIGHTS) -> Frozen:
    d = json.loads(path.read_text(encoding="utf-8"))
    if tuple(d["features"]) != FEATURES:
        raise ValueError(f"{path.name} was fitted on other inputs; run ml.run_pathway_eval --save-weights")
    return Frozen(d["mean"], d["scale"], d["coef"], d["intercept"])

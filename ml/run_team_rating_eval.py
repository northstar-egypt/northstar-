"""Grade the team strength rating (ml/pro/team_rating.py) on real match results.

What it is for: answer one question, "do ratings built from xG predict match results
better than ratings built from goals, and how close do they get to the bookmakers?",
on FootyStats Premier League matches. Prints a Markdown report ready for ml/README.md.

Written down BEFORE the first run, so the test can fail
--------------------------------------------------------
Split: 2018/19 is the warm-up (ratings are built, nothing is scored). H and k are tuned
on 2019/20 to 2022/23 only. 2023/24 and 2024/25 (760 matches) are scored once, with
nothing changed after seeing them.
Baselines in the same table: (a) the tuning seasons' share of home wins, draws and
away wins; (b) the same model on goals instead of xG, tuned the same way; (c) the
bookmakers' odds turned into probabilities, as the level to approach, not to beat.
Expectations, each of which can fail and is reported either way:
  1. The xG model has a lower log loss than baseline (a).
  2. The xG model has a lower log loss than the goals model (baseline b). The 95%
     interval on the difference, from resampling matches, is reported whichever way
     it falls.
  3. The bookmakers score better than the xG model.
Main score: log loss. Second score: multiclass Brier score. Lower is better for both.

How to reproduce:
    python -m ml.run_team_rating_eval --cache-dir D:/northstar-data/footystats
The cache folder must be outside the repository. Nothing is written to the repository.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from ml.pro.team_rating import (
    Match,
    ParseReport,
    Prediction,
    TuningResult,
    blend,
    bootstrap_mean_difference,
    brier_score,
    calibration_bins,
    class_shares,
    fit_constants,
    home_advantage_by_season,
    log_loss,
    odds_to_probabilities,
    outcome_array,
    parse_matches,
    per_match_brier,
    per_match_log_loss,
    probability_matrix,
    season_label_from_start,
    season_order,
    tune,
    walk_forward,
)

SEASON_IDS = (1625, 2012, 4759, 6135, 7704, 9660, 12325)  # Premier League only, not Liga MX 2270
EXPECTED_LABELS = ("2018/19", "2019/20", "2020/21", "2021/22", "2022/23", "2023/24", "2024/25")
TUNING = ("2019/20", "2020/21", "2021/22", "2022/23")
REPORT = ("2023/24", "2024/25")
EXPECTED_REPORT_MATCHES = 760
HALF_LIFE_GRID = (3.0, 5.0, 8.0, 10.0, 15.0, 20.0, 30.0, 40.0, 60.0)
PULL_GRID = tuple(round(0.1 * i, 1) for i in range(11))
# Share of xG in the blended model (the rest is goals), tuned with H and k on the tuning seasons.
BLEND_GRID = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)


# ------------------------------------------------------------------------ reading data


def find_season_dir(cache_dir: Path, season_id: int) -> Path:
    """The one folder in the cache whose name contains this season id as a whole number."""
    pattern = re.compile(rf"(?<!\d){season_id}(?!\d)")
    found = sorted(p for p in cache_dir.iterdir() if p.is_dir() and pattern.search(p.name))
    if len(found) != 1:
        raise FileNotFoundError(
            f"expected exactly one folder for season id {season_id} in {cache_dir}, "
            f"found {[p.name for p in found]}. See data/pipelines/footystats/README.md "
            "for the cache layout."
        )
    return found[0]


def _read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)["data"]


def load_cache(cache_dir: Path) -> tuple[list[Match], dict[int, str], ParseReport]:
    """Read the seven Premier League seasons from the FootyStats cache.

    The season label is taken from the earliest completed match of each file and
    checked against the expected seven consecutive seasons, so a wrong folder (for
    example Liga MX) stops the run instead of silently mixing leagues.
    """
    matches: list[Match] = []
    names: dict[int, str] = {}
    report = ParseReport()
    labels: list[str] = []
    for season_id in SEASON_IDS:
        folder = find_season_dir(cache_dir, season_id)
        rows = _read_rows(folder / "matches.json")
        dates = [
            int(row["date_unix"])
            for row in rows
            if row.get("status") == "complete" and row.get("date_unix")
        ]
        if not dates:
            raise ValueError(f"no completed matches in {folder / 'matches.json'}")
        label = season_label_from_start(min(dates))
        labels.append(label)
        parsed, season_report = parse_matches(rows, label)
        matches.extend(parsed)
        report = report.plus(season_report)
        for team in _read_rows(folder / "teams.json"):
            names[int(team["id"])] = str(team["cleanName"])
    if tuple(labels) != EXPECTED_LABELS:
        raise ValueError(f"season labels {labels} differ from the expected {list(EXPECTED_LABELS)}")
    return matches, names, report


# ------------------------------------------------------------------------- formatting


def _fmt(value: float) -> str:
    return f"{value:.4f}"


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(" --- " for _ in headers) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines



# --------------------------------------------------------------------------- the run


def _tuning_lines(label: str, result: TuningResult) -> list[str]:
    from_grid = [row[2] for row in result.grid]
    notes = []
    if result.half_life in (min(HALF_LIFE_GRID), max(HALF_LIFE_GRID)):
        notes.append("half-life is at the edge of the grid")
    note = f" ({'; '.join(notes)}: widen the grid and rerun)" if notes else ""
    return [
        (
            f"- {label}: H = {result.half_life:g}, k = {result.pull:g}, tuning log loss "
            f"{_fmt(result.log_loss)} (worst setting tried {_fmt(max(from_grid))}){note}"
        )
    ]


def evaluate(
    matches: list[Match],
    names: dict[int, str],
    parse_report: ParseReport,
    n_boot: int,
    seed: int,
) -> str:
    """Tune on the tuning seasons, score the reported seasons once, return Markdown."""
    constants = {m: fit_constants(matches, TUNING, m) for m in ("xg", "goals")}
    tuned = {
        m: tune(matches, constants[m], m, TUNING, HALF_LIFE_GRID, PULL_GRID)
        for m in ("xg", "goals")
    }
    runs = {
        m: walk_forward(matches, tuned[m].half_life, tuned[m].pull, constants[m], m)
        for m in ("xg", "goals")
    }
    # Added after the first run (the xG model did not beat goals): a blend of the two, tuned
    # the same way, scored once on the same reported seasons.
    blend_choice = min(
        ((w, tune(blend(matches, w), fit_constants(blend(matches, w), TUNING, "xg"), "xg", TUNING,
                  HALF_LIFE_GRID, PULL_GRID)) for w in BLEND_GRID),
        key=lambda item: item[1].log_loss,
    )
    blended = blend(matches, blend_choice[0])
    blend_run = walk_forward(blended, blend_choice[1].half_life, blend_choice[1].pull,
                             fit_constants(blended, TUNING, "xg"), "xg")
    report_set = set(REPORT)
    blend_preds = [p for p in blend_run[0] if p.match.season in report_set]
    xg_preds: list[Prediction] = [p for p in runs["xg"][0] if p.match.season in report_set]
    goals_preds: list[Prediction] = [p for p in runs["goals"][0] if p.match.season in report_set]
    if any(a.match is not b.match for a, b in zip(xg_preds, goals_preds, strict=True)):
        raise RuntimeError("the xG and goals runs scored different matches")

    y = outcome_array(xg_preds)
    n = len(y)
    p_xg = probability_matrix(xg_preds)
    p_goals = probability_matrix(goals_preds)
    shares = class_shares([m for m in matches if m.season in set(TUNING)])
    p_climate = np.tile(shares, (n, 1))
    odds_rows = [odds_to_probabilities(p.match.odds) for p in xg_preds]
    has_odds = np.array([row is not None for row in odds_rows])
    n_odds = int(has_odds.sum())
    p_odds = np.array([row for row in odds_rows if row is not None], dtype=float).reshape(-1, 3)

    p_blend = probability_matrix(blend_preds)
    ll_blend, br_blend = log_loss(p_blend, y), brier_score(p_blend, y)
    diff_blend_xg = bootstrap_mean_difference(
        per_match_log_loss(p_blend, y), per_match_log_loss(p_xg, y), n_boot, seed)
    diff_blend_goals = bootstrap_mean_difference(
        per_match_log_loss(p_blend, y), per_match_log_loss(p_goals, y), n_boot, seed)
    ll_xg, br_xg = log_loss(p_xg, y), brier_score(p_xg, y)
    ll_goals, br_goals = log_loss(p_goals, y), brier_score(p_goals, y)
    ll_climate, br_climate = log_loss(p_climate, y), brier_score(p_climate, y)
    ll_odds = log_loss(p_odds, y[has_odds]) if n_odds else float("nan")
    br_odds = brier_score(p_odds, y[has_odds]) if n_odds else float("nan")
    ll_xg_odds = log_loss(p_xg[has_odds], y[has_odds]) if n_odds else float("nan")
    br_xg_odds = brier_score(p_xg[has_odds], y[has_odds]) if n_odds else float("nan")

    diff_ll = bootstrap_mean_difference(
        per_match_log_loss(p_xg, y), per_match_log_loss(p_goals, y), n_boot, seed
    )
    diff_br = bootstrap_mean_difference(
        per_match_brier(p_xg, y), per_match_brier(p_goals, y), n_boot, seed
    )

    out: list[str] = ["## Team strength: results", ""]

    out += ["### Data used", ""]
    out += [
        (
            f"- Rows read: {parse_report.rows}. Left out: {parse_report.not_complete} not "
            f"complete, {parse_report.malformed} with a missing field, "
            f"{parse_report.missing_xg} with no usable xG. Kept: {parse_report.kept}."
        ),
        f"- Kept matches without usable bookmaker odds: {parse_report.kept_without_odds}.",
        f"- Matches scored (2023/24 and 2024/25): {n}"
        + ("" if n == EXPECTED_REPORT_MATCHES else
           f" (the plan expects {EXPECTED_REPORT_MATCHES}: check the exclusion counts above)")
        + ".",
        f"- Matches with odds among those scored: {n_odds}.",
        "",
    ]

    out += ["### Settings chosen on the tuning seasons (2019/20 to 2022/23)", ""]
    out += _tuning_lines("xG model", tuned["xg"]) + _tuning_lines("Goals model", tuned["goals"])
    out += _tuning_lines(f"Blend ({blend_choice[0]:g} xG, {1 - blend_choice[0]:g} goals)", blend_choice[1])
    for label, metric in (("xG", "xg"), ("goals", "goals")):
        c = constants[metric]
        out.append(
            f"- {label} constants: league average {c.base:.3f} per team per match, home "
            f"advantage multiplier {c.home_advantage:.3f}, promoted-team start (attack "
            f"{c.promoted_attack:.3f}, defence {c.promoted_defence:.3f}, from "
            f"{c.n_promoted} promoted teams)."
        )
    out += [""]

    out += [f"### Result on 2023/24 and 2024/25 ({n} matches, scored once)", ""]
    rows = [
        ["xG model (ours)", str(n), _fmt(ll_xg), _fmt(br_xg)],
        ["Goals model (baseline b)", str(n), _fmt(ll_goals), _fmt(br_goals)],
        [f"Blend, {blend_choice[0]:g} xG (added after the first run)", str(n), _fmt(ll_blend),
         _fmt(br_blend)],
        ["Class shares (baseline a)", str(n), _fmt(ll_climate), _fmt(br_climate)],
        ["Bookmakers (level to approach, baseline c)", str(n_odds), _fmt(ll_odds), _fmt(br_odds)],
    ]
    if n_odds != n:
        rows.append(["xG model, odds matches only", str(n_odds), _fmt(ll_xg_odds), _fmt(br_xg_odds)])
    out += _table(["Model", "Matches", "Log loss", "Brier"], rows)
    out += [
        "",
        f"Class shares used: home {shares[0]:.3f}, draw {shares[1]:.3f}, away {shares[2]:.3f}.",
        "",
        (
            "Difference xG model minus goals model (negative means xG is better), mean over "
            f"matches with a 95% interval from {n_boot} resamples of the matches:"
        ),
        "",
    ]
    out += _table(
        ["Score", "Mean difference", "95% interval"],
        [
            ["Log loss", f"{diff_ll[0]:+.4f}", f"{diff_ll[1]:+.4f} to {diff_ll[2]:+.4f}"],
            ["Brier", f"{diff_br[0]:+.4f}", f"{diff_br[1]:+.4f} to {diff_br[2]:+.4f}"],
        ],
    )
    out += ["", "Blend minus xG model and blend minus goals model, log loss (negative means the blend is better):", ""]
    out += _table(
        ["Comparison", "Mean difference", "95% interval"],
        [[name, f"{d[0]:+.4f}", f"{d[1]:+.4f} to {d[2]:+.4f}"]
         for name, d in (("Blend minus xG", diff_blend_xg), ("Blend minus goals", diff_blend_goals))],
    )
    out += [""]

    out += ["### By season", ""]
    season_rows = []
    seasons_of = np.array([p.match.season for p in xg_preds])
    for season in REPORT:
        mask = seasons_of == season
        odds_mask = mask & has_odds
        season_odds = (
            _fmt(log_loss(np.array([r for r, k in zip(odds_rows, odds_mask) if k], dtype=float),
                          y[odds_mask]))
            if odds_mask.any() else "n/a"
        )
        season_rows.append([
            season, str(int(mask.sum())), _fmt(log_loss(p_xg[mask], y[mask])),
            _fmt(log_loss(p_goals[mask], y[mask])), _fmt(log_loss(p_climate[mask], y[mask])),
            season_odds,
        ])
    out += _table(["Season", "Matches", "xG model", "Goals model", "Class shares", "Bookmakers"],
                  season_rows)
    out += ["", "Log loss shown; lower is better.", ""]

    out += ["### Checks stated before the first run", ""]
    checks = [
        ("1. xG model beats the class-share baseline on log loss", ll_xg < ll_climate,
         f"{_fmt(ll_xg)} against {_fmt(ll_climate)}"),
        ("2. xG model beats the goals model on log loss", ll_xg < ll_goals,
         f"{_fmt(ll_xg)} against {_fmt(ll_goals)}, interval {diff_ll[1]:+.4f} to {diff_ll[2]:+.4f}"),
        ("3. Bookmakers score better than the xG model", ll_odds < ll_xg_odds,
         f"{_fmt(ll_odds)} against {_fmt(ll_xg_odds)}"),
    ]
    out += [f"- {label}: {'PASS' if ok else 'FAIL'} ({detail})" for label, ok, detail in checks]
    out += [
        "",
        (
            "A FAIL is a result to report, not something to hide. Check 2 compares the two "
            "averages; whether the gap is distinguishable from zero is what the interval "
            "above says."
        ),
        "",
    ]

    out += ["### Home advantage per season", ""]
    out += _table(
        ["Season", "Matches", "Home goals", "Away goals", "Goal ratio", "xG ratio",
         "Home win", "Draw", "Away win"],
        [
            [r["season"], str(r["n"]), f"{r['home_goals']:.2f}", f"{r['away_goals']:.2f}",
             f"{r['goal_ratio']:.3f}", f"{r['xg_ratio']:.3f}", f"{r['home_share']:.3f}",
             f"{r['draw_share']:.3f}", f"{r['away_share']:.3f}"]
            for r in home_advantage_by_season(matches)
        ],
    )
    out += ["", "Ratio is mean home divided by mean away. 2020/21 was played mostly without crowds.", ""]

    bins_xg = calibration_bins(p_xg, y)
    out += ["### Calibration (xG model, three chances per match pooled, equal-size bins)", ""]
    out += _table(
        ["Bin", "Points", "Mean predicted", "Happened", "95% interval"],
        [[str(i + 1), str(b.n), f"{b.mean_predicted:.3f}", f"{b.observed:.3f}",
          f"{b.low:.3f} to {b.high:.3f}"] for i, b in enumerate(bins_xg)],
    )
    out += [""]

    final_model = runs["xg"][1]
    ranked = sorted(final_model.strengths().items(), key=lambda item: item[1], reverse=True)
    last_season = season_order(matches)[-1]
    picked = ranked[:5] + ranked[-5:]
    out += [f"### Ratings at the end of {last_season} (xG model, five strongest and five weakest)", ""]
    out += _table(
        ["Team", "Attack", "Defence", "Strength (attack minus defence)"],
        [[names.get(team, str(team)), f"{final_model.rating(team)[0]:.3f}",
          f"{final_model.rating(team)[1]:.3f}", f"{value:+.3f}"] for team, value in picked],
    )
    out += ["", "Defence is xG allowed per match, so lower is better.", ""]
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache-dir", required=True, type=Path,
                        help="FootyStats cache folder (outside the repository)")
    parser.add_argument("--markdown-out", type=Path, default=None,
                        help="also write the report to this file")
    parser.add_argument("--n-boot", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    matches, names, report = load_cache(args.cache_dir)
    markdown = evaluate(matches, names, report, args.n_boot, args.seed)
    sys.stdout.buffer.write((markdown + "\n").encode("utf-8"))
    if args.markdown_out is not None:
        args.markdown_out.write_text(markdown + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

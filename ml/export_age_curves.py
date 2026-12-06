"""The minutes age curves the professional's profile reads, exported from the FootyStats cache.

    python -m ml.export_age_curves --cache-dir D:/northstar-data/footystats
    # writes ml/pro/age_curves.premier_league.json

The curves are `ml/pro/age_curves.py`'s, built exactly as `ml/figure_age_curves.py` builds them
(all seven seasons, 1,000 resamples, seed 0), and the forecast test is `evaluate_prediction`,
as `ml/run_age_curve_eval.py` prints it. The file holds averages by age and position group
only, the numbers `docs/figures/age-curves.svg` already draws: no player, no id, no name. The
cache itself stays outside the repository.

Only the share of season minutes is exported. The per 90 curves are nearly flat or cover four
to five ages with wide bands, and ml/README.md ("Age curves, professionals") reads no shape from
them, so the profile does not show them.

Before writing, the export checks itself against the published README: the players and ages
drawn of each minutes curve, and each minutes row of the prediction table. If any differs it
refuses to write, so the profile cannot drift from the graded numbers.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from ml.pro import age_curves as ac

OUT = Path("ml/pro/age_curves.premier_league.json")
README = Path("ml/README.md")
MEASURE = "minutes_share"
# From ml/README.md, "Age curves, professionals": the late values show a direction, not a size,
# because how far the curves fall after about 28 depends on how pairs are weighted.
DIRECTION_ONLY_FROM = 28


def _readme_section() -> str:
    text = README.read_text(encoding="utf-8")
    return text.split("## Age curves, professionals", 1)[1].split("\n## ", 1)[0]


def _check_against_readme(curves: dict, results: list[ac.PredictionResult]) -> list[str]:
    section = _readme_section()
    label = ac.MEASURE_LABELS[MEASURE]
    problems = []
    for position, curve in curves.items():
        m = re.search(rf"^\| {position} \| {label} \| (\S+) \| (.+?) \|$", section, re.M)
        if not m:
            problems.append(f"{position}: no row in the README's curves table")
            continue
        if curve is None:
            if m.group(1) != "none":
                problems.append(f"{position}: no curve here, the README lists {m.group(1)} players")
            continue
        drawn = f"{curve.ages[0]} to {curve.ages[-1] + 1}"
        if (m.group(1), m.group(2)) != (str(curve.players), drawn):
            problems.append(f"{position}: {curve.players} players, ages {drawn}; README {m.group(1)}, {m.group(2)}")
    for r in results:
        if r.measure != MEASURE:
            continue
        m = re.search(rf"^\| {r.position} \| {label} \| (\d+) \| (\d+) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \|", section, re.M)
        mine = (str(r.n), str(r.players), f"{r.mae_curve:.3f}", f"{r.mae_same:.3f}", f"{r.mae_group:.3f}")
        if not m or m.groups() != mine:
            problems.append(f"{r.position} prediction: {mine}; README {m.groups() if m else 'no row'}")
    return problems


def export(records: list[ac.SeasonRecord]) -> dict:
    built = ac.all_curves(records, seed=0)
    curves = {p: built[(p, MEASURE)][0] for p in ac.POSITIONS}
    results, _ = ac.evaluate_prediction(records, seed=0)
    problems = _check_against_readme(curves, results)
    if problems:
        raise SystemExit("refusing to write, the numbers differ from ml/README.md:\n  " + "\n  ".join(problems))
    forecast = {r.position: {"scored": r.n, "maeCurve": round(r.mae_curve, 3), "maeSame": round(r.mae_same, 3),
                             "curveMinusSame": [round(x, 3) for x in r.curve_minus_same]}
                for r in results if r.measure == MEASURE}
    out = {}
    for position, curve in curves.items():
        if curve is None:
            out[position] = None
            continue
        out[position] = {
            "players": curve.players,
            # The curve's points: ages[0] ... ages[-1] + 1, with the 80% band.
            "ages": list(range(curve.ages[0], curve.ages[-1] + 2)),
            "level": [round(x, 3) for x in curve.level],
            "low": [round(x, 3) for x in curve.low],
            "high": [round(x, 3) for x in curve.high],
            "forecast": forecast.get(position),
        }
    return {
        "about": "ml/export_age_curves.py; ml/README.md 'Age curves, professionals'",
        "league": "Premier League",
        # How the app's FootyStats loader names this league's seasons, so the profile knows when a
        # player's own league is the curve's.
        "competitionNames": ["England Premier League"],
        "seasons": "2018/19 to 2024/25",
        "source": "FootyStats",
        "measure": "share of season minutes (minutes over 38 x 90)",
        "band": "80%",
        "directionOnlyFrom": DIRECTION_ONLY_FROM,
        "positions": out,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    records, _ = ac.load_records(args.cache_dir)
    data = export(records)
    args.out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {args.out}: " + ", ".join(
        f"{p} {c['ages'][0]} to {c['ages'][-1]}" if c else f"{p} none" for p, c in data["positions"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

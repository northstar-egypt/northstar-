"""Data for the public scouting map (apps/web/app/map) and the federation's Egypt simulator
(apps/web/app/(app)/simulator): future professionals seen by each plan, governorate by governorate,
for every scout-day budget from 10 to 200.

    python -m ml.scouting_map          # about 10 minutes; writes apps/web/public/story/scouting-map.sample.json

Exactly the scout allocation evaluation (ml/run_scouting_eval.py, ml/README.md "Where scouts
should go"): the same pathway model, calibration, five reported seeds at 8,000 players and 120
academies, and the same plans, only at more budgets and broken down by governorate. The run
checks itself: its future pros seen and its governorates visited at 30, 60 and 120 scout-days must
equal the README's two tables, or it stops without writing.

The map's dots are one seed (DOT_SEED), academy by academy: which academies each plan visits
and how many future professionals each holds. Totals are means over the five seeds (each seed is one synthetic national academy system), to
one decimal, with each seed's own count beside them, so the simulator can say how much a
difference between two plans varies from one simulated country to the next. Synthetic, like everything committed here; named `.sample.json` as the repo's data
rules ask.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

OUT = Path("apps/web/public/story/scouting-map.sample.json")
BUDGETS = tuple(range(10, 201, 10))
# The seed the map draws academy by academy (the first reported seed); the totals are all five.
DOT_SEED = 20260827
# The evaluation's names, and the names the map shows. "Today" is not claimed for any plan.
PLANS = {
    "pathway, every governorate": "NorthStar, every governorate",
    "pathway knapsack": "NorthStar, most pros",
    "spread by population": "Every governorate in turn",
    "nearest first (today)": "Nearest academies first",
    "biggest first": "Biggest academies first",
    "oracle": "Perfect knowledge",
}


COLUMNS = ("nearest first (today)", "biggest first", "spread by population", "pathway knapsack",
           "pathway, every governorate", "oracle")


def _table(section: str) -> dict[tuple[int, str], float]:
    """A README table with a row per budget and a column per plan: {(budget, evaluation plan): value}."""
    out = {}
    for m in re.finditer(r"^\| (\d+) \|(.*)\|$", section, re.M):
        cells = [c.strip().strip("*") for c in m.group(2).split("|")]
        for name, cell in zip(COLUMNS, cells, strict=True):
            out[(int(m.group(1)), name)] = float(cell)
    return out


def readme_tables(text: str) -> tuple[dict[tuple[int, str], float], dict[tuple[int, str], float]]:
    """What ml/README.md publishes: future pros seen summed over the seeds, and the governorates
    visited, mean a seed."""
    section = text.split("## Where scouts should go", 1)[1].split("\n## ", 1)[0]
    seen, visited = section.split("\n### Every governorate first", 1)
    return _table(seen), _table(visited)


def main() -> int:
    import numpy as np
    from sklearn.linear_model import LogisticRegression

    from ml import sport_modules  # noqa: F401  (puts apps/api on the path)
    from app.regions import GOVERNORATES
    from ml.decisions import scouting as sc
    from ml.pathway import model as pm
    from ml.run_scouting_eval import ACADEMIES, CALIBRATION, PLAYERS, REPORTED, TRAIN, _rows

    sys.stdout.reconfigure(encoding="utf-8")
    populations = {g: GOVERNORATES[g].population for g in sc.CAPITALS}
    seen = defaultdict(float)        # (plan, budget, governorate): pros seen, summed over seeds
    visited = defaultdict(float)     # (plan, budget, governorate): academies visited
    totals = defaultdict(int)        # (plan, budget): pros seen, summed over seeds
    by_seed = defaultdict(int)       # (plan, budget, seed): pros seen in that one country
    reached = defaultdict(int)       # (plan, budget): governorates visited, summed over seeds
    calls = defaultdict(int)         # (plan, budget): academies visited, summed over seeds
    pros_in = defaultdict(float)     # governorate: future pros, summed over seeds
    academies_in = {}
    dots: dict = {}                  # the one seed drawn academy by academy
    with tempfile.TemporaryDirectory(prefix="northstar-map-") as tmp:
        tmp = Path(tmp)
        print("training the pathway model ...", file=sys.stderr, flush=True)
        model = pm.fit([_rows(s, tmp) for s in TRAIN])
        scores, ys = [], []
        for s in CALIBRATION:
            rows, key = _rows(s, tmp)
            raw = model.scores(rows)
            scores += [raw[r.player_id] for r in rows]
            ys += [int(key[r.player_id]["reaches_pro"]) for r in rows]
        platt = LogisticRegression().fit(np.array(scores).reshape(-1, 1), np.array(ys))
        for seed in REPORTED:
            print(f"reported seed {seed} ...", file=sys.stderr, flush=True)
            rows, key = _rows(seed, tmp, PLAYERS)
            raw = model.scores(rows)
            ids = [r.player_id for r in rows]
            expected = dict(zip(ids, platt.predict_proba(np.array([raw[i] for i in ids]).reshape(-1, 1))[:, 1]))
            truth = {i: int(key[i]["reaches_pro"]) for i in ids}
            region, members = sc.national_world(ids, populations, ACADEMIES, seed)
            cost = {a: sc.days(region[a]) for a in region}
            academies_in = {g: sum(1 for a in region if region[a] == g) for g in sc.CAPITALS}
            for a, g in region.items():
                pros_in[g] += sum(truth[p] for p in members[a])
            names = sorted(region)
            if seed == DOT_SEED:
                dots = {"seed": seed, "academies": [
                    {"governorate": region[a], "players": len(members[a]), "pros": sum(truth[p] for p in members[a])}
                    for a in names], "visits": {label: {} for label in PLANS.values()}}
            for b in BUDGETS:
                for name, chosen in sc.policies(region, members, cost, expected, truth, populations, b, seed).items():
                    if seed == DOT_SEED:
                        dots["visits"][PLANS[name]][str(b)] = [i for i, a in enumerate(names) if a in chosen]
                    reached[(name, b)] += len({region[a] for a in chosen})
                    calls[(name, b)] += len(chosen)
                    for a in chosen:
                        n = sum(truth[p] for p in members[a])
                        seen[(name, b, region[a])] += n
                        visited[(name, b, region[a])] += 1
                        totals[(name, b)] += n
                        by_seed[(name, b, seed)] += n

    n = len(REPORTED)
    seen_table, visited_table = readme_tables(Path("ml/README.md").read_text(encoding="utf-8"))
    wrong = {("seen", *k): (v, totals[(k[1], k[0])]) for k, v in seen_table.items() if totals[(k[1], k[0])] != v}
    wrong |= {("governorates", *k): (v, round(reached[(k[1], k[0])] / n, 1)) for k, v in visited_table.items()
              if round(reached[(k[1], k[0])] / n, 1) != v}
    if not seen_table or not visited_table or wrong:
        print(f"differs from ml/README.md, nothing written: {wrong or 'a README table is missing'}", file=sys.stderr)
        return 1
    data = {
        "about": "ml/scouting_map.py; ml/README.md 'Where scouts should go'",
        "seeds": list(REPORTED),
        "players": PLAYERS,
        "academies": ACADEMIES,
        "base": sc.BASE,
        "budgets": list(BUDGETS),
        "governorates": {
            g: {"name": GOVERNORATES[g].name, "academies": academies_in[g], "days": sc.days(g),
                "pros": round(pros_in[g] / n, 1), "capital": sc.CAPITALS[g]}
            for g in sorted(sc.CAPITALS)
        },
        "plans": {
            label: {
                str(b): {
                    "seen": round(totals[(name, b)] / n, 1),
                    "seenBySeed": [by_seed[(name, b, s)] for s in REPORTED],
                    "governorates": round(reached[(name, b)] / n, 1),
                    "visits": round(calls[(name, b)] / n, 1),
                    "byGovernorate": {g: [round(seen[(name, b, g)] / n, 1), round(visited[(name, b, g)] / n, 1)]
                                      for g in sorted(sc.CAPITALS) if visited[(name, b, g)]},
                }
                for b in BUDGETS
            }
            for name, label in PLANS.items()
        },
        "dots": dots,
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {OUT}; 30, 60 and 120 scout-days match both tables in ml/README.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""The "next pro" story: one academy boy far from Cairo whose game is shaped like a professional's.

    python -m ml.figure_next_pro      # writes apps/web/public/story/next-pro.sample.json

Data for the public story screen (apps/web/app/next-pro). Synthetic, like everything committed
here, and named `.sample.json` as the repo's data rules ask.

Which boy
---------
Not picked by eye, and not by the answer key. The rule: in the default dataset (seed 20260827,
a reported seed, never used for tuning) and its synthetic professional league, take every
outfield professional's closest academy match (ml/next_pro.py, exactly as the profile's "Find the
next ..." card and ml/next_pro_eval.py compute it). Keep matches who are boys aged 13 to 15 at an
academy (an invented name, never one of the real club names the demo league borrows) outside
Greater Cairo and Alexandria, and whose reasons for the match ("alike in ...") are all things the
professional does better than others in his position. Of those, the pair with the highest match;
ties by id. Whether he reaches the professional game in the generator's answer key is read only
afterwards, and shown either way.

The strengths condition was added after a first run, and the record says so. Without it the rule
picked a 93% match whose likeness was "fewer shots, fewer shots on target, fewer tackles": a style
match counts being weak in the same places as alike. True, but not what "plays like a pro" means
to a reader, so the rule was changed on that principle before any other pair was looked at. The
answer key was not read to make the change.

The professional is synthetic and has no name in the evaluation league; he is given one from the
generator's own name list, and no club, so no real club is attached to an invented player.

What the screen may say
-----------------------
A style match says two games are shaped alike, not that the boy will reach that level. The
screen carries the measured stability of the lists (`next_pro_eval`, five seeds) next to the
example, as the late-bloomer story carries the backtest's rates.
"""

from __future__ import annotations

import json
import math
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

from ml import next_pro as N

SEED = 20260827
PATTERN_SEEDS = (101, 202, 303, 404, 505)
REFERENCE = date(2026, 7, 1)
OUT = Path("apps/web/public/story/next-pro.sample.json")
AGES = (13.0, 16.0)
# Offset for the professional's invented name: its own stream, never the generator's.
_NAME_OFFSET = 50021


def _age(dob: str, on: date) -> float:
    return (on - date.fromisoformat(dob)).days / 365.25


def _per90(key: str, value: float) -> float:
    """Undo `N.rates`' log for a per-90 statistic; shares are already plain."""
    return math.exp(value) - N._LOG_FLOOR if key in N.PER_90 else value


def _percentile(value: float, values: list[float]) -> int:
    """Share of the peer group this value is above, ties counted half."""
    below = sum(v < value for v in values) + 0.5 * sum(v == value for v in values)
    return round(100 * below / len(values))


def _readme_pattern() -> dict[int, tuple]:
    """The published stability table (ml/README.md, "Find the next pro"), by seed."""
    text = Path("ml/README.md").read_text(encoding="utf-8")
    section = text.split("## Find the next pro", 1)[1].split("\n#", 1)[0]
    rows = re.findall(r"^\s+(\d+)\s+(\d+)\s+([\d.]+)%\s+([\d.]+)%\s*$", section, re.M)
    return {int(a): (int(a), int(b), float(c), float(d)) for a, b, c, d in rows}


def main() -> int:
    from data.pipelines.synthetic import pro_league
    from data.pipelines.synthetic.rng import Rng
    from ml import sport_modules  # noqa: F401  (puts apps/api on the path)
    from app.regions import GOVERNORATES
    from ml.decisions.scouting import GREATER_CAIRO_AND_ALEX
    from ml.next_pro_eval import evaluate, pro_pool, youth_pool
    from ml.run_backtest import _generate

    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="northstar-nextpro-") as tmp:
        tmp = Path(tmp)
        _generate(SEED, tmp, attrition=False, players=None)
        youth = youth_pool(tmp)
        tables = {n: json.loads((tmp / f"{n}.json").read_text(encoding="utf-8"))
                  for n in ("players", "organizations", "affiliations", "ground_truth")}
    people = {p["id"]: p for p in tables["players"]}
    orgs = {o["id"]: o for o in tables["organizations"]}
    academy = {a["player_id"]: orgs[a["organization_id"]] for a in tables["affiliations"]
               if a.get("end_date") is None and a["organization_id"] in orgs}
    answer = tables["ground_truth"]["pathway"]["players"]

    clubs, squads = pro_league.synthetic_inputs(SEED, REFERENCE)
    league = pro_league.build_league(SEED, clubs, squads, REFERENCE)
    pros = pro_pool(league, squads)
    dob = {str(p.id): p.date_of_birth for p in squads}

    def eligible(pid: str) -> bool:
        p, org = people.get(pid), academy.get(pid)
        return (p is not None and org is not None and p["sex"] == "male" and org["type"] == "academy"
                and org.get("region") and org["region"] not in GREATER_CAIRO_AND_ALEX
                and AGES[0] <= _age(p["date_of_birth"], REFERENCE) < AGES[1])

    pairs = []
    for pro in pros:
        top = N.matches(pro, pros, youth, shown=1)
        if not top or not eligible(top[0].player_id):
            continue
        pz = N.pro_profile(pro, pros)
        if top[0].alike and all(pz[k] > 0 for k in top[0].alike):
            pairs.append((top[0].percent, pro.player_id, top[0]))
    if not pairs:
        print("no pair fits the rule", file=sys.stderr)
        return 1
    percent, pro_id, match = max(pairs, key=lambda t: (t[0], t[1]))
    pro = next(p for p in pros if p.player_id == pro_id)
    boy = people[match.player_id]
    fam = N.family(pro.position)
    group = [y for y in youth if N.family(y.position) == fam]
    me = next(y for y in group if y.player_id == match.player_id)
    yz = N.youth_z(group)[me.player_id]
    pz = N.pro_profile(pro, pros)
    # His peers: boys of his age year, or every age when his year is too small (N.youth_peers).
    marked = N.youth_peers(group)
    peer_key = next(p.peers for p in marked if p.player_id == me.player_id)
    peers = [y for y in marked if y.peers == peer_key]
    ranked = N.matches(pro, pros, youth, shown=len(group))
    # Every statistic both sides have (not height), the ones that count most for the position first.
    keys = [k for k in pz if k in yz and k not in N.BODY]
    keys.sort(key=lambda k: (-N._weight(fam, k), k))
    name = Rng(SEED + _NAME_OFFSET).faker.eg_full_name("male")
    org = academy[me.player_id]

    print("measuring how stable the lists are ...", file=sys.stderr, flush=True)
    pattern = [evaluate(s) for s in PATTERN_SEEDS]

    published = _readme_pattern()
    for r in pattern:
        row = (r["seed"], r["pros"], round(100 * r["overlap"], 1), round(100 * r["chance"], 1))
        if published.get(r["seed"]) != row:
            print(f"refusing to write: seed {r['seed']} gives {row}, ml/README.md says "
                  f"{published.get(r['seed'])}", file=sys.stderr)
            return 1

    data = {
        "about": "ml/figure_next_pro.py; ml/README.md 'Find the next pro'",
        "seed": SEED,
        "boy": {
            "name": boy["full_name"],
            "age": round(_age(boy["date_of_birth"], REFERENCE), 1),
            "position": boy["position"],
            "academy": org["name"],
            "governorate": GOVERNORATES[org["region"]].name,
            "governorateAr": GOVERNORATES[org["region"]].name_ar,
            "peers": len(peers),
            "peersAllAges": peer_key[1] == "any age",
            "reachesProInAnswerKey": bool(answer.get(me.player_id, {}).get("reaches_pro")),
        },
        "pro": {
            "name": name,
            "position": pro.position,
            "age": round(_age(dob[pro.player_id].isoformat(), REFERENCE), 1),
            "family": N.FAMILY_LABEL.get(fam, fam),
        },
        "match": {
            "percent": percent,
            "rank": 1,
            "compared": len(group),
            "runnersUp": [m.percent for m in ranked[1:6]],
            "alike": [N.reason(k, pz[k]) for k in match.alike],
            "alikeKeys": list(match.alike),
            "differs": N.reason(match.differs, yz[match.differs]) if match.differs else None,
        },
        "style": [
            {"key": k, "label": N.LABELS.get(k, k), "pro": round(pz[k], 2), "boy": round(yz[k], 2),
             "boy90": round(_per90(k, me.raw[k]), 2), "share": k in N.SHARES,
             "boyPercentile": _percentile(me.raw[k], [p.raw[k] for p in peers if k in p.raw])}
            for k in keys
        ],
        "pattern": [{"seed": r["seed"], "pros": r["pros"], "overlap": round(r["overlap"], 3),
                     "chance": round(r["chance"], 3)} for r in pattern],
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT}: {boy['full_name']} ({data['boy']['governorate']}), {percent}% like a {pro.position}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

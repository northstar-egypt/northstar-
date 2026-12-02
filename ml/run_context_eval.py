"""Grade team strength and club context on real Premier League data (ml/pro/team_strength.py).

    python -m ml.run_context_eval --cache-dir D:/northstar-data/footystats

Real data with real outcomes, no simulation. The FootyStats cache stays outside the repo.

A. Do the ratings know how strong teams are? For each of the 7 seasons, ratings fitted on the
   first half of the season's matches predict the second half's results. Scored by log loss
   (lower is better), Brier score and accuracy, against the first half's base rates (home win,
   draw, away win) and against the bookmakers' closing odds, the best public forecast there is.

B. Does club strength help predict a player who changes club? Players who moved between two
   Premier League clubs from one season to the next, outfield, 900+ minutes in both seasons at a
   single club. Predicted: next season's non-penalty goals plus assists per 90. Methods, all
   fixed before the first run and fitted on the first three season pairs only, then scored once
   on the last three:
   - last season's rate, as it is;
   - shrunk towards the position group's average (a weight fitted on every player who stayed or
     moved in the training pairs);
   - shrunk, then scaled by the change in club attack rating, exp(beta * (new - old)), beta
     fitted on the training movers. A promoted club, with no rating from the season before,
     takes the average of the teams that went down.
"""

from __future__ import annotations

import argparse
import math
import random
import statistics as st
import sys
import warnings
from pathlib import Path

EPL = (1625, 2012, 4759, 6135, 7704, 9660, 12325)
TRAIN_PAIRS = 3
MIN_MINUTES = 900


def _seasons(cache_dir: Path) -> dict:
    from data.pipelines.footystats.load import cached_seasons

    by_id = {}
    for s in cached_seasons(cache_dir, list(EPL)):
        by_id[int(s["season_id"])] = s
    return by_id


def part_a(seasons: dict) -> list[dict]:
    from ml.pro import team_strength as ts

    rows = []
    for sid in EPL:
        ms = ts.completed(seasons[sid]["matches"])
        half = len(ms) // 2
        train, test = ms[:half], ms[half:]
        r_xg, r_goals = ts.fit(train, "xg"), ts.fit(train, "goals")
        counts = [0, 0, 0]
        for m in train:
            counts[ts.result(m)] += 1
        base = tuple(c / len(train) for c in counts)
        for m in test:
            book = ts.bookmaker(m)
            if book is None:
                continue
            rows.append({
                "season": seasons[sid]["label"], "y": ts.result(m),
                "base rates": base,
                "ratings on goals": ts.outcome(*r_goals.expected(m["homeID"], m["awayID"])),
                "ratings on xG": ts.outcome(*r_xg.expected(m["homeID"], m["awayID"])),
                "bookmakers": book,
            })
    return rows


def _scores(rows: list[dict], name: str) -> dict:
    ll = st.fmean(-math.log(max(1e-9, r[name][r["y"]])) for r in rows)
    brier = st.fmean(sum((r[name][k] - (k == r["y"])) ** 2 for k in range(3)) for r in rows)
    acc = st.fmean(max(range(3), key=lambda k: r[name][k]) == r["y"] for r in rows)
    return {"log loss": ll, "brier": brier, "accuracy": acc}


def _interval(rows, f, reps=2000, seed=0):
    rng = random.Random(seed)
    vals = sorted(f([rng.choice(rows) for _ in rows]) for _ in range(reps))
    return vals[int(0.025 * reps)], vals[int(0.975 * reps) - 1]


def _spearman(a: list[float], b: list[float]) -> float:
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v)
        for pos, i in enumerate(order):
            r[i] = pos
        return r
    return st.correlation(ranks(a), ranks(b))


def _rate(p: dict) -> float | None:
    mins = p.get("minutes_played_overall") or 0
    pens = p.get("penalty_goals")
    goals, assists = p.get("goals_overall"), p.get("assists_overall")
    if mins < MIN_MINUTES or pens is None or pens < 0 or goals is None or goals < 0 or assists is None or assists < 0:
        return None
    return (goals - pens + assists) * 90 / mins


def _single_club(p: dict) -> int | None:
    if (p.get("club_team_2_id") or -1) > 0:
        return None
    return p.get("club_team_id") or None


def part_b(seasons: dict) -> tuple[list[dict], dict]:
    from ml.pro import team_strength as ts

    ratings = {sid: ts.fit(ts.completed(seasons[sid]["matches"]), "xg") for sid in EPL}
    pairs = []
    for i in range(len(EPL) - 1):
        s, nxt = EPL[i], EPL[i + 1]
        now = {p["id"]: p for p in seasons[s]["players"]}
        later = {p["id"]: p for p in seasons[nxt]["players"]}
        teams_now = set(ratings[s].attack)
        teams_next = {m["homeID"] for m in seasons[nxt]["matches"]}
        relegated = [t for t in teams_now if t not in teams_next]
        promoted_attack = st.fmean(ratings[s].attack[t] for t in relegated) if relegated else 0.0
        group_rates = {}
        for p in now.values():
            r = _rate(p)
            if r is not None and _single_club(p) and p.get("position") != "Goalkeeper":
                group_rates.setdefault(p.get("position"), []).append(r)
        group_mean = {g: st.fmean(v) for g, v in group_rates.items()}
        for pid, p in now.items():
            q = later.get(pid)
            if q is None or p.get("position") == "Goalkeeper":
                continue
            a, b = _single_club(p), _single_club(q)
            ra, rb = _rate(p), _rate(q)
            if not a or not b or ra is None or rb is None or p.get("position") not in group_mean:
                continue
            new_attack = ratings[s].attack.get(b, promoted_attack)
            pairs.append({
                "pair": i, "moved": a != b, "rate": ra, "next": rb, "group_mean": group_mean[p["position"]],
                "club_change": new_attack - ratings[s].attack[a], "promoted": b not in teams_now,
            })
    train = [r for r in pairs if r["pair"] < TRAIN_PAIRS]
    # Shrink weight k: least squares of (next - mean) on (rate - mean), all training players.
    num = sum((r["rate"] - r["group_mean"]) * (r["next"] - r["group_mean"]) for r in train)
    den = sum((r["rate"] - r["group_mean"]) ** 2 for r in train)
    k = num / den
    movers_train = [r for r in train if r["moved"]]

    def shrunk(r):
        return r["group_mean"] + k * (r["rate"] - r["group_mean"])

    def mae(rs, beta):
        return st.fmean(abs(shrunk(r) * math.exp(beta * r["club_change"]) - r["next"]) for r in rs)

    beta = min((b / 20 for b in range(0, 41)), key=lambda b: mae(movers_train, b))
    for r in pairs:
        r["last season"] = r["rate"]
        r["shrunk"] = shrunk(r)
        r["shrunk + club"] = shrunk(r) * math.exp(beta * r["club_change"])
    return pairs, {"k": k, "beta": beta, "train movers": len(movers_train)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache-dir", type=Path, default=Path("D:/northstar-data/footystats"))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    warnings.filterwarnings("ignore", message="Unknown solver options")
    seasons = _seasons(args.cache_dir)
    missing = [s for s in EPL if s not in seasons]
    if missing:
        print(f"Premier League seasons not in the cache: {missing}. Run the FootyStats fetch first.")
        return 1

    rows = part_a(seasons)
    names = ("base rates", "ratings on goals", "ratings on xG", "bookmakers")
    print(f"A. Second-half results predicted from first-half ratings, {len(rows)} matches, 7 Premier League seasons")
    print(f"  {'method':<20}{'log loss':>10}{'brier':>8}{'accuracy':>10}")
    for n in names:
        s = _scores(rows, n)
        print(f"  {n:<20}{s['log loss']:>10.3f}{s['brier']:>8.3f}{s['accuracy']:>10.1%}")
    for a, b in (("ratings on xG", "base rates"), ("ratings on xG", "ratings on goals"), ("ratings on xG", "bookmakers")):
        lo, hi = _interval(rows, lambda rs, a=a, b=b: _scores(rs, a)["log loss"] - _scores(rs, b)["log loss"])
        print(f"  log loss, {a} minus {b}: {lo:+.3f} to {hi:+.3f} (95%, resampling matches)")

    # The app rates from season totals (season_strength); check it ranks teams as the match model does.
    from ml.pro import team_strength as ts
    rhos = []
    for sid in EPL:
        ms = ts.completed(seasons[sid]["matches"])
        full = ts.fit(ms)
        totals = {}
        for m in ms:
            for me, them, club in (("a", "b", m["homeID"]), ("b", "a", m["awayID"])):
                t = totals.setdefault(club, {"matches": 0, "xg_for": 0.0, "xg_against": 0.0})
                t["matches"] += 1
                t["xg_for"] += m[f"team_{me}_xg"]
                t["xg_against"] += m[f"team_{them}_xg"]
        simple = ts.season_strength(totals)
        clubs = sorted(simple)
        rhos.append(_spearman([full.strength(c) for c in clubs], [simple[c]["strength"] for c in clubs]))
    print(f"  season totals against the match model, rank correlation per season: "
          f"{min(rhos):.3f} to {max(rhos):.3f}")

    pairs, fitted = part_b(seasons)
    test = [r for r in pairs if r["pair"] >= TRAIN_PAIRS]
    movers = [r for r in test if r["moved"]]
    print("\nB. Next season's non-penalty goals + assists per 90, players who changed Premier League club")
    print(f"  fitted on the first {TRAIN_PAIRS} season pairs ({fitted['train movers']} movers): "
          f"shrink weight {fitted['k']:.2f}, club beta {fitted['beta']:.2f}")
    print(f"  scored on the last {len(EPL) - 1 - TRAIN_PAIRS} pairs: {len(movers)} movers "
          f"({sum(r['promoted'] for r in movers)} to a promoted club), {len(test) - len(movers)} stayers")
    for group, rs in (("movers", movers), ("stayers", [r for r in test if not r["moved"]])):
        print(f"  {group}:")
        for n in ("last season", "shrunk", "shrunk + club"):
            print(f"    {n:<16} mean absolute error {st.fmean(abs(r[n] - r['next']) for r in rs):.3f}")
    for a, b in (("shrunk + club", "shrunk"), ("shrunk", "last season")):
        lo, hi = _interval(movers, lambda rs, a=a, b=b: st.fmean(abs(r[a] - r["next"]) - abs(r[b] - r["next"]) for r in rs))
        print(f"  movers, error of {a} minus {b}: {lo:+.3f} to {hi:+.3f} (95%, resampling players)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

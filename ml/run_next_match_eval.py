"""Grade the next match's chances on a real season, each match forecast from the days before it.

    python -m ml.run_next_match_eval --league D:/northstar-data/egypt/league.json

`league.json` is what data/pipelines/egypt/fetch.py writes. It stays outside the repository.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from ml.pro.next_match import PastSeason, Result, walk_forward


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--league", required=True, type=Path)
    league = json.loads(parser.parse_args().league.read_text(encoding="utf-8"))
    results = [Result(date.fromisoformat(m["date"]), m["home"], m["away"], m["home_goals"], m["away_goals"])
               for m in league["matches"]]
    last = max(league["past"])
    past = {k: PastSeason(r["wins"] + r["draws"] + r["losses"], r["goals_for"], r["goals_against"])
            for k, r in league["past"][last].items()}
    for name, start in (("with last season's table", past), ("this season only", {})):
        g = walk_forward(results, start)
        print(f"{name}: {g['matches']} matches to {max(r.day for r in results)}")
        print(f"  right result {g['right']:.1%}, always the home side {g['always_home']:.1%}")
        print(f"  log loss {g['log_loss']:.3f}, even thirds {g['log_loss_even']:.3f}, the league's usual shares "
              f"{g['log_loss_usual']:.3f}; gain over thirds {g['gain_over_even']:.3f} +- {g['gain_error']:.3f}")


if __name__ == "__main__":
    main()

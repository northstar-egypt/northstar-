"""Download the real Egyptian Premier League from free public pages into one local file.

    python -m data.pipelines.egypt.fetch --out-dir D:/northstar-data/egypt --contact you@example.org
    python -m data.pipelines.egypt.fetch --out-dir D:/northstar-data/egypt     # rebuild, no network

About 2 MB and two minutes. The first form saves the sources' answers untouched in `raw.json`; both
write `league.json` from it: this season's matches, next fixtures, squads and top scorers, and the
last seasons' tables. It stops, and writes no league, when the matches do not rebuild the published
table. The files name real people, so the folder must be outside the repository.

Wikipedia refuses automated clients that do not say how to reach their owner
(https://w.wiki/4wJS), so whoever downloads gives a contact of their own. It goes to Wikipedia and
Wikidata only, and is not saved.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from data.pipelines.egypt import sources

if TYPE_CHECKING:
    import httpx

REPO = Path(__file__).resolve().parents[3]
WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
WIKIDATA = "https://query.wikidata.org/sparql"
# The site's published key for free use.
SPORTSDB = "https://www.thesportsdb.com/api/v1/json/123/eventsround.php"
LEAGUE_ID = 4829
# TheSportsDB asks for at most 30 calls a minute and stops answering well before that.
PAUSE = 7.0
PAST_SEASONS = 3
FIXTURE_ROUNDS = 2


def _pages(http: httpx.Client, titles: list[str]) -> dict[str, str]:
    """Each title's text, by the title asked for."""
    out = {}
    for i in range(0, len(titles), 40):
        part = titles[i:i + 40]
        query = http.get(WIKIPEDIA, params={
            "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "redirects": 1,
            "titles": "|".join(part), "format": "json", "formatversion": 2}).raise_for_status().json()["query"]
        text = {p["title"]: p["revisions"][0]["slots"]["main"]["content"] for p in query["pages"] if "revisions" in p}
        out |= {t: text[a] for t in part if (a := _final(query, t)) in text}
        time.sleep(1)
    return out


def _final(query: dict, title: str) -> str:
    for step in ("normalized", "redirects"):
        title = {r["from"]: r["to"] for r in query.get(step, [])}.get(title, title)
    return title


def _people(http: httpx.Client, pages: list[str]) -> dict[str, dict]:
    """Wikidata's id and birthday (when its statements agree on the day) for the players with a page."""
    items = {}
    for i in range(0, len(pages), 50):
        part = pages[i:i + 50]
        query = http.get(WIKIPEDIA, params={
            "action": "query", "prop": "pageprops", "ppprop": "wikibase_item", "redirects": 1,
            "titles": "|".join(part), "format": "json", "formatversion": 2}).raise_for_status().json()["query"]
        found = {p["title"]: p.get("pageprops", {}).get("wikibase_item") for p in query["pages"]}
        items |= {t: q for t in part if (q := found.get(_final(query, t)))}
        time.sleep(1)
    said: dict[str, set[str]] = {}
    ids = sorted(set(items.values()))
    for i in range(0, len(ids), 120):
        rows = http.get(WIKIDATA, params={"format": "json", "query": (
            "SELECT ?p ?born ?precision WHERE { VALUES ?p {" + " ".join(f"wd:{q}" for q in ids[i:i + 120]) + "} "
            "?p wdt:P31 wd:Q5; wdt:P106 wd:Q937857. OPTIONAL { ?p p:P569/psv:P569 "
            "[wikibase:timeValue ?born; wikibase:timePrecision ?precision] } }")}).raise_for_status().json()
        for b in rows["results"]["bindings"]:
            q = b["p"]["value"].rsplit("/", 1)[1]
            exact = int(b.get("precision", {}).get("value", 0)) >= 11
            said.setdefault(q, set())
            if exact:
                said[q].add(b["born"]["value"][:10])
        time.sleep(2)
    return {t: {"wikidata": q, "born": sources.birthday(said[q])} for t, q in items.items() if q in said}


def _rounds(http: httpx.Client, label: str) -> list[dict]:
    """Every played round, and the next ones."""
    out, coming, number = [], 0, 1
    while coming < FIXTURE_ROUNDS:
        answer = http.get(SPORTSDB, params={"id": LEAGUE_ID, "r": number, "s": label})
        if answer.status_code == 429 or answer.text.startswith("error code"):
            raise SystemExit("TheSportsDB asked for a pause. Try again in five minutes.")
        page = answer.raise_for_status().json()
        if not page.get("events"):
            break
        out.append(page)
        coming += any(e.get("intHomeScore") is None for e in page["events"])
        number += 1
        time.sleep(PAUSE)
    return out


def _titles(first: int) -> dict[int, str]:
    return {y: f"{y}–{str(y + 1)[-2:]} Egyptian Premier League" for y in range(first - PAST_SEASONS, first + 1)}


def download(contact: str, today: date) -> dict:
    """The sources' answers as they came."""
    import httpx  # apps/api/requirements-dev.txt; rebuilding from raw.json does not need it

    first = today.year if today.month >= 7 else today.year - 1
    titles = _titles(first)
    with httpx.Client(headers={"User-Agent": f"egypt-league-research/1.0 ({contact})"}, timeout=60) as http:
        pages = _pages(http, list(titles.values()))
        clubs = [sources.BY_KEY[k].page for k in sources.table(pages[titles[first]])]
        pages |= _pages(http, clubs)
        people = _people(http, sorted({p["page"] for c in clubs for p in sources.squad(pages.get(c, "")) if p["page"]}))
    with httpx.Client(timeout=60) as http:
        rounds = _rounds(http, f"{first}-{first + 1}")
    return {"collected": today.isoformat(), "first": first, "pages": pages, "people": people, "rounds": rounds}


def build(raw: dict) -> dict:
    """The league from the saved answers, or a stop when the sources disagree."""
    first, pages, people, titles = raw["first"], raw["pages"], raw["people"], _titles(raw["first"])
    published = sources.table(pages[titles[first]])
    played, coming = sources.matches(raw["rounds"])
    wrong = sources.disagreements(sources.season(played), published)
    if wrong:
        raise SystemExit("The two sources disagree, so no league was written:\n  " + "\n  ".join(wrong))

    squads = {k: sources.squad(pages.get(sources.BY_KEY[k].page, "")) for k in published}
    for players in squads.values():
        for p in players:
            p.update(people.get(p["page"], {"wikidata": None, "born": None}))
    return {
        "collected": raw["collected"], "season": f"{first}/{str(first + 1)[-2:]}",
        "matches": played, "fixtures": coming, "squads": squads, "scorers": sources.scorers(pages[titles[first]]),
        "past": {f"{y}/{str(y + 1)[-2:]}": sources.table(pages[titles[y]]) for y in range(first - PAST_SEASONS, first)},
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--contact", help="your e-mail or web page, sent to Wikipedia; without it nothing is downloaded")
    args = parser.parse_args(argv)
    if args.out_dir.resolve().is_relative_to(REPO):
        parser.error("--out-dir is inside the repository: real people's data never goes there")
    saved = args.out_dir / "raw.json"
    if args.contact:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(download(args.contact, date.today()), ensure_ascii=False), encoding="utf-8")
    elif not saved.exists():
        parser.error(f"{saved} is not there yet: give --contact to download it")
    league = build(json.loads(saved.read_text(encoding="utf-8")))
    (args.out_dir / "league.json").write_text(json.dumps(league, ensure_ascii=False, indent=1), encoding="utf-8")
    empty = [k for k, s in league["squads"].items() if not s]
    print(f"{league['season']}: {len(league['matches'])} matches agree with the table, {len(league['fixtures'])} to come, "
          f"{sum(map(len, league['squads'].values()))} players, {len(league['scorers'])} top scorers")
    if empty:
        print(f"no squad listed for: {', '.join(empty)}")


if __name__ == "__main__":
    main()

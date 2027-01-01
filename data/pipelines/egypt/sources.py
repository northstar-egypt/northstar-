"""The real Egyptian Premier League from free public pages: pure parsing and checking, no network
and no database. fetch.py downloads the pages, load.py writes the result.

Two sources that do not copy each other, so each checks the other:
- Wikipedia (CC BY-SA 4.0): league tables, senior squads, top scorers;
- TheSportsDB (public free key): this season's matches and fixtures.

Nothing is filled in. No free source publishes a player's minutes, assists or defending in this
league, so those are simply absent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

ADULT = 18


@dataclass(frozen=True)
class Club:
    key: str
    # The platform's name for the club (data/pipelines/synthetic/reference.py uses the same ones).
    name: str
    region: str
    # Its squad page on Wikipedia, and every other spelling the sources use.
    page: str
    aliases: tuple[str, ...] = ()


CLUBS = [
    Club("ahly", "الأهلي", "EG-C", "Al Ahly SC", ("Al Ahly",)),
    Club("zamalek", "الزمالك", "EG-GZ", "Zamalek SC", ("Zamalek",)),
    Club("pyramids", "بيراميدز", "EG-C", "Pyramids FC", ("Pyramids",)),
    Club("masry", "المصري", "EG-PTS", "Al Masry SC", ("Al Masry",)),
    Club("ismaily", "الإسماعيلي", "EG-IS", "Ismaily SC", ("Ismaily",)),
    Club("smouha", "سموحة", "EG-ALX", "Smouha SC", ("Smouha",)),
    Club("enppi", "إنبي", "EG-C", "ENPPI SC", ("ENPPI", "El Sharkia Enppi")),
    Club("mokawloon", "المقاولون العرب", "EG-C", "Al Mokawloon Al Arab SC",
         ("Al Mokawloon Al Arab", "Al-Mokawloon al-Arab", "Al Mokawloon")),
    Club("geish", "طلائع الجيش", "EG-C", "Tala'ea El Gaish SC", ("Tala'ea El Gaish",)),
    Club("ceramica", "سيراميكا", "EG-GZ", "Ceramica Cleopatra FC", ("Ceramica Cleopatra",)),
    Club("nbe", "البنك الأهلي", "EG-C", "National Bank of Egypt SC", ("National Bank of Egypt",)),
    Club("pharco", "فاركو", "EG-ALX", "Pharco FC", ("Pharco",)),
    Club("ghazl", "غزل المحلة", "EG-GH", "Ghazl El Mahalla SC", ("Ghazl El Mahalla",)),
    Club("ittihad", "الاتحاد السكندري", "EG-ALX", "Al Ittihad Alexandria Club",
         ("Al Ittihad", "Al Ittihad Alexandria")),
    Club("baladeyet", "بلدية المحلة", "EG-GH", "Baladiyat El Mahalla SC",
         ("Baladiyat El Mahalla", "Baladeyet El Mahalla")),
    Club("gouna", "الجونة", "EG-BA", "El Gouna FC", ("El Gouna",)),
    Club("zed", "زد", "EG-GZ", "ZED FC", ("ZED",)),
    Club("modern", "مودرن سبورت", "EG-C", "Modern Sport FC", ("Modern Sport", "Modern Future")),
    Club("petrojet", "بتروجت", "EG-SUZ", "Petrojet SC", ("Petrojet", "Montakhab El Suez Petrojet")),
    Club("haras", "حرس الحدود", "EG-ALX", "Haras El Hodoud SC", ("Haras El Hodoud",)),
    Club("degla", "وادي دجلة", "EG-C", "Wadi Degla SC", ("Wadi Degla",)),
    Club("qanah", "القناة", "EG-IS", "El Qanah FC", ("El Qanah",)),
    Club("abouqir", "أبو قير للأسمدة", "EG-ALX", "Abou Qir Fertilizers SC", ("Abou Qir", "Abou Qir Fertilizers")),
    Club("asyut", "بترول أسيوط", "EG-AST", "Asyut Petroleum SC", ("Asyut Petroleum",)),
    Club("kahrabaa", "كهرباء الإسماعيلية", "EG-IS", "Kahrabaa Ismailia SC", ("Kahrabaa Ismailia",)),
    Club("dakhleya", "الداخلية", "EG-C", "El Dakhleya SC", ("El Dakhleya", "Dakhleya")),
]
BY_KEY = {c.key: c for c in CLUBS}
_BY_NAME = {n.casefold(): c.key for c in CLUBS for n in (c.page, *c.aliases)}

GROUPS = {"GK": "goalkeeper", "DF": "defender", "MF": "midfielder", "FW": "forward"}
_LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")


class SourceError(Exception):
    """A page says something that cannot be used as it is."""


def club_key(name: str) -> str:
    key = _BY_NAME.get(name.strip().replace("’", "'").casefold())
    if key is None:
        raise SourceError(f"unknown club: {name!r}")
    return key


def _plain(wikitext: str) -> str:
    return re.sub(r"<!--.*?-->", "", wikitext, flags=re.S)


# ---------------------------------------------------------------------------
# Wikipedia
# ---------------------------------------------------------------------------


def table(wikitext: str) -> dict[str, dict]:
    """The first phase's league table: every club's wins, draws, losses and goals."""
    text = _plain(wikitext)
    start = re.search(r"#invoke:\s*sports table", text, re.I)
    if start is None:
        raise SourceError("no league table on the page")
    end = re.search(r"#invoke:\s*sports (?:table|results)", text[start.end():], re.I)
    block = text[start.end():start.end() + end.start()] if end else text[start.end():]

    def numbers(field: str) -> dict[str, int]:
        return {k: int(v) for k, v in re.findall(rf"\|\s*{field}_(\w+)\s*=\s*(\d+)", block)}

    names = {}
    for code, value in re.findall(r"\|\s*name_(\w+)\s*=\s*([^\n]*)", block):
        link = _LINK.search(value)
        names[code] = club_key(link[1] if link and link[1].casefold() in _BY_NAME else (link[2] or link[1]) if link else value)
    fields = {f: numbers(p) for f, p in (("wins", "win"), ("draws", "draw"), ("losses", "loss"),
                                         ("goals_for", "gf"), ("goals_against", "ga"))}
    out = {names[c]: {f: fields[f][c] for f in fields} for c in fields["wins"]}
    if sum(r["goals_for"] for r in out.values()) != sum(r["goals_against"] for r in out.values()):
        raise SourceError("the table's goals for and against do not add up")
    return out


def squad(wikitext: str) -> list[dict]:
    """The senior squad: the listed section with most players, never a youth, reserve or loan one."""
    text = _plain(wikitext)
    parts = re.split(r"(?m)^(=+[^=\n].*?=+)\s*$", text)
    best: list[dict] = []
    for heading, body in zip(["", *parts[1::2]], [parts[0], *parts[2::2]]):
        if re.search(r"loan|youth|reserve|former|notable|academy|under", heading, re.I):
            continue
        rows = []
        for m in re.finditer(r"\{\{\s*(?:fs player|football squad player)\s*\|((?:[^{}]|\{\{[^{}]*\}\})*)\}\}", body, re.I):
            fields = {k.strip().lower(): v.strip() for k, v in
                      re.findall(r"([a-zA-Z]+)\s*=\s*((?:\[\[[^\]]*\]\]|\{\{[^{}]*\}\}|[^|])*)", m[1])}
            link = _LINK.search(fields.get("name", ""))
            name = (link[2] or link[1]) if link else fields.get("name", "")
            if not name or fields.get("pos") not in GROUPS:
                continue
            shirt = fields.get("no", "")
            rows.append({"name": name, "page": link[1] if link else None, "group": GROUPS[fields["pos"]],
                         "shirt": int(shirt) if shirt.isdigit() else None, "nation": fields.get("nat") or None})
        if len(rows) > len(best):
            best = rows
    return best


def scorers(wikitext: str) -> list[dict]:
    """The top scorers list: player, club and goals. A club or goals cell can span several rows."""
    text = _plain(wikitext)
    start = re.search(r"(?m)^=+\s*Top scorers\s*=+", text, re.I)
    if start is None:
        return []
    body = text[start.end():]
    body = body[:body.index("|}")] if "|}" in body else body
    out, goals, left = [], None, 0
    for row in body.split("|-")[1:]:
        cells = [c for c in re.findall(r"(?m)^\|(.*)$", row)]
        links = [c for c in cells if _LINK.search(c)]
        if len(links) < 2:
            continue
        last = cells[-1]
        span = re.match(r"\s*rowspan=\"?(\d+)\"?\s*\|\s*(\d+)\s*$", last)
        if span:
            goals, left = int(span[2]), int(span[1])
        elif re.match(r"\s*\d+\s*$", last):
            goals, left = int(last), 1
        if not left:
            raise SourceError("a top scorer's goals could not be read")
        left -= 1
        player, club = _LINK.search(links[0]), _LINK.search(links[1])
        out.append({"page": player[1], "name": player[2] or player[1], "club": club_key(club[2] or club[1]), "goals": goals})
    return out


# ---------------------------------------------------------------------------
# TheSportsDB
# ---------------------------------------------------------------------------


def matches(rounds: list[dict]) -> tuple[list[dict], list[dict]]:
    """(played, still to play), in date order."""
    played, coming = {}, {}
    for page in rounds:
        for e in page.get("events") or []:
            row = {"id": e["idEvent"], "date": e["dateEvent"], "round": int(e["intRound"]),
                   "home": club_key(e["strHomeTeam"]), "away": club_key(e["strAwayTeam"])}
            if e.get("intHomeScore") is None or e.get("intAwayScore") is None:
                coming[row["id"]] = row
            else:
                played[row["id"]] = row | {"home_goals": int(e["intHomeScore"]), "away_goals": int(e["intAwayScore"])}

    def order(rows: dict) -> list[dict]:
        return sorted(rows.values(), key=lambda r: (r["date"], r["id"]))

    return order(played), order(coming)


def season(played: list[dict]) -> dict[str, dict]:
    """Each club's season from its matches, as `football.team_results.v1`."""
    out: dict[str, dict] = {}
    for m in played:
        for club, scored, conceded, where in ((m["home"], m["home_goals"], m["away_goals"], "home"),
                                              (m["away"], m["away_goals"], m["home_goals"], "away")):
            row = out.setdefault(club, dict.fromkeys(
                ("matches", "wins", "draws", "losses", "points", "goals_for", "goals_against", "clean_sheets",
                 "home_matches", "home_points", "away_matches", "away_points"), 0))
            points = 3 if scored > conceded else 1 if scored == conceded else 0
            row["matches"] += 1
            row["wins" if points == 3 else "draws" if points else "losses"] += 1
            row["points"] += points
            row["goals_for"] += scored
            row["goals_against"] += conceded
            row["clean_sheets"] += conceded == 0
            row[f"{where}_matches"] += 1
            row[f"{where}_points"] += points
    return out


def disagreements(from_matches: dict[str, dict], published: dict[str, dict]) -> list[str]:
    """Where the matches do not rebuild the published table. Empty when the sources agree."""
    out = []
    for key in sorted(set(from_matches) | set(published)):
        mine, theirs = from_matches.get(key), published.get(key)
        if mine is None or theirs is None:
            out.append(f"{key}: only in {'the table' if mine is None else 'the matches'}")
            continue
        out += [f"{key}: {f} is {mine[f]} from the matches and {v} in the table"
                for f, v in theirs.items() if mine[f] != v]
    return out


def birthday(said: set[str]) -> str | None:
    """The one day every statement gives. 1 January beside another day is a year somebody filled in.

    When they still disagree there is no telling which is right, so the birthday is unknown."""
    days = {d for d in said if not d.endswith("-01-01")} or said
    return next(iter(days)) if len(days) == 1 else None


def is_adult(born: str | None, on: date) -> bool:
    """False only for a player known to be under 18. A senior squad's unknown birthday is not a child's."""
    if not born:
        return True
    b = date.fromisoformat(born)
    return on.year - b.year - ((on.month, on.day) < (b.month, b.day)) >= ADULT
